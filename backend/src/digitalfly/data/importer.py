"""Turn a neuron table and an edge table of any animal into a Connectarium circuit (format 3).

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
A table or matrix may also be one variable of a MATLAB file (format "mat", read with SciPy; `variable` is the path to it
through structs and cells, such as ["S", "Matrices", [0, 4]], and a table names its `columns`). A matrix with
`"labels": "order"` has no ID row or column: its row and column k are the neuron table's row k.

Relative weights (format 4, `"weights": {"unit": "relative", "quantity": ...}` in the recipe): real numbers above 0
between nodes such as brain regions, for example streamline counts or fibre densities. They are never rounded or read
as synapse counts. `weights.direction` "undirected" turns each pair into two directed connections of the same weight
(a full matrix must then be symmetric, and a list may not give a pair in both orders). The import reports asymmetry,
the diagonal (self-connections), nodes without inputs or outputs and the range of the weights. Negative, zero and
non-finite weights are refused. Such a circuit has no body.

Node positions (optional, `"positions"` in the recipe): three numbers per node in millimetres in a named coordinate
space, from three neuron-table columns or a table of numbers in the neuron table's order. Only a recipe with positions
writes them, so every other import is unchanged. Only the geometry null family reads them.
"""
from collections import deque
import csv
import hashlib
import io
import json
import math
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
WEIGHT_UNITS = ("synapses", "relative")  # a recipe's weights.unit: synapse counts (format 3) or relative weights (4)
DIRECTIONS = ("directed", "undirected")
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


def _mat_variable(raw: bytes, variable, name: str):
    """One variable of a MATLAB v4-v7.2 file, reached through struct fields (texts) and cell or array indices (lists)."""
    import scipy.io
    try:
        value = scipy.io.loadmat(io.BytesIO(raw))
    except NotImplementedError:
        raise RecipeError(f"{name} is a MATLAB v7.3 (HDF5) file, which needs h5py. Save it as v7 or export CSV.") from None
    except (ValueError, TypeError, OSError) as exc:
        raise RecipeError(f"{name} is not a readable MATLAB file: {exc}") from None
    if not isinstance(variable, list) or not variable or not isinstance(variable[0], str):
        raise RecipeError('A MATLAB table or matrix needs "variable": a list that starts with the variable name, then '
                          'struct fields (texts) and indices (lists of numbers).')
    for step in variable:
        while isinstance(value, np.ndarray) and value.dtype == object and value.size == 1:
            value = value.flat[0]  # a 1 × 1 cell holds one value
        try:
            if isinstance(step, str):
                if isinstance(value, dict):
                    value = value[step]
                elif isinstance(value, np.ndarray) and value.dtype.names and step in value.dtype.names:
                    value = value[step]
                    if value.size == 1:
                        value = value.flat[0]
                else:
                    raise KeyError(step)
            else:
                value = value[tuple(int(i) for i in step)]
        except (KeyError, IndexError, TypeError, ValueError):
            raise RecipeError(f"{name} has nothing at {step!r} on the path {variable}.") from None
    while isinstance(value, np.ndarray) and value.dtype == object and value.size == 1 and value.ndim and \
            isinstance(value.flat[0], np.ndarray):
        value = value.flat[0]
    return value


def _mat_text(cell) -> str:
    """A MATLAB cell or array element as text: strings stripped (trailing line ends too), one-element arrays opened."""
    while isinstance(cell, np.ndarray):
        if cell.size == 0:
            return ""
        if cell.size != 1:
            raise RecipeError("A MATLAB table cell holds more than one value.")
        cell = cell.flat[0]
    if isinstance(cell, (float, np.floating)) and float(cell).is_integer():
        return str(int(cell))
    return str(cell).strip()


