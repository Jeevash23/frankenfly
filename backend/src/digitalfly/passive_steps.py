"""Clock checks and paired, passive leg movements. No model uses sweep-two outcomes here."""
from __future__ import annotations

import numpy as np
from scipy.signal import find_peaks

from .passive_archive import Recording

SHIFTS = {"main": 0., "earlier": -.1, "later": .1}
WINDOWS = {"before": (-.85, -.25), "peak": (.05, .20), "early": (.25, .65),
           "recent": (.70, .90), "middle": (1., 2.)}


class Unusable(ValueError):
    """A prespecified recording or movement coverage rule was not met."""


def _timing(signal: np.ndarray, size: int, angle: bool) -> dict:
    pieces = signal[:len(signal) // size * size].reshape(-1, size)
    pieces = pieces[np.isfinite(pieces).all(axis=1)]
    if not len(pieces):
        raise Unusable("No finite timing windows.")
    ranges = np.ptp(pieces, axis=1)
    if angle:
        pieces = pieces[ranges < 1.]
    else:
        pieces = pieces[ranges <= np.quantile(ranges, .7)][::7]
    if len(pieces) < 6:
        raise Unusable("Fewer than six quiet timing windows.")

    def measures(x):
        def lag(y):
            u, v = y[:, :-1].ravel(), y[:, 1:].ravel()
            if min(u.std(), v.std()) == 0:
                return None
            return round(float(np.corrcoef(u, v)[0, 1]), 6)
        return {"level": lag(x - x.mean(1, keepdims=True)), "change": lag(np.diff(x, axis=1))}
    centered = (pieces[:, :-2] + pieces[:, 1:-1] + pieces[:, 2:]) / 3
    return {"windows": len(pieces), "native": measures(pieces), "box": measures(centered)}


def clocks(rec: Recording) -> dict:
    """Positive control for smoothing, never proof of a causal signal."""
    delta = np.diff(rec.clock)
    if (not len(delta) or not np.isfinite(delta).all() or delta.min() <= 0
            or abs(len(rec.angle) - len(rec.clock)) > .30 * rec.fps):
        raise Unusable("Invalid sample clock or more than 0.30 s unmatched.")
    return {"fps": rec.fps, "sample_rate": rec.rate, "measured_fps": float(1 / np.median(delta)),
            "trigger_surplus": len(rec.clock) - len(rec.angle), "gaps_s": delta[delta > .25].tolist(),
            "angle": _timing(rec.angle, round(rec.fps * .5), True),
            "voltage": _timing(rec.potential, rec.rate // 20, False)}


def events(t: np.ndarray, angle: np.ndarray, fps: float) -> np.ndarray:
    """Locate the signed 44-movement staircase by angle only. NaN means missing."""
    first = np.arange(11) * 3.06
    schedule = np.concatenate([first + shift for shift in (0., 38.65, 92.25, 130.9)])
    sign = np.repeat([-1, 1, -1, 1], 11)
    n = round(.16 * fps)
    change = angle[n:] - angle[:-n]
    change[~np.isfinite(change) | (t[n:] - t[:-n] > .24)] = 0
    peaks, _ = find_peaks(abs(change), height=2.5, distance=.8 * fps)
    x = t[peaks + n // 2]
    if not len(x) or len(x) > 200:
        raise Unusable("Outside the range of detectable staircase peaks.")
    agree = np.sign(change[peaks])[None, :] == sign[:, None]
    offsets = x[None, :] - schedule[:, None]
    tries = offsets[(offsets > t[0] + 1) & (offsets < t[-1] - schedule[-1] + 5) & agree]
    if not len(tries):
        raise Unusable("No matching staircase start.")

    def distance(start):
        return np.where(agree, abs(offsets - start), np.inf)

    def score(start):
        return np.minimum(distance(start).min(1), .4).sum()

    d = distance(min(tries, key=score))
    return np.where(d.min(1) < .20, x[d.argmin(1)], np.nan)


def _windows(rec, t, a, start):
    """Match all clocks with identical step eligibility. No trimming by voltage amplitude."""
    row = {"time": float(start)}
    for key, (lo, hi) in WINDOWS.items():
        left, right = np.searchsorted(t, [start + lo, start + hi])
        points = a[left:right]
        if len(points) < (hi - lo) * rec.fps * .6 or not np.isfinite(points).all():
            return None
        row[key + "_angle"] = float(points.mean())
    for label, offset in SHIFTS.items():
        v = {}
        for key, (lo, hi) in WINDOWS.items():
            left = int(np.ceil((start + offset + lo) * rec.rate))
            right = int(np.ceil((start + offset + hi) * rec.rate))
            if left < 0 or right > len(rec.potential):
                return None
            y = rec.potential[left:right]
            if not np.isfinite(y).all():
                return None
            v[key] = float(y.mean())
            if key == "before":
                v["baseline_sd"] = float(y.std())
        row[label] = v
    return row


def pairs(rec: Recording) -> dict:
    """Run the signal check first, then use measured motion for retrospective alignment."""
    timing = clocks(rec)
    n = min(len(rec.clock), len(rec.angle))
    t, a = rec.clock[:n], rec.angle[:n]
    times = events(t, a, rec.fps)
    finite = times[np.isfinite(times)]
    if len(finite) < 36 or np.diff(finite).min() < 2.86:
        raise Unusable("Fewer than 36 movements or overlapping measurement intervals.")
    values = {i: _windows(rec, t, a, start) for i, start in enumerate(times) if np.isfinite(start)}
    rows = [{"step": j, "first": values[j], "second": values[j + 22]}
            for j in range(22) if values.get(j) and values.get(j + 22)]
    up = sum(r["step"] >= 11 for r in rows)
    if len(rows) < 18 or min(up, len(rows) - up) < 8:
        raise Unusable("Insufficient complete paired steps in both directions.")
    return {"fly": rec.fly, "timing": timing, "rows": rows}
