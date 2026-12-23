"""Read checked Kenyon cell matrices without allowing any object reconstruction.

This reader only accepts the small, fixed protocol-4 array grammar of the public
Chan et al. release. It validates the arrangement of trial and odor labels against
separate release metadata. Binary buffers are never interpreted in schema mode.
"""
from __future__ import annotations

import io
import pickletools
import zipfile

import numpy as np


def _blocks(data: bytes, expected, width, *, schema=False):
    """Walk a static stream of opcodes. No imports, function calls or pickle loading from a file."""
    if not 128 < len(data) < 5_000_000:
        raise ValueError("Unexpected array size.")
    f = io.BytesIO(data)
    if (np.lib.format.read_magic(f) != (1, 0)
            or np.lib.format.read_array_header_1_0(f) != ((), False, np.dtype('O'))):
        raise ValueError("Expected a scalar object header.")
    items = []
    strings = {}
    mem = 0
    for i, (op, arg, pos) in enumerate(pickletools.genops(f)):
        if i >= 6000:
            raise ValueError("Excessive table structure.")
        if op.name == "MEMOIZE":
            if items and items[-1][0] == "SHORT_BINUNICODE":
                strings[mem] = items[-1][1]
            mem += 1
        elif op.name != "FRAME":
            items.append((op.name, arg))
    if f.tell() != len(data):
        raise ValueError("Trailing trace bytes.")

    index = 0

    def take(name, expected_arg=None):
        nonlocal index
        if index >= len(items) or items[index][0] != name:
            raise ValueError(f"Unexpected numeric archive layout near token {index} (expected {name}).")
        value = items[index][1]
        index += 1
        if expected_arg is not None and value != expected_arg:
            raise ValueError(f"Unexpected {name} value at index {index - 1}.")
        return value

    def names(s):
        for v in s.split():
            take(v)

    def integer():
        if index >= len(items) or items[index][0] not in {"BININT", "BININT1", "BININT2"}:
            raise ValueError("Expected integer shape or index.")
        return take(items[index][0])

    def dtype(kind, order, flags):
        take("SHORT_BINUNICODE", kind)
        names("NEWFALSE NEWTRUE TUPLE3 REDUCE MARK")
        take("BININT1", 3)
        take("SHORT_BINUNICODE", order)
        names("NONE NONE NONE")
        take("BININT", -1)
        take("BININT", -1)
        take("BININT1", flags)
        names("TUPLE BUILD")

    take("PROTO", 4)
    take("SHORT_BINUNICODE", "numpy._core.multiarray")
    take("SHORT_BINUNICODE", "_reconstruct")
    take("STACK_GLOBAL")
    take("SHORT_BINUNICODE", "numpy")
    take("SHORT_BINUNICODE", "ndarray")
    names("STACK_GLOBAL BININT1 TUPLE1 SHORT_BINBYTES TUPLE3 REDUCE MARK")
    take("BININT1", 1)
    names("EMPTY_TUPLE BINGET")
    take("SHORT_BINUNICODE", "dtype")
    take("STACK_GLOBAL")
    dtype("O8", "|", 63)
    names("NEWFALSE EMPTY_LIST EMPTY_DICT MARK")
    first, cells = True, None
    result = {}
    for trial, panel in enumerate(expected):
        if integer() != trial:
            raise ValueError("Trial order differs from metadata.")
        take("EMPTY_DICT")
        if len(panel) > 1:
            take("MARK")
        for odor in panel:
            if index < len(items) and items[index][0] == "SHORT_BINUNICODE":
                label = take("SHORT_BINUNICODE")
            else:
                label = strings.get(take("BINGET"))
            if label != odor or (trial, label) in result:
                raise ValueError("Odor order differs from the table of presentations.")
            names("BINGET BINGET BININT1 TUPLE1 BINGET TUPLE3 REDUCE MARK")
            take("BININT1", 1)
            n, frames = integer(), integer()
            if not 1 <= n <= 4096 or frames != width or cells not in (n, None):
                raise ValueError("Inconsistent cell or time axis.")
            cells = n
            names("TUPLE2 BINGET")
            if first:
                dtype("f8", "<", 0)
                first = False
            take("NEWFALSE")
            buf = take("BINBYTES")
            if len(buf) != cells * frames * 8:
                raise ValueError("Wrong numeric buffer size.")
            names("TUPLE BUILD")
            result[trial, odor] = ((cells, frames) if schema else
                                   np.frombuffer(buf, dtype="<f8").reshape(cells, frames))
        take("SETITEMS" if len(panel) > 1 else "SETITEM")
    names("SETITEMS APPEND TUPLE BUILD STOP")
    if index != len(items):
        raise ValueError("Unexpected trailing tokens.")
    return result


def decode(payload, expected, *, schema=False):
    fields = ("tracedict", "tracedict_neuropil", "before_onset", "after_onset")
    if not 0 < len(payload) <= 12_000_000:
        raise ValueError("Unexpected file size.")
    with zipfile.ZipFile(io.BytesIO(payload)) as session:
        members = session.infolist()
        if (sorted(x.filename for x in members) != sorted(name + ".npy" for name in fields)
                or any(not 0 < x.file_size < 5_000_000 for x in members)):
            raise ValueError("Unexpected trace archive members.")
        for name, target in zip(fields[2:], [20, 9]):
            value = np.load(io.BytesIO(session.read(name + ".npy")), allow_pickle=False)
            if value.shape != () or value.dtype.kind not in "ui" or value.item() != target:
                raise ValueError("Unexpected onset window.")
        a, b = (_blocks(session.read(k + ".npy"), expected, 29, schema=schema) for k in fields[:2])
        if any((a[k] != b[k] if schema else a[k].shape != b[k].shape) for k in a):
            raise ValueError("Cell and local background shapes differ.")
        return a, b
