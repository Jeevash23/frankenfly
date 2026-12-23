"""Paired voltage contrasts and fixed point forecasts. No side assignment or fitted parameters."""
import json

import numpy as np
from scipy.stats import binomtest

from digitalfly import contact_checks, steering, voltage as v, voltage_data as data
from digitalfly.stride_phase import estimate
from digitalfly.stride_study import describe
from digitalfly.voltage_data import FLY, FORWARD, TIME, VM, YAW

REQUIRED = 20
CHECKS = ("voltage", "tight", "events3", "events6", "events9")
METRICS = ("rmse", "mae")


def ordered(prepared, key):
    """Within a distance-matched pair, place the member with the higher rise first."""
    channel = "voltage" if key == "tight" else key
    diff = prepared["rises"][channel]
    keep = abs(diff) >= 1. if channel == "voltage" else diff != 0.
    if key == "tight":
        keep &= prepared["distances"] <= 1.
    pairs = prepared["pairs"][keep].copy()
    swap = diff[keep] > 0
    pairs[swap] = pairs[swap, ::-1]
    return pairs, abs(diff[keep]), prepared["distances"][keep]


def contrasts(table, pairs):
    """High rise minus low rise, before the cutoff and 100–200 ms after it."""
    if (pairs.ndim != 2 or pairs.shape[1] != 2 or not len(pairs) or pairs.min() < 0 or pairs.max()+2 >= len(table)
            or np.unique(pairs).size != pairs.size or np.any(table[pairs, data.RUN] != table[pairs+2, data.RUN])
            or np.any(table[pairs[:, 0], data.RUN] != table[pairs[:, 1], data.RUN])):
        raise ValueError("Crossed, repeated or invalid voltage pairs.")
    def paired(col, absolute=False):
        def diff(i):
            x = table[i, col]
            x = abs(x) if absolute else x
            return x[:, 0]-x[:, 1]
        pre, future = diff(pairs), diff(pairs+2)
        return dict(pre=float(pre.mean()), future=float(future.mean()), change=float((future-pre).mean()))
    return dict(forward=paired(FORWARD), absolute=paired(YAW, True), signed=paired(YAW))


def sign_test(values, sign):
    array = np.array(values)*sign
    n, yes = int((array != 0).sum()), int((array > 0).sum())
    return dict(**estimate(values), predicted=yes, non_ties=n,
                sign_p=float(binomtest(yes, n, alternative="greater").pvalue) if n else 1.)


