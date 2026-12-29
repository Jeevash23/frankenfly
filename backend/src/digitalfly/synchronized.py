"""Locked DNa01 calcium, camera and treadmill replay. See docs/SYNCHRONIZED-PLAN.md."""
import hashlib
import io
import json
import re
import zipfile

import numpy as np
from PIL import Image
from scipy.signal import lfilter

from digitalfly import compare, forecast_controls as controls, motor_study, steering, transfer, unseen, vnc
from digitalfly.neural import cord

PLAN = vnc.ROOT / "docs/SYNCHRONIZED-PLAN.md"
CLOCK = vnc.ROOT / "docs/SYNCHRONIZED-CLOCK.md"
MANIFEST = vnc.ROOT / "data/recordings/downloads.json"
STATIC = "Static"
VIDEO = "Static + motion"
DYNAMIC = "VNC"
PRIMARY = "VNC + motion"
SHIFT = "VNC + shifted motion"
MEAN = "VNC + mean gain"
ZERO = "Zero"
# Green/red ROI centers in image pixels and camera strips (top, bottom, x boundaries,
# head on right). Fixed from inspection of images alone.
TRIALS = {
    "170516_fly1_1410": (((83, 110), (195, 95)), (210, 250, (100, 255, 392, 570), True)),
    "170516_fly2_1600": (((99, 78), (194, 105)), (250, 293, (105, 260, 360, 530), True)),
    "170523_fly3_1346": (((56, 80), (225, 75)), (177, 213, (90, 265, 385, 540), True)),
    "170523_fly4_1458": (((47, 86), (201, 70)), (208, 245, (95, 275, 365, 520), True)),
}


def fingerprint(values):
    return hashlib.sha256(np.ascontiguousarray(values, dtype="<f8").tobytes()).hexdigest()


def check_clock(times):
    if times.ndim != 1 or len(times) < 2 or not np.isfinite(times).all() or np.min(np.diff(times)) <= 0:
        raise ValueError("Expected a strictly increasing finite time series.")


def seconds(strings):
    dates = np.asarray(strings, dtype="datetime64[us]")
    if np.isnat(dates).any():
        raise ValueError("Invalid experiment timestamp.")
    return dates.astype(np.int64) * 1.e-6


def microscope_times(counter, step, pulse):
    """Map completed three-scan frames into seconds relative to the first camera pulse."""
    check_clock(pulse)
    if (step.shape != counter.shape or counter.ndim != 1 or not np.isfinite(step).all()
            or counter[0] != 0 or counter[-1] % 3 or not np.isin(np.diff(counter), [0, 1]).all()):
        raise ValueError("Invalid microscope clock.")
    active = np.flatnonzero(step > 9)
    if len(active) < 2:
        raise ValueError("Missing camera step.")
    start, stop = int(active[0]), int(active[-1])
    scans = np.flatnonzero(np.diff(counter)) + 1
    return (scans[2::3]-start) * ((pulse[-1]-pulse[0]) / (stop-start))


def fluorescence(green, red, dt):
    """Normalize two extracted calcium traces, using the published minimum window ratio."""
    if (green.ndim != 2 or green.shape[1] != 2 or green.shape != red.shape
            or not np.isfinite(dt) or dt <= 0 or not np.isfinite([green, red]).all()
            or np.min(green) <= 0 or np.min(red) <= 0):
        raise ValueError("Expected positive bilateral intensities.")
    width = int(2.5/dt)
    if not 1 <= width < len(green):
        raise ValueError("Insufficient imaging history.")
    def rolling(values):
        return np.lib.stride_tricks.sliding_window_view(values, width, axis=0).mean(-1)
    base = (rolling(green)/rolling(red)).min(axis=0)
    return 100 * (green/red/base - 1)


def intensities(trial, name, centers, count):
    """Track red structural signal locally on registered frames, then use the same masks for both channels."""
    from scipy.ndimage import uniform_filter
    y, x = np.ogrid[-14:15, -6:7]
    mask = (x/6)**2 + (y/14)**2 <= 1
    values = np.empty((2, count, 2))
    def stack(channel):
        return Image.open(io.BytesIO(trial.read(name+"/registered/"+channel+".tif")))
    with stack("GC6s") as green, stack("tdTom") as red:
        if any(s.size != (256, 192) or s.n_frames != count for s in (green, red)):
            raise ValueError("Unexpected registered stack shape.")
        for index in range(count):
            green.seek(index)
            red.seek(index)
            images = np.asarray(green), np.asarray(red)
            for side, (cx, cy) in enumerate(centers):
                patch = images[1][cy-60:cy+61, cx-22:cx+23].astype(float)
                score = uniform_filter(patch, size=(25, 11))[14:-14, 6:-6]
                row, col = np.unravel_index(score.argmax(), score.shape)
                r, c = cy-60+row, cx-22+col
                for j, frame in enumerate(images):
                    values[j, index, side] = frame[r:r+29, c:c+13][mask].mean()
    return values


