"""Independent HS behavior checks, with matched pre-event information frozen before outcomes."""
import json
import zipfile

import numpy as np

from digitalfly import phase, steering, stride, vnc

PLAN = stride.PLAN.with_name("CORRECTION-PLAN.md")
LOCK = PLAN.with_name("CORRECTION-FORECASTS.json")
SILENCING = stride.MANIFEST.with_name("hs-silencing-downloads.json")
BOUTS = "Treadmill-RightHS"
PULSES = "OptogeneticHSActivation"
AFFECTED = "ChemogeneticHSSilencing"
CONTROL = AFFECTED+"-Ctl"
COUNTS = {BOUTS: 25, PULSES: 11, AFFECTED: 12, CONTROL: 11}


def archives(folder):
    return stride.archive(folder), vnc.verified(folder, SILENCING)["fujiwara2022-Data1.zip"]


def aligned(*vectors):
    if any(x.ndim != 1 or len(x) != len(vectors[0]) or not len(x) or not np.isfinite(x).all()
           for x in vectors):
        raise ValueError("Require complete and aligned recordings.")


def bins(values, last, n, width):
    """n trailing bins of width samples, ordered from oldest to most recent."""
    if last.min() < width*n-1 or last.max() >= len(values):
        raise ValueError("History extends past recording.")
    window = values[last[:, None]+np.arange(1-width*n, 1)]
    return window.reshape(len(last), n, width).mean(2)


