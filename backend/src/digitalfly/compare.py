"""Compare the model with recorded flies: turning against the right − left readout difference.

Rayshubskiy et al. 2025 (eLife 13:RP102230) found that a walking fly's rotational velocity is a
linear function of the right − left difference in DNa02 firing rate, with turning lagging the
neurons. The same fit, applied to a recording and to a simulated run, compares the two on equal
terms: sign, lag, gain and the fraction of turning explained. With several flies or runs,
`summarize_fits` reports the mean and spread of each fit across them.

Recordings use one documented CSV format (or a NumPy archive with the same column names):

    t_s                       time in seconds, increasing
    rate_left_hz              firing rate of the left neuron(s) of the readout type
    rate_right_hz             firing rate of the right neuron(s)
    rotational_velocity_deg_s rightward (clockwise seen from above) positive
    forward_velocity_mm_s     optional
    valid                     optional, 1 or 0; samples marked 0 (such as stimulation epochs) are left out of fits

Runs exported from Connectarium are read directly from their telemetry.csv. Model rates are
dimensionless for rate dynamics; spiking runs are converted back to spikes/s with the run's rate
scale. `rayshubskiy_recording` converts the paired DNa02 recordings of Rayshubskiy et al. 2025
(Harvard Dataverse doi:10.7910/DVN/0NCLP1, CC0) to this format and, by default, marks the samples
during and shortly after the optogenetic stimulus as not valid; nothing here downloads data.
"""
import csv
import json
import math
from pathlib import Path
import numpy as np

COLUMNS = ["t_s", "rate_left_hz", "rate_right_hz", "rotational_velocity_deg_s"]


class Recording:
    """Uniformly resampled time series of one readout pair and turning. `valid` (optional, one flag per input
    sample) marks samples the fits must leave out; a resampled bin is valid only if both neighbours are."""

    def __init__(self, t, left, right, rotation, forward=None, source="", units="spikes/s", readout="DNa02",
                 bin_s=0.01, valid=None):
        t, left, right, rotation = (np.asarray(a, dtype=np.float64) for a in (t, left, right, rotation))
        if not (len(t) == len(left) == len(right) == len(rotation)) or len(t) < 3:
            raise ValueError("A recording needs at least three samples of time, both rates and rotation.")
        if not np.all(np.isfinite([t, left, right, rotation])) or np.any(np.diff(t) <= 0):
            raise ValueError("Times must increase and every value must be a finite number.")
        valid = np.ones(len(t), dtype=bool) if valid is None else np.asarray(valid, dtype=bool)
        if len(valid) != len(t):
            raise ValueError("The valid flags need one value per sample.")
        grid = np.arange(t[0], t[-1] + bin_s / 2, bin_s)
        self.t = grid
        self.left, self.right, self.rotation = (np.interp(grid, t, a) for a in (left, right, rotation))
        self.forward = None if forward is None else np.interp(grid, t, np.asarray(forward, dtype=np.float64))
        self.valid = np.interp(grid, t, valid.astype(np.float64)) > 1 - 1e-9
        self.source, self.units, self.readout, self.bin_s = source, units, readout, bin_s

    @property
    def difference(self):
        return self.right - self.left


def load_recording(path: str | Path, readout: str = "DNa02", bin_s: float = 0.01) -> Recording:
    """A recording in the documented CSV (or .npz) format."""
    path = Path(path)
    if path.suffix == ".npz":
        with np.load(path, allow_pickle=False) as archive:
            data = {key: archive[key] for key in archive.files}
    else:
        with path.open(newline="") as handle:
            rows = list(csv.DictReader(handle))
        if not rows:
            raise ValueError(f"{path.name} has no rows.")
        data = {key: np.array([float(r[key]) for r in rows]) for key in rows[0]
                if key in COLUMNS + ["forward_velocity_mm_s", "valid"]}
    missing = [c for c in COLUMNS if c not in data]
    if missing:
        raise ValueError(f"{path.name} lacks the columns {', '.join(missing)}. Expected: {', '.join(COLUMNS)}.")
    return Recording(data["t_s"], data["rate_left_hz"], data["rate_right_hz"], data["rotational_velocity_deg_s"],
                     data.get("forward_velocity_mm_s"), source=path.name, readout=readout, bin_s=bin_s,
                     valid=None if data.get("valid") is None else np.asarray(data["valid"]) > 0)


