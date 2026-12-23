"""Held-out video scores for consistency-weighted 20 ms support. See CONSISTENCY-PLAN.md."""
import numpy as np

from digitalfly import consistency as model, contact_checks, direction, paired_motion, social_study as social
from digitalfly import steering, synchronized, turn_range
from digitalfly.consistency import DYNAMIC, POINTS, PRIMARY_REFS, RAW, STATIC
from digitalfly.social_pose import ZERO
from digitalfly.stride_study import describe

LATEST = "Recent 40 ms"
OLDER = "Older 40 ms"
LONG = "Recent 100 ms"
REFS = tuple(k for k in POINTS if k != DYNAMIC)
ERRORS = ("rmse", "mae")


def by_speed(series, y):
    """Band contributions to the overall MAE sum exactly, including unrepresented bands."""
    v = series["speed"]
    before, after = [abs(series[k]-y) for k in (RAW, DYNAMIC)]
    result = {}
    for name, use in zip(direction.BANDS, (v < 1., (v >= 1.) & (v < 3.), v >= 3.)):
        def avg(values):
            return float(values[use].mean()) if np.any(use) else None
        result[name] = dict(windows=int(use.sum()), fraction=float(use.mean()), weight=avg(series["consistency"]),
                            before=avg(before), after=avg(after), zero=avg(abs(y)),
                            before_total=float((before*use).mean()), after_total=float((after*use).mean()),
                            zero_total=float((abs(y)*use).mean()), change_total=float(((after-before)*use).mean()))
    return result


def one_video(series, y):
    if (y.ndim != 1 or not len(y) or not np.isfinite(y).all()
            or any(series[k].shape != y.shape or not np.isfinite(series[k]).all()
                   for k in (*POINTS, "speed", "consistency"))):
        raise ValueError("Each prediction, speed and confidence must align with the same finite responses.")
    past = social.history(series)
    long = social.history(dict(series, history=series["long"]))
    center = series[DYNAMIC][:, None]
    def score_range(values):
        return turn_range.measures(center+turn_range.offsets(values), y)
    return dict(point={k: social.scores(series[k], y) for k in POINTS}, bands=by_speed(series, y),
                ranges={LATEST: score_range(past[:, :20]), OLDER: score_range(past[:, 20:]),
                        LONG: score_range(long[:, :20])})


def differences(units):
    """Keep all videos paired. Describe dependence on a single video or an acquisition day."""
    results = social.comparisons(units, "point", DYNAMIC, REFS, ERRORS)
    for ref, result in results.items():
        for k in ERRORS:
            change = np.array([u["point"][DYNAMIC][k]-u["point"][ref][k] for u in units])
            dropped = (change.sum()-change)/(len(change)-1)
            result[k]["leave_one_out"] = [float(dropped.min()), float(dropped.max())]
    return results


def averages(units):
    point = {k: contact_checks.means([u["point"][k] for u in units]) for k in POINTS}
    point[DYNAMIC]["scale"] = social.scale(point[DYNAMIC])
    ranges = {k: contact_checks.means([u["ranges"][k] for u in units]) for k in (LATEST, OLDER, LONG)}
    bands = {}
    for name in direction.BANDS:
        data = [u["bands"][name] for u in units]
        counts = [b["windows"] for b in data]
        # Include every video in the decomposition. Condition on presence only for within-band means.
        bands[name] = dict(videos=sum(x > 0 for x in counts), windows=sum(counts))
        for k in data[0].keys()-{"windows"}:
            values = [b[k] for b in data if b[k] is not None]
            bands[name][k] = float(np.mean(values)) if values else None
    return point, ranges, bands


