"""A map of a whole brain for the Parts page (GET /api/parts/map): one node per part at a level that fits the brain,
where each node sits and how honest that is, and the strongest connections between the nodes.

Levels. A brain of at most MEMBER_LIMIT neurons (or region nodes) is drawn neuron by neuron. A brain of at most
TYPE_LIMIT cell types is drawn with one node per cell type and side. A larger brain is drawn with one node per class
and side, where a class is a cell type's cell class within its super class, or its super class alone when the data
gives the type no cell class. A cell type belongs to the super class and the cell class most of its neurons have
(digitalfly.parts), so a node holds whole cell types and every level adds up.

Where the nodes sit. A circuit that carries node positions (formats 3 and 4) is drawn at them, and a node sits at the
mean position of its neurons on its side. Every other circuit is drawn from its wiring, which is not anatomy (an
engineered layout rule, the same for the same file):
- Rows run from the input to the far end. A part's rank is the mean, over its neurons, of the fewest connections from
  the circuit's default input to the neuron (every connection in the file counts, in its direction). A circuit with no
  declared input ranks its parts by trophic level instead (MacKay, Johnson and Sansom 2020), which needs no input, and
  a circuit whose wiring gives every part one level is ranked by its hierarchy (one row per super class). Ranks are
  rounded to half steps, and rows past ROWS_LIMIT are merged into the last.
- The brain's left is drawn on the reader's left and its right on the right, as mirror halves: both sides of a part
  share one place, mirrored. Neurons on neither side sit in a middle column.
- Each super class keeps a column of its own on each half, so the members of a class stay together. Within a row and
  column, parts are placed largest first from the middle outward.
Ranks and places are integer arithmetic and stable sorts on the file's own order, so they do not depend on the thread
count or on anything random.

Connections. The amount between two nodes is the sum of the synapses (or relative weights) from the neurons of the
first onto the neurons of the second, split by the sign of the presynaptic neuron as in digitalfly.parts. A node's
connections onto itself are its self amount, not an edge. An undirected region-level brain draws each pair once with
its weight. The map keeps every node's PER_NODE strongest inputs and outputs, then the strongest of the rest, up to the
cap, and says how many connections and how much weight it left out.

Labels: structure, positions, transmitters and super classes are data-derived; signs are assumed (or data-derived where
the source gives sign classes); a drawing of the wiring is engineered. Nothing here runs a model or writes a file.
"""
import math
import re
import numpy as np
from pydantic import Field
from scipy import sparse
from scipy.sparse import csgraph
from scipy.sparse.linalg import spsolve
from digitalfly.api.models import EditedCircuit, StrictModel
from digitalfly.neural.connectome import default_input, edit_summary, weights_label
from digitalfly.parts import PartsRefused, Words, _mode, _sign_word, index, labels

MEMBER_LIMIT = 400  # one node per neuron (or region node) up to this many: the human cortex (68) and the worm (180)
TYPE_LIMIT = 2000  # one node per cell type and side up to this many cell types: the larva and the fly circuits
EDGES_DEFAULT = 1500
EDGES_LIMIT = 5000
PER_NODE = 2  # each node's strongest inputs and outputs that the map always keeps
ROWS_LIMIT = 16
ASPECT = 1.8  # the drawing's width over its height, in slots, that the layout aims for
LEVELS = ("neuron", "cell_type", "class")
MEASURED = "measured positions"
DRAWN = "a drawing of the wiring, not anatomy"
SIDES = ("left", "right", "other")


# ------------------------------------------------------------------------------------------------------ models

class MapNode(StrictModel):
    key: str = Field(description="Unique within the map, and the same for the same file and level")
    name: str
    part: str | None = Field(description="The cell type (or region) a reader can open; null for a class")
    group: str = Field(description="The super class (or group)")
    cell_class: str = Field(description="The cell class; empty when the data gives none")
    side: str = Field(description="left, right or other (neither side)")
    id: str | None = Field(description="The neuron's (or node's) ID, at the neuron level only")
    neurons: int
    parts: list[str] | None = Field(description="At the class level, its cell types, strongest first")
    transmitter: str = Field(description="The most common transmitter of its neurons")
    sign: str = Field(description="excitatory, inhibitory, unsigned or mixed, by the circuit's rule")
    amount_in: float
    amount_out: float
    self_amount: float = Field(description="The amount from its neurons onto its own neurons")
    rank: float | None = Field(description="Its part's rank in a drawing (see drawing.rank); null when measured or "
                                           "not reached")
    row: int | None
    x: float = Field(description="Measured: millimetres. Drawn: −1 (the brain's left) to 1")
    y: float = Field(description="Measured: millimetres. Drawn: 0 (top) to 1")
    z: float | None = Field(description="Measured: millimetres; null when drawn")


class MapRow(StrictModel):
    label: str
    rank: float | None
    y0: float
    y1: float


class MapStripe(StrictModel):
    group: str
    x0: float = Field(description="On the right half, mirrored on the left; across the width when nothing has a side")
    x1: float


