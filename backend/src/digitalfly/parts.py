"""A brain by its parts: the hierarchy of a circuit (super class, cell type, neuron), the connections between its parts
and one part close up, for the Parts page (GET /api/parts...).

Everything is read from one circuit file and aggregated here, so the browser never receives a whole large graph.

Parts. A cell type belongs to the super class most of its neurons have, so every level adds up: a super class holds
its cell types and their neurons. A circuit of region-level nodes (format 4) has groups, regions and nodes instead,
and its weights are relative, never synapse counts.

Connections. Every connection in the circuit file counts (the file was cut at its own build threshold, which the
answer gives). The amount between two parts is the sum of the synapses (or relative weights) from the neurons of the
first onto the neurons of the second. Each connection carries the sign of its presynaptic neuron by the circuit's own
rule (digitalfly.neural.connectome.transmitter_signs with unsigned transmitters left out), and the amount is split
into excitatory, inhibitory and unsigned parts. A matrix is capped at `limit` rows and columns, the strongest kept,
and says how many parts and how much weight it left out.

Labels: structure, transmitters and super classes are data-derived; signs are assumed (or data-derived where the source
gives sign classes); nothing here runs a model.
"""
from functools import lru_cache
import numpy as np
from pydantic import Field
from scipy import sparse
from digitalfly.api.models import EditedCircuit, StrictModel
from digitalfly.neural.connectome import (SIGN_BASES, edit_summary, load_circuit, relative_weights, signs_label,
                                          structure_label, transmitter_signs, weights_label)

MATRIX_DEFAULT = 40
MATRIX_LIMIT = 150
PARTNERS_LIMIT = 20
PAGE_LIMIT = 500
GROUPS_LIMIT = 60  # super classes a matrix request may name on each side


class PartsRefused(ValueError):
    """A request this circuit cannot answer (the API answers 422), with the reason."""


# ------------------------------------------------------------------------------------------------------ models

class Words(StrictModel):
    group: str = Field(description='"super class", or "group" for region-level circuits')
    part: str = Field(description='"cell type", or "region"')
    member: str = Field(description='"neuron", or "node"')
    amount: str = Field(description='"synapses", or "weight" for relative weights')


class PartsClass(StrictModel):
    name: str = Field(description="The super class as the file names it; empty when the file gives none")
    cell_types: int
    neurons: int
    left: int
    right: int
    other: int = Field(description="Neurons on neither side (centre, unknown)")
    weight_in: float
    weight_out: float


class PartsBrain(StrictModel):
    circuit: str
    title: str
    species: str
    dataset: str | None = None
    release: str | None = None
    license: str | None = None
    sha256: str
    version: int
    body: str
    relative: bool = Field(description="Weights are relative (format 4), not synapse counts")
    weight_quantity: str | None = None
    words: Words
    neurons: int
    connections: int
    cell_types: int
    total_weight: float
    build_threshold: int | None = Field(description="The synapse threshold the file was cut at; null for relative weights")
    sides: dict[str, int]
    signs: dict[str, float] = Field(description="Total amount by sign of the presynaptic neuron: excitatory, "
                                                "inhibitory, unsigned")
    sign_rule: str = Field(description="The circuit's sign rule in a sentence")
    labels: dict[str, str]
    classes: list[PartsClass]
    edited: EditedCircuit | None = Field(default=None, description="Only for an edited copy (a what-if, not measured "
                                                                   "wiring): its parent and operations")


class PartType(StrictModel):
    cell_type: str
    super_class: str
    neurons: int
    left: int
    right: int
    other: int
    transmitter: str = Field(description="The most common transmitter of its neurons")
    sign: str = Field(description="excitatory, inhibitory, unsigned or mixed, by the circuit's rule")
    weight_in: float
    weight_out: float


class PartTypePage(StrictModel):
    circuit: str
    super_class: str | None
    total: int
    offset: int
    cell_types: list[PartType]


class Partner(StrictModel):
    cell_type: str
    super_class: str
    amount: float
    excitatory: float
    inhibitory: float
    unsigned: float
    share: float = Field(description="Of the part's whole input (inputs) or output (outputs)")


class Transmitter(StrictModel):
    name: str
    neurons: int
    sign: str


class PartDetail(PartType):
    circuit: str
    cell_classes: list[str]
    transmitters: list[Transmitter]
    self_amount: float
    inputs: list[Partner]
    outputs: list[Partner]
    input_types: int
    output_types: int
    labels: dict[str, str]


