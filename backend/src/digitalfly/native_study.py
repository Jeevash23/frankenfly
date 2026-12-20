"""Session replication using native neural timing. See NATIVE-PLAN.md for the separate criteria."""
import numpy as np
from scipy.stats import binomtest

from digitalfly import contact_checks, foothold, motor_study, native_data, native_response as model
from digitalfly import social_study, steering, synchronized, turn_range
from digitalfly.native_response import DYNAMIC, MOTION, NEURAL, OLDER, PLAIN, PRODUCT, STATIC, ZERO

REFERENCES = (ZERO, STATIC)
SCALE_REFERENCES = (MOTION, OLDER)
ERRORS = ("rmse", "mae")
LOSSES = ("crps", "brier")


def one_trial(issued, y):
    target = y["future"]
    points = {k: issued[k] for k in model.POINTS}
    points[model.RECENT] = foothold.DECAY*y["recent"]
    if (not target.size or target.ndim != 1 or issued["history"].shape != (len(target), 20)
            or any(a.shape != target.shape or not np.isfinite(a).all()
                   for a in (*points.values(), *y.values(), *(issued[k] for k in model.SPREADS)))):
        raise ValueError("Session responses, points and scales must align and be finite.")
    point = {k: social_study.scores(x, target) for k, x in points.items()}
    frames = {k: contact_checks.errors(x, y["frames"]) for k, x in points.items()}
    offsets = turn_range.offsets(issued["history"])
    center = issued[DYNAMIC][:, None]
    quiet = abs(issued["history"][:, 0]) < 10.
    ranges = {}
    bands = {}
    for label, use in (("quiet", quiet), ("moving", ~quiet)):
        bands[label] = dict(windows=int(use.sum()), ranges={})
    for k in model.SPREADS:
        draws = center+offsets*issued[k][:, None]
        ranges[k] = turn_range.measures(draws, target)
        for label, use in (("quiet", quiet), ("moving", ~quiet)):
            if use.any():
                bands[label]["ranges"][k] = turn_range.measures(draws[use], target[use])
    clock = dict(mean_age_ms=1000.*float(issued["age"].mean()),
                 frame_mae=float(abs(target-y["frames"]).mean()))
    return dict(point=point, frames=frames, ranges=ranges, bands=bands, clock=clock)


def average(items):
    """One vote per item, even when numbers of within-band windows differ."""
    def methods(section, selected):
        return {k: contact_checks.means([s[section][k] for s in selected]) for k in selected[0][section]}
    values = {k: methods(k, items) for k in ("point", "frames", "ranges")}
    bands = {}
    for label in ("quiet", "moving"):
        present = [v["bands"][label] for v in items if v["bands"][label]["windows"]]
        bands[label] = dict(units=len(present), windows=sum(x["windows"] for x in present),
                            ranges=methods("ranges", present) if present else {})
    return dict(**values, bands=bands, windows=sum(x["windows"] for x in items),
                clock=contact_checks.means([x["clock"] for x in items]))


def paired(units, section, method, controls, metrics, *, adjust=False, seed=42):
    """Changes, non-tied exact signs and sensitivity to dropping whole flies."""
    if len(units) < 2:
        raise ValueError("Need at least two flies to compute omission checks.")
    results, tests = {}, []
    for ref in controls:
        delta = np.array([[v[section][method][k]-v[section][ref][k] for k in metrics] for v in units])
        stats = dict(wins=int((delta < 0.).all(1).sum()), lower_both=bool((delta.mean(0) < 0.).all()))
        for key, change in zip(metrics, delta.T):
            entry = motor_study.paired_delta(change, seed=seed)
            omitted = (change.sum()-change)/(len(change)-1)
            n = int(np.count_nonzero(change))
            p = binomtest(entry["wins"], n, alternative="greater").pvalue if n else 1.
            entry.update(non_ties=n, sign_p=float(p), leave_one_out=[float(omitted.min()), float(omitted.max())])
            stats[key] = entry
            tests.append(entry)
        results[ref] = stats
    if adjust:
        running = 0.
        for i, entry in enumerate(sorted(tests, key=lambda e: e["sign_p"])):
            running = max(running, min(1., (len(tests)-i)*entry["sign_p"]))
            entry["sign_p_holm"] = running
    return results


def lower(view, name, controls, metrics):
    return all(view[name][m] < view[r][m] for r in controls for m in metrics)


def summarize(records):
    grid = {(v["fly"], v["trial"]): v for v in records.values()}
    expected = {(f, s) for f in native_data.FLIES for s in native_data.SESSIONS}
    if len(grid) != len(records) or set(grid) != expected:
        raise ValueError("Expected a complete grid of flies and native sessions.")
    by_fly = {f: average([grid[f, t] for t in native_data.SESSIONS]) for f in native_data.FLIES}
    by_trial = {t: average([grid[f, t] for f in native_data.FLIES]) for t in native_data.SESSIONS}
    units = list(by_fly.values())
    overall = average(units)
    for group in (by_trial, by_fly):
        for unit in group.values():
            unit.update(lower_all=lower(unit["point"], DYNAMIC, REFERENCES, ERRORS),
                        spread_lower=lower(unit["ranges"], PRODUCT, SCALE_REFERENCES, LOSSES))
    pairs = paired(units, "point", DYNAMIC, REFERENCES, ERRORS, adjust=True)
    other = tuple(k for k in overall["point"] if k not in (DYNAMIC, *REFERENCES))
    secondary = paired(units, "point", DYNAMIC, other, ERRORS)
    scales = paired(units, "ranges", PRODUCT, SCALE_REFERENCES, LOSSES, adjust=True)
    remaining = tuple(k for k in model.SPREADS if k not in (PRODUCT, *SCALE_REFERENCES))
    controls = paired(units, "ranges", PRODUCT, remaining, LOSSES)
    gain_only = paired(units, "ranges", NEURAL, (PLAIN,), LOSSES)[PLAIN]
    scale = social_study.scale(overall["point"][DYNAMIC])
    overall["point"][DYNAMIC]["scale"] = scale
    return dict(flies=by_fly, sessions=by_trial, averages=overall["point"], ranges=overall["ranges"],
                frames=overall["frames"], bands=overall["bands"], clock=overall["clock"], windows=overall["windows"],
                pairs=pairs, other_pairs=secondary, spread_pairs=scales, other_spreads=controls, gain_only=gain_only,
                lower_all=all(v["lower_both"] for v in pairs.values()), scale_passed=scale["passed"],
                spread_lower=all(v["lower_both"] for v in scales.values()),
                sample_scale=social_study.scale(overall["ranges"][PRODUCT]))


