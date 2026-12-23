"""Extract numeric columns from the legacy, protocol-4 pandas tables without unpickling.

Decode literal containers and record the shapes of object nodes as inert data.
Never import a named module, run a reducer, call a target or build a Python object
specified by the file. Accept only the operations and numeric layouts used here.
"""
from dataclasses import dataclass
import pickletools

import numpy as np


@dataclass
class Node:
    kind: object
    args: tuple
    state: object = None


def parse(data):
    if len(data) > 64_000_000 or data[:2] != b"\x80\x04":
        raise ValueError("Expected a bounded protocol-4 table.")
    stack, memo, marks = [], [], []
    for count, (op, value, pos) in enumerate(pickletools.genops(data)):
        if count > 2_000_000 or len(stack) > 100_000 or len(memo) > 150_000 or len(marks) > 200:
            raise ValueError("Table exceeds the structural limits.")
        name = op.name
        if name in ("PROTO", "FRAME"):
            continue
        if name in ("BININT", "BININT1", "BININT2", "SHORT_BINUNICODE", "BINUNICODE",
                    "SHORT_BINBYTES", "BINBYTES", "BINFLOAT", "LONG1"):
            stack.append(value)
        elif name == "NONE":
            stack.append(None)
        elif name in ("NEWTRUE", "NEWFALSE"):
            stack.append(name == "NEWTRUE")
        elif name == "MEMOIZE":
            memo.append(stack[-1])
        elif name in ("BINGET", "LONG_BINGET"):
            stack.append(memo[value])
        elif name == "MARK":
            marks.append(len(stack))
        elif name == "EMPTY_LIST":
            stack.append([])
        elif name == "EMPTY_DICT":
            stack.append({})
        elif name == "EMPTY_TUPLE":
            stack.append(())
        elif name in ("TUPLE1", "TUPLE2", "TUPLE3", "TUPLE"):
            start = marks.pop() if name == "TUPLE" else len(stack) - int(name[-1])
            stack[start:] = [tuple(stack[start:])]
        elif name in ("APPENDS", "APPEND", "SETITEMS", "SETITEM"):
            start = marks.pop() if name.endswith("S") else len(stack) - (1 if name == "APPEND" else 2)
            target = stack[start - 1]
            if name.startswith("APP") and type(target) is list:
                target.extend(stack[start:])
            elif type(target) is dict and name.startswith("SET") and not (len(stack) - start) % 2:
                for i in range(start, len(stack), 2):
                    if type(stack[i]) is not str:
                        raise ValueError("Non-text key in frame metadata.")
                    target[stack[i]] = stack[i+1]
            else:
                raise ValueError("Bad frame container.")
            del stack[start:]
        elif name == "STACK_GLOBAL":
            if not all(type(i) is str for i in stack[-2:]):
                raise ValueError("Non-text type reference.")
            stack[-2:] = [stack[-2] + "." + stack[-1]]
        elif name in ("REDUCE", "NEWOBJ"):
            if type(stack[-1]) is not tuple:
                raise ValueError("Invalid arguments.")
            stack[-2:] = [Node(stack[-2], stack[-1])]
        elif name == "BUILD":
            state = stack.pop()
            if type(stack[-1]) is not Node:
                raise ValueError("Invalid frame node.")
            stack[-1].state = state
        elif name == "STOP":
            if len(stack) != 1 or marks or pos != len(data) - 1:
                raise ValueError("Unbalanced frame table.")
            return stack[0]
        else:
            raise ValueError(f"Unsupported table opcode {name}.")
    raise ValueError("Truncated table.")

def layout(data):
    r = parse(data)
    if type(r) is not Node or r.kind != "pandas.core.frame.DataFrame":
        raise ValueError("Expected a recorded data frame.")
    manager = r.state["_mgr"]
    if manager.kind != "pandas.core.internals.managers.BlockManager":
        raise ValueError("Unknown table manager.")
    if len(manager.args) == 2:
        raw, axes = manager.args
        blocks = [block.args for block in raw]
    elif not manager.args and type(manager.state) is tuple and len(manager.state) == 4:
        old = manager.state[3]["0.14.1"]
        axes = old["axes"]
        blocks = [(block["values"], block["mgr_locs"]) for block in old["blocks"]]
    else:
        raise ValueError("Unknown table layout.")
    names = axes[0].args[1]["data"].state[-1]
    if (not isinstance(names, list) or not all(type(n) is str for n in names)
            or len(names) > 512 or len(names) != len(set(names))):
        raise ValueError("Ambiguous column index.")
    return names, blocks


def read_columns(data, wanted):
    names, blocks = layout(data)
    result = {}
    for matrix, place in blocks:
        if place.kind == "builtins.slice" and len(place.args) == 3:
            ix = range(*place.args)
        else:
            raise ValueError("Unexpected block layout.")
        if len(ix) > len(names) or min(ix) < 0 or max(ix) >= len(names):
            raise ValueError("Invalid column index.")
        include = [(i, names[j]) for i, j in enumerate(ix) if names[j] in wanted]
        if not include:
            continue
        version, shape, dt, order, buf = matrix.state
        if (version != 1 or len(shape) != 2 or shape[0] != len(ix) or not 0 < shape[1] <= 120_000
                or type(buf) is not bytes or dt.kind != "numpy.dtype" or dt.args[0] not in
                ("b1", "i1", "u1", "i4", "i8", "f4", "f8") or dt.state[1] not in ("|", "<")):
            raise ValueError("Invalid numeric matrix.")
        values = np.frombuffer(buf, dtype="<" + dt.args[0]).reshape(shape, order="F" if order else "C")
        for i, key in include:
            if key in result:
                raise ValueError("Repeated column.")
            result[key] = values[i].astype(float)
    if set(result) != set(wanted) or len({len(col) for col in result.values()}) != 1:
        raise ValueError(f"Missing or unaligned columns: {sorted(set(wanted)-set(result))}")
    return result
