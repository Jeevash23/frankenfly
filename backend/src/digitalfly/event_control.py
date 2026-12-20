"""Matched natural walking intervals in the existing, archived HS activation files."""
import json
import zipfile

import numpy as np

from digitalfly import correction as c, phase, steering, stride

PLAN = c.PLAN.with_name("OFFSET-PLAN.md")
LOCK = c.LOCK.with_name("OFFSET-MATCHES.json")
RULES = ("main", "previous", "crossing", "near")
FIELDS = ("speed500", "speed100", "age")
TOLERANCES = np.array([1., 2., 1.])


def covariates(speed, state, previous):
    """Compute the two speed means ending before the event and current state age in frames."""
    c.aligned(speed, state)
    if len(speed) < 101 or not np.isin(state, [0, 1]).all():
        raise ValueError("Expected a complete binary foreleg state.")
    changes = np.r_[True, state[1:] != state[:-1]]
    t = np.arange(len(state))
    age = np.minimum(1+t-np.maximum.accumulate(t*changes), 10)
    def trailing(n):
        out = np.zeros(len(t))
        out[n:] = np.lib.stride_tricks.sliding_window_view(speed[:-1], n).mean(1)
        return out
    index = np.maximum(0, t-int(previous))
    return np.column_stack((trailing(50), trailing(10), age[index])), state[index]


def match(markers, state, speed, rule):
    """Require a unique comparison in the preceding inter-event interval, without seeing yaw."""
    if rule not in RULES:
        raise ValueError("Unknown matching rule.")
    events = c.pulses(markers, state, speed)
    crossings = np.flatnonzero((markers[:-1] <= .5) & (markers[1:] > .5))+1
    if np.any(np.diff(crossings) < 600):
        raise ValueError("Overlapping event cycles.")
    valid = events["crossing" if rule == "crossing" else "select"]
    t = events["times"][valid]
    features, stance = covariates(speed, state, rule == "previous")
    free = np.zeros(len(state), dtype=bool)
    free[50:-50] = np.lib.stride_tricks.sliding_window_view(markers <= .5, 101).all(1)
    offsets = np.arange(100, 1+(250 if rule == "near" else 450))
    control = np.full(len(t), -1, dtype=int)
    for j, onset in enumerate(t):
        candidates = onset-offsets[offsets <= onset-50]
        same = (free[candidates] & (stance[candidates] == stance[onset]) & (features[candidates, 0] > 5.))
        pool = candidates[same]
        difference = abs(features[pool]-features[onset])/TOLERANCES
        accept = (difference <= 1.).all(1)
        if accept.any():
            distances = (difference[accept]**2).sum(1)
            control[j] = pool[accept][distances.argmin()]
    matched = control >= 0
    test, ref = t[matched], control[matched]
    if len(ref) > 1 and np.min(np.diff(ref)) <= 100:
        raise ValueError("Reused or overlapping comparison intervals.")
    return dict(eligible=t, event=test, reference=ref, stance=stance[test], exposed=features[test],
                comparison=features[ref])


def freeze(archive):
    inputs, info = {}, {}
    with zipfile.ZipFile(archive) as z:
        for i, member in enumerate(stride.members(z, c.PULSES, c.COUNTS[c.PULSES]), 1):
            with stride.cell(z, member) as data:
                arrays = [stride.channel(data, name) for name in ("OptStimEvents", "StSwVec", "Vf")]
            for rule in RULES:
                key = f"{rule}-{i:02}"
                row = match(*arrays, rule)
                inputs[key] = row
                info[key] = dict(member=member, frames=len(arrays[0]), eligible=len(row["eligible"]),
                                 matches=len(row["event"]), stance=int(row["stance"].sum()))
    return inputs, dict(plan=steering.digest(PLAN), source=steering.digest(archive),
                        records=info, hashes=phase.hashes(inputs))


def targets(archive, inputs, meta):
    if (meta != json.loads(LOCK.read_text()) or steering.digest(PLAN) != meta["plan"]
            or steering.digest(archive) != meta["source"] or phase.hashes(inputs) != meta["hashes"]
            or any(row[field].shape != (meta["records"][k]["matches"], 3)
                   for k, row in inputs.items() for field in ("exposed", "comparison"))):
        raise ValueError("Changed HS matched controls. Refusing to read angular velocity.")
    outcomes = {}
    with zipfile.ZipFile(archive) as z:
        for i, member in enumerate(stride.members(z, c.PULSES, c.COUNTS[c.PULSES]), 1):
            with stride.cell(z, member) as data:
                yaw = stride.channel(data, "VaNS")
            for rule in RULES:
                key = f"{rule}-{i:02}"
                row = inputs[key]
                if len(yaw) != meta["records"][key]["frames"]:
                    raise ValueError("Inconsistent yaw clock.")
                outcomes[key] = {field: c.outcomes(yaw, {"times": row[field]}, c.PULSES)["right"]
                                 for field in ("event", "reference")}
    return outcomes