class Member(StrictModel):
    id: str
    side: str
    transmitter: str
    sign: str
    cell_class: str
    amount_in: float
    amount_out: float


class MemberPage(StrictModel):
    circuit: str
    cell_type: str
    side: str
    total: int
    offset: int
    members: list[Member]


class MatrixAxis(StrictModel):
    key: str
    group: str
    neurons: int
    total: float = Field(description="Its amount within the matrix's whole block, shown or not")


class MatrixLeftOut(StrictModel):
    rows: int
    columns: int
    amount: float


class PartsMatrix(StrictModel):
    circuit: str
    level: str
    rows: list[MatrixAxis]
    columns: list[MatrixAxis]
    cells: list[list[float]] = Field(description="[row, column, amount, excitatory, inhibitory, unsigned] for every "
                                                 "nonzero cell shown")
    block_amount: float = Field(description="The amount between every part of the chosen groups")
    shown_amount: float
    left_out: MatrixLeftOut
    largest: float
    smallest: float


# ------------------------------------------------------------------------------------------------------ the index

def _sign_word(values: np.ndarray) -> str:
    present = set(np.unique(values).tolist())
    if not present or present == {0.0}:
        return "unsigned"
    if present == {1.0}:
        return "excitatory"
    if present == {-1.0}:
        return "inhibitory"
    return "mixed"


class Index:
    """One circuit's parts and the amounts between them, built once per file (and hash)."""

    def __init__(self, data):
        self.data = data
        self.key = data.key
        self.relative = relative_weights(data)
        n_types = len(data.type_names)
        self.type_names = [str(t) for t in data.type_names]
        self.type_lookup = {name: i for i, name in enumerate(self.type_names)}
        self.folded = {}
        for name in self.type_names:
            self.folded.setdefault(name.casefold(), []).append(name)
        classes = np.asarray(data.super_class, dtype=str)
        sides = np.asarray(data.side, dtype=str)
        self.sides = sides
        counts = np.bincount(data.type_index, minlength=n_types)
        self.left = np.bincount(data.type_index, weights=sides == "left", minlength=n_types).astype(np.int64)
        self.right = np.bincount(data.type_index, weights=sides == "right", minlength=n_types).astype(np.int64)
        self.counts = counts.astype(np.int64)
        # Each type's super class and transmitter: the most common among its neurons.
        self.type_class = []
        self.type_transmitter = []
        self.signs = transmitter_signs(data, "excluded")
        self.type_sign = []
        transmitters = np.asarray(data.transmitter, dtype=str)
        for name in self.type_names:
            members = data.type_members[name]
            self.type_class.append(_mode(classes[members]))
            self.type_transmitter.append(_mode(transmitters[members]))
            self.type_sign.append(_sign_word(self.signs[members]))
        self.type_class = np.asarray(self.type_class, dtype=object)
        neurons_by_class = {}
        for t, c in enumerate(self.type_class):
            neurons_by_class[c] = neurons_by_class.get(c, 0) + int(counts[t])
        # Classes by size, the unnamed one last.
        self.class_names = sorted(neurons_by_class, key=lambda c: (c == "", -neurons_by_class[c], c))
        self.class_index = {c: i for i, c in enumerate(self.class_names)}
        self.class_of_type = np.array([self.class_index[c] for c in self.type_class], dtype=np.int64)
        # Amounts between types, by the sign of the presynaptic neuron.
        pre_type, post_type = data.type_index[data.pre], data.type_index[data.post]
        edge_sign = self.signs[data.pre]
        self.by_sign = {}
        for word, mask in (("excitatory", edge_sign > 0), ("inhibitory", edge_sign < 0), ("unsigned", edge_sign == 0)):
            m = sparse.csr_matrix((data.synapses[mask], (pre_type[mask], post_type[mask])), shape=(n_types, n_types))
            m.sum_duplicates()
            self.by_sign[word] = m
        self.total = (self.by_sign["excitatory"] + self.by_sign["inhibitory"] + self.by_sign["unsigned"]).tocsr()
        self.type_out = np.asarray(self.total.sum(axis=1)).ravel()
        self.type_in = np.asarray(self.total.sum(axis=0)).ravel()
        n = len(data.ids)
        self.neuron_in = np.bincount(data.post, weights=data.synapses, minlength=n)
        self.neuron_out = np.bincount(data.pre, weights=data.synapses, minlength=n)
        # The same between super classes.
        indicator = sparse.csr_matrix((np.ones(n_types), (np.arange(n_types), self.class_of_type)),
                                      shape=(n_types, len(self.class_names)))
        self.class_by_sign = {word: np.asarray((indicator.T @ m @ indicator).todense())
                              for word, m in self.by_sign.items()}
        self.class_total = sum(self.class_by_sign.values())

    def cell_type(self, name: str) -> int:
        if name in self.type_lookup:
            return self.type_lookup[name]
        folded = self.folded.get(name.strip().casefold(), [])
        if len(folded) == 1:
            return self.type_lookup[folded[0]]
        word = "region" if self.relative else "cell type"
        raise PartsRefused(f"The {self.key} circuit has no {word} named {name!r}." + (
            f" Did you mean {', '.join(folded)}?" if folded else ""))

    def group(self, name: str) -> int:
        if name not in self.class_index:
            word = "group" if self.relative else "super class"
            raise PartsRefused(f"The {self.key} circuit has no {word} named {name!r}.")
        return self.class_index[name]

    def words(self) -> dict:
        if self.relative:
            return {"group": "group", "part": "region", "member": "node", "amount": "weight"}
        return {"group": "super class", "part": "cell type", "member": "neuron", "amount": "synapses"}

    def type_row(self, t: int) -> dict:
        n = int(self.counts[t])
        return {"cell_type": self.type_names[t], "super_class": str(self.type_class[t]), "neurons": n,
                "left": int(self.left[t]), "right": int(self.right[t]),
                "other": n - int(self.left[t]) - int(self.right[t]), "transmitter": self.type_transmitter[t],
                "sign": self.type_sign[t], "weight_in": float(self.type_in[t]), "weight_out": float(self.type_out[t])}


