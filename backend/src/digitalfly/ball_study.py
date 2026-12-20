"""Cross-lab test of speed-dependent uncertainty. See docs/BALL-PLAN.md."""
import json

import numpy as np

from digitalfly import ball, contact_checks, direction, native_study, scene_study, social_study
from digitalfly import steering, synchronized, turn_range
from digitalfly.ball import DECAY, POINTS, TAPER, ZERO

PLAIN, SCALED = "Original width", "Speed width"
VARIANTS = (("recent", PLAIN, SCALED), ("long", "100 ms width", "100 ms speed width"),
            ("older", "Older width", "Older speed width"))
METRICS = ("crps", "brier", "coverage_error")


def one_fly(series, y):
    if (y.ndim != 1 or not len(y) or not np.isfinite(y).all()
            or any(series[k].shape != y.shape or not np.isfinite(series[k]).all() for k in (*POINTS, "speed", "gain"))
            or np.any(series["speed"] < 0.) or np.any(series["gain"] <= 0.)):
        raise ValueError("Expected a finite forecast and response at each ball cutoff.")
    point = {k: social_study.scores(series[k], y) for k in POINTS}
    ranges = {}
    masks = dict(scene_study.masks(series["speed"]))
    bands = {k: dict(windows=int(mask.sum()), ranges={}) for k, mask in masks.items()}
    for key, original, scaled in VARIANTS:
        delta = turn_range.offsets(series[key])
        if len(delta) != len(y):
            raise ValueError("Inconsistent history size.")
        for name, offsets in ((original, delta), (scaled, delta*series["gain"][:, None])):
            draws = series[TAPER][:, None]+offsets
            ranges[name] = turn_range.measures(draws, y)
            errors = []
            for k, mask in masks.items():
                if mask.any():
                    row = turn_range.measures(draws[mask], y[mask])
                    bands[k]["ranges"][name] = row
                    errors.append(abs(row["coverage80"]-.8))
            ranges[name]["coverage_error"] = float(np.mean(errors))
    return dict(point=point, ranges=ranges, bands=bands, windows=len(y))


def average(units):
    return {k: scene_study.average([u[k] for u in units]) for k in ("point", "ranges")}


def contrast(units):
    result = native_study.paired(units, "ranges", SCALED, (PLAIN,), METRICS, adjust=True, seed=727)[PLAIN]
    result["lower_three"] = result.pop("lower_both")
    return result


def rows_for(fly, date, score):
    """One rectangular table. Leave inapplicable point or sample statistics empty."""
    for group in ("point", "ranges"):
        for name, item in score[group].items():
            yield dict(source=fly, date=date, predictor=name, kind=group, samples=score["windows"], horizon_ms=150,
                       rmse_deg_s=item.get("rmse"), mae_deg_s=item.get("mae"),
                       mean_absolute_deg_s=item["magnitude"], p90_deg_s=item["p90"],
                       measured_absolute_deg_s=item["measured"], measured_p90_deg_s=item["measured_p90"],
                       crps=item.get("crps"), brier=item.get("brier"), coverage80=item.get("coverage80"),
                       width80=item.get("width80"), coverage_error=item.get("coverage_error"),
                       event_rate=item.get("actual_large_rate"), predicted_rate=item.get("large_rate"))


def score(stream):
    records, targets, grouped, rows = {}, {}, {}, []
    for r, series, y in stream:
        fly, date = r["subject"], r["date"]
        if fly in records:
            raise ValueError("Repeated ball fly.")
        item = one_fly(series, y)
        records[fly] = dict(date=date, **item)
        grouped.setdefault(date, []).append(item)
        targets[fly] = synchronized.fingerprint(y)
        rows.extend(rows_for(fly, date, item))
    if set(records) != set(ball.FLIES) or len(grouped) < 2:
        raise ValueError("Expected the nine ball recordings over multiple dates.")
    units = list(records.values())
    dates = {k: dict(flies=len(v), **average(v)) for k, v in grouped.items()}
    groups = list(dates.values())
    means = average(units)
    stats = contrast(units)
    bands = {}
    for k in direction.BANDS:
        occupied = [u["bands"][k] for u in units if u["bands"][k]["windows"]]
        bands[k] = dict(flies=len(occupied), windows=sum(v["windows"] for v in occupied),
                        averages=scene_study.average([v["ranges"] for v in occupied]) if occupied else {})
    return dict(cohort="ball-test", unit="fly", primary=TAPER, primary_distribution=SCALED, subjects=len(units),
                windows=sum(u["windows"] for u in units), averages=means["point"], ranges=means["ranges"],
                supported=stats["lower_three"], changes=stats, records=records, target_sha256=targets,
                dates=dates, daily=average(groups), daily_changes=contrast(groups), bands=bands, rows=rows,
                points=native_study.paired(units, "point", TAPER, (ZERO, DECAY), ("rmse", "mae"), seed=727))