def model_recording(run: str | Path, readout: str | None = None, bin_s: float = 0.01) -> Recording:
    """An exported Connectarium run (its folder) as a recording of one readout type and turning."""
    run = Path(run)
    metadata = json.loads((run / "metadata.json").read_text())
    neural = metadata["neural"]
    if neural.get("kind") not in ("connectome", "connectome_dna02"):
        raise ValueError("Only connectome runs have a readout to compare.")
    names = [item["cell_type"] for item in neural.get("readout", [])] or ["DNa02"]
    readout = readout or names[0]
    if readout not in names:
        raise ValueError(f"{readout} is not a readout of this run; it read out {', '.join(names)}.")
    with (run / "telemetry.csv").open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    key = readout.lower().replace(" ", "_")
    t = np.array([float(r["time_s"]) for r in rows])
    yaw = np.unwrap(np.array([float(r["yaw_rad"]) for r in rows]))
    left = np.array([float(r[f"rate_{key}_l"]) for r in rows])
    right = np.array([float(r[f"rate_{key}_r"]) for r in rows])
    spiking = neural.get("dynamics") == "spiking"
    scale = float(neural["parameters"]["spiking"]["rate_scale_hz"]) if spiking else 1.0
    # Yaw is counterclockwise; rightward rotation is its negative rate.
    rotation = -np.degrees(np.gradient(yaw, t))
    return Recording(t, left * scale, right * scale, rotation,
                     [float(r["speed_mm_s"]) for r in rows], source=f"Connectarium run {metadata['run_id']}",
                     units="spikes/s" if spiking else "dimensionless rate", readout=readout, bin_s=bin_s)


def fit_turning(recording: Recording, max_lag_s: float = 0.5) -> dict:
    """rotation(t + lag) ≈ gain × (right − left)(t) + offset, choosing the lag (0..max) with the best r².
    A pair of samples counts only when both are valid."""
    x, y, valid = recording.difference, recording.rotation, recording.valid
    best = None
    for k in range(0, int(round(max_lag_s / recording.bin_s)) + 1):
        xs, ys = x[:len(x) - k] if k else x, y[k:]
        keep = valid[:len(valid) - k] & valid[k:] if k else valid
        if not keep.all():
            xs, ys = xs[keep], ys[keep]
        if len(xs) < 3 or np.ptp(xs) == 0:
            continue
        gain, offset = np.polyfit(xs, ys, 1)
        residual = ys - (gain * xs + offset)
        total = float(np.sum((ys - ys.mean()) ** 2))
        r2 = 1 - float(np.sum(residual ** 2)) / total if total > 0 else 0.0
        if best is None or r2 > best["r2"]:
            best = {"lag_s": round(k * recording.bin_s, 6), "gain": float(gain), "offset_deg_s": float(offset),
                    "r2": r2, "samples": int(len(xs))}
    if best is None:
        raise ValueError("The right − left difference never changes, so turning cannot be fitted to it.")
    return {**best, "gain_units": f"deg/s per {recording.units}", "readout": recording.readout,
            "source": recording.source, "correlation_sign": int(math.copysign(1, best["gain"])) if best["gain"] else 0}


