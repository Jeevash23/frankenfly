"""Independent video-level tests of direction, steering forecasts and uncertainty. See SOCIAL-PLAN."""
from collections import defaultdict

import numpy as np

from digitalfly import contact_checks, direction, direction_study, social_data, social_pose as pose
from digitalfly import steering, synchronized, turn_range
from digitalfly.social_pose import DYNAMIC, POINTS, STATIC, ZERO
from digitalfly.stride_phase import estimate
from digitalfly.stride_study import corr, describe

LATEST = "Recent support"
OLDER = "Older support"
CENTER = "Zero center"
CHECKS = ("main", "epochs", "rapid", "antenna")


def history(series):
    """Index the 40-bin history locally. Each complete track carries its own 39-bin prefix."""
    column, previous = series["column"], series["history"]
    if (column.ndim != 1 or not len(column) or column[0] != 0 or not np.issubdtype(column.dtype, np.integer)
            or not np.isin(np.diff(column), [0, 1]).all() or previous.ndim != 1
            or len(previous) != len(column)+39*(column[-1]+1) or not np.isfinite(previous).all()):
        raise ValueError("Interrupted leg history or incomplete tracking prefix.")
    starts = np.arange(len(column))+39*column
    return np.lib.stride_tricks.sliding_window_view(previous, 40)[starts, ::-1]


def scores(x, y):
    err = contact_checks.errors(x, y)
    return dict(**err, magnitude=float(np.mean(abs(x))), p90=float(np.quantile(abs(x), .9)),
                measured=float(np.mean(abs(y))), measured_p90=float(np.quantile(abs(y), .9)))


