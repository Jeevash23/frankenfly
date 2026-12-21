"""Body-relative pose adapter for the local, unmodified Ispizua et al. running archive."""
import json

import numpy as np
from scipy.signal import lfilter

from digitalfly import forecast_controls as controls
from digitalfly import contact_checks, foothold, phase, steering
from digitalfly.foothold import DECAY, DYNAMIC, STATIC

PLAN = phase.PLAN.with_name("OVERGROUND-PLAN.md")
LOCK = PLAN.with_name("OVERGROUND-FORECASTS.json")
FILE = "Full_running_dataset.h5"
SHA = "221d930b5755c163de843fec2a953fa1b9dc6dd95e95b643231327274a5408ee"
SIZE = 3303870746
N = 2213
N_FLY = 53
FRAMES = 653919
HZ = 800
BLOCK = 8
WARM = 10
LOOKAHEAD = 160
MINIMUM = (WARM+1)*BLOCK+LOOKAHEAD
LEGS = tuple(f"T{i}{side}" for side in "LR" for i in (1, 2, 3))
JOINTS = ("Tro", "FeTi", "TiTa", "TaTip")
FLAT = "Flat ground"
HOLD = "One in three"
CURRENT = "Recent support"
CLOCK = "Clock"


def open_data(path):
    if not path.is_file() or path.stat().st_size != SIZE or steering.digest(path) != SHA:
        raise ValueError(f"Expected the original local {FILE}. See docs/OVERGROUND.md.")
    try:
        import h5py
    except ImportError as exc:
        raise ValueError("The overground study requires ./scripts/setup.sh --with nwb.") from exc
    return h5py.File(path, "r")


def catalog(data):
    info = data["info"]
    if len(data) != N+1 or set(data) != {"info", *(f"bout_{i:04}" for i in range(N))}:
        raise ValueError("Unexpected running bout catalog.")
    names = [info["kp_names"][str(i)][()].decode() for i in range(50)]
    if len(set(names)) != 50 or names[:4] != ["Scutellum", "WingL_base", "WingR_base", "Antenna_Base"]:
        raise ValueError("Unexpected landmark order.")
    limbs = np.array([[names.index(f"{leg}_{joint}") for joint in JOINTS] for leg in LEGS])
    identities = np.array([info["fly_ids"][str(i)][()].decode() for i in range(N)])
    unique, fly = np.unique(identities, return_inverse=True)
    lengths = info["clip_lengths"][:]
    start, end = info["start_frames"][:], info["end_frames"][:]
    if (len(unique) != N_FLY or lengths.shape != (N,) or lengths.sum() != FRAMES
            or not np.array_equal(end-start+1, lengths)):
        raise ValueError("Unexpected identity or frame counts.")
    for j in range(N_FLY):
        idx = np.flatnonzero(fly == j)
        order = idx[np.argsort(start[idx])]
        if np.any(start[order[1:]] <= end[order[:-1]]):
            raise ValueError("Overlapping running bouts.")
    audit = info["curation"]
    clean = ((audit["orig_end_frame"][:]-audit["orig_start_frame"][:]+1 == audit["orig_clip_length"][:])
             & (audit["action"][:] == b"keep"))
    for b, n in enumerate(lengths):
        if n < MINIMUM:
            continue
        ds = data[f"bout_{b:04}"]["kp_data"]
        if ds.shape != (n, 150):
            raise ValueError("Unexpected landmark count or clock.")
        yield b, f"Fly-{fly[b]+1:02}", ds, limbs, bool(clean[b])


def norm(v):
    return np.linalg.norm(v, axis=-1)


def body_inputs(points, limbs):
    """Project tips in each individual frame. Do not compute a heading time series here."""
    if (points.ndim != 3 or points.shape[1:] != (50, 3) or len(points) % BLOCK
            or not len(points) or not np.isfinite(points).all()):
        raise ValueError("Expected whole blocks of finite 3D landmarks.")
    forward = points[:, 3, :2]-points[:, 0, :2]
    length = norm(forward)
    if np.min(length) < 1.e-6:
        raise ValueError("Undefined anterior axis.")
    forward = forward/length[:, None]
    right = forward[:, ::-1]*np.array([1., -1.])
    legs = points[:, limbs, :]
    origin = .5*(points[:, 1]+points[:, 2])
    relative = 10*(legs[:, :, 3]-origin[:, None])  # model units to mm
    tip = np.stack([np.sum(relative[:, :, :2]*axis[:, None], axis=2) for axis in (forward, right)]
                   + [relative[:, :, 2]], axis=2)
    a = legs[:, :, 0]-legs[:, :, 1]
    b = legs[:, :, 2]-legs[:, :, 1]
    length = norm(a)*norm(b)
    if np.min(length) < 1.e-10:
        raise ValueError("Undefined knee angle.")
    angle = np.arccos(np.clip(np.sum(a*b, axis=2)/length, -1., 1.))
    return tip.reshape(-1, BLOCK, 6, 3).mean(1), angle.reshape(-1, BLOCK, 6).mean(1)


