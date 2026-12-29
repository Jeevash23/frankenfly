"""What the app shows of saved toolkit reports, committed connectome recipes and a circuit's cell types
(GET /api/reports, /api/reports/{id}, /api/connectome/recipes, /api/connectome/cell-types).

A report is a toolkit command's JSON (with its CSV, Markdown, statistics and JSONL next to it) directly in
runs/toolkit/, in runs/toolkit/app/ (jobs the app started) or in runs/toolkit/mcp/ (commands an agent ran through the
MCP server). Its id is the file stem, prefixed "app:" or "mcp:" for those two folders, so an id can only ever name a
plain file in one of the three folders: no slashes, no links. The list reads only the start of each JSON file (some
are several MB, and headline.py says what a report found in one sentence), and a report's detail returns a bounded summary; the full files are downloads.
"""
import codecs
from datetime import datetime, timezone
from functools import lru_cache
import json
import math
from pathlib import Path
import re
from typing import Any, Literal
import numpy as np
from pydantic import Field
from digitalfly.api.models import StrictModel
from digitalfly.data import headline

STEM = r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}"
REPORT_ID = re.compile(rf"(?:(app|mcp):)?({STEM})")
FOLDERS = {"toolkit": None, "app": "app", "mcp": "mcp"}  # where reports live, below runs/toolkit/
SOURCES = {"toolkit": "command line", "app": "app", "mcp": "agent"}
FILES = {"json": (".json", "application/json"), "csv": (".csv", "text/csv"), "md": (".md", "text/markdown"),
         "statistics": ("-statistics.csv", "text/csv"), "jsonl": (".jsonl", "application/x-ndjson")}
HEAD_BYTES = 1 << 16  # the list reads at most this much of each JSON file
RESULT_BYTES = 1 << 20  # but this much, once, where the sentence saying its result needs it (such as a scan's rows)
FULL_LIMIT = 8 << 20  # a larger report is read field by field, up to its bulky rows, and at most PARTIAL_LIMIT of it
PARTIAL_LIMIT = 64 << 20
BULK = ("rows", "trials", "results")  # the per-row lists toolkit reports write after their summaries
MARKDOWN_LIMIT = 1 << 20
ROWS_SHOWN = 500  # longest list in a summary
SUMMARY_LIMIT = 2 << 20  # bytes of JSON; a larger summary keeps only its small fields
TRACE_LIMIT = 8 << 20  # an open-loop trace's series are shown whole up to this size (the command keeps them smaller)


class ReportItem(StrictModel):
    """One saved toolkit report."""
    id: str = Field(description='The report id: the file stem, with "app:" or "mcp:" for those folders')
    source: Literal["app", "agent", "command line"]
    command: str | None = Field(description="The toolkit command that wrote it, such as nulls or open-loop")
    circuit: str | None
    model: str | None = Field(default=None, description="What a scorecard scored, when that is not a circuit")
    result: str | None = Field(default=None, description="The result in one sentence, with its numbers, for the kinds "
                                                         "of report that have one (digitalfly.data.headline)")
    created: str = Field(description="When its JSON was last written (UTC, ISO 8601)")
    bytes: int = Field(description="Size of its JSON file")
    files: list[Literal["json", "csv", "md", "statistics", "jsonl"]]


class ReportPage(StrictModel):
    reports: list[ReportItem]
    total: int
    unreadable: int = Field(description="JSON files in the report folders that are not reports (not a JSON object)")


class ReportDetail(ReportItem):
    """One report: its Markdown (when the command saved one), a bounded summary of its JSON and download links."""
    markdown: str | None
    summary: dict[str, Any] | None
    truncated: dict[str, int] = Field(description="Lists and fields cut short or left out of the summary: their full "
                                                  "lengths, or -1 when not known")
    error: str | None = Field(description="Why the JSON could not be summarised, when it could not")
    downloads: dict[str, str]


class SourceFile(StrictModel):
    source: str | None
    file: str
    bytes: int | None = None
    present: bool
    verified: bool
    problem: str | None = None


