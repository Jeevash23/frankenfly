"""Locked 150 ms comparison using Chen et al. 2023 camera-clock ascending neurons."""
import csv
import json
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

from digitalfly import afferents, forecast_controls as controls, frame_study, steering, synchronized, vnc

PLAN = vnc.ROOT / "docs/PHASE-PLAN.md"
PAIRS = {"SS51046": (0, 1), "SS34574": (0, 1), "SS29893": (2, 3),
         "SS41806": (0, 1), "SS44270": (0, 1), "SS31219": (0, 1),
         "SS51017": (0, 1), "SS51021": (0, 1), "SS29621": (0, 1)}
FOLLOW = {"SS36118": (3, 4), "SS38592": (3, 4), "SS31480": (0, 2),
          "SS46233": (0, 1), "SS41815": (0, 1)}
AGREEMENT = vnc.ROOT / "docs/AGREEMENT-PLAN.md"
DYNAMIC = "Phase VNC"
STATIC = "Matched static"
ZERO = "Zero"
LEGS = ("LF", "LM", "LH", "RF", "RM", "RH")
ANGLES = ("th_ti", "th_fe", "pitch", "roll")
HZ = 30


def camera_hz(line):
    return 20 if line == "SS36118" else HZ


def path_for(folder, line):
    name = f"chen2023-{line}.csv"
    path = Path(folder)/name
    records = json.loads(synchronized.MANIFEST.read_text())
    record = next((r for r in records if r["name"] == name), None)
    if (not record or not path.is_file() or path.stat().st_size != record["bytes"]
            or steering.digest(path) != record["sha256"]):
        raise ValueError(f"Missing or mismatched {name}. Use scripts/fetch_recording.py.")
    return path


def table(path, line, target=False, *, pair=None, hz=None):
    """Parse only selected numeric fields. No regressors, behavior tags or velocities in predictor mode."""
    with path.open() as f:
        header = next(csv.reader(f))
    keys = ["Date", "Fly", "Trial", "ROI", "Frame_times"]
    signals = (["Yaw"] if target else
               ["dFF"] + [f"Angle {leg}_leg {angle}" for leg in LEGS for angle in ANGLES])
    data = np.loadtxt(path, delimiter=",", skiprows=1, usecols=[header.index(k) for k in keys+signals])
    ids = np.unique(data[:, :2], axis=0)
    if len(ids) != 1 or not np.isfinite(data).all():
        raise ValueError(f"Check identities and missing values in {line}.")
    result = {}
    a, b = (PAIRS | FOLLOW)[line] if pair is None else pair
    hz = camera_hz(line) if hz is None else hz
    if a == b or hz not in (20, 30):
        raise ValueError("Expected two distinct regions and a supported camera rate.")
    for trial in np.unique(data[:, 2]):
        group = data[data[:, 2] == trial]
        left, right = [group[group[:, 3] == roi, 4:] for roi in (a, b)]
        if (len(left) < 90 or not np.array_equal(left[:, 0], right[:, 0])
                or np.max(abs(np.diff(left[:, 0])-1/hz)) > .003):
            raise ValueError(f"Check camera timestamps and paired regions in {line} trial {trial}.")
        name = (line, *map(int, ids[0]), int(trial))
        if target:
            if not np.array_equal(left[:, 1], right[:, 1]):
                raise ValueError("Duplicated optical flow must agree across regions.")
            result[name] = 360*left[:, 1]
        else:
            if not np.array_equal(left[:, 2:], right[:, 2:]):
                raise ValueError("Duplicated pose must agree across regions.")
            result[name] = left[:, 2:].reshape(-1, 6, len(ANGLES)), right[:, 1]-left[:, 1]
    return result


def normalized(h):
    # A constant unit input from each class contributes half the steady output in each leg.
    gains = h.sum(0).reshape(6, 2, 6).sum(2)
    if not np.isfinite(gains).all() or (gains <= 1.e-8).any():
        raise ValueError("Every pool needs both position and direction support.")
    return h / (2*np.repeat(gains, 6, axis=1))


