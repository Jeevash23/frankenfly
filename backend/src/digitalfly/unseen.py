"""Locked single-left-DNa02 readout. The seven-fly test opens yaw only after hashing every prediction."""
import hashlib
import io
import json
import zipfile

import numpy as np
from scipy.io import loadmat
from scipy.signal import find_peaks, lfilter

from digitalfly import compare, forecast_controls as controls, steering, transfer, vnc
from digitalfly.neural import cord

IDS = ("01", "03", "04", "05", "06", "07", "08")
PRIMARY = "Thresholded VNC"
PLAN = vnc.ROOT / "docs/UNSEEN-PLAN.md"
CLOCK = vnc.ROOT / "docs/UNSEEN-CLOCK.md"
VARIABLES = ["ephys_A", "ephys_SR", "ball_SR", "t_ephys", "t_ball", "stim"]


def spikes(voltage, fs):
    if fs not in (4000, 10000) or voltage.ndim != 1 or not np.isfinite(voltage).all():
        raise ValueError("Expected finite single-channel voltage at 4 or 10 kHz.")
    return find_peaks(voltage, distance=round(.0035*fs), prominence=3., wlen=2*round(.007*fs)+1)[0]


def shrink(x):
    return np.sign(x) * np.maximum(np.abs(x) - 10., 0.)


