"""Wind-tunnel locomotion, recorded kinematics only. No pose or neural inputs."""
from pathlib import Path
import json

import numpy as np
from scipy.io import loadmat

from digitalfly import phase, steering, synchronized, vnc

PLAN = phase.PLAN.with_name("PERSISTENCE-PLAN.md")
LOCK = PLAN.with_name("PERSISTENCE-CLOCKS.json")
MANIFEST = synchronized.MANIFEST.with_name("arena-downloads.json")
GROUPS = ("PDB", "EmptySplit")
CONDITIONS = {"odor": "res10salwaysonalwaysoff", "blank": "resblankalwaysonalwaysoff"}
STEP = 5  # 100 ms at the nominal 50 Hz
BINS = 40
WARM = STEP*BINS


def sample_index(x, y, clock, angle):
    """Find complete trials and cutoffs, independently of turning speed or sign."""
    if (x.ndim != 2 or not x.shape == y.shape == angle.shape or not x.shape[1]
            or clock.ndim != 2 or clock.shape[1] != x.shape[1] or len(clock)-len(x) not in (0, 1)
            or len(x) < WARM+2*STEP+1):
        raise ValueError("Need aligned 50 Hz wind-tunnel trials.")
    valid = np.logical_and.reduce([np.isfinite(a).all(0) for a in (x, y, angle, clock)])
    if not valid.any():
        raise ValueError("No complete trial for this fly.")
    dt = np.diff(clock[:, valid], axis=0)
    if (dt <= 0).any() or np.max(abs(dt.mean(0)-.020)) > .001:
        raise ValueError("Unexpected sampling clock.")
    u = np.arange(WARM, len(x)-2*STEP, STEP)
    j = np.repeat(np.flatnonzero(valid), len(u))
    i = np.tile(u, valid.sum())
    dx, dy = x[i, j]-x[i-STEP, j], y[i, j]-y[i-STEP, j]
    return dict(time=i, column=j, speed=np.hypot(dx, dy)*10.)


def text(a):
    if np.asarray(a).size != 1:
        raise ValueError("Ambiguous recording label.")
    return str(np.asarray(a).item())


def records(path):
    data = loadmat(path, struct_as_record=False)
    variables = [k for k in data if not k.startswith("_")]
    if len(variables) != 1 or data[variables[0]].shape != (1, 1):
        raise ValueError("Expected one control dataset.")
    dataset = data[variables[0]][0, 0]
    for condition, field in CONDITIONS.items():
        seen = set()
        for c in getattr(dataset, field).ravel():
            key = (text(c.date), text(c.experiment), text(c.fly))
            if key in seen or c.lightstimulus.any() or bool(c.stimulus.any()) != (condition == "odor"):
                raise ValueError("Repeated fly or unexpected condition.")
            seen.add(key)
            yield condition, key, c


def initial_speeds(x, y, columns):
    """Nonoverlapping displacement speeds preceding the first 100 ms cutoff bin in each trial."""
    frames = np.arange(0, WARM, STEP)
    dx = np.diff(x[frames, :][:, columns], axis=0)
    dy = np.diff(y[frames, :][:, columns], axis=0)
    return (10.*np.hypot(dx, dy)).T


def check_file(path, group, *, include_prefix=False):
    parts, info = {}, {}
    dates, times, positions = set(), set(), set()
    for condition, key, c in records(path):
        session = "-".join(key[:2])
        record = "-".join((group, condition, *key))
        if record in info or not c.x.shape == c.y.shape == c.theta.shape or len(c.timestamp) != c.x.shape[1]:
            raise ValueError("Unexpected trial identity or position shape.")
        for j, stamp in enumerate(c.timestamp):
            trial = (*key, text(stamp))
            fingerprint = synchronized.fingerprint(np.stack([c.x[:, j], c.y[:, j]]))
            if trial in times or fingerprint in positions:
                raise ValueError("Repeated trajectory or timestamp for one fly.")
            times.add(trial)
            positions.add(fingerprint)
        dates.add(session)
        row = sample_index(c.x, c.y, c.time, c.theta)
        if include_prefix:
            row["prefix"] = initial_speeds(c.x, c.y, np.unique(row["column"]))
        parts[record] = row
        info[record] = dict(group=group, condition=condition, session=session, frames=len(c.x), trials=c.x.shape[1],
                            complete=len(np.unique(row["column"])), windows=len(row["time"]),
                            extra_clock=len(c.time)-len(c.x))
    return parts, info, dates