class MapDrawing(StrictModel):
    rank: str = Field(description='"hops" (from the input), "trophic" (trophic level) or "hierarchy" (super class)')
    text: str
    input: str | None = Field(description="The input the hops are counted from")
    unreached: int = Field(description="Parts that no connection from the input reaches (the last row)")
    mirrored: bool = Field(description="Left and right are mirror halves")
    rows: list[MapRow]
    stripes: list[MapStripe]
    centre: MapStripe | None = Field(description="The middle column of neurons on neither side")
    columns: float = Field(description="Places across the whole width, for the size of a node")
    lines: float = Field(description="Places down the whole height")


class MapPositions(StrictModel):
    unit: str
    space: str
    text: str | None = Field(description="What the file says about its positions, word for word")
    label: str | None
    axes: dict[str, str] | None = Field(description='How the file names its axes ("front to back", ...), when it '
                                                    "names all three and its sides agree; else null")
    axes_text: str
    low: list[float]
    high: list[float]
    spread: float = Field(description="The largest range of any axis, in the file's unit; 0 when every node is at one "
                                      "point")


class MapLevel(StrictModel):
    level: str
    nodes: int
    available: bool
    text: str


class MapLeftOut(StrictModel):
    edges: int
    amount: float


class PartsMap(StrictModel):
    circuit: str
    title: str
    species: str
    sha256: str
    relative: bool
    words: Words
    level: str = Field(description="neuron, cell_type or class")
    level_text: str
    levels: list[MapLevel]
    layout: str = Field(description=f'"{MEASURED}" or "{DRAWN}"')
    layout_text: str
    positions: MapPositions | None
    drawing: MapDrawing | None
    groups: list[str] = Field(description="Super classes (or groups) in the brain's order")
    signed: bool = Field(description="Whether any connection has a sign by the circuit's rule")
    nodes: list[MapNode]
    edges: list[list[float]] = Field(description="[from, to, amount, excitatory, inhibitory, unsigned], node indices, "
                                                 "strongest first")
    direction: str = Field(description='"directed", or "undirected" when each pair is drawn once with its weight')
    edge_cap: int
    per_node: int
    edges_total: int = Field(description="Connections between different nodes")
    edges_shown: int
    amount_total: float = Field(description="The amount between different nodes (each undirected pair once)")
    amount_shown: float
    self_amount: float = Field(description="The amount within nodes, as the file stores it")
    left_out: MapLeftOut
    largest: float
    smallest: float
    weights: str
    labels: dict[str, str]
    edited: EditedCircuit | None = None


# ------------------------------------------------------------------------------------------------------ levels

def _side_codes(ix) -> np.ndarray:
    """0 left, 1 right, 2 neither side, per neuron."""
    return np.where(ix.sides == "left", 0, np.where(ix.sides == "right", 1, 2)).astype(np.int64)


def _memo(ix) -> dict:
    """What the map derives from one circuit's index, kept on the index (digitalfly.parts caches it per file and
    hash), so a changed file never meets an old answer."""
    if not hasattr(ix, "map_memo"):
        ix.map_memo = {}
    return ix.map_memo


def _type_classes(ix) -> tuple[np.ndarray, list[tuple[str, str]]]:
    """Each cell type's class (an index into the returned (super class, cell class) list), the class most of its
    neurons have within its super class, in the brain's class order then by name."""
    memo = _memo(ix)
    if "classes" not in memo:
        cell_class = np.asarray(ix.data.cell_class, dtype=str)
        pairs = [(str(ix.type_class[t]), _mode(cell_class[ix.data.type_members[name]]))
                 for t, name in enumerate(ix.type_names)]
        order = sorted(set(pairs), key=lambda p: (ix.class_index[p[0]], p[1] == "", p[1]))
        lookup = {p: k for k, p in enumerate(order)}
        memo["classes"] = (np.array([lookup[p] for p in pairs], dtype=np.int64), order)
    return memo["classes"]


def _levels(ix) -> list[dict]:
    data = ix.data
    n, types = len(data.ids), len(ix.type_names)
    side = _side_codes(ix)
    type_nodes = len(np.unique(data.type_index * 3 + side))
    class_of, pairs = _type_classes(ix)
    class_nodes = len(np.unique(class_of[data.type_index] * 3 + side))
    member = "node" if ix.relative else "neuron"
    return [
        {"level": "neuron", "nodes": n, "available": n <= MEMBER_LIMIT,
         "text": f"one node per {member}" + ("" if n <= MEMBER_LIMIT else
                                             f", drawn only up to {MEMBER_LIMIT:,} {member}s")},
        {"level": "cell_type", "nodes": type_nodes, "available": types <= TYPE_LIMIT,
         "text": f"one node per {ix.words()['part']} and side" + ("" if types <= TYPE_LIMIT else
                                                                   f", drawn only up to {TYPE_LIMIT:,} "
                                                                   f"{ix.words()['part']}s")},
        {"level": "class", "nodes": class_nodes, "available": True,
         "text": f"one node per class and side ({len(pairs):,} classes: a cell class within its "
                 f"{ix.words()['group']}, or the {ix.words()['group']} alone where the data gives no class)"}]