def _mode(values) -> str:
    if not len(values):
        return ""
    unique, counts = np.unique(values, return_counts=True)
    return str(unique[int(np.argmax(counts))])


@lru_cache(maxsize=2)
def _index(path: str, sha256: str) -> Index:
    from pathlib import Path
    return Index(load_circuit(Path(path)))


def index(circuit: str) -> Index:
    """The parts index of a circuit by name. FileNotFoundError when there is none, ValueError when it is unreadable."""
    data = load_circuit(circuit)
    return _index(str(data.path), data.sha256)


# ------------------------------------------------------------------------------------------------------ answers

def labels(ix: Index) -> dict:
    data = ix.data
    transmitters = set(np.asarray(data.transmitter, dtype=str).tolist())
    if data.version < 3 or data.classic_fly:
        sent = "data-derived (predicted per neuron, Eckstein et al. 2024)"
        hierarchy = "data-derived (FlyWire super classes and cell types)"
    elif transmitters <= {"unknown", ""}:
        sent = "data-derived: none in the data, so every one is unknown"
        hierarchy = "data-derived (the circuit file's classes and types)"
    else:
        sent = f"data-derived ({data.provenance.get('dataset', 'the circuit file')})"
        hierarchy = "data-derived (the circuit file's classes and types)"
    rule = data.sign_rule
    if rule is None or data.classic_fly:
        signs = ("assumed (from the predicted transmitter: acetylcholine excites, GABA and glutamate inhibit, the "
                 "rest unsigned)")
    elif rule["basis"] == "source":
        signs = "data-derived (sign classes as the source gives them)"
    elif rule["basis"] == "none":
        signs = "assumed: the data gives no signs, so every connection is shown unsigned"
    else:
        signs = "assumed (from each neuron's transmitter, by the circuit file's rule)"
    if rule is not None and data.edit and rule.get("edited"):  # signs set by an edit (digitalfly.edits)
        signs = signs_label(data)
    if ix.relative:
        hierarchy = "data-derived (the circuit file's groups and regions; each node is a region in one hemisphere)"
    return {"structure": structure_label(data), "weights": weights_label(data), "transmitters": sent, "signs": signs,
            "parts": hierarchy}