def predictions(claw, knee, bank, *, unit=None):
    p, _ = foothold.forecast(claw, knee, 100, bank, short=True)
    h = bank["mixed"]
    p[HOLD] = contact_checks.held(p[STATIC], h, 3)
    p["Two samples"] = lfilter([h[0], 1.-h[0]], [1.], p[STATIC])
    p["One pole"] = lfilter([h[0]], [1., h[0]-1.], p[STATIC])
    support, swing, pose, _ = foothold.signals(claw, knee, 100, short=True, flat=True)
    p[FLAT] = DECAY*lfilter(h, [1.], .5*(support+swing)+pose)
    p["Flat static"] = DECAY*(.5*(support+swing)+pose)
    p["Decayed support"] = DECAY*p["Instant support rotation"]
    t = np.arange(WARM, len(knee))
    p[CURRENT] = p["Instant support rotation"][np.maximum(0, np.arange(len(knee))[:, None]-np.arange(10))].mean(1)
    if unit is not None and (panel := controls.current()):
        panel.segment(p[STATIC], t, 100, key=unit)
    return t, {k: x[t] for k, x in p.items()}


def concatenate(parts):
    return {k: {name: np.concatenate([row[name] for row in rows]) for name in rows[0]}
            for k, rows in parts.items()}


def freeze(path):
    bank, parts, counts = foothold.kernels(100), {}, {}
    with open_data(path) as data:
        for b, fly, ds, limbs, clean in catalog(data):
            # Every input frame is at least 200 ms from the end. No padding or stitching.
            n = (len(ds)-LOOKAHEAD)//BLOCK*BLOCK
            points = ds[:n].astype(float).reshape(-1, 50, 3)
            t, p = predictions(*body_inputs(points, limbs), bank, unit=fly)
            clock = (t+1)*BLOCK-1
            p[CLOCK] = np.column_stack((np.full(len(t), b), clock, np.full(len(t), int(clean)), len(ds)-clock-1))
            parts.setdefault(fly, []).append(p)
            counts[fly] = counts.get(fly, 0)+1
    series = concatenate(parts)
    windows = {k: len(s[DYNAMIC]) for k, s in series.items()}
    if (sum(counts.values()) != 1180 or len(series) != N_FLY or sum(windows.values()) != 20779
            or any(not np.isfinite(v).all() for row in series.values() for v in row.values())):
        raise ValueError("Running forecast coverage differs from the declared cohort.")
    return series, dict(plan=steering.digest(PLAN), graph=foothold.cord.SHA, input=SHA, counts=counts,
                        windows=windows, hashes=phase.hashes(series))


def angles(axis):
    if axis.ndim != 2 or axis.shape[1] != 2 or not np.isfinite(axis).all() or np.min(norm(axis)) < 1.e-6:
        raise ValueError("Undefined heading control.")
    return np.degrees(np.unwrap(np.arctan2(axis[:, 1], axis[:, 0])))


def responses(landmarks, clock):
    """Left-positive changes between endpoints, including when they cross the angle branch cut."""
    if (landmarks.ndim != 3 or landmarks.shape[1:] != (4, 2) or not np.isfinite(landmarks).all()
            or not clock.size or clock.min() < 80 or clock.max()+LOOKAHEAD >= len(landmarks)):
        raise ValueError("Incomplete heading windows.")
    forward = landmarks[:, 3]-landmarks[:, 0]
    main = angles(forward)
    wing = angles(landmarks[:, 2]-landmarks[:, 1])
    # Trimming a duplicate prefix can move the first endpoint off the file's original grid.
    start = (clock[0]+1) % BLOCK
    if np.any((clock+1) % BLOCK != start):
        raise ValueError("Heading block endpoints must share one clock.")
    vector = forward[start:]
    blocks = angles(vector[:len(vector)//BLOCK*BLOCK].reshape(-1, BLOCK, 2).mean(1))
    j = (clock-start)//BLOCK
    before = np.diff(main[clock[:, None]+np.arange(-80, 1, BLOCK)], axis=1)*100
    late = clock+240 < len(main)
    last = np.zeros(len(clock))
    last[late] = 10*(main[clock[late]+240]-main[clock[late]+160])
    return dict(primary=10*(main[clock+160]-main[clock+80]), wing=10*(wing[clock+160]-wing[clock+80]),
                smoothed=10*(blocks[j+20]-blocks[j+10]), current=10*(main[clock]-main[clock-80]),
                quiet=abs(before).max(1) < 10., early=10*(main[clock+80]-main[clock]),
                late=last, complete=late)


def targets(path, series, meta):
    if (json.loads(LOCK.read_text()) != meta or meta["input"] != SHA or meta["graph"] != foothold.cord.SHA
            or meta["plan"] != steering.digest(PLAN) or meta["hashes"] != phase.hashes(series)
            or any(x.shape != ((meta["windows"][k], 4) if name == CLOCK else (meta["windows"][k],))
                   for k, row in series.items() for name, x in row.items())):
        raise ValueError("Changed running protocol or inputs. Refusing to decode heading.")
    by_fly = {}
    with open_data(path) as data:
        for b, fly, ds, _, _ in catalog(data):
            ids = series[fly][CLOCK]
            clock = ids[ids[:, 0] == b, 1].astype(int)
            if not np.array_equal(clock, np.arange(MINIMUM-1-LOOKAHEAD, len(ds)-LOOKAHEAD, BLOCK)):
                raise ValueError("Incomplete or unordered bout windows.")
            landmarks = ds[:, :12].astype(float).reshape(-1, 4, 3)[:, :, :2]
            by_fly.setdefault(fly, []).append(responses(landmarks, clock))
    targets = concatenate(by_fly)
    if (panel := controls.current()) and panel.cohort == "overground-test":
        for fly, values in targets.items():
            panel.consume("Running", fly, values["primary"], series[fly][DYNAMIC], key=fly)
    return targets