def _choose_level(ix, asked: str) -> tuple[str, list[dict], str]:
    levels = _levels(ix)
    by = {lv["level"]: lv for lv in levels}
    data = ix.data
    words = ix.words()
    if asked == "auto":
        level = next(lv["level"] for lv in levels if lv["available"])
        why = {"neuron": f"The brain has {len(data.ids):,} {words['member']}s, at most {MEMBER_LIMIT:,}, so each is "
                         f"drawn.",
               "cell_type": f"The brain has {len(data.ids):,} {words['member']}s, more than {MEMBER_LIMIT:,}, and "
                            f"{len(ix.type_names):,} {words['part']}s, at most {TYPE_LIMIT:,}, so each "
                            f"{words['part']} is drawn on each side.",
               "class": f"The brain has {len(ix.type_names):,} {words['part']}s, more than {TYPE_LIMIT:,}, so its "
                        f"classes are drawn on each side."}[level]
        return level, levels, why
    if asked not in by:
        raise PartsRefused("The map's level is auto, neuron, cell_type or class.")
    if not by[asked]["available"]:
        if asked == "neuron":
            raise PartsRefused(f"The {ix.key} circuit has {len(data.ids):,} {words['member']}s, more than the "
                               f"{MEMBER_LIMIT:,} a map draws one by one. Ask for the cell_type or class level.")
        raise PartsRefused(f"The {ix.key} circuit has {len(ix.type_names):,} {words['part']}s, more than the "
                           f"{TYPE_LIMIT:,} a map draws one by one. Ask for the class level.")
    return asked, levels, f"Asked for: {by[asked]['text']}."


# ------------------------------------------------------------------------------------------------------ nodes

class _Nodes:
    """Nodes of one level: which node each neuron belongs to, and each node's part (cell type, or class)."""

    def __init__(self, ix, level: str):
        data = ix.data
        side = _side_codes(ix)
        n = len(data.ids)
        t = data.type_index
        class_of, pairs = _type_classes(ix)
        self.pairs = pairs
        if level == "class":
            part_of_type = class_of
            part_names = [f"{g}\x1f{c}" for g, c in pairs]
            part_group = np.array([ix.class_index[g] for g, _ in pairs], dtype=np.int64)
        else:
            part_of_type = np.arange(len(ix.type_names))
            part_names = list(ix.type_names)
            part_group = ix.class_of_type.astype(np.int64)
        self.part_of = part_of_type[t]  # per neuron
        self.part_names, self.part_group = part_names, part_group
        n_parts = len(part_names)
        # A node per neuron, or per (part, side). Ordered by super class, then part name, then side.
        name_rank = np.empty(n_parts, dtype=np.int64)
        name_rank[sorted(range(n_parts), key=lambda p: (part_group[p], part_names[p]))] = np.arange(n_parts)
        if level == "neuron":
            order = np.lexsort((np.arange(n), side, name_rank[self.part_of]))
            node_of = np.empty(n, dtype=np.int64)
            node_of[order] = np.arange(n)
            self.node_neuron = order  # the neuron of each node
        else:
            code = name_rank[self.part_of] * 3 + side
            unique, node_of = np.unique(code, return_inverse=True)
            self.node_neuron = None
        self.node_of = node_of.astype(np.int64)
        count = int(self.node_of.max()) + 1 if n else 0
        self.count = count
        first = np.full(count, n, dtype=np.int64)
        np.minimum.at(first, self.node_of, np.arange(n))
        self.node_part = self.part_of[first]
        self.node_side = side[first]
        self.size = np.bincount(self.node_of, minlength=count).astype(np.int64)
        # The members of each node, in file order.
        by_node = np.argsort(self.node_of, kind="stable")
        bounds = np.searchsorted(self.node_of[by_node], np.arange(count + 1))
        self.members = [by_node[bounds[k]:bounds[k + 1]] for k in range(count)]


# ------------------------------------------------------------------------------------------------------ ranks

def _hops(ix) -> tuple[np.ndarray | None, str]:
    """Per neuron, the fewest connections from the circuit's default input (inf when none reaches it), or None when
    the circuit declares no input. Breadth first over every connection in the file, in its direction."""
    memo = _memo(ix)
    if "hops" not in memo:
        memo["hops"] = _breadth_first(ix.data)
    return memo["hops"]


def _breadth_first(data) -> tuple[np.ndarray | None, str]:
    mask, text = default_input(data)
    if not mask.any():
        return None, text
    n = len(data.ids)
    forward = sparse.csr_matrix((np.ones(len(data.pre), dtype=np.int8), (data.post, data.pre)), shape=(n, n))
    distance = np.full(n, np.inf)
    frontier = mask.copy()
    step = 0
    while frontier.any():
        distance[frontier] = step
        reached = (forward @ frontier.astype(np.int8)) > 0
        frontier = reached & ~np.isfinite(distance)
        step += 1
    return distance, text