def sign_rule_text(ix: Index) -> str:
    """The circuit's sign rule in plain sentences."""
    rule = ix.data.sign_rule
    edited = _edited_signs(rule) if ix.data.edit else ""
    if ix.data.classic_fly:  # an edited fly copy keeps the fly rule's wording
        return ("Signs are assumed from the predicted transmitter of the presynaptic neuron. Acetylcholine is +1, GABA "
                "and glutamate are −1, and dopamine, serotonin, octopamine and unknown have no sign." + (
                    f" {edited}" if edited else ""))
    if edited:
        rule = {**rule, "signs": {k: v for k, v in rule["signs"].items() if k not in rule["edited"]}}
        if rule["basis"] == "none":
            return f"The data gives no transmitter or sign. {edited}"
        words = {1: "+1", -1: "−1", 0: "0"}
        named = ", ".join(f"{name} {'no sign' if s is None else words[s]}" for name, s in rule["signs"].items())
        return f"Signs are {SIGN_BASES[rule['basis']]}. By transmitter, {named}. {edited}"
    if rule is None:
        return ("Signs are assumed from the predicted transmitter of the presynaptic neuron. Acetylcholine is +1, GABA "
                "and glutamate are −1, and dopamine, serotonin, octopamine and unknown have no sign.")
    if rule["basis"] == "none":
        return "The data gives no transmitter or sign, so no connection has a sign here."
    words = {1: "+1", -1: "−1", 0: "0"}
    named = ", ".join(f"{name} {'no sign' if s is None else words[s]}" for name, s in rule["signs"].items())
    return f"Signs are {SIGN_BASES[rule['basis']]}. By transmitter, {named}."


def _edited_signs(rule) -> str:
    """The signs an edit set, in a sentence, or "" when no edit set any."""
    edited = (rule or {}).get("edited") or {}
    if not edited:
        return ""
    words = {1: "excitatory", -1: "inhibitory", None: "no sign"}
    named = ", ".join(f"{v.get('base', k)} as {words.get(v.get('sign'), 'no sign')}" for k, v in edited.items())
    return f"An edit set the sign of some neurons as a what-if ({named})."


def brain(circuit: str) -> dict:
    ix = index(circuit)
    data = ix.data
    prov = data.provenance
    classes = []
    for c, name in enumerate(ix.class_names):
        types = np.flatnonzero(ix.class_of_type == c)
        left, right, n = int(ix.left[types].sum()), int(ix.right[types].sum()), int(ix.counts[types].sum())
        classes.append({"name": name, "cell_types": int(len(types)), "neurons": n, "left": left, "right": right,
                        "other": n - left - right, "weight_in": float(ix.class_total[:, c].sum()),
                        "weight_out": float(ix.class_total[c, :].sum())})
    sides = {"left": int((ix.sides == "left").sum()), "right": int((ix.sides == "right").sum())}
    sides["other"] = len(data.ids) - sides["left"] - sides["right"]
    return {"circuit": data.key, "title": data.name, "species": data.species, "dataset": prov.get("dataset"),
            "release": prov.get("release"), "license": prov.get("license"), "sha256": data.sha256,
            "version": data.version, "body": data.body, "relative": ix.relative,
            "weight_quantity": (data.weight_info or {}).get("quantity"), "words": ix.words(),
            "neurons": len(data.ids), "connections": int(len(data.synapses)), "cell_types": len(ix.type_names),
            "total_weight": float(data.synapses.sum()), "build_threshold": data.build_threshold, "sides": sides,
            "signs": {w: float(m.sum()) for w, m in ix.by_sign.items()}, "sign_rule": sign_rule_text(ix),
            "labels": labels(ix), "classes": classes,
            # An edited copy (digitalfly.edits) says so, with its parent and operations; no other brain has this key.
            **({"edited": edit_summary(data.edit)} if data.edit else {})}


def types(circuit: str, super_class: str | None = None, query: str = "", offset: int = 0, limit: int = 100,
          order: str = "amount") -> dict:
    """A page of cell types, of one super class or all, strongest first (or by name), filtered by a text they
    contain (exact and prefix matches first)."""
    ix = index(circuit)
    chosen = np.arange(len(ix.type_names))
    if super_class is not None:
        chosen = np.flatnonzero(ix.class_of_type == ix.group(super_class))
    rows = list(chosen.tolist())
    if order == "name":
        rows.sort(key=lambda t: (ix.type_names[t].casefold(), ix.type_names[t]))
    else:
        rows.sort(key=lambda t: (-(ix.type_in[t] + ix.type_out[t]), ix.type_names[t]))
    folded = query.strip().casefold()
    if folded:
        rows = [t for t in rows if folded in ix.type_names[t].casefold()]
        rows.sort(key=lambda t: (ix.type_names[t].casefold() != folded,
                                 not ix.type_names[t].casefold().startswith(folded)))
    return {"circuit": ix.key, "super_class": super_class, "total": len(rows), "offset": offset,
            "cell_types": [ix.type_row(t) for t in rows[offset:offset + limit]]}


