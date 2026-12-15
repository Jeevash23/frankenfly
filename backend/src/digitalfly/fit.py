"""Fit a brain: choose a few free settings of a connectome model so that open-loop runs meet targets a person gives,
then say how well that worked, how well it holds on targets the fit did not see, whether the settings are pinned down,
and whether the measured wiring fits better than shuffled wiring fitted the same way (docs/FITTING.md).

    from digitalfly import fit
    request = fit.FitRequest.model_validate({
        "circuit": "larva-winding2023-signed", "parameters": {"other_transmitters": "excitatory"},
        "free": [{"kind": "global_gain"}, {"kind": "sign", "part": "MBON / MBON-d3"}],
        "targets": [{"drive": [{"cell_type": "sensory / olfactory", "value": 0.5}],
                     "measure": {"type": "MBON / MBON-e1"}, "relation": "equals", "value": 0.2}]})
    report = fit.run(request)                          # the honesty report; nothing is written
    fit.save(report, "my-fit")                         # data/circuits/local/edit-fit-my-fit.json

What may be fitted, and only this (FREE_KINDS): the global gain, the input gain, the sign of chosen cell types whose
every neuron has no sign under the brain's rule (searched as a number from -1 to +1, saved as the sign it rounds to),
and an output multiplier for chosen parts (the model's own output scaling, 0 to 2). Nothing measured is ever fitted:
not which neurons connect, not synapse counts, not weights.

The loss. Each target gives one residual in activity units: a - value for "equals"; max(0, margin - (a - b)) for
"above" and max(0, margin + (a - b)) for "below", where a is the measured part's mean activity in the target's condition
and b the compared part's, or the same part's without the manipulations. The loss is the mean of the squared residuals
over the fitted targets, and errors are reported as its square root (RMS, in activity units).

The optimiser. Each setting is searched on [0, 1], mapped onto its bounds (gains on a log scale). Several starts (the
defaults first, then uniform draws from numpy's default_rng seeded by the fit seed and the start's number) each run
SciPy's bounded least_squares (trust region reflective, two-point differences) for at most a fixed number of loss
evaluations. The best start wins (ties go to the earlier start). Signs are then rounded to +1 or -1 and the other
settings polished with the signs fixed. A setting that no fitted target sees (moving it across its bounds changes no
fitted target's activity) goes back to its default and is reported without a number. Every model run is a run of
toolkit.open_loop's model (ConnectomeCircuit.configure, then toolkit._window_activity), so a fitted setting means what
it means everywhere else. Rate dynamics only; NumPy and SciPy only; the same request gives the same numbers whatever
the number of worker processes or threads.

Labels: fitted settings are engineered and fitted to the targets given (never measured, never learned biology, never
validated); the targets are what the person typed, with their sources; results describe this simulation, not the
animal.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import os
import re
import shutil
import signal
import tempfile
import threading
import time
from typing import Any, Literal
import numpy as np
from pydantic import Field, field_validator, model_validator
from scipy import sparse
from scipy.optimize import least_squares
from digitalfly import toolkit
from digitalfly.api.models import CellTypeIntervention, CellTypeName, ConnectomeParameters, Interventions, StrictModel
from digitalfly.data.experiments import (NULL_FAMILIES, CircuitChoice, DriveItem, OpenLoopTiming, Refused,
                                         _check_drive, _check_manipulations, _check_plain, _check_types,
                                         resolve_parameters)
from digitalfly.neural import connectome
from digitalfly.neural.connectome import ConnectomeCircuit, kept, load_circuit, relative_scale, transmitter_signs

FIT_VERSION = 1
GENERATOR = "digitalfly.fit"
FREE_KINDS = ("global_gain", "input_gain", "sign", "multiplier")
NAME_PREFIX = "fit-"  # a fitted brain is saved by the editor as edit-fit-NAME
LIMITS = {
    "free": 12,  # free settings in one fit
    "signs": 8, "multipliers": 8,
    "targets": 24,
    "target_manipulations": 16,  # per target; with the multipliers that stays within the 32 interventions a run takes
    "leave_one_out_targets": 8,  # leave-one-out refits once per target
    "starts": 16,
    "evaluations": 1000,  # loss evaluations per start (finite differences included)
    "families": 4, "draws": 50, "wirings": 100,  # the wiring test: families, draws per family, draws in all
    "neurons": 50_000,  # larger brains (the whole fly brain) are refused: a fit runs the model thousands of times
    "runs": 300_000,  # model runs one request may plan
    "seconds": 1800,  # the time one request may plan, from a run of the model timed when it is planned
    "wall_seconds": 1800,  # a running fit that passes this much time ends as an error (the hard stop)
    "ms": 2000,
}
BOUNDS = {"global_gain": (0., 1.), "input_gain": (0., 10.), "sign": (-1., 1.), "multiplier": (0., 2.)}
LABELS = {"global_gain": "global gain", "input_gain": "input gain", "sign": "sign", "multiplier": "output multiplier"}
SEEN_TOLERANCE = 1e-9  # activity units: a setting no fitted target moves by more than this is not seen by them
NEAR_ZERO = 0.25  # a fitted sign closer to 0 than this barely prefers either sign
AGREE = 0.05  # starts agree on a setting when their values lie within this share of its range
PROFILE_POINTS = 7
PROFILE_EVALUATIONS = 10  # per profile point and free setting refitted there (at most the evaluations per start)
STALE_SECONDS = 3600  # a run folder older than this, whose process is gone, is swept away by the next fit
RUN_PREFIX = "digitalfly-fit-run-"
PROFILE_TOLERANCE = .02  # fits "about as well": an RMS error within 2% of the fit's (and within 1e-4)
PINNED_SPAN = .25  # pinned: the values that fit about as well span at most this share of the bounds
DIFF_STEP = 1e-5
SCOPE = "describes this simulation, not the animal"
NOT_FITTED = ("Nothing measured was fitted: not which neurons connect, not synapse counts, not weights. Only the free "
              "settings listed were chosen, within their bounds.")
FAMILY_DEFAULT = ["degree"]


class FitRefused(Refused):
    """A fit request that cannot run as it is (422): the message says what to change."""


# ------------------------------------------------------------------------------------------------------ requests

def _plain(value):
    if value is None:
        return None
    value = " ".join(value.split())
    if re.search(r"[\x00-\x1f\x7f<>]", value):
        raise ValueError("Labels, sources and notes are plain text without angle brackets.")
    return value or None


class FitPart(StrictModel):
    """A part whose mean activity a target reads: one cell type (a region in format 4), several pooled (types, such as
    a highlight or a set the page expanded, with a name), or a set saved on the Parts page (its id), on one side or
    both. A set's parts are written into the report, so the fit stays readable."""
    type: CellTypeName | None = None
    types: list[CellTypeName] | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, max_length=80, description="What pooled types are called, such as a set")
    set: str | None = Field(default=None, pattern=r"^[a-f0-9]{12}$")
    side: Literal["both", "left", "right"] = "both"

    @model_validator(mode="after")
    def one(self):
        if sum(x is not None for x in (self.type, self.types, self.set)) != 1:
            raise ValueError("A part is one cell type (type), several pooled (types) or one saved set (set).")
        if self.types is not None and len(set(self.types)) != len(self.types):
            raise ValueError("List each pooled cell type once.")
        self.name = _plain(self.name)
        return self


class FitTarget(StrictModel):
    """What one open-loop condition should show. The condition is what is driven and what is manipulated (as in Open
    loop); the observation is the measured part's mean activity over the final window, which should equal a value, or
    be above or below another part, or the same part without the manipulations, by at least a margin."""
    label: str | None = Field(default=None, max_length=120)
    drive: list[DriveItem] = Field(default_factory=list, max_length=32)
    manipulations: list[CellTypeIntervention] = Field(default_factory=list, max_length=LIMITS["target_manipulations"])
    measure: FitPart
    relation: Literal["equals", "above", "below"]
    value: float | None = Field(default=None, ge=0, le=2, description="equals: the wanted mean activity")
    compare: FitPart | Literal["unmanipulated"] | None = Field(
        default=None, description='above or below: another part in the same run, or "unmanipulated" for the same part '
                                  "without the manipulations")
    margin: float = Field(default=0., ge=0, le=1, description="above or below: by at least this much activity")
    source: str | None = Field(default=None, max_length=300, description="A citation or a note, kept with the fit")
    held_out: bool = Field(default=False, description="Leave this target out of the fit and use it to check it")

    @field_validator("label", "source")
    @classmethod
    def plain(cls, value):
        return _plain(value)

    @model_validator(mode="after")
    def complete(self):
        if self.relation == "equals":
            if self.value is None or self.compare is not None:
                raise ValueError("An equals target gives a value and nothing to compare with.")
        else:
            if self.compare is None or self.value is not None:
                raise ValueError("An above or below target compares with another part or with \"unmanipulated\", "
                                 "and gives no value.")
            if self.compare == "unmanipulated" and not self.manipulations:
                raise ValueError("Comparing with the unmanipulated run needs a manipulation in the target.")
        return self


class FreeSetting(StrictModel):
    """One setting the fit may choose, with its bounds (defaults: BOUNDS, and for the gains a factor of ten either
    side of the brain's value)."""
    kind: Literal["global_gain", "input_gain", "sign", "multiplier"]
    part: CellTypeName | None = Field(default=None, description="sign and multiplier: the cell type")
    low: float | None = None
    high: float | None = None

    @model_validator(mode="after")
    def named(self):
        if (self.kind in ("sign", "multiplier")) != (self.part is not None):
            raise ValueError("A sign or a multiplier names one cell type (part); the gains name none.")
        return self


class WiringTest(StrictModel):
    """Fit the same targets on shuffled versions of the brain, by the same procedure and budget."""
    families: list[NULL_FAMILIES] = Field(default_factory=lambda: list(FAMILY_DEFAULT), min_length=1,
                                          max_length=LIMITS["families"])
    draws: int = Field(default=10, ge=1, le=LIMITS["draws"], description="Draws of each family")
    seed: int = Field(default=0, ge=0, le=2**31 - 1, description="Seed of the first draw; draw k uses seed + k")
    multi_edges: Literal["repair", "keep"] = "repair"

    @model_validator(mode="after")
    def bounded(self):
        if len(set(self.families)) != len(self.families):
            raise ValueError("List each family once.")
        if self.draws * len(self.families) > LIMITS["wirings"]:
            raise ValueError(f"At most {LIMITS['wirings']} shuffled wirings in one wiring test (draws × families).")
        return self