def predict(rate, kernel):
    """One independent segment. All predictors share the 500 ms warmup."""
    if rate.ndim != 1 or len(rate) <= 50 or not np.isfinite(rate).all() or rate.min() < 0:
        raise ValueError("Expected over 500 ms of nonnegative rates.")
    x = transfer.adapted(rate[None, :])
    z = lfilter(kernel, [1.], x, axis=1)
    primary = transfer.bounded_turn(shrink(z))[0, 50:]
    return {"zero": np.zeros_like(primary), "Recurrent VNC": transfer.bounded_turn(z)[0, 50:],
            PRIMARY: primary, "Thresholded static": transfer.delay(25*np.tanh(shrink(x)/25), 16)[0, 50:],
            "Shifted": np.roll(primary, len(primary)//2)}


def segments(raw, kernel, *, forecast=predict, a1=False, capture=None):
    """Keep original indices. Neither smoothing nor adaptation can carry stimulation across a gap."""
    t, clock, voltage, stim = (np.asarray(raw[k]) for k in ("t_ball", "t_ephys", "ephys_A", "stim"))
    fs = int(raw["ephys_SR"])
    if (fs not in (4000, 10000) or raw["ball_SR"] != 100 or t.ndim != 1 or clock.ndim != 1
            or len(clock) != len(t)*fs//100 or voltage.shape != clock.shape or stim.shape not in (t.shape, clock.shape)
            or not all(np.isfinite(x).all() for x in (t, clock, voltage, stim))):
        raise ValueError("Invalid single-electrode data, clock or stimulus.")
    other = raw.get("ephys_B") if a1 else None
    if other is not None and (other.shape != voltage.shape or not np.isfinite(other).all()):
        raise ValueError("Expected a matching right electrode.")
    right_counts = 0
    boundaries = np.r_[0, 1+np.flatnonzero(np.diff(t) <= 0), len(t)]
    edges = np.r_[0, 1+np.flatnonzero(np.diff(clock) <= 0), len(clock)]
    if not np.array_equal(boundaries * fs, edges * 100):
        raise ValueError("Misaligned acquisition clocks.")
    windows, parts, counts = [], [], 0
    for a, b, c, d in zip(boundaries, boundaries[1:], edges, edges[1:]):
        ball, et = t[a:b], clock[c:d]
        if (abs(ball[0]-et[0]) > .01 or not np.allclose(np.diff(et), 1/fs, atol=1e-6)
                or not np.allclose(np.diff(ball), .01, atol=1e-5)):
            raise ValueError("Unexpected acquisition times.")
        mask = (compare.stimulus_mask(stim[c:d], et, ball) if stim.shape == clock.shape
                else compare.stimulus_mask(stim[a:b], ball, ball))
        if a1:
            # The established normalized DNa01 detector estimates noise on a full
            # acquisition. Only peaks within each valid stretch enter its rates.
            left = steering.candidates(voltage[c:d], fs, 5.75)[0] + c
            right = steering.candidates(other[c:d], fs, 5.75)[0] + c if other is not None else None
        bounds = np.flatnonzero(np.diff(np.r_[False, ~mask, False]))
        for lo, hi in bounds.reshape(-1, 2):
            if hi-lo <= 50:
                continue
            start, stop = c + lo*fs//100, c + hi*fs//100
            idx = left[(left >= start) & (left < stop)] - start if a1 else spikes(voltage[start:stop], fs)
            counts += len(idx)
            rate = compare.firing_rate(idx, fs, ball[lo:hi], t0=clock[start])
            idx_r = None
            if a1 and right is not None:
                idx_r = right[(right >= start) & (right < stop)] - start
                right_counts += len(idx_r)
                rate -= compare.firing_rate(idx_r, fs, ball[lo:hi], t0=clock[start])
            if capture is not None:
                from digitalfly.forecast_descending import electrode_events
                inputs = electrode_events(voltage[start:stop], clock[start:stop], ball[lo:hi], fs, idx, idx_r, a1)
                capture.append((rate, *inputs))
            parts.append(forecast(rate, kernel))
            windows.append((int(a+lo+50), int(a+hi)))
    if not parts:
        raise ValueError("No eligible single-cell epochs.")
    arrays = {name: np.concatenate([p[name] for p in parts]) for name in parts[0]}
    return arrays, windows, dict(events=counts, **({"right_events": right_counts} if other is not None else {}), total_samples=len(t), ephys_hz=fs, epochs=len(edges)-1)


def summarize(source, arrays, y, n):
    if y.ndim != 1 or not len(y) or not np.isfinite(y).all():
        raise ValueError("Invalid yaw.")
    rows = []
    quiet = abs(y) < 10
    for name, p in arrays.items():
        if p.shape != y.shape or not np.isfinite(p).all():
            raise ValueError("Invalid predicted yaw.")
        excess = abs(p-y)-abs(y)
        # Descriptive decomposition after scoring. Wrong-way predictions also include
        # nonzero commands during exact stillness. Each cost is per all samples.
        wrong = (p*y <= 0) & (p != 0)
        overshoot = (p*y > 0) & (abs(p) > 2*abs(y))
        rows.append(dict(source=source, predictor=name, segments=n, samples=len(y),
                         **compare._turn_score(y, p), small_fraction=float(quiet.mean()),
                         small_true=float(abs(y[quiet]).mean()) if quiet.any() else None,
                         small_predicted=float(abs(p[quiet]).mean()) if quiet.any() else None,
                         small_wrong_cost=float(np.mean(excess*quiet*wrong)),
                         small_overshoot_cost=float(np.mean(excess*quiet*overshoot)),
                         small_help=float(np.mean(np.minimum(excess, 0)*quiet)),
                         small_cost=float(np.mean(excess*quiet)), large_cost=float(np.mean(excess*~quiet)),
                         negative_cost=float(np.mean(excess*(p < 0))), positive_cost=float(np.mean(excess*(p > 0)))))
    return rows


def aggregate(rows):
    stats = transfer.averages(rows)
    base = {r["source"]: r for r in rows if r["predictor"] == "zero"}
    for name, s in stats.items():
        subset = [r for r in rows if r["predictor"] == name]
        if len(subset) != len(base) or {r["source"] for r in subset} != set(base):
            raise ValueError("Each method needs one score per fly.")
        delta = np.array([r["mae_deg_s"] - base[r["source"]]["mae_deg_s"] for r in subset])
        draws = np.random.default_rng(42).choice(delta, size=(5000, len(delta))).mean(axis=1)
        s.update(mae_delta=float(delta.mean()), mae_interval=np.percentile(draws, [2.5, 97.5]).tolist(),
                 mae_wins=int((delta < 0).sum()), both_wins=sum(
                     r["rmse_deg_s"] < base[r["source"]]["rmse_deg_s"] and bool(d < 0) for r, d in zip(subset, delta)))
        for k in ("small_fraction", "small_true", "small_predicted", "small_cost", "large_cost",
                  "negative_cost", "positive_cost", "small_wrong_cost", "small_overshoot_cost", "small_help"):
            values = [r[k] for r in subset if r[k] is not None]
            s[k] = float(np.mean(values)) if values else None
    return stats


def development_rows(folder, kernel, *, forecast=predict):
    import h5py
    manifest = vnc.ROOT / "data/recordings/external-downloads.json"
    rows = []
    with zipfile.ZipFile(vnc.verified(folder, manifest)["collie-dna02.zip"]) as z:
        for name in sorted(n for n in z.namelist() if n.endswith("_int.mat")):
            with h5py.File(io.BytesIO(z.read(name))) as f:
                rate, y = [transfer.resample(f["int_time"][:], f[k][:]) for k in ("int_spikert", "int_angular")]
                parts = [forecast(r, kernel) for r in rate]
                arrays = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
                if panel := controls.current():
                    from digitalfly.forecast_descending import collie
                    collie(panel, name.split("/")[-1], f, rate, y, arrays)
            rows.extend(summarize(name.split("/")[-1], arrays, y[:, 50:].ravel(), len(parts)))
    return rows


def electrode_rows(folder, kernel, suffixes, forecast=predict, bilateral_forecast=None):
    """Hash a whole cohort of neural predictions before opening yaw variables."""
    files, rows = [], []
    entries = json.loads((vnc.ROOT / "data/recordings/downloads.json").read_text())
    manifest = {r["name"]: r for r in entries}
    frozen = []
    for suffix in suffixes:
        path = folder / f"rayshubskiy2025-{suffix}.mat"
        meta = manifest[path.name]
        if not path.is_file() or steering.digest(path) != meta["sha256"]:
            raise ValueError(f"Missing or mismatched recording. Run scripts/fetch_recording.py {path.name}")
        variables = VARIABLES + (["ephys_B"] if suffix.startswith("a1_d_") else [])
        raw = loadmat(path, variable_names=variables, squeeze_me=True)
        if any(name not in raw for name in variables):
            raise ValueError(f"Missing electrode or clock in {path.name}")
        method = bilateral_forecast if bilateral_forecast and suffix.startswith("a1_d_") else forecast
        capture = [] if controls.current() else None
        arrays, windows, info = segments(raw, kernel, forecast=method, a1=suffix.startswith("a1_"), capture=capture)
        del raw
        hashes = {k: hashlib.sha256(v.astype("<f8").tobytes()).hexdigest() for k, v in arrays.items()}
        files.append(dict(source=path.name, sha256=meta["sha256"], predictions_sha256=hashes,
                          intervals=windows, **info))
        frozen.append((path, arrays, windows, info, capture))
    print("Predictions frozen before yaw access", json.dumps(files), flush=True)
    for path, arrays, windows, info, capture in frozen:
        y = loadmat(path, variable_names=["yaw"], squeeze_me=True)["yaw"]
        if y.shape != (info["total_samples"],):
            raise ValueError("Ball and yaw lengths differ.")
        target = -compare.RAYSHUBSKIY_YAW_TO_DEG_S * np.concatenate([y[a:b] for a, b in windows])
        if panel := controls.current():
            from digitalfly.forecast_descending import electrode
            electrode(panel, path.name, windows, -compare.RAYSHUBSKIY_YAW_TO_DEG_S*y, arrays, capture)
        rows.extend(summarize(path.name, arrays, target, len(windows)))
    return rows, files


def run(folder, development=False):
    model = cord.Cord(cord.load())
    kernel = transfer.response(model)
    files, rows = [], []
    if development:
        rows = development_rows(folder, kernel)
    else:
        rows, files = electrode_rows(folder, kernel, ["a2_s_" + number for number in IDS])
    stats = aggregate(rows)
    primary = stats[PRIMARY]
    return dict(primary=PRIMARY, cohort="Collie development" if development else "Rayshubskiy single left",
                files=files, rows=rows, averages=stats, cord=model.describe(),
                both_lower=primary["delta_vs_zero"] < 0 and primary["mae_delta"] < 0,
                protocol_sha256=steering.digest(PLAN), clock_sha256=steering.digest(CLOCK))


def markdown(result):
    lines = [f'# {result["cohort"]}', "", "Offline DNa02 readout. Errors in degrees/s, equal weight per fly.",
             "Negative differences favor the model. Intervals resample whole flies 5,000 times with seed 42.", "",
             "| Method | RMSE | Change [95% interval] | MAE | Change [95% interval] | Both lower |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for name, s in result["averages"].items():
        a, b = s["paired_interval"]
        c, d = s["mae_interval"]
        lines.append(f'| {name} | {s["rmse"]:.3f} | {s["delta_vs_zero"]:+.3f} [{a:.3f}, {b:.3f}] | '
                     f'{s["mae"]:.3f} | {s["mae_delta"]:+.3f} [{c:.3f}, {d:.3f}] | {s["both_wins"]}/{s["flies"]} |')
    lines.extend(["", "The primary rule subtracts 10 Hz from response magnitude before saturation and delay, "
                  "with a floor of zero. The shifted control rolls each scored segment halfway.",
                  "Single-cell voltage uses a fixed 3 mV rule with timing scaled to the sample clock. "
                  "Positive yaw is taken as rightward in the raw ball data. "
                  "The Collie development analysis uses published ipsilateral rates. "
                  "No leg feedback is imputed from yaw."])
    lines.extend(["", "## Small-turn diagnosis", "",
                  "Observed magnitude below 10°/s. Costs are contributions to the change in overall MAE, "
                  "in degrees/s. Wrong direction includes commands during stillness. Overshoots here "
                  "mean same-direction commands larger than twice the actual turn. The last two columns "
                  "sum to the overall change. These descriptive groups use measured yaw only after prediction.", "",
                  "| Predictor | Wrong direction | Overshoot | Helpful | Small total | Other turns |",
                  "| --- | ---: | ---: | ---: | ---: | ---: |"])
    for name, s in result["averages"].items():
        lines.append(f'| {name} | {s["small_wrong_cost"]:.3f} | {s["small_overshoot_cost"]:.3f} | '
                     f'{s["small_help"]:.3f} | {s["small_cost"]:.3f} | {s["large_cost"]:.3f} |')
    return "\n".join(lines) + "\n"
