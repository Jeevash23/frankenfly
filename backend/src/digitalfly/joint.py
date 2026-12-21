"""Opt-in, left-channel calibration of a spiking circuit on simultaneous whole-cell recordings."""
import io
import json
import zipfile
from pathlib import Path

import numpy as np

from digitalfly import compare, steering, vnc
from digitalfly.api.models import Interventions
from digitalfly.data.presets import load_config
from digitalfly.neural.connectome import ConnectomeCircuit

LEVELS = {"DNa01": 5.75, "DNa02": "3mV"}


def features(signal):
    return dict(mean=float(np.mean(signal)), p99=float(np.percentile(signal, 99)))


def targets(pair):
    return {name: features(pair["rates"][name + "_L", level][pair["valid"]]) for name, level in LEVELS.items()}


def loss(simulated, measured):
    return float(np.mean([steering.mismatch(simulated[name], measured[name]) for name in LEVELS]))


def replay(sensors, input_hz, drive_hz, seed, weight):
    parameters = load_config("steering-dual").connectome_parameters
    parameters.spiking.input_rate_hz = input_hz
    parameters.spiking.synapse_weight_mv = weight
    circuit = ConnectomeCircuit(parameters)
    circuit.reset(seed)
    intervention = Interventions(cell_types=[dict(name="DNa01", mode="activate", value=drive_hz)] if drive_hz else [])
    rates = []
    for sensor in sensors:
        circuit.advance(sensor, intervention, dt=.01)
        rates.append(circuit.readout()[:2*len(circuit.readouts)])
    hz = np.asarray(rates) * parameters.spiking.rate_scale_hz
    return {name: features(hz[:, i*2]) for i, (name, _, _) in enumerate(circuit.readouts) if name in LEVELS}


def grid(sensors, measured):
    if any(cell["mean"] <= 0 or cell["p99"] <= 0 for cell in measured.values()):
        raise ValueError("Need detected activity on both channels.")
    rows = []
    for weight, inputs, drive in [(.15, 24, 0), (.15, 20, 20)] + [
        (w, rate, activation) for w, rates in [(.275, (12, 16, 20)), (.2, (28, 32, 36))]
        for rate in rates for activation in (0, 6, 12)
    ]:
        hz = replay(sensors, inputs, drive, 3, weight)
        row = dict(input_hz=inputs, dna01_drive_hz=drive, synapse_mv=weight, rates=hz, loss=loss(hz, measured))
        print(row, flush=True)
        rows.append(row)
    return rows


def detect(voltage, fs):
    """Frozen exploratory rule for the verified 10 kHz mixed-pair DNa02 electrode in mV."""
    from scipy.signal import find_peaks
    if fs != 10000 or voltage.ndim != 1 or not np.isfinite(voltage).all():
        raise ValueError("Expected one finite 10 kHz voltage trace in mV.")
    return find_peaks(voltage, distance=35, prominence=3., wlen=141)[0]


def match(expected, found, tolerance=20):
    """Maximum ordered one-to-one matches, allowing up to 2 ms at 10 kHz."""
    for events in (expected, found):
        if not np.isfinite(events).all() or np.any(np.diff(events) <= 0):
            raise ValueError("Event times must be finite and strictly increasing.")
    if tolerance < 0 or not np.isfinite(tolerance):
        raise ValueError("Invalid matching tolerance.")
    i = j = matched = 0
    while i < len(expected) and j < len(found):
        if expected[i] < found[j] - tolerance:
            i += 1
        elif found[j] < expected[i] - tolerance:
            j += 1
        else:
            i += 1
            j += 1
            matched += 1
    return dict(tp=matched, fp=len(found)-matched, fn=len(expected)-matched)


def metrics(rows):
    tp, fp, fn = (sum(row[key] for row in rows) for key in ("tp", "fp", "fn"))
    return dict(tp=tp, fp=fp, fn=fn, precision=tp/(tp+fp) if tp+fp else None,
                recall=tp/(tp+fn) if tp+fn else None, f1=2*tp/(2*tp+fp+fn) if tp+fp+fn else None)