def walk(vm, speed, starts, stops):
    aligned(vm, speed)
    aligned(starts, stops)
    if (not np.array_equal(starts, np.r_[1, stops[:-1]+1]) or stops[-1] != len(vm)
            or not np.array_equal(stops, stops.astype(int)) or np.any(starts > stops)):
        raise ValueError("Require contiguous inclusive 1-based bouts.")
    times = [np.arange(a-1+200, b-100, 50) for a, b in zip(starts.astype(int), stops.astype(int))]
    t = np.concatenate(times)
    if not len(t):
        raise ValueError("No complete spontaneous windows.")
    # Both sides are expressed as right HS in this part of the release.
    def signals(last):
        parts = vm[last[:, None]+np.arange(-99, 1)]
        level = -parts[:, -25:].mean(1)
        return level, level+parts[:, :-25].mean(1)
    level, rise = signals(t-30)
    delayed = signals(t-60)[1]
    return dict(times=t, bout=np.repeat(np.arange(len(times)), list(map(len, times))),
                level=level, rise=rise, delayed=delayed, rotated=np.roll(rise, len(rise)//2),
                forward=bins(speed, t-30, 1, 50)[:, 0], forward_bins=bins(speed, t-30, 5, 20))


def pulses(events, stance, speed):
    aligned(events, stance, speed)
    if (events[0] != 0 or events[-1] != 0 or np.any((events < 0) | (events > 1.01))
            or not np.isin(stance, [0, 1]).all()):
        raise ValueError("Expected binary stance and complete pulse markers in [0, 1.01].")
    # The archive has excursions to 0.01 and 1.01. Reproduce exact +1 onsets
    # and preserve the union for a separate 0.5 crossing sensitivity.
    exact = np.r_[False, np.diff(events.astype(float)) == 1]
    crossing = np.r_[False, (events[:-1] <= .5) & (events[1:] > .5)]
    onset = np.flatnonzero(exact | crossing)
    t = onset[(onset >= 50) & (onset+50 < len(speed))]
    if not len(t):
        raise ValueError("No aligned activation windows.")
    velocity = bins(speed, t-1, 1, 50)[:, 0]
    return dict(times=t, forward=velocity, stance=stance[t], select=(velocity > 5) & exact[t],
                crossing=(velocity > 5) & crossing[t])


def events(seconds, speed):
    aligned(seconds)
    aligned(speed)
    if seconds[0] < 0 or np.any(np.diff(seconds) <= 0) or seconds[-1] > len(speed)/500:
        raise ValueError("Check the onset clock.")
    onset = np.floor(seconds*500+.5+1e-8).astype(int)-1
    t = onset[(onset >= 1000) & (onset+1000 < len(speed))]
    if not len(t):
        raise ValueError("No aligned intervention windows.")
    avg = bins(speed, t-1, 1, 500)[:, 0]
    return dict(times=t, forward=avg, slow=(avg >= .1) & (avg < 1.), fast=(avg >= 1) & (avg < 50))


def inputs(group, data):
    get = stride.channel
    if group == BOUTS:
        speed = get(data, "VfHighSample")
        starts = get(data, "BoutsStart")
        return (walk(get(data, "VmHighSample"), speed, starts, get(data, "BoutsEnd")),
                dict(frames=len(speed), bouts=len(starts)))
    if group == PULSES:
        speed, x = get(data, "Vf"), get(data, "OptStimEvents")
        return (pulses(x, get(data, "StSwVec"), speed),
                dict(frames=len(speed), onsets=int((np.diff(x) == 1).sum()),
                     crossings=int(((x[:-1] <= .5) & (x[1:] > .5)).sum())))
    speed, x = get(data, "VfHighSample"), get(data, "OnsetVec")
    return events(x, speed), dict(frames=len(speed), onsets=len(x), starts_zero=bool(x[0] == 0))


def freeze(paths):
    series, info = {}, {}
    for j, path in enumerate(paths):
        with zipfile.ZipFile(path) as z:
            for group in ((AFFECTED, CONTROL) if j else (BOUTS, PULSES)):
                for i, member in enumerate(stride.members(z, group, COUNTS[group]), 1):
                    key = f"{group}-{i:02}"
                    with stride.cell(z, member) as cell:
                        series[key], meta = inputs(group, cell)
                    info[key] = dict(meta, group=group, member=member, file=j,
                                     shapes={f: list(a.shape) for f, a in series[key].items()})
    if len(info) != sum(COUNTS.values()):
        raise ValueError("Missing HS groups.")
    return series, dict(plan=steering.digest(PLAN), sources=[steering.digest(p) for p in paths],
                        records=info, hashes=phase.hashes(series))


def outcomes(velocity, x, group):
    t = x["times"].astype(int)
    if velocity.ndim != 1 or not np.isfinite(velocity).all():
        raise ValueError("Invalid angular speed.")
    if group == BOUTS:
        y = velocity[t[:, None]+np.arange(50, 101)]
        target = (.5*(y[:, 0]+y[:, -1])+y[:, 1:-1].sum(1))/50.
        old, past = bins(velocity, t-30, 2, 50).T
        return dict(target=target, past=past, older=old, history=bins(velocity, t-30, 10, 10))
    if group == PULSES:
        # Positive here denotes an ipsilateral (rightward) response.
        return dict(right=-velocity[t[:, None]+np.arange(-50, 51)])
    change = bins(velocity, t+1000, 1, 1000)-bins(velocity, t-1, 1, 1000)
    late = velocity[t[:, None]+np.arange(50, 101)]
    short = (.5*(late[:, 0]+late[:, -1])+late[:, 1:-1].sum(1))/50. - bins(velocity, t-1, 1, 50)[:, 0]
    return dict(change=change[:, 0], short=short)


def targets(paths, series, meta):
    lock = json.loads(LOCK.read_text())
    if (meta != lock or steering.digest(PLAN) != meta["plan"] or phase.hashes(series) != meta["hashes"]
            or [steering.digest(p) for p in paths] != meta["sources"]
            or any({k: list(a.shape) for k, a in row.items()} != meta["records"][key]["shapes"]
                   for key, row in series.items())):
        raise ValueError("HS data or inputs changed. Refusing to read outcomes.")
    results = {}
    for j, path in enumerate(paths):
        with zipfile.ZipFile(path) as z:
            for key, item in meta["records"].items():
                if j != item["file"]:
                    continue
                name = "VaNS" if item["group"] == PULSES else "VaHighSample"
                with stride.cell(z, item["member"]) as cell:
                    velocity = stride.channel(cell, name)
                if len(velocity) != item["frames"]:
                    raise ValueError("Changed HS recording length.")
                results[key] = outcomes(velocity, series[key], item["group"])
    return results