def leg_motion(previous, current, elapsed):
    """Bright silhouette change rate per strip. This is not a joint-angle measurement."""
    if (not np.isfinite(elapsed) or elapsed <= 0 or len(previous) != 3 or len(current) != 3
            or any(a.shape != b.shape or a.dtype != bool or b.dtype != bool
                   for a, b in zip(previous, current))):
        raise ValueError("Expected three matched leg masks and a positive interval.")
    return np.array([np.count_nonzero(a ^ b) / max(1, np.count_nonzero(a | b))
                     for a, b in zip(previous, current)]) / elapsed


def video(raw, crop):
    top, bottom, bounds, head_right = crop
    with zipfile.ZipFile(io.BytesIO(raw)) as camera:
        names = sorted(name for name in camera.namelist() if re.fullmatch(r"behavior_imgs/frame\d+\.jpg", name))
        clock = np.loadtxt(io.BytesIO(camera.read("behavior_imgs/cam_tstamps.csv")))
        check_clock(clock)
        ids = np.array([int(name[-8:-4]) for name in names])
        if len(ids) != len(clock) or not np.all(np.diff(ids) == 1):
            raise ValueError("Camera sequence does not match its clock.")
        motion = np.zeros((len(clock), 3))
        previous = None
        for i, name in enumerate(names):
            with Image.open(io.BytesIO(camera.read(name))) as frame:
                strip = np.asarray(frame.convert("L").crop((0, top, 640, bottom))) > 160
            masks = [strip[:, a:b] for a, b in zip(bounds, bounds[1:])]
            if head_right:
                masks.reverse()
            if i:
                motion[i] = leg_motion(previous, masks, clock[i]-clock[i-1])
            previous = masks
    return clock-clock[0], motion


def observations(path, layout):
    try:
        import h5py
    except ImportError:
        raise ValueError("Reading the optional ThorSync recordings needs h5py from the NWB extra.") from None
    name = path.stem
    centers, crop = layout[name]
    with zipfile.ZipFile(path) as trial:
        pulse_path, = [n for n in trial.namelist() if n.startswith(name+"/") and n.endswith("timeStamps.txt")]
        pulse = seconds(trial.read(pulse_path).decode().splitlines())
        with h5py.File(io.BytesIO(trial.read(name+"/Episode001.h5")), "r") as sync:
            times = microscope_times(sync["CI/Frame Counter"][:].ravel(),
                                     sync["AI/timeStamp Step"][:].ravel(), pulse)
        check_clock(times)
        dt = float(np.median(np.diff(times)))
        g, r = intensities(trial, name, centers, len(times))
        calcium = fluorescence(g, r, dt)
        camera, motion = video(trial.read(name+"/behavior_imgs.zip"), crop)
    end = min(times[-1], camera[-1], pulse[-1]-pulse[0])
    grid = np.arange(max(0., times[0]), end, transfer.DT)
    observed = np.searchsorted(times, grid, side="right")-1
    held = calcium[observed]
    speed = motion[np.searchsorted(camera, grid, side="right")-1]
    summary = dict(source=name, camera_frames=len(camera), neural_frames=len(times), image_hz=1/dt,
                   camera_hz=(len(camera)-1)/camera[-1], max_frame_gap_s=float(np.diff(camera).max()),
                   camera_end_s=float(camera[-1]), neural_end_s=float(times[-1]),
                   pulse_end_s=float(pulse[-1]-pulse[0]), centers=centers, crop=crop,
                   calcium_percentiles=np.percentile(calcium, [5, 50, 95], axis=0).tolist(),
                   motion_percentiles=np.percentile(motion, [5, 50, 95], axis=0).tolist(),
                   calcium_sha256=fingerprint(held), motion_sha256=fingerprint(speed))
    return pulse[0], grid, held[:, 1]-held[:, 0], speed, summary, (g/r, observed)


def read_inputs(path):
    return observations(path, TRIALS)[:5]


def leg_kernel():
    """Decompose exactly the same DNa01 response into signed contributions per leg."""
    model = cord.Cord(cord.load())
    h = np.empty((160, 6))
    for i in range(len(h)):
        model.integrate(np.array([float(i == 0), 0., 0.]), transfer.DT)
        h[i] = model.legs / model.scale
    h[:, :3] *= -1
    if not np.isclose(h.sum(), model.gains[0]/model.scale, rtol=0, atol=1.e-10):
        raise ValueError("Incomplete leg response.")
    return h