def _partners(ix: Index, t: int, direction: str, limit: int) -> tuple[list[dict], int]:
    pick = (lambda m: m.getcol(t).tocoo()) if direction == "in" else (lambda m: m.getrow(t).tocoo())
    amounts = {}
    for word, m in ix.by_sign.items():
        block = pick(m)
        other = block.row if direction == "in" else block.col
        for k, v in zip(other.tolist(), block.data.tolist()):
            amounts.setdefault(k, {"excitatory": 0., "inhibitory": 0., "unsigned": 0.})[word] += v
    total = float(ix.type_in[t] if direction == "in" else ix.type_out[t])
    ranked = sorted(amounts.items(), key=lambda kv: (-sum(kv[1].values()), ix.type_names[kv[0]]))
    rows = [{"cell_type": ix.type_names[k], "super_class": str(ix.type_class[k]), "amount": sum(v.values()),
             **v, "share": sum(v.values()) / total if total else 0.} for k, v in ranked[:limit]]
    return rows, len(amounts)


def part(circuit: str, cell_type: str, limit: int = 8) -> dict:
    ix = index(circuit)
    t = ix.cell_type(cell_type)
    data = ix.data
    members = data.type_members[ix.type_names[t]]
    nts, counts = np.unique(np.asarray(data.transmitter, dtype=str)[members], return_counts=True)
    order = np.argsort(-counts, kind="stable")
    transmitters = [{"name": str(nts[k]), "neurons": int(counts[k]),
                     "sign": _sign_word(ix.signs[members][np.asarray(data.transmitter, dtype=str)[members] == nts[k]])}
                    for k in order]
    inputs, n_in = _partners(ix, t, "in", limit)
    outputs, n_out = _partners(ix, t, "out", limit)
    cell_classes = sorted({str(c) for c in np.asarray(data.cell_class, dtype=str)[members] if c})
    return {**ix.type_row(t), "circuit": ix.key, "cell_classes": cell_classes[:20], "transmitters": transmitters,
            "self_amount": float(ix.total[t, t]), "inputs": inputs, "outputs": outputs, "input_types": n_in,
            "output_types": n_out, "labels": labels(ix)}


def members(circuit: str, cell_type: str, side: str = "both", offset: int = 0, limit: int = 100) -> dict:
    ix = index(circuit)
    t = ix.cell_type(cell_type)
    data = ix.data
    chosen = data.type_members[ix.type_names[t]]
    if side in ("left", "right"):
        chosen = chosen[ix.sides[chosen] == side]
    chosen = chosen[np.argsort(-(ix.neuron_in[chosen] + ix.neuron_out[chosen]), kind="stable")]
    page = chosen[offset:offset + limit]
    rows = [{"id": data.ids[i], "side": str(ix.sides[i]), "transmitter": str(data.transmitter[i]),
             "sign": _sign_word(ix.signs[[i]]), "cell_class": str(data.cell_class[i]),
             "amount_in": float(ix.neuron_in[i]), "amount_out": float(ix.neuron_out[i])} for i in page]
    return {"circuit": ix.key, "cell_type": ix.type_names[t], "side": side, "total": int(len(chosen)),
            "offset": offset, "members": rows}