class FitRequest(CircuitChoice, OpenLoopTiming):
    """POST /api/experiments/fit: fit free settings of a brain to targets, check the fit on held-out targets and,
    optionally, against shuffled wiring fitted the same way."""
    free: list[FreeSetting] = Field(min_length=1, max_length=LIMITS["free"])
    targets: list[FitTarget] = Field(min_length=1, max_length=LIMITS["targets"])
    holdout: Literal["auto", "chosen", "leave-one-out", "none"] = Field(
        default="auto", description="auto: the targets marked held_out if any, otherwise leave-one-out for 2 to "
                                    f"{LIMITS['leave_one_out_targets']} targets, otherwise none")
    starts: int = Field(default=4, ge=1, le=LIMITS["starts"])
    fit_seed: int = Field(default=0, ge=0, le=2**31 - 1, description="Seed of the random starts")
    evaluations: int | None = Field(default=None, ge=10, le=LIMITS["evaluations"],
                                    description="Loss evaluations per start (default 25 × (settings + 1), at most 400)")
    wiring: WiringTest | None = None
    workers: int = Field(default=1, ge=1, le=4)
    note: str | None = Field(default=None, max_length=300, description="What the fit is for, in a sentence")

    @field_validator("note")
    @classmethod
    def plain_note(cls, value):
        return _plain(value)

    @model_validator(mode="after")
    def distinct(self):
        seen = {}
        for k, t in enumerate(self.targets, start=1):
            key = (observation_key(t), None if t.value is None else float(t.value))
            if key in seen:
                raise ValueError(f"Targets {seen[key]} and {k} are the same target: the same condition, observation "
                                 "and wanted value. A copy adds nothing but weight and hides how few targets there "
                                 "are. Give each target once.")
            seen[key] = k
        return self


def _part_key(part):
    if part is None or isinstance(part, str):
        return part
    types = tuple(sorted([part.type] if part.type is not None else part.types or []))
    return (types, part.set, part.side)


def observation_key(t: "FitTarget") -> tuple:
    """A target's condition and observation, normalised (order of drive and manipulations, one type or the same type
    pooled), without its wanted value: two targets with the same key ask about the same thing."""
    drive = tuple(sorted((d.cell_type, d.side, float(d.value)) for d in t.drive))
    changes = tuple(sorted((m.name, m.side, m.mode, 0. if m.mode == "silence" else float(m.value))
                           for m in t.manipulations))
    return (drive, changes, _part_key(t.measure), t.relation, _part_key(t.compare), float(t.margin))


class FitSaveRequest(StrictModel):
    """POST /api/fits: save the fit of a saved fit report as a fitted brain."""
    report: str = Field(pattern=r"^(?:(?:app|mcp):)?[A-Za-z0-9][A-Za-z0-9._-]{0,199}$",
                        description="The fit report's id (GET /api/reports)")
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,53}$", description='Saved as the circuit "edit-fit-NAME"')
    replace: bool = Field(default=False, description="Replace an earlier fitted brain of this name")


class FitItem(StrictModel):
    """One fitted brain (GET /api/fits): the edited brain's listing and its fit."""
    name: str
    title: str | None
    parent: str | None
    parent_changed: bool
    fit: dict[str, Any]
    model_config = {"extra": "allow"}


class FitList(StrictModel):
    fits: list[FitItem]


# ------------------------------------------------------------------------------------------------------ the plan

def _unknown_sign_neurons(data) -> np.ndarray:
    """Neurons whose transmitter has no sign under the brain's rule ("other": null in the file's rule, or a transmitter
    outside the fly rule in formats 1 and 2)."""
    from digitalfly.edits import _rule_signs
    rule = _rule_signs(data)
    return np.array([rule.get(t) is None for t in data.transmitter.tolist()], dtype=bool)


def _part(data, part: FitPart, where: str) -> dict:
    """A part resolved against the brain: its neurons, and how the report records it."""
    words = "region" if connectome.relative_weights(data) else "cell type"
    record = {"side": part.side}
    if part.set is not None:
        from digitalfly.data import partsets
        try:
            found = next((s for s in partsets.list_sets() if s["id"] == part.set), None)
        except partsets.SetsStorageError as exc:
            raise FitRefused(f"The saved sets cannot be read: {exc}") from exc
        if found is None:
            raise FitRefused(f"There is no saved set with id {part.set} ({where}).")
        names = list(found["parts"])
        gone = [n for n in names if n not in data.type_members]
        if gone:
            raise FitRefused(f"The set {found['name']!r} ({where}) names parts the {data.key} brain does not have: "
                             f"{', '.join(gone[:5])}.")
        record.update(types=names, set={"id": found["id"], "name": found["name"]})
    elif part.types is not None:
        gone = [n for n in part.types if n not in data.type_members]
        if gone:
            raise FitRefused(f"The {data.key} brain has no {words} named {gone[0]!r} ({where}).")
        names = list(part.types)
        record.update(types=names, **({"name": part.name} if part.name else {}))
    else:
        if part.type not in data.type_members:
            folded = [t for t in data.type_names if t.casefold() == part.type.casefold()]
            raise FitRefused(f"The {data.key} brain has no {words} named {part.type!r} ({where})."
                             + (f" Did you mean {', '.join(folded[:3])}?" if folded else ""))
        names = [part.type]
        record["types"] = names
    neurons = np.unique(np.concatenate([data.members(n, None if part.side == "both" else part.side) for n in names]))
    if not len(neurons):
        raise FitRefused(f"{_shown(record)} has no {part.side} neurons in the {data.key} brain ({where}).")
    return {"record": record, "neurons": neurons}


def _shown(record: dict) -> str:
    name = f"the set {record['set']['name']!r}" if record.get("set") else record["name"] if record.get("name") \
        else ", ".join(record["types"][:3]) + (f" and {len(record['types']) - 3} more" if len(record["types"]) > 3 else "")
    return name + ("" if record.get("side", "both") == "both" else f" ({record['side']})")


def _check_parameters(p: ConnectomeParameters, data):
    if p.dynamics != "rate":
        raise FitRefused("Fitting needs rate dynamics. Spiking runs are random and slow, so a fit on them would chase "
                         "noise. Set dynamics to rate.")
    if p.backend != "cpu":
        raise FitRefused("Fitting runs on the CPU backend, whose numbers do not depend on the number of threads.")
    if len(data.ids) > LIMITS["neurons"]:
        raise FitRefused(f"The {data.key} brain has {len(data.ids):,} neurons. A fit runs the model thousands of times, "
                         f"so it is limited to brains of at most {LIMITS['neurons']:,} neurons. Build or import a "
                         "smaller circuit around the parts the targets name, and fit that.")


def _settings(free: list[FreeSetting], p: ConnectomeParameters, data) -> list[dict]:
    seen, out = set(), []
    unknown = _unknown_sign_neurons(data)
    for k, item in enumerate(free, start=1):
        key = (item.kind, item.part)
        if key in seen:
            raise FitRefused(f"Free setting {k} repeats the {LABELS[item.kind]}{' of ' + item.part if item.part else ''}.")
        seen.add(key)
        lowest, highest = BOUNDS[item.kind]
        neurons = None
        if item.kind in ("global_gain", "input_gain"):
            value = float(getattr(p, item.kind))
            if not value > 0 and (item.low is None or item.high is None):
                raise FitRefused(f"The {LABELS[item.kind]} is 0, so it has no scale to search around. Give its bounds "
                                 "(low and high, both above 0).")
            low = item.low if item.low is not None else max(value / 10, 1e-12)
            high = item.high if item.high is not None else min(value * 10, highest)
            default, scale = value, "log"
            if not low > 0:
                raise FitRefused(f"The {LABELS[item.kind]}'s lower bound must be above 0: a gain of 0 switches that "
                                 "part of the model off, and gains are searched on a log scale.")
        else:
            if item.kind == "sign" and (item.low not in (None, -1) or item.high not in (None, 1)):
                raise FitRefused(f"A sign is searched from -1 to +1 and saved as the sign it rounds to, so its bounds "
                                 f"cannot be changed (free setting {k}).")
            if item.part not in data.type_members:
                folded = [t for t in data.type_names if t.casefold() == item.part.casefold()]
                raise FitRefused(f"The {data.key} brain has no cell type named {item.part!r} (free setting {k})."
                                 + (f" Did you mean {', '.join(folded[:3])}?" if folded else ""))
            neurons = data.type_members[item.part]
            if item.kind == "sign":
                signed = int((~unknown[neurons]).sum())
                if signed:
                    raise FitRefused(f"{signed} of the {len(neurons)} neurons of {item.part} already have a sign under "
                                     "the brain's rule, so its sign cannot be fitted. Only cell types whose every neuron "
                                     "has no sign (an unknown or unsigned transmitter) can be fitted.")
                default = 1. if p.other_transmitters == "excitatory" else 0.
            else:
                default = 1.
            low = item.low if item.low is not None else lowest
            high = item.high if item.high is not None else highest
            scale = "linear"
        if not (lowest <= low < high <= highest) or not (math.isfinite(low) and math.isfinite(high)):
            raise FitRefused(f"The bounds of the {LABELS[item.kind]}{' of ' + item.part if item.part else ''} must "
                             f"satisfy {lowest:g} ≤ low < high ≤ {highest:g}, which the model allows.")
        out.append({"kind": item.kind, "part": item.part, "low": float(low), "high": float(high), "scale": scale,
                    "default": float(default), "neurons": neurons,
                    "label": LABELS[item.kind] + (f" of {item.part}" if item.part else "")})
    if sum(s["kind"] == "sign" for s in out) > LIMITS["signs"] or sum(s["kind"] == "multiplier" for s in out) \
            > LIMITS["multipliers"]:
        raise FitRefused(f"At most {LIMITS['signs']} signs and {LIMITS['multipliers']} multipliers in one fit.")
    return out