def read_mat_table(path, variable, columns) -> dict[str, list[str]]:
    """A MATLAB array (rows × columns, of cells, texts or numbers) as named text columns."""
    if not isinstance(columns, list) or not columns or not all(isinstance(c, str) and c for c in columns):
        raise RecipeError("A table from a MATLAB file names its columns: \"columns\": [names, in order].")
    array = _mat_variable(Path(path).read_bytes(), variable, Path(path).name)
    array = np.asarray(array, dtype=object)
    if array.ndim == 1:
        array = array.reshape(-1, 1)
    if array.ndim != 2 or array.shape[1] != len(columns):
        raise RecipeError(f"The MATLAB table at {variable} has shape {array.shape}, not rows × {len(columns)} columns.")
    return {name: [_mat_text(array[k, j]) for k in range(array.shape[0])] for j, name in enumerate(columns)}


def read_square(path, member: str | None = None, fmt: str | None = None, variable=None) -> np.ndarray:
    """A square matrix of numbers without ID labels: a MATLAB variable, or a CSV/TSV of numbers only."""
    if (fmt or "").lower() == "mat":
        values = _mat_variable(_open_bytes(Path(path), member), variable, Path(path).name)
        try:
            matrix = np.asarray(values, dtype=np.float64)
        except (TypeError, ValueError):
            raise RecipeError(f"The MATLAB variable at {variable} is not a matrix of numbers.") from None
    else:
        text = _open_bytes(Path(path), member).decode("utf-8-sig")
        delimiter = "\t" if _format(Path(path), member, fmt) == "tsv" else ","
        rows = [r for r in csv.reader(io.StringIO(text), delimiter=delimiter) if r]
        try:
            matrix = np.array([[float(v) for v in r] for r in rows], dtype=np.float64)
        except ValueError:
            raise RecipeError(f"{Path(path).name} holds a value that is not a number (a matrix with \"labels\": "
                              "\"order\" has no ID row or column).") from None
    if matrix.ndim != 2 or matrix.shape[0] != matrix.shape[1]:
        raise RecipeError(f"The matrix has shape {matrix.shape}; it must be square.")
    return matrix


def read_numbers(path, member: str | None = None, fmt: str | None = None, variable=None) -> np.ndarray:
    """A table of numbers without labels, rows × columns: a MATLAB variable, or a CSV/TSV of numbers only."""
    if (fmt or "").lower() == "mat":
        try:
            values = np.asarray(_mat_variable(_open_bytes(Path(path), member), variable, Path(path).name), dtype=np.float64)
        except (TypeError, ValueError):
            raise RecipeError(f"The MATLAB variable at {variable} is not a table of numbers.") from None
    else:
        text = _open_bytes(Path(path), member).decode("utf-8-sig")
        delimiter = "\t" if _format(Path(path), member, fmt) == "tsv" else ","
        try:
            values = np.array([[float(v) for v in r] for r in csv.reader(io.StringIO(text), delimiter=delimiter) if r],
                              dtype=np.float64)
        except ValueError:
            raise RecipeError(f"{Path(path).name} holds a value that is not a number, or rows of different lengths.") from None
    if values.ndim != 2:
        raise RecipeError(f"The table of numbers has shape {values.shape}; it must be rows × columns.")
    return values