def _trophic(weights: sparse.csr_matrix) -> np.ndarray:
    """Trophic levels (MacKay, Johnson and Sansom 2020) of a weighted directed graph: the h that solves
    (diag(u) − W − Wᵀ) h = v, u the total and v the net (in minus out) strength, with the lowest level of each
    weakly connected part at 0. Self-connections are left out. A sparse direct solve, so the same every time."""
    w = weights.tocsr().astype(np.float64)
    w.setdiag(0)
    w.eliminate_zeros()
    n = w.shape[0]
    s_in, s_out = np.asarray(w.sum(axis=0)).ravel(), np.asarray(w.sum(axis=1)).ravel()
    u, v = s_in + s_out, s_in - s_out
    laplace = (sparse.diags(u) - w - w.T).tocsc()
    h = np.zeros(n)
    count, label = csgraph.connected_components(w, directed=True, connection="weak")
    for c in range(count):
        members = np.flatnonzero(label == c)
        if members.size < 2 or not (u[members] > 0).any():
            continue
        free = members[1:]  # the first node is pinned at 0, then the part is shifted to start at 0
        block = laplace[free][:, free]
        h[free] = spsolve(block.tocsc(), v[free]) if free.size > 1 else v[free] / block.toarray().ravel()
        h[members] -= h[members].min()
    return np.round(h, 9)


def _ranks(ix, nodes: _Nodes) -> tuple[np.ndarray, dict]:
    """Each part's rank (nan when no connection from the input reaches it) and how it was found."""
    data = ix.data
    n_parts = len(nodes.part_names)
    distance, text = _hops(ix)
    if distance is not None:
        finite = np.isfinite(distance)
        total = np.bincount(nodes.part_of[finite], weights=distance[finite], minlength=n_parts)
        reached = np.bincount(nodes.part_of[finite], minlength=n_parts)
        rank = np.where(reached > 0, total / np.maximum(reached, 1), np.nan)
        if np.isfinite(rank).any():
            return rank, {"rank": "hops", "input": text.removeprefix("super class ").removeprefix("cell types "),
                          "input_text": text}
    graph = sparse.csr_matrix((data.synapses, (nodes.part_of[data.pre], nodes.part_of[data.post])),
                              shape=(n_parts, n_parts))
    graph.sum_duplicates()
    rank = _trophic(graph)
    if len(np.unique(np.round(rank * 2) / 2)) > 1:
        return rank, {"rank": "trophic", "input": None, "input_text": text}
    return nodes.part_group.astype(np.float64), {"rank": "hierarchy", "input": None, "input_text": text}


def _rows(rank: np.ndarray, how: dict, group_names: list[str], words: dict) -> tuple[np.ndarray, list[dict]]:
    """Each part's row, and the rows' labels. Ranks are rounded to half steps; rows past ROWS_LIMIT are merged into
    the last, and parts no connection reaches take a row of their own at the end."""
    if how["rank"] == "hierarchy":
        values = sorted(set(rank.astype(int).tolist()))
        row = np.array([values.index(int(r)) for r in rank], dtype=np.int64)
        return row, [{"label": group_names[v].replace("_", " ") or f"no {words['group']} given", "rank": float(v)}
                     for v in values]
    finite = np.isfinite(rank)
    steps = np.full(len(rank), -1, dtype=np.int64)
    steps[finite] = np.round(rank[finite] * 2).astype(np.int64)
    values = sorted(set(steps[finite].tolist()))
    merged = values[ROWS_LIMIT - 2] if len(values) > ROWS_LIMIT - 1 else None
    kept = values if merged is None else values[:ROWS_LIMIT - 2] + [merged]
    lookup = {v: k for k, v in enumerate(kept)}
    row = np.empty(len(rank), dtype=np.int64)
    for p in range(len(rank)):
        if not finite[p]:
            row[p] = len(kept)
        else:
            row[p] = lookup.get(int(steps[p]), len(kept) - 1)
    hops = how["rank"] == "hops"

    def say(v: int, last: bool) -> str:
        r = v / 2
        number = f"{r:g}"
        if hops:
            if v == 0:
                return "the input"
            text = f"{number} {'connection' if r == 1 else 'connections'}"
            return f"{text} or more from the input" if last else f"{text} from the input"
        return f"level {number} or more" if last else f"level {number}"

    rows = [{"label": say(v, merged is not None and k == len(kept) - 1), "rank": v / 2} for k, v in enumerate(kept)]
    if not finite.all():
        rows.append({"label": "not reached from the input", "rank": None})
    return row, rows


# ------------------------------------------------------------------------------------------------------ the drawing

