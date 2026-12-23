"""DNa01 update experiment. Freeze forecasts before scoring any yaw (docs/FRAME-PLAN.md)."""
import json

import numpy as np
from scipy.signal import lfilter

from digitalfly import compare, forecast_controls as controls, motor_study, synchronized as sync, transfer, unseen, vnc
from digitalfly.neural import cord

PLAN = vnc.ROOT / "docs/FRAME-PLAN.md"
PRIMARY = "Frame VNC + motion"
STATIC = "Frame static + motion"
SHIFT = "Frame VNC + shifted motion"
FUTURE = "Retrospective only"
GAIN = "Old VNC + gain correction"
NO_GATE = "Frame VNC without motion"
NO_CUTOFF = "Frame VNC without cutoff"
# Localized from the second registered image stacks. Reuse each animal's camera crop.
SECOND = {
    "170516_fly1_1415": (((82, 109), (194, 93)), sync.TRIALS["170516_fly1_1410"][1]),
    "170516_fly2_1605": (((97, 89), (192, 117)), sync.TRIALS["170516_fly2_1600"][1]),
    "170523_fly3_1351": (((49, 65), (223, 69)), sync.TRIALS["170523_fly3_1346"][1]),
    "170523_fly4_1503": (((50, 108), (209, 92)), sync.TRIALS["170523_fly4_1458"][1]),
}


def changes(ratio, observed):
    """Latest relative change, age on the 10 ms grid, and a separate noncausal control."""
    if (ratio.ndim != 2 or ratio.shape[1] != 2 or len(ratio) < 3 or not np.isfinite(ratio).all()
            or np.min(ratio) <= 0 or observed.ndim != 1 or len(observed) <= 50
            or observed.dtype.kind not in "iu" or not np.isin(np.diff(observed), [0, 1]).all()
            or observed[0] < 0 or observed[-1] >= len(ratio)):
        raise ValueError("Expected positive bilateral ratios and consecutive frame indices.")
    level = np.log(ratio[:, 1])-np.log(ratio[:, 0])
    delta = 100*np.diff(level, prepend=level[0])
    tick = np.arange(len(observed))
    updates = np.r_[True, np.diff(observed) != 0]
    age = tick - np.maximum.accumulate(tick*updates)
    later = np.r_[delta[2:], 0., 0.][observed]
    return delta[observed], age, later