def _positions(recipe: dict, table: dict, n: int, report: dict) -> tuple[np.ndarray, Path | None]:
    """(n × 3 node positions in mm, the file they came from when it is not the neuron table) from recipe["positions"]:
    three neuron-table columns, or a table of numbers whose row k is the neuron table's row k. Refused unless every node
    has three finite numbers. The report gives the range and the pairs of nodes at one position."""
    spec, path = recipe["positions"], None
    if spec.get("columns"):
        try:
            values = np.array([[float(v) for v in _column(table, c, "neuron")] for c in spec["columns"]], dtype=np.float64).T
        except ValueError:
            raise RecipeError(f"The position columns {', '.join(spec['columns'])} hold a value that is not a number.") from None
    else:
        path = _resolve(recipe, spec)
        values = read_numbers(path, spec.get("member"), spec.get("format"), spec.get("variable"))
    if values.shape != (n, 3):
        raise RecipeError(f"The positions are a table of shape {values.shape}; they need one row of three numbers (x, y, "
                          f"z in mm) for each of the {n} rows of the neuron table, in its order.")
    if not np.isfinite(values).all():
        k = int(np.flatnonzero(~np.isfinite(values).all(axis=1))[0])
        raise RecipeError(f"The position of neuron-table row {k + 2} is not three finite numbers.")
    from digitalfly.neural.connectome import POSITION_LIMIT, POSITION_RANGE
    if (np.abs(values) > POSITION_LIMIT).any():
        k = int(np.flatnonzero((np.abs(values) > POSITION_LIMIT).any(axis=1))[0])
        raise RecipeError(f"The position of neuron-table row {k + 2} is out of range. Positions are {POSITION_RANGE}, "
                          "so that every distance between nodes can be computed.")
    from scipy.spatial.distance import pdist
    distance = pdist(values) if n <= 3000 else None  # every pair, for the report (skipped for large tables)
    upper = distance if distance is not None else np.array([])
    report["positions"] = {"nodes": n, "unit": "mm", "space": spec["space"],
                           "min": values.min(axis=0).tolist() if n else None,
                           "max": values.max(axis=0).tolist() if n else None,
                           **({"pairs_at_one_position": int((upper == 0).sum()),
                               "nearest_pair_mm": float(upper.min()) if upper.size else None,
                               "farthest_pair_mm": float(upper.max()) if upper.size else None} if distance is not None else {})}
    return values, path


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
    if name.startswith("edit-"):  # reserved for edited brains (digitalfly.edits), so an import is never taken for one
        raise RecipeError(f"{name!r} starts with edit-, which is kept for edited brains. Choose another name.")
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
    if edges.get("labels", "ids") not in ("ids", "order") or (edges.get("labels") == "order" and edges.get("layout") != "matrix"):
        raise RecipeError('edges.labels is "ids" (a matrix with an ID row and column) or "order" (a matrix without '
                          "them, in the neuron table's order); it applies to matrices only.")
    if (neurons.get("format") or "").lower() == "mat" and neurons.get("layout", "rows") != "rows":
        raise RecipeError("A neuron table from a MATLAB file has one row per neuron (layout rows).")
    weights = recipe.get("weights")
    if weights is not None:
        if not isinstance(weights, dict) or weights.get("unit", "synapses") not in WEIGHT_UNITS:
            raise RecipeError(f"weights.unit is one of {', '.join(WEIGHT_UNITS)}.")
        if weights.get("unit", "synapses") == "synapses" and set(weights) - {"unit"}:
            raise RecipeError("Synapse counts take no other weights settings; direction and quantity are for "
                              '"unit": "relative".')
    if relative(recipe):
        if not isinstance(weights.get("quantity"), str) or not weights["quantity"].strip():
            raise RecipeError("Relative weights need weights.quantity: what each weight is, such as \"fibre density "
                              "(streamlines normalised by region surface and length), group consensus\".")
        if weights.get("direction", "directed") not in DIRECTIONS:
            raise RecipeError(f"weights.direction is one of {', '.join(DIRECTIONS)}.")
        unknown = set(weights) - {"unit", "quantity", "direction", "text"}
        if unknown:
            raise RecipeError(f"Unknown weights settings: {', '.join(sorted(unknown))}.")
        if defaults.get("body", "none") != "none":
            raise RecipeError("A circuit with relative weights has no body: the fly body's readout and gains were set "
                              "for synapse counts.")
        if suggested is not None and (suggested.get("dynamics") == "spiking" or suggested.get("synapse_threshold", 1) != 1):
            raise RecipeError("Relative weights run with rate dynamics and no synapse threshold: suggest neither "
                              "spiking dynamics nor a synapse_threshold other than 1.")
    positions = recipe.get("positions")
    if positions is not None:
        if not isinstance(positions, dict) or positions.get("unit") != "mm" \
                or not isinstance(positions.get("space"), str) or not positions["space"].strip():
            raise RecipeError('positions needs "unit": "mm" and "space", the coordinate space the positions are in.')
        if bool(positions.get("columns")) == bool(positions.get("file")):
            raise RecipeError("positions gives either columns (three columns of the neuron table, x, y and z) or a file "
                              "(a table of three numbers per row in the neuron table's order), not both or neither.")
        columns = positions.get("columns")
        if columns is not None and (not isinstance(columns, list) or len(columns) != 3
                                    or not all(isinstance(c, str) and c for c in columns)):
            raise RecipeError("positions.columns names three neuron-table columns: x, y and z.")
        unknown = set(positions) - {"unit", "space", "text", "columns", "file", "member", "format", "variable"}
        if unknown:
            raise RecipeError(f"Unknown positions settings: {', '.join(sorted(unknown))}.")
        if neurons.get("layout", "rows") != "rows":
            raise RecipeError("Node positions need one neuron-table row per neuron (layout rows).")
        if recipe.get("unlisted_neurons", "error") == "keep":
            raise RecipeError("Node positions cover the neuron table only, so unlisted_neurons cannot be keep.")
    return recipe


