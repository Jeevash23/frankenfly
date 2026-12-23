"""Rayshubskiy-style linear comparators on the *same windows* as a frozen forecast.

Fits use other flies. No fit or outcome-dependent preprocessing feeds back into
any historical forecast. Time is in steps of 10 ms unless stated otherwise.
"""
from collections import defaultdict
from functools import lru_cache

import numpy as np
from scipy.signal import find_peaks

PENALTIES = (0., 1.e-4, 1.e-3, 1.e-2, .1, 1., 10., 100.)


def counts(times, grid):
    """Half-open spike bins ending at grid times, in seconds."""
    if not (np.isfinite(times).all() and np.isfinite(grid).all() and np.all(np.diff(times) >= 0)
            and np.all(np.diff(grid) > 0)):
        raise ValueError("Invalid spike or sampling times.")
    return (np.searchsorted(times, grid)-np.searchsorted(times, grid-.01)).astype(float)


def local_counts(voltage, clock, grid, *, collie=False):
    """Peak prominence uses at most 7.5 ms of future voltage. Delay detection by one full bin.

    Global distance sorting or normalization could use events far into the future.
    Here only an earlier candidate can suppress a peak, with a fixed prominence window.
    """
    dt = float(np.median(np.diff(clock)))
    radius = 5 if collie else round(.007/dt)
    if (not 0 < dt <= .00151 or voltage.shape != clock.shape or not np.isfinite(voltage).all()
            or not np.allclose(np.diff(clock), dt, atol=1.e-6) or radius*dt > .008):
        raise ValueError("Expected raw voltage and its uniform acquisition clock.")
    candidates = find_peaks(voltage, prominence=1.5 if collie else 3., wlen=2*radius+1)[0]
    spacing = 3 if collie else round(.0035/dt)
    peaks = candidates[np.diff(candidates, prepend=-spacing) >= spacing]
    return counts(clock[peaks], grid)


def timing_profile(x):
    """Diagnostic for rounding and broad smoothing. Absence of either cannot prove causality."""
    a = np.asarray(x, dtype=float)
    if a.ndim != 1 or len(a) < 3 or not np.isfinite(a).all():
        raise ValueError("Timing diagnostics require a finite trace.")
    active = a != 0.
    pulse = ~active[:-2] & active[1:-1] & ~active[2:]
    return dict(samples=len(a), isolated_nonzero=int(pulse.sum()), zeros=int((~active).sum()),
                roughness=float(np.mean(np.diff(a)**2)/a.var()) if a.var() else 0.)


def _ridge(moment, penalty):
    gram, cross, _ = moment
    variance = np.maximum(np.diag(gram)-gram[0]**2, 1.e-12)
    variance[0] = 0.
    return np.linalg.lstsq(gram+np.diag(penalty*variance), cross, rcond=None)[0]


def _moments(x, y):
    return x.T @ x/len(y), x.T @ y/len(y), float(y @ y/len(y))


def crossfit(arrays):
    """Nested fly holdout, including standardization and penalty selection. Equal weight per fly."""
    if len(arrays) < 3:
        raise ValueError("Need three separate subjects for nested holdout.")
    stats = {k: _moments(*a) for k, a in arrays.items()}

    @lru_cache(None)
    def fit(omit, penalty):
        train = [row for key, row in stats.items() if key not in omit]
        return _ridge([np.mean(v, axis=0) for v in zip(*train)], penalty)

    def loss(test, held, penalty):
        w = fit(frozenset((test, held)), penalty)
        gram, cross, square = stats[held]
        return np.sqrt(max(0., w @ gram @ w-2*w @ cross+square))

    result = {}
    for test, (x, y) in arrays.items():
        best = np.inf
        for penalty in PENALTIES:
            score = np.mean([loss(test, held, penalty) for held in stats if held != test])
            if score < best-1.e-12:
                best, choice = score, penalty
        w = fit(frozenset((test,)), choice)
        error = x @ w-y
        result[test] = dict(rmse=float(np.sqrt(np.mean(error**2))), mae=float(abs(error).mean()),
                            samples=len(y), penalty=choice, coefficients=w.tolist())
    return dict(rmse=float(np.mean([v["rmse"] for v in result.values()])),
                mae=float(np.mean([v["mae"] for v in result.values()])), per_unit=result)


class Filters:
    """History stops at the issue time. A separate guard is applied to each signal."""
    def __init__(self, *, collie=False, channel="DNa02"):
        self.channel = channel
        self.collie = collie
        self.segments = defaultdict(list)
        self.timing = defaultdict(list)

    def add(self, unit, y, issue, yaw, events, local, rate):
        if (issue.min() < 35 or issue.shape != y.shape or issue.max() >= len(yaw)
                or not all(x.shape == yaw.shape for x in (events, rate))
                or (local is not None and local.shape != yaw.shape)):
            raise ValueError("A filter would cross an epoch boundary.")
        self.timing[unit].append(dict(yaw=timing_profile(yaw), rate=timing_profile(rate),
                                      counts=timing_profile(events)))
        self.segments[unit].append((y, issue, dict(yaw=yaw, events=events, local=local, rate=rate)))

    def design(self, keys):
        offsets = dict(yaw=23 if self.collie else 2, events=0, local=1, rate=0)
        arrays = {}
        for unit, series in self.segments.items():
            parts, targets = [], []
            for y, issue, channels in series:
                data = [channels[k][issue[:, None]-np.arange(offsets[k], 36)] for k in keys]
                parts.append(np.column_stack((np.ones(len(y)), *data)))
                targets.append(y)
            arrays[unit] = np.vstack(parts), np.concatenate(targets)
        return arrays

    def score(self):
        rules = {"Yaw history": ("yaw",), "DN events": ("events",), "DN events + yaw": ("events", "yaw"),
                 "Released rate (smoothed)": ("rate",)}
        if all(inputs["local"] is not None for data in self.segments.values() for _, _, inputs in data):
            rules.update({"Guarded DN": ("local",), "Guarded DN + yaw": ("local", "yaw")})
        methods = {key: crossfit(self.design(channels)) for key, channels in rules.items()}
        for key, row in methods.items():
            base = methods["Yaw history"]["per_unit"]
            row["wins_rmse_vs_yaw"] = sum(v["rmse"] < base[k]["rmse"] for k, v in row["per_unit"].items())
        return dict(channel=self.channel, methods=methods, timing=dict(self.timing), source="Rayshubskiy et al. 2025",
                    doi="10.7554/eLife.102230", yaw_guard_ms=230 if self.collie else 20,
                    event_guard_ms=10 if "Guarded DN" in rules else None, nominal_lead_ms=150, units=len(self.segments),
                    note="Ridge filters trained only on other flies, inner leave-one-fly-out penalty. "
                         "The historical spike detector can look ahead. The smoothed rate is for comparison only. "
                         + ("Guarded DN delays finite-window voltage peaks by 10 ms." if "Guarded DN" in rules
                            else "No guarded detector is available for this channel."))
