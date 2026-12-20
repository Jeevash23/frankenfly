"""Measured yaw and an optical reference in Howard et al. 2019. See SEROTONIN-PLAN.md."""
from collections import defaultdict

import numpy as np

from digitalfly import native_study, serotonin_data as data, serotonin_response as model
from digitalfly import social_study, steering, synchronized, turn_range
from digitalfly.serotonin_response import DYNAMIC, GREEN, GUARD, LATER, MOTION, PRIMARY, REFERENCES, STATIC, ZERO

LOSSES = ("crps", "brier")
ERRORS = ("rmse", "mae")
SCENARIOS = (PRIMARY, GUARD, LATER)


def metrics(series, y):
    """Groups are defined from guarded history alone. A missing quiet condition has no score."""
    if (not y.size or y.ndim != 1 or series["history"].shape != (len(y), 20) or not np.isfinite(y).all()
            or any(series[k].shape != y.shape or not np.isfinite(series[k]).all()
                   for k in (*model.POINTS, *model.SCALES))):
        raise ValueError("Unexpected response, scale or point dimensions.")
    point = {k: social_study.scores(series[k], y) for k in model.POINTS}
    offsets = turn_range.offsets(series["history"])
    quiet = abs(series["history"][:, 0]) < 10.
    spreads, subset = {}, {}
    for k in model.SCALES:
        draws = series[STATIC][:, None]+series[k][:, None]*offsets
        spreads[k] = turn_range.measures(draws, y)
        if quiet.any():
            subset[k] = turn_range.measures(draws[quiet], y[quiet])
    return dict(windows=len(y), quiet_windows=int(quiet.sum()), point=point, ranges=spreads, quiet=subset)


def mean(units):
    if not units:
        raise ValueError("No scoring units.")
    def average(field):
        records = [u[field] for u in units if u[field]]
        if not records:
            return {}
        return {k: {name: float(np.mean([row[k][name] for row in records])) for name in records[0][k]}
                for k in records[0]}
    return dict(windows=sum(v["windows"] for v in units), quiet_windows=sum(v["quiet_windows"] for v in units),
                quiet_units=sum(bool(v["quiet"]) for v in units), units=len(units),
                point=average("point"), ranges=average("ranges"), quiet=average("quiet"))


def pooled(items):
    keys = (*model.POINTS, *model.SCALES, "history")
    inputs = {k: np.concatenate([s[k] for s, _ in items]) for k in keys}
    return metrics(inputs, np.concatenate([y for _, y in items]))


def group(parts):
    flies = {fly: pooled(samples) for fly, samples in parts.items()}
    if set(flies) != set(data.COUNTS):
        raise ValueError("A complete set of date and fly identifiers is required.")
    units = list(flies.values())
    averages = mean(units)
    days = sorted({k.split("-")[0] for k in flies})
    dates = {d: mean([v for k, v in flies.items() if k.startswith(d+"-")]) for d in days}
    by_date = mean(list(dates.values()))
    effects = native_study.paired(units, "ranges", GREEN, REFERENCES, LOSSES, adjust=True)
    points = native_study.paired(units, "point", DYNAMIC, (ZERO, STATIC, model.SIMPLE), ERRORS)
    ratios = social_study.scale(averages["point"][DYNAMIC])
    return dict(flies=flies, dates=dates, date_average=by_date, averages=averages, comparisons=effects,
                point_comparisons=points, spread_lower=all(r["lower_both"] for r in effects.values()),
                date_lower=native_study.lower(by_date["ranges"], GREEN, REFERENCES, LOSSES),
                lower_all=native_study.lower(averages["point"], DYNAMIC, (ZERO, STATIC), ERRORS), scale=ratios)


def score(stream):
    records, targets, rows = {}, {}, []
    samples = {name: defaultdict(list) for name in SCENARIOS}
    for name, meta, issued, values, _ in stream:
        if name in records or meta["fly"] not in data.COUNTS or name != meta["fly"]+"-"+meta["trial"]:
            raise ValueError("Unknown or repeated functional recording.")
        unit = {k: v for k, v in meta.items() if k != "hashes"}
        records[name] = unit
        if "excluded" in unit:
            continue
        targets[name] = {k: synchronized.fingerprint(y) for k, y in values.items()}
        unit["checks"] = {}
        for label in SCENARIOS:
            y = values[LATER if label == LATER else PRIMARY]
            s = issued[GUARD if label == GUARD else PRIMARY]
            if len(y) != meta["windows"]:
                raise ValueError("Mismatched functional imaging cutoff count.")
            samples[label][meta["fly"]].append((s, y))
            scores = metrics(s, y)
            unit["checks"][label] = scores
            for section in ("point", "ranges", "quiet"):
                for method, a in scores[section].items():
                    keys = ("rmse", "mae", "crps", "brier", "actual_large_rate", "large_rate",
                            "coverage80", "width80", "magnitude", "p90", "measured", "measured_p90")
                    n = scores["quiet_windows" if section == "quiet" else "windows"]
                    rows.append(dict(source=name, day=meta["day"], fly=meta["fly"], condition=label, method=method,
                                     kind=section, samples=n, **{k: a.get(k) for k in keys}))
    if {fly: sum(q["fly"] == fly for q in records.values()) for fly in data.COUNTS} != data.COUNTS:
        raise ValueError("Expected a complete recording ledger.")
    groups = {name: group(pieces) for name, pieces in samples.items()}
    main = groups[PRIMARY]
    a = main["averages"]
    return dict(cohort="serotonin-test", primary=DYNAMIC, primary_distribution=GREEN, center=STATIC,
                unit="date and fly", subjects=len(main["flies"]), dates=len(main["dates"]),
                trials=len(targets), available=len(records), windows=a["windows"], quiet_windows=a["quiet_windows"],
                records=records, rows=rows, target_sha256=targets, groups=groups, averages=a["point"],
                ranges=a["ranges"], quiet=a["quiet"], pairs=main["comparisons"], lower_all=main["lower_all"],
                scale_passed=main["scale"]["passed"], spread_lower=main["spread_lower"])