def fit_filter(recording: Recording, max_lag_s: float = 0.5, ridge: float = 1.0, folds: int = 5) -> dict:
    """A linear filter from the right − left difference to rotation (lags 0..max_lag_s), fitted by ridge
    regression, with r² measured on held-out contiguous blocks (k-fold), as a fairer measure of how much
    turning the readout predicts than the single-lag fit. Rayshubskiy et al. used linear filters this way.
    A row counts only when its rotation and every lagged input are valid."""
    x, y, valid = recording.difference, recording.rotation, recording.valid
    lags = int(round(max_lag_s / recording.bin_s)) + 1
    if len(x) < lags * folds * 2:
        raise ValueError("The recording is too short for this many lags and folds.")
    design = np.stack([np.concatenate([np.zeros(k), x[:len(x) - k]]) for k in range(lags)], axis=1)[lags:]
    target = y[lags:]
    usable = np.all([valid[lags - k:len(valid) - k] for k in range(lags)], axis=0)
    if usable.sum() < lags * folds * 2:
        raise ValueError("Too few valid samples for this many lags and folds.")
    edges = np.linspace(0, len(target), folds + 1).astype(int)
    predicted = np.empty_like(target)

    def solve(a, b):
        mean_a, mean_b = a.mean(axis=0), b.mean()
        a0 = a - mean_a
        scale = np.trace(a0.T @ a0) / a0.shape[1] or 1.0
        kernel = np.linalg.solve(a0.T @ a0 + ridge * scale * np.eye(a.shape[1]), a0.T @ (b - mean_b))
        return kernel, mean_b - mean_a @ kernel

    for k in range(folds):
        test = np.zeros(len(target), dtype=bool)
        test[edges[k]:edges[k + 1]] = True
        kernel, intercept = solve(design[~test & usable], target[~test & usable])
        predicted[test] = design[test] @ kernel + intercept
    kernel, intercept = solve(design[usable], target[usable])
    target, predicted = target[usable], predicted[usable]
    total = float(np.sum((target - target.mean()) ** 2))
    r2 = 1 - float(np.sum((target - predicted) ** 2)) / total if total > 0 else 0.0
    peak = int(np.argmax(np.abs(kernel)))
    return {"heldout_r2": r2, "folds": folds, "ridge": ridge, "lag_s": [round(k * recording.bin_s, 6) for k in range(lags)],
            "kernel": kernel.tolist(), "kernel_units": f"deg/s per {recording.units} per bin",
            "summed_gain": float(kernel.sum()), "peak_lag_s": round(peak * recording.bin_s, 6),
            "source": recording.source, "readout": recording.readout}


NOTE = ("Gains compare directly only when both rates are in spikes/s (spiking dynamics). Rate-model "
        "activity is dimensionless, so compare sign, lag and r² instead. A matching fit is not "
        "validation: the model's turning is wired to its readout by construction.")


def compare(fly: Recording, model: Recording, max_lag_s: float = 0.5) -> dict:
    """The same fit on a recorded fly and a simulated run, side by side."""
    a, b = fit_turning(fly, max_lag_s), fit_turning(model, max_lag_s)
    same_units = fly.units == model.units
    return {
        "fly": a, "model": b,
        "same_sign": a["correlation_sign"] == b["correlation_sign"],
        "lag_difference_s": round(b["lag_s"] - a["lag_s"], 6),
        "gain_ratio_model_to_fly": b["gain"] / a["gain"] if same_units and a["gain"] else None,
        "note": NOTE,
    }


def spread(values) -> dict | None:
    """Count, mean, standard deviation (n − 1; 0 for a single value), minimum and maximum, ignoring None."""
    values = [float(v) for v in values if v is not None]
    if not values:
        return None
    return {"n": len(values), "mean": float(np.mean(values)),
            "sd": float(np.std(values, ddof=1)) if len(values) > 1 else 0.0, "min": min(values), "max": max(values)}


def summarize_fits(fits: list[dict], filters: list[dict | None] = ()) -> dict:
    """Mean and spread across recordings (one fly each, or one run each) of the single-lag fits from fit_turning
    (lag, gain, r², sign) and of the held-out r² of fit_filter where a recording was long enough for one. Gains
    are pooled only when every fit has the same units."""
    units = {f["gain_units"] for f in fits}
    pooled = len(units) == 1
    return {"recordings": len(fits), "sources": [f["source"] for f in fits], "lag_s": spread(f["lag_s"] for f in fits),
            "gain": spread(f["gain"] for f in fits) if pooled else None,
            "gain_units": next(iter(units)) if pooled else "mixed units, not pooled",
            "r2": spread(f["r2"] for f in fits), "heldout_r2": spread(f["heldout_r2"] for f in filters if f),
            "signs": {"positive": sum(f["correlation_sign"] > 0 for f in fits),
                      "negative": sum(f["correlation_sign"] < 0 for f in fits)}}