def activity(angles, hz=HZ):
    if angles.ndim != 3 or angles.shape[1:] != (6, 4) or len(angles) < 90 or not np.isfinite(angles).all():
        raise ValueError("Expected six legs with four tracked angles each.")
    v = np.diff(angles, axis=0, prepend=angles[:1])*hz
    # Position relative to an adapting center. Both directions drive the pooled hook channel.
    decay = np.exp(-1/(hz*.25))
    displacement = lfilter([1.], [1., -decay], v[:, :, 0]/hz, axis=0)
    speed = v[:, :, 0]
    position = np.tanh(abs(displacement)/.5)
    movement = np.tanh(abs(speed)/15.)
    proximal = np.tanh(np.linalg.norm(v[:, :, 1:], axis=2)/20.)
    # Phase-plane estimate at an assumed 8 Hz. Fade near rest where phase is undefined.
    quadrature = speed/(2*np.pi*8)
    phase = np.arctan2(quadrature, displacement)
    cycle = np.sin(phase)*np.tanh(np.hypot(displacement, quadrature)/.15)
    return position, movement, proximal, cycle


def propagate(x, h):
    """Exactly the substepped linear network response, truncated after 1.6 seconds."""
    out = np.zeros((len(x), 6))
    for pool, channel in zip(*np.nonzero(abs(h).max(0) > 0)):
        out[:, pool] += lfilter(h[:, pool, channel], [1.], x[:, channel])
    return out


def motor_state(drive, cycle, hz=HZ):
    """Assumed additional motor persistence, ranging from 20 to 60 ms."""
    beta = np.exp(-1/(hz*(.04 + .02*cycle)))
    result = np.empty_like(drive)
    state = np.zeros(6)
    for i in range(len(drive)):
        state = drive[i] + beta[i]*(state-drive[i])
        result[i] = state
    return result


def command(pools, gate):
    outside = pools[:, :3].mean(1) - pools[:, 3:].mean(1)
    return 25*np.tanh(3*outside)*gate