class RecipeItem(StrictModel):
    """A committed connectome recipe and its state on this computer."""
    name: str = Field(description="The recipe's name, which POST /api/connectome/import takes")
    circuit: str | None = Field(description="The name of the circuit it writes")
    title: str | None = None
    species: str | None = None
    specimen: str | None = None
    dataset: str | None = None
    release: str | None = None
    coverage: str | None = None
    license: str | None = None
    attribution: str | None = None
    citations: list[str] = []
    defaults: dict[str, Any] = {}
    sources: list[SourceFile] = []
    sources_ready: bool = Field(default=False, description="Every source file is present and verified")
    imported: bool = Field(default=False, description="A circuit of this name exists, written by the importer")
    import_blocked: str | None = Field(default=None, description="Why an import would be refused, if it would")
    error: str | None = None


class RecipeList(StrictModel):
    recipes: list[RecipeItem]


class CellTypeItem(StrictModel):
    cell_type: str
    neurons: int
    left: int
    right: int
    super_class: str


class CellTypePage(StrictModel):
    circuit: str
    total: int = Field(description="Cell types matching the query")
    cell_types: list[CellTypeItem]
    super_classes: list[str]


# ------------------------------------------------------------------------------------------------------- reports

def toolkit_folder(root: Path) -> Path:
    return root / "runs" / "toolkit"


def _folder(root: Path, where: str) -> Path | None:
    base = toolkit_folder(root)
    folder = base if FOLDERS[where] is None else base / FOLDERS[where]
    if not folder.is_dir() or (folder != base and folder.is_symlink()):
        return None
    return folder


def _report_id(where: str, stem: str) -> str:
    return stem if where == "toolkit" else f"{where}:{stem}"


def parse_id(report_id: str) -> tuple[str, str]:
    """(folder key, stem) of a report id, or KeyError when it is not one."""
    match = REPORT_ID.fullmatch(report_id or "")
    if match is None:
        raise KeyError(report_id)
    return match.group(1) or "toolkit", match.group(2)


def report_file(root: Path, report_id: str, kind: str = "json") -> Path:
    """The path of one of a report's files: a plain file inside runs/toolkit/, never a link. KeyError otherwise."""
    if kind not in FILES:
        raise KeyError(kind)
    where, stem = parse_id(report_id)
    folder = _folder(root, where)
    if folder is None:
        raise KeyError(report_id)
    path = folder / f"{stem}{FILES[kind][0]}"
    if path.is_symlink() or not path.is_file():
        raise KeyError(report_id)
    try:
        path.resolve(strict=True).relative_to(toolkit_folder(root).resolve(strict=True))
    except (OSError, ValueError) as exc:
        raise KeyError(report_id) from exc
    return path


def leading_fields(path: Path, max_bytes: int, stop=()) -> tuple[dict | None, str | None, bool]:
    """(fields, stopped at, complete): the top-level fields of the JSON object in a file, read in order from its start
    and never past `max_bytes`; fields is None when the file does not start a JSON object. Reading ends before the
    first key in `stop` (stopped at names it), at the end of the object (complete), or where a field is cut off or
    malformed; that field and the rest are left out. Bulky lists come last in toolkit reports (a nulls report writes
    its comparison before its per-draw rows), so this reads what a summary needs from a report of any size."""
    decoder = json.JSONDecoder()
    utf8 = codecs.getincrementaldecoder("utf-8")(errors="replace")
    state = {"text": "", "read": 0, "eof": False}
    with open(path, "rb") as handle:
        def more() -> bool:
            if state["eof"] or state["read"] >= max_bytes:
                return False
            chunk = handle.read(min(max(1 << 16, state["read"]), max_bytes - state["read"]))  # doubling reads
            state["eof"] = not chunk
            state["read"] += len(chunk)
            state["text"] += utf8.decode(chunk, final=not chunk)
            return bool(chunk)

        def skip(i):
            while True:
                text = state["text"]
                while i < len(text) and text[i] in " \t\r\n":
                    i += 1
                if i < len(text) or not more():
                    return i

        def decode(i):
            while True:
                try:
                    return decoder.raw_decode(state["text"], i)
                except (ValueError, RecursionError):
                    if not more():
                        raise

        def at(i, char):
            return i < len(state["text"]) and state["text"][i] == char
        i = skip(0)
        if not at(i, "{"):
            return None, None, False
        i, fields = i + 1, {}
        while True:
            i = skip(i)
            if at(i, "}"):
                return fields, None, True
            try:
                key, end = decode(i)
                if not isinstance(key, str):
                    return fields, None, False
                if key in stop:
                    return fields, key, False
                colon = skip(end)
                if not at(colon, ":"):
                    return fields, None, False
                value, i = decode(skip(colon + 1))
            except (ValueError, RecursionError):
                return fields, None, False
            fields[key] = value
            i = skip(i)
            if not at(i, ","):
                return fields, None, at(i, "}")
            i += 1