def replay(folder):
    result = score(ball.verified(folder))
    lock = json.loads(ball.LOCK.read_text())
    return dict(**result, protocol_sha256=steering.digest(ball.PLAN), manifest_sha256=steering.digest(ball.MANIFEST),
                lock_sha256=steering.digest(ball.LOCK), clocks={k: r["checks"] for k, r in lock["records"].items()},
                source="Brezovec, Berger, Druckmann and Clandinin, DANDI 000727, doi:10.48324/dandi.000727/0.240106.0043. "
                       "CC BY 4.0. Four FicTrac channels per fly.",
                assumptions="Behavioral transfer from arena to ball walking. The 50 Hz clock is nominal. "
                            "Ball yaw replaces leg support. This test uses no neural measurements or fitting.")


def markdown(result):
    changes = result["changes"]
    verdict = "All three mean losses fell." if result["supported"] else "The three-part transfer criterion failed."
    names = {"crps": "CRPS", "brier": "Brier", "coverage_error": "Coverage error"}
    lines = ["# Does walking speed predict how uncertain a turn is?", "", result["source"], "",
             result["assumptions"], "", f'{result["subjects"]} flies on {len(result["dates"])} dates, '
             f'{result["windows"]:,} cutoffs. Each fly receives equal weight. The target is the mean yaw rate '
             'from +100 through +200 ms.', "", "## Locked comparison", "", verdict,
             f'{changes["wins"]} flies and {result["daily_changes"]["wins"]} date means improved on all three. '
             'Coverage error is the mean absolute distance from 80% across occupied speed bands within a fly. '
             'Negative changes favor scaling.', "",
             "| Change | Mean | Paired 95% interval | Flies lower | Holm p | Date mean |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for k in METRICS:
        r = changes[k]
        lo, hi = r["interval"]
        lines.append(f'| {names[k]} | {r["change"]:+.6f} | [{lo:+.6f}, {hi:+.6f}] | {r["wins"]}/{r["n"]} | '
                     f'{r["sign_p_holm"]:.5f} | {result["daily_changes"][k]["change"]:+.6f} |')
    lines.extend(["", "## Distribution forecasts", "", "All use the same tapered yaw center. The first two use "
                  "the most recent twenty 40 ms motion estimates, spaced 100 ms apart. The event is |yaw| ≥ 30°/s.", "",
                  "| Offsets | CRPS | Brier | 50% | 80% | 90% | Coverage error | Mean size | P90 | Event probability |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for name, r in result["ranges"].items():
        lines.append(f'| {name} | {r["crps"]:.5f} | {r["brier"]:.6f} | {r["coverage50"]:.2%} | {r["coverage80"]:.2%} | '
                     f'{r["coverage90"]:.2%} | {r["coverage_error"]:.2%} | {r["magnitude"]:.3f} | {r["p90"]:.3f} | '
                     f'{r["large_rate"]:.2%} |')
    lines.extend(["", f'Observed event frequency was {result["ranges"][SCALED]["actual_large_rate"]:.2%}. '
                  'Coverage and size describe distribution samples, separately from the point predictions.', "",
                  "| Speed (mm/s) | Flies | Cutoffs | Original 80% | Scaled 80% | Original width | Scaled width |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for k, title in zip(direction.BANDS, ("Below 1", "1 to below 3", "At least 3")):
        b = result["bands"][k]
        if b["flies"]:
            p, s = (b["averages"][name] for name in (PLAIN, SCALED))
            lines.append(f'| {title} | {b["flies"]} | {b["windows"]:,} | {p["coverage80"]:.2%} | '
                         f'{s["coverage80"]:.2%} | {p["width80"]:.3f} | {s["width80"]:.3f} |')
    lines.extend(["", "## Secondary point forecasts", "", "Yaw, errors, size and interval width are in °/s.", "",
                  "| Model | RMSE | MAE | Mean size | Absolute P90 |", "| --- | ---: | ---: | ---: | ---: |"])
    for name, r in result["averages"].items():
        lines.append(f'| {name} | {r["rmse"]:.5f} | {r["mae"]:.5f} | {r["magnitude"]:.3f} | {r["p90"]:.3f} |')
    obs = result["averages"][TAPER]
    lines.extend([f'| Measured | — | — | {obs["measured"]:.3f} | {obs["measured_p90"]:.3f} |', "",
                  "See docs/BALL-PLAN.md for the locked decisions. The JSON includes date and fly summaries, "
                  "source checks, omission tests and corrected sign tests."])
    return "\n".join(lines)+"\n"
