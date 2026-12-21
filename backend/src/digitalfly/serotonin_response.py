"""Guarded yaw and two-channel optical forecasts for the Howard data. No leg inputs."""
import json

import numpy as np

from digitalfly import forecast_controls as controls
from digitalfly import foothold, serotonin_data as data, steering, synchronized
from digitalfly.neural import cord

PRIMARY = "Main"
GUARD = "Extra 100 ms guard"
LATER = "250 ms horizon"
ZERO = "Zero"
STATIC = "Latest guarded motion"
DYNAMIC = "BANC motion filter"
SIMPLE = "Simple 30 ms"
POINTS = (ZERO, STATIC, DYNAMIC, SIMPLE)
MOTION = "Motion alone"
GREEN = "Quiet green"
RED = "Quiet red"
OLDER = "Quiet green 1 s old"
RATIO = "Quiet green over red"
ALWAYS = "Green every cutoff"
SCALES = (MOTION, GREEN, RED, OLDER, RATIO, ALWAYS)
REFERENCES = (MOTION, RED, OLDER)
MINIMUM = 100


def integral(clock, signal):
    """Antiderivative of the linear interpolant. Only evaluate within complete windows."""
    if (clock.ndim != 1 or len(clock) < 2 or signal.shape != clock.shape
            or not np.isfinite(clock).all() or np.any(np.diff(clock) <= 0.)):
        raise ValueError("Need a strictly increasing clock with one measurement per row.")
    speed = np.where(np.isfinite(signal), signal, 0.)
    delta = np.diff(clock)
    area = np.r_[0., np.cumsum((speed[:-1]+speed[1:])*.5*delta)]
    bad = np.r_[0, np.cumsum(~np.isfinite(signal))]

    def at(indices, times):
        width = times-clock[indices]
        slope = (speed[indices+1]-speed[indices])/delta[indices]
        return area[indices]+width*(speed[indices]+.5*width*slope)

    def average(end):
        start = end-.1
        if (not end.size or not np.isfinite(end).all() or np.min(start) < clock[0] or np.max(end) > clock[-1]):
            raise ValueError("Incomplete angular velocity window.")
        i = np.searchsorted(clock, start, side="right")-1
        j = np.searchsorted(clock, end, side="left")-1
        if np.any(bad[j+2] != bad[i]):
            raise ValueError("Missing angular velocity inside the 100 ms window.")
        return 10.*(at(j, end)-at(i, start))
    return average


def response(clock, fluorescence, end):
    """Guarded optical change using delivered green or red values and no motion labels."""
    t = end[:, None]-.01*np.arange(120)
    if t.min() < clock[0] or t.max() > clock[-1]:
        raise ValueError("Missing optical history.")
    x = np.interp(t, clock, fluorescence)
    if not np.isfinite(x).all():
        raise ValueError("Missing optical samples.")
    log = np.log(np.maximum(.01, 1.+x/100.))
    return np.exp(log[:, :20].mean(1)-log[:, 20:].mean(1))


def predict(clock, green, red, average, cutoff, kernel, guard):
    if (guard not in (0., .1) or kernel.shape != (250,) or green.shape != clock.shape or red.shape != clock.shape
            or cutoff.ndim != 1 or not cutoff.size or np.any(np.diff(cutoff) <= 0.)):
        raise ValueError("Unexpected guard, optical channel or model clock.")
    end = cutoff-(.12+guard)
    optical = cutoff-(.25+guard)
    recent = average(end[:, None]-.01*np.arange(250))
    previous = recent[:, :200:10].copy()
    x = foothold.DECAY*previous[:, 0]
    # Finite 2.5 s input, with both dynamic filters using the same truncated history.
    exp = np.exp(-np.arange(250)/3.)*(-np.expm1(-1./3.))
    points = {ZERO: np.zeros_like(x), STATIC: x, DYNAMIC: foothold.DECAY*(recent @ kernel),
              SIMPLE: foothold.DECAY*(recent @ exp)}
    g, r = response(clock, green, optical), response(clock, red, optical)
    old = response(clock, green, optical-1.)
    quiet = abs(previous[:, 0]) < 10.
    m = np.sqrt((abs(previous[:, :5]).mean(1)+10.)/(abs(previous[:, 5:]).mean(1)+10.)).clip(.6, 1.5)
    gains = {MOTION: m, GREEN: np.where(quiet, m*g, m), RED: np.where(quiet, m*r, m),
             OLDER: np.where(quiet, m*old, m), RATIO: np.where(quiet, m*g/r, m), ALWAYS: m*g}
    issued = dict(history=previous, green=g, red=r, old=old, **points, **gains)
    if not all(np.isfinite(v).all() for v in issued.values()) or any((issued[k] <= 0.).any() for k in gains):
        raise ValueError("Nonfinite optical forecast or invalid scale.")
    return issued


def metadata():
    return dict(plan=steering.digest(data.PLAN), manifest=steering.digest(data.MANIFEST), graph=cord.SHA)


def prepared(folder):
    kernel = foothold.kernels(100)["mixed"]
    for item in data.recordings():
        unit = item["day"]+"-"+item["fly"]
        name = unit+"-"+item["trial"]
        t, g, r, yaw = data.decode(folder, item)
        cutoff, quality = data.clock(t, (g, r, yaw))
        record = dict(fly=unit, day=item["day"], trial=item["trial"], **quality, hashes={},
                      green_floored=int((g < -99.).sum()), red_floored=int((r < -99.).sum()))
        values = {}
        if len(cutoff) < MINIMUM:
            record["excluded"] = "Fewer than 100 cutoffs with complete clocks and channels."
        else:
            avg = integral(t, 360.*yaw)
            for label, guard in ((PRIMARY, 0.), (GUARD, .1)):
                issued = predict(t, g, r, avg, cutoff, kernel, guard)
                values[label] = issued
                record["hashes"][label] = {k: synchronized.fingerprint(np.round(a, 7)) for k, a in issued.items()}
        yield name, record, values, (t, yaw, cutoff)


def verified(folder):
    """Only form future responses after all members, clocks and forecast hashes match."""
    lock = json.loads(data.LOCK.read_text())
    if lock != dict(**metadata(), records=lock["records"]):
        raise ValueError("Original optical archive, graph or measurement protocol changed.")
    checks, predictions = {}, {}
    for key, meta, values, inputs in prepared(folder):
        if key in checks or meta != lock["records"].get(key):
            raise ValueError(f"Guarded forecast mismatch for {key}.")
        checks[key] = meta
        predictions[key] = values, inputs
    if checks != lock["records"]:
        raise ValueError("Incomplete optical forecast set.")
    for key, (issued, (t, yaw, cutoffs)) in predictions.items():
        meta = checks[key]
        targets = {}
        if "excluded" not in meta:
            avg = integral(t, 360.*yaw)
            targets = {PRIMARY: avg(cutoffs+.2), LATER: avg(cutoffs+.3)}
            if panel := controls.current():
                kernels = panel.bank.mixed(100)
                for start in range(0, len(cutoffs), 4096):
                    ix = slice(start, start+4096)
                    history = avg(cutoffs[ix, None]-.12-.01*np.arange(250))
                    panel.record("Howard", meta["fly"], targets[PRIMARY][ix], issued[PRIMARY][DYNAMIC][ix],
                                 foothold.DECAY*(history @ kernels.T))
        yield key, meta, issued, targets, (t, yaw, cutoffs)