def _circuit_of(fields: dict) -> str | None:
    for found in ((fields.get("parameters") or {}).get("circuit") if isinstance(fields.get("parameters"), dict) else None,
                  fields.get("circuit"), fields.get("graph"),
                  ((fields.get("base") or {}).get("connectome_parameters") or {}).get("circuit")
                  if isinstance(fields.get("base"), dict) and (fields["base"].get("neural_model") == "connectome")
                  else None):
        if isinstance(found, str):
            return found
    return None


@lru_cache(maxsize=4096)
def _header(path: str, mtime_ns: int, size: int) -> dict | None:
    fields, _, complete = leading_fields(Path(path), HEAD_BYTES)
    if fields is None:
        return None
    result = headline.result_line(fields)
    if result is None and not complete and headline.has_line(fields):
        result = headline.result_line(leading_fields(Path(path), RESULT_BYTES, ("provenance",))[0] or {})
    return {**_named(fields), "result": result}


def _named(fields: dict) -> dict:
    """A report's command and what it ran on."""
    if fields.get("format") == "digitalfly-scorecard":  # a scorecard's file names its format, not its command
        model = fields.get("model") if isinstance(fields.get("model"), dict) else {}
        circuit, label = model.get("circuit"), model.get("label")
        if isinstance(circuit, str):
            return {"command": "scorecard", "circuit": circuit}
        return {"command": "scorecard", "circuit": None, "model": label if isinstance(label, str) else None}
    command = fields.get("command")
    return {"command": command if isinstance(command, str) else None, "circuit": _circuit_of(fields)}


def _item(root: Path, where: str, path: Path) -> dict | None:
    stat = path.stat()
    header = _header(str(path), stat.st_mtime_ns, stat.st_size)
    if header is None:
        return None
    stem = path.name[:-len(".json")]
    files = [kind for kind, (ending, _) in FILES.items()
             if kind == "json" or ((path.parent / f"{stem}{ending}").is_file()
                                   and not (path.parent / f"{stem}{ending}").is_symlink())]
    return {"id": _report_id(where, stem), "source": SOURCES[where], **header,
            "created": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(timespec="seconds"),
            "bytes": stat.st_size, "files": files, "_mtime": stat.st_mtime_ns}


def list_reports(root: Path) -> tuple[list[dict], int]:
    """Every report, newest first, and how many JSON files were not reports."""
    items, unreadable = [], 0
    pattern = re.compile(rf"{STEM}\.json")
    for where in FOLDERS:
        folder = _folder(root, where)
        if folder is None:
            continue
        for path in folder.glob("*.json"):
            if not pattern.fullmatch(path.name) or path.is_symlink() or not path.is_file():
                continue
            try:
                item = _item(root, where, path)
            except OSError:
                item = None
            if item is None:
                unreadable += 1
            else:
                items.append(item)
    items.sort(key=lambda item: (item["_mtime"], item["id"]), reverse=True)
    return [{k: v for k, v in item.items() if k != "_mtime"} for item in items], unreadable