def _to_value(s: dict, u: float) -> float:
    u = min(1., max(0., float(u)))
    if s["scale"] == "log":
        return float(math.exp(math.log(s["low"]) + u * (math.log(s["high"]) - math.log(s["low"]))))
    return float(s["low"] + u * (s["high"] - s["low"]))


def _to_unit(s: dict, value: float) -> float:
    if s["scale"] == "log":
        value = min(max(value, s["low"]), s["high"])
        return (math.log(value) - math.log(s["low"])) / (math.log(s["high"]) - math.log(s["low"]))
    return min(1., max(0., (value - s["low"]) / (s["high"] - s["low"])))


def _target_record(data, t: FitTarget, number: int) -> dict:
    where = f"target {number}"
    measure = _part(data, t.measure, where)
    compare = None if t.compare in (None, "unmanipulated") else _part(data, t.compare, where)
    return {"number": number, "label": t.label, "source": t.source, "held_out": t.held_out,
            "drive": [d.model_dump() for d in t.drive], "manipulations": [m.model_dump() for m in t.manipulations],
            "measure": measure["record"], "relation": t.relation, "value": t.value,
            "compare": "unmanipulated" if t.compare == "unmanipulated" else (compare or {}).get("record"),
            "margin": t.margin, "text": _target_text(t, measure["record"], (compare or {}).get("record"))}


def _target_text(t: FitTarget, measure: dict, compare: dict | None) -> str:
    drive = ", ".join(f"{d.cell_type}{'' if d.side == 'both' else ' (' + d.side + ')'} at {d.value:g}"
                      for d in t.drive) or "nothing"
    manip = "; ".join(CellTypeIntervention.model_validate(m).label() for m in t.manipulations)
    condition = f"Drive {drive}" + (f", with {manip}" if manip else "")
    if t.relation == "equals":
        wanted = f"{_shown(measure)} at {t.value:g}"
    else:
        other = "itself without the manipulations" if t.compare == "unmanipulated" else _shown(compare)
        wanted = f"{_shown(measure)} {t.relation} {other}" + (f" by at least {t.margin:g}" if t.margin else "")
    return f"{condition}. Want {wanted}."


def _holdout(request: FitRequest) -> tuple[str, list[int], list[int]]:
    """(mode, fitted target indices, held-out target indices; for leave-one-out the held-out list is every target)."""
    n = len(request.targets)
    marked = [k for k, t in enumerate(request.targets) if t.held_out]
    mode = request.holdout
    if mode == "auto":
        mode = "chosen" if marked else "leave-one-out" if 2 <= n <= LIMITS["leave_one_out_targets"] else "none"
    if mode == "chosen":
        if not marked:
            raise FitRefused("Mark at least one target as held out, or choose leave-one-out or no held-out check.")
        if len(marked) == n:
            raise FitRefused("Every target is held out, so nothing is left to fit. Fit at least one.")
        return mode, [k for k in range(n) if k not in marked], marked
    if marked:
        raise FitRefused(f"Targets are marked held out, and the held-out check is {mode}. Choose the marked split "
                         "(chosen), or unmark them.")
    if mode == "leave-one-out":
        if n < 2:
            raise FitRefused("Leave-one-out needs at least two targets.")
        if n > LIMITS["leave_one_out_targets"]:
            raise FitRefused(f"Leave-one-out refits once per target, so it takes at most "
                             f"{LIMITS['leave_one_out_targets']} targets. Mark some targets as held out instead.")
        return mode, list(range(n)), list(range(n))
    return "none", list(range(n)), []


def _conditions(targets: list[dict], indices) -> int:
    """How many distinct runs one loss evaluation over these targets takes (a baseline per drive, a run per
    manipulated condition)."""
    keys = set()
    for k in indices:
        t = targets[k]
        drive = json.dumps(t["drive"], sort_keys=True)
        keys.add((drive, "[]"))
        if t["manipulations"]:
            keys.add((drive, json.dumps(t["manipulations"], sort_keys=True)))
    return len(keys)


def plan(request: FitRequest) -> dict:
    """Check a fit request in full against its brain and work out what it will run, before anything runs. FitRefused
    says what to change."""
    try:
        p, data, chosen = resolve_parameters(request)
    except Refused as exc:
        raise FitRefused(str(exc)) from exc
    _check_parameters(p, data)
    settings = _settings(request.free, p, data)
    targets = []
    for k, t in enumerate(request.targets, start=1):
        try:
            _check_drive(data, t.drive)
            _check_manipulations(p, data, t.manipulations)
            for part in (t.measure, t.compare):
                if isinstance(part, FitPart):
                    _check_plain([part.type] if part.type is not None else part.types or [], f"target {k}")
        except Refused as exc:
            raise FitRefused(f"Target {k}: {exc}") from exc
        targets.append(_target_record(data, t, k))
    mode, train, held = _holdout(request)
    if not any(s["kind"] == "sign" for s in settings):
        signs = transmitter_signs(data, p.other_transmitters)
        if not (kept(data, p.synapse_threshold) & (signs[data.pre] != 0)).any():
            raise FitRefused(f"Every connection of the {data.key} brain is excluded by its sign rule or the synapse "
                             "threshold, so nothing would spread whatever the gains. Fit some signs, set "
                             "other_transmitters to excitatory, or lower synapse_threshold.")
    k = len(settings)
    per_start = request.evaluations or min(400, 25 * (k + 1))
    wiring = request.wiring
    if wiring is not None:
        from digitalfly import nulls
        for family in wiring.families:
            try:
                nulls.check_family(data, family, wiring.multi_edges)
            except ValueError as exc:
                raise FitRefused(f"The wiring test cannot use the {family} family on this brain: {exc}") from exc
            if family.startswith("boundary"):
                left, right, readouts = nulls.populations(data, p)
                if not len(left) and not len(right) and not readouts:
                    raise FitRefused(f"The boundary null needs an input or a readout population, and the {data.key} "
                                     "brain has neither. Leave boundary out of the wiring test.")
    folds = len(held) if mode == "leave-one-out" else 0
    wirings = 1 + (wiring.draws * len(wiring.families) if wiring else 0)
    fits = wirings * (1 + folds)
    conditions = max(1, _conditions(targets, train))
    every = _conditions(targets, range(len(targets)))
    # Per fit: the starts, the polish, the seen check and the evaluations of the defaults and the result.
    per_fit = (request.starts * per_start + per_start + 2 * k) * conditions + 2 * every
    # The profile of the measured fit: each setting at PROFILE_POINTS values, the other settings refitted at each.
    refit = profile_budget(k, per_start)
    runs = fits * per_fit + k * PROFILE_POINTS * max(1, refit) * conditions + 2 * every
    per_run = time_a_run(p, data, settings, targets, train, request)
    seconds = runs * per_run / max(1, min(request.workers, fits))
    if runs > LIMITS["runs"] or seconds > LIMITS["seconds"]:
        raise FitRefused(
            f"This fit could take up to {runs:,} model runs, about {_minutes(seconds)} here (one run of this brain "
            f"took {per_run * 1000:.3g} ms when the fit was planned), above the limit of {LIMITS['runs']:,} runs or "
            f"about {LIMITS['seconds'] // 60} min. Use fewer starts, fewer evaluations per start, fewer shuffled "
            "draws, a held-out split instead of leave-one-out, or shorter runs (ms).")
    return {"parameters": p, "chosen": chosen, "data": data, "settings": settings, "targets": targets, "mode": mode,
            "train": train, "held": held, "per_start": per_start, "profile_budget": refit, "fits": fits,
            "runs_planned": runs, "seconds_per_run": per_run, "seconds_planned": seconds,
            "observations": [observation_key(t) for t in request.targets],
            "circuit_path": str(data.path), "circuit_sha256": data.sha256}


def profile_budget(k: int, per_start: int) -> int:
    """Loss evaluations for refitting the other settings at one profile point (0 when there is no other setting)."""
    return 0 if k <= 1 else min(per_start, PROFILE_EVALUATIONS * (k - 1) + 10)


def time_a_run(p, data, settings, targets, train, request) -> float:
    """Seconds one model run of this brain takes, measured: two evaluations of the fitted targets at the defaults, the
    faster one. An evaluation configures the model (rebuilding its weights, which dominates on large brains) and runs
    every condition, so this is what a fit pays per run."""
    ctx = Context(p, data.path, settings, targets, request.ms, request.average_ms, request.seed)
    defaults = [s["default"] for s in settings]
    best = math.inf
    for _ in range(2):
        before, started = ctx.runs, time.perf_counter()
        ctx.observe(defaults, train)
        best = min(best, (time.perf_counter() - started) / max(1, ctx.runs - before))
    return best


def _minutes(seconds: float) -> str:
    return f"{max(1, round(seconds / 60))} min" if seconds >= 60 else f"{max(1, round(seconds))} s"


# ------------------------------------------------------------------------------------------------------ the model

class _Budget(Exception):
    """A start used its evaluations."""


class TimeLimit(Exception):
    """A running fit passed its time limit (LIMITS["wall_seconds"]): it ends as an error, never as a result."""


