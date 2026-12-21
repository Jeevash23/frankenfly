"""Post hoc translation of the wind-tunnel speed rule to four existing leg-based benchmarks."""
from collections import defaultdict
from pathlib import Path

import numpy as np

from digitalfly import forecast_controls as controls
from digitalfly import foothold_study as contact, frame_study, muscle_study, overground, overground_study
from digitalfly import steering, synchronized, travel, travel_replay
from digitalfly.foothold import DYNAMIC, STATIC, ZERO
from digitalfly.neural import cord

PLAN = contact.PLAN.with_name("TAPER-PLAN.md")
TAPER = "Tapered dynamic"
FIXED = "Tapered static"
CONSTANT = "Constant size (noncausal)"
REFS = (ZERO, FIXED, DYNAMIC, STATIC, travel.GATED, travel.STEADY, CONSTANT)
LOCKS = {"Chen": contact.lock_path(False), "Aymanns": contact.lock_path(True),
         "Running": overground.LOCK, "Pairs": travel_replay.LOCK}


def predictions(dynamic, static, velocity):
    """The constant comparator uses the whole unit's model outputs but no steering measurements."""
    if (dynamic.ndim != 1 or not len(dynamic) or dynamic.shape != static.shape or dynamic.shape != velocity.shape
            or not np.isfinite([dynamic, static, velocity]).all()):
        raise ValueError("Need aligned finite leg velocities and both forecasts.")
    gain = travel.taper(abs(velocity))
    taper = dynamic*gain
    level = abs(dynamic).mean()
    constant = abs(taper).mean()/level if level else 0.
    earlier = travel.fraction(velocity)
    return {ZERO: np.zeros_like(taper), FIXED: static*gain, DYNAMIC: dynamic, STATIC: static,
            travel.GATED: earlier*dynamic, travel.STEADY: earlier*static, CONSTANT: constant*dynamic, TAPER: taper}


def treadmill(folder, repeat):
    series, meta = contact.freeze(folder, repeat)
    yaw = contact.targets(folder, series, meta, repeat)
    parts = defaultdict(list)
    for key, fly, hz, claw, knee in contact.input_trials(folder, repeat):
        source = series[key]
        speed = travel.forward(claw, knee, source["Instant support rotation"], hz)
        index, target, _, _ = contact.windows(yaw[key], hz)
        if panel := controls.current():
            panel.segment(source[STATIC], index, hz, key=fly)
        parts[fly].append((source[DYNAMIC][index], source[STATIC][index], speed[index], target))
    return {k: tuple(np.concatenate(field) for field in zip(*pieces)) for k, pieces in parts.items()}


def running(folder):
    path = folder/overground.FILE
    series, meta = overground.freeze(path)
    targets = overground.targets(path, series, meta)
    speeds = overground_study.speed_inputs(path)
    out = {}
    for fly, x in series.items():
        if not np.array_equal(speeds[fly]["clock"], x[overground.CLOCK][:, :2]):
            raise ValueError("The speed and heading clocks differ.")
        out[fly] = x[DYNAMIC], x[STATIC], speeds[fly]["estimate"], targets[fly]["primary"]
    return out


def pairs(folder):
    series, meta = travel_replay.freeze(folder)
    targets = travel_replay.targets(folder, series, meta)
    return {k: (x[DYNAMIC], x[STATIC], x[travel.TRANSLATION], targets[k]["primary"])
            for k, x in series.items() if k != "Stairs"}


def summarize(label, units):
    rows, fingerprints = [], {}
    for key, (dynamic, static, velocity, y) in units.items():
        if not np.isfinite(y).all() or y.shape != dynamic.shape:
            raise ValueError("Incomplete target or speed sequence.")
        designs = predictions(dynamic, static, velocity)
        if panel := controls.current():
            panel.consume(label, key, y, designs[TAPER], key=key, gain=travel.taper(abs(velocity)))
        fingerprints[key] = {k: synchronized.fingerprint(v) for k, v in
                             (("velocity", velocity), ("yaw", y), ("tapered", designs[TAPER]))}
        for name, x in designs.items():
            rows.append(dict(study=label, source=key, predictor=name, samples=len(y),
                             rmse_deg_s=float(np.sqrt(((x-y)**2).mean())), mae_deg_s=float(abs(x-y).mean()),
                             magnitude=float(abs(x).mean()), measured=float(abs(y).mean()),
                             p90=float(np.quantile(abs(x), .9)), measured_p90=float(np.quantile(abs(y), .9))))
    averages = {}
    for method in (*REFS, TAPER):
        subset = [r for r in rows if r["predictor"] == method]
        averages[method] = {key.removesuffix("_deg_s"): float(np.mean([row[key] for row in subset]))
                            for key in ("rmse_deg_s", "mae_deg_s", "magnitude", "measured", "p90", "measured_p90")}
    contrasts = {name: frame_study.paired(rows, name, TAPER) for name in REFS}
    return rows, dict(averages=averages, subjects=len(units), samples=sum(len(u[-1]) for u in units.values()),
                      unit="pair" if label == "Pairs" else "fly", contrasts=contrasts,
                      lower_all=all(contrasts[name]["lower_both"] for name in (ZERO, FIXED)),
                      scale=muscle_study.magnitude(averages[TAPER]), hashes=fingerprints)


def replay(folder):
    folder = Path(folder)
    rows, groups, averages = [], {}, {}
    loaders = {"Chen": lambda f: treadmill(f, False), "Aymanns": lambda f: treadmill(f, True),
               "Running": running, "Pairs": pairs}
    for label, load in loaders.items():
        part, block = summarize(label, load(folder))
        rows.extend(part)
        groups[label] = block
        averages.update({label+" "+k: v for k, v in block["averages"].items()})
    return dict(cohort="taper-test", primary=TAPER, groups=groups, rows=rows, averages=averages,
                unit="fly or pair within study", graph_sha256=cord.SHA, protocol_sha256=steering.digest(PLAN),
                original_locks={k: steering.digest(v) for k, v in LOCKS.items()},
                source="Reanalysis of Chen and Aymanns poses (CC0), the Ispizua et al. preprint "
                       "(doi:10.64898/2026.05.03.722293, local recordings only) and BANC v888 (CC BY 4.0).",
                assumptions="Retrospective. Absolute foot-derived forward speed approximates planar speed. "
                            "The constant-size reference uses the entire prediction trace. No outcomes enter the rules.")


def markdown(result):
    lines = ["# Applying the speed rule to leg forecasts", "", result["source"], "", result["assumptions"], "",
             "Mean RMSE / MAE in °/s at 150 ms. Each fly or pair counts equally in its own study.", "",
             "| Study | Units | Zero | Tapered static | Tapered dynamic | Original dynamic | Travel | Constant |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for label, group in result["groups"].items():
        row = [label, str(group["subjects"])]
        for method in (ZERO, FIXED, TAPER, DYNAMIC, travel.GATED, CONSTANT):
            m = group["averages"][method]
            row.append(f'{m["rmse"]:.4f} / {m["mae"]:.4f}')
        lines.append("| "+" | ".join(row)+" |")
    lines += ["", "## Size and controls", ""]
    for label, group in result["groups"].items():
        scale = group["scale"]["ratios"]
        matched = group["contrasts"][CONSTANT]["wins"]
        lines.append(f'- {label} reached {scale["magnitude"]:.1%} of measured mean absolute yaw and '
                     f'{scale["p90"]:.1%} of the 90th percentile. Both errors improved over the size-matched '
                     f'constant for {matched}/{group["subjects"]} units.')
    return "\n".join(lines+["", "The JSON preserves all paired intervals and separate reference comparisons.", ""])