def compare_groups(flies: list[dict], models: list[dict]) -> dict:
    """compare() for several recorded flies and/or runs, from their fit_turning fits: whether every fit has the
    same sign, and the mean model lag − the mean fly lag."""
    return {"flies": len(flies), "models": len(models),
            "same_sign": len({f["correlation_sign"] for f in flies + models}) == 1,
            "lag_difference_s": round(float(np.mean([m["lag_s"] for m in models]) - np.mean([f["lag_s"] for f in flies])), 6),
            "note": NOTE}


def steering_curve(t, x, y, yaw, target, bins=np.arange(-180, 181, 30)) -> list[dict]:
    """Mean rightward turning rate by the target's bearing from the heading (positive = target on the left):
    a common way to compare steering between animals and models on target-directed walks."""
    t, x, y, yaw = (np.asarray(a, dtype=np.float64) for a in (t, x, y, yaw))
    yaw = np.unwrap(yaw)
    rotation = -np.degrees(np.gradient(yaw, t))
    bearing = np.degrees(np.arctan2(target[1] - y, target[0] - x) - yaw)
    bearing = (bearing + 180) % 360 - 180
    rows = []
    for low, high in zip(bins[:-1], bins[1:]):
        inside = (bearing >= low) & (bearing < high)
        rows.append({"bearing_from_deg": float(low), "bearing_to_deg": float(high), "samples": int(inside.sum()),
                     "mean_rightward_deg_s": float(rotation[inside].mean()) if inside.any() else None})
    return rows


# Rayshubskiy et al. 2025 recordings, following the authors' secondary analysis code
# (github.com/wilson-lab/rayshubskiy_elife_102230_secondary_analysis_code, MIT): ephys_A is the left
# and ephys_B the right neuron of a dual recording, and yaw in the file × 0.000395 / 0.000436 is deg/s.
# The sign of yaw is not documented for these files. One of the authors' MATLAB scripts, working from
# their raw data, labels positive yaw as left turns; in the dual DNa02 file we checked, positive yaw
# instead follows right − left DNa02 firing, which the paper's main result (the left DNa02 bursts and the
# fly turns left) makes rightward. The default follows that inference; it is a setting, and the sign of
# a fit made with it is therefore not an independent test of turning direction.
RAYSHUBSKIY_YAW_TO_DEG_S = 0.000395 / 0.000436
RAYSHUBSKIY_SPIKES = {"height": 2.5, "prominence": 15.0, "window_s": 10.0, "bin_s": .0125, "sigma_s": .025}
# Samples while the optogenetic stimulus is on, and this long after it, are left out of fits by default
# (engineered choice: the fits' default longest lag, so no lag pairs a stimulated sample with a later one).
STIMULUS_MARGIN_S = 0.5


def stimulus_mask(stim, t_stim, t, margin_s: float = STIMULUS_MARGIN_S) -> np.ndarray:
    """True at each time in `t` when the stimulus was on then or within the preceding `margin_s` seconds."""
    on = np.concatenate([[0], np.cumsum(np.asarray(stim, dtype=np.float64).ravel() > 0)])
    t_stim, t = np.asarray(t_stim, dtype=np.float64).ravel(), np.asarray(t, dtype=np.float64)
    return on[np.searchsorted(t_stim, t, side="right")] > on[np.searchsorted(t_stim, t - margin_s, side="left")]


def detect_spikes(voltage, fs: int, height: float = 2.5, prominence: float = 15.0, window_s: float = 10.0) -> np.ndarray:
    """Spike sample indices in a whole-cell voltage trace, after the authors' `process_voltage_spike_detection`
    and `detect_spikes`: a zero-phase first-order Butterworth high-pass (~100 Hz), division by a rolling
    1 s median absolute deviation (averaged over three offset chunkings), then scipy's find_peaks.
    As in their code, the rolling MAD (not the median) is subtracted before dividing; a high-passed trace's
    median is near zero, so this only shifts the height threshold by about one MAD."""
    from scipy.signal import find_peaks
    z = _rolling_voltage(voltage, fs)
    peaks, _ = find_peaks(z, height=height, wlen=int(window_s * int(fs)), prominence=prominence)
    return peaks


