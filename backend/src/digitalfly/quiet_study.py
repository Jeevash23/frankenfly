"""Post hoc conditional forecast widths in ascending and descending recordings."""
from collections import defaultdict
import json

import numpy as np

from digitalfly import quiet_data as data, steering, synchronized, turn_range
from digitalfly.native_study import paired

BASE = "Motion alone"
ALWAYS = "Every cutoff"
GATE = "Quiet only"
DELAY = "Quiet 1 s old"
INVERSE = "Quiet inverse"
LEVELS = ("all", "quiet", "moving", "common")
METRICS = ("crps", "brier", "coverage80", "width80", "predicted", "observed")
LOSSES = METRICS[:2]


def losses(center, offsets, scale, y):
    """One score for each cutoff. Mean within fly or trial only after subsetting."""
    if (not len(y) or center.shape != y.shape or scale.shape != y.shape
            or offsets.shape != (len(y), 40) or np.any(np.diff(offsets, axis=1) < 0.)
            or not all(np.isfinite(v).all() for v in (center, offsets, scale, y)) or np.any(scale <= 0.)):
        raise ValueError("Invalid conditional forecast.")
    draws = center[:, None]+offsets*scale[:, None]
    lo, hi = draws[:, 3:5].mean(1), draws[:, 35:37].mean(1)
    probability = np.mean(abs(draws) >= 30., 1)
    event = abs(y) >= 30.
    crps = np.mean(abs(draws-y[:, None]), 1)-(draws @ np.arange(-39., 40., 2.))/1600.
    return np.column_stack([crps, (probability-event)**2, (y >= lo) & (y <= hi), hi-lo, probability, event])


def score_trial(inputs, y):
    history = inputs["history"]
    center = inputs["center"]
    quiet = abs(history[:, 0]) < 10.
    motion = inputs["motion"]
    raw = inputs["gain"]
    offsets = turn_range.offsets(history)
    base = losses(center, offsets, motion, y)
    neural = losses(center, offsets, motion*raw, y)
    rules = {BASE: base, ALWAYS: neural, GATE: np.where(quiet[:, None], neural, base)}
    for key, gain in ((DELAY, inputs["old"]), (INVERSE, 1./raw)):
        rules[key] = losses(center, offsets, motion*np.where(quiet, gain, 1.), y)
    out = {}
    for band, mask in zip(LEVELS, (np.ones(len(y), bool), quiet, ~quiet, inputs["valid"])):
        methods = (GATE, DELAY, INVERSE) if band == "common" else (BASE, ALWAYS, GATE)
        out[band] = dict(windows=int(mask.sum()),
                         scores={k: rules[k][mask].sum(0) for k in methods})
    return out


def combine(records, pool):
    """Pool sums in Chen. Average session means within Aymanns, never silently drop a condition."""
    out = {}
    for band in LEVELS:
        valid = [r[band] for r in records if r[band]["windows"]]
        if not valid or (not pool and len(valid) != len(records)):
            raise ValueError("Cannot give equal weight to an empty condition.")
        counts = np.array([v["windows"] for v in valid])
        weights = counts if pool else None
        scores = {}
        for k in valid[0]["scores"]:
            values = np.stack([v["scores"][k] for v in valid])/counts[:, None]
            scores[k] = dict(zip(METRICS, np.average(values, axis=0, weights=weights).tolist()))
        out[band] = dict(windows=int(counts.sum()), scores=scores)
    return out


def results(flies):
    """Three planned signs in each group. Other controls are descriptive."""
    records = list(flies.values())
    means, contrasts = {}, {}
    for band in LEVELS:
        units = [r[band] for r in records]
        methods = units[0]["scores"]
        table = {name: {k: float(np.mean([v["scores"][name][k] for v in units])) for k in METRICS}
                 for name in methods}
        means[band] = dict(windows=sum(u["windows"] for u in units), scores=table)
        method = GATE if band in ("all", "common") else ALWAYS
        refs = (DELAY, INVERSE) if band == "common" else (BASE,)
        contrasts[band] = paired(units, "scores", method, refs, LOSSES)
    def change(r, band):
        table = r[band]["scores"]
        return table[ALWAYS]["crps"]-table[BASE]["crps"]
    interaction = np.array([change(v, "quiet")-change(v, "moving") for v in records])
    extra = paired([{"scores": {"interaction": {"crps": x}, BASE: {"crps": 0.}}} for x in interaction],
                   "scores", "interaction", (BASE,), ("crps",))[BASE]["crps"]
    family = [contrasts["quiet"][BASE][k] for k in LOSSES]+[extra]
    running = 0.
    for j, item in enumerate(sorted(family, key=lambda a: a["sign_p"])):
        running = max(running, min(1., item["sign_p"]*(3-j)))
        item["sign_p_holm"] = running
    return dict(flies=flies, averages=means, contrasts=contrasts, interaction=extra,
                quiet_both=contrasts["quiet"][BASE]["lower_both"],
                overall_both=contrasts["all"][BASE]["lower_both"],
                all_adjusted=all(c["sign_p_holm"] < .05 for c in family))


