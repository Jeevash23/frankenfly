"""Retrospective distribution forecasts from recent *leg* history, with no turn labels as inputs.

Each of the 20 preceding 100 ms support estimates contributes an equally weighted
positive and negative offset around a locked forecast. A window never spans trials.
"""
import numpy as np

from digitalfly import stride_phase
from digitalfly.foothold import DECAY, DYNAMIC, STATIC, ZERO

SUPPORT = "Instant support rotation"
RECENT = "Decayed recent support"
CENTERS = (ZERO, STATIC, DYNAMIC, RECENT)
BINS = 20
LEVELS = (50, 80, 90)


def history(x, hz, index):
    """End the most recent increment at the cutoff. Never use the padded increment at frame zero."""
    if (hz not in (20, 30, 100) or x.ndim != 1 or not np.isfinite(x).all()
            or index.ndim != 1 or not index.size or not np.issubdtype(index.dtype, np.integer)
            or index.min() < 2*hz or index.max() >= len(x)):
        raise ValueError("Require two whole seconds of past support estimates.")
    width = hz//10
    blocks = np.lib.stride_tricks.sliding_window_view(x, width).mean(1)
    return blocks[(index-width+1)[:, None]-width*np.arange(BINS)]


def offsets(support):
    if (support.ndim != 2 or support.shape[1] != BINS or not len(support)
            or not np.isfinite(support).all()):
        raise ValueError("Require 20 recent, finite support estimates per forecast.")
    right = np.sort(abs(support), axis=1)
    return np.column_stack((-right[:, ::-1], right))


def measures(samples, y):
    """CRPS of an equally weighted discrete predictive distribution, in degrees/second.

    For ordered samples the sum of absolute differences over all unordered
    pairs equals sum((2*i - n - 1)*x_i), for ranks starting at 1.
    """
    if (y.ndim != 1 or not len(y) or samples.shape != (len(y), 2*BINS)
            or not np.isfinite(samples).all() or not np.isfinite(y).all()
            or np.any(samples[:, 1:] < samples[:, :-1])):
        raise ValueError("Expected 40 finite ordered forecasts per observation.")
    n = samples.shape[1]
    spread = samples @ (2*np.arange(n)+1.-n)/(n*n)
    score = np.mean(abs(samples-y[:, None]), axis=1)-spread
    absolute = abs(samples)
    prob = (absolute >= 30.).mean(1)
    observed = abs(y) >= 30.
    result = dict(crps=float(score.mean()), magnitude=float(absolute.mean()),
                  p90=float(np.quantile(absolute, .9)), measured=float(abs(y).mean()),
                  measured_p90=float(np.quantile(abs(y), .9)), large_rate=float(prob.mean()),
                  actual_large_rate=float(observed.mean()), brier=float(np.mean((prob-observed)**2)))
    for level in LEVELS:
        k = n*(100-level)//200
        lo = .5*(samples[:, k-1]+samples[:, k])
        hi = .5*(samples[:, -k-1]+samples[:, -k])
        result[f"coverage{level}"] = float(np.mean((y >= lo) & (y <= hi)))
        result[f"width{level}"] = float(np.mean(hi-lo))
    return result


def timing(legs, delayed, shifted, center, y):
    """Keep the center and outcome fixed. Compare the current history with two mismatched histories."""
    scores = {}
    for k, spread in (("recent", legs), ("older", delayed), ("circular", shifted)):
        stats = measures(offsets(spread)+center[:, None], y)
        scores[k] = {field: stats[field] for field in ("crps", "brier", "coverage80", "width80")}
    samples = offsets(legs)
    half = .5*(samples[:, -4]+samples[:, -5])
    error = abs(y-center)
    # Stable rank groups have equal sizes even if widths have ties at zero.
    order = np.argsort(half, kind="stable")
    groups = []
    for index in np.array_split(order, 4):
        if index.size:
            groups.append(dict(windows=len(index), width=float(2*half[index].mean()),
                               mae=float(error[index].mean()),
                               coverage=float(np.mean(error[index] <= half[index]))))
    return dict(methods=scores, quartiles=groups, windows=len(y))