def motion_gains(speed):
    """Same 30 ms speed inhibition as Cord.sense_joints with a shared view of the two sides."""
    if speed.ndim != 2 or speed.shape[1] != 3 or not np.isfinite(speed).all() or (speed < 0).any():
        raise ValueError("Expected three nonnegative motion traces.")
    decay = np.exp(-transfer.DT/.030)
    inhibition = .4*np.tanh(speed/30.)
    gains = 1. - lfilter([1.-decay], [1., -decay], inhibition, axis=0)
    return np.tile(gains, (1, 2))


def predict(contrast, gains, h):
    if (contrast.ndim != 1 or len(contrast) <= 50 or gains.shape != (len(contrast), 6)
            or h.ndim != 2 or h.shape[1] != 6 or not all(np.isfinite(a).all() for a in (contrast, gains, h))):
        raise ValueError("Expected aligned finite activity, gains and six leg responses.")
    x = unseen.shrink(transfer.adapted(contrast[None, :]))[0]
    legs = np.column_stack([lfilter(k, [1.], x) for k in h.T])
    steady = x[:, None] * h.sum(axis=0)
    def turn(pools, delay=15):
        command = cord.LIMIT*np.tanh(pools.sum(axis=1)/cord.LIMIT)
        return transfer.delay(command[None, :], delay)[0, 50:]
    return {STATIC: turn(steady, 16), VIDEO: turn(steady*gains, 16), DYNAMIC: turn(legs),
            PRIMARY: turn(legs*gains), SHIFT: turn(legs*np.roll(gains, len(x)//2, axis=0)),
            MEAN: turn(legs*gains.mean(axis=0)), ZERO: np.zeros(len(x)-50)}


def prepare(path, h):
    epoch, grid, contrast, speed, meta = read_inputs(path)
    gains = motion_gains(speed)
    if panel := controls.current():
        panel.inputs[path.stem] = contrast, gains
    all_predictions = {}
    for k in (1., .5, 2.):
        raw = predict(k*contrast, gains, h)
        all_predictions[str(k)] = raw
    meta.update(predictions_sha256={k: {key: fingerprint(p) for key, p in group.items()}
                                    for k, group in all_predictions.items()},
                mean_gains=gains.mean(axis=0).tolist(), grid_sha256=fingerprint(grid[50:]))
    return meta, epoch, grid[50:], all_predictions


def ball(path, epoch):
    """Read only during scoring. The two horizontal sensors use the authors' published gains."""
    with zipfile.ZipFile(path) as trial:
        key, = [key for key in trial.namelist() if key.startswith(path.stem+"/") and key.endswith("_opflow.txt")]
        lines = trial.read(key).decode().splitlines()
    t = seconds([line.split("\t")[-1].strip() for line in lines])-epoch
    x = np.loadtxt(lines, usecols=(0, 2))
    check_clock(t)
    if not np.isfinite(x).all():
        raise ValueError("Non-finite optical flow.")
    return t, 180*(1.49*x[:, 0] + 1.43*x[:, 1])


def sample_clock(stamps):
    """Row stamps mark host batches. Use sample order between the two experiment endpoints."""
    check_clock(stamps)
    return np.linspace(stamps[0], stamps[-1], len(stamps))


def target(t, velocity, grid, half):
    """Finite, fully supported centered target windows. Preserve the original time index."""
    check_clock(t)
    check_clock(grid)
    if velocity.shape != t.shape or not np.isfinite(velocity).all() or not 0 < half <= .05:
        raise ValueError("Invalid steering samples or window.")
    left = np.searchsorted(t, grid-half)
    right = np.searchsorted(t, grid+half)
    keep = (grid-half >= t[0]) & (grid+half <= t[-1]) & (right > left)
    if not keep.any():
        raise ValueError("No shared clock support.")
    acc = np.r_[0., np.cumsum(velocity)]
    return keep, (acc[right[keep]]-acc[left[keep]])/(right-left)[keep]


def summarize(rows):
    names = list(dict.fromkeys(r["predictor"] for r in rows))
    sources = list(dict.fromkeys(r["source"] for r in rows))
    lookup = {(r["source"], r["predictor"]): r for r in rows}
    if not rows or len(lookup) != len(rows) or len(rows) != len(names)*len(sources) or PRIMARY not in names:
        raise ValueError("Expected exactly one score per fly and method.")
    averages = {name: {} for name in names}
    for name, summary in averages.items():
        both = np.ones(len(sources), dtype=bool)
        for metric in ("rmse", "mae"):
            def values(key):
                return np.array([lookup[source, key][metric+"_deg_s"] for source in sources])
            delta = values(PRIMARY)-values(name)
            both &= delta < 0
            summary[metric] = float(values(name).mean())
            summary[metric+"_primary_minus_method"] = motor_study.paired_delta(delta)
        summary["primary_both_wins"] = int(both.sum())
        summary["primary_lower_on_both"] = all(summary[m+"_primary_minus_method"]["change"] < 0
                                               for m in ("rmse", "mae"))
    return averages


def freeze(folder):
    records = {r["name"]: r for r in json.loads(MANIFEST.read_text())}
    h = leg_kernel()
    trials = {}
    for name in TRIALS:
        path = folder / (name+".zip")
        if not path.is_file():
            raise ValueError(f"Missing {path.name}. Run scripts/fetch_recording.py {path.name}.")
        digest = steering.digest(path)
        if digest != records[path.name]["sha256"]:
            raise ValueError(f"Unexpected archive checksum for {path.name}.")
        trials[path] = prepare(path, h)
        trials[path][0]["archive_sha256"] = digest
    return trials


def score(trials):
    cases = {"primary": ("1.0", .05, 1), "half scale": ("0.5", .05, 1), "double scale": ("2.0", .05, 1),
             "reverse sign": ("1.0", .05, -1), "50 ms yaw": ("1.0", .025, 1),
             "host timestamps": ("1.0", .05, 1)}
    rows, recordings = [], []
    for path, (meta, epoch, grid, bank) in trials.items():
        check_grid = controls.current() is not None or "grid_sha256" in meta
        if ((check_grid and fingerprint(grid) != meta.get("grid_sha256")) or
                {k: {m: fingerprint(p) for m, p in data.items()} for k, data in bank.items()}
                != meta["predictions_sha256"]):
            raise ValueError("Synchronized predictions or clock changed after freezing.")
        stamps, velocity = ball(path, epoch)
        t = sample_clock(stamps)
        record = dict(meta, sensor_samples=len(t), sensor_gap_max_s=float(np.diff(stamps).max()),
                      median_stamp_step_s=float(np.median(np.diff(stamps))), sensor_hz=float(1/(t[1]-t[0])))
        for case, (scale, half, sign) in cases.items():
            keep, yaw = target(stamps if case == "host timestamps" else t, velocity, grid, half)
            if case == "primary":
                if panel := controls.current():
                    from digitalfly.forecast_descending import imaging
                    imaging(panel, path.stem, keep, yaw, bank[scale])
                record.update(scored=len(yaw), yaw_sha256=fingerprint(yaw), time_sha256=fingerprint(grid[keep]))
            for method, samples in bank[scale].items():
                pred = samples[keep]
                rows.append(dict(source=path.stem, condition=case, predictor=method, samples=len(yaw),
                                 mean_abs_prediction=float(np.abs(pred).mean()), **compare._turn_score(sign*yaw, pred)))
        recordings.append(record)
    groups = {case: summarize([row for row in rows if row["condition"] == case]) for case in cases}
    return dict(cohort="synchronized", primary=PRIMARY, baseline=STATIC, protocol_sha256=steering.digest(PLAN),
                clock_sha256=steering.digest(CLOCK), graph_sha256=cord.SHA, rows=rows, recordings=recordings, averages=groups.pop("primary"),
                sensitivity=groups, source="Chen, Hermans et al., doi:10.7910/DVN/ITSOAQ, CC0 1.0",
                assumptions="Offline calcium as activity, right minus left, one Hz per percentage point. "
                            "Video motion gates homologous pools. Joint angles and contact are unobserved.")


def markdown(result):
    lines = ["# Synchronized DNa01 replay", "", result["source"], "", result["assumptions"], "",
             "The flow clock uses uniform sample spacing between host endpoints. The initial, batched timestamp "
             "pass is a diagnostic. This correction followed first scoring. Predictions stayed frozen.", "",
             "Errors in °/s, equal weight per fly. Negative changes favor VNC + motion. "
             "Intervals are descriptive 95% resamples of whole flies.", "",
             "| Model | RMSE | MAE | VNC + motion wins both |", "| --- | ---: | ---: | ---: |"]
    for key, stats in result["averages"].items():
        wins = "—" if key == PRIMARY else f'{stats["primary_both_wins"]}/{len(result["recordings"])}'
        lines.append(f'| {key} | {stats["rmse"]:.5f} | {stats["mae"]:.5f} | {wins} |')
    lines += ["", "## VNC + motion minus each control", ""]
    for key, stats in result["averages"].items():
        if key == PRIMARY:
            continue
        parts = []
        for metric in ("rmse", "mae"):
            d = stats[metric+"_primary_minus_method"]
            lo, hi = d["interval"]
            parts.append(f'{metric.upper()} {d["change"]:+.5f} [{lo:+.5f}, {hi:+.5f}]')
        lines.append(f'- {key} — '+", ".join(parts))
    lines.extend(["", "## Sensitivity of primary minus static", ""])
    for key, group in result["sensitivity"].items():
        stats = group[STATIC]
        lines.append(f'- {key} — RMSE {stats["rmse_primary_minus_method"]["change"]:+.5f}, '
                     f'MAE {stats["mae_primary_minus_method"]["change"]:+.5f}')
    return "\n".join(lines)+"\n"
