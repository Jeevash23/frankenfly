"""Synchronize the conditional-width sensitivity study. Keep cutoff and guard in samples."""
import csv

import numpy as np

from digitalfly import foothold, foothold_study as contact, native_response as native
from digitalfly import phase, synchronized, turn_range

PLAN = contact.PLAN.with_name("QUIET-PLAN.md")
LOCK = PLAN.with_name("QUIET-INPUTS.json")
CHEN = "Chen"
NATIVE = "Aymanns"
GUARDS = (3, 0, 6)


def population(path, line):
    """Use all available regions. The published camera-rate series is offline and interpolated."""
    with path.open() as stream:
        header = next(csv.reader(stream))
    names = ["Date", "Fly", "Trial", "ROI", "Frame_times", "dFF", "dFF_processing"]
    if any(header.count(name) != 1 for name in names):
        raise ValueError(f"Missing or ambiguous calcium field in {line}.")
    data = np.loadtxt(path, delimiter=",", skiprows=1, usecols=[header.index(k) for k in names], ndmin=2,
                      converters={header.index("dFF_processing"): lambda x: 1. if x in ("raw", b"raw") else 0.})
    if (not len(data) or not np.isfinite(data).all() or not (data[:, :4] == np.floor(data[:, :4])).all()
            or not (data[:, -1] == 1.).all() or len(np.unique(data[:, :2], axis=0)) != 1):
        raise ValueError(f"Invalid recording identities or fluorescence processing in {line}.")
    trials = {}
    for number in np.unique(data[:, 2]):
        rows = data[data[:, 2] == number]
        rois = np.unique(rows[:, 3])
        time = rows[rows[:, 3] == rois[0], 4]
        if (len(time) < 90 or np.max(abs(np.diff(time)-1./30.)) > .003
                or any(not np.array_equal(time, rows[rows[:, 3] == i, 4]) for i in rois[1:])):
            raise ValueError(f"Unexpected camera timing or region order in {line}.")
        values = np.array([rows[rows[:, 3] == i, 5] for i in rois])
        level = np.log(np.maximum(.01, 1.+values/100.)).mean(0)
        detail = dict(regions=len(rois), frames=len(time), clipped=int((values < -99.).sum()),
                      time_sha256=synchronized.fingerprint(time), log_sha256=synchronized.fingerprint(level))
        key = phase.trial_name((line, *map(int, rows[0, :3])))
        trials[key] = level, detail
    return trials


def change(trace, t, guard):
    """200 ms relative to the preceding second on the released 30 Hz clock."""
    if (guard < 0 or not isinstance(guard, int) or t.ndim != 1 or not t.size or trace.ndim != 1
            or not np.isfinite(trace).all() or not np.issubdtype(t.dtype, np.integer)
            or t[0] < guard+35 or t[-1] >= len(trace) or np.any(np.diff(t) <= 0)):
        raise ValueError("Invalid fluorescence history or guard.")
    samples = trace[t[:, None]-guard-np.arange(36)]
    return samples[:, :6].mean(1)-samples[:, 6:].mean(1)


def series(center, history, population_gain, old_gain, eligible):
    if (not len(center) or center.ndim != 1 or history.shape != (len(center), 20)
            or eligible.dtype.kind != "b" or any(v.shape != center.shape for v in (population_gain, old_gain, eligible))
            or not all(np.isfinite(z).all() for z in (center, history, population_gain, old_gain))
            or np.any(population_gain <= 0.) or np.any(old_gain <= 0.)):
        raise ValueError("Misaligned signal, motion or forecast.")
    motion = np.sqrt((abs(history[:, :5]).mean(1)+10.)/(abs(history[:, 5:]).mean(1)+10.)).clip(.6, 1.5)
    return dict(center=center, history=history, motion=motion, gain=population_gain, old=old_gain, valid=eligible)


def chen(center, support, trace, t, guard):
    if support.shape != trace.shape or center.shape != trace.shape:
        raise ValueError("Camera, pose and neural traces do not match.")
    history = turn_range.history(support, 30, t)
    gain = np.exp(change(trace, t, guard))
    valid = t >= guard+65
    old = np.ones(len(t))
    if valid.any():
        old[valid] = np.exp(change(trace, t[valid], guard+30))
    return series(center[t], history, gain, old, valid)


def datasets(folder):
    frozen, meta = contact.freeze(folder)
    targets = contact.targets(folder, frozen, meta)
    seen = set()
    for line in contact.LINES:
        for key, (trace, record) in population(phase.path_for(folder, line), line).items():
            if key in seen or key not in frozen or meta["trials"][key]["hz"] != 30:
                raise ValueError(f"Unexpected or repeated recording {key}.")
            seen.add(key)
            t, y, _, _ = contact.windows(targets[key], 30)
            p = frozen[key]
            inputs = {str(g): chen(p[foothold.DYNAMIC], p[turn_range.SUPPORT], trace, t, g) for g in GUARDS}
            yield CHEN, line, key, record, inputs, y
    if seen != set(frozen):
        raise ValueError("Missing calcium recording.")
    for key, record, v, target, _ in native.verified(folder):
        a = series(v[native.DYNAMIC], v["history"], v[native.NEURAL], np.exp(v["older"]),
                   np.ones(len(v["index"]), dtype=bool))
        check = {k: record[k] for k in ("regions", "frames", "clipped", "time_sha256", "native_time_sha256")}
        yield NATIVE, record["fly"], key, check, {"completed": a}, target["future"]