def relative(recipe: dict) -> bool:
    """Whether a recipe's weights are relative (a format-4 circuit) rather than synapse counts."""
    return (recipe.get("weights") or {}).get("unit", "synapses") == "relative"


def table_path(recipe: dict, file) -> Path:
    """Where a table file is looked for: absolute, or in the download cache, or else next to the recipe (a table
    committed with it)."""
    path = Path(file)
    if path.is_absolute():
        return path
    cached, beside = CACHE / path, Path(recipe.get("_folder") or RECIPES) / path
    return beside if not cached.is_file() and beside.is_file() else cached


def _resolve(recipe: dict, spec: dict) -> Path:
    path = table_path(recipe, _need(spec, "file"))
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
            ident = " ".join(_column(table, c, "neuron")[k] for c in spec["id"]) if isinstance(spec["id"], list) \
                else _column(table, spec["id"], "neuron")[k]  # a list of columns joins them, such as name and side
            rows.append({"id": ident, "side": spec.get("side_values", {}).get(side, side),
                         **common})
    return rows


def _edges(recipe: dict, path: Path, ids: list[str]):
    spec = recipe["edges"]
    if spec.get("layout", "list") == "matrix" and spec.get("labels") == "order":
        matrix = read_square(path, spec.get("member"), spec.get("format"), spec.get("variable"))
        if matrix.shape[0] != len(ids):
            raise RecipeError(f"The matrix has {matrix.shape[0]} rows and the neuron table {len(ids)}; with \"labels\": "
                              "\"order\" row k of the matrix is row k of the neuron table, so they must match.")
        pre, post = np.nonzero(matrix != 0)  # NaN is not 0, so a NaN cell is kept and refused with the weights
        return [ids[i] for i in pre], [ids[j] for j in post], matrix[pre, post].tolist()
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