class Context:
    """One wiring (the measured brain or a shuffled draw) ready to evaluate settings on the targets. Each evaluation
    configures the open-loop model of toolkit.open_loop with the settings' gains and runs toolkit._window_activity for
    every distinct condition the targets need, with the multipliers as standing output scaling in every run."""

    def __init__(self, parameters: ConnectomeParameters, path: Path, settings: list[dict], targets: list[dict],
                 ms: int, average_ms: int, seed: int, deadline: float | None = None):
        self.deadline = deadline  # wall-clock time (time.time()) after which any evaluation raises TimeLimit
        self.data = data = load_circuit(Path(path))
        self.base, self.settings, self.targets = parameters, settings, targets
        self.ms, self.average_ms, self.seed = ms, average_ms, seed
        self.model = ConnectomeCircuit(parameters, path=data.path, open_loop=True)
        self.runs = 0
        n = len(data.ids)
        self.file_signs = transmitter_signs(data, parameters.other_transmitters)
        self.keep = kept(data, parameters.synapse_threshold)
        self.signs = [s for s in settings if s["kind"] == "sign"]
        self._scale = None
        if self.signs and connectome.relative_weights(data):  # the scale of the copy with the fitted signs set
            fitted = np.zeros(n, dtype=bool)
            for s in self.signs:
                fitted[s["neurons"]] = True
            self._scale = relative_scale(data, self.keep & ((self.file_signs[data.pre] != 0) | fitted[data.pre]))
        self.parts = []
        for t in targets:
            measure = self._neurons(t["measure"])
            compare = t["compare"] if t["compare"] in (None, "unmanipulated") else self._neurons(t["compare"])
            drive = json.dumps(t["drive"], sort_keys=True)
            manip = json.dumps(t["manipulations"], sort_keys=True)
            self.parts.append({"measure": measure, "compare": compare, "base": (drive, "[]"),
                               "run": (drive, manip) if t["manipulations"] else (drive, "[]")})
        self._drives, self._manips = {}, {}
        for t in targets:
            drive = json.dumps(t["drive"], sort_keys=True)
            if drive not in self._drives:
                self._drives[drive] = toolkit._drive_vector(data, toolkit._drive_items(t["drive"]))
            self._manips[json.dumps(t["manipulations"], sort_keys=True)] = [
                CellTypeIntervention.model_validate(m) for m in t["manipulations"]]
        self._manips["[]"] = []

    def _neurons(self, record: dict) -> np.ndarray:
        side = record.get("side", "both")
        return np.unique(np.concatenate([self.data.members(n, None if side == "both" else side)
                                         for n in record["types"]]))

    def parameters(self, values) -> ConnectomeParameters:
        update = {s["kind"]: float(v) for s, v in zip(self.settings, values) if s["kind"] in ("global_gain", "input_gain")}
        return self.base.model_copy(update=update) if update else self.base

    def standing(self, values) -> list[CellTypeIntervention]:
        """The multipliers as output scaling applied in every run (a multiplier of exactly 1 is no scaling)."""
        return [CellTypeIntervention(name=s["part"], mode="scale", value=float(v))
                for s, v in zip(self.settings, values) if s["kind"] == "multiplier" and float(v) != 1.]

    def _configure(self, values):
        p = self.parameters(values)
        self.model.configure(p)
        signs = [(s, float(v)) for s, v in zip(self.settings, values) if s["kind"] == "sign"]
        if any(v != s["default"] for s, v in signs):
            self.model.W = self._signed(p, signs)

    def _signed(self, p: ConnectomeParameters, signs) -> sparse.csr_matrix:
        """The rate model's weight matrix with the fitted neurons' signs set, assembled as ConnectomeCircuit.configure
        assembles it (same order of arithmetic), so that signs of exactly ±1 give the same bits as the saved copy."""
        data = self.data
        sign = self.file_signs.copy()
        for s, v in signs:
            sign[s["neurons"]] = v
        active = self.keep & (sign[data.pre] != 0)
        n = len(data.ids)
        if self._scale is not None:
            weights = sign[data.pre[active]] * (data.synapses[active] / self._scale["value"]) * p.global_gain
        elif connectome.relative_weights(data):
            weights = sign[data.pre[active]] * (data.synapses[active] / self.model.weight_scale["value"]) * p.global_gain
        else:
            weights = sign[data.pre[active]] * data.synapses[active] * p.global_gain
        matrix = sparse.csr_matrix((weights, (data.post[active], data.pre[active])), shape=(n, n))
        matrix.sum_duplicates()
        matrix.sort_indices()
        return matrix

    def observe(self, values, indices) -> list[dict]:
        """Each target's activities (a, and b when it compares) and residual under these settings."""
        if self.deadline is not None and time.time() > self.deadline:
            raise TimeLimit("The fit passed its time limit.")
        self._configure(values)
        standing = self.standing(values)
        wanted = {}
        for k in indices:
            part = self.parts[k]
            wanted[part["run"]] = None
            if isinstance(part["compare"], str):  # "unmanipulated": the same part in the run without manipulations
                wanted[part["base"]] = None
        for key in wanted:
            drive, manip = key
            interventions = Interventions(cell_types=[*standing, *self._manips[manip]])
            activity = toolkit._window_activity(self.model, interventions, self._drives[drive], self.ms,
                                                self.average_ms, self.seed)
            if not np.isfinite(activity).all():
                raise FloatingPointError("The model gave a nonfinite activity.")
            wanted[key] = activity
            self.runs += 1
        out = []
        for k in indices:
            t, part = self.targets[k], self.parts[k]
            activity = wanted[part["run"]]
            a = float(activity[part["measure"]].mean())
            if t["relation"] == "equals":
                b, residual = None, a - t["value"]
            else:
                unmanipulated = isinstance(part["compare"], str)
                b = float((wanted[part["base"]] if unmanipulated else activity)[
                    part["measure"] if unmanipulated else part["compare"]].mean())
                d = a - b
                residual = max(0., t["margin"] - d) if t["relation"] == "above" else max(0., t["margin"] + d)
            out.append({"target": k, "a": a, "b": b, "residual": float(residual)})
        return out


def _rms(values) -> float | None:
    values = [float(v) for v in values]
    return float(math.sqrt(sum(v * v for v in values) / len(values))) if values else None


def _starts(k: int, count: int, seed: int, defaults: np.ndarray) -> list[np.ndarray]:
    """The defaults first, then uniform draws on [0, 1]^k from default_rng([seed, start])."""
    out = [defaults.copy()]
    for j in range(1, count):
        out.append(np.random.default_rng([int(seed), j]).uniform(0., 1., size=k))
    return out


def _search(ctx: Context, indices, u0: np.ndarray, budget: int, free=None) -> dict:
    """One bounded least-squares search from u0 over the settings in `free` (all by default), the rest held at u0.
    Stops after `budget` loss evaluations, keeping the best point seen."""
    free = list(range(len(u0))) if free is None else list(free)
    state = {"evaluations": 0, "best": None, "best_u": u0.copy()}

    def full(x):
        u = u0.copy()
        u[free] = x
        return u

    def residuals(x):
        if state["evaluations"] >= budget:
            raise _Budget
        state["evaluations"] += 1
        u = full(x)
        values = [_to_value(s, v) for s, v in zip(ctx.settings, u)]
        r = np.array([o["residual"] for o in ctx.observe(values, indices)])
        loss = float(np.mean(r * r))
        if state["best"] is None or loss < state["best"]:
            state["best"], state["best_u"] = loss, u.copy()
        return r

    status = "converged"
    if not free:
        residuals(np.zeros(0))
    else:
        try:
            result = least_squares(residuals, u0[free], bounds=(np.zeros(len(free)), np.ones(len(free))),
                                   method="trf", diff_step=DIFF_STEP, max_nfev=budget, x_scale=1.)
            status = {0: "stopped at the evaluation budget", -1: "stopped: improper input"}.get(result.status,
                                                                                               "converged")
        except _Budget:
            status = "stopped at the evaluation budget"
    return {"u": state["best_u"], "loss": state["best"], "evaluations": state["evaluations"], "status": status}


def _values(settings, u) -> list[float]:
    return [_to_value(s, v) for s, v in zip(settings, u)]


def fit_once(ctx: Context, indices: list[int], starts: int, seed: int, budget: int) -> dict:
    """The whole fitting procedure on one wiring and one set of targets: the starts, the best start, signs rounded,
    the rest polished, and settings no fitted target sees put back to their defaults."""
    settings = ctx.settings
    k = len(settings)
    defaults = np.array([_to_unit(s, s["default"]) for s in settings])
    runs_before = ctx.runs
    tried = []
    for j, u0 in enumerate(_starts(k, starts, seed, defaults)):
        found = _search(ctx, indices, u0, budget)
        tried.append({"start": j, "from": _values(settings, u0), "values": _values(settings, found["u"]),
                      "u": found["u"].tolist(), "loss": found["loss"], "rms": math.sqrt(found["loss"]),
                      "evaluations": found["evaluations"], "status": found["status"]})
    best = min(tried, key=lambda r: (r["loss"], r["start"]))
    u = np.array(best["u"])
    continuous = _values(settings, u)
    sign_index = [i for i, s in enumerate(settings) if s["kind"] == "sign"]
    for i in sign_index:
        u[i] = _to_unit(settings[i], 1. if continuous[i] >= 0 else -1.)
    polish = None
    rest = [i for i in range(k) if i not in sign_index]
    if sign_index and rest:
        polish = _search(ctx, indices, u, budget, free=rest)
        u = polish["u"]
    # Seen check: a setting that moves no fitted target's activity across its whole range is not seen by them.
    values = _values(settings, u)
    here = ctx.observe(values, indices)
    unseen = []
    for i, s in enumerate(settings):
        moved = 0.
        for end in (s["low"], s["high"]):
            trial = list(values)
            trial[i] = end
            there = ctx.observe(trial, indices)
            moved = max(moved, *(abs(a["a"] - b["a"]) + abs((a["b"] or 0.) - (b["b"] or 0.)) for a, b in zip(here, there)))
        if moved <= SEEN_TOLERANCE:
            unseen.append(i)
    for i in unseen:
        values[i] = settings[i]["default"]
    final = ctx.observe(values, indices)
    return {"values": values, "continuous": continuous, "unseen": unseen, "starts": tried, "best_start": best["start"],
            "polish": None if polish is None else {k_: polish[k_] for k_ in ("evaluations", "status")},
            "residuals": {o["target"]: o["residual"] for o in final}, "rms": _rms(o["residual"] for o in final),
            "runs": ctx.runs - runs_before}


