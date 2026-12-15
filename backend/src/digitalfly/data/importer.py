"""Turn a neuron table and an edge table of any animal into a DigitalFly circuit (format 3).

A *recipe* (JSON, see data/connectomes/recipes/ and docs/CONNECTOMES.md) says which files to read, which columns
hold what, how to treat missing values, where the signs come from and what the circuit's defaults are. New
connectomes need a recipe, not code. scripts/import_connectome.py runs it, and can write a recipe from flags.

What it checks, and what it does with problems (every count goes into the circuit's provenance, `import_report`):
  neuron IDs           unique, else an error; whole numbers, else an error unless `number_ids` numbers them 1..n
                       (the original IDs are kept as the neurons' `name`)
  edges                every pre and post a listed neuron, else an error, or `unlisted_neurons` "drop" (their edges
                       are dropped) or "keep" (added with the missing cell type and side)
  weights              whole synapse counts of at least 1. A list without a weight column counts each row as one
                       synapse. Non-integer, zero, negative or non-finite weights are refused: thresholds, the
                       explorer and the spiking weights all count synapses, so region-level or normalised weights
                       cannot be given a meaning in format 3 (in a matrix a 0 means no connection)
  duplicate edges      summed (reported), or an error with `duplicates` "error"
  self-loops           kept (reported), or dropped with `self_loops` "drop"
  missing types/sides  an error, unless `missing_cell_type` / `missing_side` name the value to use
  signs                from a transmitter column with a table in the recipe (basis "transmitter", assumed), from a
                       sign-class column the source gives (basis "source"), or none (basis "none": every
                       connection is "other", excluded unless the model counts other transmitters as excitatory).
                       The transmitter may also come from a second file, `neurons.transmitter_table`, that names a
                       transmitter per value of chosen neuron-table columns (such as a cell type), not per neuron;
                       ambiguous or unused rows are refused or reported
  provenance           licence and at least one citation are required; every input file's size and SHA-256

Tables are CSV or TSV (standard library), or Parquet when pyarrow is installed (a build-only optional import).
Edges come as a list (one row per connection or per synapse, and with `pre_split` or `post_split` a cell may list
several neurons, as for polyadic synapses) or as a dense matrix (first column and header row are
neuron IDs, rows presynaptic). A file may be a member of a zip archive, itself a member of a zip ("member": "a.zip/b.csv").
"""
from collections import deque
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import uuid
import zipfile
import numpy as np

ROOT = Path(__file__).resolve().parents[4]
CACHE = ROOT / ".cache/connectomes"
RECIPES = ROOT / "data/connectomes/recipes"
DOWNLOADS = ROOT / "data/connectomes/downloads.json"
OUT_DIR = ROOT / "data/circuits/local"
RECIPE_FORMAT = "digitalfly-connectome-recipe"
JSON_EDGE_LIMIT = 50_000  # larger circuits are written as compressed NumPy archives
MAX_DOWNLOAD = 200_000_000  # bytes; a connectome download above this is refused (ask first)
SIDES = ("left", "right", "center", "unknown")
TYPE_NAME_LIMIT = 120  # CellTypeName in digitalfly.api.models: interventions and API fields take at most this
FLY_RULE = {"acetylcholine": 1, "gaba": -1, "glutamate": -1}  # the shorthand "fly": others are null ("other")
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
OPTIONS = {"unlisted_neurons": ("error", "drop", "keep"), "duplicates": ("sum", "error"), "self_loops": ("keep", "drop")}


class RecipeError(ValueError):
    """A table or recipe the importer refuses, with the reason."""


# ------------------------------------------------------------------------------------------------------- reading

def _open_bytes(path: Path, member: str | None) -> bytes:
    raw = Path(path).read_bytes()
    if not member:
        return raw
    # "outer.zip/inner.csv" reaches into a zip inside the zip; otherwise member is a path inside `path`.
    parts, current = [], member
    while ".zip/" in current:
        head, current = current.split(".zip/", 1)
        parts.append(head + ".zip")
    parts.append(current)
    for name in parts:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            try:
                raw = archive.read(name)
            except KeyError:
                raise RecipeError(f"{Path(path).name} has no member {name}.") from None
    return raw


def _format(path: Path, member: str | None, fmt: str | None) -> str:
    if fmt:
        return fmt
    name = (member or str(path)).lower()
    return "parquet" if name.endswith(".parquet") else "tsv" if name.endswith((".tsv", ".tab")) else "csv"


def read_table(path, member: str | None = None, fmt: str | None = None) -> dict[str, list[str]]:
    """Columns of a CSV, TSV or Parquet table as lists of text (header names stripped)."""
    fmt = _format(Path(path), member, fmt)
    raw = _open_bytes(Path(path), member)
    if fmt == "parquet":
        try:
            import pyarrow.parquet as pq  # build-only optional dependency
        except ImportError:
            raise RecipeError("Reading Parquet needs pyarrow (the builder extra); export the table as CSV instead.") from None
        table = pq.read_table(io.BytesIO(raw)).to_pydict()
        return {str(k).strip(): ["" if v is None else str(v) for v in values] for k, values in table.items()}
    text = raw.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text), delimiter="\t" if fmt == "tsv" else ","))
    if not rows:
        raise RecipeError(f"{Path(path).name} is empty.")
    header = [h.strip() for h in rows[0]]
    if len(set(header)) != len(header):
        raise RecipeError(f"{Path(path).name} repeats a column name.")
    columns = {h: [] for h in header}
    for k, row in enumerate(rows[1:], start=2):
        if not row:
            continue
        if len(row) != len(header):
            raise RecipeError(f"{Path(path).name} line {k} has {len(row)} fields for {len(header)} columns.")
        for h, value in zip(header, row):
            columns[h].append(value.strip())
    return columns