def _drawing(nodes: _Nodes, part_row: np.ndarray, rows: list[dict], level: str, group_names: list[str],
             sizes: np.ndarray) -> tuple[np.ndarray, np.ndarray, dict]:
    """Places for every node: mirror halves by side, a column per super class on each half, a row per rank."""
    n_parts = len(nodes.part_names)
    side = nodes.node_side
    mirrored = bool((side < 2).any())
    # Places each part needs on a half and in the middle: one, or at the neuron level one per neuron on a side.
    on_side = np.zeros((n_parts, 3), dtype=np.int64)
    np.add.at(on_side, (nodes.node_part, side), 1)
    if mirrored:
        half = np.maximum(on_side[:, 0], on_side[:, 1])
        middle = on_side[:, 2]
    else:
        half = on_side[:, 2]
        middle = np.zeros(n_parts, dtype=np.int64)
    if level != "neuron":
        half, middle = (half > 0).astype(np.int64), (middle > 0).astype(np.int64)
    part_size = np.bincount(nodes.node_part, weights=sizes, minlength=n_parts)
    n_rows, n_groups = len(rows), len(group_names)
    # Within a row and column, the largest part first (nearest the middle), then by name.
    order = sorted(range(n_parts), key=lambda p: (-part_size[p], nodes.part_names[p]))
    cells = {}
    centre = {}
    for p in order:
        r, g = int(part_row[p]), int(nodes.part_group[p])
        if half[p]:
            cells.setdefault((r, g), []).append(p)
        if middle[p]:
            centre.setdefault(r, []).append(p)
    count = np.zeros((n_rows, n_groups), dtype=np.int64)
    for (r, g), ps in cells.items():
        count[r, g] = half[ps].sum()
    centre_count = np.zeros(n_rows, dtype=np.int64)
    for r, ps in centre.items():
        # the middle column holds every super class, in the brain's order
        ps.sort(key=lambda p: (nodes.part_group[p], -part_size[p], nodes.part_names[p]))
        centre_count[r] = middle[ps].sum()
    used = count.max(axis=0) > 0
    gap, row_gap = 1.0, 1.0

    def shape(q: int):
        widths = np.where(used, np.ceil(count.max(axis=0) / q), 0).astype(np.int64)
        widths[used] = np.maximum(widths[used], 1)
        mid = int(math.ceil(centre_count.max() / q)) if centre_count.any() else 0
        lines = np.full(n_rows, 2 if n_rows > 1 else 1, dtype=np.int64)  # room for a row's name
        for r in range(n_rows):
            for g in np.flatnonzero(used):
                lines[r] = max(lines[r], int(math.ceil(count[r, g] / widths[g])))
            if mid:
                lines[r] = max(lines[r], int(math.ceil(centre_count[r] / mid)))
        stripes = widths[used].sum() + gap * max(0, used.sum() - 1)
        width = (2 * stripes + (mid + 2 * gap if mid else gap)) if mirrored else stripes
        height = lines.sum() + row_gap * (n_rows - 1)
        return widths, mid, lines, float(max(width, 1)), float(max(height, 1))

    largest = int(max(count.max(initial=0), centre_count.max(initial=0), 1))
    best = None
    for q in range(1, min(largest, 60) + 1):
        candidate = shape(q)
        score = abs(math.log(candidate[3] / candidate[4]) - math.log(ASPECT))
        if best is None or score < best[0] - 1e-12:
            best = (score, q, candidate)
    widths, mid, lines, width, height = best[2]
    # Where each column starts on the right half (or across the width).
    start = {}
    at = (mid / 2 + gap if mid else gap / 2) if mirrored else 0.
    for g in np.flatnonzero(used):
        start[int(g)] = at
        at += widths[g] + gap
    extent = at - gap if used.any() else max(mid / 2, 1)
    top = np.concatenate([[0], np.cumsum(lines + row_gap)])[:n_rows]
    x = np.zeros(nodes.count)
    y = np.zeros(nodes.count)
    # Which node fills which place: a part's places hold its nodes on a side in order of their first neuron.
    sided = {}
    for k in range(nodes.count):
        sided.setdefault((int(nodes.node_part[k]), int(side[k])), []).append(k)

    def place(slots: list[tuple[int, int]], r: int, columns: int, x0: float, flip_left: bool):
        """slots: (part, index within the part's places), in order; fills lines of `columns` places."""
        total = len(slots)
        n_lines = int(math.ceil(total / columns)) if total else 0
        shift_down = (lines[r] - n_lines) / 2
        for j, (p, i) in enumerate(slots):
            line, column = divmod(j, columns)
            in_line = min(columns, total - line * columns)
            px = x0 + (columns - in_line) / 2 + column + 0.5
            py = top[r] + shift_down + line + 0.5
            for s in ((0, 1) if flip_left else (2,)):
                members = sided.get((p, s), [])
                if i < len(members):
                    k = members[i]
                    x[k] = -px if (flip_left and s == 0) else px
                    y[k] = py

    for (r, g), ps in sorted(cells.items()):
        slots = [(p, i) for p in ps for i in range(int(half[p]))]
        place(slots, r, int(widths[g]), start[g], mirrored)
    for r, ps in sorted(centre.items()):
        slots = [(p, i) for p in ps for i in range(int(middle[p]))]
        place(slots, r, mid, -mid / 2, False)
    # From places to the map's frame: x from −1 to 1 (the brain's left is negative), y from 0 to 1.
    if mirrored:
        xs = x / extent
    else:
        xs = 2 * x / max(extent, 1e-9) - 1
    ys = y / height
    stripes = [{"group": group_names[g], "x0": (start[g] / extent) if mirrored else 2 * start[g] / extent - 1,
                "x1": ((start[g] + widths[g]) / extent) if mirrored else 2 * (start[g] + widths[g]) / extent - 1}
               for g in start]
    middle_stripe = {"group": "", "x0": -mid / 2 / extent, "x1": mid / 2 / extent} if mid and mirrored else None
    row_spans = [{**row, "y0": float(top[r] / height), "y1": float((top[r] + lines[r]) / height)}
                 for r, row in enumerate(rows)]
    across = 2 * extent if mirrored else extent
    return xs, ys, {"mirrored": mirrored, "rows": row_spans, "stripes": stripes, "centre": middle_stripe,
                    "columns": float(across), "lines": float(height)}