def review_windows(windows, indices):
    scores = []
    for sec, times in windows.items():
        first = int(sec)*10000
        hits = indices[(indices >= first) & (indices < first+4000)]
        scores.append(match(first + np.asarray(times)*10, hits))
    return metrics(scores)


def read(folder, number):
    from scipy.io import loadmat
    path = Path(folder) / f"rayshubskiy2025-a1_a2_d_{number}.mat"
    print("Reading", path.name, flush=True)
    sha = steering._verified_digest(path, True)
    labels = json.loads((vnc.ROOT / "data/recordings/visual-events.json").read_text())[number]
    epochs = steering.split_epochs(loadmat(path, squeeze_me=True))
    reviews, parts = {}, []
    for i, epoch in enumerate(epochs):
        def review(key, peaks):
            if key[-1] in labels:
                reviews[key + " original"] = review_windows(labels[key[-1]], peaks)

        part = steering._read_epoch(epoch, path, sha, True, False, review if i == 0 else None)
        peaks = detect(epoch["ephys_A"], epoch["ephys_SR"])
        if i == 0:
            reviews["ephys_A 3mV"] = review_windows(labels["A"], peaks)
        part["rates"]["DNa02_L", "3mV"] = compare.firing_rate(
            peaks, epoch["ephys_SR"], epoch["t_ball"], float(epoch["t_ephys"][0]))
        parts.append(part)
    pair = steering.combine_epochs(parts)
    pair["info"].update(review=reviews, target_hz=targets(pair))
    return pair


def calibrate(pair, run):
    measured = targets(pair)
    candidates = grid(steering.sensory_replay(run), measured)
    best = min(candidates, key=lambda item: item["loss"])
    return dict(run=Path(run).name, telemetry_sha256=steering.digest(Path(run)/"telemetry.csv"),
                circuit_sha256=ConnectomeCircuit(load_config("steering-dual").connectome_parameters).data.sha256,
                source=pair["info"]["source"], target=measured, candidates=candidates, best=best, seed=3, seconds=6,
                note="Left cells only. Fitted without yaw. Equal mean and p99 log1p errors on fly 03. "
                     "The DNa01 drive, when used, is engineered Poisson stimulation on both sides.")


def frozen(pairs, runs):
    """Train on a different study from the external test. Positive yaw here is ipsilateral."""
    models = {}
    for label, level in [("original", 15.), ("3mV", "3mV")]:
        stats = []
        for pair in pairs:
            x, keep = steering._history([pair["rates"]["DNa02_L", level]], pair["valid"])
            stats.append(steering._moments(x, -pair["yaw"][50:][keep]))
        models[label] = steering._ridge(stats)
    for folder in runs:
        rec = compare.model_recording(folder, "DNa02")
        x, keep = steering._history([rec.left], rec.valid)
        models[Path(folder).name] = steering._ridge([steering._moments(x, -rec.rotation[50:][keep])])
    return models


def external_trials(t, rate, yaw):
    """Collie et al. already aligned ipsilateral yaw. Interpolate each trial separately at 100 Hz."""
    t = np.asarray(t).ravel()
    if (rate.shape != yaw.shape or rate.ndim != 2 or rate.shape[1] != len(t)
            or not len(rate) or len(t) < 1000 or not np.allclose(np.diff(t), .0015)
            or not np.isfinite(rate).all() or not np.isfinite(yaw).all() or rate.min() < 0):
        raise ValueError("Unexpected motion-pulse trial dimensions, clock or signals.")
    grid = np.arange(t[0], t[-1], .01)
    def sample(data):
        return np.array([np.interp(grid, t, trial) for trial in data])
    x = np.lib.stride_tricks.sliding_window_view(sample(rate), 51, axis=1)
    y = sample(yaw)
    return x[:, :, ::-1].reshape(-1, 51), y[:, 50:].ravel(), y[:, 30:-20].ravel()