def matrix(circuit: str, level: str = "super_class", rows: list[str] | None = None, columns: list[str] | None = None,
           limit: int = MATRIX_DEFAULT, focus: str | None = None) -> dict:
    """The amounts between parts as a matrix: between super classes, or between the cell types of the row groups
    (presynaptic) and of the column groups (postsynaptic). No groups means every one. The strongest `limit` rows and
    columns are kept (a focused type always), grouped by super class and strongest first within each."""
    ix = index(circuit)
    for given in (rows, columns):
        if given is not None and len(given) > GROUPS_LIMIT:
            raise PartsRefused(f"Name at most {GROUPS_LIMIT} groups for the rows and for the columns.")
    row_groups = sorted({ix.group(g) for g in rows}) if rows else list(range(len(ix.class_names)))
    column_groups = sorted({ix.group(g) for g in columns}) if columns else list(range(len(ix.class_names)))
    if level == "super_class":
        if focus is not None:
            raise PartsRefused("A focused part needs the cell-type level.")
        block = {w: m[np.ix_(row_groups, column_groups)] for w, m in ix.class_by_sign.items()}
        r_keys, c_keys = row_groups, column_groups
        name = lambda k: ix.class_names[k]  # noqa: E731
        group = name
        size = lambda k: int(ix.counts[ix.class_of_type == k].sum())  # noqa: E731
        total = block["excitatory"] + block["inhibitory"] + block["unsigned"]
        r_order, c_order = np.arange(len(r_keys)), np.arange(len(c_keys))
        r_total, c_total = total.sum(axis=1), total.sum(axis=0)
        if len(r_keys) > limit or len(c_keys) > limit:
            r_order = np.sort(np.argsort(-r_total, kind="stable")[:limit])
            c_order = np.sort(np.argsort(-c_total, kind="stable")[:limit])
        shown = total[np.ix_(r_order, c_order)]
        cells_by = {w: b[np.ix_(r_order, c_order)] for w, b in block.items()}
        r_keys = [r_keys[i] for i in r_order]
        c_keys = [c_keys[i] for i in c_order]
        r_total, c_total = r_total[r_order], c_total[c_order]
        left_rows, left_columns = len(row_groups) - len(r_keys), len(column_groups) - len(c_keys)
        block_amount = float(total.sum())
    elif level == "cell_type":
        row_types = np.flatnonzero(np.isin(ix.class_of_type, row_groups))
        column_types = np.flatnonzero(np.isin(ix.class_of_type, column_groups))
        sub = ix.total[row_types][:, column_types].tocsr()
        r_all = np.asarray(sub.sum(axis=1)).ravel()
        c_all = np.asarray(sub.sum(axis=0)).ravel()
        focused = ix.cell_type(focus) if focus is not None else None

        def keep(types_, amounts):
            ranked = np.argsort(-amounts, kind="stable")
            ranked = ranked[amounts[ranked] > 0] if (amounts > 0).any() else ranked
            chosen = list(ranked[:limit])
            if focused is not None and focused in types_:
                at = int(np.flatnonzero(types_ == focused)[0])
                if at not in chosen:
                    chosen = chosen[:limit - 1] + [at]
            # grouped by super class (in the brain's class order), strongest first within each
            return sorted(chosen, key=lambda i: (ix.class_of_type[types_[i]], -amounts[i], ix.type_names[types_[i]]))

        r_pick, c_pick = keep(row_types, r_all), keep(column_types, c_all)
        r_keys, c_keys = [int(row_types[i]) for i in r_pick], [int(column_types[i]) for i in c_pick]
        cells_by = {w: np.asarray(m[r_keys][:, c_keys].todense()) for w, m in ix.by_sign.items()}
        shown = cells_by["excitatory"] + cells_by["inhibitory"] + cells_by["unsigned"]
        r_total, c_total = r_all[r_pick], c_all[c_pick]
        name = lambda k: ix.type_names[k]  # noqa: E731
        group = lambda k: str(ix.type_class[k])  # noqa: E731
        size = lambda k: int(ix.counts[k])  # noqa: E731
        left_rows, left_columns = len(row_types) - len(r_keys), len(column_types) - len(c_keys)
        block_amount = float(sub.sum())
    else:
        raise PartsRefused("The level is super_class or cell_type.")
    nonzero = np.argwhere(shown > 0)
    cells = [[int(i), int(j), float(shown[i, j]), float(cells_by["excitatory"][i, j]),
              float(cells_by["inhibitory"][i, j]), float(cells_by["unsigned"][i, j])] for i, j in nonzero]
    values = shown[shown > 0]
    shown_amount = float(shown.sum())
    return {"circuit": ix.key, "level": level,
            "rows": [{"key": name(k), "group": group(k), "neurons": size(k), "total": float(v)}
                     for k, v in zip(r_keys, r_total)],
            "columns": [{"key": name(k), "group": group(k), "neurons": size(k), "total": float(v)}
                        for k, v in zip(c_keys, c_total)],
            "cells": cells, "block_amount": block_amount, "shown_amount": shown_amount,
            "left_out": {"rows": left_rows, "columns": left_columns, "amount": max(0., block_amount - shown_amount)},
            "largest": float(values.max()) if values.size else 0., "smallest": float(values.min()) if values.size else 0.}
