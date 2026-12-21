"""Bounded reader for voltage and piezo measurements in the 10Bα vibration file."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import zlib

import numpy as np
from scipy.io import loadmat

from .maze import digest
from .passive_archive import _item, _matrix

CACHE = Path(".cache/recordings/agrawal2020/10Balpha_middleamp_vibration.mat")
MANIFEST = Path("data/recordings/agrawal-vibration.json")
SHA = "7a400c33d9a4c8139ba0d0793156015bb295b4d8625aee762d3b459990060105"
EARLY = tuple(range(1, 6))
RESERVED = tuple(range(6, 16))
CHANNELS = ("VoltageData", "PiezoSensorData")
RATE = 20_000


def catalog(root: Path):
    """Validate the exact source and split using only archive metadata and hashes."""
    meta = json.loads((root / MANIFEST).read_text())
    path = root / CACHE
    if (tuple(meta["development"]) != EARLY or tuple(meta["reserved"]) != RESERVED
            or meta["source"]["sha256"] != SHA or digest(path) != SHA):
        raise ValueError("The vibration archive or recording split changed.")
    labels = loadmat(path, variable_names=("fly", "stimulus", "samplerate"), simplify_cells=True)
    rows = meta["records"]
    if (tuple(labels["fly"]) != EARLY + RESERVED or set(labels["stimulus"]) != {"0.1 micron vibration"}
            or set(labels["samplerate"]) != {RATE} or set(rows) != {str(i) for i in EARLY + RESERVED}):
        raise ValueError("Unexpected vibration conditions or IDs.")
    for rec in rows.values():
        if (rec["sr"] != RATE or rec["label"] != "0.1 micron vibration"
                or rec[CHANNELS[0]]["size"] != rec[CHANNELS[1]]["size"]):
            raise ValueError("Mismatched vibration metadata.")
    for field in CHANNELS:
        if len({r[field]["sha256"] for r in rows.values()}) != len(rows):
            raise ValueError("Duplicate sample payload.")
    return rows


def _cells(path: Path, count: int):
    """Yield byte views, never an eagerly decoded array of every fly."""
    with path.open("rb") as f:
        header = f.read(128)
        if not header.startswith(b"MATLAB 5.0 MAT-file") or header[126:] != b"IM":
            raise ValueError("Expected a little-endian MATLAB v5 archive.")
        while head := f.read(8):
            code, n = struct.unpack("<II", head)
            if code != 15 or n > 320_000_000:
                raise ValueError("Unexpected compressed vibration variable.")
            decoder = zlib.decompressobj()
            buf = memoryview(decoder.decompress(f.read(n), 950_000_000))
            kind, matrix, end = _item(buf, 0)
            if not decoder.eof or decoder.unused_data or kind != 14 or end != len(buf):
                raise ValueError("Invalid compressed vibration data.")
            cls, shape, key, i = _matrix(matrix)
            if key not in CHANNELS:
                continue
            if cls != 1 or shape != (1, count):
                raise ValueError("Unexpected MATLAB cell count.")
            for fly in range(1, count + 1):
                typ, cell, i = _item(matrix, i)
                sub, dims, label, at = _matrix(cell)
                code, raw, stop = _item(cell, at)
                if (typ != 14 or label or stop != len(cell) or code != 9 or sub != 6
                        or dims[0] != 1 or dims[1] <= 0 or 8 * dims[1] != len(raw)):
                    raise ValueError("Invalid vibration array.")
                yield key, fly, dims, raw
            if i != len(matrix):
                raise ValueError("Trailing vibration cells.")


def _read(root, ids):
    rows = catalog(root)
    selected = {i: {} for i in ids}
    seen = set()
    for key, fly, dims, raw in _cells(root / CACHE, len(rows)):
        expected = rows[str(fly)][key]
        if ((key, fly) in seen or tuple(expected["size"]) != dims
                or hashlib.sha256(raw).hexdigest() != expected["sha256"]):
            raise ValueError("Vibration cell failed validation.")
        seen.add((key, fly))
        if fly in selected:
            # A copy frees the compressed variable's backing buffer after parsing.
            selected[fly][key] = np.frombuffer(raw, "<f8").copy()
    if len(seen) != len(rows) * len(CHANNELS):
        raise ValueError("Missing vibration data.")
    for fly in ids:
        yield fly, *(selected[fly].pop(k) for k in CHANNELS)


def development(root):
    return _read(root, EARLY)


def _reserved(root):
    return _read(root, RESERVED)
