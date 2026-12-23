"""Selective reader for the single Agrawal et al. extended-start 13Bα MAT file."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct
import zlib

import numpy as np

from .maze import digest

MANIFEST = Path("data/recordings/agrawal-steps.json")
CACHE = Path(".cache/recordings/agrawal2020/13Balpha_extfirst_rampandhold.mat")
SHA = "a7126e84ffeab6afe1407c92e9c4f0fc7a6d83a45af0c04208f1c0a94a40d6c0"
EARLY = (1, 2, 3, 4, 5, 6, 7)
RESERVED = (8, 9, 10, 12, 13, 14, 15)
FIELDS = ("FrametoSample", "LegAngles", "VoltageData")
TYPES = {5: "<i4", 9: "<f8"}


@dataclass(frozen=True)
class Recording:
    fly: int
    fps: float
    rate: int
    clock: np.ndarray
    angle: np.ndarray
    potential: np.ndarray


def catalog(root: Path) -> dict:
    """Check file identity and preregistered partition without converting any samples."""
    meta = json.loads((root / MANIFEST).read_text())
    if (tuple(meta["development"]) != EARLY or tuple(meta["reserved"]) != RESERVED
            or set(meta["excluded"]) != {"11"} or meta["source"]["sha256"] != SHA
            or digest(root / CACHE) != SHA):
        raise ValueError("Unexpected leg recording archive or selection.")
    rows = meta["records"]
    if set(rows) != {str(i) for i in range(1, 16)}:
        raise ValueError("Incomplete recording inventory.")
    for field in FIELDS:
        if len({row[field]["sha256"] for row in rows.values()}) != 15:
            raise ValueError("Repeated sample payload.")
    for key, row in rows.items():
        seconds = abs(row["FrametoSample"]["shape"][1] - row["LegAngles"]["shape"][1]) / row["fps"]
        if (seconds > 0.3) != (key == "11") or row["sr"] != 20_000:
            raise ValueError("Clock inventory differs from the prescreen.")
    return rows


def _item(buf: memoryview, i: int):
    if i + 8 > len(buf):
        raise ValueError("Incomplete MAT element.")
    code, size = struct.unpack_from("<II", buf, i)
    if code >> 16:
        n = code >> 16
        if n > 4:
            raise ValueError("Oversize small MAT element.")
        return code & 65535, buf[i + 4:i + 4 + n], i + 8
    end = i + 8 + 8 * ((size + 7) // 8)
    if end > len(buf):
        raise ValueError("Invalid MAT length.")
    return code, buf[i + 8:i + 8 + size], end


def _matrix(buf: memoryview):
    kind, flags, i = _item(buf, 0)
    dims, shape, i = _item(buf, i)
    name, label, i = _item(buf, i)
    if (kind, len(flags), dims, len(shape), name) != (6, 8, 5, 8, 1):
        raise ValueError("Unexpected MAT header.")
    return struct.unpack_from("<I", flags)[0], struct.unpack("<ii", shape), bytes(label).decode(), i


def _cells(path: Path):
    # scipy.io.loadmat with variable_names would decode the whole cell array,
    # including every reserved sample. Use bounded byte views of each cell.
    with path.open("rb") as f:
        hdr = f.read(128)
        if not hdr.startswith(b"MATLAB 5.0 MAT-file") or hdr[126:] != b"IM":
            raise ValueError("Unexpected MAT file.")
        while header := f.read(8):
            code, size = struct.unpack("<II", header)
            if code != 15 or size > 200_000_000:
                raise ValueError("Unexpected compressed variable.")
            decoder = zlib.decompressobj()
            buf = memoryview(decoder.decompress(f.read(size), 900_000_000))
            kind, matrix, end = _item(buf, 0)
            if not decoder.eof or decoder.unused_data or kind != 14 or end != len(buf):
                raise ValueError("Invalid compressed MAT variable.")
            cls, shape, field, i = _matrix(matrix)
            if field not in FIELDS:
                continue
            if cls != 1 or shape != (1, 15):
                raise ValueError("Unexpected cell layout.")
            for fly in range(1, 16):
                typ, cell, i = _item(matrix, i)
                sub, dims, label, at = _matrix(cell)
                code, values, stop = _item(cell, at)
                if typ != 14 or label or stop != len(cell) or code not in TYPES:
                    raise ValueError("Unexpected sample type.")
                yield field, fly, sub, dims, code, values
            if i != len(matrix):
                raise ValueError("Trailing cells.")


def _read(root: Path, ids: tuple[int, ...]):
    rows = catalog(root)
    selected = {fly: {} for fly in ids}
    for field, fly, cls, dims, kind, payload in _cells(root / CACHE):
        if fly not in selected:
            continue
        expected = rows[str(fly)][field]
        if (field in selected[fly] or cls != expected["clas"] or list(dims) != expected["shape"]
                or kind != expected["type"] or len(payload) != expected["bytes"]
                or hashlib.sha256(payload).hexdigest() != expected["sha256"]):
            raise ValueError("Changed sample payload.")
        # Copy only the permitted rows, releasing the parent decompression buffer.
        selected[fly][field] = np.frombuffer(payload, dtype=TYPES[kind]).copy()
    for fly in ids:
        row = rows[str(fly)]
        if set(selected[fly]) != set(FIELDS):
            raise ValueError("Missing signal.")
        t, a, v = (selected[fly].pop(k) for k in FIELDS)
        yield Recording(fly, row["fps"], row["sr"], (t.astype(float) - 1) / row["sr"], a, v)


def development(root: Path):
    return _read(root, EARLY)


def _reserved(root: Path):
    """Only the one-use scorer should call this, after writing its start receipt."""
    return _read(root, RESERVED)