def read_matrix(path, member: str | None = None, fmt: str | None = None):
    """(pre IDs, post IDs, weights) of the non-zero cells of a dense matrix: header row and first column are IDs."""
    raw = _open_bytes(Path(path), member).decode("utf-8-sig")
    delimiter = "\t" if _format(Path(path), member, fmt) == "tsv" else ","
    reader = csv.reader(io.StringIO(raw), delimiter=delimiter)
    header = [h.strip() for h in next(reader)[1:]]
    pre, post, weight = [], [], []
    columns = np.array(header, dtype=object)
    for k, row in enumerate(reader, start=2):
        if not row:
            continue
        if len(row) != len(header) + 1:
            raise RecipeError(f"Matrix row {k} has {len(row) - 1} values for {len(header)} columns.")
        try:
            values = np.array(row[1:], dtype=np.float64)
        except ValueError:
            raise RecipeError(f"Matrix row {k} ({row[0]}) holds a value that is not a number.") from None
        hit = np.flatnonzero(values != 0)
        pre += [row[0].strip()] * len(hit)
        post += columns[hit].tolist()
        weight += values[hit].tolist()
    return pre, post, weight


def file_record(path: Path, member: str | None = None) -> dict:
    raw = Path(path).read_bytes()
    record = {"file": Path(path).name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    if member:
        inner = _open_bytes(Path(path), member)
        record.update({"member": member, "member_bytes": len(inner), "member_sha256": hashlib.sha256(inner).hexdigest()})
    return record


# ------------------------------------------------------------------------------------------------------ recipes

def load_recipe(name_or_path) -> dict:
    """A recipe by name (data/connectomes/recipes/<name>.json) or path."""
    path = Path(name_or_path)
    if not path.suffix and NAME.fullmatch(str(name_or_path)):
        path = RECIPES / f"{name_or_path}.json"
    if not path.is_file():
        raise RecipeError(f"There is no recipe {name_or_path} (looked for {path}).")
    recipe = json.loads(path.read_text())
    recipe.setdefault("_folder", str(path.parent))
    return recipe


def downloads() -> dict:
    return {r["name"]: r for r in json.loads(DOWNLOADS.read_text())} if DOWNLOADS.is_file() else {}


def _need(recipe: dict, key: str, kind=str):
    value = recipe.get(key)
    if not value or not isinstance(value, kind):
        raise RecipeError(f"The recipe needs {key!r}" + (" (a non-empty list)" if kind is list else "") + ".")
    return value


def check_recipe(recipe: dict) -> dict:
    """Refuse a recipe that lacks what every circuit must record, before anything is read."""
    if recipe.get("format") != RECIPE_FORMAT or recipe.get("version") != 1:
        raise RecipeError(f'A recipe starts with "format": "{RECIPE_FORMAT}", "version": 1.')
    name = _need(recipe, "name")
    if not NAME.fullmatch(name) or name == "local" or name.endswith(".flyvis"):
        raise RecipeError(f"{name!r} is not a valid circuit name (lowercase letters, digits, '.', '_' and '-').")
    for key in ("title", "species", "specimen", "dataset", "release", "coverage"):
        _need(recipe, key)
    _need(recipe, "license")
    citations = _need(recipe, "citations", list)
    if not all(isinstance(c, str) and c.strip() for c in citations):
        raise RecipeError("Every citation is a non-empty text.")
    for key, allowed in OPTIONS.items():
        if recipe.get(key, allowed[0]) not in allowed:
            raise RecipeError(f"{key} is one of {', '.join(allowed)}.")
    neurons, edges = _need(recipe, "neurons", dict), _need(recipe, "edges", dict)
    if neurons.get("layout", "rows") not in ("rows", "pairs") or edges.get("layout", "list") not in ("list", "matrix"):
        raise RecipeError('neurons.layout is "rows" or "pairs"; edges.layout is "list" or "matrix".')
    if sum(bool(neurons.get(k)) for k in ("transmitter", "sign", "transmitter_table")) > 1:
        raise RecipeError("Give a transmitter column, a sign column or a transmitter table, not more than one.")
    if neurons.get("transmitter_table") is not None:
        spec = neurons["transmitter_table"]
        if not isinstance(spec, dict) or not isinstance(spec.get("file"), str) or not spec["file"]:
            raise RecipeError("neurons.transmitter_table needs a file (relative to the recipe's folder, or absolute).")
        columns = spec.get("columns")
        if not isinstance(columns, list) or not columns or not all(isinstance(c, str) and c for c in columns):
            raise RecipeError("neurons.transmitter_table needs columns: the neuron-table columns its rows match, "
                              "the most specific first.")
    if neurons.get("layout", "rows") == "pairs" and (neurons.get("side") or not (neurons.get("left_id") and neurons.get("right_id"))):
        raise RecipeError("A pairs table names left_id and right_id columns; each neuron's side comes from them.")
    if neurons.get("layout", "rows") == "rows" and not neurons.get("id"):
        raise RecipeError("The neuron table needs an id column.")
    if not neurons.get("cell_type"):
        raise RecipeError("The neuron table needs a cell_type column (or a list of columns to join).")
    if edges.get("layout", "list") == "list" and not (edges.get("pre") and edges.get("post")):
        raise RecipeError("An edge list needs pre and post columns.")
    defaults = recipe.get("defaults", {})
    if defaults.get("body", "none") not in ("fly", "none"):
        raise RecipeError('defaults.body is "none" (open loop only) or "fly".')
    if defaults.get("body", "none") == "none" and defaults.get("readout_types"):
        raise RecipeError("A circuit without a body has no steering readout: leave readout_types out.")
    if defaults.get("body", "none") == "fly" and not defaults.get("readout_types"):
        raise RecipeError("A circuit for the fly body needs readout_types with neurons on both sides.")
    suggested = defaults.get("suggested_parameters")
    if suggested is not None:
        from digitalfly.api.models import ConnectomeParameters
        ConnectomeParameters.model_validate({**suggested, "circuit": "fafb783-dna02"})  # field names and ranges
    return recipe


def _resolve(recipe: dict, spec: dict) -> Path:
    """A table file: absolute, or in the download cache, or else next to the recipe (a table committed with it)."""
    path = Path(_need(spec, "file"))
    if not path.is_absolute():
        beside = Path(recipe.get("_folder") or RECIPES) / path
        path = CACHE / path
        if not path.is_file() and beside.is_file():
            path = beside
    if not path.is_file():
        raise FileNotFoundError(f"{path} is missing." + (f" Fetch it with: backend/.venv/bin/python "
                                                         f"scripts/import_connectome.py fetch {recipe['name']}"
                                                         if recipe.get("sources") else ""))
    return path


# ------------------------------------------------------------------------------------------------------ building

def _column(table: dict, name: str, what: str) -> list[str]:
    if name not in table:
        raise RecipeError(f"The {what} table has no column {name!r} (it has {', '.join(table)}).")
    return table[name]


def _missing(value: str, markers) -> bool:
    return value.strip() == "" or value.strip() in markers


TABLE_COLUMNS = ("column", "value", "transmitter")  # a transmitter table's required columns; others are kept for people


def transmitter_table_path(recipe: dict) -> Path:
    """The transmitter table of `neurons.transmitter_table`: absolute, or relative to the recipe's folder (committed
    tables sit next to the recipes), else in the download cache like the other files."""
    path = Path(recipe["neurons"]["transmitter_table"]["file"])
    if path.is_absolute():
        found = path
    else:
        found = Path(recipe.get("_folder") or RECIPES) / path
        if not found.is_file():
            found = CACHE / path
    if not found.is_file():
        raise FileNotFoundError(f"The transmitter table {path} is missing (looked next to the recipe and in {CACHE}).")
    return found


def _table_transmitters(recipe: dict, table: dict, markers: set, n: int, report: dict) -> list[tuple[str, str]]:
    """(transmitter, the neuron-table column that matched) for each neuron-table row, from the transmitter table.

    Each table row names a neuron-table column, a value of it and a transmitter. A neuron-table row is matched on
    the listed columns in order (the most specific first); with `split`, a value matches any part of the cell. The
    first column with a match decides. Rows that disagree within one column are refused, as are repeated rows and
    rows naming a column not listed. Unmatched rows get "" (the sign rule's missing value)."""
    spec = recipe["neurons"]["transmitter_table"]
    path = transmitter_table_path(recipe)
    rows = read_table(path, None, spec.get("format"))
    absent = [c for c in TABLE_COLUMNS if c not in rows]
    if absent:
        raise RecipeError(f"The transmitter table {path.name} needs the columns {', '.join(TABLE_COLUMNS)}; "
                          f"it lacks {', '.join(absent)}.")
    order, split = spec["columns"], spec.get("split")
    entries: dict[tuple[str, str], str] = {}
    for k, (column, value, transmitter) in enumerate(zip(rows["column"], rows["value"], rows["transmitter"]), start=2):
        if column not in order:
            raise RecipeError(f"Transmitter table line {k} names the column {column!r}, which is not one of "
                              f"transmitter_table.columns ({', '.join(order)}).")
        if not value or not transmitter:
            raise RecipeError(f"Transmitter table line {k} has an empty value or transmitter.")
        if (column, value) in entries:
            raise RecipeError(f"Transmitter table line {k} repeats {column} = {value!r}.")
        entries[(column, value)] = transmitter
    for column in order:
        _column(table, column, "neuron")
    out, used = [], set()
    for k in range(n):
        found = ("", "")
        for column in order:
            cell = table[column][k]
            parts = [p.strip() for p in (cell.split(split) if split else [cell])]
            hits = {(column, p) for p in parts if not _missing(p, markers) and (column, p) in entries}
            if hits:
                values = {entries[h] for h in hits}
                if len(values) > 1:
                    raise RecipeError(f"Neuron-table row {k + 2} matches {column} values with different transmitters "
                                      f"({', '.join(f'{v} {entries[(column, v)]}' for _, v in sorted(hits))}).")
                used |= hits
                found = (values.pop(), column)
                break
        out.append(found)
    report["transmitter_table"] = {"file": path.name, "rows": len(entries), "columns": order,
                                   "rows_deciding_no_neuron": sorted(f"{c} = {v}" for c, v in set(entries) - used)}
    return out


def _neurons(recipe: dict, table: dict, report: dict | None = None) -> list[dict]:
    """One dict per neuron: id, side, cell_type, super_class, cell_class, transmitter (text; "" when missing)."""
    spec = recipe["neurons"]
    markers = set(spec.get("missing", [])) | {"nan", "NaN", "None", "null"}
    n = len(next(iter(table.values()), []))

    def joined(k):
        """The cell type: the named columns' values, each split at cell_type_split when given, without repeats or
        skipped values, joined with " / "; only the first cell_type_max_parts parts when that is set. Returns
        (cell type, the full joined text before the cut)."""
        names = spec["cell_type"] if isinstance(spec["cell_type"], list) else [spec["cell_type"]]
        skip, split = set(spec.get("cell_type_skip", [])), spec.get("cell_type_split")
        parts = []
        for name in names:
            value = _column(table, name, "neuron")[k]
            for part in (value.split(split) if split else [value]):
                part = part.strip()
                if not _missing(part, markers) and part not in skip and part not in parts:
                    parts.append(part)
        separator = spec.get("cell_type_separator", " / ")
        return separator.join(parts[:spec.get("cell_type_max_parts") or len(parts)]), separator.join(parts)

    def text(key, k, prefix=""):
        if not spec.get(key):
            return ""
        value = _column(table, spec[key], "neuron")[k]
        return "" if _missing(value, markers) else prefix + value

    looked = _table_transmitters(recipe, table, markers, n, {} if report is None else report) \
        if spec.get("transmitter_table") else None
    rows = []
    for k in range(n):
        cell_type, full = joined(k)
        common = {"cell_type": cell_type, "full_type": full, "super_class": text("super_class", k),
                  "cell_class": text("cell_class", k, spec.get("cell_class_prefix", "")),
                  "transmitter": looked[k][0] if looked else text("transmitter", k) or text("sign", k),
                  "matched": looked[k][1] if looked else ""}
        if spec.get("layout", "rows") == "pairs":
            for side, key in (("left", "left_id"), ("right", "right_id")):
                value = _column(table, spec[key], "neuron")[k]
                if not _missing(value, markers):
                    rows.append({"id": value, "side": side, **common})
        else:
            side = text("side", k)
            rows.append({"id": _column(table, spec["id"], "neuron")[k], "side": spec.get("side_values", {}).get(side, side),
                         **common})
    return rows


def _edges(recipe: dict, path: Path):
    spec = recipe["edges"]
    if spec.get("layout", "list") == "matrix":
        return read_matrix(path, spec.get("member"), spec.get("format"))
    table = read_table(path, spec.get("member"), spec.get("format"))
    pre, post = _column(table, spec["pre"], "edge"), _column(table, spec["post"], "edge")
    if spec.get("weight"):
        weight = []
        for k, value in enumerate(_column(table, spec["weight"], "edge")):
            try:
                weight.append(float(value))
            except ValueError:
                raise RecipeError(f"Edge row {k + 2} has the weight {value!r}, which is not a number.") from None
    else:
        weight = [1.0] * len(pre)  # one row per synapse
    if spec.get("pre_split") or spec.get("post_split"):
        # A cell may list several neurons (a polyadic synapse: one presynaptic site, several partners); each listed
        # pre and post pair gets the row's weight, so a partner listed twice counts twice.
        def names(cell, split):
            return [n.strip() for n in cell.split(split)] if split else [cell]
        rows = [(a, b, w) for cell_a, cell_b, w in zip(pre, post, weight)
                for a in names(cell_a, spec.get("pre_split")) for b in names(cell_b, spec.get("post_split"))]
        if any(not a or not b for a, b, _ in rows):
            raise RecipeError("An edge cell split into an empty neuron name; check pre_split and post_split.")
        pre, post, weight = [r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows]
    return pre, post, weight


def _whole_ids(ids: list[str], number: bool) -> tuple[list[int], list[str] | None]:
    """Whole-number IDs as they are (no sign, no leading zeros), or 1..n with the original IDs kept as names."""
    odd = [i for i in ids if not (i.isascii() and i.isdigit() and (i == "0" or not i.startswith("0")) and len(i) <= 18)]
    if not odd:
        return [int(i) for i in ids], None
    if not number:
        raise RecipeError("Neuron IDs must be whole numbers (the explorer and exports index neurons by them), and "
                          f"some are not, such as {odd[0]!r}. Set number_ids (--number-ids) to number the neurons "
                          "1..n and keep the original IDs as their names.")
    return list(range(1, len(ids) + 1)), list(ids)


def _signs(recipe: dict, values: list[str]) -> tuple[list[str], dict]:
    """(transmitter lookup values per neuron, normalised; the file's sign_rule)."""
    spec, signs = recipe["neurons"], recipe.get("signs", {})
    if spec.get("transmitter") or spec.get("transmitter_table"):
        basis = "transmitter"
    elif spec.get("sign"):
        basis = "source"
    else:
        basis = "none"
    declared = signs.get("basis", basis)
    if declared != basis:
        raise RecipeError(f"signs.basis is {declared!r}, but the neuron table gives "
                           + {"transmitter": "a transmitter column or table", "source": "a sign column", "none": "no transmitter or sign column"}[basis] + ".")
    missing_value = signs.get("missing", "unknown")
    names = [(v.strip().lower() if basis == "transmitter" else v.strip()) or missing_value for v in values]
    if basis == "none":
        names = ["unknown"] * len(values)
        table = {"unknown": None}
        text = signs.get("text") or "The source gives no transmitter or sign, so every connection is \"other\"."
    else:
        table = signs.get("table")
        if table == "fly":
            table = {**FLY_RULE, **{n: None for n in set(names) if n not in FLY_RULE}}
        if not isinstance(table, dict) or not table:
            raise RecipeError("A transmitter or sign column needs signs.table: a sign (1, -1, 0 or null for "
                               "\"other\") for every value, or \"fly\" for acetylcholine +1, GABA and glutamate -1.")
        keys = [(k.lower() if basis == "transmitter" else k) for k in table]
        clash = sorted({k for k in keys if keys.count(k) > 1})
        if clash:
            raise RecipeError(f"signs.table names {', '.join(clash)} more than once (transmitter names are compared in "
                              "lower case).")
        table = {(k.lower() if basis == "transmitter" else k): v for k, v in table.items()}
        uncovered = sorted(set(names) - set(table))
        if uncovered:
            raise RecipeError(f"signs.table gives no sign for {', '.join(uncovered)} (null means \"other\")"
                              + (f"; neurons without a value are {missing_value!r}" if missing_value in uncovered else "") + ".")
        bad = {k: v for k, v in table.items() if v not in (1, -1, 0, None) or isinstance(v, bool)}
        if bad:
            raise RecipeError(f"Signs are 1, -1, 0 or null: {bad}.")
        table = {k: table[k] for k in sorted(set(names))}  # only the names the circuit uses
        text = _need(signs, "text")
    return names, {"basis": basis, "text": text, "signs": table}


def _hops(n: int, pre: np.ndarray, post: np.ndarray, start: np.ndarray) -> np.ndarray:
    """Synaptic steps from the start neurons (breadth first, forward); -1 where unreached or with no start."""
    hop = np.full(n, -1, dtype=np.int64)
    if not len(start):
        return hop
    order = np.argsort(pre, kind="stable")
    bounds = np.searchsorted(pre[order], np.arange(n + 1))
    hop[start] = 0
    queue = deque(start.tolist())
    while queue:
        i = queue.popleft()
        for j in post[order[bounds[i]:bounds[i + 1]]].tolist():
            if hop[j] < 0:
                hop[j] = hop[i] + 1
                queue.append(j)
    return hop


def _imported(path: Path) -> bool:
    """Whether a circuit file was written by this importer (the only files a new import may replace)."""
    try:
        if path.suffix == ".npz":
            with np.load(path, allow_pickle=False) as archive:
                header = json.loads(str(archive["header"]))
        else:
            header = json.loads(path.read_bytes())
        return header.get("format") == "digitalfly-circuit" and header.get("version") == 3 \
            and header["provenance"]["build"]["importer"] == "digitalfly.data.importer"
    except Exception:
        return False


def check_target(name: str, out_dir: Path) -> list[Path]:
    """The earlier imports of `name` in `out_dir` that a new import replaces (its own output, rebuilt from the recipe),
    or a RecipeError: a committed circuit of that name would always load instead of the import, and a circuit made by
    another tool, such as a FlyWire build, is never replaced."""
    from digitalfly.neural import connectome
    out_dir = Path(out_dir)
    if out_dir.resolve() != connectome.CIRCUIT_DIR.resolve() and \
            any((connectome.CIRCUIT_DIR / f"{name}{suffix}").exists() for suffix in (".json", ".npz")):
        raise RecipeError(f"{name} is the name of a committed circuit, which would always load instead of the import. "
                          "Choose another name.")
    existing = [p for p in (out_dir / f"{name}.json", out_dir / f"{name}.npz") if p.exists() or p.is_symlink()]
    foreign = [p.name for p in existing if p.is_symlink() or not _imported(p)]
    if foreign:
        raise RecipeError(f"{', '.join(foreign)} exists and was not written by the importer, so it is never replaced. "
                          "Choose another name, or move that file away yourself.")
    return existing


def build(recipe: dict, out_dir: Path | None = None, fmt: str = "auto", name: str | None = None,
          command: list[str] | None = None) -> dict:
    """Read the recipe's tables, validate them and write the format-3 circuit. Returns a summary with the path and
    the earlier imports of the same name it replaced; no other file is ever replaced (check_target)."""
    recipe = check_recipe(dict(recipe, **({"name": name} if name else {})))
    name = recipe["name"]
    replaced = check_target(name, Path(out_dir or OUT_DIR))  # before any table is read
    neuron_path, edge_path = _resolve(recipe, recipe["neurons"]), _resolve(recipe, recipe["edges"])
    table = read_table(neuron_path, recipe["neurons"].get("member"), recipe["neurons"].get("format"))
    report = {}
    rows = _neurons(recipe, table, report)
    report = {"neuron_rows": len(rows), **report}
    ids = [r["id"].strip() for r in rows]
    seen, repeated = set(), []
    for i in ids:
        if i in seen:
            repeated.append(i)
        seen.add(i)
    if repeated:
        raise RecipeError(f"Neuron IDs must be unique; {len(repeated)} repeat, such as {', '.join(repeated[:5])}.")
    pre_ids, post_ids, weight = _edges(recipe, edge_path)
    report["edge_rows"] = len(pre_ids)
    weight = np.asarray(weight, dtype=np.float64)
    bad = ~np.isfinite(weight) | (weight <= 0)
    if bad.any():
        k = int(np.flatnonzero(bad)[0])
        raise RecipeError(f"{int(bad.sum())} edges have a weight that is not a positive number, such as "
                           f"{weight[k]!r} ({pre_ids[k]} → {post_ids[k]}). Weights are synapse counts of at least 1.")
    if (weight != np.round(weight)).any() or (weight < 1).any():
        k = int(np.flatnonzero((weight != np.round(weight)) | (weight < 1))[0])
        raise RecipeError(f"Weights must be whole synapse counts, and {weight[k]!r} ({pre_ids[k]} → {post_ids[k]}) is not. "
                           "Format 3 does not support region-level, normalised or fractional weights: synapse "
                           "thresholds, the explorer and the spiking weights all count synapses.")
    index = {i: k for k, i in enumerate(ids)}
    pre_ids = [str(p).strip() for p in pre_ids]
    post_ids = [str(p).strip() for p in post_ids]
    unlisted = sorted({p for p in pre_ids + post_ids if p not in index})
    policy = recipe.get("unlisted_neurons", "error")
    report["unlisted_neurons"] = {"count": len(unlisted), "policy": policy}
    if unlisted:
        if policy == "error":
            raise RecipeError(f"{len(unlisted)} neurons in the edge table are not in the neuron table, such as "
                               f"{', '.join(unlisted[:5])}. Set unlisted_neurons to drop their edges or keep them "
                               "as neurons with the missing cell type and side.")
        if policy == "keep":
            for i in unlisted:
                index[i] = len(rows)
                rows.append({"id": i, "side": "", "cell_type": "", "full_type": "", "super_class": "", "cell_class": "",
                             "transmitter": "", "matched": ""})
                ids.append(i)
        else:
            keep = [k for k, (a, b) in enumerate(zip(pre_ids, post_ids)) if a in index and b in index]
            report["unlisted_neurons"]["edges_dropped"] = len(pre_ids) - len(keep)
            pre_ids, post_ids, weight = [pre_ids[k] for k in keep], [post_ids[k] for k in keep], weight[keep]
    pre = np.array([index[p] for p in pre_ids], dtype=np.int64)
    post = np.array([index[p] for p in post_ids], dtype=np.int64)
    n = len(rows)
    key = pre * n + post
    unique, inverse = np.unique(key, return_inverse=True)
    duplicates = len(key) - len(unique)
    if duplicates and recipe.get("duplicates", "sum") == "error":
        raise RecipeError(f"{duplicates} edges repeat a neuron pair; set duplicates to sum to add them up.")
    counts = np.bincount(inverse, weights=weight).round().astype(np.int64)
    pre, post = (unique // n).astype(np.int64), (unique % n).astype(np.int64)
    report["duplicate_edges_summed"] = int(duplicates)
    loops = pre == post
    report["self_loops"] = {"count": int(loops.sum()), "synapses": int(counts[loops].sum()),
                            "policy": recipe.get("self_loops", "keep")}
    if recipe.get("self_loops", "keep") == "drop":
        pre, post, counts = pre[~loops], post[~loops], counts[~loops]
    # Missing values, handled only as the recipe says.
    for field, option in (("cell_type", "missing_cell_type"), ("side", "missing_side")):
        empty = [k for k, r in enumerate(rows) if not r[field]]
        report[f"missing_{field}"] = len(empty)
        if empty:
            if not recipe.get(option):
                raise RecipeError(f"{len(empty)} neurons have no {field.replace('_', ' ')} (such as {ids[empty[0]]}). "
                                   f"Set {option} to the value to use for them.")
            for k in empty:
                rows[k][field] = recipe[option]
    long = sorted({r["cell_type"] for r in rows if len(r["cell_type"]) > TYPE_NAME_LIMIT})
    if long:
        raise RecipeError(f"{len(long)} cell type names are longer than {TYPE_NAME_LIMIT} characters, the limit of "
                          f"interventions and the API, such as {long[0][:60]!r}…. Shorten them with "
                          "neurons.cell_type_split and cell_type_max_parts, or choose other columns.")
    fulls = {}
    for r in rows:
        fulls.setdefault(r["cell_type"], set()).add(r["full_type"] or r["cell_type"])
    report["cell_types_merging_annotations"] = sum(len(v) > 1 for v in fulls.values())
    odd = sorted({r["side"] for r in rows} - set(SIDES))
    if odd:
        raise RecipeError(f"Sides are {', '.join(SIDES)}; map {', '.join(odd)} with neurons.side_values.")
    if "transmitter_table" in report:  # neurons (after unlisted ones are added) by the column that gave the transmitter
        matched = [r["matched"] for r in rows]
        report["transmitter_table"]["neurons_matched"] = {c: matched.count(c) for c in report["transmitter_table"]["columns"]}
        report["transmitter_table"]["neurons_unmatched"] = matched.count("")
    number_ids, names = _whole_ids(ids, bool(recipe.get("number_ids")))
    transmitters, sign_rule = _signs(recipe, [r["transmitter"] for r in rows])
    lookups, columns = {}, {}
    for field, values in (("cell_type", [r["cell_type"] for r in rows]), ("super_class", [r["super_class"] for r in rows]),
                          ("cell_class", [r["cell_class"] for r in rows]), ("transmitter", transmitters),
                          ("side", [r["side"] for r in rows])):
        lookups[field] = sorted(set(values))
        position = {v: k for k, v in enumerate(lookups[field])}
        columns[field] = np.array([position[v] for v in values], dtype=np.int32)
    defaults = dict(recipe.get("defaults", {}))
    body = defaults.pop("body", "none")
    readout = defaults.pop("readout_types", [])
    spec = defaults.pop("input", None)
    suggested = defaults.pop("suggested_parameters", None)
    if defaults:
        raise RecipeError(f"Unknown defaults: {', '.join(defaults)}.")
    type_names = np.array(lookups["cell_type"], dtype=object)[columns["cell_type"]]
    sides = np.array([r["side"] for r in rows], dtype=object)
    for t in readout:
        if not {"left", "right"} <= set(sides[type_names == t]):
            raise RecipeError(f"Readout type {t} needs neurons on both sides.")
    start = np.zeros(n, dtype=bool)
    if spec is not None:
        if "super_class" in spec:
            start = np.array([r["super_class"] == spec["super_class"] for r in rows])
        else:
            missing = [t for t in spec.get("cell_types", []) if t not in lookups["cell_type"]]
            if missing or not spec.get("cell_types"):
                raise RecipeError(f"The default input names cell types the circuit lacks: {', '.join(missing) or 'none given'}.")
            start = np.isin(type_names, spec["cell_types"])
        if not start.any():
            raise RecipeError(f"The default input {spec} has no neurons.")
    hop = _hops(n, pre, post, np.flatnonzero(start))
    sources = _sources(recipe, neuron_path, edge_path)
    if recipe["neurons"].get("transmitter_table"):
        nt = recipe["neurons"]["transmitter_table"]
        sources.append({**file_record(transmitter_table_path(recipe)), "role": "transmitter table",
                        "license": nt.get("license", recipe["license"]),
                        **({"citation": nt["citation"]} if nt.get("citation") else {})})
    report["neurons"], report["connections"], report["synapses"] = n, int(len(counts)), int(counts.sum())
    header = {
        "format": "digitalfly-circuit", "version": 3, "name": recipe["title"], "species": recipe["species"],
        "kind": "Data-derived structure from an imported wiring table: identities, types, sides and synapse counts. "
                "Signs follow the file's sign rule; gains and dynamics are runtime assumptions of the model.",
        "provenance": {
            "dataset": recipe["dataset"], "release": recipe["release"], "specimen": recipe["specimen"],
            "coverage": recipe["coverage"], "license": recipe["license"],
            "non_commercial": bool(recipe.get("non_commercial", False)),
            "attribution": recipe.get("attribution") or "; ".join(recipe["citations"]),
            "citations": recipe["citations"], "sources": sources,
            "build": {"script": "scripts/import_connectome.py", "command": list(command or []), "recipe": recipe["name"],
                      "importer": "digitalfly.data.importer", "synapse_threshold": 1, "hops": None,
                      "neuron_cap": None, "whole_brain": False, "seeds": [], "numpy": np.__version__},
            "seeds": [],
            "counts": {"neurons": n, "connections": int(len(counts)), "synapses": int(counts.sum()),
                       "cell_types": len(lookups["cell_type"])},
            "hop": ("synaptic steps from the default input (" + json.dumps(spec) + "), -1 where unreached"
                    if spec is not None else "none: the circuit has no default input, so every hop is -1"),
            "import_report": report,
            "notes": recipe.get("notes", []),
        },
        "sign_rule": sign_rule,
        "weights": {"unit": "synapses", "text": "Whole synapse counts as the source gives them"
                    + (", summed over repeated rows" if duplicates else "") + "."},
        "defaults": {"body": body, "readout_types": readout, "input": spec,
                     **({"suggested_parameters": suggested,
                         "suggested_label": "engineered: suggested starting values, not fitted to data"}
                        if suggested is not None else {})},
        "lookups": lookups,
    }
    out_dir = Path(out_dir or OUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    fmt = fmt if fmt != "auto" else ("json" if len(counts) <= JSON_EDGE_LIMIT else "npz")
    path = out_dir / f"{name}.{fmt}"
    if fmt == "json":
        payload = {**header, "neurons": {"id": [str(i) for i in number_ids], **{k: v.tolist() for k, v in columns.items()},
                                         "hop": hop.tolist(), **({"name": names} if names else {})},
                   "edges": {"pre": pre.tolist(), "post": post.tolist(), "synapses": counts.tolist()}}
        _write_atomic(path, lambda handle: handle.write(json.dumps(payload, separators=(",", ":")).encode()))
    else:
        _write_atomic(path, lambda handle: np.savez_compressed(
            handle, header=np.array(json.dumps(header)), neuron_id=np.array(number_ids, dtype=np.int64),
            **{f"neuron_{k}": v for k, v in columns.items()}, neuron_hop=hop.astype(np.int32),
            **({"neuron_name": np.array(names, dtype=str)} if names else {}),
            edge_pre=pre.astype(np.int32), edge_post=post.astype(np.int32),
            # A count above the int32 range is kept whole in int64, never wrapped.
            edge_synapses=counts.astype(np.int32 if counts.max(initial=0) <= np.iinfo(np.int32).max else np.int64)))
    for old in replaced:  # an earlier import of this name in the other format
        if old != path:
            old.unlink(missing_ok=True)
    raw = path.read_bytes()
    return {"name": name, "path": str(path), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "neurons": n, "connections": int(len(counts)), "synapses": int(counts.sum()),
            "cell_types": len(lookups["cell_type"]), "sign_rule": sign_rule["basis"], "body": body, "report": report,
            "replaced": [p.name for p in replaced]}


def _sources(recipe: dict, *paths: Path) -> list[dict]:
    """Every input file with its size and SHA-256, and the download record it came from when there is one."""
    records = downloads()
    by_file = {}
    for record in records.values():
        for member in record.get("members", []):
            by_file[member["save_as"]] = record
        by_file.setdefault(record.get("save_as", record["name"]), record)
    out = []
    for path in dict.fromkeys(paths):
        item = file_record(path)
        record = by_file.get(Path(path).name)
        if record is not None:
            item.update({k: record[k] for k in ("name", "url", "release", "license", "provider", "retrieved_utc")
                         if k in record})
        else:
            item["license"] = recipe["license"]
        out.append(item)
    for spec in (recipe["neurons"], recipe["edges"]):
        if spec.get("member"):
            for item in out:
                if item["file"] == Path(_resolve(recipe, spec)).name:
                    inner = _open_bytes(_resolve(recipe, spec), spec["member"])
                    item.setdefault("members", []).append({"member": spec["member"], "bytes": len(inner),
                                                           "sha256": hashlib.sha256(inner).hexdigest()})
    return out


def _write_atomic(path: Path, write):
    part = path.with_name(f".{path.name}.{uuid.uuid4().hex[:12]}.{os.getpid()}.part")
    try:
        with part.open("xb") as handle:
            write(handle)
        os.replace(part, path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


# ------------------------------------------------------------------------------------------------------- fetching

def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def verify_file(path: Path, record: dict) -> list[str]:
    raw = Path(path).read_bytes()
    problems = []
    if record.get("bytes") is not None and len(raw) != record["bytes"]:
        problems.append(f"{len(raw)} bytes instead of {record['bytes']}")
    if record.get("sha256") and _sha256(raw) != record["sha256"]:
        problems.append("SHA-256 differs")
    return problems


def fetch(name: str, cache: Path | None = None, log=print, download=None) -> list[Path]:
    """Download a record of data/connectomes/downloads.json into .cache/connectomes/<folder>/, checked by size and
    SHA-256. A record with `members` is a zip bundle (such as Europe PMC's supplementary files, rebuilt on every
    request, so the bundle itself has no fixed hash): the listed members are taken out and each is checked against
    its own size and hash; the bundle is then deleted. Nothing is downloaded when verified copies are present."""
    records = downloads()
    if name not in records:
        raise RecipeError(f"No download named {name}; the records are {', '.join(records) or 'none'}.")
    record = records[name]
    folder = Path(cache or CACHE) / record["folder"]
    targets = [(m, folder / m["save_as"]) for m in record.get("members", [])] or [(record, folder / record["save_as"])]
    unchecked = [r.get("save_as", name) for r, _ in targets if not r.get("sha256") or r.get("bytes") is None]
    if unchecked:  # verify_file passes a record without them, so such a record is refused outright
        raise RecipeError(f"The download record {name} gives no size or SHA-256 for {', '.join(unchecked)}. Nothing is "
                          "fetched without both.")
    if all(p.is_file() and not verify_file(p, r) for r, p in targets):
        for _, p in targets:
            log(f"{p} is present and verified.")
        return [p for _, p in targets]
    for r, p in targets:
        if p.is_file() and verify_file(p, r):
            raise RecipeError(f"{p} does not match its record ({'; '.join(verify_file(p, r))}). Delete it to fetch again.")
    if download is None:
        from digitalfly.data.downloads import download
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / f".{name}.part"
    size = record.get("bytes")
    if size is not None and size > MAX_DOWNLOAD:
        raise RecipeError(f"{name} is {size / 1e6:.0f} MB, above the {MAX_DOWNLOAD / 1e6:.0f} MB limit for connectome downloads.")
    log(f"Downloading {name} from {record['url']}" + (f" ({size / 1e6:.1f} MB)" if size else "")
        + (" (the server builds the bundle on request; this can take a few minutes)" if record.get("members") else "") + " …")
    if record.get("members"):
        part.unlink(missing_ok=True)  # a rebuilt bundle cannot be resumed
    # A bundle is built before the first byte arrives, so allow the server longer than usual to start answering.
    download(record["url"], part, size, agent="digitalfly-import-connectome", timeout=600 if record.get("members") else 120)
    if part.stat().st_size > MAX_DOWNLOAD:
        part.unlink()
        raise RecipeError(f"{name} was larger than {MAX_DOWNLOAD / 1e6:.0f} MB; nothing was kept.")
    try:
        if not record.get("members"):
            problems = verify_file(part, record)
            if problems:
                raise RecipeError(f"The download does not match its record ({'; '.join(problems)}); nothing was kept.")
            part.rename(targets[0][1])
        else:
            try:
                archive = zipfile.ZipFile(part)
            except zipfile.BadZipFile:
                raise RecipeError(f"{record['url']} did not answer with a zip archive; nothing was kept.") from None
            with archive:
                for member, path in targets:
                    try:
                        raw = archive.read(member["member"])
                    except KeyError:
                        raise RecipeError(f"The bundle has no {member['member']}; nothing was kept.") from None
                    if len(raw) != member["bytes"] or _sha256(raw) != member["sha256"]:
                        raise RecipeError(f"{member['member']} in the bundle does not match its record "
                                           f"({len(raw)} bytes, SHA-256 {_sha256(raw)[:12]}…); nothing was kept.")
                    path.write_bytes(raw)
    finally:
        part.unlink(missing_ok=True)
    for _, p in targets:
        log(f"Saved and verified {p}.")
    return [p for _, p in targets]


def recipe_from_flags(args) -> dict:
    """A recipe from scripts/import_connectome.py's `table` flags."""
    def column_list(text):
        return [c.strip() for c in text.split("+")] if text and "+" in text else text
    recipe = {
        "format": RECIPE_FORMAT, "version": 1, "name": args.name, "title": args.title or args.name,
        "species": args.species, "specimen": args.specimen, "dataset": args.dataset, "release": args.release,
        "coverage": args.coverage, "license": args.license, "citations": args.citation,
        "neurons": {k: v for k, v in {"file": str(Path(args.neurons).resolve()), "id": args.id_column,
                                      "cell_type": column_list(args.cell_type_column), "side": args.side_column,
                                      "super_class": args.super_class_column, "cell_class": args.cell_class_column,
                                      "transmitter": args.transmitter_column, "sign": args.sign_column}.items() if v},
        "edges": {k: v for k, v in {"file": str(Path(args.edges).resolve()), "layout": args.edge_layout,
                                    "pre": args.pre_column, "post": args.post_column,
                                    "weight": args.weight_column}.items() if v},
        "unlisted_neurons": args.unlisted_neurons, "duplicates": args.duplicates, "self_loops": args.self_loops,
        "number_ids": args.number_ids,
        "defaults": {"body": "none", **({"input": {"super_class": args.input_super_class}} if args.input_super_class else {})},
    }
    for key in ("missing_cell_type", "missing_side"):
        if getattr(args, key):
            recipe[key] = getattr(args, key)
    if args.signs:
        recipe["signs"] = json.loads(Path(args.signs).read_text()) if Path(args.signs).is_file() else json.loads(args.signs)
    return recipe


def describe(summary: dict) -> str:
    r = summary["report"]
    loops = r["self_loops"]
    lines = [f"Wrote {summary['path']} ({summary['bytes']:,} bytes, SHA-256 {summary['sha256'][:12]}…).",
             f"{summary['neurons']:,} neurons, {summary['connections']:,} connections, {summary['synapses']:,} synapses, "
             f"{summary['cell_types']:,} cell types. Sign rule: {summary['sign_rule']}. Body: {summary['body']}.",
             f"Checks: {r['duplicate_edges_summed']:,} repeated edges summed; {loops['count']:,} self-loops "
             f"({loops['synapses']:,} synapses, {loops['policy']}); {r['unlisted_neurons']['count']:,} neurons only in the "
             f"edge table ({r['unlisted_neurons']['policy']}); {r['missing_cell_type']:,} without a cell type and "
             f"{r['missing_side']:,} without a side (filled as the recipe says)."]
    if "transmitter_table" in r:
        t = r["transmitter_table"]
        lines.append(f"Transmitter table {t['file']} ({t['rows']:,} rows): "
                     + ", ".join(f"{v:,} neurons by {c}" for c, v in t["neurons_matched"].items())
                     + f", {t['neurons_unmatched']:,} unmatched (sign rule's missing value)"
                     + (f"; {len(t['rows_deciding_no_neuron'])} rows decided no neuron" if t["rows_deciding_no_neuron"] else "")
                     + ".")
    if summary.get("replaced"):
        lines.append(f"Replaced the earlier import {', '.join(summary['replaced'])}.")
    return "\n".join(lines)


__all__ = ["build", "fetch", "load_recipe", "check_recipe", "read_table", "read_matrix", "RecipeError"]
