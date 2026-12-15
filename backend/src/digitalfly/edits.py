"""Edited brains: a changed copy of a circuit, made by an ordered list of plain operations. A what-if, never measured
wiring (docs/EDITS.md).

    from digitalfly import edits
    ops = [{"op": "cut", "pre": {"types": ["LC10a"]}, "post": {"types": ["DNa02"]}},
           {"op": "sign", "parts": {"types": ["DNa02"]}, "sign": "inhibitory"}]
    edits.preview("fafb783-steering", ops)                     # the report; nothing is written
    edits.save("fafb783-steering", ops, name="no-lc10a")       # data/circuits/local/edit-no-lc10a.json
    edits.list_edits()
    edits.delete("edit-no-lc10a")

The operations, each checked against the circuit as the operations before it left it:

  cut     remove every connection from the `pre` parts onto the `post` parts (optionally one side of each, and only
          same-side or only crossing pairs)
  scale   multiply those connections by a factor above 0. Synapse counts stay whole: each becomes
          max(1, floor(count × factor + 0.5)), so a kept connection keeps at least one synapse, and the report says
          how many were held at 1. Relative weights (format 4) are multiplied exactly.
  remove  remove the neurons of some parts (or of one side of them) with every connection to or from them
  sign    set the sign of the neurons of some parts: excitatory, inhibitory, or unknown (no sign, so it follows
          other_transmitters). Signs sit on transmitters, so the neurons get a transmitter name of their own, such as
          "gaba (set excitatory by an edit)", and the copy's own sign rule gives it the sign: every model, the explorer
          and the Parts page read it as they read any sign rule. Format 1 and 2 copies become format 3 for this, with
          the fly's transmitter rule written out as their sign rule (the same signs).
  add     add a connection of a stated number of synapses (or weight) from every neuron of the `pre` parts onto every
          neuron of the `post` parts (on the chosen sides and pairs), where none exists. Self-connections are never
          added. This is invented wiring: every label of the copy says so.

A part is a cell type (a region in format 4) by its exact name, or a set saved on the Parts page (by its id), whose
parts are written into the operation. Every operation must change something, or it is refused with a sentence.

The body. A copy of a circuit with the fly body keeps the body only while every readout type keeps neurons on both
sides and the default input keeps neurons on both sides. Otherwise the copy has no body (format 3, body "none"): it
runs open loop and in the explorer, and the report says why. This is a rule, not a choice per edit.

The file. The parent's header is kept whole, unknown fields too, except: the title begins by saying the copy is
edited and not measured wiring; the kind says what is no longer data-derived; provenance.counts are the copy's own
(the parent's are kept in the edit block); and provenance.edit records the parent's name, title and SHA-256, the
whole chain of edits back to measured wiring, every operation in order with what it changed in numbers, and the
editor's version. Same parent and operations, same bytes (NumPy files are written with fixed zip times). The name
always starts with "edit-", a prefix no import, build or null draw uses, and only files this editor wrote are ever
replaced or deleted by it.

Labels: an edited copy is a what-if on data-derived wiring (engineered); added connections are invented; results on
it describe this simulation of a changed brain, not the animal.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
import io
import json
import os
from pathlib import Path
import re
import threading
import urllib.request
import uuid
import zipfile
from typing import Annotated, Any, Literal, Union
import numpy as np
from pydantic import Field, TypeAdapter, ValidationError, field_validator, model_validator
from scipy import sparse
from digitalfly.api.models import CellTypeName, CircuitName, StrictModel
from digitalfly.neural import connectome
from digitalfly.neural.connectome import CLASSIC_SIGNS, INPUT_SUPER_CLASS, MAX_TOTAL_WEIGHT, REQUIRED_PROVENANCE

EDITOR_VERSION = 1
PREFIX = "edit-"
FIT_PREFIX = "edit-fit-"  # kept for fitted brains (digitalfly.fit): no plain edit is saved under it
GENERATOR = "digitalfly.edits"
OPERATION_LIMIT = 50  # operations in one edit
PARTS_LIMIT = 500  # parts named in one operation
ADD_LIMIT = 100_000  # connections one add operation may create
ADD_TOTAL_LIMIT = 200_000  # connections all the add operations of one edit may create together
WORK_LIMIT = 150_000_000  # the parent's connections × operations: what one edit may work through (see docs/EDITS.md)
TINY = float(np.finfo(np.float64).tiny)  # the smallest normal float: a relative weight must stay at least this
FACTOR_LIMIT = 1000.
CHAIN_LIMIT = 20  # edits of edits
MATRIX_PARTS = 16  # rows and columns of the preview's matrix
PARTNERS = 8  # partners of the close-up, each way
LISTED = 40  # parts named in a "lost every input" list
NOTE_LENGTH = 300
LABEL = "edited copy (what-if) of data-derived wiring; not measured wiring"
INVENTED = "includes invented connections, which no data gives"
EditName = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,57}$",
                                description='The name after "edit-": lower-case letters, digits, - and _')]
SET_ID = r"^[a-f0-9]{12}$"
Side = Literal["both", "left", "right"]
Pairs = Literal["all", "same-side", "crossing"]
SIGN_VALUES = {"excitatory": 1, "inhibitory": -1, "unknown": None}
_lock = threading.Lock()
try:
    import fcntl
except ImportError:  # no POSIX locks (Windows): an exclusive marker file instead
    fcntl = None
# Running copies of the app say here where they listen, so the command line can ask them what they are using.
APPS_DIR = connectome.ROOT / ".cache" / "apps"


class EditRefused(ValueError):
    """An operation that does not fit the circuit (422), with the sentence that says why."""


class EditConflict(ValueError):
    """A name that is taken by something the editor may not replace, or a file in use (409)."""


# ------------------------------------------------------------------------------------------------------ requests

class Parts(StrictModel):
    """Cell types (regions in format 4) by exact name, a saved set by id, or both, on one side or both."""
    types: list[CellTypeName] = Field(default_factory=list, max_length=PARTS_LIMIT)
    set: str | None = Field(default=None, pattern=SET_ID, description="A set saved on the Parts page, by its id")
    side: Side = "both"

    @model_validator(mode="after")
    def named(self):
        if not self.types and self.set is None:
            raise ValueError("Name at least one part, or a saved set.")
        return self


class Cut(StrictModel):
    """Remove every connection from the pre parts onto the post parts."""
    op: Literal["cut"]
    pre: Parts
    post: Parts
    pairs: Pairs = Field(default="all", description="all, same-side (left onto left, right onto right) or crossing")


class Scale(StrictModel):
    """Multiply those connections by a factor (synapse counts round to whole numbers, at least 1)."""
    op: Literal["scale"]
    pre: Parts
    post: Parts
    pairs: Pairs = "all"
    factor: float = Field(gt=0, le=FACTOR_LIMIT)

    @field_validator("factor")
    @classmethod
    def changes(cls, value):
        if value == 1:
            raise ValueError("A factor of 1 changes nothing.")
        return value


class Remove(StrictModel):
    """Remove the neurons of some parts, with every connection to or from them."""
    op: Literal["remove"]
    parts: Parts


class SetSign(StrictModel):
    """Set the sign of the neurons of some parts."""
    op: Literal["sign"]
    parts: Parts
    sign: Literal["excitatory", "inhibitory", "unknown"]


class Add(StrictModel):
    """Add invented connections from every pre neuron onto every post neuron where none exists."""
    op: Literal["add"]
    pre: Parts
    post: Parts
    pairs: Pairs = "all"
    amount: float = Field(gt=0, le=1e6, description="Synapses per connection (a whole number) or the relative weight")


Operation = Annotated[Union[Cut, Scale, Remove, SetSign, Add], Field(discriminator="op")]
OPERATIONS = TypeAdapter(list[Operation])


class EditRequest(StrictModel):
    """POST /api/edits/preview: what an edit would change, before anything is written."""
    parent: CircuitName
    operations: list[Operation] = Field(min_length=1, max_length=OPERATION_LIMIT)
    name: EditName | None = None
    note: str | None = Field(default=None, max_length=NOTE_LENGTH,
                             description="The question the edit was made for, in a sentence")
    focus: CellTypeName | None = Field(default=None, description="The part the preview draws close up")

    @field_validator("note")
    @classmethod
    def plain(cls, value):
        if value is None:
            return None
        value = " ".join(value.split())
        if re.search(r"[\x00-\x1f\x7f<>]", value):
            raise ValueError("The note is plain text without angle brackets.")
        return value or None


class SaveRequest(EditRequest):
    """POST /api/edits: save the edit as a circuit under edit-NAME."""
    replace: bool = Field(default=False, description="Replace an earlier edit of this name (never anything else)")


class EditPartsRecord(StrictModel):
    types: list[str]
    side: str
    set: dict[str, str] | None = None


class EditOperation(StrictModel):
    """One operation as the file records it, with what it changed in numbers and in a sentence."""
    number: int
    op: str
    text: str
    changes: dict[str, Any]
    pre: EditPartsRecord | None = None
    post: EditPartsRecord | None = None
    parts: EditPartsRecord | None = None
    pairs: str | None = None
    factor: float | None = None
    sign: str | None = None
    amount: float | None = None
    invented: bool | None = None


class EditAxis(StrictModel):
    key: str
    removed: bool
    resigned: bool


class EditCell(StrictModel):
    row: int
    column: int
    before: float
    after: float
    sign_before: float
    sign_after: float
    changed: bool


class EditMatrix(StrictModel):
    """The cells of the part-to-part matrix the edit touches, before and after (rows send, columns receive)."""
    rows: list[EditAxis]
    columns: list[EditAxis]
    cells: list[EditCell]


class EditPartner(StrictModel):
    cell_type: str
    before: float
    after: float
    sign_before: float
    sign_after: float
    removed: bool


class EditCloseUp(StrictModel):
    """One part's strongest inputs and outputs before and after the edit."""
    cell_type: str
    inputs: list[EditPartner]
    outputs: list[EditPartner]
    self_before: float
    self_after: float
    removed: bool
    resigned: bool
    neurons_before: int
    neurons_after: int
    sign_before: str
    sign_after: str


