"""Frozen cross-study test. The target yaw is not opened until all predictions are fixed."""
import hashlib
import io
import json
from pathlib import Path
import zipfile

import numpy as np
from scipy.signal import lfilter

from digitalfly import compare, forecast_controls as controls, joint, steering, vnc
from digitalfly.neural import cord

DT = .01
PLAN = vnc.ROOT / "docs/FROZEN-TRANSFER.md"
DYNAMIC = "Recurrent VNC"


def response(model):
    """Impulse response of the linear part only. 160 samples covers >50 decay times at the row-sum bound."""
    model.reset()
    impulse = np.array([model.integrate(np.array([0., float(i == 0), 0.]), DT) for i in range(160)])
    if abs(impulse.sum() - 1) > 1.e-10:
        raise ValueError("Truncated DNa02 kernel does not preserve steady gain.")
    return impulse


def delay(values, steps):
    result = np.zeros_like(values)
    result[:, steps:] = values[:, :-steps]
    return result


def adapted(rate):
    # x[t] minus the previous exponential mean, initialized independently per trial.
    decay = np.exp(-DT/cord.BASELINE_TAU)
    return lfilter([1.], [1., -decay], np.diff(rate, axis=1, prepend=rate[:, :1]), axis=1)


def bounded_turn(response_hz):
    return delay(cord.LIMIT*np.tanh(response_hz/cord.LIMIT), 12)


def predict(rate, kernels, simulations):
    """Independent trials, sampled at 100 Hz. Positive means ipsilateral. No yaw argument."""
    if rate.ndim != 2 or rate.shape[1] <= 50 or not len(rate) or not np.isfinite(rate).all() or rate.min() < 0:
        raise ValueError("Expected finite, nonnegative trial rates and over 500 ms of history.")
    change = adapted(rate)
    predictions = {}
    for name, kernel in kernels.items():
        response_hz = lfilter(kernel, [1.], change, axis=1)
        predictions[name] = bounded_turn(response_hz)
    predictions["Static contrast"] = delay(cord.LIMIT*np.tanh(change/cord.LIMIT), 16)
    predictions["Wrong trial"] = np.roll(predictions[DYNAMIC], 1, axis=0)
    for label, (w, intercept) in simulations.items():
        predictions[label] = lfilter(w, [1.], rate, axis=1) + intercept
        predictions[label+" intercept"] = np.full_like(rate, intercept, dtype=float)
    return {key: value[:, 50:].ravel() for key, value in predictions.items()}


def resample(times, values):
    t = np.asarray(times).ravel()
    if (values.ndim != 2 or values.shape[1] != len(t) or len(t) < 1000 or not np.isfinite(values).all()
            or not np.allclose(np.diff(t), .0015) or not np.isclose(t[0], 0)):
        raise ValueError("Unexpected motion-pulse dimensions, clock or samples.")
    grid = np.arange(0., t[-1], DT)
    return np.array([np.interp(grid, t, trial) for trial in values])


def fit_simulations(runs):
    """Optional controls. Learn only from simulated walking, using the prior unilateral ridge method."""
    filters, sources = {}, {}
    if len(runs) > 8:
        raise ValueError("Compare up to eight simulation runs.")
    for folder in runs:
        folder = Path(folder)
        meta = json.loads((folder / "metadata.json").read_text())
        if meta.get("neural", {}).get("dynamic_vnc", {}).get("graph_sha256") != cord.SHA:
            raise ValueError("Choose an exported dynamic VNC simulation.")
        rec = compare.model_recording(folder, "DNa02")
        if rec.source in filters or rec.units != "spikes/s":
            raise ValueError("Use distinct spiking runs.")
        x, keep = steering._history([rec.left], rec.valid)
        w, b = steering._ridge([steering._moments(x, -rec.rotation[50:][keep])])
        filters[rec.source] = w, b
        sources[rec.source] = dict(run=folder.name, telemetry_sha256=steering.digest(folder / "telemetry.csv"),
                                   coefficients=w.tolist(), intercept=b)
    return filters, sources


def score(source, predictions, yaw):
    if yaw.ndim != 2 or not np.isfinite(yaw).all() or yaw.shape[1] <= 50:
        raise ValueError("Expected trial yaw and over 500 ms of history.")
    y = yaw[:, 50:].ravel()
    if any(p.shape != y.shape or not np.isfinite(p).all() for p in predictions.values()):
        raise ValueError("Prediction samples and yaw disagree.")
    controls = {"zero": 0., "Yaw 200 ms earlier": yaw[:, 30:-20].ravel()}
    return [dict(source=source, predictor=key, trials=len(yaw), samples=len(y), **compare._turn_score(y, pred))
            for key, pred in {**controls, **predictions}.items()]


def averages(rows):
    summary = joint.averages(rows)
    for name, item in summary.items():
        item["mae"] = float(np.mean([r["mae_deg_s"] for r in rows if r["predictor"] == name]))
    return summary