def score(stream, locked):
    by_fly, records, rows = defaultdict(list), {}, []
    for group, fly, name, meta, choices, y in stream:
        if (name in records or not len(y) or not np.isfinite(y).all() or group not in (data.CHEN, data.NATIVE)
                or (group == data.CHEN and locked["records"].get(name) != meta)):
            raise ValueError(f"Unexpected trial, clock or neural series for {name}.")
        guards = tuple(map(str, data.GUARDS)) if group == data.CHEN else ("completed",)
        if set(guards) != set(choices):
            raise ValueError("Missing timing comparison.")
        checks = {}
        for guard in guards:
            inputs = choices[guard]
            checks[guard] = {k: synchronized.fingerprint(np.round(v, 9)) for k, v in inputs.items() if k != "valid"}
            values = score_trial(inputs, y)
            by_fly[group, guard, fly].append(values)
        records[name] = dict(group=group, fly=fly, **meta, windows=len(y), hashes=checks,
                             target=synchronized.fingerprint(y))
    if ({k for k, v in records.items() if v["group"] == data.CHEN} != set(locked["records"])
            or len(records) != len(locked["records"])+15):
        raise ValueError("Incomplete calcium group.")
    tables = defaultdict(dict)
    for (group, guard, fly), samples in by_fly.items():
        if group == data.NATIVE and len(samples) != 3:
            raise ValueError("Native session count mismatch.")
        item = combine(samples, group == data.CHEN)
        tables[group, guard][fly] = item
        for band, units in item.items():
            for k, numbers in units["scores"].items():
                rows.append(dict(study=group, guard=guard, source=fly, condition=band, method=k,
                                 windows=units["windows"], **numbers))
    groups, averages = {}, {}
    for (group, guard), flies in tables.items():
        if len(flies) != (26 if group == data.CHEN else 5):
            raise ValueError("Incomplete fly identities.")
        groups.setdefault(group, {})[guard] = results(flies)
        if guard in ("3", "completed"):
            for method in (BASE, GATE):
                averages[group+" "+method] = groups[group][guard]["averages"]["all"]["scores"][method]
    return dict(cohort="quiet-test", unit="fly", primary=GATE, primary_guards={data.CHEN: "3", data.NATIVE: "completed"},
                groups=groups, rows=rows, records=records, averages=averages,
                spread_lower=groups[data.CHEN]["3"]["quiet_both"])


def replay(folder):
    locked = json.loads(data.LOCK.read_text())
    original = dict(plan=steering.digest(data.PLAN), native=steering.digest(data.native.LOCK),
                    contact=steering.digest(data.contact.lock_path(False)))
    if locked != dict(**original, records=locked["records"]):
        raise ValueError("Changed cross-study protocol or forecast locks.")
    return dict(**score(data.datasets(folder), locked), protocol_sha256=original["plan"],
                lock_sha256=steering.digest(data.LOCK), original_locks=original, graph_sha256=data.foothold.cord.SHA,
                source="Chen et al. (10.7910/DVN/MR7CH8) and Aymanns et al. (10.7910/DVN/QQMNQK), CC0.",
                assumptions="Conditional distribution analysis on previously scored flies. The Chen grid is interpolated "
                            "offline. The main guard is 100 ms on that grid. Completed native scans are used separately. "
                            "Quiet refers to low absolute support rotation over 100 ms. This is an inferred state.")


def markdown(result):
    lines = ["# Does calcium help after quiet foot motion?", "", result["source"], "", result["assumptions"], "",
             "Negative differences favor the neural width change. CRPS is in °/s. Brier scores concern absolute yaw "
             "at least 30°/s. All comparisons keep the original signed turn forecast.", "",
             "| Study | Input | Flies | Quiet CRPS change | Quiet Brier change | Moving CRPS change | "
             "Quiet-only rule, all CRPS | Quiet-only rule, all Brier |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for name, guards in result["groups"].items():
        for guard, r in guards.items():
            label = "native" if guard == "completed" else f"{int(guard)*100//3} ms guard"
            comp = r["contrasts"]
            def pair(band, key):
                return f'{comp[band][BASE][key]["change"]:+.6f}'
            lines.append(f'| {name} | {label} | {len(r["flies"])} | {pair("quiet", "crps")} | '
                         f'{pair("quiet", "brier")} | {pair("moving", "crps")} | '
                         f'{pair("all", "crps")} | {pair("all", "brier")} |')
    for name, guard in result["primary_guards"].items():
        r = result["groups"][name][guard]
        lines.extend(["", f"## {name}", ""])
        checks = r["contrasts"]["quiet"][BASE]
        for label, item in (("Quiet CRPS", checks["crps"]), ("Quiet Brier", checks["brier"]),
                            ("Quiet minus moving CRPS change", r["interaction"])):
            lo, hi = item["interval"]
            lines.append(f'- {label} {item["change"]:+.6f} [{lo:+.6f}, {hi:+.6f}], '
                         f'{item["wins"]}/{item["n"]} lower, adjusted p = {item["sign_p_holm"]:.4g}.')
        lines += [""]
        for ref, comp in r["contrasts"]["common"].items():
            lines.append(f'- Quiet-only rule minus {ref} on common cutoffs yielded CRPS '
                         f'{comp["crps"]["change"]:+.6f} and Brier {comp["brier"]["change"]:+.6f}.')
    verdict = "met" if result["spread_lower"] else "missed"
    lines += ["", f"The 100 ms guard in Chen {verdict} the criterion of reducing both quiet-period losses.",
              "", "These are separate optical and motor preparations. The 100 ms Chen guard is the main "
              "transfer test. Alternative guards and Aymanns results do not determine that result.", ""]
    return "\n".join(lines)
