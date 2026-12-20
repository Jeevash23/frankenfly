"""Pair-weighted forecasts, descriptive stair example and within-unit speed checks."""
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from digitalfly import contact_checks, paired_motion, phase, steering, stride_phase, stride_study
from digitalfly import travel, travel_replay as tr
from digitalfly.foothold import DYNAMIC, STATIC, ZERO
from digitalfly.travel import GATED, STEADY

REFS = (ZERO, STEADY)
METHODS = (ZERO, STATIC, DYNAMIC, STEADY, GATED, travel.RECENT, travel.UNSCALED)
CHECKS = ("strict", "both", "active", "wing", "smoothed", "early", "late")


def sensitivity(series, targets, check):
    units = {}
    for key, x in series.items():
        y = targets[key]
        if check in ("strict", "both"):
            keep = x[travel.CLOCK][:, tr.STRICT if check == "strict" else tr.BOTH] == 1
        elif check == "active":
            keep = travel.fraction(x[travel.TRANSLATION]) > 0
        elif check == "late":
            keep = y["complete"]
        elif check in ("primary", "early", "wing", "smoothed"):
            keep = np.ones(len(y["primary"]), dtype=bool)
        else:
            raise ValueError("Unknown travel sensitivity.")
        if not keep.any():
            continue
        target = y[check if check in ("early", "late", "wing", "smoothed") else "primary"][keep]
        units[key] = dict(samples=len(target), measured=float(np.mean(abs(target))),
                          methods={label: contact_checks.errors(x[label][keep], target) for label in METHODS})
    return dict(subjects=len(units), samples=sum(v["samples"] for v in units.values()),
                averages={label: contact_checks.means([v["methods"][label] for v in units.values()])
                          for label in METHODS} if units else {}, units=units)


def speed_checks(series, targets):
    by_pair, by_fly, validation = {}, {}, {}
    for k, x in series.items():
        y = targets[k]
        index = x[travel.CLOCK]
        def strata(mask):
            return travel.strata(y["speed"][mask], index[mask, tr.BOUT], y["current"][mask], y["primary"][mask],
                                 x[tr.run.CURRENT][mask], x[DYNAMIC][mask])
        by_pair[k] = strata(np.ones(len(index), dtype=bool))
        for gender in (0, 1):
            select = index[:, tr.SEX] == gender
            if select.any():
                by_fly[f"{k}-{gender}"] = strata(select)
        validation[k] = dict(correlation=stride_study.corr(x[travel.TRANSLATION], y["speed"]),
                             fraction_zero=float(np.mean(travel.fraction(x[travel.TRANSLATION]) == 0.)),
                             measured=float(np.mean(y["speed"])), estimated=float(x[travel.TRANSLATION].mean()))
    pairs = travel.summarize(by_pair)
    values = pairs["effects"]["persistence"]
    non_ties = sum(v["slow"]["persistence"] != v["fast"]["persistence"]
                   for v in by_pair.values() if v["eligible"])
    values["non_ties"] = non_ties
    values["sign_p"] = (float(binomtest(values["lower"], non_ties, alternative="greater").pvalue)
                        if non_ties else 1.)
    checks = {field: stride_phase.estimate(v[field] for v in validation.values())
              for field in ("fraction_zero", "correlation", "measured", "estimated")}
    return dict(pairs=pairs, individual=travel.summarize(by_fly), validation=validation, checks=checks)


def score(series, targets, meta):
    if series.keys() != targets.keys() or "Stairs" not in series:
        raise ValueError("Check paired tracks and separate stair case.")
    pairs = {k: x for k, x in series.items() if k != "Stairs"}
    if len(pairs) != 13:
        raise ValueError("Require all thirteen pair IDs.")
    rows = []
    for k, x in pairs.items():
        y = targets[k]
        if len(y["primary"]) != meta["sizes"][k] or not np.isfinite(y["primary"]).all():
            raise ValueError("Check primary pair sample counts.")
        rows.extend(paired_motion.measures(k, y["primary"], {m: x[m] for m in METHODS}, y["quiet"]))
    return dict(cohort="travel-test", primary=GATED, **paired_motion.comparisons(rows, GATED, REFS),
                averages=paired_motion.summaries(rows, GATED), rows=rows, speed=speed_checks(pairs, targets),
                sensitivity={label: sensitivity(pairs, targets, label) for label in CHECKS},
                stairs={label: sensitivity({"Stairs": series["Stairs"]}, targets, label)
                        for label in ("primary", "strict", "active")},
                omit={k: paired_motion.changes([r for r in rows if r["source"] != k], GATED, REFS)
                      for k in pairs},
                subjects=len(pairs), audit=meta["audit"], protocol_sha256=meta["plan"],
                graph_sha256=meta["graph"], lock_sha256=steering.digest(tr.LOCK),
                target_sha256=phase.hashes(targets), sources=meta["sources"],
                source="Ispizua et al. (2026), doi:10.64898/2026.05.03.722293, preprint. Local files only. "
                       "BANC v888, CC BY 4.0.",
                assumptions="Unit is a pair in the courtship archive. Separate stairs result is a single fly. "
                            "Forward travel is inferred from the legs. The displacement rule was developed after "
                            "earlier tests. Estimates use overlapping windows and offline pose tracks.")


def replay(folder):
    path = Path(folder)
    series, meta = tr.freeze(path)
    return score(series, tr.targets(path, series, meta), meta)


def markdown(result):
    header = paired_motion.markdown(result, "Travel limit on paired walking at 150 ms")
    info = result["speed"]
    value = info["pairs"]["effects"]["persistence"]
    audit = result["audit"][tr.PAIR]
    active = result["sensitivity"]["active"]
    lines = [header, "## Speed and activity checks", "",
             f'The replay retained {audit["admitted"]} of {audit["tracks"]} tracks with {audit["windows"]:,} '
             f'windows across {result["subjects"]} pairs. The displacement rule set the gain to zero on a mean of '
             f'{info["checks"]["fraction_zero"]["mean"]:.1%} of each pair’s windows. '
             f'When the gain was positive, {active["samples"]:,} windows remained.', "",
             f'The recent-to-future yaw correlation was {stride_study.describe(value["slow"])} in slow windows '
             f'and {stride_study.describe(value["fast"])} in fast windows. The fast-minus-slow difference was '
             f'{stride_study.describe(value["fast_minus_slow"])}. It was negative in '
             f'{value["lower"]}/{value["non_ties"]} non-tied pairs with enough data, '
             f'one-sided sign p = {value["sign_p"]:.4g}.', "",
             "## Sensitivity and single case", "",
             "| Sample | Windows | Dynamic with travel limit | Static with travel limit | Zero |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for section in ("sensitivity", "stairs"):
        for name, stats in result[section].items():
            cells = [("Single stair fly, " if section == "stairs" else "")+name, str(stats["samples"])]
            for m in (GATED, STEADY, ZERO):
                r = stats["averages"].get(m)
                cells.append(f'{r["rmse"]:.3f} / {r["mae"]:.3f}' if r else "—")
            lines.append("| "+" | ".join(cells)+" |")
    return "\n".join(lines+["", "Cells give RMSE / MAE in degrees per second. "
                            "No inference is available for the single stair fly.", ""])