def benchmark(folder, runs=()):
    try:
        import h5py
    except ImportError:
        raise ValueError("Install the optional NWB environment for h5py.") from None
    manifest = vnc.ROOT / "data/recordings/external-downloads.json"
    archive = vnc.verified(folder, manifest)["collie-dna02.zip"]
    graph = cord.load()
    model = cord.Cord(graph)
    kernels = {DYNAMIC: response(model), "No recurrence": response(cord.Cord(graph, recurrent=False))}
    filters, sources = fit_simulations(runs)
    forecasts, hashes, rows = {}, {}, []
    with zipfile.ZipFile(archive) as z:
        names = sorted(name for name in z.namelist() if name.endswith("_int.mat"))
        for name in names:
            with h5py.File(io.BytesIO(z.read(name))) as f:
                rate = resample(f["int_time"][:], f["int_spikert"][:])
            forecasts[name] = predict(rate, kernels, filters)
            hashes[Path(name).name] = {k: hashlib.sha256(v.astype("<f8").tobytes()).hexdigest()
                                       for k, v in forecasts[name].items()}
        print("Frozen predictions before yaw access", json.dumps(hashes, sort_keys=True), flush=True)
        for name in names:
            with h5py.File(io.BytesIO(z.read(name))) as f:
                yaw = resample(f["int_time"][:], f["int_angular"][:])
                if panel := controls.current():
                    from digitalfly.forecast_descending import collie
                    rate = resample(f["int_time"][:], f["int_spikert"][:])
                    collie(panel, Path(name).name, f, rate, yaw, forecasts[name])
            rows.extend(score(Path(name).name, forecasts[name], yaw))
    return dict(rows=rows, averages=averages(rows), primary=DYNAMIC, protocol_sha256=steering.digest(PLAN),
                predictions_sha256=hashes, archive=json.loads(manifest.read_text())[0], simulations=sources,
                cord=model.describe(), kernels={k: x.tolist() for k, x in kernels.items()},
                note="Previously inspected cohort. No target fitting. The primary model uses only the study's "
                     "smoothed ipsilateral DNa02 rate, initialized separately per trial. Other changes set to zero. "
                     "Assumed 1 degree per spike and 120 ms delay. The simulated ridge filters are separate controls. "
                     "Intervals resample whole flies 5,000 times with seed 42. Negative changes favor the predictor.")


def markdown(result):
    title = "Frozen steering transfer" if "archive" in result else "Paired development check"
    lines = ["# " + title, "", "RMSE is the primary score. Lower is better for both errors. Each fly has equal weight.", "",
             "| Predictor | RMSE (°/s) | MAE (°/s) | RMSE vs zero | 95% paired interval | RMSE wins |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for key, item in result["averages"].items():
        lo, hi = item["paired_interval"]
        lines.append(f"| {key} | {item['rmse']:.3f} | {item['mae']:.3f} | {item['delta_vs_zero']:+.3f} | {lo:.3f} to {hi:.3f} | "
                     f"{item['wins']}/{item['flies']} |")
    return "\n".join([*lines, "", result["note"], ""])


def paired_check(pairs):
    """Secondary development-cohort check on continuous, unstimulated left-channel segments."""
    model = cord.Cord(cord.load())
    impulse = response(model)
    model.reset()
    impulse_a1 = np.array([model.integrate(np.array([float(i == 0), 0., 0.]), DT) for i in range(160)])
    rows, files = [], []
    for pair in pairs:
        source = pair["info"]["source"]
        files.append(dict(source=source, sha256=pair["info"]["sha256"]))
        panel = controls.current()
        if panel:
            events, local = np.hstack([np.stack(block) for block in panel.inputs.pop(source)])
        borders = np.flatnonzero(np.diff(np.r_[False, pair["valid"], False]))
        chunks = []
        for start, stop in borders.reshape(-1, 2):
            if stop - start <= 50:
                continue
            # Reset at each acquisition gap or stimulation exclusion. Combine before the nonlinearity.
            a2 = pair["rates"]["DNa02_L", "3mV"][None, start:stop]
            a1 = pair["rates"]["DNa01_L", 5.75][None, start:stop]
            two = lfilter(impulse, [1.], adapted(a2), axis=1)
            one = lfilter(impulse_a1, [1.], adapted(a1), axis=1)
            chunks.append(np.vstack([-pair["yaw"][start+50:stop],
                                     bounded_turn(two)[:, 50:], bounded_turn(two+one)[:, 50:]]))
            if panel:
                from digitalfly.forecast_descending import recorded
                forecasts = {DYNAMIC: chunks[-1][1], "DNa02 and DNa01": chunks[-1][2]}
                recorded(panel, source, a2[0], -pair["yaw"][start:stop], forecasts,
                         events[start:stop], local[start:stop], other=a1[0])
        if not chunks:
            raise ValueError("No uninterrupted valid history for the paired check.")
        y, d2, both = np.hstack(chunks)
        for name, pred in [("zero", 0.), (DYNAMIC, d2), ("DNa02 and DNa01", both)]:
            rows.append(dict(source=source, predictor=name, samples=len(y), segments=len(chunks),
                             **compare._turn_score(y, pred)))
    return dict(rows=rows, averages=averages(rows), recordings=files, cord=model.describe(),
                protocol_sha256=steering.digest(PLAN),
                note="Secondary development check. Same cord and gains. Historical detector development and "
                     "calibration used these files. Positive left yaw is inferred by reversing the source sign. "
                     "No missing-channel activity changes assumed. Intervals resample four flies only.")