# ------------------------------------------------------------------------------------------------------ positions

_AXIS_WORDS = {"front": "AP", "back": "AP", "left": "LR", "right": "LR", "top": "IS", "bottom": "IS"}


def _axes(info: dict, positions: np.ndarray, side: np.ndarray) -> tuple[dict | None, str]:
    """How the file names its three axes, when its space text names all three ("from front to back, ..."), and only
    when its sides agree: the left nodes lie toward the end it calls left."""
    found = re.findall(r"from (front|back|left|right|top|bottom) to (front|back|left|right|top|bottom)",
                       str(info.get("space", "")), flags=re.IGNORECASE)
    found = [(a.lower(), b.lower()) for a, b in found]
    if len(found) != 3 or any(_AXIS_WORDS[a] != _AXIS_WORDS[b] or a == b for a, b in found) \
            or len({_AXIS_WORDS[a] for a, _ in found}) != 3:
        return None, "The file does not name all three of its axes, so the views are the planes of its coordinates."
    axes = {name: f"{a} to {b}" for name, (a, b) in zip("xyz", found)}
    k = next(i for i, (a, _) in enumerate(found) if _AXIS_WORDS[a] == "LR")
    left, right = side == "left", side == "right"
    if left.any() and right.any():
        towards_left = positions[left, k].mean() - positions[right, k].mean()
        expected = 1 if found[k][1] == "left" else -1
        if towards_left * expected <= 0:
            return None, (f"The file says its {'xyz'[k]} axis runs from {found[k][0]} to {found[k][1]}, but its left "
                          "and right nodes do not lie that way, so the views are the planes of its coordinates.")
    return axes, (f"The file names its axes: x from {axes['x']}, y from {axes['y']} and z from {axes['z']}. Its left "
                  "and right nodes lie as it says.")


# ------------------------------------------------------------------------------------------------------ the map