def _profile(ctx: Context, values: list[float], indices: list[int], fitted_rms: float, unseen: list[int],
             budget: int = PROFILE_EVALUATIONS + 10) -> list[dict]:
    """For each setting seen by the targets, the fitted targets' RMS error at PROFILE_POINTS values across its bounds
    (signs on their continuous range) with every other seen setting refitted there by a short bounded search from the
    fit (`budget` evaluations); which values fit about as well as the fit, which fit better, and which other settings
    had to move to make them fit (a trade-off). A setting is pinned only when no other value tried fits about as well."""
    tolerance = max(1e-4, PROFILE_TOLERANCE * fitted_rms)
    settings = ctx.settings
    seen = [i for i in range(len(settings)) if i not in unseen]
    fitted_u = np.array([_to_unit(s, v) for s, v in zip(settings, values)])
    grid = np.linspace(0., 1., PROFILE_POINTS)
    out = []
    for i, s in enumerate(settings):
        if i in unseen:
            out.append(None)
            continue
        others = [j for j in seen if j != i]
        points = []
        for g in grid:
            u0 = fitted_u.copy()
            u0[i] = g
            if others and budget:
                found = _search(ctx, indices, u0, budget, free=others)
                u, rms, status = found["u"], math.sqrt(found["loss"]), found["status"]
            else:
                u, status = u0, "fixed"
                rms = _rms(o["residual"] for o in ctx.observe(_values(settings, u0), indices))
            moved = [settings[j]["label"] for j in others if abs(u[j] - fitted_u[j]) > AGREE]
            points.append({"value": _to_value(s, g), "rms": rms, "status": status, "moved": moved,
                           "others": {settings[j]["label"]: _to_value(settings[j], u[j]) for j in others}})
        nearest = int(np.argmin(np.abs(grid - fitted_u[i])))
        good = [n for n, pt in enumerate(points) if pt["rms"] <= fitted_rms + tolerance]
        better = [n for n, pt in enumerate(points) if pt["rms"] < fitted_rms - tolerance]
        elsewhere = [n for n in good if n != nearest]
        values_good = [points[n]["value"] for n in good] + [values[i]]
        out.append({"points": points, "tolerance": tolerance, "refitted": [settings[j]["label"] for j in others],
                    "as_well": [min(values_good), max(values_good)], "all_as_well": len(good) == len(points),
                    "pinned": not elsewhere,
                    "better": [points[n]["value"] for n in better],
                    "best_rms": min(pt["rms"] for pt in points),
                    "trades_with": sorted({m for n in elsewhere for m in points[n]["moved"]})})
    return out


# ------------------------------------------------------------------------------------------------------ tasks

def _task(task):
    """(index, row): one fit on one wiring (the measured brain, or a shuffled draw written to a temporary file)."""
    index, spec = task
    folder = None
    row = {"wiring": spec["wiring"], "fold": spec["fold"], "family": spec.get("family"), "draw": spec.get("draw"),
           "seed": spec.get("seed")}
    try:
        p = ConnectomeParameters.model_validate(spec["parameters"])
        data = load_circuit(Path(spec["circuit_path"]))
        if data.sha256 != spec["circuit_sha256"]:
            raise ValueError(f"The {data.key} brain changed while the fit ran.")
        path = data.path
        if spec["wiring"] == "shuffled":
            from digitalfly import nulls
            d = nulls.draw(data, spec["family"], spec["seed"], p, spec["multi_edges"])
            folder = Path(tempfile.mkdtemp(prefix="draw-", dir=spec.get("folder")))
            path = nulls.write_draw(data, d, folder, overwrite=True)
            row["wiring_sha256"] = d.wiring_sha256
        settings = [{**s, "neurons": None if s["neurons"] is None else np.asarray(s["neurons"], dtype=np.int64)}
                    for s in spec["settings"]]
        ctx = Context(p, path, settings, spec["targets"], spec["ms"], spec["average_ms"], spec["model_seed"],
                      spec.get("deadline"))
        done = fit_once(ctx, spec["train"], spec["starts"], spec["fit_seed"], spec["budget"])
        row.update(values=done["values"], continuous=done["continuous"], unseen=done["unseen"],
                   train_rms=done["rms"], train_residuals=done["residuals"], best_start=done["best_start"],
                   polish=done["polish"])
        evaluate = spec["evaluate"]
        if evaluate:
            fitted = ctx.observe(done["values"], evaluate)
            row["evaluated"] = fitted
        if spec["defaults"]:
            defaults = [s["default"] for s in settings]
            row["defaults_evaluated"] = ctx.observe(defaults, list(range(len(spec["targets"]))))
        if spec["profile"]:
            row["starts"] = done["starts"]
            row["profile"] = _profile(ctx, done["values"], spec["train"], done["rms"], done["unseen"],
                                      spec["profile_budget"])
        row["runs"] = ctx.runs
        row["error"] = None
    except TimeLimit as exc:
        row["error"], row["time_limit"] = f"TimeLimit: {exc}", True
    except Exception as exc:
        row["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)
    return index, row


def _sign_operations(settings, values, unseen) -> list[dict]:
    return [{"op": "sign", "parts": {"types": [s["part"]]}, "sign": "excitatory" if v >= 0 else "inhibitory"}
            for i, (s, v) in enumerate(zip(settings, values)) if s["kind"] == "sign" and i not in unseen]


def _check_saved(plan_: dict, spec: dict, values, unseen) -> dict:
    """Run every target through toolkit.open_loop's model on the copy the editor would write (signs set by its sign
    operation), with the fitted gains and multipliers, and compare with what the fit computed."""
    from digitalfly import edits
    data, settings, targets = plan_["data"], plan_["settings"], plan_["targets"]
    ctx = Context(plan_["parameters"], data.path, settings, targets, spec["ms"], spec["average_ms"], spec["model_seed"])
    ops = _sign_operations(settings, values, unseen)
    fitted_p = ctx.parameters(values)
    standing = ctx.standing(values)
    folder, path = None, data.path
    try:
        if ops:
            edit = edits.plan(data.key, ops, name="saved-copy-check")
            body, suffix = edits.content(edit)
            folder = Path(tempfile.mkdtemp(prefix="check-", dir=spec.get("folder")))
            path = folder / f"fit-check{suffix}"
            path.write_bytes(body)
        model = toolkit._open_model(fitted_p, path)
        largest = 0.
        mine = ctx.observe(values, list(range(len(targets))))
        for k, t in enumerate(targets):
            part = ctx.parts[k]
            drive = ctx._drives[part["run"][0]]
            interventions = Interventions(cell_types=[*standing, *ctx._manips[part["run"][1]]])
            activity = toolkit._window_activity(model, interventions, drive, ctx.ms, ctx.average_ms, ctx.seed)
            largest = max(largest, abs(float(activity[part["measure"]].mean()) - mine[k]["a"]))
        return {"largest_difference": largest, "operations": ops,
                "text": ("The copy the editor writes, run through the open-loop model with the fitted gains and "
                         f"multipliers, gives the fitted activities {'exactly' if largest == 0 else f'within {largest:.2g}'}.")}
    finally:
        toolkit._open_models.clear()
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)


def _tasks(request: FitRequest, plan_: dict) -> list[dict]:
    settings = [{**s, "neurons": None if s["neurons"] is None else s["neurons"].tolist()} for s in plan_["settings"]]
    base = {"parameters": plan_["parameters"].model_dump(mode="json"), "circuit_path": plan_["circuit_path"],
            "circuit_sha256": plan_["circuit_sha256"], "settings": settings, "targets": plan_["targets"],
            "ms": request.ms, "average_ms": request.average_ms, "model_seed": request.seed, "starts": request.starts,
            "fit_seed": request.fit_seed, "budget": plan_["per_start"], "profile_budget": plan_["profile_budget"],
            "profile": False, "defaults": False}
    mode, train, held = plan_["mode"], plan_["train"], plan_["held"]
    every = list(range(len(plan_["targets"])))

    def folds(wiring: dict) -> list[dict]:
        main = {**base, **wiring, "fold": None, "train": train, "evaluate": every, "defaults": True}
        out = [main]
        if mode == "leave-one-out":
            out += [{**base, **wiring, "fold": k, "train": [i for i in train if i != k], "evaluate": [k]} for k in held]
        return out
    specs = []
    for spec in folds({"wiring": "measured"}):
        if spec["fold"] is None:
            spec.update(profile=True, check=True)
        specs.append(spec)
    if request.wiring is not None:
        w = request.wiring
        for family in w.families:
            for d in range(w.draws):
                specs += folds({"wiring": "shuffled", "family": family, "draw": d, "seed": w.seed + d,
                                "multi_edges": w.multi_edges})
    return specs


def sweep_stale(folder: Path | None = None) -> list[str]:
    """Remove run folders that a fit killed outright (SIGKILL, a crash) left behind: older than STALE_SECONDS and
    written by a process that no longer runs."""
    import psutil
    removed = []
    # digitalfly-fit-run-* folders, and the digitalfly-fit-* draw folders of earlier versions (which have no pid file).
    for path in Path(folder or tempfile.gettempdir()).glob("digitalfly-fit-*"):
        try:
            if not path.is_dir() or path.is_symlink() or time.time() - path.stat().st_mtime < STALE_SECONDS:
                continue
            pid = (path / "pid").read_text().strip() if (path / "pid").is_file() else ""
            if pid.isdigit() and psutil.pid_exists(int(pid)):
                continue
            shutil.rmtree(path, ignore_errors=True)
            removed.append(path.name)
        except OSError:
            continue
    return removed


class _Stopped(SystemExit):
    """SIGTERM (a cancelled job): unwind, so that the run folder is removed on the way out."""


def run(request: FitRequest, workers: int | None = None, on_progress=None, plan_: dict | None = None) -> dict:
    """Plan and run a fit with its held-out check and (when asked) its wiring test, and return the honesty report.
    `on_progress(done, total)` is called as fits finish. Rows do not depend on the number of workers.

    Shuffled draws and the saved-copy check are written in one run folder in the temporary folder, removed when the fit
    ends, fails or is cancelled (SIGTERM unwinds the fit); folders that a killed fit left behind are swept away by the
    next one. A fit still running after LIMITS["wall_seconds"] ends as an error (FitRefused) that says what to lower."""
    started = time.monotonic()
    plan_ = plan_ or plan(request)
    sweep_stale()
    folder = Path(tempfile.mkdtemp(prefix=RUN_PREFIX))
    (folder / "pid").write_text(str(os.getpid()))
    previous = None
    if threading.current_thread() is threading.main_thread():
        def stop(number, frame):
            raise _Stopped(128 + number)
        previous = signal.signal(signal.SIGTERM, stop)
    try:
        return _run(request, workers, on_progress, plan_, folder, started)
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)
        shutil.rmtree(folder, ignore_errors=True)