def forecast(ratio, observed, contrast, speed, kernel):
    delta, age, later = changes(ratio, observed)
    if (speed.shape != (len(delta), 3) or contrast.shape != delta.shape
            or kernel.ndim != 2 or kernel.shape[1] != 6 or not np.isfinite(kernel).all()
            or kernel.sum() <= 1.e-8):
        raise ValueError("Inconsistent signal lengths or DNa01 kernel.")
    gains = sync.motion_gains(speed)
    # Same temporal filter as the original inhibition, interpreted as movement confidence.
    moving = ((1.-gains[:, :3])/.4).mean(axis=1)
    old = sync.predict(contrast, gains, kernel)
    adapted = transfer.adapted(contrast[None, :])[0]
    soft = unseen.shrink(adapted)
    pools = np.column_stack([lfilter(h, [1.], soft) for h in kernel.T])
    inhibited = (pools*gains).sum(axis=1)
    steady = float(kernel.sum())
    def dynamic(signal):
        return lfilter(kernel.sum(axis=1)/steady, [1.], signal)
    def command(raw, factor=1., lag=15):
        bounded = cord.LIMIT*np.tanh(raw/cord.LIMIT)*factor
        return bounded[50-lag:len(raw)-lag]

    filtered = dynamic(delta)
    fresh = age < 10
    gate = moving*fresh
    retrospective = dynamic(later)
    result = {
        sync.ZERO: old[sync.ZERO], sync.STATIC: old[sync.STATIC],
        sync.DYNAMIC: old[sync.DYNAMIC], sync.PRIMARY: old[sync.PRIMARY],
        sync.SHIFT: old[sync.SHIFT], sync.MEAN: old[sync.MEAN],
        GAIN: command(inhibited/steady), PRIMARY: command(filtered, gate),
        STATIC: command(delta, gate), NO_GATE: command(filtered, fresh),
        SHIFT: command(filtered, fresh*np.roll(moving, len(moving)//2)),
        NO_CUTOFF: command(filtered, moving),
        "Frame VNC reversed": command(-filtered, gate),
        "Frame VNC 160 ms": command(filtered, gate, 16),
        FUTURE: command(retrospective, gate*(observed < len(ratio)-2)),
    }
    stages = {"raw calcium contrast": contrast, "adapted contrast": adapted, "after threshold": soft,
              "after cord": pools.sum(axis=1), "after inhibition": inhibited,
              "after saturation": cord.LIMIT*np.tanh(inhibited/cord.LIMIT),
              "frame change": delta, "normalized cord": filtered,
              "movement confidence": moving, "fresh": fresh.astype(float)}
    return result, {key: value[35:-15] for key, value in stages.items()}


def prepare(inputs, kernel):
    epoch, grid, contrast, speed, summary, (ratio, observed) = inputs
    predictions, stages = forecast(ratio, observed, contrast, speed, kernel)
    meta = dict(summary, predictions={key: sync.fingerprint(val) for key, val in predictions.items()},
                grid_sha256=sync.fingerprint(grid[50:]), ratio_sha256=sync.fingerprint(ratio),
                observed_sha256=sync.fingerprint(observed))
    return meta, epoch, grid[50:], predictions, stages


def freeze(folder, development=False):
    records = {r["name"]: r for r in json.loads(sync.MANIFEST.read_text())}
    h = sync.leg_kernel()
    trials = {}
    layout = sync.TRIALS if development else SECOND
    for name in layout:
        path = folder/(name+".zip")
        if not path.is_file():
            raise ValueError(f"Missing {path.name}. Run scripts/fetch_recording.py {path.name}.")
        sha = sync.steering.digest(path)
        if sha != records[path.name]["sha256"]:
            raise ValueError(f"Unexpected archive checksum for {path.name}.")
        inputs = sync.observations(path, layout)
        trial = prepare(inputs, h)
        if panel := controls.current():
            delta, age, _ = changes(*inputs[-1])
            gains = sync.motion_gains(inputs[3])
            panel.inputs[name] = delta, ((1.-gains[:, :3])/.4).mean(axis=1)*(age < 10)
        trial[0]["archive_sha256"] = sha
        trials[path] = trial
    return trials


def errors(yaw, pred):
    """Additive contributions to the change in MAE versus zero. Each denominator is the entire trial."""
    if (yaw.ndim != 1 or not len(yaw) or yaw.shape != pred.shape
            or not np.isfinite([yaw, pred]).all()):
        raise ValueError("Expected paired, finite forecast and yaw samples.")
    cost = abs(yaw-pred)-abs(yaw)
    matched = pred*yaw > 0
    def share(mask):
        return float(cost[mask].sum()/len(yaw))
    return dict(still=share(yaw == 0), opposite=share(pred*yaw < 0),
                overshoot=share(matched & (cost > 0)), correct=share(matched & (cost <= 0)),
                below_ten=share(abs(yaw) < 10), larger=share(abs(yaw) >= 10))


def paired(rows, reference, challenger=PRIMARY):
    def index(method):
        return {row["source"]: row for row in rows if row["predictor"] == method}
    a, b = index(challenger), index(reference)
    if not a or a.keys() != b.keys() or any(a[k]["samples"] != b[k]["samples"] for k in a):
        raise ValueError("Expected matching fly identities and sample counts.")
    deltas = {}
    for key in ("rmse", "mae"):
        field = key+"_deg_s"
        deltas[key] = np.array([a[k][field]-b[k][field] for k in a])
    return dict(**{k: motor_study.paired_delta(v) for k, v in deltas.items()},
                wins=int(((deltas["rmse"] < 0) & (deltas["mae"] < 0)).sum()),
                lower_both=all(bool(v.mean() < 0) for v in deltas.values()))


def analyze(name, grid, predictions, stages, times, velocity, half=.05, offset=0.):
    keep, y = sync.target(times, velocity, grid+offset, half)
    values = {key: x[keep] for key, x in stages.items()}
    means = {key: float(abs(x).mean()) for key, x in values.items()}
    rows = []
    for method, raw in predictions.items():
        pred = raw[keep]
        rows.append(dict(source=name, predictor=method, samples=len(y), active_fraction=float(np.mean(pred != 0)),
                         predicted_magnitude=float(abs(pred).mean()), **compare._turn_score(y, pred), **errors(y, pred)))
    moving = values["movement confidence"]
    for key, mask in (("still", y == 0), ("small", abs(y) < 10), ("large", abs(y) >= 10)):
        if mask.any():
            means[key+"_confidence"] = float(moving[mask].mean())
        means[key+"_fraction"] = float(mask.mean())
    means["yaw_magnitude"] = float(abs(y).mean())
    return rows, means, sync.fingerprint(y)


def score(trials, development=False):
    expected = sync.TRIALS if development else SECOND
    if len(trials) != 4 or {path.stem for path in trials} != set(expected):
        raise ValueError("The comparison requires the four predeclared sessions.")
    groups = {key: [] for key in ("primary", "earlier", "later", "50 ms", "host")}
    records = []
    for path, (meta, epoch, grid, bank, stages) in trials.items():
        if (sync.fingerprint(grid) != meta["grid_sha256"] or
                {k: sync.fingerprint(v) for k, v in bank.items()} != meta["predictions"]):
            raise ValueError("Predictions or clock changed after freezing.")
        stamps, velocity = sync.ball(path, epoch)
        t = sync.sample_clock(stamps)
        for case, clock, half, offset in (("primary", t, .05, 0.), ("earlier", t, .05, -.1),
                                           ("later", t, .05, .1), ("50 ms", t, .025, 0.), ("host", stamps, .05, 0.)):
            rows, means, yaw_sha = analyze(path.stem, grid, bank, stages, clock, velocity, half, offset)
            groups[case].extend(rows)
            if case == "primary":
                if panel := controls.current():
                    from digitalfly.forecast_descending import imaging
                    keep, y = sync.target(t, velocity, grid, half)
                    imaging(panel, path.stem, keep, y, bank)
                records.append(dict(meta, stages=means, yaw_sha256=yaw_sha, scored=rows[0]["samples"]))
    rows = groups.pop("primary")
    averages = {}
    for method in dict.fromkeys(row["predictor"] for row in rows):
        subset = [r for r in rows if r["predictor"] == method]
        summary = {k.removesuffix("_deg_s"): float(np.mean([r[k] for r in subset]))
                   for k in ("rmse_deg_s", "mae_deg_s", "predicted_magnitude", "active_fraction", "still", "opposite",
                             "overshoot", "correct", "below_ten", "larger")}
        averages[method] = dict(summary, vs_zero=paired(rows, sync.ZERO, method), primary_minus=paired(rows, method))
    stages = {k: float(np.mean([r["stages"][k] for r in records]))
              for k in sorted(set.intersection(*(set(r["stages"]) for r in records)))}
    return dict(cohort="frame-development" if development else "frame-test", primary=PRIMARY,
                source="Ramdya, DNa01 neurons, doi:10.7910/DVN/ITSOAQ, CC0 1.0",
                graph_sha256=cord.SHA, protocol_sha256=sync.steering.digest(PLAN),
                clock_sha256=sync.steering.digest(sync.CLOCK), recordings=records, rows=rows, averages=averages,
                stages=stages, sensitivity={k: paired(v, sync.ZERO) for k, v in groups.items()},
                assumptions="Log calcium changes in assumed Hz. Three leg motion regions, no measured contacts. "
                            "Shifted and retrospective controls use future observations. No fitting.")


def markdown(result):
    dev = result["cohort"] == "frame-development"
    cohort = "Earlier sessions, used in design" if dev else "Second sessions, same four flies"
    lines = ["# DNa01 frame updates", "", cohort+". "+result["source"], "", result["assumptions"], "",
             "Equal weight per fly, lower errors in °/s are better. All windows count, including predictions of zero.",
             "", "| Method | RMSE | MAE | Mean absolute prediction | Nonzero | Wins on both vs zero |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for key, v in result["averages"].items():
        wins = "—" if key == sync.ZERO else f'{v["vs_zero"]["wins"]}/4'
        lines.append(f'| {key} | {v["rmse"]:.5f} | {v["mae"]:.5f} | {v["predicted_magnitude"]:.3f} | '
                     f'{v["active_fraction"]:.1%} | {wins} |')
    lines.extend(["", "## Frame VNC with motion minus zero", ""])
    summary = result["averages"][PRIMARY]["vs_zero"]
    for metric in ("rmse", "mae"):
        d = summary[metric]
        lo, hi = d["interval"]
        lines.append(f'- {metric.upper()} {d["change"]:+.5f}°/s, descriptive 95% interval [{lo:+.5f}, {hi:+.5f}]')
    lines += ["", "## Per fly", "", "| Recording | Seconds | RMSE change | MAE change |", "| --- | ---: | ---: | ---: |"]
    for record in result["recordings"]:
        name = record["source"]
        rows = {row["predictor"]: row for row in result["rows"] if row["source"] == name}
        p, z = rows[PRIMARY], rows[sync.ZERO]
        lines.append(f'| {name} | {p["samples"]/100:.2f} | {p["rmse_deg_s"]-z["rmse_deg_s"]:+.5f} | '
                     f'{p["mae_deg_s"]-z["mae_deg_s"]:+.5f} |')
    lines += ["", "## Old readout", ""]
    for key in ("raw calcium contrast", "adapted contrast", "after threshold", "after cord",
                "after inhibition", "after saturation", "yaw_magnitude"):
        lines.append(f'- {key.replace("_", " ")} · {result["stages"][key]:.4f}')
    lines += ["", "Absolute magnitudes start in fluorescence percentage points, treated as Hz by assumption. "
              "The output assumes one degree per spike. The camera measures changes in a leg silhouette.", "",
              "## Timing checks", "", "Changes from zero using the same predictions. Earlier and later move the "
              "target by 100 ms. Host uses the uncorrected batched timestamps.", ""]
    for key, v in result["sensitivity"].items():
        lines.append(f'- {key} — RMSE {v["rmse"]["change"]:+.5f}, MAE {v["mae"]["change"]:+.5f}°/s')
    return "\n".join(lines)+"\n"
