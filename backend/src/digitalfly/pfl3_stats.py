"""Session totals, equal-fly errors and a single predefined comparison on one later day."""
from __future__ import annotations

from itertools import product

import numpy as np

from . import pfl3_archive as archive, pfl3_context as context

PRIMARY = "bilateral"
MATCH = "motion_13"
SHORT = "candidate"
ORDER = (PRIMARY, "zero", MATCH, "motion_00", "motion_20", "heading_w13", "red_0_w13", "common_0_w13",
         "left_0_w13", "right_0_w13", "stale_0_w13", "reversed_long", "bilateral_older", SHORT,
         "both_long", "bilateral_ungated", "linear_green", "optical_only", "persistence")
RULES = ("coverage", "strongest", "matched", "interval", "flies", "sensitivity", "timing")
NAMES = {"bilateral": "Bilateral forecast", "zero": "No turn", MATCH: "Matched motion and landmark",
         "motion_00": "Motion mean", "motion_20": "Motion median", "heading_w13": "Long heading history",
         "red_0_w13": "Red contrast", "common_0_w13": "Common green", "left_0_w13": "Left green",
         "right_0_w13": "Right green", "stale_0_w13": "Green 92 volumes earlier",
         "reversed_long": "Reversed correction", "bilateral_older": "One extra volume of delay",
         SHORT: "Original short baseline", "both_long": "Bilateral plus long heading",
         "bilateral_ungated": "Unscaled correction", "linear_green": "Linear green and landmark",
         "optical_only": "Red and common green", "persistence": "Recent yaw"}


def label(key):
    if key in NAMES:
        return NAMES[key]
    if "_w" in key:
        feature, index = key.rsplit("_w", 1)
        prefix = "Long heading + " if feature.startswith("goal_") else ""
        feature = feature.removeprefix("goal_")
        if feature == "heading":
            name = "Long heading"
        else:
            channel, n = feature.rsplit("_", 1)
            name = {"left": "Left", "right": "Right", "common": "Common green",
                    "red": "Red", "stale": "Older green"}[channel]
            name += " · " + (n + " volumes" if int(n) else "all past")
        return f"{prefix}{name} · {int(index) * 5}% median"
    if key.rsplit("_", 1)[0] in context.model.SWEEPS:
        channel, index = key.rsplit("_", 1)
        return f"{channel.capitalize()} · {int(index) * 5}% median"
    return key.replace("_", " ").capitalize()


def _totals(y, p):
    d = y - p
    return [float(d @ d), float(abs(d).sum())]


def evaluate(r, fit, extension):
    """All candidate and control forecasts use exactly the same target vector."""
    y = r["y"]
    sources = [k for k, v in archive.SESSIONS.items() if v in archive.EARLY and v != r["fly"]]
    if fit["source"] != sources or r["name"] in sources or fit["flies"] != sorted({archive.SESSIONS[k] for k in sources}):
        raise ValueError("A PFL3 forecast would use overlapping or incomplete training data.")
    scores, keep = {}, {}
    for key, p in context.forecast_stream(r["x"], r["history"], fit, extension):
        if key in scores or p.shape != y.shape or not np.isfinite(p).all():
            raise ValueError("Invalid prediction array.")
        scores[key] = _totals(y, p)
        if key in (PRIMARY, MATCH, SHORT):
            keep[key] = p
    if set(scores) != set(context.METHODS):
        raise ValueError("Missing PFL3 forecast.")
    bins = {}
    half = np.arange(len(y)) < len(y) // 2
    masks = {"first": half, "second": ~half, "jump": r["jump"], "steady": ~r["jump"]}
    for lo, hi in ((0, 15), (15, 40), (40, 90), (90, 180), (180, np.inf)):
        masks[f"turn_{lo}"] = (abs(y) >= lo) & (abs(y) < hi)
    for name, mask in masks.items():
        if mask.any():
            bins[name] = {"n": int(mask.sum()), "abs_y_sum": float(abs(y[mask]).sum()),
                          "abs_p_sum": float(abs(keep[PRIMARY][mask]).sum()),
                          "totals": {k: _totals(y[mask], p[mask]) for k, p in keep.items()}}
    return {"session": r["name"], "fly": r["fly"], "n": r["n"], "timing": r["timing"],
            "target_bounds": r["target_bounds"], "sums": scores, "parts": bins}