def _run(request, workers, on_progress, plan_, folder: Path, started: float) -> dict:
    deadline = time.time() + LIMITS["wall_seconds"]
    specs = [{**spec, "folder": str(folder), "deadline": deadline} for spec in _tasks(request, plan_)]
    rows = [None] * len(specs)
    workers = request.workers if workers is None else workers
    done = {"n": 0}

    def finished(index, row):
        rows[index] = row
        done["n"] += 1
        if on_progress is not None:
            on_progress(done["n"], len(specs))
    tasks = list(enumerate(specs))
    if workers <= 1:
        for task in tasks:
            finished(*_task(task))
    else:
        def failed(task, error):
            s = task[1]
            return {"wiring": s["wiring"], "fold": s["fold"], "family": s.get("family"), "draw": s.get("draw"),
                    "seed": s.get("seed"), "error": error}
        with toolkit.thread_limit(workers):
            toolkit._parallel(_task, tasks, workers, finished, failed)
    if any(r.get("time_limit") for r in rows) or time.time() > deadline:
        raise FitRefused(
            f"The fit passed its time limit of about {_minutes(LIMITS['wall_seconds'])} after "
            f"{_minutes(time.monotonic() - started)}, so it stopped and no result is given. It was planned at about "
            f"{_minutes(plan_['seconds_planned'])}. Use fewer starts, fewer evaluations per start, fewer shuffled "
            "draws, a held-out split instead of leave-one-out, or shorter runs (ms).")
    main = rows[0]
    if not main.get("error"):  # in this process, where the brain's name loads as it did for the request
        try:
            main["check"] = _check_saved(plan_, specs[0], main["values"], main["unseen"])
        except Exception as exc:
            main["check"] = {"largest_difference": None, "text": f"The check could not run: {type(exc).__name__}: {exc}"}
    report = assemble(request, plan_, specs, rows)
    report["seconds"] = round(time.monotonic() - started, 1)
    return report


# ------------------------------------------------------------------------------------------------------ the report

def _held_out_rms(rows: list[dict], specs: list[dict], mode: str, held: list[int]) -> dict | None:
    """The held-out error of one wiring from its rows: the fitted error on the held-out targets (chosen), or each
    target's error when the fit left it out (leave-one-out); with the defaults' error on the same targets."""
    main = next(r for r, s in zip(rows, specs) if s["fold"] is None)
    if mode == "none" or main.get("error"):
        return None
    defaults = {o["target"]: o["residual"] for o in main.get("defaults_evaluated") or []}
    if mode == "chosen":
        fitted = {o["target"]: o["residual"] for o in main["evaluated"] if o["target"] in held}
    else:
        fitted = {}
        for r, s in zip(rows, specs):
            if s["fold"] is not None:
                if r.get("error"):
                    return {"error": r["error"]}
                fitted[s["fold"]] = r["evaluated"][0]["residual"]
    return {"fitted": _rms(fitted[k] for k in held), "defaults": _rms(defaults[k] for k in held),
            "per_target": {k: fitted[k] for k in held}}


def _wiring_verdict(measured: float | None, values: list[float], on_held_out: bool) -> dict:
    n = len(values)
    if measured is None or not n:
        return {"text": "The wiring test has no result: no shuffled wiring could be fitted.", "shows_wiring": None}
    as_well = sum(v <= measured + 1e-12 for v in values)
    p = (1 + as_well) / (n + 1)
    which = "held-out" if on_held_out else "fitted"
    better = p <= .05
    if not better and as_well == 0:  # better than every shuffle, but too few shuffles for the test to say so
        text = (f"The measured wiring fits the {which} targets better than all {n} shuffled wirings fitted the same "
                f"way, but {n} shuffles cannot show it: the smallest possible p is {1 / (n + 1):.3g}. Run at least 19 "
                "draws to test whether the wiring matters.")
        return {"as_well": 0, "shuffles": n, "p": p, "shows_wiring": None, "text": text, "percentile": 0.}
    if better:
        text = (f"The measured wiring fits the {which} targets better than every one of the {n} shuffled wirings "
                f"fitted the same way" if as_well == 0 else
                f"The measured wiring fits the {which} targets better than {n - as_well} of {n} shuffled wirings "
                "fitted the same way")
        text += f" (p = {p:.3g}, one-sided, with the +1 correction)."
    else:
        text = (f"These targets do not show that the wiring matters: {as_well} of {n} shuffled wirings, fitted the "
                f"same way, fit the {which} targets at least as well as the measured wiring (p = {p:.3g}).")
        if n < 19:
            text += f" With {n} shuffles the smallest possible p is {1 / (n + 1):.3g}."
    if not on_held_out:
        text += (" This compares errors on the targets that were fitted, which is a weaker test than on held-out "
                 "targets: a flexible model can fit any wiring.")
    return {"as_well": as_well, "shuffles": n, "p": p, "shows_wiring": better, "text": text,
            "percentile": 100. * (sum(v < measured - 1e-12 for v in values) + .5 * sum(abs(v - measured) <= 1e-12
                                                                                         for v in values)) / n}


