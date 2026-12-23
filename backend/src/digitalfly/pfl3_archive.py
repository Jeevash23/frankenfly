"""Numeric-only readers for a fixed set of two-color PFL3 recordings."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .maze import digest

MANIFEST = Path("data/recordings/pfl3-imaging.json")
CACHE = Path(".cache/recordings/compass2024/imaging")
EARLY = tuple(range(1, 6))
RESERVED = tuple(range(6, 11))
SESSIONS = {
    **{f"2022_07_01_{n:04d}": i // 2 + 1 for i, n in enumerate((2, 3, 4, 5, 6, 7, 9, 10, 11))},
    **{f"2022_07_03_{n:04d}": i // 2 + 6 for i, n in enumerate(range(1, 10))},
}
BALL = ("t", "heading", "side", "forw", "xstim", "stimid", "temp")
VOLUMES = ("t", "ps_c1_roi_1_F", "ps_c1_roi_2_F", "ps_c2_roi_1_F", "ps_c2_roi_2_F")
LABELS = {"abf": BALL, "im": VOLUMES}


def inventory(root: Path):
    source = json.loads((root / MANIFEST).read_text())
    table = {}
    for item in source["records"]:
        session = item["session"]
        fly = SESSIONS.get(session)
        name = Path(item["name"]).name
        stage = "development" if fly in EARLY else "reserved"
        if (not fly or item["fly"] != fly or item["phase"] != stage or name in table
                or name not in {f"{session}_{kind}.h5" for kind in LABELS}
                or not 1 <= item["rows"] < 1_000_000):
            raise ValueError("Unexpected PFL3 imaging session or split.")
        table[name] = item
    if len(table) != 36 or len({r["sha256"] for r in table.values()}) != 36:
        raise ValueError("Missing or duplicate PFL3 recording.")
    return table


def checked_table(path, item, fields, *, schema_only=False):
    """Do not deserialize pandas objects or follow HDF5 links."""
    try:
        import h5py
    except ImportError as exc:
        raise ValueError("Raw PFL3 development needs h5py from the optional NWB or vision environment.") from exc
    if (path.is_symlink() or not path.is_file() or path.stat().st_size != item["size"]
            or digest(path) != item["sha256"]):
        raise ValueError(f"Unverified PFL3 source {path.name}.")
    with h5py.File(path, "r") as f:
        if list(f) != ["df"] or not isinstance(f.get("df", getlink=True), h5py.HardLink):
            raise ValueError("Unexpected HDF5 group.")
        group = f["df"]
        if set(group) != {"axis0", "axis1", "block0_items", "block0_values"}:
            raise ValueError("Unexpected HDF5 table.")
        for key in group:
            if not isinstance(group.get(key, getlink=True), h5py.HardLink):
                raise ValueError("Unexpected HDF5 link.")
            arr = group[key]
            if not isinstance(arr, h5py.Dataset) or arr.is_virtual or arr.external or arr.dtype.kind not in "Sif":
                raise ValueError("Expected a local plain numeric or text dataset.")
        for key in ("axis0", "block0_items"):
            a = group[key]
            if (a.shape != (len(fields),) or a.dtype.kind != "S"
                    or tuple(v.decode("ascii") for v in a[:]) != fields):
                raise ValueError("Wrong PFL3 channel order.")
        z = group["block0_values"]
        if (z.shape != (item["rows"], len(fields)) or group["axis1"].shape != (item["rows"],)
                or z.dtype != np.dtype("<f8")):
            raise ValueError("Unexpected PFL3 channel dimensions.")
        if schema_only:
            return None
        return dict(zip(fields, z[:].T, strict=True))


def catalog(root: Path):
    """Only sizes, hashes, field labels and dimensions before a lock."""
    table = inventory(root)
    for session in SESSIONS:
        for k, fields in LABELS.items():
            name = f"{session}_{k}.h5"
            checked_table(root / CACHE / name, table[name], fields, schema_only=True)
    return {name: row["sha256"] for name, row in table.items()}


def _sessions(root, flies):
    table = inventory(root)
    for name, fly in SESSIONS.items():
        if fly in flies:
            pair = []
            for kind in LABELS:
                filename = f"{name}_{kind}.h5"
                pair.append(checked_table(root / CACHE / filename, table[filename], LABELS[kind]))
            yield name, fly, *pair


def development(root):
    return _sessions(root, EARLY)


def _reserved(root):
    return _sessions(root, RESERVED)