def _undirected(recipe: dict, pre: list[str], post: list[str], weight: np.ndarray, report: dict):
    """Relative weights: an undirected source becomes two directed connections per pair. A matrix must be symmetric
    (it holds both already); a list may not give a pair in both orders (it would count twice)."""
    direction = recipe["weights"].get("direction", "directed")
    report["direction"] = direction
    if direction != "undirected":
        return pre, post, weight
    if recipe["edges"].get("layout", "list") == "matrix":
        given = {(a, b): w for a, b, w in zip(pre, post, weight.tolist())}
        odd = [(a, b) for (a, b), w in given.items() if a != b and not math.isclose(given.get((b, a), 0.), w, rel_tol=1e-9)]
        if odd:
            a, b = odd[0]
            raise RecipeError(f"weights.direction is undirected, but the matrix is not symmetric in {len(odd)} cells, "
                              f"such as {a} → {b} = {given[(a, b)]!r} and {b} → {a} = {given.get((b, a), 0.)!r}. Give a "
                              "symmetric matrix, or set direction to directed to keep the two directions as they are.")
        report["undirected"] = "a symmetric matrix: each pair is already two directed connections"
        return pre, post, weight
    pairs = set(zip(pre, post))
    both = sorted((a, b) for a, b in pairs if a < b and (b, a) in pairs)
    if both:
        raise RecipeError(f"weights.direction is undirected, but {len(both)} pairs are listed in both orders, such as "
                          f"{both[0][0]} and {both[0][1]}; each would count twice. List each pair once, or set "
                          "direction to directed.")
    mirror = [k for k, (a, b) in enumerate(zip(pre, post)) if a != b]
    report["undirected"] = f"an edge list: each of {len(mirror):,} pairs added in the reverse direction too"
    return pre + [post[k] for k in mirror], post + [pre[k] for k in mirror], np.concatenate([weight, weight[mirror]])