def assemble(request: FitRequest, plan_: dict, specs: list[dict], rows: list[dict]) -> dict:
    settings, targets, mode = plan_["settings"], plan_["targets"], plan_["mode"]
    train, held = plan_["train"], plan_["held"]
    p, data = plan_["parameters"], plan_["data"]
    measured = [(r, s) for r, s in zip(rows, specs) if s["wiring"] == "measured"]
    main = measured[0][0]
    if main.get("error"):
        raise RuntimeError(f"The fit on the measured brain failed: {main['error']}")
    warnings = []
    values, unseen, continuous = main["values"], main["unseen"], main["continuous"]
    starts = main["starts"]
    best_loss = min(s["loss"] for s in starts)
    tolerance = max(1e-10, .05 * best_loss) + 1e-8
    agreeing = [s for s in starts if s["loss"] <= best_loss + tolerance]
    best_start = next(s for s in starts if s["start"] == main["best_start"])
    budget_stop = "budget" in best_start["status"] or "budget" in ((main["polish"] or {}).get("status") or "")
    stopped = [s for s in starts if "budget" in s["status"]]
    profile = main["profile"]
    # Trade-offs: settings that had to move for another one to fit as well elsewhere, gathered into groups.
    groups = []
    for i, prof in enumerate(profile):
        if prof is None or not prof["trades_with"]:
            continue
        group = {settings[i]["label"], *prof["trades_with"]}
        for other in [g for g in groups if g & group]:
            group |= other
            groups.remove(other)
        groups.append(group)
    order = [s["label"] for s in settings]
    groups = [sorted(g, key=order.index) for g in groups]
    rows_settings = []
    for i, s in enumerate(settings):
        spread = [st["values"][i] for st in agreeing]
        span = s["high"] - s["low"] if s["scale"] == "linear" else math.log(s["high"]) - math.log(s["low"])
        width = (max(spread) - min(spread)) if s["scale"] == "linear" else math.log(max(spread)) - math.log(min(spread))
        agree = width <= AGREE * span if len(starts) > 1 else None  # one start: agreement was not checked
        item = {"kind": s["kind"], "part": s["part"], "label": s["label"], "low": s["low"], "high": s["high"],
                "scale": s["scale"], "default": s["default"],
                "starts": {"reaching_best": len(agreeing), "of": len(starts), "min": min(spread), "max": max(spread),
                           "agree": agree}}
        if i in unseen:  # no number for a setting the targets cannot see, not even the starts' spread
            item["starts"].update(min=None, max=None, agree=None)
            item.update(verdict="unseen", fitted=None,
                        text=f"The fitted targets do not see the {s['label']} at all: moving it across its bounds "
                             "changes none of their activities. It keeps its default, and no fitted value is given.")
        else:
            prof = profile[i]
            item["fitted"] = values[i]
            item["as_well"] = prof["as_well"]
            item["profile"] = {"refitted": prof["refitted"], "points": prof["points"], "tolerance": prof["tolerance"],
                               "better": prof["better"], "trades_with": prof["trades_with"]}
            if s["kind"] == "sign":
                item.update(continuous=continuous[i], sign=1 if values[i] > 0 else -1)
            group = next((g for g in groups if s["label"] in g), None)
            refitted = " with the other free settings refitted at each" if prof["refitted"] else ""
            if prof["better"]:
                item.update(verdict="unsettled",
                            text=f"Values of the {s['label']} from {_number(min(prof['better']))} to "
                                 f"{_number(max(prof['better']))} fit better than the fitted one{refitted} (error "
                                 f"{_number(prof['best_rms'])} against {_number(main['train_rms'])}), so the fit did "
                                 "not find its best value.")
            elif budget_stop:
                item.update(verdict="unsettled",
                            text=f"The fit stopped at its budget before it settled, so the {s['label']} is where it "
                                 "stopped, not a best fit.")
            elif group:
                item.update(verdict="unpinned",
                            text=f"The {s['label']} trades off with {_joined(g for g in group if g != s['label'])}"
                                 ". The targets pin only their combination, so no single value of it is pinned.")
            elif prof["all_as_well"]:
                item.update(verdict="unpinned",
                            text=f"The targets see the {s['label']} but do not pin it: every value tried across its "
                                 f"bounds fits them as well as the fitted one{refitted}.")
            elif not prof["pinned"]:
                low, high = prof["as_well"]
                item.update(verdict="unpinned",
                            text=f"The targets do not pin the {s['label']}: values from {_number(low)} to "
                                 f"{_number(high)} fit about as well as the fitted one{refitted}.")
            elif agree is False:
                item.update(verdict="unpinned",
                            text=f"Starts that fit equally well disagree on the {s['label']} ({_number(min(spread))} "
                                 f"to {_number(max(spread))}), so the targets do not pin it.")
            else:
                item.update(verdict="pinned",
                            text=f"The {s['label']} is pinned: no other value tried across its bounds "
                                 f"({PROFILE_POINTS} evenly spaced) fits about as well{refitted}."
                                 + (" The starts agree." if agree else ""))
            position = _to_unit(s, values[i])
            edge = s["kind"] != "sign" and (position <= 1e-4 or position >= 1 - 1e-4)
            item["on_bound"] = bool(edge)
            if edge:
                warnings.append(f"The fitted {s['label']} sits on its bound ({_number(values[i])}). The best value may "
                                "lie beyond it, so widen the bounds or treat it as a limit, not an estimate.")
            if s["kind"] == "sign" and item["verdict"] != "pinned":
                warnings.append(f"The sign of {s['part']} is saved as {'+1' if values[i] > 0 else '-1'}, but the "
                                "targets do not pin it, so that sign is a guess.")
            if s["kind"] == "sign" and abs(continuous[i]) < NEAR_ZERO:
                warnings.append(f"The fitted sign of {s['part']} sits near zero ({continuous[i]:+.2f}): the targets "
                                f"barely prefer either sign. It is saved as {'+1' if values[i] > 0 else '-1'}, which "
                                "is close to a coin toss.")
        rows_settings.append(item)
    if budget_stop:
        warnings.insert(0, "The fit stopped at its budget before it settled. These settings are where it stopped, not "
                           "a best fit. Allow more evaluations per start.")
    elif stopped:
        warnings.append(f"{len(stopped)} of {len(starts)} starts stopped at their budget before they settled, so "
                        "they may not show every answer that fits.")
    if any(r.get("profile", {}).get("better") for r in rows_settings) and not budget_stop:
        warnings.insert(0, "Values the report tried while checking the settings fit better than the fit itself, so "
                           "the fit did not find its best. Allow more evaluations per start, or more starts.")
    for group in groups:
        warnings.append(f"Within these targets, {_joined(group)} trade off. The targets pin only their combination, "
                        "not either one.".replace("either one", "any one of them" if len(group) > 2 else "either one"))
    distinct = len({plan_["observations"][k] for k in train})
    if distinct < len(settings):
        warnings.append(f"There are fewer distinct fitted observations ({distinct}) than free settings "
                        f"({len(settings)}), so the targets cannot pin every setting. Add targets that ask about other "
                        "conditions or parts, or free fewer settings.")
    if all(r["verdict"] != "pinned" for r in rows_settings):
        warnings.append("No setting is pinned down by these targets.")
    split = [r["label"] for r in rows_settings if r["starts"]["agree"] is False]
    if split and len(agreeing) > 1:
        warnings.append(f"Starts that fit equally well give different values of the {', '.join(split)}, so these "
                        "targets do not decide between them.")
    if len(starts) == 1:
        warnings.append("The fit ran from one start, so agreement between starts was not checked. Other starts may "
                        "find other answers.")
    elif len(agreeing) == 1:
        warnings.append(f"Only one of {len(starts)} starts reached the best fit; the others stopped elsewhere. A "
                        "different seed or more starts may find other answers.")
    defaults_eval = {o["target"]: o for o in main["defaults_evaluated"]}
    fitted_eval = {o["target"]: o for o in main["evaluated"]}
    held_out = _held_out_rms([r for r, _ in measured], [s for _, s in measured], mode, held)
    unmet = [k for k in train if abs(main["train_residuals"][k]) > 1e-6]
    if unmet and len(unmet) == len(train):
        warnings.append("No fitted target is met exactly. The targets may contradict each other or ask for more than "
                        "the free settings can give.")
    elif unmet:
        warnings.append(f"{len(unmet)} of {len(train)} fitted targets are not met (target "
                        f"{', '.join(str(k + 1) for k in unmet)}).")
    default_train = _rms(defaults_eval[k]["residual"] for k in train)
    if default_train and main["train_rms"] > .9 * default_train:
        warnings.append(f"The fit barely improves on the brain's own settings: the error on the fitted targets goes "
                        f"from {default_train:.4g} to {main['train_rms']:.4g}. The free settings cannot do what these "
                        "targets ask.")
    if held_out and held_out.get("fitted") is not None and held_out["fitted"] >= held_out["defaults"] - 1e-12:
        warnings.append(f"The fit does not help on the held-out targets: their error is {held_out['fitted']:.4g} "
                        f"fitted and {held_out['defaults']:.4g} with the defaults. The fit does not carry over.")
    if mode == "none":
        warnings.append("No held-out check was made, so nothing says how well the fit carries over to targets it did "
                        "not see. Mark some targets as held out, or use leave-one-out.")
    if held_out and held_out.get("error"):
        warnings.append(f"The held-out check failed: {held_out['error']}")
    target_rows = []
    for k, t in enumerate(targets):
        entry = {**t, "role": "held out" if (mode == "chosen" and k in held) else "fitted",
                 "default": {key: defaults_eval[k][key] for key in ("a", "b", "residual")},
                 "fitted": {key: fitted_eval[k][key] for key in ("a", "b", "residual")}}
        if mode == "leave-one-out" and held_out and held_out.get("per_target"):
            entry["left_out"] = {"residual": held_out["per_target"][k]}
        target_rows.append(entry)
    wiring = None
    if request.wiring is not None:
        wiring = _wiring(request, rows, specs, mode, held, held_out, main["train_rms"])
        if wiring["failed"]:
            warnings.append(f"{wiring['failed']} shuffled wirings could not be fitted; they are left out of the test.")
        if wiring["verdict"]["shows_wiring"] is False:
            warnings.insert(0, wiring["verdict"]["text"])
    labels = {"fitted": "fitted: chosen by a fit to the targets given, not measured, not learned biology and not "
                        "validated",
              "targets": "what the person gave, with their sources; not checked by the fit",
              "structure": connectome.structure_label(data), "signs": connectome.signs_label(data),
              "dynamics": "engineered", "result": SCOPE}
    if connectome.relative_weights(data):
        labels["weights"] = connectome.weights_label(data)
    state = connectome.fit_state(data, p, ())  # a fit on top of a fitted brain: which of its states it started from
    if state is not None:
        labels["parent_fitted"] = state["label"]
        warnings.append(f"This brain is itself fitted. {state['text']} The new fit starts from there.")
    standing = [{"name": s["part"], "side": "both", "mode": "scale", "value": v}
                for i, (s, v) in enumerate(zip(settings, values)) if s["kind"] == "multiplier" and i not in unseen
                and v != 1.]
    fitted_parameters = {s["kind"]: v for s, v in zip(settings, values) if s["kind"] in ("global_gain", "input_gain")}
    return {
        "command": "fit", "fit_version": FIT_VERSION, "circuit": data.key, "circuit_sha256": data.sha256,
        "species": data.species, "parameters": p.model_dump(mode="json"), "chosen_parameters": plan_["chosen"],
        "suggested": request.suggested, "request": request.model_dump(mode="json", exclude_unset=True),
        "ms": request.ms, "average_ms": request.average_ms, "seed": request.seed,
        "not_fitted": NOT_FITTED,
        "loss": "mean over the fitted targets of the squared residual: a - value (equals); max(0, margin - (a - b)) "
                "(above); max(0, margin + (a - b)) (below). Errors are its square root (RMS), in activity units.",
        "optimiser": {"method": "scipy.optimize.least_squares, trust region reflective, two-point differences "
                                f"(diff_step {DIFF_STEP:g}), settings on [0, 1] mapped onto their bounds (gains on a "
                                "log scale)",
                      "starts": request.starts, "fit_seed": request.fit_seed,
                      "start_rule": "the defaults, then uniform draws from numpy default_rng([fit_seed, start])",
                      "evaluations_per_start": plan_["per_start"],
                      "then": "signs rounded to +1 or -1 and the other settings polished with the signs fixed; "
                              "settings no fitted target sees put back to their defaults"},
        "holdout": {"mode": mode, "fitted_targets": [k + 1 for k in train], "held_out_targets": [k + 1 for k in held]},
        "settings": rows_settings, "targets": target_rows,
        "errors": {"fitted": {"defaults": default_train, "fit": main["train_rms"]},
                   "held_out": None if held_out is None else {k: v for k, v in held_out.items() if k != "per_target"}},
        "fitted_parameters": fitted_parameters, "standing": standing,
        "operations": _sign_operations(settings, values, unseen),
        "starts": [{k: v for k, v in s.items() if k != "u"} for s in starts], "polish": main["polish"],
        "wiring_test": wiring, "check": main.get("check"), "warnings": warnings, "labels": labels,
        **({"fitted_state": state} if state is not None else {}),
        "runs": sum(r.get("runs") or 0 for r in rows), "runs_planned": plan_["runs_planned"], "note": request.note,
        "rows": [{k: v for k, v in r.items() if k not in ("starts", "profile", "defaults_evaluated")} for r in rows],
    }


def _joined(labels) -> str:
    """"the global gain and the output multiplier of IN", "the a, the b and the c"."""
    labels = [f"the {label}" for label in labels]
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]


def settingspan(s: dict, interval) -> float:
    """The share of a setting's bounds an interval covers (on the log scale for gains)."""
    a, b = (_to_unit(s, v) for v in interval)
    return abs(b - a)


def _number(value: float) -> str:
    return f"{value:.4g}"