def _finite(value):
    """JSON the API can send: NaN and infinities (which Python's encoder writes as NaN and Infinity) become null."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _finite(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_finite(v) for v in value]
    return value


def summarize(report: dict) -> tuple[dict, dict]:
    """(summary, truncated): the report without its per-row bulk. A nulls report keeps its comparison (per family and
    mode, every score's statistics) and leaves out the per-draw rows and the full preservation reports of each
    family's first draw (their claims and violations stay). Other reports keep their rows, at most ROWS_SHOWN. An
    open-loop trace keeps its series whole (the command caps them, and TRACE_LIMIT here), since a drawing of part of
    them would mislead."""
    summary, truncated = dict(report), {}
    if report.get("command") in ("motor-study", "cord-transfer", "single-transfer") and "wiring" in report:
        # A few hundred per-draw scores or fitted coefficients can otherwise evict
        # the entire comparison from the detail response. Keep the download intact.
        from digitalfly import forecast_controls
        try:
            summary["wiring"] = forecast_controls.compact(report["wiring"])
            truncated["draws and unit scores"] = -1
        except (KeyError, TypeError, AttributeError):
            summary.pop("wiring", None)
            truncated["unreadable wiring summary"] = -1
    if report.get("command") in ("validate-steering", "paired-steering") and "linear_filters" in report:
        from digitalfly import forecast_controls
        try:
            summary["linear_filters"] = forecast_controls.compact_filters(report["linear_filters"])
            truncated["filter coefficients"] = -1
        except (KeyError, TypeError, AttributeError):
            summary.pop("linear_filters", None)
            truncated["unreadable filter summary"] = -1
    trace = summary.pop("trace", None) if report.get("command") == "open-loop-trace" else None
    if report.get("command") == "nulls":
        rows = report.get("rows")
        if isinstance(rows, list):
            summary.pop("rows")
            truncated["rows"] = len(rows)
        examples = report.get("first_draw_preservation")
        if isinstance(examples, dict):
            summary["first_draw_preservation"] = {
                family: {k: r.get(k) for k in ("ok", "claims", "violations", "pairs_retained", "strength_change")}
                for family, r in examples.items() if isinstance(r, dict)}
    for key, value in list(summary.items()):
        if isinstance(value, list) and len(value) > ROWS_SHOWN:
            summary[key] = value[:ROWS_SHOWN]
            truncated[key] = len(value)
    summary = _finite(summary)
    if len(json.dumps(summary, default=str)) > SUMMARY_LIMIT:
        small = {k: v for k, v in summary.items() if len(json.dumps(v, default=str)) <= 65536}
        truncated.update({k: -1 for k in summary if k not in small})  # -1: left out whole, too large to show
        summary = small
    if isinstance(trace, dict):
        if len(json.dumps(trace, default=str)) <= TRACE_LIMIT:
            summary["trace"] = _finite(trace)
        else:
            truncated["trace"] = -1
    return summary, truncated


def _rows_expected(fields: dict, key: str) -> int:
    """How many rows a report left out has: known for a nulls report (the measured wiring and every draw in every
    mode), -1 otherwise."""
    try:
        if key == "rows" and fields.get("command") == "nulls":
            return 1 + len(fields["families"]) * int(fields["draws"]) * len(fields["modes"])
    except (KeyError, TypeError, ValueError):
        pass
    return -1


def report_detail(root: Path, report_id: str) -> dict:
    path = report_file(root, report_id)
    where, _ = parse_id(report_id)
    item = _item(root, where, path)
    if item is None:
        raise KeyError(report_id)
    item.pop("_mtime")
    markdown = None
    if "md" in item["files"]:
        raw = report_file(root, report_id, "md").read_bytes()
        markdown = raw[:MARKDOWN_LIMIT].decode("utf-8", errors="replace")
        if len(raw) > MARKDOWN_LIMIT:
            markdown += f"\n\n(The first {MARKDOWN_LIMIT:,} bytes of {len(raw):,}; download the whole file.)"
    summary, truncated, error = None, {}, None
    try:
        if item["bytes"] <= FULL_LIMIT:
            report = json.loads(path.read_bytes())
            if not isinstance(report, dict):
                raise ValueError("not a JSON object")
            item["result"] = item["result"] or headline.result_line(report)
            summary, truncated = summarize(report)
        else:
            fields, stopped, complete = leading_fields(path, PARTIAL_LIMIT, BULK)
            summary, truncated = summarize(fields or {})
            if stopped is not None:  # its bulky rows and what follows them are left out of a report this large
                truncated[stopped] = _rows_expected(fields or {}, stopped)
            elif not complete:
                error = (f"Only the first fields of this {item['bytes'] / 1e6:.0f} MB report could be read here. "
                         "Download it, or read its CSV.")
    except (ValueError, RecursionError) as exc:
        summary, truncated = None, {}
        error = f"The JSON cannot be read ({type(exc).__name__}). It may be damaged or still being written."
    return {**item, "markdown": markdown, "summary": summary, "truncated": truncated, "error": error,
            "downloads": {kind: f"/api/reports/{report_id}/files/{kind}" for kind in item["files"]}}


# ------------------------------------------------------------------------------------------------------- recipes

def list_recipes() -> list[dict]:
    from digitalfly.data import experiments, importer
    from digitalfly.neural import connectome
    out = []
    for name in experiments.recipe_names():
        entry = {"name": name, "circuit": None}
        try:
            recipe = importer.check_recipe(importer.load_recipe(name))
        except (importer.RecipeError, OSError, ValueError) as exc:
            out.append({**entry, "error": f"The recipe is invalid: {exc}"})
            continue
        circuit = recipe["name"]
        defaults = recipe.get("defaults") or {}
        sources = experiments.source_status(recipe)
        local = [p for p in (connectome.LOCAL_DIR / f"{circuit}.json", connectome.LOCAL_DIR / f"{circuit}.npz")
                 if p.is_file() and not p.is_symlink()]
        try:
            importer.check_target(circuit, importer.OUT_DIR)
            blocked = None
        except importer.RecipeError as exc:
            blocked = str(exc)
        out.append({**entry, "circuit": circuit,
                    **{k: recipe.get(k) for k in ("title", "species", "specimen", "dataset", "release", "coverage",
                                                  "license", "attribution") if isinstance(recipe.get(k), str)},
                    "citations": [c for c in recipe.get("citations", []) if isinstance(c, str)],
                    "defaults": {"body": defaults.get("body", "none"), "input": defaults.get("input"),
                                 **({"suggested_parameters": defaults["suggested_parameters"],
                                     "suggested_label": "engineered: suggested starting values, not fitted to data"}
                                    if defaults.get("suggested_parameters") is not None else {})},
                    "sources": sources, "sources_ready": bool(sources) and all(s["verified"] for s in sources),
                    "imported": any(importer._imported(p) for p in local), "import_blocked": blocked})
    return out


# ---------------------------------------------------------------------------------------------------- cell types

@lru_cache(maxsize=4)
def _type_table(path: str, sha256: str) -> tuple[list[dict], list[str]]:
    from digitalfly.neural.connectome import load_circuit
    data = load_circuit(Path(path))
    left = np.bincount(data.type_index, weights=data.side == "left", minlength=len(data.type_names))
    right = np.bincount(data.type_index, weights=data.side == "right", minlength=len(data.type_names))
    classes = np.asarray(data.super_class, dtype=str)
    rows = []
    for i, name in enumerate(data.type_names):
        members = data.type_members[name]
        values, counts = np.unique(classes[members], return_counts=True) if len(members) else ([""], [1])
        rows.append({"cell_type": name, "neurons": int(len(members)), "left": int(left[i]), "right": int(right[i]),
                     "super_class": str(values[int(np.argmax(counts))])})
    rows.sort(key=lambda r: (r["cell_type"].casefold(), r["cell_type"]))
    return rows, sorted({str(c) for c in classes if c})


def cell_types(circuit: str, query: str = "", super_class: str | None = None, offset: int = 0,
               limit: int = 200) -> dict:
    """A circuit's cell types for pickers: neurons on each side and the most common super class, sorted by name,
    filtered by a text they contain (exact and prefix matches first) and by super class."""
    from digitalfly.neural.connectome import load_circuit
    data = load_circuit(circuit)
    rows, classes = _type_table(str(data.path), data.sha256)
    if super_class:
        rows = [r for r in rows if r["super_class"] == super_class]
    folded = query.strip().casefold()
    if folded:
        rows = [r for r in rows if folded in r["cell_type"].casefold()]
        rows.sort(key=lambda r: (r["cell_type"].casefold() != folded, not r["cell_type"].casefold().startswith(folded)))
    return {"circuit": data.key, "total": len(rows), "cell_types": rows[offset:offset + limit], "super_classes": classes}