def _relative_report(pre: np.ndarray, post: np.ndarray, weight: np.ndarray, n: int, ids: list[str]) -> dict:
    """The checks a relative-weight import reports: asymmetry, nodes without inputs or outputs, the weight range."""
    key = pre * n + post
    lookup = dict(zip(key.tolist(), weight.tolist()))
    off = pre != post
    reverse = [lookup.get(int(b) * n + int(a)) for a, b in zip(pre[off], post[off])]
    missing = sum(r is None for r in reverse)
    differ = [abs(w - r) / max(w, r) for w, r in zip(weight[off].tolist(), reverse) if r is not None and w != r]
    outs, ins = np.bincount(pre, minlength=n), np.bincount(post[off], minlength=n)
    outs_off = np.bincount(pre[off], minlength=n)

    def names(mask):
        return {"count": int(mask.sum()), "examples": [ids[i] for i in np.flatnonzero(mask)[:10]]}
    positive = weight[weight > 0]
    return {
        "asymmetry": {"connections_between_two_nodes": int(off.sum()), "without_the_reverse_connection": int(missing),
                      "reciprocal_with_a_different_weight": len(differ),
                      "largest_relative_difference": max(differ, default=0.)},
        "nodes_without_outputs": names(outs_off == 0), "nodes_without_inputs": names(ins == 0),
        "nodes_without_connections": names((outs == 0) & (np.bincount(post, minlength=n) == 0)),
        "weight_range": {"min": float(positive.min()) if positive.size else None,
                         "median": float(np.median(positive)) if positive.size else None,
                         "max": float(positive.max()) if positive.size else None,
                         "orders_of_magnitude": float(np.log10(positive.max() / positive.min())) if positive.size else None},
    }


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
        return header.get("format") == "digitalfly-circuit" and header.get("version") in (3, 4) \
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
    spec = recipe["neurons"]
    table = read_mat_table(neuron_path, spec.get("variable"), spec.get("columns")) \
        if (spec.get("format") or "").lower() == "mat" else read_table(neuron_path, spec.get("member"), spec.get("format"))
    report = {}
    rows = _neurons(recipe, table, report)
    report = {"neuron_rows": len(rows), **report}
    positions, position_path = _positions(recipe, table, len(rows), report) if recipe.get("positions") else (None, None)
    ids = [r["id"].strip() for r in rows]
    seen, repeated = set(), []
    for i in ids:
        if i in seen:
            repeated.append(i)
        seen.add(i)
    if repeated:
        raise RecipeError(f"Neuron IDs must be unique; {len(repeated)} repeat, such as {', '.join(repeated[:5])}.")
    pre_ids, post_ids, weight = _edges(recipe, edge_path, ids)
    report["edge_rows"] = len(pre_ids)
    weight = np.asarray(weight, dtype=np.float64)
    is_relative = relative(recipe)
    bad = ~np.isfinite(weight) | (weight <= 0)
    if bad.any():
        k = int(np.flatnonzero(bad)[0])
        if is_relative:
            raise RecipeError(f"{int(bad.sum())} edges have a weight that is not a finite number above 0, such as "
                              f"{weight[k]!r} ({pre_ids[k]} → {post_ids[k]}). Relative weights are real numbers above 0: "
                              "signs come from the sign rule, a 0 in a matrix means no connection, and an edge list "
                              "leaves such pairs out.")
        raise RecipeError(f"{int(bad.sum())} edges have a weight that is not a positive number, such as "
                           f"{weight[k]!r} ({pre_ids[k]} → {post_ids[k]}). Weights are synapse counts of at least 1.")
    if is_relative:
        pre_ids, post_ids, weight = _undirected(recipe, [str(p).strip() for p in pre_ids],
                                                [str(p).strip() for p in post_ids], weight, report)
    elif (weight != np.round(weight)).any() or (weight < 1).any():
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
    if is_relative:  # relative weights stay real numbers: summed, never rounded
        counts = np.bincount(inverse, weights=weight)
        from digitalfly.neural.connectome import MAX_TOTAL_WEIGHT, TOO_LARGE
        if not counts.sum() <= MAX_TOTAL_WEIGHT:
            raise RecipeError(TOO_LARGE.format(total=float(counts.sum())))
    else:
        counts = np.bincount(inverse, weights=weight).round().astype(np.int64)
    pre, post = (unique // n).astype(np.int64), (unique % n).astype(np.int64)
    report["duplicate_edges_summed"] = int(duplicates)
    loops = pre == post
    report["self_loops"] = {"count": int(loops.sum()), **({"weight": float(counts[loops].sum())} if is_relative else
                                                          {"synapses": int(counts[loops].sum())}),
                            "policy": recipe.get("self_loops", "keep")}
    if recipe.get("self_loops", "keep") == "drop":
        pre, post, counts = pre[~loops], post[~loops], counts[~loops]
    if is_relative:
        report.update(_relative_report(pre, post, counts, n, ids))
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
    sources = _sources(recipe, neuron_path, edge_path, *([position_path] if position_path else []))
    if recipe["neurons"].get("transmitter_table"):
        nt = recipe["neurons"]["transmitter_table"]
        sources.append({**file_record(transmitter_table_path(recipe)), "role": "transmitter table",
                        "license": nt.get("license", recipe["license"]),
                        **({"citation": nt["citation"]} if nt.get("citation") else {})})
    if is_relative:
        report["neurons"], report["connections"], report["total_weight"] = n, int(len(counts)), float(counts.sum())
    else:
        report["neurons"], report["connections"], report["synapses"] = n, int(len(counts)), int(counts.sum())
    amount = {"total_weight": float(counts.sum())} if is_relative else {"synapses": int(counts.sum())}
    header = {
        "format": "digitalfly-circuit", "version": 4 if is_relative else 3, "name": recipe["title"],
        "species": recipe["species"],
        "kind": ("Data-derived structure from an imported weight table: nodes (such as brain regions), types, sides "
                 "and relative weights, which are not synapse counts. Signs follow the file's sign rule; gains, the "
                 "weight scaling and dynamics are runtime assumptions of the model." if is_relative else
                 "Data-derived structure from an imported wiring table: identities, types, sides and synapse counts. "
                 "Signs follow the file's sign rule; gains and dynamics are runtime assumptions of the model."),
        "provenance": {
            "dataset": recipe["dataset"], "release": recipe["release"], "specimen": recipe["specimen"],
            "coverage": recipe["coverage"], "license": recipe["license"],
            "non_commercial": bool(recipe.get("non_commercial", False)),
            "attribution": recipe.get("attribution") or "; ".join(recipe["citations"]),
            "citations": recipe["citations"], "sources": sources,
            "build": {"script": "scripts/import_connectome.py", "command": list(command or []), "recipe": recipe["name"],
                      "importer": "digitalfly.data.importer", "synapse_threshold": None if is_relative else 1, "hops": None,
                      "neuron_cap": None, "whole_brain": False, "seeds": [], "numpy": np.__version__},
            "seeds": [],
            "counts": {"neurons": n, "connections": int(len(counts)), **amount, "cell_types": len(lookups["cell_type"])},
            "hop": (("connection steps" if is_relative else "synaptic steps") + " from the default input ("
                    + json.dumps(spec) + "), -1 where unreached"
                    if spec is not None else "none: the circuit has no default input, so every hop is -1"),
            "import_report": report,
            "notes": recipe.get("notes", []),
        },
        "sign_rule": sign_rule,
        "weights": ({"unit": "relative", "quantity": recipe["weights"]["quantity"],
                     "direction": recipe["weights"].get("direction", "directed"),
                     "text": recipe["weights"].get("text") or ("Relative weights as the source gives them, not synapse "
                                                               "counts and never rounded"
                                                               + (", summed over repeated rows" if duplicates else "") + ".")}
                    if is_relative else
                    {"unit": "synapses", "text": "Whole synapse counts as the source gives them"
                     + (", summed over repeated rows" if duplicates else "") + "."}),
        "defaults": {"body": body, "readout_types": readout, "input": spec,
                     **({"suggested_parameters": suggested,
                         "suggested_label": "engineered: suggested starting values, not fitted to data"}
                        if suggested is not None else {})},
        "lookups": lookups,
    }
    if positions is not None:  # only a recipe with positions adds them, so every other import stays as it was
        header["positions"] = {"unit": "mm", "space": recipe["positions"]["space"],
                               "text": recipe["positions"].get("text") or "Node positions as the source gives them.",
                               "label": "data-derived node positions, read only by the null families that keep geometry"}
    out_dir = Path(out_dir or OUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    fmt = fmt if fmt != "auto" else ("json" if len(counts) <= JSON_EDGE_LIMIT else "npz")
    path = out_dir / f"{name}.{fmt}"
    if fmt == "json":
        payload = {**header, "neurons": {"id": [str(i) for i in number_ids], **{k: v.tolist() for k, v in columns.items()},
                                         "hop": hop.tolist(), **({"name": names} if names else {}),
                                         **({"position": positions.tolist()} if positions is not None else {})},
                   "edges": {"pre": pre.tolist(), "post": post.tolist(), "synapses": counts.tolist()}}
        # allow_nan=False: a circuit file is strict JSON, never NaN or Infinity (weights and positions are checked above)
        _write_atomic(path, lambda handle: handle.write(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode()))
    else:
        _write_atomic(path, lambda handle: np.savez_compressed(
            handle, header=np.array(json.dumps(header, allow_nan=False)), neuron_id=np.array(number_ids, dtype=np.int64),
            **{f"neuron_{k}": v for k, v in columns.items()}, neuron_hop=hop.astype(np.int32),
            **({"neuron_name": np.array(names, dtype=str)} if names else {}),
            **({"neuron_position": positions} if positions is not None else {}),
            edge_pre=pre.astype(np.int32), edge_post=post.astype(np.int32),
            # A count above the int32 range is kept whole in int64, never wrapped; relative weights stay float64.
            edge_synapses=counts.astype(np.float64) if is_relative else
            counts.astype(np.int32 if counts.max(initial=0) <= np.iinfo(np.int32).max else np.int64)))
    for old in replaced:  # an earlier import of this name in the other format
        if old != path:
            old.unlink(missing_ok=True)
    raw = path.read_bytes()
    return {"name": name, "path": str(path), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "neurons": n, "connections": int(len(counts)), **amount,
            **({"weights": header["weights"]} if is_relative else {}),
            **({"positions": header["positions"]} if positions is not None else {}),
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
                                    "pre": args.pre_column, "post": args.post_column, "weight": args.weight_column,
                                    "labels": None if getattr(args, "matrix_labels", "ids") == "ids" else "order"}.items()
                  if v},
        "unlisted_neurons": args.unlisted_neurons, "duplicates": args.duplicates, "self_loops": args.self_loops,
        "number_ids": args.number_ids,
        "defaults": {"body": "none", **({"input": {"super_class": args.input_super_class}} if args.input_super_class else {})},
    }
    for key in ("missing_cell_type", "missing_side"):
        if getattr(args, key):
            recipe[key] = getattr(args, key)
    if getattr(args, "relative", None):  # format 4: relative weights
        recipe["weights"] = {"unit": "relative", "quantity": args.relative,
                             "direction": "undirected" if args.undirected else "directed"}
    elif getattr(args, "undirected", False):
        raise RecipeError("--undirected applies to relative weights (--relative); synapses are directed.")
    if args.signs:
        recipe["signs"] = json.loads(Path(args.signs).read_text()) if Path(args.signs).is_file() else json.loads(args.signs)
    return recipe