def errors(totals, n):
    v = np.asarray(totals, dtype=float)
    if (n < 1 or v.shape[-1] != 2 or not np.isfinite(v).all() or (v < 0).any()
            or np.any(v[..., 1] ** 2 > n * v[..., 0] + 1.e-7 * np.maximum(n * v[..., 0], 1))):
        raise ValueError("Invalid squared and absolute errors.")
    return np.stack((np.sqrt(v[..., 0] / n), v[..., 1] / n), axis=-1)


def table(records, ids):
    """Compute errors within each session before averaging sessions and then flies."""
    rows = []
    for r in records:
        if set(r["sums"]) != set(context.METHODS) or not isinstance(r["n"], int) or r["n"] < 1:
            raise ValueError("Missing steering control or sample count.")
        rows.append(errors([r["sums"][k] for k in context.METHODS], r["n"]))
    return np.stack([np.mean([x for x, r in zip(rows, records, strict=True) if r["fly"] == i], 0) for i in ids])


def _interval(values):
    return np.quantile(values, [.025, .975], axis=0).T.tolist()


def compare(values, candidate, matched, controls):
    """All 3,125 ordered fly resamples and 32 signs. Re-select the best control for each draw."""
    n = len(values)
    if n != 5 or values.ndim != 3 or values.shape[2] != 2:
        raise ValueError("Comparison needs five complete flies and both errors.")
    scores = values.mean(0)
    index = np.asarray(controls)
    best = index[np.argmin(scores[index], 0)]
    delta = values[:, matched] - values[:, candidate]
    # A matrix of fly counts avoids a large resample-by-session-by-control tensor.
    draws = np.array(list(product(range(n), repeat=n)))
    weights = np.column_stack([(draws == i).sum(1) for i in range(n)]) / n
    projected = (weights @ values.reshape(n, -1)).reshape(len(draws), values.shape[1], 2)
    gap = projected[:, index, :].min(1) - projected[:, candidate]
    diffs = scores[best, np.arange(2)] - scores[candidate]
    signs = np.array(list(product((-1, 1), repeat=n)))
    sign_means = signs @ delta / n
    probability = np.mean(sign_means >= delta.mean(0) - 1.e-12, 0)
    return {"best_indices": best.tolist(), "gain": diffs.tolist(), "joint": float(diffs.min()),
            "gain_interval": _interval(gap), "joint_interval": _interval(gap.min(1)),
            "matched_gain": delta.mean(0).tolist(), "matched_interval": _interval(weights @ delta),
            "positive": (delta > 0).sum(0).tolist(), "both": int((delta > 0).all(1).sum()),
            "sign_p": probability.tolist(),
            "leave_one_out_min": np.min((delta.sum(0) - delta) / (n - 1), 0).tolist()}


def _slices(records, ids):
    result = {}
    for key in sorted({k for r in records for k in r["parts"]}):
        if any(key not in r["parts"] for r in records):
            continue
        rows = [r["parts"][key] for r in records]

        def avg(xs):
            return np.mean([np.mean([x for x, r in zip(xs, records, strict=True) if r["fly"] == i], 0)
                            for i in ids], 0)

        s = {k: avg([errors(p["totals"][k], p["n"]) for p in rows]) for k in (PRIMARY, MATCH, SHORT)}
        result[key] = {"n": sum(p["n"] for p in rows), "errors": {k: v.tolist() for k, v in s.items()},
                       "abs_y": float(avg([p["abs_y_sum"] / p["n"] for p in rows])),
                       "abs_p": float(avg([p["abs_p_sum"] / p["n"] for p in rows])),
                       "matched_gain": (s[MATCH] - s[PRIMARY]).tolist()}
    return result