def replay(folder):
    source = model.metadata()
    return dict(**score(model.verified(folder)), graph_sha256=source["graph"], protocol_sha256=source["plan"],
                manifest_sha256=source["manifest"], lock_sha256=steering.digest(data.LOCK),
                source="Howard et al. (2019), Current Biology, doi:10.1016/j.cub.2019.10.042. "
                       "Zenodo 3497587, doi:10.5281/zenodo.3497587, CC BY 4.0.",
                assumptions="Smoothed ball motion and two optical channels. Yaw history ends 120 ms before cutoff. "
                            "Optical inputs end 250 ms before cutoff. The primary test concerns uncertainty. "
                            "The secondary BANC filter operates on measured motion. No leg observations or identified "
                            "steering neurons enter these forecasts.")


def markdown(result):
    lines = ["# Can green fluorescence improve on motion, red and one-second-old signals?", "",
             result["source"], "", result["assumptions"], "",
             f'{result["trials"]}/{result["available"]} trials, {result["subjects"]} dated fly identifiers, '
             f'{result["dates"]} dates, {result["windows"]:,} cutoffs, {result["quiet_windows"]:,} quiet. '
             "Cutoffs are pooled within each animal. Each animal then has equal weight.", "",
             "## Distribution at 150 ms", "",
             "All distributions share the latest guarded motion center. The Brier event is absolute yaw "
             "at least 30°/s. Smaller CRPS and Brier scores are better.", "",
             "| Width | CRPS (°/s) | Brier | 80% coverage | 80% width (°/s) | Predicted event | Observed event |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for name, v in result["ranges"].items():
        lines.append(f'| {name} | {v["crps"]:.5f} | {v["brier"]:.6f} | {v["coverage80"]:.2%} | '
                     f'{v["width80"]:.3f} | {v["large_rate"]:.2%} | {v["actual_large_rate"]:.2%} |')
    verdict = "met" if result["spread_lower"] else "missed"
    lines += ["", f"Quiet green {verdict} the joint criterion. The six paired changes below subtract each reference. "
              "Intervals resample dated fly IDs. With five IDs, Holm-adjusted signs cannot pass .05.", ""]
    for ref, pair in result["pairs"].items():
        for key in LOSSES:
            v = pair[key]
            lo, hi = v["interval"]
            lines.append(f'- {ref}, {key.upper()} {v["change"]:+.6f} [{lo:+.6f}, {hi:+.6f}], '
                         f'{v["wins"]}/{v["n"]} lower, adjusted p = {v["sign_p_holm"]:.4g}.')
    lines += ["", "## Timing checks", "",
              "| Comparison | Change vs motion in CRPS | Change in Brier | All references | Equal dates |",
              "| --- | ---: | ---: | --- | --- |"]
    for name, g in result["groups"].items():
        q = g["comparisons"][MOTION]
        lines.append(f'| {name} | {q["crps"]["change"]:+.6f} | {q["brier"]["change"]:+.6f} | '
                     f'{"met" if g["spread_lower"] else "missed"} | {"met" if g["date_lower"] else "missed"} |')
    lines += ["", "## Secondary point forecasts on measured motion", "",
              "All values are in °/s. The target itself was smoothed by the source.", "",
              "| Method | RMSE | MAE | Mean absolute yaw | Absolute P90 |", "| --- | ---: | ---: | ---: | ---: |"]
    for label, v in result["averages"].items():
        lines.append(f'| {label} | {v["rmse"]:.5f} | {v["mae"]:.5f} | {v["magnitude"]:.4f} | {v["p90"]:.4f} |')
    v = result["averages"][ZERO]
    lines.append(f'| Observed | — | — | {v["measured"]:.4f} | {v["measured_p90"]:.4f} |')
    lines += ["", "The JSON retains all sessions, optical controls, clock checks, omissions, paired results "
              "and date summaries. See docs/SEROTONIN-PLAN.md for timing and scope.", ""]
    return "\n".join(lines)