class EditListed(StrictModel):
    names: list[str]
    count: int


class EditSignClass(StrictModel):
    neurons: int
    amount: float


class EditReport(StrictModel):
    """What an edit changes, before and after saving (POST /api/edits/preview, and inside POST /api/edits)."""
    parent: dict[str, Any]
    name: str = Field(description="The circuit name it is (or would be) saved under")
    title: str
    note: str | None
    words: dict[str, str]
    operations: list[EditOperation]
    totals: dict[str, dict[str, Any]]
    lost_inputs: EditListed
    lost_outputs: EditListed
    signs: dict[str, dict[str, EditSignClass]]
    body: dict[str, Any]
    format: dict[str, Any]
    invented: int
    warnings: list[str]
    chain: list[dict[str, Any]]
    labels: dict[str, str]
    matrix: EditMatrix
    close_up: EditCloseUp | None


class EditSaved(StrictModel):
    name: str
    format: str
    sha256: str
    bytes: int
    replaced: bool
    title: str
    report: EditReport


class EditItem(StrictModel):
    """One edited brain on this computer (GET /api/edits)."""
    name: str
    title: str | None
    format: str
    version: int | None
    parent: str | None
    parent_title: str | None
    parent_sha256: str | None
    parent_exists: bool
    parent_changed: bool = Field(description="The parent's file differs from the one the edit was made from")
    chain: list[dict[str, Any]]
    operations: list[dict[str, Any]]
    text: list[str]
    note: str | None
    invented_connections: int
    parts_removed: list[str] = Field(description="Parts the edit removed whole")
    body: str
    neurons: int | None
    connections: int | None
    editor_version: int | None
    bytes: int
    sha256: str


class EditList(StrictModel):
    edits: list[EditItem]


# ------------------------------------------------------------------------------------------------------ the state

def _words(relative: bool) -> dict:
    if relative:
        return {"part": "region", "parts": "regions", "member": "node", "members": "nodes", "amount": "weight"}
    return {"part": "cell type", "parts": "cell types", "member": "neuron", "members": "neurons",
            "amount": "synapses"}


def _rule_signs(data) -> dict:
    """Sign per transmitter name as the file declares it: +1, −1, 0, or None for "other" (follows other_transmitters)."""
    if data.sign_rule is None:
        return {name: CLASSIC_SIGNS.get(name) for name in dict.fromkeys(data.transmitter.tolist())}
    return dict(data.sign_rule["signs"])


def _effective(sign) -> int:
    return 0 if sign is None else int(sign)


@dataclass
class _State:
    """The copy as the operations change it, over the parent's neuron and connection indices."""
    data: object
    alive: np.ndarray
    pre: np.ndarray
    post: np.ndarray
    weight: np.ndarray
    live: np.ndarray
    added: np.ndarray
    scaled: np.ndarray
    transmitter: np.ndarray  # names, per neuron
    rule: dict  # sign per transmitter name, the edited names included
    edited_names: dict = field(default_factory=dict)  # edited transmitter name -> {"base", "sign"}
    removed_by: dict = field(default_factory=dict)  # cell type -> number of the operation that removed it
    resigned: set = field(default_factory=set)  # cell types some of whose neurons had their sign set
    undirected: bool = False  # relative weights declared undirected: every operation acts on unordered pairs
    by: str = "an edit"  # what set an edited sign, in its transmitter name: "a fit" for a fitted brain (digitalfly.fit)
    added_total: int = 0
    keys: np.ndarray | None = None  # pre × n + post of the live connections, sorted; None when it must be rebuilt

    def live_keys(self) -> np.ndarray:
        if self.keys is None:
            n = len(self.data.ids)
            self.keys = np.sort(self.pre[self.live].astype(np.int64) * n + self.post[self.live])
        return self.keys

    @classmethod
    def of(cls, data) -> "_State":
        m = len(data.pre)
        rule = _rule_signs(data)
        edited = dict(((data.sign_rule or {}).get("edited") or {}))
        return cls(data, np.ones(len(data.ids), dtype=bool), data.pre.copy(), data.post.copy(), data.synapses.copy(),
                   np.ones(m, dtype=bool), np.zeros(m, dtype=bool), np.zeros(m, dtype=bool),
                   np.asarray(data.transmitter, dtype=object).copy(), rule, edited, undirected=undirected(data))

    def signs(self) -> np.ndarray:
        """Sign per neuron with unsigned transmitters left out (other_transmitters "excluded")."""
        table = {name: _effective(sign) for name, sign in self.rule.items()}
        return np.array([table[t] for t in self.transmitter.tolist()], dtype=np.float64) if len(self.transmitter) \
            else np.zeros(0)


def _relative(data) -> bool:
    return connectome.relative_weights(data)


def undirected(data) -> bool:
    """Whether a circuit's relative weights are declared undirected: each pair is two connections of one weight, and
    an edit changes both together (as digitalfly.nulls.undirected)."""
    return _relative(data) and (getattr(data, "weight_info", None) or {}).get("direction") == "undirected"


def _pair_count(state: _State, mask: np.ndarray) -> int:
    """Unordered pairs among selected connections of an undirected brain: a self-connection is one pair alone."""
    loops = int((mask & (state.pre == state.post)).sum())
    return loops + (int(mask.sum()) - loops) // 2


def _resolve_set(set_id: str) -> dict:
    from digitalfly.data import partsets
    try:
        found = next((s for s in partsets.list_sets() if s["id"] == set_id), None)
    except partsets.SetsStorageError as exc:
        raise EditRefused(f"The saved sets cannot be read: {exc}") from exc
    if found is None:
        raise EditRefused(f"There is no saved set with id {set_id}.")
    return found


def _parts(state: _State, parts: Parts, where: str) -> tuple[np.ndarray, dict]:
    """(living neuron indices, the parts as the file records them) of a part list, or a refusal naming what is wrong."""
    data, words = state.data, _words(_relative(state.data))
    names = list(dict.fromkeys(t.strip() for t in parts.types))
    record = {"types": [], "side": parts.side}
    if parts.set is not None:
        chosen = _resolve_set(parts.set)
        record["set"] = {"id": chosen["id"], "name": chosen["name"], "circuit": chosen["circuit"]}
        names += [p for p in chosen["parts"] if p not in names]
        gone = [p for p in chosen["parts"] if p not in data.type_members]
        if gone:
            raise EditRefused(f"The set {chosen['name']!r} ({where}) names {words['parts']} the {data.key} circuit "
                              f"does not have: {', '.join(gone[:5])}{' and more' if len(gone) > 5 else ''}.")
    if len(names) > PARTS_LIMIT:
        raise EditRefused(f"Name at most {PARTS_LIMIT} {words['parts']} in one operation ({where}).")
    chosen = []
    for name in names:
        if name not in data.type_members:
            folded = [t for t in data.type_names if t.casefold() == name.casefold()]
            raise EditRefused(f"The {data.key} circuit has no {words['part']} named {name!r} ({where})."
                              + (f" Did you mean {', '.join(folded)}?" if folded else ""))
        if name in state.removed_by:
            raise EditRefused(f"{name} ({where}) was removed by operation {state.removed_by[name]}, so nothing of "
                              "it is left to edit. Change the order, or leave it out.")
        members = data.type_members[name]
        members = members[state.alive[members]]
        if parts.side != "both":
            members = members[data.side[members] == parts.side]
            if not len(members):
                raise EditRefused(f"{name} has no {parts.side} {words['members']} left in this brain ({where}).")
        chosen.append(members)
    record["types"] = names
    return (np.unique(np.concatenate(chosen)) if chosen else np.zeros(0, dtype=np.int64)), record


def _pairing(data, pre: np.ndarray, post: np.ndarray, pairs: str) -> np.ndarray:
    if pairs == "all":
        return np.ones(len(pre), dtype=bool)
    a, b = data.side[pre], data.side[post]
    sided = np.isin(a, ["left", "right"]) & np.isin(b, ["left", "right"])
    return sided & ((a == b) if pairs == "same-side" else (a != b))


PAIR_WORDS = {"all": "", "same-side": " on the same side", "crossing": " crossing the midline"}


def _between(state: _State, op, where: str):
    pre, pre_record = _parts(state, op.pre, f"{where}, from")
    post, post_record = _parts(state, op.post, f"{where}, onto")
    chosen = np.isin(state.pre, pre) & np.isin(state.post, post)
    if state.undirected:  # unordered pairs: both directions of every chosen pair, so the copy stays symmetric
        chosen |= np.isin(state.pre, post) & np.isin(state.post, pre)
    mask = state.live & chosen
    mask &= _pairing(state.data, state.pre, state.post, op.pairs)
    return mask, pre_record, post_record


def _amount(values) -> float:
    return float(np.sum(values)) if len(values) else 0.


def _shown(record: dict) -> str:
    names = record["types"]
    text = record["set"]["name"] if "set" in record and len(names) > 3 else (
        ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else ""))
    return text + ("" if record["side"] == "both" else f" ({record['side']})")