def _positions_line(r: dict) -> list[str]:
    if "positions" not in r:
        return []
    q = r["positions"]
    pairs = (f", {q['pairs_at_one_position']:,} pairs of nodes at one position, nearest pair {q['nearest_pair_mm']:.3g} mm "
             f"apart, farthest {q['farthest_pair_mm']:.3g} mm" if q.get("nearest_pair_mm") is not None else "")
    return [f"Node positions in mm ({q['space']}) for all {q['nodes']:,} nodes{pairs}."]


def describe(summary: dict) -> str:
    r = summary["report"]
    loops = r["self_loops"]
    if "weights" in summary:  # relative weights (format 4)
        a, w = r["asymmetry"], r["weight_range"]
        return "\n".join([
            f"Wrote {summary['path']} ({summary['bytes']:,} bytes, SHA-256 {summary['sha256'][:12]}…), circuit format 4.",
            f"{summary['neurons']:,} nodes, {summary['connections']:,} directed connections, total weight "
            f"{summary['total_weight']:.6g}, {summary['cell_types']:,} cell types. Weights are relative "
            f"({summary['weights']['quantity']}; {summary['weights']['direction']}), not synapse counts. Sign rule: "
            f"{summary['sign_rule']}. Body: {summary['body']}.",
            f"Weights from {w['min']:.3g} to {w['max']:.3g} (median {w['median']:.3g}, "
            f"{w['orders_of_magnitude']:.1f} orders of magnitude).",
            f"Checks: {r['duplicate_edges_summed']:,} repeated edges summed; {loops['count']:,} self-connections on the "
            f"diagonal (weight {loops['weight']:.4g}, {loops['policy']}); asymmetry: {a['without_the_reverse_connection']:,} "
            f"of {a['connections_between_two_nodes']:,} connections lack the reverse one and "
            f"{a['reciprocal_with_a_different_weight']:,} differ from it (largest relative difference "
            f"{a['largest_relative_difference']:.3g}); {r['nodes_without_outputs']['count']:,} nodes without outputs, "
            f"{r['nodes_without_inputs']['count']:,} without inputs, {r['nodes_without_connections']['count']:,} with "
            f"none; {r['unlisted_neurons']['count']:,} nodes only in the edge table ({r['unlisted_neurons']['policy']}); "
            f"{r['missing_cell_type']:,} without a cell type and {r['missing_side']:,} without a side."]
            + _positions_line(r) + ([f"Replaced the earlier import {', '.join(summary['replaced'])}."] if summary.get("replaced") else []))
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
    lines += _positions_line(r)
    if summary.get("replaced"):
        lines.append(f"Replaced the earlier import {', '.join(summary['replaced'])}.")
    return "\n".join(lines)


__all__ = ["build", "fetch", "load_recipe", "check_recipe", "read_table", "read_matrix", "RecipeError"]