def forecast(angles, contrast, h, cut, hz=HZ, *, capture=None):
    position, movement, proximal, cycle = activity(angles, hz)
    if contrast.shape != (len(angles),) or not np.isfinite(contrast).all():
        raise ValueError("Use synchronized paired neural observations.")
    # Require mid/hind movement to avoid treating isolated foreleg grooming as locomotion.
    walking = np.minimum(1., 2*movement[:, [1, 2, 4, 5]].mean(1))
    delta = np.zeros_like(contrast)
    guard = hz//10
    delta[2*guard:] = contrast[guard:-guard]-contrast[:-2*guard]
    neural = np.tanh(delta/15.)
    gate = walking*(.8+.2*abs(neural))
    feedback = np.column_stack((position, movement*(1-.4*cycle)))
    direct = .25*proximal
    if capture is not None:
        capture.update(feedback=feedback, direct=direct, cycle=cycle, gate=gate, direction=neural, hz=hz)
    drive = direct + .75*propagate(feedback, h)
    steady = direct + .75*(feedback @ h.sum(0).T)
    pools = motor_state(drive, cycle, hz)
    neutral = np.zeros_like(cycle)
    absent = direct + .75*propagate(np.column_stack((position, movement)), h)
    nonrec = direct + .75*propagate(feedback, cut)
    return {
        ZERO: np.zeros_like(contrast),
        DYNAMIC: command(pools, gate),
        STATIC: command(steady, gate),
        "No sensory projection": command(motor_state(proximal, cycle, hz), gate),
        "No phase": command(motor_state(absent, neutral, hz), gate),
        "No recurrence": command(motor_state(nonrec, cycle, hz), gate),
        "No motor memory": command(drive, gate),
        "Steady cord + phase memory": command(motor_state(steady, cycle, hz), gate),
        "Simple filter": command(motor_state(steady, neutral, hz), gate),
        "No calcium": command(pools, walking),
        "Shifted calcium": command(pools, walking*(.8+.2*abs(np.roll(neural, len(neural)//2)))),
        "Neural only": 25*neural,
        "Reversed neural only": -25*neural,
    }


def trial_name(key):
    return "-".join(map(str, key))


def agreement(pred):
    """Require a matching neural direction. Keep all scored samples, including abstentions."""
    neural = pred["Neural only"]
    result = {k: np.where(x*neural > 0., x, 0.) for k, x in pred.items()
              if k not in ("Neural only", "Reversed neural only", "No calcium", "Shifted calcium")}
    result["Neural only"] = neural
    result["No calcium"] = pred["No calcium"]
    for key in (DYNAMIC, STATIC):
        result["Ungated "+key] = pred[key]
    dyn = pred[DYNAMIC]
    result["Opposite direction gate"] = np.where(dyn*neural < 0., dyn, 0.)
    shifted = np.roll(neural, len(neural)//2)
    result["Shifted direction gate"] = np.where(dyn*shifted > 0., dyn, 0.)
    return result


def freeze(folder, follow=False):
    bank = {}
    trials = {}
    seen = set()
    for line in (FOLLOW if follow else PAIRS):
        hz = camera_hz(line)
        if hz not in bank:
            bank[hz] = (normalized(afferents.kernel(hz=hz)), normalized(afferents.kernel(False, hz)))
        h, cut = bank[hz]
        parts = table(path_for(folder, line), line)
        identity = next(iter(parts))[1:3]
        if identity in seen:
            raise ValueError("Repeated fly identity across recording sets.")
        seen.add(identity)
        for key, values in parts.items():
            panel = controls.current()
            capture = panel.inputs.setdefault(trial_name(key), {}) if panel is not None else None
            pred = forecast(*values, h, cut, hz, capture=capture)
            trials[trial_name(key)] = agreement(pred) if follow else pred
    return trials


def hashes(trials):
    return {key: {k: synchronized.fingerprint(v) for k, v in pred.items()} for key, pred in trials.items()}


def windows(yaw, offset=0, hz=HZ):
    """The value at frame j averages [j, j+1). Center the target 150 ms after the input."""
    if hz not in (20, 30) or offset not in (-1, 0, 1) or yaw.ndim != 1 or len(yaw) < 90 or not np.isfinite(yaw).all():
        raise ValueError("Expected a complete trial and at most one frame of sensitivity offset.")
    width = hz//10
    i = np.arange(2*hz, len(yaw)-(2*width-1)-max(offset, 0))
    y = np.mean(yaw[i[:, None]+np.arange(width, 2*width)+offset], 1)
    quiet = np.max(abs(yaw[i[:, None]-np.arange(1, width+1)]), 1) < 10.
    return i, y, quiet


def measurements(source, y, predicted, quiet):
    rows = []
    onset = quiet & (abs(y) >= 30)
    for name, x in predicted.items():
        if x.shape != y.shape or not np.isfinite(x).all():
            raise ValueError("Mismatched trial arrays.")
        error = x-y
        rows.append(dict(source=source, predictor=name, samples=len(y),
                         rmse_deg_s=float(np.sqrt(np.mean(error**2))), mae_deg_s=float(abs(error).mean()),
                         magnitude=float(abs(x).mean()), measured=float(abs(y).mean()),
                         quiet_windows=int(quiet.sum()), onset_windows=int(onset.sum()),
                         onset_mae=float(abs(error[onset]).mean()) if onset.any() else None,
                         onset_correct=int((x[onset]*y[onset] > 0).sum()),
                         **frame_study.errors(y, x)))
    return rows


def summarize(rows):
    return {key: {field.removesuffix("_deg_s"): float(np.mean([r[field] for r in rows if r["predictor"] == key]))
                  for field in ("rmse_deg_s", "mae_deg_s", "magnitude", "measured", "opposite", "below_ten", "larger")}
            for key in dict.fromkeys(r["predictor"] for r in rows)}


def comparison(rows):
    pairs = {key: frame_study.paired(rows, key, DYNAMIC) for key in (ZERO, STATIC)}
    return dict(pairs=pairs, lower_all=all(p["lower_both"] for p in pairs.values()))


def score(folder, trials, follow=False):
    cohort = FOLLOW if follow else PAIRS
    locked = hashes(trials)
    plan = AGREEMENT if follow else PLAN
    lock = plan.with_name(plan.name.replace("-PLAN.md", "-FORECASTS.json"))
    if json.loads(lock.read_text()) != dict(plan=steering.digest(plan), cord=afferents.cord.SHA,
                                           afferents=afferents.SHA, hashes=locked):
        raise ValueError("Phase forecasts or plan changed. Refusing to load yaw.")
    targets = {}
    for line in cohort:
        targets.update({trial_name(k): v for k, v in table(path_for(folder, line), line, True).items()})
    if targets.keys() != trials.keys():
        raise ValueError("All frozen trials must match the target set.")
    rows, checks = [], {}
    for offset in (0, -1, 1):
        current = []
        for line in cohort:
            chunks = []
            for key, yaw in targets.items():
                if not key.startswith(line+"-"):
                    continue
                i, y, quiet = windows(yaw, offset, camera_hz(line))
                if any(x.shape != yaw.shape for x in trials[key].values()):
                    raise ValueError("Incomplete prediction series.")
                if offset == 0 and (panel := controls.current()):
                    from digitalfly import forecast_sensory
                    forecast_sensory.score(panel, line, key, i, y, trials[key])
                chunks.append((y, quiet, {name: x[i] for name, x in trials[key].items()}))
            y = np.concatenate([q[0] for q in chunks])
            quiet = np.concatenate([q[1] for q in chunks])
            preds = {k: np.concatenate([q[2][k] for q in chunks]) for k in chunks[0][2]}
            current.extend(measurements(line, y, preds, quiet))
        if offset == 0:
            rows = current
        else:
            checks[str(offset)] = comparison(current)
    primary = comparison(rows)
    averages = summarize(rows)
    for key in averages:
        averages[key]["dynamic_minus"] = frame_study.paired(rows, key, DYNAMIC)
    return dict(cohort="phase-agreement" if follow else "phase-test", primary=DYNAMIC, **primary, averages=averages, rows=rows,
                trials=len(trials), graph_sha256=afferents.cord.SHA, predictions_sha256=locked,
                target_sha256={k: synchronized.fingerprint(v) for k, v in targets.items()},
                omit={line: comparison([r for r in rows if r["source"] != line]) for line in cohort},
                examples=None if follow else comparison([r for r in rows if r["source"] in list(PAIRS)[:3]]),
                sensitivity=checks, protocol_sha256=steering.digest(AGREEMENT if follow else PLAN), afferents_sha256=afferents.SHA,
                source="Chen et al. 2023, doi:10.7910/DVN/MR7CH8 v1.0 CC0. BANC v888 CC BY 4.0.",
                assumptions=("Direction agreement required. " if follow else "") +
                "Tracked angles drive simulated afferents and estimated phase. "
                "Ascending fluorescence modulates confidence. No measured force or DNa02. "
                "Inputs preprocessed offline. Shifted calcium is a noncausal control.")


def markdown(result):
    title = "Bilateral DNa02" if result["cohort"] == "phase-identified" else "Sensory phase"
    if result["cohort"] == "phase-agreement":
        title = "Sensory phase with direction agreement"
    lines = [f"# {title} replay at 150 ms", "", result["source"], "", result["assumptions"], "",
             "Both errors must be lower than both baselines. Criterion "+("met." if result["lower_all"] else "missed."),
             "", "Equal animal means in degrees/s. Lower errors are better.", "",
             "| Method | RMSE | MAE | Mean absolute speed |", "| --- | ---: | ---: | ---: |"]
    for name, v in result["averages"].items():
        lines.append(f'| {name} | {v["rmse"]:.5f} | {v["mae"]:.5f} | {v["magnitude"]:.5f} |')
    lines += ["", "Paired differences are dynamic minus comparator. Descriptive 95% intervals resample animals.", ""]
    for name, pair in result["pairs"].items():
        fields = []
        for k in ("rmse", "mae"):
            lo, hi = pair[k]["interval"]
            fields.append(f'{k.upper()} {pair[k]["change"]:+.5f} [{lo:+.5f}, {hi:+.5f}]')
        lines.append(f'- {name} — {", ".join(fields)}. Both lower in {pair["wins"]}/{pair["rmse"]["n"]}.')
    return "\n".join(lines)+"\n"


def identified(folder):
    """Secondary development-only 100 Hz DNa02 comparison, with no invented leg data."""
    from digitalfly import transfer
    from digitalfly.neural import cord
    h = transfer.response(cord.Cord(cord.load()))
    rows, sources = [], []
    for number in ("08", "12", "13", "14"):
        pair = steering.read_pair(Path(folder)/f"rayshubskiy2025-a2_d_{number}.mat")
        sources.append(pair["info"])
        panel = controls.current()
        if panel:
            events, local = np.hstack([np.stack(block) for block in panel.inputs.pop(pair["info"]["source"])])
        edges = np.flatnonzero(np.diff(np.r_[False, pair["valid"], False]))
        parts = []
        for lo, hi in edges.reshape(-1, 2):
            if hi-lo <= 70:
                continue
            rate = pair["rates"]["DNa02_R", 15.] - pair["rates"]["DNa02_L", 15.]
            x = transfer.adapted(rate[None, lo:hi])[0]
            t = np.arange(50, len(x)-19)
            y = np.mean(pair["yaw"][lo+t[:, None]+np.arange(10, 20)], axis=1)
            parts.append(np.stack((y, 25*np.tanh(x[t]/25.), 25*np.tanh(lfilter(h, [1.], x)[t]/25.))))
            if panel:
                from digitalfly.forecast_descending import recorded
                recorded(panel, number, rate[lo:hi], pair["yaw"][lo:hi], {transfer.DYNAMIC: parts[-1][2]},
                         events[lo:hi], local[lo:hi], issue=t, target=y)
        if not parts:
            raise ValueError("No complete unstimulated DNa02 segment.")
        y, steady, dyn = np.hstack(parts)
        for label, x in ((ZERO, y*0), ("DNa02 steady", steady), ("DNa02 dynamic", dyn)):
            rows.append(dict(source=number, predictor=label, samples=len(y), magnitude=float(abs(x).mean()),
                             measured=float(abs(y).mean()), mae_deg_s=float(abs(y-x).mean()),
                             rmse_deg_s=float(np.mean((y-x)**2)**.5), **frame_study.errors(y, x)))
    pairs = {k: frame_study.paired(rows, k, "DNa02 dynamic") for k in (ZERO, "DNa02 steady")}
    return dict(cohort="phase-identified", primary="DNa02 dynamic", averages=summarize(rows),
                source="Rayshubskiy et al., doi:10.7910/DVN/0NCLP1. Four earlier bilateral DNa02 flies.",
                protocol_sha256=steering.digest(PLAN), graph_sha256=cord.SHA, recordings=sources, rows=rows,
                pairs=pairs, lower_all=all(p["lower_both"] for p in pairs.values()),
                assumptions="Development replay only. Smoothed detected spikes, inferred right-positive yaw. "
                            "DNa02 contrast only. No joint tracking or sensory pathway validation.")