def _nothing_between(state, op, pre_record, post_record) -> str:
    words = _words(_relative(state.data))
    return (f"No connection runs from {_shown(pre_record)} onto {_shown(post_record)}{PAIR_WORDS[op.pairs]} in this "
            f"brain, so there is nothing to {op.op}. ({words['amount'].capitalize()} between parts are on the Parts "
            "page.)")


def _cut(state: _State, op: Cut, where: str) -> dict:
    mask, pre_record, post_record = _between(state, op, where)
    if not mask.any():
        raise EditRefused(_nothing_between(state, op, pre_record, post_record))
    removed = state.weight[mask]
    self_loops = int((state.pre[mask] == state.post[mask]).sum())
    state.live &= ~mask
    state.keys = None
    return {"record": {"op": "cut", "pre": pre_record, "post": post_record, "pairs": op.pairs},
            "changes": {"connections_removed": int(mask.sum()), "amount_removed": _amount(removed),
                        "self_connections_removed": self_loops, "added_removed": int((mask & state.added).sum()),
                        **({"pairs_removed": _pair_count(state, mask)} if state.undirected else {})}}


def _scale(state: _State, op: Scale, where: str) -> dict:
    mask, pre_record, post_record = _between(state, op, where)
    if not mask.any():
        raise EditRefused(_nothing_between(state, op, pre_record, post_record))
    before = state.weight[mask]
    changes = {}
    if _relative(state.data):
        after = before * op.factor
        held = 0
        if not (np.isfinite(after).all() and (after >= TINY).all()):
            raise EditRefused(f"Scaling by {op.factor:g} leaves some weights too small (or too large) to be stored as "
                              "relative weights, which must be finite and at least 2.2e-308. Choose a factor nearer 1.")
    else:
        exact = before * op.factor
        after = np.maximum(1., np.floor(exact + .5))
        held = int(((exact < .5) & (after == 1)).sum())
        if after.max() > np.iinfo(np.int32).max:
            raise EditRefused(f"Scaling by {op.factor:g} would give a connection more than {np.iinfo(np.int32).max:,} "
                              "synapses. Choose a smaller factor.")
        if (after == before).all():
            raise EditRefused(f"Scaling by {op.factor:g} and rounding to whole synapses leaves every one of these "
                              f"{int(mask.sum()):,} connections as it was. Choose a factor further from 1.")
        threshold = connectome.ConnectomeParameters().synapse_threshold
        changes = {"held_at_one": held, "rounding": "max(1, floor(count × factor + 0.5))",
                   "below_default_threshold": int(((after < threshold) & (before >= threshold)).sum()),
                   "default_threshold": threshold}
    state.weight[mask] = after
    state.scaled |= mask
    return {"record": {"op": "scale", "pre": pre_record, "post": post_record, "pairs": op.pairs,
                       "factor": op.factor},
            "changes": {"connections_changed": int(mask.sum()), "amount_before": _amount(before),
                        "amount_after": _amount(after),
                        **({"pairs_changed": _pair_count(state, mask)} if state.undirected else {}),
                        "achieved_factor": _amount(after) / _amount(before) if _amount(before) else None, **changes}}


def _remove(state: _State, op: Remove, where: str, number: int) -> dict:
    data = state.data
    neurons, record = _parts(state, op.parts, where)
    gone = np.zeros(len(data.ids), dtype=bool)
    gone[neurons] = True
    if not (state.alive & ~gone).any():
        raise EditRefused(f"Operation {number} would remove every {_words(_relative(data))['member']} of the brain, "
                          "and nothing would be left to run.")
    touched = state.live & (gone[state.pre] | gone[state.post])
    sides = data.side[neurons]
    state.alive[neurons] = False
    state.live &= ~touched
    state.keys = None
    whole = []
    for name in record["types"]:
        if not state.alive[data.type_members[name]].any():
            state.removed_by[name] = number
            whole.append(name)
    return {"record": {"op": "remove", "parts": record},
            "changes": {"neurons_removed": int(len(neurons)), "left": int((sides == "left").sum()),
                        "right": int((sides == "right").sum()),
                        "other": int(len(neurons) - (sides == "left").sum() - (sides == "right").sum()),
                        "connections_removed": int(touched.sum()), "amount_removed": _amount(state.weight[touched]),
                        "parts_removed": whole}}


def _base(state: _State, name: str) -> str:
    return state.edited_names.get(name, {}).get("base", name)


def _sign_name(base: str, sign, by: str = "an edit") -> str:
    return f"{base} ({'sign removed' if sign is None else 'set ' + ('excitatory' if sign == 1 else 'inhibitory')} " \
           f"by {by})"


def _sign(state: _State, op: SetSign, where: str) -> dict:
    data = state.data
    neurons, record = _parts(state, op.parts, where)
    target = SIGN_VALUES[op.sign]
    current = [state.rule[t] for t in state.transmitter[neurons].tolist()]
    change = np.array([s != target for s in current], dtype=bool)
    words = _words(_relative(data))
    if not change.any():
        said = "no sign" if target is None else op.sign
        raise EditRefused(f"Every {words['member']} of {_shown(record)} already has {said} under this brain's rule, "
                          "so setting it changes nothing.")
    before = {"excitatory": 0, "inhibitory": 0, "unsigned": 0}
    for s in np.array(current, dtype=object)[change].tolist():
        before[{1: "excitatory", -1: "inhibitory"}.get(_effective(s), "unsigned")] += 1
    for i in neurons[change]:
        base = _base(state, state.transmitter[i])
        name = base if state.rule.get(base) == target else _sign_name(base, target, state.by)
        if name not in state.rule:
            state.rule[name] = target
            state.edited_names[name] = {"base": base, "sign": target}
        state.transmitter[i] = name
    state.resigned.update(record["types"])
    out = state.live & np.isin(state.pre, neurons[change])
    return {"record": {"op": "sign", "parts": record, "sign": op.sign},
            "changes": {"neurons_changed": int(change.sum()), "neurons_unchanged": int((~change).sum()),
                        "from": before, "connections_resigned": int(out.sum()),
                        "amount_resigned": _amount(state.weight[out])}}


def _add(state: _State, op: Add, where: str) -> dict:
    data = state.data
    relative = _relative(data)
    if not relative and op.amount != int(op.amount):
        raise EditRefused(f"Synapse counts are whole numbers, so {op.amount:g} cannot be added. Give a whole number "
                          "of synapses per connection.")
    if relative and op.amount < TINY:
        raise EditRefused(f"A weight of {op.amount:g} is too small to be stored as a relative weight, which must be at "
                          "least 2.2e-308.")
    pre, pre_record = _parts(state, op.pre, f"{where}, from")
    post, post_record = _parts(state, op.post, f"{where}, onto")
    if len(pre) * len(post) > ADD_LIMIT * 4:
        raise EditRefused(f"Adding from {len(pre):,} onto {len(post):,} {_words(relative)['members']} would make up to "
                          f"{len(pre) * len(post):,} connections. At most {ADD_LIMIT:,} may be added in one operation.")
    a, b = np.repeat(pre, len(post)), np.tile(post, len(pre))
    pairing = _pairing(data, a, b, op.pairs)
    self_pairs = int((pairing & (a == b)).sum())
    keep = pairing & (a != b)
    n = len(data.ids)
    if state.undirected:  # unordered pairs: each once, smaller index first, written in both directions below
        a, b = np.minimum(a, b), np.maximum(a, b)
        unique = np.unique(a[keep].astype(np.int64) * n + b[keep])
        a, b = unique // n, unique % n
        keep = np.ones(len(a), dtype=bool)
    existing = state.live_keys()  # sorted, so a search finds each candidate pair (np.isin is slow on 10⁶ keys)
    wanted = a.astype(np.int64) * n + b
    at = np.minimum(np.searchsorted(existing, wanted), max(len(existing) - 1, 0))
    taken = existing[at] == wanted if len(existing) else np.zeros(len(wanted), dtype=bool)
    already = int((keep & taken).sum())
    keep &= ~taken
    count = int(keep.sum())
    if not count:
        reason = "every such pair is already connected (scale those instead)" if already else \
            "there is no such pair" + (" other than a self-connection, which is never added" if self_pairs else "")
        raise EditRefused(f"Nothing to add from {_shown(pre_record)} onto {_shown(post_record)}"
                          f"{PAIR_WORDS[op.pairs]}: {reason}.")
    pairs = count
    if state.undirected:
        count *= 2
    if count > ADD_LIMIT:
        raise EditRefused(f"This would add {count:,} connections. At most {ADD_LIMIT:,} may be added in one operation.")
    if state.added_total + count > ADD_TOTAL_LIMIT:
        raise EditRefused(f"This would bring the connections the edit adds to {state.added_total + count:,}. One edit "
                          f"may add at most {ADD_TOTAL_LIMIT:,} connections in all.")
    state.added_total += count
    order = np.lexsort((b[keep], a[keep]))
    new_pre, new_post = a[keep][order], b[keep][order]
    if state.undirected:
        new_pre, new_post = np.concatenate([new_pre, new_post]), np.concatenate([new_post, new_pre])
    fresh = np.sort(new_pre.astype(np.int64) * n + new_post)
    state.keys = np.insert(existing, np.searchsorted(existing, fresh), fresh)
    state.pre = np.concatenate([state.pre, new_pre])
    state.post = np.concatenate([state.post, new_post])
    state.weight = np.concatenate([state.weight, np.full(count, float(op.amount))])
    state.live = np.concatenate([state.live, np.ones(count, dtype=bool)])
    state.added = np.concatenate([state.added, np.ones(count, dtype=bool)])
    state.scaled = np.concatenate([state.scaled, np.zeros(count, dtype=bool)])
    changes = {"connections_added": count, "amount_added": float(op.amount) * count, "already_connected": already,
               "self_pairs_skipped": self_pairs, **({"pairs_added": pairs} if state.undirected else {})}
    if not relative:
        threshold = connectome.ConnectomeParameters().synapse_threshold
        changes.update(below_default_threshold=count if op.amount < threshold else 0, default_threshold=threshold)
    return {"record": {"op": "add", "pre": pre_record, "post": post_record, "pairs": op.pairs,
                       "amount": int(op.amount) if not relative else float(op.amount), "invented": True},
            "changes": changes}


