"""Offline steering analyses. All fitted settings are optional and separate from the live simulation."""
import csv
import hashlib
import json
from pathlib import Path
import numpy as np

from digitalfly import compare
from digitalfly.api.models import ConnectomeParameters, Interventions, SensorState
from digitalfly.neural.connectome import ConnectomeCircuit


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def rate_features(pair):
    """Pool the two sides for calibration, preserving the left and right means for diagnostics."""
    if pair.ndim != 2 or pair.shape[1] != 2 or len(pair) < 100 or not np.isfinite(pair).all() or pair.min() < 0:
        raise ValueError("Expected at least 100 pairs of finite nonnegative rates.")
    return dict(mean=float(pair.mean()), p99=float(np.percentile(pair, 99)), sides=pair.mean(axis=0).tolist())


def mismatch(candidate, target):
    """Match typical and high rates without making a single outlier the objective."""
    return float(sum((np.log1p(candidate[k]) - np.log1p(target[k]))**2 for k in ("mean", "p99")))


def sensory_replay(run):
    path = Path(run) / "telemetry.csv"
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    if not 601 <= len(rows) <= 30001:
        raise ValueError("Give a recorded run of 6 to 300 seconds for the sensory replay.")
    try:
        t, l, r = np.array([[float(row[k]) for k in ("time_s", "sensor_l", "sensor_r")] for row in rows]).T
    except (ValueError, KeyError, TypeError):
        raise ValueError("Expected recorded time and both sensor channels.") from None
    if not np.allclose(np.diff(t), .01) or not np.all((np.minimum(l, r) >= 0) & (np.maximum(l, r) <= 1)):
        raise ValueError("Calibration requires 10 ms samples and sensor values in [0, 1].")
    # Replay exactly the first 6 s on every candidate. Never feed back body motion or target velocity.
    return [SensorState(left=x, right=y) for x, y in zip(l[:600], r[:600])]


def replay_rates(parameters, sensors, seed):
    circuit = ConnectomeCircuit(parameters)
    circuit.reset(seed)
    manip = Interventions()
    rates = []
    for s in sensors:
        circuit.advance(s, manip, dt=.01)
        rates.append(circuit.readout()[:2*len(circuit.readouts)])
    hz = np.asarray(rates) * parameters.spiking.rate_scale_hz
    return {name: rate_features(hz[:, i*2:i*2+2]) for i, (name, _, _) in enumerate(circuit.readouts)}


def calibrate(run, fly, circuit="fafb783-dna02"):
    if circuit not in ("fafb783-dna02", "fafb783-steering-balanced"):
        raise ValueError("Choose the DNa02 or balanced steering circuit.")
    if "a1_a2_d_" in Path(fly).name or "a1_d_" in Path(fly).name:
        raise ValueError("Calibration requires the left and right DNa02 pair.")
    sha = _verified_digest(Path(fly), False)
    sensors = sensory_replay(run)
    data, conversion = compare.rayshubskiy_recording(fly)
    target = rate_features(np.column_stack([data.left, data.right])[data.valid])
    if not target["mean"] or not target["p99"]:
        raise ValueError("Insufficient detected activity to calibrate.")
    table = []
    # Fixed grid and seed. The first row is the simulator default. Selection uses no yaw samples.
    for weight, rate in [(.275, 150)] + [(w, h) for w in (.275, .2, .15) for h in (2, 4, 6, 8, 12, 16, 24)]:
        p = ConnectomeParameters(circuit=circuit, dynamics="spiking",
                                 spiking={"input_rate_hz": rate, "synapse_weight_mv": weight})
        features = replay_rates(p, sensors, 3)
        table.append(dict(input_rate_hz=rate, synapse_weight_mv=weight, rates_hz=features,
                          loss=mismatch(features["DNa02"], target)))
        print(circuit, rate, weight, features["DNa02"], table[-1]["loss"], flush=True)
    best = min(table, key=lambda row: row["loss"])
    return dict(circuit=circuit, circuit_sha256=ConnectomeCircuit(p).data.sha256, seed=3, seconds=6,
                run=Path(run).name, telemetry_sha256=digest(Path(run)/"telemetry.csv"),
                recording=conversion, recording_sha256=sha, target_hz=target, candidates=table, best=best,
                note="Fitted on the development fly's pooled DNa02 mean and p99. Sum of squared log1p differences. "
                     "Fixed sensory replay. Confirm firing and turning in separate closed-loop runs.")