def score(stream):
    rows, records, targets, xy = [], {}, {}, []
    for name, meta, series, y in stream:
        if name in records or meta["split"] not in model.SPLITS or len(y) != meta["windows"]:
            raise ValueError("Unexpected split, duplicate recording or mismatched cutoff count.")
        unit = {k: v for k, v in meta.items() if k != "hashes"}
        unit.update(one_video(series, y))
        records[name] = unit
        targets[name] = synchronized.fingerprint(y)
        xy.append((series[DYNAMIC], y))
        for k, v in unit["point"].items():
            rows.append(dict(source=name, day=unit["day"], samples=unit["windows"], tracks=unit["tracks"],
                             predictor=k, rmse_deg_s=v["rmse"], mae_deg_s=v["mae"],
                             mean_absolute_deg_s=v["magnitude"], p90_deg_s=v["p90"],
                             measured_absolute_deg_s=v["measured"], measured_p90_deg_s=v["measured_p90"]))
    if len(records) != model.SPLITS["testtrain"][0] or len(records) < 2:
        raise ValueError("Incomplete follow-up cohort.")
    units = list(records.values())
    point, ranges, bands = averages(units)
    days = social.by_day(units)
    primary = paired_motion.comparisons(rows, DYNAMIC, PRIMARY_REFS)
    contrasts = differences(units)
    crps = social.comparisons(units, "ranges", LATEST, (OLDER, LONG), ("crps",))
    return dict(cohort="consistency-test", primary=DYNAMIC, unit="video", subjects=len(units),
                windows=sum(u["windows"] for u in units), tracks=sum(u["tracks"] for u in units),
                dates={k: len(days[k]) for k in sorted(days)}, records=records, target_sha256=targets,
                rows=rows, averages=point, ranges=ranges, bands=bands, differences=contrasts, crps=crps,
                scale_passed=point[DYNAMIC]["scale"]["passed"], sample_scale=social.scale(ranges[LATEST]),
                gain_bound=contact_checks.scale_test(xy), spread_lower=crps[OLDER]["crps"]["mean"] < 0,
                spread_lower_long=crps[LONG]["crps"]["mean"] < 0, **primary)


def replay(folder):
    inputs = model.inputs(folder)
    scored = score(model.verified(folder))
    return dict(**scored, protocol_sha256=inputs["plan"], lock_sha256=steering.digest(model.LOCK),
                previous_sha256=inputs["previous"], graph_sha256=inputs["graph"], manifest_sha256=inputs["manifest"],
                input_sha256=inputs["inputs"],
                source="Branson lab, FlyMABe2022 v3.0, doi:10.57967/hf/9656, CC BY 4.0. "
                       "The separate testtrain split is used for evaluation only.",
                assumptions="Simulated BANC response and inferred 2D foot support. Conditions and dates can overlap "
                            "across videos. The rule was developed on two earlier splits of this assay. "
                            "No parameters were fitted to the follow-up videos.")


def markdown(result):
    main = paired_motion.markdown(result, "Travel consistency and turning at 150 ms")
    main = main.replace("Each independent unit", "Each video")
    lines = [main, "## Sampling", "",
             f'{result["windows"]:,} cutoffs across {result["tracks"]} tracks in {result["subjects"]} videos. '
             "Tracks can fragment. Dates below count videos.", "",
             ", ".join(f'{d} ({n})' for d, n in result["dates"].items()), "",
             "## Sensitivity to date and video", "",
             "The first two rows are the planned references. Differences subtract each reference from the primary.",
             "", "| Reference | Both lower by video | Both lower by date | Mean change by date, RMSE / MAE | "
             "Omit one video, RMSE range | Omit one video, MAE range |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for name, d in result["differences"].items():
        def limits(key):
            lo, hi = d[key]["leave_one_out"]
            return f"{lo:+.5f} to {hi:+.5f}"
        lines.append(f'| {name} | {d["wins"]}/{result["subjects"]} | {d["days_won"]}/{len(result["dates"])} | '
                     f'{d["days"]["rmse"]["mean"]:+.5f} / {d["days"]["mae"]["mean"]:+.5f} | '
                     f'{limits("rmse")} | {limits("mae")} |')
    lines += ["", "## Contribution to absolute error", "",
              "Measured translation defines these diagnostic bands. The comparison keeps 20 ms input fixed.", "",
              "| Speed (mm/s) | Windows | MAE before | MAE after | Change in overall MAE |",
              "| --- | ---: | ---: | ---: | ---: |"]
    for label, v in zip(("Below 1", "1 to below 3", "3 or more"), result["bands"].values()):
        if v["videos"]:
            lines.append(f'| {label} | {v["windows"]:,} | {v["before"]:.4f} | {v["after"]:.4f} | '
                         f'{v["change_total"]:+.5f} |')
    lines += ["", "## Distribution around the same point", "",
              "| Offset source | CRPS | Nominal 80% coverage | Draw magnitude | Draw P90 |",
              "| --- | ---: | ---: | ---: | ---: |"]
    for label, v in result["ranges"].items():
        lines.append(f'| {label} | {v["crps"]:.5f} | {v["coverage80"]:.2%} | '
                     f'{v["magnitude"]:.4f} | {v["p90"]:.4f} |')
    lines.append("")
    for ref, d in result["crps"].items():
        lines.append(f'- Recent 40 ms minus {ref} CRPS was {describe(d["crps"])}. '
                     f'Lower in {d["wins"]}/{result["subjects"]} videos.')
    lines += ["", "A distribution can include large turns even when the signed forecast is small.", ""]
    return "\n".join(lines)