def _rolling_voltage(voltage, fs):
    from scipy.signal import butter, buttord, filtfilt
    v = np.asarray(voltage, dtype=np.float64)
    fs = int(fs)
    order, wn = buttord(wp=100, ws=.05, gpass=3, gstop=30, fs=fs)
    b, a = butter(order, wn, btype="high", fs=fs)
    v = filtfilt(b, a, v)
    usable = len(v) - len(v) % fs
    if usable < fs:
        raise ValueError("A voltage trace needs at least one second of samples.")
    mads = []
    for shift in (-fs // 2, 0, fs // 2):
        chunks = np.roll(v[:usable], shift).reshape(-1, fs)
        mads.append(np.median(np.abs(chunks - np.median(chunks, axis=1, keepdims=True)), axis=1) * 1.4826)
    mad = np.mean(mads, axis=0)
    centres = (np.arange(len(mad)) + .5) * fs
    rolling = np.maximum(np.interp(np.arange(len(v)), centres, mad), 1e-12)
    return (v - rolling) / rolling


def firing_rate(spikes: np.ndarray, fs: int, t_out, t0: float = 0.0, bin_s: float = .0125, sigma_s: float = .025) -> np.ndarray:
    """Spikes/s at the times t_out: counts in bins, smoothed with a normalized Gaussian, as in the authors'
    `bin_spikes` and `estimate_fr` (they upsample with cubic interpolation; here it is linear)."""
    t_out = np.asarray(t_out, dtype=np.float64)
    times = t0 + np.asarray(spikes, dtype=np.float64) / fs
    edges = np.arange(t0, t_out[-1] + 2 * bin_s, bin_s)
    counts, _ = np.histogram(times, edges)
    tau = np.arange(-5 * sigma_s, 5 * sigma_s + bin_s / 2, bin_s)
    kernel = np.exp(-.5 * (tau / sigma_s) ** 2)
    rate = np.convolve(counts, kernel / kernel.sum(), mode="same") / bin_s
    return np.maximum(np.interp(t_out, edges[:-1] + bin_s / 2, rate), 0)


def rayshubskiy_recording(path: str | Path, readout: str = "DNa02", bin_s: float = 0.01,
                          positive_yaw: str = "right", exclude_stimulus: bool = True,
                          stimulus_margin_s: float = STIMULUS_MARGIN_S) -> tuple[Recording, dict]:
    """A dual (left + right) recording from the Rayshubskiy et al. 2025 dataset, and a summary of the conversion.
    `positive_yaw` says which way the file's positive yaw turns ("right", inferred; or "left"). With
    `exclude_stimulus` (default) the samples during the optogenetic stimulus and `stimulus_margin_s` after it
    are marked not valid, so fits use spontaneous walking only; False keeps them, as before v0.6."""
    if positive_yaw not in ("right", "left"):
        raise ValueError("positive_yaw is 'right' or 'left'.")
    import scipy.io
    if "a1_a2_d_" in Path(path).name:
        raise ValueError("Same-side DNa02 and DNa01 channels require paired-steering, not right minus left.")
    data = scipy.io.loadmat(path, squeeze_me=True)
    for key in ["ephys_A", "ephys_B", "ephys_SR", "ball_SR", "t_ball", "t_ephys", "yaw"]:
        if key not in data:
            raise ValueError(f"{Path(path).name} lacks {key}; it is not a dual recording from this dataset.")
    fs = int(data["ephys_SR"])
    t_ball = np.asarray(data["t_ball"], dtype=np.float64)
    t0 = float(np.asarray(data["t_ephys"], dtype=np.float64)[0])
    p = RAYSHUBSKIY_SPIKES
    spikes = {side: detect_spikes(data[key], fs, p["height"], p["prominence"], p["window_s"])
              for side, key in (("left", "ephys_A"), ("right", "ephys_B"))}
    rates = {side: firing_rate(idx, fs, t_ball, t0, p["bin_s"], p["sigma_s"]) for side, idx in spikes.items()}
    rotation = (1 if positive_yaw == "right" else -1) * np.asarray(data["yaw"], dtype=np.float64) * RAYSHUBSKIY_YAW_TO_DEG_S
    duration = len(np.asarray(data["ephys_A"])) / fs
    stim = np.asarray(data.get("stim", np.zeros(1)), dtype=np.float64).ravel()
    excluded = np.zeros(len(t_ball), dtype=bool)
    if exclude_stimulus and "stim" in data:
        t_ephys = np.asarray(data["t_ephys"], dtype=np.float64).ravel()
        t_stim = t_ephys if len(stim) == len(t_ephys) else t_ball if len(stim) == len(t_ball) else None
        if t_stim is None:
            raise ValueError(f"The stim channel has {len(stim)} samples, matching neither the ephys nor the ball clock; "
                             "pass exclude_stimulus=False (--include-stimulus) to fit without masking it.")
        excluded = stimulus_mask(stim, t_stim, t_ball, stimulus_margin_s)
    summary = {"source": Path(path).name, "duration_s": duration, "ephys_hz": fs, "ball_hz": int(data["ball_SR"]),
               "spikes": {side: int(len(idx)) for side, idx in spikes.items()},
               "mean_rate_hz": {side: len(idx) / duration for side, idx in spikes.items()},
               "stimulus_fraction": float((stim > 0).mean()),
               "stimulus": {"excluded": bool(exclude_stimulus), "margin_s": stimulus_margin_s if exclude_stimulus else None,
                            "excluded_fraction": float(excluded.mean()),
                            "rule": ("ball samples with the stimulus on, or on within the margin before them, are "
                                     "left out of fits" if exclude_stimulus else "stimulus epochs included in fits")},
               "conversion": {"left": "ephys_A", "right": "ephys_B",
                              "rotation_deg_s": f"{'' if positive_yaw == 'right' else '−'}yaw × 0.000395 / 0.000436 "
                                                f"(positive = rightward; the file's positive yaw taken as {positive_yaw}ward)",
                              "positive_yaw": positive_yaw,
                              "spike_detection": p}}
    recording = Recording(t_ball, rates["left"], rates["right"], rotation, source=Path(path).name,
                          readout=readout, bin_s=bin_s, valid=~excluded)
    return recording, summary


def rate_summary(recording: Recording) -> dict:
    """Mean, median and 99th percentile of each side's rate over the valid samples."""
    valid = recording.valid
    return {side: {"mean": float(np.mean(r[valid])), "median": float(np.median(r[valid])),
                   "p99": float(np.percentile(r[valid], 99))} if valid.any() else None
            for side, r in (("left", recording.left), ("right", recording.right))} | {"units": recording.units}


def save_recording(recording: Recording, path: str | Path):
    """Write a recording in the documented CSV format (with the valid column when any sample is excluded)."""
    flagged = not recording.valid.all()
    with Path(path).open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS + ["valid"] * flagged)
        for row in zip(recording.t, recording.left, recording.right, recording.rotation, recording.valid):
            writer.writerow([f"{row[0]:.4f}", f"{row[1]:.4f}", f"{row[2]:.4f}", f"{row[3]:.4f}"] + [int(row[4])] * flagged)