def rate_agreement(t, voltage, rate, prominence=3.):
    """Coarse independent comparison only. The archived voltages are already decimated by 30."""
    from scipy.signal import find_peaks
    if voltage.shape != rate.shape or not np.isfinite(voltage).all():
        raise ValueError("Voltage must match the archived rates.")
    t = np.asarray(t).ravel()
    edges = np.arange(int(np.floor(t[-1] + .0015)) + 1)
    if len(edges) < 3 or not np.isclose(t[0], 0):
        raise ValueError("Expected at least two complete seconds per trial starting at zero.")
    counts, reference = [], []
    bins = np.searchsorted(t, edges)
    for v, hz in zip(voltage, rate):
        peaks = find_peaks(v, distance=3, prominence=prominence, wlen=11)[0]
        times = t[peaks]
        counts.extend(np.histogram(times[times < edges[-1]], bins=edges)[0])
        reference.extend([hz[a:b].mean() for a, b in zip(bins, bins[1:])])
    r = np.corrcoef(counts, reference)[0, 1] if np.std(counts) and np.std(reference) else None
    return dict(seconds=len(counts), detected_hz=float(np.mean(counts)), published_hz=float(np.mean(reference)),
                mae_hz=float(np.mean(abs(np.subtract(counts, reference)))), correlation=r)


def select_rate_rule(files, held):
    """Choose a voltage threshold using the other animals' published rates, never their yaw."""
    losses = [f["thresholds"] for i, f in enumerate(files) if i != held]
    if not losses:
        raise ValueError("Need independent training flies.")
    return min(losses[0], key=lambda level: np.mean([row[level]["mae_hz"] for row in losses]))


def external(folder, models):
    try:
        import h5py
    except ImportError:
        raise ValueError("The external MATLAB 7.3 files require h5py from the optional NWB environment.") from None
    manifest = vnc.ROOT / "data/recordings/external-downloads.json"
    archive = vnc.verified(folder, manifest)["collie-dna02.zip"]
    from digitalfly import forecast_controls, forecast_filters
    panel = forecast_controls.current()
    filters = forecast_filters.Filters(collie=True) if panel else None
    rows, files, stats = [], [], []
    with zipfile.ZipFile(archive) as z:
        for name in sorted(z.namelist()):
            if not name.endswith("_int.mat"):
                continue
            with h5py.File(io.BytesIO(z.read(name))) as f:
                t, rate, yaw = (f["int_" + field][:] for field in ("time", "spikert", "angular"))
                voltage = f["int_voltage"][:]
            x, y, history = external_trials(t, rate, yaw)
            source = Path(name).name
            if filters:
                from digitalfly.forecast_descending import collie_filters
                collie_filters(filters, source, t.ravel(), voltage, rate, yaw)
            thresholds = {str(level): rate_agreement(t, voltage, rate, level) for level in (3., 2.5, 2., 1.5)}
            files.append(dict(source=source, trials=len(rate), samples=len(y), mean_hz=float(rate.mean()),
                              agreement=thresholds["3.0"], thresholds=thresholds))
            predictions = {"zero": 0., "turn_200ms_ago": history}
            for label, (w, b) in models.items():
                predictions[label] = x @ w + b
                predictions[label + " intercept"] = b
            # Exploratory checks after inspecting initial transfer. No test yaw used for centering.
            centered = x - x.mean(axis=0)
            predictions["3mV centered"] = centered @ models["3mV"][0]
            stats.append(steering._moments(centered, y))
            for label, pred in predictions.items():
                rows.append(dict(source=source, predictor=label, samples=len(y), **compare._turn_score(y, pred)))
        for i, file in enumerate(files):
            file["selected_mv"] = select_rate_rule(files, i)
            file["calibrated"] = file["thresholds"][file["selected_mv"]]
            # Read again so memory use is bounded to one animal's history.
            with h5py.File(io.BytesIO(z.read("DNa02 Motion Pulse/" + file["source"]))) as f:
                x, y, _ = external_trials(*(f["int_" + field][:] for field in ("time", "spikert", "angular")))
            w, b = steering._ridge(stats[:i] + stats[i+1:])
            prediction = (x-x.mean(axis=0)) @ w + b
            wrong = np.roll(prediction.reshape(file["trials"], -1), 1, axis=0).ravel()
            for label, pred in [("adapted intercept", b), ("adapted", prediction), ("wrong trial", wrong)]:
                rows.append(dict(source=file["source"], predictor=label, samples=len(y), **compare._turn_score(y, pred)))
    if filters:
        panel.baselines["external"] = filters.score()

    def summary(field):
        return {key: float(np.mean([f[field][key] for f in files if f[field][key] is not None]))
                for key in ("mae_hz", "correlation", "detected_hz", "published_hz")}
    return dict(files=files, agreement=summary("agreement"), calibrated=summary("calibrated"),
                archive=json.loads(manifest.read_text())[0],
                models={name: dict(weights=w.tolist(), intercept=b) for name, (w, b) in models.items()},
                rows=rows, averages=averages(rows))