def files(folder, manifest, groups):
    checked = vnc.verified(folder, manifest)
    items = json.loads(manifest.read_text())
    by_group = {item["group"]: checked[item["name"]] for item in items}
    if len(items) != len(groups) or set(by_group) != set(groups):
        raise ValueError("Expected both control groups.")
    return by_group


def freeze(folder, *, plan=PLAN, manifest=MANIFEST, groups=GROUPS, previous=(), include_prefix=False):
    paths = files(folder, manifest, groups)
    series, info, seen = {}, {}, set(previous)
    for group, path in paths.items():
        parts, details, dates = check_file(path, group, include_prefix=include_prefix)
        if dates & seen:
            raise ValueError("Check for shared session identities between groups.")
        seen.update(dates)
        series.update(parts)
        info.update(details)
    meta = dict(plan=steering.digest(plan), manifest=steering.digest(manifest),
                inputs={k: steering.digest(p) for k, p in paths.items()}, records=info, hashes=phase.hashes(series))
    return series, meta


def verified(folder, series, meta, *, plan=PLAN, lock=None, manifest=MANIFEST, groups=GROUPS):
    def expected(key, field):
        info = meta["records"][key]
        if field == "prefix":
            return info["complete"], BINS-1
        return (info["windows"],)
    if (meta != json.loads((lock or LOCK).read_text()) or meta["plan"] != steering.digest(plan)
            or meta["manifest"] != steering.digest(manifest) or meta["hashes"] != phase.hashes(series)
            or any(v.shape != expected(key, field) for key, row in series.items() for field, v in row.items())):
        raise ValueError("Changed motion clocks, positions or protocol. Refusing the persistence replay.")
    for group, path in files(folder, manifest, groups).items():
        for condition, fly, c in records(path):
            key = "-".join((group, condition, *fly))
            yield key, c, series[key]


def components(heading, clock, indices):
    """Average angular velocities in 40 nonoverlapping past bins, plus the separate forecast target."""
    i, j = indices["time"], indices["column"]
    if (heading.ndim != 2 or clock.ndim != 2 or clock.shape[1] != heading.shape[1]
            or len(clock)-len(heading) not in (0, 1) or i.ndim != 1 or i.shape != j.shape or not len(i)
            or any(not np.issubdtype(a.dtype, np.integer) for a in (i, j))
            or i.min() < WARM or i.max()+2*STEP >= len(heading) or j.min() < 0 or j.max() >= heading.shape[1]
            or not np.isfinite(heading[:, np.unique(j)]).all()):
        raise ValueError("Incomplete heading, trial or time index.")
    # Within each column, accumulate signed principal increments without looking ahead.
    raw = np.unwrap(heading, axis=0, period=360.)
    ticks = i[:, None]-STEP*np.arange(BINS+1)
    history = -10.*np.diff(raw[ticks, j[:, None]], axis=1)
    def future(a):
        return a[i+2*STEP, j]-a[i+STEP, j]
    def recent(a):
        return a[i, j]-a[i-STEP, j]
    if min(recent(clock).min(), future(clock).min()) <= 0.:
        raise ValueError("Reversed or missing time stamps.")
    smooth = (raw+raw[np.maximum(np.arange(len(raw))-1, 0)]+raw[np.maximum(np.arange(len(raw))-2, 0)])/3.
    def clean(end):
        frames = raw[end[:, None]-np.arange(STEP+1), j[:, None]]
        return (abs(np.diff(frames, axis=1)) < 90.).all(1)
    return dict(history=history, target=10.*future(raw), clean=clean(i) & clean(i+2*STEP),
                smooth_previous=10.*recent(smooth), smooth_target=10.*future(smooth),
                timed_previous=recent(raw)/recent(clock), timed_target=future(raw)/future(clock),
                timed_speed=indices["speed"]*.1/recent(clock))
