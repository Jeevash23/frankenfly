"""A session-clustered check of turn persistence and forecast uncertainty at 150 ms."""
import numpy as np
from scipy.stats import binomtest

from digitalfly import contact_checks, foothold, persistence as p, phase, steering, travel, turn_range
from digitalfly.stride_phase import estimate
from digitalfly.stride_study import corr, describe

CHECKS = {"main": 1., "all": 0., "moving": 3., "fast": 5., "clean": 1., "timed": 1., "smooth": 1.}
CENTER = "Recent yaw"
LIMIT = "Travel limit"
ZERO = "Zero"
OLD = "Older spread"


def split(speed, trial, previous, target, minimum):
    """Set split thresholds on position only. Do not select or fit any forecast from these ranks."""
    if (speed.ndim != 1 or minimum < 0 or not np.isfinite(minimum)
            or any(a.shape != speed.shape or not np.isfinite(a).all() for a in (speed, trial, previous, target))):
        raise ValueError("Need aligned speed, trial, recent and future angles.")
    use = speed >= minimum
    result = dict(windows=int(use.sum()), eligible=False)
    if not use.any():
        return result
    lo, hi = np.quantile(speed[use], [1/3, 2/3])
    result["cuts"] = [float(lo), float(hi)]
    for k, keep in (("slow", use & (speed <= lo)), ("fast", use & (speed > hi))):
        n = int(keep.sum())
        trials = len(np.unique(trial[keep]))
        r = corr(previous[keep], target[keep]) if n >= 30 and trials >= 3 else None
        result[k] = dict(windows=n, trials=trials, r=r, speed=float(speed[keep].mean()) if n else None,
                         magnitude=float(abs(target[keep]).mean()) if n else None)
    if all(result[k]["r"] is not None for k in ("slow", "fast")):
        result.update(eligible=True, difference=result["fast"]["r"]-result["slow"]["r"])
    return result


def forecasts(history, y, speed):
    """The same recent-yaw center for both spreads, and the same recent spread around zero."""
    if (history.shape != (len(y), 40) or y.ndim != 1 or y.shape != speed.shape
            or not np.isfinite(speed).all() or (speed < 0).any()):
        raise ValueError("Expected four seconds of yaw history and displacement speed.")
    point = foothold.DECAY*history[:, 0]
    gain = travel.fraction(speed)
    scores = {}
    for k, x in ((ZERO, np.zeros_like(y)), (CENTER, point), (LIMIT, point*gain)):
        scores[k] = dict(contact_checks.errors(x, y), magnitude=float(abs(x).mean()),
                         measured=float(abs(y).mean()), fraction_zero=float((x == 0).mean()))
    ranges = {}
    for name, center, blocks in ((ZERO, 0., history[:, :20]), (CENTER, point[:, None], history[:, :20]),
                                 (OLD, point[:, None], history[:, 20:])):
        stats = turn_range.measures(turn_range.offsets(blocks)+center, y)
        ranges[name] = {k: stats[k] for k in ("crps", "coverage80", "width80", "magnitude")}
    return dict(point=scores, ranges=ranges, gain_zero=float((gain == 0).mean()))


def animal(index, signals):
    speed, trials = index["speed"], index["column"]
    previous, target = signals["history"][:, 0], signals["target"]
    checks = {}
    for k, limit in CHECKS.items():
        if k == "clean":
            use = signals["clean"]
            values = (a[use] for a in (speed, trials, previous, target))
        elif k in ("timed", "smooth"):
            values = (signals.get(k+"_speed", speed), trials, signals[k+"_previous"], signals[k+"_target"])
        else:
            values = speed, trials, previous, target
        checks[k] = split(*values, limit)
    if checks["main"]["eligible"]:
        keep = speed >= CHECKS["main"]
        checks["main"].update(forecasts(signals["history"][keep], target[keep], speed[keep]))
    return checks


def session_means(units):
    """Average flies within the same recording session, never pool their frame counts."""
    def average(f):
        return float(np.mean([f(u) for u in units]))
    result = dict(flies=len(units), windows=sum(u["windows"] for u in units),
                  difference=average(lambda u: u["difference"]))
    for tail in ("slow", "fast"):
        result[tail] = {field: average(lambda u: u[tail][field]) for field in ("r", "speed", "magnitude")}
    if "point" in units[0]:
        result["gain_zero"] = average(lambda u: u["gain_zero"])
        for section in ("point", "ranges"):
            result[section] = {name: contact_checks.means([u[section][name] for u in units])
                               for name in units[0][section]}
    return result