def averages(rows):
    zero = {r["source"]: r["rmse_deg_s"] for r in rows if r["predictor"] == "zero"}
    result = {}
    for name in dict.fromkeys(r["predictor"] for r in rows):
        subset = [r for r in rows if r["predictor"] == name]
        errors = [r["rmse_deg_s"] for r in subset]
        delta = np.array([r["rmse_deg_s"] - zero[r["source"]] for r in subset])
        draws = np.random.default_rng(42).choice(delta, size=(5000, len(delta))).mean(axis=1)
        result[name] = dict(rmse=float(np.mean(errors)), delta_vs_zero=float(delta.mean()),
                            paired_interval=np.percentile(draws, [2.5, 97.5]).tolist(), wins=sum(
            r["rmse_deg_s"] < zero[r["source"]] for r in subset), flies=len(errors))
    return result


def validate(pairs, runs=(), external_folder=None):
    from digitalfly import forecast_controls
    if panel := forecast_controls.current():
        from digitalfly.forecast_descending import pair_filters
        pair_filters(panel, pairs, True)
    models, simulations = steering._run_filters(runs, True)
    for folder in runs:
        entry = next(s for s in simulations.values() if s["folder"] == Path(folder).name)
        left = {name: features(compare.model_recording(folder, name).left) for name in LEVELS}
        entry.update(left_hz=left, mean_loss=float(np.mean([
            loss(left, targets(pair)) for pair in pairs if not pair["info"]["source"].endswith("_03.mat")])))
        entry["right_hz"] = {name: features(compare.model_recording(folder, name).right) for name in LEVELS}
    review = {}
    for key in ("ephys_A original", "ephys_A 3mV", "ephys_B original"):
        review[key] = metrics([p["info"]["review"][key] for p in pairs if key in p["info"]["review"]
                               and (key.startswith("ephys_B") or p["info"]["source"].endswith(("_01.mat", "_04.mat")))])
    groups = {}
    for rule, threshold in [("original", 15.), ("3mV", "3mV")]:
        rows = steering.score_pairs(pairs, True, threshold, 5.75, models)
        remaining = [r for r in rows if not r["source"].endswith("_03.mat")]
        groups[rule] = dict(rows=rows, averages=averages(rows), excluding_calibration=averages(remaining))
    if external_folder:
        groups["external"] = external(external_folder, frozen(pairs, runs))
    flat = [dict(cohort=key, **{k: row[k] for k in ("source", "predictor", "samples", "rmse_deg_s",
                                                   "mae_deg_s", "bias_deg_s", "r2")})
            for key, group in groups.items() for row in group["rows"]]
    for group in groups.values():
        del group["rows"]
    return dict(groups=groups, recordings=[pair["info"] for pair in pairs], simulations=simulations,
                review=review, rows=flat,
                note="Exploratory offline decoding with measured inputs. DNa02 visual checks on flies 01 and 04, "
                     "DNa01 on selected development windows. AI annotations, no expert event labels. "
                     "Original and 3mV use leave-one-fly-out training within the first study. "
                     "External filters use DNa02 alone. Centered removes each fly's mean rate offline. "
                     "Adapted trains on the other external flies. Wrong trial rolls predictions one trial within fly. "
                     "Neither is a prospective validation. Paired intervals resample fly errors 5000 times (seed 42). "
                     "Run filters learn from simulated activity and yaw. Lower RMSE is better.")