class _Base:
    """Everything of a map but its connections' cap, built once per file and level."""

    def __init__(self, ix, level: str):
        data = ix.data
        nodes = _Nodes(ix, level)
        self.nodes = nodes
        n = nodes.count
        node_pre, node_post = nodes.node_of[data.pre], nodes.node_of[data.post]
        edge_sign = ix.signs[data.pre]
        self.by_sign = {}
        for word, mask in (("excitatory", edge_sign > 0), ("inhibitory", edge_sign < 0), ("unsigned", edge_sign == 0)):
            m = sparse.csr_matrix((data.synapses[mask], (node_pre[mask], node_post[mask])), shape=(n, n))
            m.sum_duplicates()
            self.by_sign[word] = m
        total = (self.by_sign["excitatory"] + self.by_sign["inhibitory"] + self.by_sign["unsigned"]).tocsr()
        self.total = total
        self.self_amount = total.diagonal().copy()
        self.amount_in = np.bincount(node_post, weights=data.synapses, minlength=n)
        self.amount_out = np.bincount(node_pre, weights=data.synapses, minlength=n)
        transmitters = np.asarray(data.transmitter, dtype=str)
        self.transmitter = [_mode(transmitters[m]) for m in nodes.members]
        self.sign = [_sign_word(ix.signs[m]) for m in nodes.members]
        self.signed = bool((ix.signs[data.pre] != 0).any()) if len(data.pre) else False
        self.positions = None
        if data.positions is not None:
            sums = np.zeros((n, 3))
            np.add.at(sums, nodes.node_of, data.positions)
            self.positions = sums / np.maximum(nodes.size, 1)[:, None]
            self.rank = np.full(n, np.nan)
            self.row = None
            self.drawing = None
        else:
            part_rank, how = _ranks(ix, nodes)
            part_row, rows = _rows(part_rank, how, ix.class_names, ix.words())
            sizes = nodes.size.astype(np.float64)
            x, y, frame = _drawing(nodes, part_row, rows, level, ix.class_names, sizes)
            self.xy = (x, y)
            self.rank = part_rank[nodes.node_part]
            self.row = part_row[nodes.node_part]
            unreached = int((~np.isfinite(part_rank)).sum()) if how["rank"] == "hops" else 0
            self.drawing = {"rank": how["rank"], "text": _rank_text(how, ix.words(), level), "input": how["input"],
                            "unreached": unreached, **frame}
        # Each node's facts that do not change with the cap.
        class_of, pairs = _type_classes(ix)
        strongest = sorted(range(len(ix.type_names)), key=lambda t: (-(ix.type_in[t] + ix.type_out[t]),
                                                                       ix.type_names[t]))
        types_of = {}
        for t in strongest:
            types_of.setdefault(int(class_of[t]), []).append(ix.type_names[t])
        self.node_rows = []
        for k in range(n):
            p, s = int(nodes.node_part[k]), int(nodes.node_side[k])
            side = SIDES[s]
            if level == "class":
                group, cell_class = pairs[p]
                part, name, part_list = None, (cell_class or f"{group}, no class").replace("_", " "), types_of[p]
            else:
                part, group, cell_class = nodes.part_names[p], str(ix.type_class[p]), pairs[int(class_of[p])][1]
                name, part_list = part, None
            neuron_id = data.ids[int(nodes.node_neuron[k])] if level == "neuron" else None
            if side != "other":
                name = f"{name}, {side}"
            elif level == "neuron":  # the file's own word: centre, unknown
                name = f"{name}, {str(ix.sides[nodes.node_neuron[k]]) or 'no side'}"
            else:
                name = f"{name}, neither side"
            self.node_rows.append({"key": "", "name": name, "part": part, "group": group, "cell_class": cell_class,
                                   "side": side, "id": neuron_id, "neurons": int(nodes.size[k]), "parts": part_list,
                                   "transmitter": self.transmitter[k], "sign": self.sign[k],
                                   "amount_in": float(self.amount_in[k]), "amount_out": float(self.amount_out[k]),
                                   "self_amount": float(self.self_amount[k])})
        _name_and_key(self.node_rows, level)
        # Connections between different nodes. An undirected brain stores each pair both ways with one weight, so
        # it is drawn once, with the mean of the two (the weight itself, or half of it where an edit cut one way).
        self.undirected = (data.weight_info or {}).get("direction") == "undirected"
        self.parts_by = {w: self._pairs(m) for w, m in self.by_sign.items()}
        between = self._pairs(total).tocoo()
        order = np.lexsort((between.col, between.row, -between.data))
        self.edge_from, self.edge_to = between.row[order].astype(np.int64), between.col[order].astype(np.int64)
        self.edge_amount = between.data[order]
        self.amount_total = float(self.edge_amount.sum())
        # Each node's strongest connections: out and in, or for an undirected brain, either way.
        ends = (np.concatenate([self.edge_from, self.edge_to]),) if self.undirected else (self.edge_from, self.edge_to)
        self.per_node = np.zeros(len(order), dtype=bool)
        for end in ends:
            ranks = _rank_within(end)
            if self.undirected:  # both ends of each pair, in the order of the pairs
                ranks = np.minimum(ranks[:len(order)], ranks[len(order):])
            self.per_node |= ranks < PER_NODE

    def _pairs(self, m) -> sparse.csr_matrix:
        """The matrix between different nodes, folded onto its upper triangle when undirected."""
        m = m.tocsr().copy()
        m.setdiag(0)
        m.eliminate_zeros()
        if self.undirected:
            m = sparse.triu((m + m.T) / 2, k=1).tocsr()
        return m

    def sign_split(self, i: np.ndarray, j: np.ndarray) -> dict:
        return {w: np.asarray(m[i, j]).ravel() if len(i) else np.zeros(0) for w, m in self.parts_by.items()}


def _rank_within(ends: np.ndarray) -> np.ndarray:
    """For connections already sorted strongest first: each one's place among those of the same node."""
    if not len(ends):
        return np.zeros(0, dtype=np.int64)
    order = np.argsort(ends, kind="stable")
    sorted_ends = ends[order]
    starts = np.flatnonzero(np.r_[True, sorted_ends[1:] != sorted_ends[:-1]])
    place = np.arange(len(ends)) - np.repeat(starts, np.diff(np.r_[starts, len(ends)]))
    out = np.empty(len(ends), dtype=np.int64)
    out[order] = place
    return out


def _name_and_key(rows: list[dict], level: str):
    """Keys that stay the same for the same file and level, and names that tell nodes of one part apart."""
    if level == "neuron":
        seen = {}
        for row in rows:
            seen.setdefault((row["part"], row["side"]), []).append(row)
        for (_, _), same in seen.items():
            if len(same) > 1:
                for k, row in enumerate(same):
                    row["name"] = f"{row['name']} {k + 1}"
        for row in rows:
            row["key"] = f"n:{row['id']}"
    elif level == "cell_type":
        for row in rows:
            row["key"] = f"{row['side']}:{row['part']}"
    else:
        for row in rows:
            row["key"] = f"{row['side']}:{row['group']}:{row['cell_class']}"
    keys = [row["key"] for row in rows]
    if len(set(keys)) != len(keys):  # a name that holds the separator: number the repeats
        seen_keys = {}
        for row in rows:
            k = seen_keys.get(row["key"], 0)
            seen_keys[row["key"]] = k + 1
            if k:
                row["key"] = f"{row['key']}#{k}"


