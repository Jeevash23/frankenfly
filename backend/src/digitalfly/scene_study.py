"""Evaluate wall, motion and support at 150 ms. See SCENE-PLAN.md."""
import numpy as np

from digitalfly import consistency, contact_checks, direction, native_study, scene, social_study as social
from digitalfly import motor_study, steering, synchronized, turn_range
from digitalfly.neural import cord
from digitalfly.scene import DYNAMIC, POINTS, PRIMARY_REFS, STATIC, WALL
from digitalfly.social_pose import ZERO

CONSTANT = "Original width"
SCALED = "Speed width"
CONTROL = "Speed width about wall"
ERRORS = ("rmse", "mae")
LOSSES = ("crps", "brier")
SUPPORT = (consistency.DYNAMIC, consistency.STATIC)
OTHERS = tuple(k for k in POINTS if k not in (DYNAMIC, *PRIMARY_REFS))


def speed_scores(series, y):
    """Use only the current speed and trailing support for the predicted width."""
    speed = series["speed"]
    if (speed.shape != y.shape or np.any(speed < 0.) or not np.isfinite(speed).all()
            or series["gain"].shape != y.shape or np.any(series["gain"] <= 0.)):
        raise ValueError("Missing nonnegative speeds or positive gains.")
    past = social.history(series)[:, :20]
    draws = turn_range.offsets(past)
    expanded = draws*series["gain"][:, None]
    if draws.shape[0] != len(y):
        raise ValueError("Inconsistent cutoff counts for support and outcome.")
    ranges = {}
    bands = {k: dict(windows=int(mask.sum()), ranges={}) for k, mask in masks(speed)}
    for name, center, delta in ((CONSTANT, DYNAMIC, draws), (SCALED, DYNAMIC, expanded), (CONTROL, WALL, expanded)):
        samples = series[center][:, None]+delta
        ranges[name] = turn_range.measures(samples, y)
        for label, mask in masks(speed):
            if mask.any():
                bands[label]["ranges"][name] = turn_range.measures(samples[mask], y[mask])
    return ranges, bands


def masks(v):
    return zip(direction.BANDS, (v < 1., (v >= 1.) & (v < 3.), v >= 3.))


def one_video(series, y, alternate):
    keys = (*POINTS, "gain", "speed")
    if (y.ndim != 1 or not y.size or alternate.shape != y.shape or not np.isfinite(y).all()
            or not np.isfinite(alternate).all() or any(series[k].shape != y.shape or not np.isfinite(series[k]).all()
                                                      for k in keys)):
        raise ValueError("Need one finite response per cutoff on both axes.")
    ranges, bands = speed_scores(series, y)
    changed = series[WALL] != 0.
    strata = {}
    for label, mask in (("active", changed), ("inactive", ~changed)):
        scores = {k: social.scores(series[k][mask], y[mask]) for k in POINTS} if mask.any() else {}
        strata[label] = dict(windows=int(mask.sum()), point=scores)
    changes = (series[SUPPORT[0]] == 0.) != (series[SUPPORT[1]] == 0.)
    return dict(point={k: social.scores(series[k], y) for k in POINTS}, asymmetric_zero=int(changes.sum()),
                alternate={k: social.scores(series[k], alternate) for k in POINTS},
                wall_fraction=float(changed.mean()), ranges=ranges, bands=bands, strata=strata)


def average(items):
    if not items or not items[0] or any(row.keys() != items[0].keys() for row in items):
        raise ValueError("Need the same set of forecasts in each unit.")
    return {k: contact_checks.means([u[k] for u in items]) for k in items[0]}


def conditional(units, group, field):
    result = {}
    for key in units[0][group]:
        subset = [u[group][key] for u in units if u[group][key]["windows"]]
        result[key] = dict(videos=len(subset), windows=sum(v["windows"] for v in subset),
                           averages=average([v[field] for v in subset]) if subset else {})
    return result


def attribution(units):
    """Split the change in each unit's error across both orders of the two factors."""
    output = {}
    for key in ERRORS:
        def values(method):
            return np.array([u["point"][method][key] for u in units])
        static, dynamic = values(STATIC), values(DYNAMIC)
        direction_only, size_only = values(scene.SIGN), values(scene.SIZE)
        sign = .5*((direction_only-static)+(dynamic-size_only))
        size = .5*((size_only-static)+(dynamic-direction_only))
        total = (dynamic-static).mean()
        fraction = float((values(scene.REDUCED)-static).mean()/total) if total < 0. else None
        output[key] = dict(direction=motor_study.paired_delta(sign), size=motor_study.paired_delta(size),
                           reduced_fraction=fraction)
    return output