def markdown(command, result):
    if command == "joint-calibration":
        row = result["best"]
        lines = ["# Joint spiking calibration", "",
                 f"Selected {row['input_hz']} Hz sensory input, {row['synapse_mv']} mV per synapse "
                 f"and {row['dna01_drive_hz']} Hz additional DNa01 input.", "",
                 "| Left cell | Recorded mean Hz | Fitted mean Hz | Recorded p99 Hz | Fitted p99 Hz |",
                 "| --- | --- | --- | --- | --- |"]
        for name in LEVELS:
            a, b = result["target"][name], row["rates"][name]
            lines.append(f"| {name} | {a['mean']:.2f} | {b['mean']:.2f} | {a['p99']:.2f} | {b['p99']:.2f} |")
    elif command == "vnc-paths":
        lines = ["# BANC leg motor pathways", "",
                 "| Min contacts | Relays | Motors | DNa01 | DNa02 | DNp09 |", "| --- | --- | --- | --- | --- | --- |"]
        for item in result["thresholds"]:
            w = item["weights"]
            lines.append(f"| {item['minimum']} | {item['relays']} | {item['motors']} | "
                         f"{w['DNa01']:.4f} | {w['DNa02']:.4f} | {w['DNp09']:.4f} |")
        if "mean_support" in result:
            lines += ["", "| Leg | Mean support |", "| --- | --- |"]
            for leg, value in result["mean_support"].items():
                lines.append(f"| {leg} | {value:.4f} |")
    else:
        lines = ["# Steering validation", "", "## Visual event checks", "",
                 "| Electrode and rule | Matched | Extra | Missed |", "| --- | --- | --- | --- |"]
        for name, row in result["review"].items():
            lines.append(f"| {name} | {row['tp']} | {row['fp']} | {row['fn']} |")
        for group, values in result["groups"].items():
            lines += ["", "## " + group, "", "| Predictor | Mean RMSE (°/s) | Wins vs zero |", "| --- | --- | --- |"]
            for label, value in values["averages"].items():
                lines.append(f"| {label} | {value['rmse']:.2f} | {value['wins']}/{value['flies']} |")
            if group == "3mV":
                lines += ["", "### Excluding calibration fly 03", "",
                          "| Predictor | Mean RMSE (°/s) | Wins vs zero |", "| --- | --- | --- |"]
                for label, value in values["excluding_calibration"].items():
                    lines.append(f"| {label} | {value['rmse']:.2f} | {value['wins']}/{value['flies']} |")
        if "external" in result["groups"]:
            check = result["groups"]["external"]["agreement"]
            fit = result["groups"]["external"]["calibrated"]
            lines.extend(["", "## Independent rate check", "",
                          f"Mean within-fly correlation {check['correlation']:.3f} and MAE {check['mae_hz']:.2f} Hz "
                          "against study-supplied rates in one-second bins. Decimated voltage limits event timing.",
                          f"Selecting prominence on other flies produced a held-out MAE of {fit['mae_hz']:.2f} Hz."])
    return "\n".join([*lines, "", result["note"], ""])
