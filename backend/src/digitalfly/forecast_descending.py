"""BANC comparisons for descending recordings. Fixed clocks, segments, tuning and nonlinearities."""
from pathlib import Path

import numpy as np
from scipy.signal import find_peaks

from digitalfly import forecast_filters as filters, transfer, unseen
from digitalfly.neural import cord


def paired_events(panel, raw, path, mixed, detected):
    """Keep the legacy count convention and a bounded-window alternative on the raw voltage."""
    from digitalfly import joint
    clock, grid = raw["t_ephys"], raw["t_ball"]
    if mixed:
        first = joint.detect(raw["ephys_A"], raw["ephys_SR"])
        events = filters.counts(clock[first], grid)
        local = filters.local_counts(raw["ephys_A"], clock, grid)
    else:
        events = filters.counts(clock[detected[1]], grid)-filters.counts(clock[detected[0]], grid)
        local = filters.local_counts(raw["ephys_B"], clock, grid)-filters.local_counts(raw["ephys_A"], clock, grid)
    panel.inputs.setdefault(Path(path).name, []).append((events, local))


def electrode_events(voltage, clock, grid, fs, idx, idx_r, a1):
    events = filters.counts(clock[0]+idx/fs, grid)
    if idx_r is not None:
        events -= filters.counts(clock[0]+idx_r/fs, grid)
    return events, None if a1 else filters.local_counts(voltage, clock, grid)


def _collie_events(x, clock, grid):
    peaks = find_peaks(x, distance=3, prominence=1.5, wlen=11)[0]
    return filters.counts(clock[peaks], grid), filters.local_counts(x, clock, grid, collie=True)


def collie_filters(collector, source, clock, voltage, rate, yaw):
    grid = np.arange(clock[0], clock[-1], transfer.DT)
    for j, x in enumerate(voltage):
        events, local = _collie_events(x, clock, grid)
        target = np.interp(grid, clock, yaw[j])
        collector.add(source, target[50:], np.arange(35, len(grid)-15), target, events, local,
                      np.interp(grid, clock, rate[j]))


def pair_filters(panel, pairs, mixed):
    """Older same-side and bilateral decoding reports. Use the same continuous epochs and sign."""
    for pair in pairs:
        source = pair["info"]["source"]
        events, local = np.hstack([np.stack(block) for block in panel.inputs.pop(source)])
        level = "3mV" if ("DNa02_L", "3mV") in pair["rates"] else 15.
        rate = pair["rates"]["DNa02_L", level]
        if not mixed:
            rate = pair["rates"]["DNa02_R", 15.]-rate
        edges = np.flatnonzero(np.diff(np.r_[False, pair["valid"], False]))
        for a, b in edges.reshape(-1, 2):
            if b-a > 50:
                y = pair["yaw"][a:b]
                panel.filters.add(source, y[50:], np.arange(35, len(y)-15), y, events[a:b], local[a:b], rate[a:b])


def collie(panel, source, f, rate, yaw, outputs):
    clock = f["int_time"][:].ravel()
    grid = np.arange(0., clock[-1], transfer.DT)
    voltage = f["int_voltage"][:]
    if len(voltage) != len(rate) or yaw.shape != rate.shape:
        raise ValueError("Unexpected Collie voltage, rate or target trials.")
    step = rate.shape[1]-50
    for j, x in enumerate(voltage):
        counts, local = _collie_events(x, clock, grid)
        block = {k: v[j*step:(j+1)*step] for k, v in outputs.items()}
        recorded(panel, source, rate[j], yaw[j], block, counts, local)


def electrode(panel, source, windows, yaw, arrays, captured):
    start = 0
    if len(windows) != len(captured):
        raise ValueError("Missing electrode segment.")
    for (a, b), (rate, events, local) in zip(windows, captured):
        part = {k: v[start:start+b-a] for k, v in arrays.items()}
        recorded(panel, source, rate, yaw[a-50:b], part, events, local)
        start += b-a


def _windows(x, width=160):
    return np.lib.stride_tricks.sliding_window_view(np.pad(x, (width-1, 0)), width)


def _turn(x):
    return cord.LIMIT*np.tanh(x/cord.LIMIT)