def reference_voltage(voltage, fs):
    """Reproduce the Wilson Lab normalization for whole seconds (MIT, see NOTICE).

    Their reshape uses columns with strided samples. The historical simulator detector
    uses contiguous seconds, linear interpolation and no preliminary detrending.
    """
    from scipy import signal
    v = np.asarray(voltage, dtype=float)
    if v.ndim != 1 or len(v) < fs or len(v) % fs:
        raise ValueError("Reference normalization needs whole seconds of voltage.")
    detrended = sum(signal.detrend(v, bp=np.arange(0, len(v)-1, fs*t))*.5 for t in (120, 30))
    order, cutoff = signal.buttord(100, .05, 3, 30, fs=fs)
    filtered = signal.filtfilt(*signal.butter(order, cutoff, btype="high", fs=fs), detrended)
    scales = []
    for shift in (-fs//2, 0, fs//2):
        columns = np.roll(filtered, shift).reshape(fs, -1)
        scales.append(1.4826 * np.median(abs(columns - np.median(columns, axis=0)), axis=0))
    scale = signal.resample(np.mean(scales, axis=0), len(v))
    if np.any(scale <= 0):
        raise ValueError("Reference normalization produced a nonpositive noise estimate.")
    return (filtered - scale) / scale


def candidates(voltage, fs, minimum, reference=False):
    from scipy.signal import find_peaks
    if not np.isfinite(voltage).all() or voltage.ndim != 1 or fs < 1000:
        raise ValueError("Expected finite voltage and a sampling rate of at least 1 kHz.")
    normalized = (reference_voltage if reference else compare._rolling_voltage)(voltage, fs)
    peaks, props = find_peaks(normalized, height=2.5, wlen=10*fs, prominence=minimum)
    return peaks, props["prominences"]


def spike_quality(indices, fs, duration):
    isi = np.diff(indices) / fs
    return dict(count=len(indices), mean_hz=len(indices)/duration, short_intervals=int((isi < .002).sum()),
                fraction_under_2ms=float((isi < .002).mean()) if len(isi) else None)


def _verified_digest(path, mixed):
    label = "a1_a2_d_" if mixed else "a2_d_"
    numbers = ("01", "02", "03", "04") if mixed else ("08", "12", "13", "14")
    if path.name not in [f"rayshubskiy2025-{label}{num}.mat" for num in numbers]:
        raise ValueError("Choose a named recording matching the required pair in data/recordings/downloads.json.")
    sha = digest(path)
    manifest = Path(__file__).resolve().parents[3] / "data/recordings/downloads.json"
    entry = next((row for row in json.loads(manifest.read_text()) if row["name"] == path.name), None)
    if not entry or entry["sha256"] != sha:
        raise ValueError(f"Verify {path.name} against the published recording manifest.")
    return sha


def read_pair(path, mixed=False, reference=False):
    """Fixed-channel, same-clock recordings. Never infer channel identity from responses."""
    from scipy.io import loadmat
    path = Path(path)
    if reference and not path.name.endswith("a2_d_13.mat"):
        raise ValueError("The reference implementation is bounded to development fly 13.")
    sha = _verified_digest(path, mixed)
    raw = loadmat(path, squeeze_me=True)
    chunks = split_epochs(raw)
    parts = [_read_epoch(chunk, path, sha, mixed, reference) for chunk in chunks]
    return combine_epochs(parts)


def split_epochs(raw):
    """A clock reset starts a new acquisition, never a new animal. Both clocks must agree."""
    t, times = raw["t_ball"], raw["t_ephys"]
    fs, ball = int(raw["ephys_SR"]), int(raw["ball_SR"])
    if fs < 1000 or ball != 100 or len(times) != len(t) * fs // ball:
        raise ValueError("Check paired electrode and ball recording lengths and sample rates.")
    e_edges = np.r_[0, 1 + np.flatnonzero(np.diff(times) <= 0), len(times)]
    b_edges = np.r_[0, 1 + np.flatnonzero(np.diff(t) <= 0), len(t)]
    if not np.array_equal(e_edges * ball, b_edges * fs):
        raise ValueError("Clock resets do not align between electrodes and ball tracking.")
    if len(raw["stim"]) not in (len(times), len(t)):
        raise ValueError("Unknown stimulus length.")
    chunks = []
    for a, b, c, d in zip(e_edges, e_edges[1:], b_edges, b_edges[1:]):
        if b-a < fs or abs(times[a] - t[c]) > 1/ball:
            raise ValueError("An epoch is too short or its clocks are misaligned.")
        chunk = {k: raw[k][a:b] for k in ("ephys_A", "ephys_B", "t_ephys")}
        chunk.update(t_ball=t[c:d], yaw=raw["yaw"][c:d], ephys_SR=fs, ball_SR=ball,
                     stim=raw["stim"][a:b] if len(raw["stim"]) == len(times) else raw["stim"][c:d])
        chunks.append(chunk)
    return chunks


def combine_epochs(parts):
    """Join processed rates, excluding a boundary bin so every scored history is inside one epoch."""
    info = parts[0]["info"]
    durations = [p["info"]["duration_s"] for p in parts]
    info["epoch_seconds"] = durations
    if len(parts) == 1:
        return parts[0]
    valid = np.concatenate([p["valid"] for p in parts])
    valid[np.cumsum([len(p["valid"]) for p in parts])[:-1]] = False
    rates = {key: np.concatenate([p["rates"][key] for p in parts]) for key in parts[0]["rates"]}
    info["duration_s"] = sum(durations)
    info["valid_fraction"] = float(valid.mean())
    for name, channel in info["channels"].items():
        for level in channel:
            stats = [p["info"]["channels"][name][level] for p in parts]
            count = sum(s["count"] for s in stats)
            short = sum(s["short_intervals"] for s in stats)
            total = sum(max(0, s["count"]-1) for s in stats)
            channel[level] = dict(count=count, mean_hz=count/sum(durations), short_intervals=short,
                                  fraction_under_2ms=short/total if total else None,
                                  valid_hz=float(rates[name, float(level)][valid].mean()))
    return dict(info=info, rates=rates, valid=valid, yaw=np.concatenate([p["yaw"] for p in parts]))


def _read_epoch(raw, path, sha, mixed, reference, review=None):
    fs = int(raw["ephys_SR"])
    t = np.asarray(raw["t_ball"], dtype=float)
    times = raw["t_ephys"]
    duration = len(times) / fs
    if (int(raw["ball_SR"]) != 100 or not np.allclose(np.diff(t), .01, atol=1e-5)
            or not np.allclose(np.diff(times), 1/fs, atol=1e-6)
            or any(len(raw[k]) != len(times) for k in ("ephys_A", "ephys_B"))):
        raise ValueError("Check clock spacing and lengths before scoring.")
    stim = np.asarray(raw["stim"]).ravel()
    clock = times if len(stim) == len(times) else t if len(stim) == len(t) else None
    if clock is None or not np.isfinite(stim).all():
        raise ValueError("Unrecognized stimulus clock.")
    valid = ~compare.stimulus_mask(stim, clock, t)
    yaw = np.asarray(raw["yaw"], dtype=float)*compare.RAYSHUBSKIY_YAW_TO_DEG_S
    if yaw.shape != t.shape or not np.isfinite(yaw).all():
        raise ValueError("Invalid yaw samples.")
    info = dict(source=path.name, sha256=sha, duration_s=duration, ephys_hz=fs,
                valid_fraction=float(valid.mean()), channels={})
    traces = {}
    detected = []
    for key, name in zip(["ephys_A", "ephys_B"], ["DNa02_L", "DNa01_L" if mixed else "DNa02_R"]):
        thresholds = (5.75, 7.5, 10.) if name == "DNa01_L" else (7.5, 10., 15.)
        indices, prominences = candidates(raw[key], fs, min(thresholds))
        channel = {}
        for threshold in thresholds:
            spikes = indices[prominences >= threshold]
            series = compare.firing_rate(spikes, fs, t, float(times[0]))
            traces[name, threshold] = series
            channel[str(threshold)] = dict(spike_quality(spikes, fs, duration),
                                           valid_hz=float(series[valid].mean()))
        detected.append(indices[prominences >= (5.75 if name == "DNa01_L" else 15.)])
        if review is not None:
            review(key, detected[-1])
        if reference:
            other, _ = candidates(raw[key], fs, 15., reference=True)
            common = np.intersect1d(other, spikes)
            channel["reference_15"] = dict(spike_quality(other, fs, duration), identical_indices=len(common))
        info["channels"][name] = channel
    from digitalfly import forecast_controls
    if (panel := forecast_controls.current()) and panel.cohort in (
            "cord-paired", "phase-identified", *forecast_controls.FILTERS_ONLY):
        from digitalfly.forecast_descending import paired_events
        paired_events(panel, raw, path, mixed, detected)
    return dict(info=info, valid=valid, yaw=yaw, rates=traces)


def spike_audit(paths):
    """Compare thresholds without using the turning signal to choose events."""
    records = []
    if not paths or len({Path(p).name for p in paths}) != len(paths):
        raise ValueError("Give distinct recordings.")
    for path in paths:
        print("Checking spikes in", Path(path).name, flush=True)
        pair = read_pair(path, reference=Path(path).name.endswith("a2_d_13.mat"))
        records.append(pair["info"])
    return dict(records=records, note="Count and short intervals use the full trace. Valid rates exclude stimulus "
                "and 500 ms after it. Reference noise normalization at prominence 15 on fly 13 only. "
                "Threshold sensitivity and intervals below 2 ms are diagnostics. No labelled ground truth.")


def _history(series, valid):
    """Lag 0 through 500 ms, with targets matched even across models of different widths."""
    window = np.lib.stride_tricks.sliding_window_view
    if len(valid) < 52:
        raise ValueError("Provide over 500 ms of continuous data.")
    keep = window(valid, 51).all(axis=1)
    if keep.sum() < 103:
        raise ValueError("Too few valid histories for the steering filter.")
    return np.column_stack([window(x, 51)[keep, ::-1] for x in series]), keep


def _moments(x, y):
    """Per-recording sufficient statistics. Averaging them weights each fly equally."""
    return (x.mean(axis=0), y.mean(), x.T @ x / len(y), x.T @ y / len(y))


def _ridge(training):
    """Fit one shared intercept and a ridge filter, regularized by each input's training variance."""
    a, b, xx, xy = [np.mean(items, axis=0) for items in zip(*training)]
    gram = xx - np.outer(a, a)
    penalty = np.maximum(np.diag(gram), 1.e-10)
    weights = np.linalg.solve(gram + np.diag(penalty), xy - a * b)
    return weights, float(b - a @ weights)


def _signals(pair, mixed, a2, a1):
    rates = pair["rates"]
    if mixed:
        return [rates["DNa02_L", a2], rates["DNa01_L", a1]]
    return [rates["DNa02_R", a2] - rates["DNa02_L", a2]]


def _run_filters(runs, mixed):
    filters = {}
    summaries = {}
    if len(runs) > 12:
        raise ValueError("Compare up to 12 simulation runs at once.")
    for folder in runs:
        rec = compare.model_recording(folder, "DNa02")
        if rec.units != "spikes/s" or rec.source in summaries:
            raise ValueError("Give distinct spiking runs.")
        if mixed:
            other = compare.model_recording(folder, "DNa01")
            signals = [rec.left, other.left]
        else:
            signals = [rec.difference]
        x, keep = _history(signals, rec.valid)
        target = rec.rotation[50:][keep]
        stats = _moments(x, target)
        weights, intercept = _ridge([stats])
        fit = None if mixed else compare.fit_turning(rec)
        name = Path(folder).name
        if name in filters:
            raise ValueError("Use different run folder names.")
        filters[name] = (weights, intercept, fit)
        summaries[rec.source] = dict(folder=name, rate_hz=rate_features(np.column_stack([rec.left, rec.right])),
                                     telemetry_sha256=digest(Path(folder) / "telemetry.csv"),
                                     filter_weights=weights.tolist(), intercept_deg_s=intercept,
                                     bilateral_fit=fit)
    return filters, summaries


def score_pairs(pairs, mixed, a2, a1, models=None, collect=None):
    """Predict each animal from all other animals, never fitting on its own yaw."""
    names = [pair["info"]["source"] for pair in pairs]
    if len(names) < 3 or len(set(names)) != len(names):
        raise ValueError("Give at least three distinct verified recordings.")
    stats = []
    for pair in pairs:
        x, keep = _history(_signals(pair, mixed, a2, a1), pair["valid"])
        y = pair["yaw"][50:][keep]
        stats.append(_moments(x, y))
        if collect is not None:
            collect.append((stats[-1], float(np.mean(y**2))))
        del x
    rows = []
    for i, pair in enumerate(pairs):
        training = stats[:i] + stats[i+1:]
        x, keep = _history(_signals(pair, mixed, a2, a1), pair["valid"])
        y = pair["yaw"][50:][keep]
        predictions = {"zero": 0., "training_mean": float(np.mean([row[1] for row in training])),
                       "turn_200ms_ago": pair["yaw"][30:-20][keep]}
        for name, cols in ([("DNa02", slice(0, 51)), ("DNa01", slice(51, 102)), ("both", slice(None))]
                           if mixed else [("DNa02", slice(None))]):
            w, b = _ridge([(a[cols], m, xx[cols, cols], xy[cols]) for a, m, xx, xy in training])
            predictions[name] = x[:, cols] @ w + b
        for key, (weights, offset, fit) in (models or {}).items():
            predictions[f"{key} filter"] = x @ weights + offset
            if not mixed:
                predictions[f"{key} single lag"] = fit["gain"] * x[:, round(fit["lag_s"] * 100)] + fit["offset_deg_s"]
                predictions[f"{key} offset"] = fit["offset_deg_s"]
        for name, pred in predictions.items():
            rows.append(dict(source=names[i], a2_prominence=a2, a1_prominence=a1 if mixed else None,
                             predictor=name, samples=len(y), **compare._turn_score(y, pred)))
        del x
    return rows


def _inner_error(moments, outer, cols):
    """Leave the outer animal entirely out, then hold one of the remaining animals out in turn."""
    reduced = [((a[cols], b, xx[cols, cols], xy[cols]), yy)
               for j, ((a, b, xx, xy), yy) in enumerate(moments) if j != outer]
    errors = []
    for i, ((a, b, xx, xy), yy) in enumerate(reduced):
        w, intercept = _ridge([stats for j, (stats, _) in enumerate(reduced) if j != i])
        mse = yy - 2 * (w @ xy + intercept * b) + w @ xx @ w + 2 * intercept * (a @ w) + intercept**2
        errors.append(float(np.sqrt(max(0., mse))))
    return float(np.mean(errors))


def nested_scores(folds, mixed):
    """Choose thresholds on training animals alone. The outer predictions are already cross-fitted."""
    selected = []
    predictors = {"DNa02": slice(0, 51)}
    if mixed:
        predictors.update(DNa01=slice(51, 102), both=slice(None))
    for i in range(len(folds[0][0])):
        for name, cols in predictors.items():
            losses = [_inner_error(moments, i, cols) for moments, _ in folds]
            best = int(np.argmin(losses))
            row = [r for r in folds[best][1] if r["predictor"] == name][i]
            selected.append(dict(row, predictor="nested " + name, inner_rmse_deg_s=losses[best]))
    return selected


def paired_steering(paths, bilateral=False, runs=()):
    """Two distinct cohorts. Values are offline predictions using measured neural inputs."""
    if not 3 <= len(paths) <= 4 or len({Path(p).name for p in paths}) != len(paths):
        raise ValueError("Give three or four distinct verified recordings of the same pairing.")
    mixed = not bilateral
    models, summaries = _run_filters(runs, mixed)
    pairs = []
    for path in paths:
        print("Converting", Path(path).name, flush=True)
        pairs.append(read_pair(path, mixed=mixed))
    from digitalfly import forecast_controls
    if panel := forecast_controls.current():
        from digitalfly.forecast_descending import pair_filters
        pair_filters(panel, pairs, mixed)
    settings = [(15., 5.75), (10., 5.75), (7.5, 5.75)]
    if mixed:
        settings += [(15., 7.5), (15., 10.)]
    rows, averages, folds = [], [], []
    for a2, a1 in settings:
        moments = []
        group = score_pairs(pairs, mixed, a2, a1, models, moments)
        folds.append((moments, group))
        rows.extend(group)
        for name in dict.fromkeys(row["predictor"] for row in group):
            subset = [row for row in group if row["predictor"] == name]
            zero = [row["rmse_deg_s"] for row in group if row["predictor"] == "zero"]
            errors = [row["rmse_deg_s"] for row in subset]
            averages.append(dict(a2_prominence=a2, a1_prominence=a1 if mixed else None, predictor=name,
                                 mean_rmse_deg_s=float(np.mean(errors)), mean_mae_deg_s=float(np.mean(
                                     [row["mae_deg_s"] for row in subset])),
                                 beats_zero=sum(e < z for e, z in zip(errors, zero))))
            print(a2, a1 if mixed else "-", name, round(float(np.mean(errors)), 3), flush=True)
    selected = nested_scores(folds, mixed)
    nested = []
    for name in dict.fromkeys(row["predictor"] for row in selected):
        group = [row for row in selected if row["predictor"] == name]
        errors = [row["rmse_deg_s"] for row in group]
        zero = [row["rmse_deg_s"] for row in folds[0][1] if row["predictor"] == "zero"]
        nested.append(dict(predictor=name, mean_rmse_deg_s=float(np.mean(errors)),
                           beats_zero=sum(e < z for e, z in zip(errors, zero))))
    for row in rows:
        row["inner_rmse_deg_s"] = None
    rows.extend(selected)
    print("Threshold selection inside training folds", nested)
    return dict(nested=nested, cohort="same-side DNa02 and DNa01" if mixed else "bilateral DNa02",
                recordings=[p["info"] for p in pairs], simulated_runs=summaries, rows=rows, averages=averages,
                note="Exploratory offline analysis. Recording-trained ridge filters use the other flies only. "
                     "Run-specific filters use simulated activity and turning only for training. "
                     "All scores use measured neural input, except zero, training mean and recent turning. "
                     "Assumed positive rightward yaw. No DNp09 was recorded. Averaged per fly.")


def markdown(command, result):
    """Present a short view in the report library. Complete per-fly data remain in the download."""
    if command == "calibrate-steering":
        best = result["best"]
        lines = ["# Spiking calibration", "", f"**{result['circuit']}** on {result['recording']['source']}",
                 "", f"Selected {best['input_rate_hz']} Hz input and {best['synapse_weight_mv']} mV per synapse.",
                 "", "| DNa02 | Mean (Hz) | 99th percentile (Hz) |", "| --- | --- | --- |"]
        for name, values in [("Recording", result["target_hz"]), ("Default replay", result["candidates"][0]["rates_hz"]["DNa02"]),
                             ("Fitted replay", best["rates_hz"]["DNa02"])]:
            lines.append(f"| {name} | {values['mean']:.3f} | {values['p99']:.3f} |")
    elif command == "spike-audit":
        lines = ["# Spike detection", "", "| Recording | Channel | Prominence | Events | Intervals below 2 ms |",
                 "| --- | --- | --- | --- | --- |"]
        for recording in result["records"]:
            for channel, thresholds in recording["channels"].items():
                for level, counts in thresholds.items():
                    lines.append(f"| {recording['source']} | {channel} | {level} | {counts['count']} | "
                                 f"{counts['short_intervals']} |")
    else:
        lines = ["# Turning on separate flies", "", result["cohort"], "",
                 "## Thresholds selected on training flies", "",
                 "| Predictor | Mean RMSE (°/s) | Wins vs zero |", "| --- | --- | --- |"]
        for item in result["nested"]:
            lines.append(f"| {item['predictor']} | {item['mean_rmse_deg_s']:.2f} | "
                         f"{item['beats_zero']}/{len(result['recordings'])} |")
        lines += ["", "## Fixed thresholds", "",
                 "Mean error by fly in degrees per second. Lower is better. Each recording has equal weight.",
                 "", "| DNa02 threshold | DNa01 threshold | Predictor | RMSE | MAE | Wins vs zero |",
                 "| --- | --- | --- | --- | --- | --- |"]
        for row in result["averages"]:
            lines.append(f"| {row['a2_prominence']} | {row['a1_prominence'] or '—'} | {row['predictor']} | "
                         f"{row['mean_rmse_deg_s']:.2f} | {row['mean_mae_deg_s']:.2f} | "
                         f"{row['beats_zero']}/{len(result['recordings'])} |")
    return "\n".join([*lines, "", result["note"], ""])