def _rate_baseline(x, y, bin_s):
    """Rayshubskiy-style lagged linear readout. Fit intercept and scale only on the source.

    Generic recording imports have no raw voltages. Their preprocessing cannot be
    audited here, so the lead describes the rate timestamps only.
    """
    first = math.ceil(.15/bin_s)
    if first >= x.shape[1]:
        return None
    design = x[:, first:]
    mean = design.mean(axis=0)
    centered = design-mean
    gram = centered.T @ centered
    strength = np.trace(gram)/len(gram) or 1.
    w = np.linalg.solve(gram+strength*np.eye(len(gram)), centered.T @ (y-y.mean()))
    return dict(first_step=first, weights=w.tolist(), intercept=float(y.mean()-mean @ w),
                timing="Rate timestamps only. Centered or unknown upstream smoothing. Retrospective.")


def _rate_prediction(data, design):
    return design[:, data["first_step"]:] @ data["weights"]+data["intercept"]


def transfer_turning(model: Recording, fly: Recording, max_lag_s: float = .5) -> dict:
    """Freeze the simulated readout-to-turn fit and score predictions on a separate recording."""
    if model.units != "spikes/s" or fly.units != model.units or model.readout != fly.readout:
        raise ValueError("Transfer requires the same readout in spikes/s. Choose a spiking run.")
    if model.bin_s != fly.bin_s or not 0 <= max_lag_s < min(len(model.t), len(fly.t)) * model.bin_s:
        raise ValueError("Match the bin widths and choose a lag shorter than both recordings.")
    fit = fit_turning(model, max_lag_s)
    lag = round(fit["lag_s"] / model.bin_s)
    keep = np.lib.stride_tricks.sliding_window_view(fly.valid, lag + 1).all(axis=1)
    y = fly.rotation[lag:][keep]
    if len(y) < 3:
        raise ValueError("Too few valid recording samples for the model's lag.")
    predicted = fit["gain"] * fly.difference[:len(keep)][keep] + fit["offset_deg_s"]
    residual = predicted - y
    sse = float(residual @ residual)
    sst = float(np.sum((y - y.mean())**2))
    # Score both mappings on the intersection of complete histories, retaining the old row above.
    comparison = None
    steps = round(max_lag_s/model.bin_s)
    if (model.readout == "DNa02" and math.ceil(.15/model.bin_s) <= steps < min(len(model.t), len(fly.t)) and
            all(np.lib.stride_tricks.sliding_window_view(r.valid, steps+1).all(1).sum() >= 3
                for r in (model, fly))):
        linear = _rate_baseline(*_turn_windows(model, steps), model.bin_s)
        x, target = _turn_windows(fly, steps)
        single = fit["gain"]*x[:, lag]+fit["offset_deg_s"]
        comparison = dict(samples=len(target), filter=linear, single=_turn_score(target, single),
                          linear=_turn_score(target, _rate_prediction(linear, x)))
    return dict(train=model.source, test=fly.source, fit=fit, samples=len(y), matched_filter=comparison,
                rmse_deg_s=float(np.sqrt(sse/len(y))), bias_deg_s=float(residual.mean()),
                zero_turn_rmse_deg_s=float(np.sqrt(np.mean(y**2))), r2=1-sse/sst if sst else None,
                note="Lag, gain and offset fixed from simulation. Only the readout-to-turn mapping is tested. "
                     "Recorded neural activity is the input. A match cannot validate the whole brain.")