def summary(units):
    point, alternate, ranges = [average([u[field] for u in units]) for field in ("point", "alternate", "ranges")]
    effects = native_study.paired(units, "point", DYNAMIC, PRIMARY_REFS, ERRORS, adjust=True)
    paired = native_study.paired(units, "point", DYNAMIC, OTHERS, ERRORS)
    legs = native_study.paired(units, "point", SUPPORT[0], (ZERO, SUPPORT[1]), ERRORS)
    antenna = native_study.paired(units, "alternate", DYNAMIC, PRIMARY_REFS, ERRORS)
    risk = native_study.paired(units, "ranges", SCALED, (CONSTANT, CONTROL), LOSSES)

    def joint(section, method, references):
        return sum(native_study.lower(u[section], method, references, ERRORS) for u in units)

    return dict(units=len(units), attribution=attribution(units), point=point, alternate=alternate, ranges=ranges, pairs=effects, other=paired,
                legs=legs, alternate_pairs=antenna, distribution=risk, joint=joint("point", DYNAMIC, PRIMARY_REFS),
                leg_joint=joint("point", SUPPORT[0], (ZERO, SUPPORT[1])),
                alternate_joint=joint("alternate", DYNAMIC, PRIMARY_REFS),
                lower_all=native_study.lower(point, DYNAMIC, PRIMARY_REFS, ERRORS),
                leg_lower=native_study.lower(point, SUPPORT[0], (ZERO, SUPPORT[1]), ERRORS),
                alternate_lower=native_study.lower(alternate, DYNAMIC, PRIMARY_REFS, ERRORS),
                spread_lower=risk[CONSTANT]["lower_both"], scale=social.scale(point[DYNAMIC]),
                sample_scale=social.scale(ranges[SCALED]))


def score(stream):
    records, targets, rows, xy = {}, {}, [], []
    for name, meta, series, (y, alt) in stream:
        if name in records or meta["split"] not in scene.SPLITS or len(y) != meta["windows"]:
            raise ValueError("Unknown subset, repeated video or unexpected arena window count.")
        unit = {k: v for k, v in meta.items() if k != "hashes"}
        unit.update(one_video(series, y, alt))
        records[name] = unit
        targets[name] = dict(thorax=synchronized.fingerprint(y), antenna=synchronized.fingerprint(alt))
        xy.append((series[DYNAMIC], y))
        for k, v in unit["point"].items():
            a = unit["alternate"][k]
            rows.append(dict(source=name, day=unit["day"], samples=len(y), tracks=unit["tracks"], predictor=k,
                             rmse_deg_s=v["rmse"], mae_deg_s=v["mae"], mean_absolute_deg_s=v["magnitude"],
                             p90_deg_s=v["p90"], measured_absolute_deg_s=v["measured"],
                             measured_p90_deg_s=v["measured_p90"], antenna_rmse_deg_s=a["rmse"],
                             antenna_mae_deg_s=a["mae"], wall_fraction=unit["wall_fraction"]))
    if len(records) != scene.SPLITS["usertrain"][0]:
        raise ValueError("Incomplete arena recordings.")
    units = list(records.values())
    days = social.by_day(units)
    dates = {d: dict(videos=len(items), **{k: average([u[k] for u in items])
                                         for k in ("point", "alternate", "ranges")}) for d, items in days.items()}
    main = summary(units)
    daily = summary(list(dates.values()))
    bands = conditional(units, "bands", "ranges")
    coverage = {k: float(np.mean([abs(v["averages"][k]["coverage80"]-.8) for v in bands.values() if v["videos"]]))
                for k in main["ranges"]}
    return dict(cohort="scene-test", unit="video", primary=DYNAMIC, primary_distribution=SCALED, subjects=len(units),
                windows=sum(u["windows"] for u in units), tracks=sum(u["tracks"] for u in units),
                asymmetric_zero=sum(u["asymmetric_zero"] for u in units),
                frames=sum(u["frames"] for u in units), dates=dates, records=records, rows=rows,
                target_sha256=targets, averages=main.pop("point"), bands=bands, coverage_error=coverage,
                strata=conditional(units, "strata", "point"), wall_fraction=float(np.mean([u["wall_fraction"] for u in units])),
                scale_passed=main["scale"]["passed"], gain_bound=contact_checks.scale_test(xy), daily=daily, **main)