def _rank_text(how: dict, words: dict, level: str) -> str:
    part = {"class": "class", "neuron": words["part"]}.get(level, words["part"])
    if how["rank"] == "hops":
        return (f"Rows run from the input ({how['input_text']}) to the far end. A {part}'s row is the mean, "
                f"over its {words['member']}s, of the fewest connections from the input to each, in half steps.")
    if how["rank"] == "trophic":
        return ("The circuit declares no input, so rows follow each part's trophic level (MacKay, Johnson and Sansom "
                "2020), from the parts that mostly send at the top to those that mostly receive at the foot, in half "
                "steps.")
    return (f"The circuit declares no input and its wiring gives every part one level, so each row is a "
            f"{words['group']}.")


def _base(ix, level: str) -> _Base:
    memo = _memo(ix)
    if level not in memo:
        memo[level] = _Base(ix, level)
    return memo[level]


def brain_map(circuit: str, level: str = "auto", edges: int = EDGES_DEFAULT) -> dict:
    """The map of a whole brain (see the module's docstring)."""
    if not 0 <= edges <= EDGES_LIMIT:
        raise PartsRefused(f"A map draws at most {EDGES_LIMIT:,} connections.")
    ix = index(circuit)
    data = ix.data
    chosen, levels, why = _choose_level(ix, level)
    base = _base(ix, chosen)
    words = ix.words()
    # The connections: every node's strongest, then the strongest of the rest, up to the cap.
    every = np.arange(len(base.edge_amount))
    kept = every[base.per_node]
    if len(kept) >= edges:
        kept = kept[:edges]
    else:
        rest = every[~base.per_node][:edges - len(kept)]
        kept = np.sort(np.concatenate([kept, rest]))
    i, j, amount = base.edge_from[kept], base.edge_to[kept], base.edge_amount[kept]
    split = base.sign_split(i, j)
    edge_rows = [[int(a), int(b), float(w), float(e), float(h), float(u)] for a, b, w, e, h, u in
                 zip(i, j, amount, split["excitatory"], split["inhibitory"], split["unsigned"])]
    shown = float(amount.sum())
    rows = []
    measured = base.positions is not None
    for k, row in enumerate(base.node_rows):
        if measured:
            place = {"x": float(base.positions[k, 0]), "y": float(base.positions[k, 1]),
                     "z": float(base.positions[k, 2]), "rank": None, "row": None}
        else:
            r = base.rank[k]
            place = {"x": round(float(base.xy[0][k]), 5), "y": round(float(base.xy[1][k]), 5), "z": None,
                     "rank": round(float(r), 4) if np.isfinite(r) else None, "row": int(base.row[k])}
        rows.append({**row, **place})
    positions = None
    if measured:
        info = data.position_info
        axes, axes_text = _axes(info, base.positions, np.array([r["side"] for r in base.node_rows]))
        low, high = base.positions.min(axis=0), base.positions.max(axis=0)
        positions = {"unit": info["unit"], "space": info["space"], "text": info.get("text"), "label": info.get("label"),
                     "axes": axes, "axes_text": axes_text, "low": low.tolist(), "high": high.tolist(),
                     "spread": float((high - low).max())}
    if measured:
        where = (f"Each {words['member']} sits at the position the file records for it" if chosen == "neuron" else
                 f"Each node sits at the mean position of its {words['member']}s on its side, as the file records "
                 "them")
        layout_text = f"{where}, in the file's unit ({data.position_info['unit']}) and coordinate space."
    else:
        halves = ("The brain's left is drawn on the left and its right on the right, as mirror halves"
                  if base.drawing["mirrored"] else "Nothing in the file has a side, so there are no halves")
        layout_text = ("The file holds no positions, so this is a drawing of the wiring, not anatomy. "
                       + base.drawing["text"] + f" {halves}, and each {words['group']} keeps a column of its own.")
    values = amount[amount > 0]
    return {"circuit": data.key, "title": data.name, "species": data.species, "sha256": data.sha256,
            "relative": ix.relative, "words": words, "level": chosen, "level_text": why, "levels": levels,
            "layout": MEASURED if measured else DRAWN, "layout_text": layout_text, "positions": positions,
            "drawing": base.drawing, "groups": list(ix.class_names), "signed": base.signed, "nodes": rows,
            "edges": edge_rows, "direction": "undirected" if base.undirected else "directed", "edge_cap": edges,
            "per_node": PER_NODE, "edges_total": int(len(base.edge_amount)), "edges_shown": len(edge_rows),
            "amount_total": base.amount_total, "amount_shown": shown, "self_amount": float(base.self_amount.sum()),
            "left_out": {"edges": int(len(base.edge_amount) - len(edge_rows)),
                         "amount": max(0., base.amount_total - shown)},
            "largest": float(values.max()) if values.size else 0., "smallest": float(values.min()) if values.size else 0.,
            "weights": weights_label(data), "labels": labels(ix),
            **({"edited": edit_summary(data.edit)} if data.edit else {})}