def _turn_windows(recording: Recording, steps: int):
    """Rows correspond to target times. Column k is right minus left k steps earlier."""
    from numpy.lib.stride_tricks import sliding_window_view
    if len(recording.t) <= steps:
        raise ValueError("Recording shorter than the requested history.")
    keep = sliding_window_view(recording.valid, steps + 1).all(axis=1)
    if keep.sum() < 3:
        raise ValueError("Too few uninterrupted valid samples for this history.")
    return sliding_window_view(recording.difference, steps + 1)[keep, ::-1], recording.rotation[steps:][keep]


def _turn_score(y, prediction):
    error = prediction - y
    mse = float(np.mean(error ** 2))
    variance = float(y.var())
    return {"rmse_deg_s": math.sqrt(mse), "bias_deg_s": float(error.mean()),
            "mae_deg_s": float(np.mean(abs(error))), "r2": 1 - mse / variance if variance else None}


def turning_benchmark(model: Recording, calibration: Recording, tests: list[Recording],
                      alternate: Recording | None = None, max_lag_s: float = .5) -> dict:
    """One development fly fixes the lag. Never fit on the test animals, even for offsets or scaling.

    Compare all rules on the same uninterrupted histories. The primary comparison changes only
    the simulated fit's lag. The secondary ridge decoder has no intercept, enforcing left/right
    reflection symmetry. All inputs are offline firing rates, which can include centred smoothing.
    """
    import hashlib

    if not tests or not math.isfinite(max_lag_s) or not 0 <= max_lag_s <= 1:
        raise ValueError("Give held-out recordings and a maximum lag from 0 to 1 second.")
    steps = round(max_lag_s / model.bin_s)
    if steps > 100:
        raise ValueError("At most 100 lag steps are supported.")
    records = [model, calibration, *tests] + ([alternate] if alternate is not None else [])
    if any(r.units != "spikes/s" or r.readout != model.readout or r.bin_s != model.bin_s for r in records):
        raise ValueError("Match the readout, bin widths and units (spikes/s) across flies and runs.")
    if len({r.source for r in records}) != len(records) or any(not r.source for r in records):
        raise ValueError("Give distinct named recordings and runs for calibration and testing.")
    seen = set()
    for r in records:
        digest = hashlib.sha256()
        for values in (r.left, r.right):
            digest.update(np.ascontiguousarray(values).tobytes())
        if digest.digest() in seen:
            raise ValueError("Repeated neural trace. Keep recordings separate even when renamed.")
        seen.add(digest.digest())
    for r in (model, alternate):
        if r is not None and (len(r.t) < steps + 3 or not r.valid.all()):
            raise ValueError("Use complete simulated runs longer than the maximum lag.")

    frozen = fit_turning(model, max_lag_s)
    other = fit_turning(alternate, max_lag_s) if alternate is not None else None
    x, y = _turn_windows(calibration, steps)
    if len(y) < 2 * (steps + 1) or not np.ptp(y) or not np.ptp(x[:, 0]):
        raise ValueError("Calibration needs a longer varying recording of both activity and turning.")
    gain, offset = frozen["gain"], frozen["offset_deg_s"]
    original = round(frozen["lag_s"] / model.bin_s)
    # Find the best delay for this simulated gain and offset, with identical rows at every lag.
    losses = [float(np.mean((gain * col + offset - y)**2)) for col in x.T]
    lag = int(np.argmin(losses))
    gram = x.T @ x
    penalty = float(np.trace(gram) / len(gram))
    kernel = np.linalg.solve(gram + penalty * np.eye(len(gram)), x.T @ y)
    mean_turn = float(y.mean())
    linear = _rate_baseline(x, y, model.bin_s) if model.readout == "DNa02" else None

    def evaluate(r, design, target):
        at_lag = design[:, lag]
        shifted = gain * at_lag + offset
        predictions = {
            "zero": 0., "development_mean": mean_turn, "offset_only": offset,
            "original": gain * design[:, original] + offset,
            "lag_only": shifted, "lag_no_offset": shifted - offset, "symmetric_filter": design @ kernel,
        }
        if linear is not None:
            predictions["rayshubskiy_filter"] = _rate_prediction(linear, design)
        if other:
            i = round(other["lag_s"] / model.bin_s)
            predictions["alternate_run"] = other["gain"] * design[:, i] + other["offset_deg_s"]

        def correlation(col):
            return float(np.corrcoef(col, target)[0, 1]) if np.ptp(col) and np.ptp(target) else None

        return {"source": r.source, "samples": len(target), "rates": rate_summary(r),
                "correlation_original": correlation(design[:, original]), "correlation_lag_only": correlation(at_lag),
                "scores": {name: _turn_score(target, pred) for name, pred in predictions.items()}}

    development = evaluate(calibration, x, y)
    del x, y
    rows = [evaluate(fly, *_turn_windows(fly, steps)) for fly in tests]
    averages = {}
    for name in development["scores"]:
        values = [row["scores"][name]["rmse_deg_s"] for row in rows]
        averages[name] = {"mean_rmse_deg_s": float(np.mean(values)), "beats_zero": sum(
            v < row["scores"]["zero"]["rmse_deg_s"] for row, v in zip(rows, values))}
    return {"model": frozen, "model_rates": rate_summary(model), "alternate": other,
            "development": development, "tests": rows, "across_test_recordings": averages,
            "primary": "lag_only", "bin_s": model.bin_s, "max_lag_steps": steps, "rate_baseline": linear,
            "calibrated_lag_s": round(lag * model.bin_s, 6), "development_mean_deg_s": mean_turn,
            "development_mse_by_lag": losses, "filter_weights": kernel.tolist(), "ridge_penalty": penalty,
            "note": "Offline mapping from recorded neural activity to turning. Lag selected on the development "
                    "recording with simulated gain and offset fixed. Secondary filters fit development only. "
                    "The 150 ms minimum filter lag refers to rate timestamps. Centered preprocessing can look ahead. "
                    "Averages weight each test recording equally. Use separate flies. No whole-animal validation."}