def replay(folder):
    result = score(scene.verified(folder))
    return dict(**result, protocol_sha256=steering.digest(scene.PLAN), lock_sha256=steering.digest(scene.LOCK),
                manifest_sha256=steering.digest(scene.MANIFEST), graph_sha256=cord.SHA,
                controls_sha256=steering.digest(scene.CONTROLS),
                source="Branson lab, FlyMABe2022 v3.0, doi:10.57967/hf/9656, CC BY 4.0. "
                       "The usertrain archive was used only for evaluation.",
                assumptions="Simulated BANC response, inferred planar support and a directional correction from "
                            "measured motion and arena geometry. The correction and speed rule were developed on "
                            "earlier videos. No parameters were fitted on this split. Dates and conditions overlap.")

def markdown(result):
    n = result["subjects"]
    dates = len(result["dates"])
    lines = ["# Which way will a fly turn near the arena boundary?", "", result["source"], "",
             result["assumptions"], "", f'{n} videos on {dates} dates, {result["tracks"]:,} continuous tracks, '
             f'{result["windows"]:,} cutoffs. {result["wall_fraction"]:.2%} of cutoffs received a wall correction '
             'on average across videos. The response is mean yaw from +100 to +200 ms.', "",
             "## Point forecasts", "",
             "Errors, mean absolute size and absolute P90 are in °/s. Each video has equal weight. "
             "The antenna axis shares a base landmark with the thorax.", "",
             "| Method | RMSE | MAE | Size | P90 | Antenna RMSE | Antenna MAE |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for k, v in result["averages"].items():
        a = result["alternate"][k]
        lines.append(f'| {k} | {v["rmse"]:.5f} | {v["mae"]:.5f} | {v["magnitude"]:.3f} | {v["p90"]:.3f} | '
                     f'{a["rmse"]:.5f} | {a["mae"]:.5f} |')
    ref = result["averages"][DYNAMIC]
    ratio = result["scale"]["ratios"]
    lines += [f'| Measured | — | — | {ref["measured"]:.3f} | {ref["measured_p90"]:.3f} | — | — |', "",
              f'The dynamic wall forecast reproduced {ratio["magnitude"]:.2%} of mean size and {ratio["p90"]:.2%} '
              'of P90. Both ratios must be between 80% and 125% for the size criterion.', "",
              "## Paired changes against zero and matched static legs", "",
              "Negative changes favor the dynamic wall forecast. Intervals use whole units. "
              "Holm correction includes the four primary contrasts within each grouping.", ""]
    for title, group in (("Video", result), ("Date", result["daily"])):
        joint = "lower" if group["lower_all"] else "mixed or higher"
        lines.append(f'- {title} means were {joint} across the four comparisons. All four held for '
                     f'{group["joint"]}/{group["units"]} units. Legs alone met all four against static legs '
                     f'and zero for {group["leg_joint"]}/{group["units"]}.')
        for control, v in group["pairs"].items():
            for field in ERRORS:
                stat = v[field]
                low, high = stat["interval"]
                lines.append(f'  - {control}, {field.upper()} {stat["change"]:+.5f} [{low:+.5f}, {high:+.5f}], '
                             f'{stat["wins"]}/{stat["n"]} lower, adjusted p = {stat["sign_p_holm"]:.4g}.')
    lines += ["", "## Direction and size", "",
              "Average the effect of switching each factor first and last while holding the wall cue fixed. "
              f'Only one donor was zero on {result["asymmetric_zero"]:,} cutoffs. Contributions sum to the '
              "primary change from matched static.", ""]
    for key, item in result["attribution"].items():
        lines.append(f'- {key.upper()} direction {item["direction"]["change"]:+.5f} °/s and '
                     f'size {item["size"]["change"]:+.5f} °/s.')
    lines += ["", "## Distribution forecasts", "",
              "Lower CRPS and Brier scores are better. The event is absolute yaw ≥30°/s. "
              "The last three columns show coverage for speeds below 1, from 1 to below 3, and at least 3 mm/s.", "",
              "| Method | CRPS | Brier | 80% width | Coverage | Slow | Middle | Fast |",
              "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for k, v in result["ranges"].items():
        per_band = [f'{b["averages"][k]["coverage80"]:.2%}' if b["videos"] else "—" for b in result["bands"].values()]
        lines.append(f'| {k} | {v["crps"]:.5f} | {v["brier"]:.6f} | {v["width80"]:.2f} | '
                     f'{v["coverage80"]:.2%} | '+" | ".join(per_band)+" |")
    lines += ["", "See the JSON for all controls, both axes, active and inactive windows, paired intervals, "
              "omission checks and date averages. See docs/SCENE-PLAN.md for the locked decisions."]
    return "\n".join(lines)+"\n"