def recorded(panel, unit, rate, yaw, outputs, events, local, *, other=None, issue=None, target=None):
    """Rebuild the historical primary on every draw. The DN filters use the 150 ms issue time."""
    from digitalfly import motor_study
    n = len(rate)
    if issue is None:
        issue = np.arange(50, n)-15
        target = yaw[50:]
    panel.filters.add(unit, target, issue, yaw, events, local, rate)
    timing = panel.cohort in ("a1", "a2", "collie")
    single = panel.cohort in ("single-transfer", "single-development")
    delay = 0 if timing or panel.cohort == "phase-identified" else 3
    name = motor_study.PRIMARY if timing else unseen.PRIMARY if single else transfer.DYNAMIC
    kernels = panel.bank.scalar
    x = transfer.adapted(rate[None])[0]
    history = _windows(unseen.shrink(x) if timing else x)
    if other is not None:
        second = _windows(transfer.adapted(other[None])[0])
    for start in range(0, len(issue), 4096):
        ix = slice(start, start+4096)
        at = issue[ix]+delay
        p = history[at, ::-1] @ kernels[:, :, int(panel.cohort != "a1")].T
        panel.record(name, unit, target[ix], outputs[name][ix], _turn(unseen.shrink(p) if single else p))
        if other is not None:
            p += second[at, ::-1] @ kernels[:, :, 0].T
            label = "DNa02 and DNa01"
            panel.record(label, unit, target[ix], outputs[label][ix], _turn(p))
        elif single:
            panel.record(transfer.DYNAMIC, unit, target[ix], outputs[transfer.DYNAMIC][ix], _turn(p))
        elif panel.cohort == "a1":
            fixed = unseen.shrink(x[issue[ix]-1, None])*kernels[:, :, 0].sum(1)
            panel.record("Static 160 ms", unit, target[ix], outputs["Static 160 ms"][ix], _turn(fixed))


def _pools(history, gains, kernels, index):
    """Keep six leg-specific gains. Flattening the kernel first loses their signs."""
    out = np.zeros((len(index), len(kernels)))
    for leg in range(6):
        out += (history[index, ::-1] @ kernels[:, :, leg].T)*gains[index, leg, None]
    return out


def imaging(panel, name, keep, y, original):
    from digitalfly import frame_study, synchronized as sync
    kernels = panel.bank.descending[:, :, :, 0]
    source, gain = panel.inputs.pop(name)
    frame = panel.cohort.startswith("frame-")
    if frame:
        model = frame_study
        normalized = kernels.sum(axis=2)/kernels.sum(axis=(1, 2))[:, None]
    else:
        model = sync
        source = unseen.shrink(transfer.adapted(source[None])[0])
    history = _windows(source)
    issued = np.flatnonzero(keep)+35
    real = original[model.PRIMARY][keep]
    for start in range(0, len(y), 4096):
        ix = slice(start, start+4096)
        i = issued[ix]
        if frame:
            p = _turn(history[i, ::-1] @ normalized.T)*gain[i, None]
        else:
            p = _turn(_pools(history, gain, kernels, i))
        panel.record(model.PRIMARY, name, y[ix], real[ix], p)
        if not frame:
            static = _turn(source[i-1, None]*kernels.sum(axis=(1, 2)))
            panel.record(sync.STATIC, name, y[ix], original[sync.STATIC][keep][ix], static)


def joint(panel, folder, trials):
    """The joint lock hashes the two original Python files. Replay without modifying either file."""
    import json
    from scipy.signal import lfilter
    from digitalfly import joint_motion as jm, population, steering
    locked = json.loads(population.PLAN.with_name("JOINT-FORECASTS.json").read_text())
    code = {key: steering.digest(Path(module.__file__)) for key, module in
            (("population", population), ("joint_motion", jm))}
    if locked != dict(plan=steering.digest(population.PLAN), graph=cord.SHA,
                      code=code, hashes=population.hashes(trials)):
        raise ValueError("Joint plan, code or prediction lock changed.")
    kernels = panel.bank.descending[:, :, :, 1]
    for fly in population.FLIES:
        claw, pitch = population.pose(population.checked(folder, fly, "post_processed.pkl"))
        centers = np.loadtxt(population.checked(folder, fly, "roi_centers.txt"))
        contrast = population.population(population.checked(folder, fly, "roi_dFF.pkl"), centers)
        w, activity, support = jm.legs(claw, pitch)
        speed = jm.HZ*abs(np.diff(pitch, axis=0, prepend=pitch[:1]))
        penalty = .4*support*np.tanh(speed/30.)
        alpha = -np.expm1(-1/(jm.HZ*.030))
        gain = 1+lfilter([alpha], [1., alpha-1], penalty.mean(1, keepdims=True)-penalty, axis=0)
        neural = 25*np.tanh(4*(contrast-jm.lag(contrast, 10)))
        neural[:10] = 0.
        drive = np.minimum(2*activity.mean(1), 1.)*(w+neural)
        history = _windows(drive)
        y = population.target(np.loadtxt(population.checked(folder, fly, ".dat"), delimiter=",", usecols=(0, 6)))
        for start in range(0, len(y), 4096):
            ix = np.arange(start, min(len(y), start+4096))
            at = ix+200-15
            dynamic = _pools(history, gain, kernels, at)
            steady = drive[at, None]*(gain[at] @ kernels.sum(axis=1).T)
            for label, p in ((jm.DYNAMIC, dynamic), (jm.STATIC, steady)):
                panel.record(label, fly, y[ix], trials[fly][label][ix+200], p)