def _wiring(request, rows, specs, mode, held, held_out, measured_train) -> dict:
    w = request.wiring
    draws = []
    failed = 0
    for family in w.families:
        for d in range(w.draws):
            own = [(r, s) for r, s in zip(rows, specs) if s["wiring"] == "shuffled" and s["family"] == family
                   and s["draw"] == d]
            main = own[0][0]
            if main.get("error") or any(r.get("error") for r, _ in own):
                failed += 1
                draws.append({"family": family, "draw": d, "seed": w.seed + d,
                              "error": next(r["error"] for r, _ in own if r.get("error"))})
                continue
            h = _held_out_rms([r for r, _ in own], [s for _, s in own], mode, held) if mode != "none" else None
            draws.append({"family": family, "draw": d, "seed": w.seed + d, "wiring_sha256": main.get("wiring_sha256"),
                          "fitted_rms": main["train_rms"], "held_out_rms": None if h is None else h["fitted"],
                          "defaults_held_out_rms": None if h is None else h["defaults"], "error": None})
    on_held_out = mode != "none"
    measured = (held_out or {}).get("fitted") if on_held_out else measured_train
    key = "held_out_rms" if on_held_out else "fitted_rms"
    by_family = {}
    for family in w.families:
        values = [d[key] for d in draws if d["family"] == family and d.get("error") is None]
        by_family[family] = {"verdict": _wiring_verdict(measured, values, on_held_out), "values": values}
    every = [d[key] for d in draws if d.get("error") is None]
    return {"families": w.families, "draws": w.draws, "seed": w.seed, "multi_edges": w.multi_edges,
            "compared": "held-out error" if on_held_out else "error on the fitted targets",
            "measured": measured, "rows": draws, "failed": failed, "by_family": by_family,
            "verdict": _wiring_verdict(measured, every, on_held_out),
            "procedure": "each shuffled wiring was fitted by the same procedure, starts, seed and budget as the "
                         "measured brain, with the same held-out split"}


def markdown(report: dict) -> str:
    """The report in words and tables, warnings first."""
    lines = [f"# Fit of {report['circuit']} ({report['species']})", ""]
    if report.get("note"):
        lines += [f"Question. {report['note']}", ""]
    if report["warnings"]:
        lines += ["## Warnings", ""] + [f"- {w}" for w in report["warnings"]] + [""]
    errors = report["errors"]
    lines += ["## Errors (RMS, activity units)", "",
              "| Targets | Defaults | Fitted |", "| --- | --- | --- |",
              f"| Fitted ({len(report['holdout']['fitted_targets'])}) | {_cell(errors['fitted']['defaults'])} | "
              f"{_cell(errors['fitted']['fit'])} |"]
    if errors["held_out"] and errors["held_out"].get("fitted") is not None:
        lines.append(f"| Held out ({report['holdout']['mode']}, {len(report['holdout']['held_out_targets'])}) | "
                     f"{_cell(errors['held_out']['defaults'])} | {_cell(errors['held_out']['fitted'])} |")
    lines += ["", "## Settings", "", "| Setting | Bounds | Default | Fitted | Starts at the best | Verdict |",
              "| --- | --- | --- | --- | --- | --- |"]
    for s in report["settings"]:
        fitted = "not seen" if s["fitted"] is None else (
            f"{s['sign']:+d} (searched {s['continuous']:+.3f})" if s["kind"] == "sign" else _number(s["fitted"]))
        st = s["starts"]
        spread = "" if st["min"] is None else f", {_number(st['min'])} to {_number(st['max'])}"
        lines.append(f"| {s['label']} | {_number(s['low'])} to {_number(s['high'])} | {_number(s['default'])} | "
                     f"{fitted} | {st['reaching_best']} of {st['of']}{spread} | {s['verdict']} |")
    lines += [""] + [f"- {s['text']}" for s in report["settings"]] + [""]
    lines += ["## Targets", "", "| # | Target | Role | Defaults | Fitted | Residual fitted |" +
              (" Residual left out |" if report["holdout"]["mode"] == "leave-one-out" else ""),
              "| --- | --- | --- | --- | --- | --- |" + (" --- |" if report["holdout"]["mode"] == "leave-one-out" else "")]
    for t in report["targets"]:
        row = (f"| {t['number']} | {t['label'] + ': ' if t['label'] else ''}{t['text']} | {t['role']} | "
               f"{_observed(t['default'])} | {_observed(t['fitted'])} | {t['fitted']['residual']:.4g} |")
        if report["holdout"]["mode"] == "leave-one-out":
            row += f" {_cell((t.get('left_out') or {}).get('residual'))} |"
        lines.append(row)
    sources = [t for t in report["targets"] if t.get("source")]
    if sources:
        lines += ["", "Sources. " + " ".join(f"Target {t['number']}: {t['source'].rstrip('.')}." for t in sources)]
    w = report.get("wiring_test")
    if w:
        lines += ["", "## Wiring test", "", w["verdict"]["text"], "",
                  f"Measured brain: {_cell(w['measured'])} ({w['compared']}). Shuffles ({', '.join(w['families'])}, "
                  f"{w['draws']} draws each): " + ", ".join(_cell(d.get('held_out_rms') if w['compared'] ==
                                                                   'held-out error' else d.get('fitted_rms'))
                                                             for d in w["rows"] if d.get("error") is None) + "."]
    lines += ["", "## How it was fitted", "", report["not_fitted"], "", f"Loss: {report['loss']}",
              f"Optimiser: {report['optimiser']['method']}; {report['optimiser']['starts']} starts "
              f"({report['optimiser']['start_rule']}), at most {report['optimiser']['evaluations_per_start']} "
              f"evaluations each; then {report['optimiser']['then']}.",
              f"Runs: {report['runs']:,} model runs of {report['ms']} ms (mean of the last {report['average_ms']} ms)."]
    if report.get("check"):
        lines.append(f"Check: {report['check']['text']}")
    lines += ["", "Labels: " + "; ".join(f"{k} {v}" for k, v in report["labels"].items()) + "."]
    return "\n".join(lines)


def _cell(value) -> str:
    return "—" if value is None else f"{value:.4g}"


def _observed(o: dict) -> str:
    return f"{o['a']:.4g}" + ("" if o.get("b") is None else f" vs {o['b']:.4g}")


# ------------------------------------------------------------------------------------------------------ saving

def save(report: dict, name: str, replace: bool = False, in_use=frozenset(), report_id: str | None = None) -> dict:
    """Save a fit as a fitted brain: the editor's copy of the brain (edit-fit-NAME) with the fitted signs set by its
    sign operation, a title that says it is fitted and not measured, and the fit's record in its provenance: targets
    and sources, optimiser, errors, the wiring test, and the fitted gains (as the copy's suggested parameters) and
    multipliers (as standing output scaling), so that "the brain as fitted" is one choice in every page."""
    from digitalfly import edits
    if not isinstance(report, dict) or report.get("command") != "fit":
        raise edits.EditRefused("That is not a fit report.")
    data = load_circuit(report["circuit"])
    if data.sha256 != report["circuit_sha256"]:
        raise edits.EditRefused(f"The {report['circuit']} brain has changed since the fit, so its result no longer "
                                "describes it. Run the fit again.")
    name = name.removeprefix(edits.PREFIX)
    name = name if name.startswith(NAME_PREFIX) else NAME_PREFIX + name
    if report.get("fit_version") != FIT_VERSION or not isinstance(report.get("operations"), list):
        raise edits.EditRefused("That fit report was written by another version of the fit, so it cannot be saved. "
                                "Run the fit again.")
    block = fit_block(report, report_id)
    # What the brain suggested before it was fitted, so that an edit or a draw of the fitted brain can put it back.
    block["parent_suggested"] = {"parameters": data.defaults.get("suggested_parameters"),
                                 "label": data.defaults.get("suggested_label")}
    return edits.save(report["circuit"], report["operations"], name, report.get("note"), replace=replace,
                      in_use=in_use, fit=block)


def fit_block(report: dict, report_id: str | None = None) -> dict:
    """What a fitted brain records of its fit (provenance.fit)."""
    from digitalfly import __version__
    base, defaults = dict(report["parameters"]), ConnectomeParameters().model_dump(mode="json")
    suggested = {k: v for k, v in base.items() if k not in ("circuit", "backend") and v != defaults.get(k)}
    suggested.update(report["fitted_parameters"])
    return {"generator": f"{GENERATOR} (digitalfly {__version__})", "fit_version": report["fit_version"],
            "report": report_id, "parent": {"name": report["circuit"], "sha256": report["circuit_sha256"]},
            "label": "fitted: settings chosen by a fit to the targets below; not measured, not learned biology and "
                     "not validated",
            "parameters": suggested, "standing": report["standing"],
            "settings": [{k: s.get(k) for k in ("kind", "part", "low", "high", "default", "fitted", "continuous",
                                                "sign", "verdict", "text")} for s in report["settings"]],
            "targets": [{k: t.get(k) for k in ("number", "label", "text", "source", "role", "drive", "manipulations",
                                               "measure", "relation", "value", "compare", "margin")}
                        for t in report["targets"]],
            "optimiser": report["optimiser"], "holdout": report["holdout"], "errors": report["errors"],
            "loss": report["loss"], "ms": report["ms"], "average_ms": report["average_ms"], "seed": report["seed"],
            "wiring_test": None if not report.get("wiring_test") else {
                k: report["wiring_test"][k] for k in ("families", "draws", "seed", "compared", "measured", "verdict")},
            "warnings": report["warnings"], "not_fitted": report["not_fitted"]}


def as_fitted(circuit: str) -> tuple[dict, list[dict]]:
    """(parameters, standing multipliers) of a fitted brain: "the brain as fitted" in one choice."""
    data = load_circuit(circuit)
    block = data.provenance.get("fit")
    if not isinstance(block, dict):
        raise ValueError(f"The {circuit} circuit is not a fitted brain, so it has no fitted settings.")
    return dict(block.get("parameters") or {}), [dict(s) for s in block.get("standing") or []]


def list_fits() -> list[dict]:
    """The fitted brains on this computer (edited copies with a fit record), with what was fitted and how well."""
    from digitalfly import edits
    out = []
    for item in edits.list_edits():
        try:
            data = load_circuit(item["name"])
        except (OSError, ValueError):
            continue
        block = data.provenance.get("fit")
        if isinstance(block, dict):
            out.append({**item, "fit": {k: block.get(k) for k in ("parameters", "standing", "settings", "errors",
                                                                  "holdout", "wiring_test", "warnings", "report")}})
    return out


def digest(report: dict) -> str:
    text = json.dumps({k: report.get(k) for k in ("circuit_sha256", "settings", "targets")}, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:12]


__all__ = ["FitRequest", "FitTarget", "FitPart", "FreeSetting", "WiringTest", "FitRefused", "plan", "run",
           "markdown", "save", "as_fitted", "list_fits", "fit_once", "Context"]