def _apply(data, operations, by: str = "an edit") -> tuple[_State, list[dict]]:
    if len(data.pre) * len(operations) > WORK_LIMIT:
        most = max(1, WORK_LIMIT // max(1, len(data.pre)))
        raise EditRefused(f"An edit of {len(operations)} operations on the {data.key} circuit, with {len(data.pre):,} "
                          f"connections, is too large to work out at once. On this brain one edit takes at most {most} "
                          "operations: save part of it, then edit the copy.")
    state = _State.of(data)
    state.by = by
    steps = []
    for number, op in enumerate(operations, start=1):
        where = f"operation {number}"
        if op.op == "cut":
            step = _cut(state, op, where)
        elif op.op == "scale":
            step = _scale(state, op, where)
        elif op.op == "remove":
            step = _remove(state, op, where, number)
        elif op.op == "sign":
            step = _sign(state, op, where)
        else:
            step = _add(state, op, where)
        steps.append(step)
    if not (state.live & state.alive[state.pre] & state.alive[state.post]).any():
        raise EditRefused("These operations leave no connection at all, so nothing would be left to run.")
    if _relative(data) and not _amount(state.weight[state.live]) <= MAX_TOTAL_WEIGHT:
        raise EditRefused(connectome.TOO_LARGE.format(total=_amount(state.weight[state.live])))
    return state, steps


# ------------------------------------------------------------------------------------------------------ the report

def _n(count: int, word: str) -> str:
    return f"{count:,} {word if count == 1 else word + 's'}"


def _op_words(record: dict, changes: dict, relative: bool) -> str:
    """One operation and what it changed, in a plain sentence."""
    w = _words(relative)
    amount = (lambda v: f"{v:,.4g}") if relative else (lambda v: f"{int(round(v)):,}")
    kind = record["op"]
    both = any(k in changes for k in ("pairs_removed", "pairs_changed", "pairs_added"))
    if kind in ("cut", "scale", "add"):
        between = f"{_shown(record['pre'])} onto {_shown(record['post'])}{PAIR_WORDS[record['pairs']]}" + (
            " (both directions, as the brain is undirected)" if both else "")
    if kind == "cut":
        n = changes["connections_removed"]
        counted = (f"{_n(changes['pairs_removed'], 'pair')} ({_n(n, 'connection')})" if both
                   else _n(n, "connection"))
        return f"Cut {between}. {counted} and {amount(changes['amount_removed'])} {w['amount']} removed."
    if kind == "scale":
        counted = (f"{_n(changes['pairs_changed'], 'pair')} ({_n(changes['connections_changed'], 'connection')})"
                   if both else _n(changes['connections_changed'], 'connection'))
        text = (f"Scale {between} by {record['factor']:g}. {counted} go from "
                f"{amount(changes['amount_before'])} to {amount(changes['amount_after'])} {w['amount']}.")
        if changes.get("held_at_one"):
            text += f" {changes['held_at_one']:,} were held at 1 synapse."
        return text
    if kind == "remove":
        n = changes["neurons_removed"]
        return (f"Remove {_shown(record['parts'])}. {n:,} {w['member'] if n == 1 else w['members']} and "
                f"{_n(changes['connections_removed'], 'connection')} ({amount(changes['amount_removed'])} {w['amount']}) "
                "removed.")
    if kind == "sign":
        said = "no sign" if record["sign"] == "unknown" else record["sign"]
        n = changes["neurons_changed"]
        sends = "it sends" if n == 1 else "they send"
        return (f"Set {_shown(record['parts'])} to {said}. {n:,} {w['member'] if n == 1 else w['members']} and the "
                f"{_n(changes['connections_resigned'], 'connection')} {sends} change sign.")
    n = changes["connections_added"]
    counted = (f"{_n(changes['pairs_added'], 'invented pair')} ({_n(n, 'connection')})" if both
               else f"{n:,} invented {'connection' if n == 1 else 'connections'}")
    return f"Add {amount(record['amount'])} {w['amount']} {'each ' if n > 1 else ''}from {between}. {counted}."



def _sign_classes(signs: np.ndarray, alive: np.ndarray, pre, weight, live) -> dict:
    out = {}
    for word, test in (("excitatory", lambda s: s > 0), ("inhibitory", lambda s: s < 0), ("unsigned", lambda s: s == 0)):
        on = test(signs)
        out[word] = {"neurons": int((on & alive).sum()), "amount": _amount(weight[live & on[pre]])}
    return out


def _type_amounts(data, pre, post, weight, live) -> tuple[np.ndarray, np.ndarray]:
    t = len(data.type_names)
    ti = data.type_index
    return (np.bincount(ti[post[live]], weights=weight[live], minlength=t),
            np.bincount(ti[pre[live]], weights=weight[live], minlength=t))


def _body(data, state: _State) -> dict:
    """Whether the copy keeps the fly body, by the rule in the module's docstring."""
    if data.body != "fly":
        return {"parent": data.body, "copy": data.body, "reasons": [],
                "text": "The parent has no body, so the copy has none."}
    reasons = []
    for name in data.defaults.get("readout_types", []):
        members = data.type_members[name]
        members = members[state.alive[members]]
        missing = [s for s in ("left", "right") if not (data.side[members] == s).any()]
        if missing:
            reasons.append(f"the readout {name} has no {' or '.join(missing)} neurons left")
    mask = connectome.default_input(data)[0] & state.alive
    missing = [s for s in ("left", "right") if not (mask & (data.side == s)).any()]
    if missing:
        reasons.append(f"the default input has no {' or '.join(missing)} neurons left")
    if reasons:
        return {"parent": "fly", "copy": "none", "reasons": reasons,
                "text": f"The copy has no body, because {' and '.join(reasons)}. It runs open loop and in the "
                        "explorer, not in the Workbench."}
    return {"parent": "fly", "copy": "fly", "reasons": [],
            "text": "The copy keeps the fly body: every readout type and the default input still have neurons on "
                    "both sides. It runs in the Workbench too."}


def _format(data, state: _State, body: dict, fitted: bool = False) -> dict:
    if data.version >= 3:
        return {"parent": data.version, "copy": data.version, "text": ""}
    why = [w for w, needed in (("carry its own sign rule", _uses_edited(state)),
                               ("declare that it has no body", body["copy"] == "none"),
                               ("carry its fitted settings", fitted)) if needed]
    if not why:
        return {"parent": data.version, "copy": data.version, "text": ""}
    return {"parent": data.version, "copy": 3,
            "text": f"The copy is written as format 3 so that it can {' and '.join(why)}. The fly's transmitter rule "
                    "is written out as its sign rule, with the same signs."}


def _uses_edited(state: _State) -> bool:
    alive = state.transmitter[state.alive]
    return any(t in state.edited_names for t in dict.fromkeys(alive.tolist()))


def _listed(names: list[str]) -> dict:
    return {"names": names[:LISTED], "count": len(names)}


def _matrix(data, state: _State, steps: list[dict], before_signs: np.ndarray, after_signs: np.ndarray) -> dict:
    """The cells of the type matrix the edit touches: the parts the operations name (rows the senders, columns the
    receivers), and for removed or re-signed parts their strongest partners, before and after."""
    t = len(data.type_names)
    ti = data.type_index
    rows, columns = [], []
    for step in steps:
        r = step["record"]
        if "pre" in r:
            rows += r["pre"]["types"]
            columns += r["post"]["types"]
        else:
            rows += r["parts"]["types"]
            columns += r["parts"]["types"]

    def matrix(pre, post, weight, live, signs):
        m = sparse.csr_matrix((weight[live], (ti[pre[live]], ti[post[live]])), shape=(t, t))
        m.sum_duplicates()
        s = sparse.csr_matrix((weight[live] * signs[pre[live]], (ti[pre[live]], ti[post[live]])), shape=(t, t))
        s.sum_duplicates()
        return m, s

    m = len(data.pre)
    before, before_signed = matrix(data.pre, data.post, data.synapses, np.ones(m, dtype=bool), before_signs)
    after, after_signed = matrix(state.pre, state.post, state.weight, state.live, after_signs)
    index = {name: i for i, name in enumerate(data.type_names)}
    rows = list(dict.fromkeys(rows))
    columns = list(dict.fromkeys(columns))
    # Partners of removed or re-signed parts: the strongest inputs (rows) and outputs (columns), measured before.
    for step in steps:
        r = step["record"]
        if r["op"] in ("remove", "sign"):
            for name in r["parts"]["types"][:4]:
                i = index[name]
                outs = before.getrow(i).toarray().ravel()
                ins = before.getcol(i).toarray().ravel()
                columns += [data.type_names[k] for k in np.argsort(-outs, kind="stable")[:4] if outs[k] > 0]
                rows += [data.type_names[k] for k in np.argsort(-ins, kind="stable")[:4] if ins[k] > 0]
    rows = list(dict.fromkeys(rows))[:MATRIX_PARTS]
    columns = list(dict.fromkeys(columns))[:MATRIX_PARTS]
    r_i = [index[n] for n in rows]
    c_i = [index[n] for n in columns]
    blocks = {k: np.asarray(v[r_i][:, c_i].todense()) for k, v in
              (("before", before), ("after", after), ("before_signed", before_signed), ("after_signed", after_signed))}
    cells = []
    for i in range(len(rows)):
        for j in range(len(columns)):
            b, a = float(blocks["before"][i, j]), float(blocks["after"][i, j])
            if b == 0 and a == 0:
                continue
            sb = float(np.sign(blocks["before_signed"][i, j])) if b else 0.
            sa = float(np.sign(blocks["after_signed"][i, j])) if a else 0.
            cells.append({"row": i, "column": j, "before": b, "after": a, "sign_before": sb, "sign_after": sa,
                          "changed": bool(b != a or sb != sa)})
    gone = set(state.removed_by)
    return {"rows": [{"key": n, "removed": n in gone, "resigned": n in state.resigned} for n in rows],
            "columns": [{"key": n, "removed": n in gone, "resigned": n in state.resigned} for n in columns],
            "cells": cells}


def _close_up(data, state: _State, focus: str, before_signs, after_signs) -> dict:
    """One part's strongest inputs and outputs before the edit and after it."""
    ti = data.type_index
    f = data.type_names.index(focus)

    def side(pre, post, weight, live, signs, direction):
        ours = live & ((ti[post] == f) if direction == "in" else (ti[pre] == f))
        other = ti[pre[ours]] if direction == "in" else ti[post[ours]]
        amount = np.bincount(other, weights=weight[ours], minlength=len(data.type_names))
        signed = np.bincount(other, weights=weight[ours] * signs[pre[ours]], minlength=len(data.type_names))
        return amount, signed

    m = len(data.pre)
    out = {}
    for direction in ("in", "out"):
        b, bs = side(data.pre, data.post, data.synapses, np.ones(m, dtype=bool), before_signs, direction)
        a, as_ = side(state.pre, state.post, state.weight, state.live, after_signs, direction)
        b[f], a[f] = 0, 0  # a part's connections onto itself are counted separately
        ranked = np.argsort(-np.maximum(b, a), kind="stable")
        chosen = [int(k) for k in ranked[:PARTNERS] if max(b[k], a[k]) > 0]
        # Changed partners past the strongest few are drawn too, so no edit is hidden by the cut-off.
        changed = [int(k) for k in np.flatnonzero((b != a) | (np.sign(bs) != np.sign(as_)))
                   if k not in chosen and k != f]
        chosen += changed[:max(0, PARTNERS + 4 - len(chosen))]
        out[direction] = [{"cell_type": data.type_names[k], "before": float(b[k]), "after": float(a[k]),
                           "sign_before": float(np.sign(bs[k])), "sign_after": float(np.sign(as_[k])),
                           "removed": data.type_names[k] in state.removed_by} for k in chosen]
    loops_b = data.synapses[(ti[data.pre] == f) & (ti[data.post] == f)].sum()
    sel = state.live & (ti[state.pre] == f) & (ti[state.post] == f)
    members = data.type_members[focus]
    return {"cell_type": focus, "inputs": out["in"], "outputs": out["out"], "self_before": float(loops_b),
            "self_after": float(state.weight[sel].sum()), "removed": focus in state.removed_by,
            "resigned": focus in state.resigned, "neurons_before": int(len(members)),
            "neurons_after": int(state.alive[members].sum()),
            "sign_before": connectome_sign_word(before_signs[members]),
            "sign_after": connectome_sign_word(after_signs[members][state.alive[members]])}


def connectome_sign_word(values: np.ndarray) -> str:
    present = set(np.unique(values).tolist())
    if not present or present == {0.0}:
        return "unsigned"
    if present == {1.0}:
        return "excitatory"
    if present == {-1.0}:
        return "inhibitory"
    return "mixed"


def _focus(steps: list[dict], asked: str | None, data) -> str | None:
    if asked is not None:
        if asked not in data.type_members:
            raise EditRefused(f"The {data.key} circuit has no {_words(_relative(data))['part']} named {asked!r} to "
                              "draw close up.")
        return asked
    for step in steps:  # the first part that receives or is changed
        r = step["record"]
        names = r["post"]["types"] if "post" in r else r["parts"]["types"]
        if names:
            return names[0]
    return None


def _chain(data) -> list[dict]:
    """Every step to this circuit, measured wiring first and this circuit last, each with its kind: "measured",
    "edited" (with its operations) or "null draw" (a shuffled-wiring draw, with its family and seed). A draw keeps its
    parent's header whole, so a draw of an edited brain carries both that edit's record and its own null_draw block:
    the edit made the draw's parent. An edit never keeps its parent's null_draw block (_header), so the two never
    stand the other way round."""
    prov = data.provenance
    edit = prov.get("edit") if isinstance(prov.get("edit"), dict) else None
    null = prov.get("null_draw") if isinstance(prov.get("null_draw"), dict) else None
    entry = {"name": data.key, "title": data.name, "sha256": data.sha256}
    drawn = (lambda: {**entry, "kind": "null draw", "family": null.get("family"), "seed": null.get("seed")}) if null \
        else None
    parent = (null or {}).get("parent") or {}
    step = {"name": parent.get("name"), "title": parent.get("title"), "sha256": parent.get("sha256")}
    # A fitted brain (digitalfly.fit) is a step of its own kind, so that its edits and draws say their parent was fitted.
    if edit and null:
        kind = "fitted" if null.get("fitted_parent") else "edited"
        return [*edit.get("chain", []), {**step, "kind": kind, "operations": edit.get("operations", [])}, drawn()]
    if edit:
        kind = "fitted" if isinstance(prov.get("fit"), dict) else "edited"
        return [*edit.get("chain", []), {**entry, "kind": kind, "operations": edit.get("operations", [])}]
    if null:
        return [{**step, "kind": "measured"}, drawn()]
    return [{**entry, "kind": "measured"}]


def _fit_title(data, fit: dict) -> str:
    """A fitted brain's title (digitalfly.fit): it says first that it is fitted and not measured."""
    chosen = [s for s in fit.get("settings") or [] if s.get("verdict") != "unseen"]
    said = []
    for s in chosen[:3]:
        if s.get("kind") == "sign":
            said.append(f"{s.get('part')} {'+1' if (s.get('sign') or 0) > 0 else '-1'}")
        else:
            said.append(f"{s.get('kind', '').replace('_', ' ')}{' of ' + s['part'] if s.get('part') else ''} "
                        f"{float(s.get('fitted') or 0):.3g}")
    targets = len([t for t in fit.get("targets") or [] if t.get("role") == "fitted"])
    title = (f"FITTED, not measured: {data.name} with {len(chosen)} {'setting' if len(chosen) == 1 else 'settings'} "
             f"fitted to {targets} {'target' if targets == 1 else 'targets'}"
             + (f" ({'; '.join(said)}{'; …' if len(chosen) > 3 else ''})" if said else ""))
    return title if len(title) <= 240 else title[:239] + "…"


def _title(data, steps: list[dict], invented: bool) -> str:
    n = len(steps)
    head = "EDITED, with invented connections, not measured wiring" if invented else "EDITED, not measured wiring"
    short = "; ".join(_short(s["record"]) for s in steps[:3]) + ("; …" if n > 3 else "")
    title = f"{head}: {data.name} with {n} {'edit' if n == 1 else 'edits'} ({short})"
    return title if len(title) <= 240 else title[:239] + "…"


def _short(record: dict) -> str:
    names = lambda r: _shown(r) if len(r["types"]) <= 2 else f"{len(r['types'])} parts"  # noqa: E731
    kind = record["op"]
    if kind == "cut":
        return f"cut {names(record['pre'])} → {names(record['post'])}"
    if kind == "scale":
        return f"{names(record['pre'])} → {names(record['post'])} ×{record['factor']:g}"
    if kind == "remove":
        return f"removed {names(record['parts'])}"
    if kind == "sign":
        return f"{names(record['parts'])} set {'to no sign' if record['sign'] == 'unknown' else record['sign']}"
    return f"added {names(record['pre'])} → {names(record['post'])}"


def _kind(data, steps: list[dict], header_kind: str | None, fitted: bool = False) -> str:
    if fitted:  # a fitted brain (digitalfly.fit): its signs, gains and multipliers were chosen by a fit to targets
        text = ("Fitted copy (digitalfly.fit, written by digitalfly.edits), a what-if and not measured wiring. A fit to "
                "targets chose its free settings: the signs set here"
                + (f" (operation {', '.join(str(k) for k in range(1, len(steps) + 1))})" if steps else " (none)")
                + ", and the gains and output multipliers in provenance.fit, which are its suggested parameters. The "
                  "connections are the parent's. Fitted settings are not measured, not learned biology and not "
                  "validated.")
        return text + (f" Parent: {header_kind}" if header_kind else "")
    done = {}
    for number, step in enumerate(steps, start=1):
        done.setdefault(step["record"]["op"], []).append(str(number))
    what = {"cut": "connections removed", "scale": "connection strengths scaled", "remove": "parts removed",
            "sign": "signs set", "add": "connections invented"}
    listed = ", ".join(f"{what[k]} (operation {', '.join(v)})" for k, v in done.items())
    text = (f"Edited copy ({GENERATOR}), a what-if and not measured wiring. Not data-derived here: {listed}. Everything "
            "else is the parent's.")
    if "add" in done:
        text += " The added connections are invented: no data gives them."
    if "sign" in done:
        text += " Columns of per-neuron sign or transmitter scores the parent carries are its own and do not follow " \
                "the sign edits."
    return text + (f" Parent: {header_kind}" if header_kind else "")


def default_name(parent: str, operations) -> str:
    text = json.dumps({"parent": parent, "operations": [o.model_dump(mode="json") for o in operations]},
                      sort_keys=True)
    base = parent.removeprefix(PREFIX)[:48].rstrip('-._')
    if base.startswith("fit-"):  # an edit of a fitted brain: edit-fit- names are kept for fits
        base = f"of-{base[:45]}".rstrip('-._')
    return f"{base}-{hashlib.sha256(text.encode()).hexdigest()[:8]}"


def stem(name: str) -> str:
    """The circuit name an edit is saved under: edit-NAME (a leading "edit-" is not doubled)."""
    name = name.removeprefix(PREFIX)
    full = f"{PREFIX}{name}"
    if not name or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,57}", name) or not connectome.NAME_PATTERN.fullmatch(full):
        raise EditRefused(f"{name!r} is not a valid name for an edit: lower-case letters, digits, - and _, up to 58 "
                          "characters, starting with a letter or digit.")
    return full