def one_video(series, targets):
    y, head = targets
    v, x = series["speed"], series["recent"]
    index = dict(column=series["column"], speed=v, time=series["time"]//pose.BLOCK)
    checks = {k: direction.compare(index, x, y, k) for k in CHECKS if k != "antenna"}
    checks["antenna"] = direction.compare(index, series["head"], head, "main")
    if any(series[k].shape != y.shape for k in POINTS):
        raise ValueError("Point forecasts must use the same cutoffs.")
    point = {k: scores(series[k], y) for k in POINTS}
    by_speed = {}
    for band, mask in zip(direction.BANDS, (v < 1, (v >= 1) & (v < 3), v >= 3)):
        if mask.any():
            by_speed[band] = {k: scores(series[k][mask], y[mask]) for k in POINTS}
    past = history(series)
    recent = turn_range.offsets(past[:, :20])
    older = turn_range.offsets(past[:, 20:])
    center = series[DYNAMIC][:, None]
    ranges = {LATEST: turn_range.measures(center+recent, y), OLDER: turn_range.measures(center+older, y),
              CENTER: turn_range.measures(recent, y)}
    diagnostic = dict(reconstructed=corr(past[:, 0], x), future=corr(past[:, 0], y),
                      speed=corr(series["inferred"], v), zero_fraction=float(np.mean(series[DYNAMIC] == 0)))
    return dict(checks=checks, point=point, by_speed=by_speed, ranges=ranges, diagnostic=diagnostic)


def by_day(items):
    days = defaultdict(list)
    for unit in items:
        days[unit["day"]].append(unit)
    return days


def direction_check(units, check):
    rows = [u for u in units if u["checks"][check]["eligible"]]
    if not rows:
        return dict(videos=0, days=0, supported=False, contrasts={}, day_contrasts={})
    def selected(items):
        return [v["checks"][check] for v in items]
    videos = selected(rows)
    daily = [direction_study.average(selected(v)) for v in by_day(rows).values()]
    def contrasts(items):
        return {k: direction_study.contrast(items, k) for k in direction_study.OUTER}
    effects = contrasts(videos)
    return dict(videos=len(videos), days=len(daily), averages=direction_study.average(videos)["bands"],
                contrasts=effects, day_contrasts=contrasts(daily),
                supported=all(v["mean"] > 0 and v["sign_p"] < .05 for v in effects.values()))


def comparisons(units, section, first, refs, fields):
    def effect(u, ref):
        return [u[section][first][k]-u[section][ref][k] for k in fields]
    results = {}
    for ref in refs:
        change = np.array([effect(u, ref) for u in units])
        daily = np.array([np.mean([effect(u, ref) for u in rows], axis=0) for rows in by_day(units).values()])
        results[ref] = {k: estimate(column) for k, column in zip(fields, change.T)}
        results[ref].update(wins=int((change < 0).all(1).sum()), days_won=int((daily < 0).all(1).sum()),
                            days={k: estimate(column) for k, column in zip(fields, daily.T)})
    return results


def scale(a):
    if a["measured"] <= 0 or a["measured_p90"] <= 0:
        raise ValueError("Need nonzero observed mean and tail magnitudes.")
    ratios = dict(magnitude=a["magnitude"]/a["measured"], p90=a["p90"]/a["measured_p90"])
    return dict(ratios=ratios, passed=all(.8 <= v <= 1.25 for v in ratios.values()))


def summarize(units, pairs):
    if not units or len(pairs) != len(units):
        raise ValueError("Need one forecast and response pair per video.")
    def averages(items):
        return {k: contact_checks.means([u[k] for u in items]) for k in items[0]}
    point = averages([u["point"] for u in units])
    ranges = averages([u["ranges"] for u in units])
    errors = comparisons(units, "point", DYNAMIC, (ZERO, STATIC, pose.DIRECT, pose.TWO), ("rmse", "mae"))
    crps = comparisons(units, "ranges", LATEST, (OLDER, CENTER), ("crps",))
    checks = {k: direction_check(units, k) for k in CHECKS}
    by_speed = {}
    for band in direction.BANDS:
        selected = [u["by_speed"][band] for u in units if band in u["by_speed"]]
        if selected:
            by_speed[band] = dict(videos=len(selected), averages=averages(selected))
    diagnostic = {k: estimate(u["diagnostic"][k] for u in units) for k in units[0]["diagnostic"]}
    return dict(videos=len(units), dates=sorted(by_day(units)), frames=sum(u["frames"] for u in units),
                tracks=sum(u["tracks"] for u in units), windows=sum(u["windows"] for u in units),
                checks=checks, by_speed=by_speed, point=point, differences=errors, ranges=ranges, diagnostic=diagnostic,
                crps=crps, scale=scale(point[DYNAMIC]), sample_scale=scale(ranges[LATEST]),
                gain_bound=contact_checks.scale_test(pairs), supported=checks["main"]["supported"],
                lower_all=all(errors[ref][m]["mean"] < 0 for ref in pose.CONTROLS for m in ("rmse", "mae")),
                spread_lower=crps[OLDER]["crps"]["mean"] < 0)


def score(stream):
    records, targets, rows = {}, {}, []
    pairs = defaultdict(list)
    for name, meta, series, response in stream:
        if name in records or meta["split"] not in social_data.SPLITS or len(response[0]) != meta["windows"]:
            raise ValueError("Missing windows, duplicate video or unexpected test split.")
        unit = {k: v for k, v in meta.items() if k != "hashes"}
        unit.update(one_video(series, response))
        records[name] = unit
        targets[name] = {k: synchronized.fingerprint(v) for k, v in zip(("thorax", "antenna"), response)}
        pairs[meta["split"]].append((series[DYNAMIC], response[0]))
        bands = unit["checks"]["main"]["bands"]
        for k, stats in unit["point"].items():
            rows.append(dict(source=name, split=meta["split"], day=meta["day"], predictor=k,
                             samples=meta["windows"], tracks=meta["tracks"], rmse_deg_s=stats["rmse"],
                             mae_deg_s=stats["mae"], **{b+"_excess": bands[b].get("excess") for b in bands},
                             mean_absolute_deg_s=stats["magnitude"], measured_absolute_deg_s=stats["measured"],
                             p90_deg_s=stats["p90"], measured_p90_deg_s=stats["measured_p90"]))
    groups, averages = {}, {}
    for label, (expected, _) in social_data.SPLITS.items():
        units = [u for u in records.values() if u["split"] == label]
        if len(units) != expected:
            raise ValueError("Incomplete FlyMABe split.")
        g = groups[label] = summarize(units, pairs[label])
        for section in ("point", "ranges"):
            averages.update({f"{label} {k}": v for k, v in g[section].items()})
        for b, effect in g["checks"]["main"]["contrasts"].items():
            averages[f"{label} middle minus {b}"] = dict(delta_excess=effect["mean"], sign_p=effect["sign_p"])
    verdicts = {field: all(g[field] for g in groups.values()) for field in ("supported", "lower_all", "spread_lower")}
    return dict(cohort="social-test", primary=DYNAMIC, unit="video", groups=groups, records=records,
                averages=averages, rows=rows, target_sha256=targets, **verdicts,
                scale_passed=all(g["scale"]["passed"] for g in groups.values()))


def replay(folder):
    result = score(social_data.verified(folder))
    inputs = social_data.check_inputs(folder)
    return dict(**result, protocol_sha256=inputs["plan"], lock_sha256=steering.digest(social_data.LOCK),
                graph_sha256=inputs["graph"], manifest_sha256=inputs["manifest"], input_sha256=inputs["inputs"],
                source="Branson lab, FlyMABe2022 v3.0, doi:10.57967/hf/9656, CC BY 4.0. "
                       "Two test splits with mixed social and activation conditions.",
                assumptions="2D tracking and a simulated signed BANC response. Support is inferred. "
                            "No neural recordings or forces. A tracked identity may cover part of an animal's video. "
                            "The two splits share an assay and dates.")



def markdown(result):
    def verdict(key):
        return "met" if result[key] else "missed"
    lines = ["# From the wind tunnel to interacting flies", "", result["source"], "", result["assumptions"], "",
             "Forecasts at 150 ms use equally weighted videos within each split. Each criterion must hold in both.",
             "", "| Criterion | Result |", "| --- | --- |",
             f'| Middle-speed advantage in excess sign agreement | {verdict("supported")} |',
             f'| Dynamic legs lower than matched static and zero on RMSE and MAE | {verdict("lower_all")} |',
             f'| Point magnitude and upper tail within 80–125% | {verdict("scale_passed")} |',
             f'| Recent leg history lower CRPS than older history | {verdict("spread_lower")} |', ""]
    for label, g in result["groups"].items():
        main = g["checks"]["main"]
        lines.extend([f"## {label}", "", f'{g["videos"]} videos on {len(g["dates"])} dates. '
                      f'{g["windows"]:,} cutoffs across {g["tracks"]} contiguous tracks. '
                      f'{main["videos"]} videos eligible for the speed contrasts.', "",
                      "| Forecast | RMSE | MAE | Mean absolute speed | Absolute P90 |",
                      "| --- | ---: | ---: | ---: | ---: |"])
        for name, r in g["point"].items():
            lines.append(f'| {name} | {r["rmse"]:.5f} | {r["mae"]:.5f} | {r["magnitude"]:.3f} | {r["p90"]:.3f} |')
        r = g["point"][DYNAMIC]
        lines.extend([f'| Measured | — | — | {r["measured"]:.3f} | {r["measured_p90"]:.3f} |', "",
                      "Speeds and errors are in °/s. Intervals resample whole videos.", ""])
        for ref in pose.CONTROLS:
            diff = g["differences"][ref]
            lines.append(f'- Dynamic minus {ref} yielded RMSE {describe(diff["rmse"])} and MAE '
                         f'{describe(diff["mae"])}. Both fell in {diff["wins"]}/{g["videos"]} videos.')
        for outer, effect in main["contrasts"].items():
            lines.append(f'- Middle minus {outer} excess sign agreement was {describe(effect)} '
                         f'with one-sided sign p = {effect["sign_p"]:.5g}.')
        latest = g["ranges"][LATEST]
        lines.extend(["", f'The recent support distribution covered {latest["coverage80"]:.2%} of observations '
                      f'with a nominal 80% interval. Recent minus older CRPS was {describe(g["crps"][OLDER]["crps"])} '
                      "°/s. The range of outcomes is a separate prediction from the point estimate.", ""])
    return "\n".join(lines)