def summarize(group, check):
    by_session, flies = {}, []
    for record in group.values():
        sample = record["checks"][check]
        if sample["eligible"]:
            by_session.setdefault(record["session"], []).append(sample)
            flies.append(sample)
    sessions = {k: session_means(v) for k, v in by_session.items()}
    delta = [s["difference"] for s in sessions.values()]
    n = sum(t != 0 for t in delta)
    less = sum(t < 0 for t in delta)
    prob = float(binomtest(less, n, alternative="greater").pvalue) if n else 1.
    effect = dict(**estimate(delta), negative=less, non_ties=n, sign_p=prob)
    result = dict(flies=len(flies), available=len(group), windows=sum(v["windows"] for v in flies),
                  sessions=sessions, contrast=effect, supported=prob < .05 and effect["mean"] < 0.,
                  fly_mean=estimate(u["difference"] for u in flies)["mean"],
                  omitted={k: float(np.mean([u["difference"] for name, u in sessions.items() if name != k]))
                           for k in sessions if len(sessions) > 1})
    if sessions:
        units = list(sessions.values())
        result["averages"] = session_means(units)
        result["averages"]["flies"] = len(flies)
        if check == "main":
            def diff(section, name, reference, field):
                return estimate(u[section][name][field]-u[section][reference][field] for u in units)
            result["travel_minus"] = {k: {f: diff("point", LIMIT, k, f) for f in ("rmse", "mae")}
                                      for k in (CENTER, ZERO)}
            result["recent_minus_older_crps"] = diff("ranges", CENTER, OLD, "crps")
    return result


def score(records, meta, target_hashes):
    if records.keys() != meta["records"].keys() or records.keys() != target_hashes.keys():
        raise ValueError("Incomplete control cohort.")
    rows, groups, averages = [], {}, {}
    for group in p.GROUPS:
        for condition in p.CONDITIONS:
            name = f"{group} {condition}"
            subset = {k: u for k, u in records.items() if u["group"] == group and u["condition"] == condition}
            if not subset:
                raise ValueError("Missing wind-tunnel condition.")
            for key, u in subset.items():
                main = u["checks"]["main"]
                row = dict(source=key, group=group, condition=condition, session=u["session"],
                           trials=u["trials"], complete=u["complete"], eligible=main["eligible"],
                           windows=main["windows"], slow=main.get("slow", {}).get("r"),
                           fast=main.get("fast", {}).get("r"), change=main.get("difference"))
                rows.append(row)
            checks = {key: summarize(subset, key) for key in CHECKS}
            groups[name] = checks
            main = checks["main"]
            if main["flies"]:
                a = main["averages"]
                averages[name] = dict(delta_r=main["contrast"]["mean"], sign_p=main["contrast"]["sign_p"],
                                      sessions=main["contrast"]["n"], flies=main["flies"])
                averages.update({f"{name} {label}": values for label, values in a["point"].items()})
    return dict(cohort="persistence-test", primary="Fast minus slow r", unit="session", rows=rows, groups=groups,
                records=records, averages=averages,
                supported=all(groups[g+" odor"]["main"]["supported"] for g in p.GROUPS),
                protocol_sha256=meta["plan"], lock_sha256=steering.digest(p.LOCK),
                manifest_sha256=meta["manifest"], input_sha256=meta["inputs"], target_sha256=target_hashes,
                source="Gattuso et al. (2025), doi:10.5281/zenodo.15047774, CC BY 4.0. "
                       "Two empty-driver control groups, no-light recordings.",
                assumptions="Behavior only. Uses supplied body heading and ground speed. Some flies repeat between "
                            "conditions. Each session has equal weight. Only the odor trials determine the "
                            "replication verdict. No leg or neural signal enters this test.")


def replay(folder):
    series, meta = p.freeze(folder)
    records, hashes = {}, {}
    for k, sample, idx in p.verified(folder, series, meta):
        signals = p.components(sample.theta, sample.time, idx)
        records[k] = dict(meta["records"][k], checks=animal(idx, signals))
        hashes.update(phase.hashes({k: signals}))
    return score(records, meta, hashes)


def markdown(result):
    lines = ["# Speed and turning in the wind tunnel", "", result["source"], "", result["assumptions"], "",
             "The fixed two-group speed criterion was "+("met." if result["supported"] else "missed."), "",
             "Each correlation compares yaw in the preceding 100 ms with yaw 100–200 ms later. "
             "Intervals resample entire sessions. A negative difference indicates less persistence at high speed.", "",
             "| Group and condition | Flies | Sessions | Slow r | Fast r | Change [95% interval] | Sign p |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for name, checks in result["groups"].items():
        b = checks["main"]
        if not b["flies"]:
            lines.append(f'| {name} | 0/{b["available"]} | 0 | — | — | — | — |')
            continue
        a, e = b["averages"], b["contrast"]
        lines.append(f'| {name} | {b["flies"]}/{b["available"]} | {e["n"]} | {a["slow"]["r"]:.4f} | '
                     f'{a["fast"]["r"]:.4f} | {describe(e)} | {e["sign_p"]:.4g} |')
    lines += ["", "## Descriptive forecasts using observed motion", "",
              "All point cells give RMSE / MAE in degrees per second. The last column compares two estimates "
              "of the spread around the same recent-yaw forecast. Negative favors recent history.", "",
              "| Group | Zero | Recent yaw | With travel limit | Recent minus older CRPS (°/s) |",
              "| --- | ---: | ---: | ---: | ---: |"]
    for name, checks in result["groups"].items():
        b = checks["main"]
        if b["flies"]:
            cells = [name]
            for k in (ZERO, CENTER, LIMIT):
                metrics = b["averages"]["point"][k]
                cells.append(f'{metrics["rmse"]:.3f} / {metrics["mae"]:.3f}')
            cells.append(describe(b["recent_minus_older_crps"]))
            lines.append("| "+" | ".join(cells)+" |")
    return "\n".join(lines+["", "Threshold, angle, clock and session-omission checks are in the JSON. "
                            "These behavioral benchmarks do not establish a circuit mechanism.", ""])