def _load(parent: str):
    try:
        data = connectome.load_circuit(parent)
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"There is no circuit named {parent}.") from exc
    except ValueError as exc:
        raise EditRefused(f"The {parent} circuit cannot be read: {exc}") from exc
    if len(_chain(data)) > CHAIN_LIMIT:
        raise EditRefused(f"{parent} is already an edit of an edit {CHAIN_LIMIT - 1} times over. Edit an earlier one.")
    return data


def _operations(operations, allow_empty: bool = False) -> list:
    if allow_empty and not operations:  # a fitted brain whose fit set no sign: its settings are in provenance.fit
        return []
    if operations and not isinstance(operations[0], StrictModel):
        try:
            operations = OPERATIONS.validate_python(list(operations))
        except ValidationError as exc:
            raise EditRefused("; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:5])) \
                from exc
    if not operations:
        raise EditRefused("An edit needs at least one operation.")
    if len(operations) > OPERATION_LIMIT:
        raise EditRefused(f"At most {OPERATION_LIMIT} operations in one edit.")
    return list(operations)


@dataclass
class Edit:
    """An edit worked out against its parent, ready to report or write."""
    data: object
    operations: list
    state: _State
    steps: list
    name: str
    note: str | None
    focus: str | None
    body: dict = field(default_factory=dict)
    format: dict = field(default_factory=dict)
    fit: dict | None = None  # a fitted brain's record (digitalfly.fit), or None for every other edit

    def report(self) -> dict:
        data, state, steps = self.data, self.state, self.steps
        relative = _relative(data)
        live = state.live & state.alive[state.pre] & state.alive[state.post]
        before_signs = _State.of(data).signs()
        after_signs = state.signs()
        m = len(data.pre)
        everything = np.ones(m, dtype=bool)
        in_b, out_b = _type_amounts(data, data.pre, data.post, data.synapses, everything)
        in_a, out_a = _type_amounts(data, state.pre, state.post, state.weight, live)
        kept = np.array([name not in state.removed_by for name in data.type_names])
        lost_in = [data.type_names[k] for k in np.flatnonzero(kept & (in_b > 0) & (in_a == 0))]
        lost_out = [data.type_names[k] for k in np.flatnonzero(kept & (out_b > 0) & (out_a == 0))]
        parent_edges_live = live[:m]
        changed = parent_edges_live & state.scaled[:m]
        invented = int((live & state.added).sum())
        totals = {
            "neurons": {"before": len(data.ids), "after": int(state.alive.sum()),
                        "removed": int(len(data.ids) - state.alive.sum())},
            "connections": {"before": m, "after": int(live.sum()), "removed": int((~parent_edges_live).sum()),
                            "added": invented, "scaled": int(changed.sum()),
                            "resigned": int((live & (before_signs[state.pre] != after_signs[state.pre])).sum())},
            "amount": {"before": _amount(data.synapses), "after": _amount(state.weight[live]),
                       "removed": _amount(data.synapses[~parent_edges_live]),
                       "added": _amount(state.weight[live & state.added]),
                       "scaled_before": _amount(data.synapses[changed]), "scaled_after": _amount(state.weight[:m][changed])},
            "parts": {"before": len(data.type_names), "after": int(kept.sum()), "removed": sorted(state.removed_by)},
        }
        signs = {"before": _sign_classes(before_signs, np.ones(len(data.ids), dtype=bool), data.pre, data.synapses,
                                         everything),
                 "after": _sign_classes(after_signs, state.alive, state.pre, state.weight, live)}
        warnings = []
        for number, step in enumerate(steps, start=1):
            c = step["changes"]
            if c.get("below_default_threshold"):
                warnings.append(f"Operation {number} leaves {c['below_default_threshold']:,} connections below "
                                f"{c['default_threshold']} synapses, the model's default threshold, which leaves them "
                                "out. Lower synapse_threshold to count them.")
            if c.get("held_at_one"):
                warnings.append(f"Operation {number} held {c['held_at_one']:,} connections at 1 synapse, so the "
                                f"factor achieved is {c['achieved_factor']:.4g}, not {step['record']['factor']:g}.")
            if c.get("self_connections_removed"):
                warnings.append(f"Operation {number} cut {c['self_connections_removed']:,} self-connections (a neuron "
                                "onto itself).")
            record = step["record"]
            for key in ("pre", "post", "parts"):
                chosen = record.get(key, {}).get("set")
                if chosen and chosen["circuit"] != data.key and chosen["circuit"] not in {c["name"] for c in _chain(data)}:
                    warnings.append(f"Operation {number} uses the set {chosen['name']!r}, saved for the "
                                    f"{chosen['circuit']} circuit. Its parts are matched here by name.")
        focus = self.focus
        return {
            "parent": {"name": data.key, "title": data.name, "sha256": data.sha256, "version": data.version,
                       "body": data.body, "relative": relative, "edited": isinstance(data.provenance.get("edit"), dict),
                       "species": data.species},
            "name": self.name, "note": self.note,
            "title": _fit_title(data, self.fit) if self.fit else _title(data, steps, invented > 0),
            "words": _words(relative),
            "operations": [{"number": k, **s["record"], "changes": s["changes"],
                            "text": _op_words(s["record"], s["changes"], relative)}
                           for k, s in enumerate(steps, start=1)],
            "totals": totals, "lost_inputs": _listed(lost_in), "lost_outputs": _listed(lost_out), "signs": signs,
            "body": self.body, "format": self.format, "invented": invented, "warnings": warnings,
            "chain": [{k: c.get(k) for k in ("name", "title", "sha256", "kind")} | {"operations": len(c.get("operations", []))}
                      for c in _chain(data)],
            "labels": {"structure": f"edited: a what-if copy of {data.key}, not measured wiring",
                       **({"invented": f"invented: {invented:,} connections no data gives"} if invented else {}),
                       "result": "describes this simulation of a changed brain, not the animal"},
            "matrix": _matrix(data, state, steps, before_signs, after_signs),
            "close_up": _close_up(data, state, focus, before_signs, after_signs) if focus else None,
        }


def plan(parent: str, operations, name: str | None = None, note: str | None = None, focus: str | None = None,
         fit: dict | None = None) -> Edit:
    """Check an edit against its parent and work it out, writing nothing. EditRefused says what does not fit. `fit` is
    a fitted brain's record (digitalfly.fit): its title then says it is fitted, its signs are set "by a fit", it may
    have no operation at all, and the record goes into its provenance with its fitted settings."""
    operations = _operations(operations, allow_empty=fit is not None)
    if fit is None and name is not None and stem(name).startswith(FIT_PREFIX):
        raise EditRefused(f"Names that start with {FIT_PREFIX} are kept for fitted brains, which only a fit saves "
                          "(scripts/toolkit.py fit --save, POST /api/fits). Choose another name.")
    data = _load(parent)
    state, steps = _apply(data, operations, "a fit" if fit is not None else "an edit")
    edit = Edit(data, operations, state, steps, stem(name if name is not None else default_name(data.key, operations)),
                note, None, fit=fit)
    edit.focus = _focus(steps, focus, data)
    edit.body = _body(data, state)
    edit.format = _format(data, state, edit.body, fitted=fit is not None)
    return edit


def preview(parent: str, operations, name: str | None = None, note: str | None = None,
            focus: str | None = None) -> dict:
    """What the edit would change, in numbers and words, before anything is saved."""
    return plan(parent, operations, name, note, focus).report()


# ------------------------------------------------------------------------------------------------------ the file

def _block(edit: Edit, report: dict, parent_counts) -> dict:
    from digitalfly import __version__
    data = edit.data
    return {
        "generator": f"{GENERATOR} (digitalfly {__version__})", "editor_version": EDITOR_VERSION,
        "label": LABEL + ("; " + INVENTED if report["invented"] else ""),
        "parent": {"name": data.key, "title": data.name, "sha256": data.sha256, "version": data.version,
                   "counts": parent_counts},
        "chain": _chain(data),
        "operations": [s["record"] for s in edit.steps],
        "changes": [s["changes"] for s in edit.steps],
        "text": [o["text"] for o in report["operations"]],
        "totals": report["totals"], "invented_connections": report["invented"],
        "body": edit.body, "format": edit.format, **({"note": edit.note} if edit.note else {}),
    }


def _header(edit: Edit, header: dict, report: dict, lookups_cell_type: list, transmitters: list, counts: dict) -> dict:
    data, state = edit.data, edit.state
    header = json.loads(json.dumps(header))  # a deep copy; unknown fields kept as they are
    provenance = header["provenance"]
    parent_counts = provenance.get("counts")
    # An edit of a fitted brain is not a fitted brain: its fit record, gains and multipliers stay with the parent.
    fitted_parent = connectome.unfit_header(header, data) if edit.fit is None else None
    if edit.format["copy"] != data.version:  # format 1 or 2 to format 3 (_format says why)
        missing = [k for k in REQUIRED_PROVENANCE if k not in provenance]
        if missing:
            raise EditRefused(f"The {data.key} circuit's provenance lacks {', '.join(missing)}, so its copy cannot be "
                              "written as format 3, which a sign edit or a lost body needs.")
        header["version"] = 3
        header.setdefault("species", data.species)
        header["sign_rule"] = {"basis": "transmitter", "signs": {t: CLASSIC_SIGNS.get(t) for t in transmitters},
                               "text": "The fly rule of formats 1 and 2 written out: acetylcholine +1, GABA and "
                                       "glutamate -1, the rest no sign (Shiu et al. 2024)."}
        header["defaults"] = {**(header.get("defaults") or {}), "body": "fly", "readout_types":
                              list(data.defaults.get("readout_types", [])), "input": {"super_class": INPUT_SUPER_CLASS}}
        provenance.setdefault("seeds", data.seeds)
        # Format 2's own input population, names and sign texts are kept (connectome.classic_fly), so a run on the
        # copy reads out, records and describes itself as a run on the parent does.
        header["classic_fly"] = {"version": data.version, "text": "A FlyWire circuit of format "
                                 f"{data.version}, written as format 3 by an edit. It keeps format {data.version}'s "
                                 "input population, unit names and sign texts."}
    if header["version"] >= 3:
        rule = header["sign_rule"]
        alive = set(state.transmitter[state.alive].tolist())  # names a kept neuron still has
        used = [t for t in transmitters if t in state.edited_names and t in alive]
        for name in used:
            rule["signs"][name] = state.edited_names[name]["sign"]
        edited = {k: v for k, v in {**(rule.get("edited") or {}), **{t: state.edited_names[t] for t in used}}.items()
                  if k in alive}
        if edited:
            rule["edited"] = edited
        elif "edited" in rule:
            del rule["edited"]
        defaults = header["defaults"]
        kept_types = set(lookups_cell_type)
        if edit.body["copy"] == "none":
            defaults["body"] = "none"
            defaults["readout_types"] = []
        defaults["readout_types"] = [t for t in defaults.get("readout_types", []) if t in kept_types]
        spec = defaults.get("input")
        if isinstance(spec, dict) and "cell_types" in spec:
            left = [t for t in spec["cell_types"] if t in kept_types]
            defaults["input"] = {"cell_types": left} if left else None
        if edit.fit is not None:  # a fitted brain: its fitted gains are its suggested parameters, labelled fitted
            defaults["suggested_parameters"] = dict(edit.fit.get("parameters") or {})
            defaults["suggested_label"] = edit.fit.get("label")
        suggested = defaults.get("suggested_parameters")
        if isinstance(suggested, dict):
            for key in ("input_types", "readout_types", "speed_types"):
                if isinstance(suggested.get(key), list):
                    suggested[key] = [t for t in suggested[key] if t in kept_types] or None
            if isinstance(suggested.get("readout_weights"), dict):
                suggested["readout_weights"] = {k: v for k, v in suggested["readout_weights"].items() if k in kept_types}
    header["lookups"] = {**header["lookups"], "cell_type": lookups_cell_type, "transmitter": transmitters}
    provenance["counts"] = counts
    provenance.pop("null_draw", None)  # the parent's own record of being a draw: it is in the chain now, step by step
    provenance["edit"] = _block(edit, report, parent_counts)
    if fitted_parent is not None:
        provenance["edit"]["fitted_parent"] = fitted_parent
    if edit.fit is not None:
        provenance["fit"] = edit.fit
    header["name"] = report["title"]
    header["kind"] = _kind(data, edit.steps, header.get("kind"), fitted=edit.fit is not None)
    return header


def _arrays(edit: Edit, transmitters_lookup: list):
    """(neuron index kept, new cell-type index per kept neuron, cell-type lookup, transmitter index per kept neuron,
    transmitter lookup, pre, post, weight) of the copy."""
    data, state = edit.data, edit.state
    keep = np.flatnonzero(state.alive)
    remap = np.full(len(data.ids), -1, dtype=np.int64)
    remap[keep] = np.arange(len(keep))
    kept_types = [k for k, name in enumerate(data.type_names) if name not in state.removed_by]
    type_remap = np.full(len(data.type_names), -1, dtype=np.int64)
    type_remap[kept_types] = np.arange(len(kept_types))
    cell_type = type_remap[data.type_index[keep]]
    lookup = list(transmitters_lookup)
    for name in state.transmitter[keep].tolist():
        if name not in lookup:
            lookup.append(name)
    position = {name: i for i, name in enumerate(lookup)}
    transmitter = np.array([position[t] for t in state.transmitter[keep].tolist()], dtype=np.int64)
    live = state.live & state.alive[state.pre] & state.alive[state.post]
    return (keep, cell_type, [data.type_names[k] for k in kept_types], transmitter, lookup,
            remap[state.pre[live]], remap[state.post[live]], state.weight[live])


def _write_npz(handle, arrays: dict):
    """np.savez_compressed, with fixed zip times so that the same arrays always give the same bytes."""
    with zipfile.ZipFile(handle, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
        for key, value in arrays.items():
            info = zipfile.ZipInfo(f"{key}.npy", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with archive.open(info, "w", force_zip64=True) as out:
                np.lib.format.write_array(out, np.asanyarray(value), allow_pickle=False)


def _whole_dtype(parent_dtype, values: np.ndarray):
    if np.dtype(parent_dtype).kind in "iu" and (not len(values) or values.max() <= np.iinfo(parent_dtype).max):
        return parent_dtype
    return np.int64 if np.dtype(parent_dtype).kind in "iu" else parent_dtype


def content(edit: Edit, report: dict | None = None) -> tuple[bytes, str]:
    """The copy's file, as bytes, and its suffix (the parent's)."""
    data = edit.data
    raw = data.path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != data.sha256:
        raise EditConflict(f"{data.path.name} changed on disk since it was loaded. Try again.")
    report = report or edit.report()
    relative = _relative(data)
    if data.path.suffix == ".npz":
        with np.load(io.BytesIO(raw), allow_pickle=False) as archive:
            arrays = {key: archive[key] for key in archive.files}
        header = json.loads(str(arrays["header"]))
    else:
        header = json.loads(raw)
    keep, cell_type, type_lookup, transmitter, lookup, pre, post, weight = _arrays(
        edit, list(header["lookups"]["transmitter"]))
    counts = {"neurons": int(len(keep)), "connections": int(len(pre)), "cell_types": len(type_lookup)}
    if not relative:
        counts["synapses"] = int(round(_amount(weight)))
    else:
        counts["total_weight"] = _amount(weight)
    header = _header(edit, {k: v for k, v in header.items() if k not in ("neurons", "edges")} if data.path.suffix
                     == ".json" else header, report, type_lookup, lookup, counts)
    if data.path.suffix == ".npz":
        out = {}
        for key, value in arrays.items():
            if key == "header":
                out[key] = np.array(json.dumps(header))
            elif key == "neuron_cell_type":
                out[key] = cell_type.astype(value.dtype if np.iinfo(value.dtype).max >= len(type_lookup) else np.int64)
            elif key == "neuron_transmitter":
                out[key] = transmitter.astype(value.dtype if np.iinfo(value.dtype).max >= len(lookup) else np.int64)
            elif key.startswith("neuron_"):
                out[key] = value[keep]
            elif key in ("edge_pre", "edge_post"):
                values = pre if key == "edge_pre" else post
                out[key] = values.astype(_whole_dtype(value.dtype, values))
            elif key == "edge_synapses":
                out[key] = weight.astype(np.float64) if relative else \
                    weight.astype(_whole_dtype(value.dtype, weight))
            else:
                out[key] = value
        buffer = io.BytesIO()
        _write_npz(buffer, out)
        return buffer.getvalue(), ".npz"
    document = json.loads(raw)
    rebuilt = {}
    for key in document:  # the parent's key order, with the new header fields in their places
        if key == "neurons":
            columns = {}
            for column, values in document["neurons"].items():
                if column == "cell_type":
                    columns[column] = cell_type.tolist()
                elif column == "transmitter":
                    columns[column] = transmitter.tolist()
                else:
                    columns[column] = [values[i] for i in keep.tolist()]
            rebuilt[key] = columns
        elif key == "edges":
            whole = not relative and all(float(s).is_integer() for s in weight.tolist())
            kind = int if whole else float
            rebuilt[key] = {**document["edges"], "pre": pre.tolist(), "post": post.tolist(),
                            "synapses": [kind(s) for s in weight.tolist()]}
        else:
            rebuilt[key] = header[key] if key in header else document[key]
    for key in header:
        if key not in rebuilt:
            rebuilt[key] = header[key]
    return json.dumps(rebuilt, separators=(",", ":")).encode(), ".json"


# ------------------------------------------------------------------------------------------------------ saved edits

def _header_of(path: Path) -> dict | None:
    try:
        if path.suffix == ".npz":
            with np.load(path, allow_pickle=False) as archive:
                return json.loads(str(archive["header"]))
        return json.loads(path.read_bytes())
    except Exception:
        return None


def _is_fitted(path: Path) -> bool:
    header = _header_of(path)
    return isinstance(((header or {}).get("provenance") or {}).get("fit"), dict)


def written_here(path: Path) -> bool:
    """Whether a file is an edited circuit this editor wrote: a plain file in data/circuits/local/ named edit-…,
    whose provenance has the editor's block."""
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.parent.resolve() != connectome.LOCAL_DIR.resolve() \
            or not path.stem.startswith(PREFIX):
        return False
    header = _header_of(path)
    block = (header or {}).get("provenance", {}).get("edit") if isinstance(header, dict) else None
    return isinstance(block, dict) and str(block.get("generator", "")).startswith(GENERATOR)


def _existing(name: str) -> list[Path]:
    return [p for p in (connectome.LOCAL_DIR / f"{name}.json", connectome.LOCAL_DIR / f"{name}.npz")
            if p.exists() or p.is_symlink()]


@contextmanager
def name_lock(folder: Path, name: str):
    """Hold a name while it is saved or deleted, across threads and processes and for both file formats: a lock on
    the hidden file .NAME.lock in the circuit folder. A name another holder has is refused at once (EditConflict)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f".{name}.lock"
    busy = EditConflict(f"{name} is being saved or deleted by another process at this moment. Try again shortly.")
    if fcntl is None:
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError as exc:
            raise busy from exc
    else:
        while True:
            descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o644)
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                os.close(descriptor)
                raise busy from exc
            try:
                same = os.fstat(descriptor).st_ino == os.stat(path).st_ino
            except FileNotFoundError:
                same = False
            if same:
                break
            os.close(descriptor)  # its holder removed that file meanwhile: lock the one that is there now
    try:
        yield
    finally:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        os.close(descriptor)


def save(parent: str, operations, name: str | None = None, note: str | None = None, replace: bool = False,
         in_use=frozenset(), fit: dict | None = None) -> dict:
    """Write the edit as a circuit in data/circuits/local/ under edit-NAME and return its summary. Refuses a name of a
    committed circuit or of any file it did not write, its own parent or ancestors, and an earlier edit of the name
    unless `replace` (and that edit is not in `in_use`)."""
    edit = plan(parent, operations, name, note, fit=fit)
    target = edit.name
    if target in {c["name"] for c in _chain(edit.data)}:
        raise EditConflict(f"{target} is this edit's own parent or one of its ancestors, so it cannot be saved over. "
                           "Choose another name.")
    if any((connectome.CIRCUIT_DIR / f"{target}{s}").exists() for s in (".json", ".npz")):
        raise EditConflict(f"{target} is the name of a committed circuit. Choose another name.")
    report = edit.report()
    body, suffix = content(edit, report)
    folder = connectome.LOCAL_DIR
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{target}{suffix}"
    with name_lock(folder, target):
        existing = _existing(target)
        foreign = [p.name for p in existing if not written_here(p)]
        if foreign:
            raise EditConflict(f"{', '.join(foreign)} exists and was not written by the editor, so it is never "
                               "replaced. Choose another name.")
        if existing and not replace:
            raise EditConflict(f"An edit named {target} exists already. Choose another name, or replace it.")
        if existing and fit is not None and not all(_is_fitted(p) for p in existing):
            raise EditConflict(f"{target} is an edited brain, not a fitted brain, so a fit never replaces it. Choose "
                               "another name.")
        if existing and target in in_use:
            raise EditConflict(f"{target} is in use by a run or an experiment, so it cannot be replaced now.")
        tmp = folder / f".{target}.{os.getpid()}.{uuid.uuid4().hex[:8]}.part{suffix}"
        try:
            tmp.write_bytes(body)
            try:  # a copy is declared saved only once it loads
                connectome.CircuitData(tmp)
            except Exception as exc:
                raise EditRefused(f"The edited copy could not be loaded ({type(exc).__name__}: {exc}), so nothing "
                                  "was saved. This is a fault in the editor; please report the edit.") from exc
            if existing:
                os.replace(tmp, path)
                for other in existing:
                    if other != path:
                        other.unlink(missing_ok=True)
            else:
                try:
                    os.link(tmp, path)  # never over a file that appeared meanwhile (another process saving)
                except FileExistsError as exc:
                    raise EditConflict(f"An edit named {target} was saved at the same moment. Choose another "
                                       "name.") from exc
        finally:
            tmp.unlink(missing_ok=True)
    return {"name": target, "format": suffix[1:], "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body),
            "replaced": bool(existing), "title": report["title"], "report": report}


def _summary(path: Path, header: dict) -> dict:
    block = header["provenance"]["edit"]
    parent = block.get("parent", {})
    try:
        current = connectome.load_circuit(parent.get("name")).sha256 if parent.get("name") else None
    except (OSError, ValueError):
        current = None
    counts = header["provenance"].get("counts", {})
    defaults = header.get("defaults") or {}
    return {"name": path.stem, "title": header.get("name"), "format": path.suffix[1:], "version": header.get("version"),
            "parent": parent.get("name"), "parent_title": parent.get("title"), "parent_sha256": parent.get("sha256"),
            "parent_exists": current is not None, "parent_changed": current is not None and current != parent.get("sha256"),
            "chain": [{k: c.get(k) for k in ("name", "sha256", "kind")} for c in block.get("chain", [])],
            "operations": block.get("operations", []), "text": block.get("text", []), "note": block.get("note"),
            "invented_connections": block.get("invented_connections", 0),
            "parts_removed": list(((block.get("totals") or {}).get("parts") or {}).get("removed") or []),
            "body": defaults.get("body", "fly") if header.get("version", 1) >= 3 else "fly",
            "neurons": counts.get("neurons"), "connections": counts.get("connections"),
            "editor_version": block.get("editor_version")}


def list_edits() -> list[dict]:
    """Every edited circuit the editor wrote on this computer, with its parent and operations, by name."""
    out = []
    if not connectome.LOCAL_DIR.is_dir():
        return out
    for path in sorted(connectome.LOCAL_DIR.iterdir()):
        if path.suffix not in (".json", ".npz") or not path.stem.startswith(PREFIX) or not written_here(path):
            continue
        header = _header_of(path)
        if header is None:
            continue
        stat = path.stat()
        out.append({**_summary(path, header), "bytes": stat.st_size,
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    return out


def delete(name: str, in_use=frozenset()) -> dict:
    """Delete an edited circuit this editor wrote. Anything else of that name, committed or local, is refused."""
    if not isinstance(name, str) or not name.startswith(PREFIX) or not connectome.NAME_PATTERN.fullmatch(name):
        raise EditRefused(f"{name!r} is not an edited circuit's name: those start with {PREFIX}.")
    if any((connectome.CIRCUIT_DIR / f"{name}{s}").exists() for s in (".json", ".npz")):
        raise EditRefused(f"{name} is a committed circuit, which the editor never deletes.")
    with name_lock(connectome.LOCAL_DIR, name):
        existing = _existing(name)
        if not existing:
            raise FileNotFoundError(f"There is no edited circuit named {name}.")
        foreign = [p.name for p in existing if not written_here(p)]
        if foreign:
            raise EditRefused(f"{', '.join(foreign)} was not written by the editor, so the editor never deletes it.")
        if name in in_use:
            raise EditConflict(f"{name} is in use by a run or an experiment. Let it finish, or reset onto another "
                               "circuit, before deleting it.")
        for path in existing:
            path.unlink()
    return {"deleted": name}


def register_app(folder: Path, instance_id: str, url: str):
    """Say where a running app listens (main.py, at start), so that the command line can ask it what it uses."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{instance_id}.json"
    path.write_text(json.dumps({"pid": os.getpid(), "url": url}))
    return path


def _ask_app(url: str) -> set[str]:
    """The circuits a running app is using (GET /api/edits/busy), or an error."""
    request = urllib.request.Request(f"{url}/api/edits/busy", headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=3) as response:
        return set(json.loads(response.read())["busy"])


def apps_busy(folder: Path | None = None) -> tuple[set[str], list[str]]:
    """(circuits the running apps on this computer use, the apps that could not be asked). An app whose process
    has ended is forgotten."""
    folder = Path(folder or APPS_DIR)
    busy, silent = set(), []
    if not folder.is_dir():
        return busy, silent
    import psutil
    for path in sorted(folder.glob("*.json")):
        try:
            entry = json.loads(path.read_text())
            pid, url = int(entry["pid"]), str(entry["url"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not psutil.pid_exists(pid):
            path.unlink(missing_ok=True)
            continue
        try:
            busy |= _ask_app(url)
        except Exception as exc:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, ConnectionRefusedError):  # nothing listens there: the app stopped without saying
                path.unlink(missing_ok=True)
                continue
            silent.append(f"the app at {url} (process {pid})")
    return busy, silent


__all__ = ["Cut", "Scale", "Remove", "SetSign", "Add", "Parts", "EditRequest", "SaveRequest", "EditRefused",
           "EditConflict", "plan", "preview", "save", "list_edits", "delete", "written_here", "stem"]