def matched(table, prepared, key, sign):
    pairs, rise, distances = ordered(prepared, key)
    records = {}
    for identity in np.unique(table[:, FLY]):
        take = table[pairs[:, 0], FLY] == identity
        selected = pairs[take]
        row = dict(pairs=len(selected), eligible=len(selected) >= REQUIRED)
        records[str(int(identity))] = row
        if not row["eligible"]:
            continue
        row.update(**contrasts(table, selected), rise=float(rise[take].mean()), distance=float(distances[take].mean()))
        odd = (table[selected[:, 0], TIME]//600) % 2 == 1
        if min(odd.sum(), (~odd).sum()) >= 10:
            even, other = (contrasts(table, selected[mask])["signed"]["change"] for mask in (~odd, odd))
            row["minute_check"] = dict(even=even, odd=other, product=even*other)
    units = [u for u in records.values() if u["eligible"]]
    stats = {measure: {field: estimate(u[measure][field] for u in units) for field in ("pre", "future", "change")}
             for measure in ("forward", "absolute", "signed")}
    test = sign_test([u["forward"]["change"] for u in units], sign)
    stability = sign_test([u["minute_check"]["product"] for u in units if "minute_check" in u], 1)
    return dict(records=records, ids=len(units), pairs=sum(u["pairs"] for u in units),
                available=len(records), contrasts=stats, forward=test, stable=stability,
                abs_yaw=sign_test([u["absolute"]["change"] for u in units], 1),
                passed=bool(units and sign*test["mean"] > 0 and test["sign_p"] < .05))


def point_test(table, prepared, identities, column, methods):
    index, forecasts = prepared["index"], prepared["point"]
    if not identities or (index+2 >= len(table)).any() or not np.all(table[index, data.RUN] == table[index+2, data.RUN]):
        raise ValueError("No eligible IDs or interrupted forecast clock.")
    records = {}
    for key in identities:
        take = table[index, FLY] == int(key)
        t = index[take]
        if not len(t):
            raise ValueError("No point forecasts for an eligible ID.")
        y = table[t+2, column]
        metrics = {}
        for name in methods:
            x = forecasts[name][take]
            metrics[name] = dict(**contact_checks.errors(x, y), magnitude=float(abs(x).mean()),
                                 p90=float(np.quantile(abs(x), .9)), measured=float(abs(y).mean()),
                                 measured_p90=float(np.quantile(abs(y), .9)))
        records[key] = dict(windows=len(t), metrics=metrics)
    averages = {k: contact_checks.means([u["metrics"][k] for u in records.values()]) for k in methods}
    changes = {}
    for ref in (methods[0], methods[1], methods[3]):
        delta = np.array([[r["metrics"][methods[2]][k]-r["metrics"][ref][k] for k in METRICS] for r in records.values()])
        changes[ref] = {k: estimate(col) for k, col in zip(METRICS, delta.T)}
        changes[ref]["wins"] = int((delta < 0).all(1).sum())
    primary = averages[methods[2]]
    ratios = {k: primary[k]/primary[obs] if primary[obs] > 0 else None
              for k, obs in (("magnitude", "measured"), ("p90", "measured_p90"))}
    return dict(records=records, averages=averages, differences=changes, ratios=ratios,
                windows=sum(u["windows"] for u in records.values()),
                lower_all=all(changes[ref][k]["mean"] < 0 for ref in methods[:2] for k in METRICS),
                size=all(x is not None and .8 <= x <= 1.25 for x in ratios.values()))


def group_scores(group, table, prepared, stats):
    tests = {k: matched(table, prepared, k, v.SIGNS[group]) for k in CHECKS}
    ids = [k for k, u in tests["voltage"]["records"].items() if u["eligible"]]
    diagnostics = {}
    for key in tests["voltage"]["records"]:
        part = table[table[:, FLY] == int(key)]
        diagnostics[key] = dict(bins=len(part), median_mv=float(np.median(part[:, VM])),
                                rates={str(level): float(part[:, c].mean())
                                       for level, c in zip(data.LEVELS, (data.LOW, data.MIDDLE, data.HIGH))})
    forward = point_test(table, prepared, ids, FORWARD, v.FORWARD_NAMES)
    yaw = point_test(table, prepared, ids, YAW, v.YAW_NAMES)
    return dict(stats=stats, diagnostics=diagnostics, matched=tests, forward=forward, yaw=yaw)


def score(stream):
    groups, rows, averages = {}, [], {}
    for group, table, prepared, stats in stream:
        if group in groups or group not in data.GROUPS:
            raise ValueError("Repeated or unknown voltage group.")
        g = groups[group] = group_scores(group, table, prepared, stats)
        for key, record in g["matched"]["voltage"]["records"].items():
            row = dict(source=f"{group}-{key}", population=group, eligible=record["eligible"], pairs=record["pairs"])
            for kind in ("forward", "absolute", "signed"):
                for phase in ("pre", "future", "change"):
                    row[kind+"_"+phase] = record.get(kind, {}).get(phase)
            row.update({f"rate_{k}mv": x for k, x in g["diagnostics"][key]["rates"].items()})
            for section in ("forward", "yaw"):
                r = g[section]["records"].get(key)
                for model in g[section]["averages"]:
                    for field in METRICS:
                        row[model+" "+field] = r["metrics"][model][field] if r else None
            rows.append(row)
        for kind in ("forward", "yaw"):
            averages.update({f"{group} {k}": dict(val, units="mm/s" if kind == "forward" else "°/s")
                             for k, val in g[kind]["averages"].items()})
    if set(groups) != set(data.GROUPS):
        raise ValueError("Both walking cell populations are required.")
    return dict(cohort="voltage-test", primary="Matched forward change", unit="FlyID", groups=groups,
                rows=rows, averages=averages, supported=all(g["matched"]["voltage"]["passed"] for g in groups.values()),
                forward_lower=all(g["forward"]["lower_all"] for g in groups.values()),
                lower_all=all(g["yaw"]["lower_all"] for g in groups.values()),
                scale_passed=all(g["yaw"]["size"] for g in groups.values()))


def replay(folder):
    result = score(v.verified(folder))
    locked = json.loads(data.LOCK.read_text())
    return dict(**result, protocol_sha256=locked["plan"], lock_sha256=steering.digest(data.LOCK),
                manifest_sha256=locked["manifest"], input_sha256=locked["inputs"],
                source="Liessem et al. (2026), doi:10.6084/m9.figshare.29625239.v1, CC BY 4.0. Walking recordings.",
                assumptions="The CSV has FlyID but no cell side, timestamps or trial markers. "
                            "20 kHz and movement conversions follow the authors’ scripts. "
                            "An event count is a threshold-dependent proxy. There are no manual spike labels.")



def markdown(result):
    lines = ["# Voltage and movement 150 ms ahead", "", result["source"], "", result["assumptions"], "",
             "Contrasts compare higher minus lower voltage rises after matching on recent movement. "
             "A positive forward change was predicted for DopaMeander and a negative one for MDN. "
             "Each eligible ID contributes one mean. Intervals resample IDs.", "",
             "| Population | IDs | Pairs | Forward change (mm/s) | One-sided p | Absolute yaw change (°/s) |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for name, g in result["groups"].items():
        main = g["matched"]["voltage"]
        lines.append(f'| {name} | {main["ids"]}/{main["available"]} | {main["pairs"]} | '
                     f'{describe(main["forward"])} | {main["forward"]["sign_p"]:.5g} | {describe(main["abs_yaw"])} |')
    lines.extend(["", "## Separate point forecasts", "",
                  "The fixed voltage rules adjust the last forward speed or the strength of a decaying turn. "
                  "No cell-side label or fitted coefficient was used.", "",
                  "| Group and forecast | Unit | RMSE | MAE | Mean absolute prediction | Mean absolute observation |",
                  "| --- | --- | ---: | ---: | ---: | ---: |"])
    for label, q in result["averages"].items():
        lines.append(f'| {label} | {q["units"]} | {q["rmse"]:.4f} | {q["mae"]:.4f} | '
                     f'{q["magnitude"]:.4f} | {q["measured"]:.4f} |')
    lines.extend(["", "## Criteria across both populations", ""])
    for key, label in (("supported", "Opposing matched forward changes"), ("forward_lower", "Forward errors"),
                       ("lower_all", "Turning errors"), ("scale_passed", "Turning magnitude")):
        outcome = "met" if result[key] else "missed"
        lines.append(f"- {label} criterion {outcome}.")
    return "\n".join(lines+["", "The JSON includes earlier signals, event thresholds, matching quality and "
                                 "individual estimates. Associations do not establish a causal command.", ""])