def score(stream):
    records, targets, rows, xy = {}, {}, [], []
    for name, meta, series, y, _ in stream:
        if name in records or len(y["future"]) != meta["windows"] or name != meta["fly"]+"-"+meta["trial"]:
            raise ValueError("Repeated or misidentified session or unexpected cutoff count.")
        unit = {k: v for k, v in meta.items() if k != "hashes"}
        unit["camera_frames"] = unit.pop("frames")
        unit.update(one_trial(series, y))
        records[name] = unit
        targets[name] = {k: synchronized.fingerprint(v) for k, v in y.items()}
        xy.append((series[DYNAMIC], y["future"]))
        common = dict(source=name, fly=meta["fly"], trial=meta["trial"], samples=meta["windows"])
        for section in ("point", "ranges"):
            for k, v in unit[section].items():
                rows.append(dict(**common, predictor=k, kind=section, rmse_deg_s=v.get("rmse"), mae_deg_s=v.get("mae"),
                                 mean_absolute_deg_s=v["magnitude"], p90_deg_s=v["p90"],
                                 measured_absolute_deg_s=v["measured"], measured_p90_deg_s=v["measured_p90"],
                                 crps_deg_s=v.get("crps"), coverage80=v.get("coverage80"), brier=v.get("brier")))
    return dict(cohort="native-test", primary=DYNAMIC, primary_distribution=PRODUCT, unit="fly",
                subjects=len(native_data.FLIES), trials=len(records), records=records, target_sha256=targets, rows=rows,
                **summarize(records), gain_bound=contact_checks.scale_test(xy))


def replay(folder):
    result = score(model.verified(folder))
    inputs = model.metadata()
    return dict(**result, graph_sha256=inputs["graph"], protocol_sha256=inputs["plan"],
                manifest_sha256=inputs["manifest"], target_manifest_sha256=steering.digest(native_data.TARGETS),
                lock_sha256=steering.digest(model.LOCK),
                source="Aymanns, Chen and Ramdya (2022), doi:10.7910/DVN/QQMNQK, CC0. "
                       "Native calcium timing, pose and FicTrac trials 003 to 005.",
                assumptions="New sessions from the same five animals as development. "
                            "Simulated BANC responses use foot motion. Measured population fluorescence modulates "
                            "uncertainty separately. Original pose and imaging preprocessing was offline.")


def markdown(result):
    from digitalfly import paired_motion
    main = paired_motion.markdown(result, "Support changes and native calcium timing")
    lines = [main, "## Recorded activity and uncertainty", "",
             f'{result["windows"]:,} cutoffs in {result["trials"]} recordings. Each fly has one vote. '
             "Each alternative uses the same signed center. Lower CRPS and Brier scores are better.", "",
             "| Spread rule | CRPS (°/s) | Brier | 80% coverage | Mean absolute draw (°/s) | Draw P90 (°/s) |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for name, v in result["ranges"].items():
        lines.append(f'| {name} | {v["crps"]:.5f} | {v["brier"]:.6f} | {v["coverage80"]:.2%} | '
                     f'{v["magnitude"]:.4f} | {v["p90"]:.4f} |')
    verdict = "met" if result["spread_lower"] else "missed"
    lines += ["", f"The combined motion and population gains {verdict} the joint distribution criterion.", ""]
    for label, pair in result["spread_pairs"].items():
        for key in LOSSES:
            d = pair[key]
            lo, hi = d["interval"]
            lines.append(f'- Product minus {label}, {key.upper()} {d["change"]:+.6f} [{lo:+.6f}, {hi:+.6f}], '
                         f'{d["wins"]}/{d["n"]} lower, adjusted p = {d["sign_p_holm"]:.4g}.')
    lines += ["", "## Replication by session", "",
              "| Trial | RMSE / MAE (°/s) | Both point comparisons | Both distribution comparisons |",
              "| --- | ---: | --- | --- |"]
    for label, v in result["sessions"].items():
        a = v["point"][DYNAMIC]
        lines.append(f'| {label} | {a["rmse"]:.5f} / {a["mae"]:.5f} | '
                     f'{"met" if v["lower_all"] else "missed"} | {"met" if v["spread_lower"] else "missed"} |')
    lines += ["", "Mean comparisons are descriptive. With five flies no Holm-adjusted sign test in either family "
              "can pass .05. The JSON includes all sessions, clock diagnostics and paired comparisons.", ""]
    return "\n".join(lines)