def summarize(records, development=False):
    ids = archive.EARLY if development else archive.RESERVED
    expected = [(k, f) for k, f in archive.SESSIONS.items() if f in ids]
    if [(r["session"], r["fly"]) for r in records] != expected:
        raise ValueError("Unexpected PFL3 sessions or fly pairing.")
    used = [r for r in records if "excluded" not in r]
    out = {"command": "pfl3-steering", "phase": "development" if development else "confirmation",
           "status": "exploratory" if development else "inconclusive", "sessions": len(used),
           "n": len({r["fly"] for r in used}), "windows": sum(r["n"] for r in used),
           "controls": len(context.CONTROLS), "rows": [], "checks": {}, "excluded": {
               r["session"]: r["excluded"] for r in records if "excluded" in r}}
    if len(used) != len(records):
        return out
    full = table(used, ids)
    keys = context.METHODS
    idx = {k: i for i, k in enumerate(keys)}
    comp = compare(full, idx[PRIMARY], idx[MATCH], [idx[k] for k in context.CONTROLS])
    best = [keys[i] for i in comp.pop("best_indices")]
    mean = full.mean(0)
    keep = list(dict.fromkeys([*ORDER, *best]))
    rows = [{"fly": i, "method": k, "label": label(k), "rmse": float(row[idx[k], 0]),
             "mae": float(row[idx[k], 1]), "windows": sum(r["n"] for r in used if r["fly"] == i)}
            for i, row in zip(ids, full, strict=True) for k in keep]
    slices = _slices(used, ids)
    out.update(comp, best=best, rows=rows, means={k: mean[idx[k]].tolist() for k in keep}, parts=slices)
    timing = all(all(mean[idx[k]] > mean[idx[PRIMARY]]) for k in ("stale_0_w13", "reversed_long"))
    checks = {
        "coverage": len(used) == 9 and len(ids) == 5,
        "strongest": comp["joint"] > 0,
        "matched": comp["matched_gain"][0] >= .10 and comp["matched_gain"][1] >= .05,
        "interval": all(ci[0] > 0 for ci in comp["matched_interval"]),
        "flies": comp["both"] >= 4,
        "sensitivity": min(comp["leave_one_out_min"]) > 0,
        "timing": timing and all(part in slices and min(slices[part]["matched_gain"]) > 0
                                 for part in ("first", "second", "steady")),
    }
    if not development:
        out.update(status="passed" if all(checks.values()) else "failed", checks=checks)
    return out


def markdown(r):
    lines = ["# Can bilateral PFL3 activity improve a 150 ms turn forecast?", "",
             "July 1 development folds." if r["phase"] == "development" else "July 3, one locked recording date.",
             "", f"**{r['status'].capitalize()}** · {r['n']} flies · {r['sessions']} sessions · {r['windows']:,} windows",
             "", "All errors are degrees per second. Each fly counts equally after averaging its sessions. "
             "The same forecast must beat the lowest RMSE and the lowest MAE among the controls.", ""]
    if r["excluded"]:
        lines.extend(["Coverage was incomplete. No joint decision.", "",
                      *(f"- {k} · {v}" for k, v in r["excluded"].items())])
        return "\n".join(lines) + "\n"
    lines.extend([f"Best of {r['controls']:,} controls, selected separately for each error. "
                  f"RMSE gain {r['gain'][0]:+.4f}, MAE gain {r['gain'][1]:+.4f}. "
                  f"Against matched motion the gains were {r['matched_gain'][0]:+.4f} and {r['matched_gain'][1]:+.4f}.",
                  "", "| Input | RMSE | MAE |", "| --- | ---: | ---: |"])
    for k in dict.fromkeys([*ORDER, *r["best"]]):
        rmse, mae = r["means"][k]
        lines.append(f"| {label(k)} | {rmse:.4f} | {mae:.4f} |")
    lines.extend(["", f"Best RMSE control · {label(r['best'][0])}",
                  f"\nBest MAE control · {label(r['best'][1])}", "",
                  f"{r['both']} of 5 flies improved on both errors against matched motion. "
                  "Intervals resample flies. Overlapping windows are repeated measurements."])
    if r["checks"]:
        lines.extend(["", f"{sum(r['checks'].values())} of {len(r['checks'])} checks passed.",
                      *(f"- {k.capitalize()} · {'passed' if v else 'failed'}" for k, v in r["checks"].items())])
    lines.extend(["", "This tests prediction from processed recordings on a treadmill. "
                  "It cannot establish causality, connectome specificity or independent laboratory replication.", ""])
    return "\n".join(lines)