def timing_check(yaw, series, info, window_fn):
    """Compare the same cutoffs with four seconds of support. Do not join across trials."""
    groups = {}
    for k, y in yaw.items():
        hz = info[k]["hz"]
        i, future, _, _ = window_fn(y, hz)
        p = series[k]
        mask = i >= 4*hz
        if not mask.any():
            continue
        s = i[mask]
        legs = history(p[SUPPORT], hz, s)
        older = history(p[SUPPORT], hz, s-2*hz)
        parts = (legs, older, np.roll(legs, len(s)//2, axis=0), p[DYNAMIC][s], future[mask])
        groups.setdefault(info[k]["fly"], []).append(parts)
    units = {k: timing(*(np.concatenate(items) for items in zip(*parts))) for k, parts in groups.items()}
    def contrast(other, field):
        delta = [s["methods"]["recent"][field]-s["methods"][other][field] for s in units.values()]
        return dict(**stride_phase.estimate(delta), lower=sum(v < 0 for v in delta))
    def group(j, field):
        return stride_phase.estimate(s["quartiles"][j][field] for s in units.values() if len(s["quartiles"]) == 4)
    return dict(units=units, windows=sum(s["windows"] for s in units.values()),
                differences={k: {f: contrast(k, f) for f in ("crps", "brier", "coverage80", "width80")}
                             for k in ("older", "circular")},
                quartiles=[{f: group(j, f) for f in ("width", "mae", "coverage")} for j in range(4)],
                scope="Same dynamic center and four-second warm-up. Older uses seconds 2–4 before the cutoff. "
                      "Circular moves the entire history ensemble by half a trial and is noncausal.")


def evaluate(yaw, series, info, window_fn):
    if not yaw or yaw.keys() != series.keys() or yaw.keys() != info.keys():
        raise ValueError("Mismatched trials for the distribution check.")
    groups = {}
    for key, y in yaw.items():
        groups.setdefault(info[key]["fly"], []).append(key)
    units = {}
    for fly, trials in groups.items():
        parts, truth = [], []
        centers = {k: [] for k in CENTERS}
        for key in trials:
            hz = info[key]["hz"]
            i, future, _, _ = window_fn(yaw[key], hz)
            p = series[key]
            if any(p[name].shape != yaw[key].shape for name in (SUPPORT, ZERO, STATIC, DYNAMIC)):
                raise ValueError("Range forecasts and trials have unequal length.")
            legs = history(p[SUPPORT], hz, i)
            parts.append(legs)
            truth.append(future)
            for k in CENTERS:
                centers[k].append(DECAY*legs[:, 0] if k == RECENT else p[k][i])
        noise = offsets(np.concatenate(parts))
        y = np.concatenate(truth)
        stats = {k: measures(noise+np.concatenate(c)[:, None], y) for k, c in centers.items()}
        units[fly] = dict(windows=len(y), methods=stats)
    def items(name):
        return [u["methods"][name] for u in units.values()]
    def compare(name):
        delta = [u["crps"]-r["crps"] for u, r in zip(items(DYNAMIC), items(name))]
        return dict(**stride_phase.estimate(delta), lower=sum(v < 0 for v in delta))
    averages = {}
    for name in CENTERS:
        rows = items(name)
        a = {k: float(np.mean([r[k] for r in rows])) for k in rows[0]}
        a.update(mean_ratio=a["magnitude"]/a["measured"] if a["measured"] else None,
                 p90_ratio=a["p90"]/a["measured_p90"] if a["measured_p90"] else None)
        averages[name] = a
    return dict(units=units, averages=averages, timing=timing_check(yaw, series, info, window_fn),
                dynamic_minus={k: compare(k) for k in CENTERS if k != DYNAMIC},
                samples=2*BINS, windows=sum(u["windows"] for u in units.values()),
                scope="Exploratory distribution check. Each center has the same 40 symmetric offsets from the "
                      "last two seconds of support rotation. The center and primary point errors are unchanged.")


def markdown(check):
    lines = ["", "## Exploratory prediction ranges", "", check["scope"], "",
             "| Center | CRPS (°/s) | Mean absolute (°/s) | P90 (°/s) | 80% coverage | 80% width (°/s) | Brier |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for name, r in check["averages"].items():
        lines.append(f'| {name} | {r["crps"]:.4f} | {r["magnitude"]:.2f} | {r["p90"]:.2f} | '
                     f'{r["coverage80"]:.1%} | {r["width80"]:.1f} | {r["brier"]:.4f} |')
    lines += ["", "Lower CRPS is better for the full distribution. The Brier score concerns turns of at least "
              "30°/s in either direction. Zero here is a centered distribution with the same history. "
              "See the main table for a deterministic zero.", ""]
    comparison = check["timing"]
    if comparison["windows"]:
        lines += [comparison["scope"], ""]
        for label, contrast in comparison["differences"].items():
            data = contrast["crps"]
            lines += [f'- Recent minus {label} CRPS was {data["mean"]:+.4f}°/s. '
                      f'{data["lower"]} of {data["n"]} flies had a lower score with recent support.']
        lines.append("")
    return "\n".join(lines)
