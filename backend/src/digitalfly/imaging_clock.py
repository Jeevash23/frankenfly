"""Time support of linearly interpolated volumetric imaging. All times in seconds.

Use acquisition metadata, never the correlation with the animal's behavior, to identify
the last contributing plane. A display time and a time of availability are different.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

_EPS = 1e-8


def _clock(v, minimum=2):
    a = np.asarray(v, dtype=float)
    if a.ndim != 1 or len(a) < minimum or not np.isfinite(a).all() or np.any(np.diff(a) <= _EPS):
        raise ValueError("Expected an increasing finite clock in seconds.")
    return a


@dataclass(frozen=True)
class StackSupport:
    """Intervals on a common clock, plus the last required volume for each display row."""

    centers: np.ndarray
    last_plane: np.ndarray
    end: np.ndarray
    samples: np.ndarray
    parent: np.ndarray
    interval: float

    def delays(self, guard=0.):
        """Columns are last plane label, estimated full exposure and full exposure plus guard."""
        if not np.isscalar(guard) or not np.isfinite(guard) or guard < 0:
            raise ValueError("The timing guard must be finite and nonnegative.")
        times = np.column_stack([self.last_plane, self.end, self.end + guard])
        return times[self.parent] - self.samples[:, None]

    def available(self, cutoffs, *, guard, usable=None):
        """Return the last eligible native index, or −1 when none was available by cutoff."""
        t = np.asarray(cutoffs, dtype=float)
        if t.ndim != 1 or not np.isfinite(t).all():
            raise ValueError("Expected a vector of finite forecast cutoffs.")
        if not np.isscalar(guard) or not np.isfinite(guard) or guard < 0:
            raise ValueError("The timing guard must be finite and nonnegative.")
        mask = np.ones(len(self.end), dtype=bool) if usable is None else np.asarray(usable)
        if mask.shape != self.end.shape or mask.dtype.kind != "b":
            raise ValueError("Expected one eligibility flag per volume.")
        index = np.flatnonzero(mask)
        n = np.searchsorted(self.end[index] + guard, t, side="right")
        return np.r_[-1, index][n]


def stack_support(plane_times, indices, display_times):
    """Check a regular 1-based slice cycle. A trailing incomplete volume contributes nothing.

    The source labels a stack by the mean slice time. We conservatively allow the last
    plane a whole slice interval after its label. Reject intervals outside the complete
    volumes instead of silently extrapolating at either end.
    """
    t = _clock(plane_times)
    s = _clock(display_times)
    ids = np.asarray(indices)
    if ids.shape != t.shape or ids.dtype.kind not in "iu" or ids.min() != 1:
        raise ValueError("Expected a one-based plane index for every slice.")
    step = float(np.median(np.diff(t)))
    width = int(ids.max())
    n = len(t) // width
    if n < 2 or not np.array_equal(ids, 1 + np.arange(len(ids)) % width):
        raise ValueError("Incomplete or reordered plane cycle.")
    if not np.allclose(np.diff(t), step, rtol=1e-6, atol=_EPS):
        raise ValueError("Irregular acquisition times. Inspect the dropped planes.")
    stacks = t[:n * width].reshape(n, width)
    center = stacks.mean(1)
    if s[0] < center[0] - _EPS or s[-1] > center[-1] + _EPS:
        raise ValueError("Display times extend beyond complete stacks.")
    # At an exact center no later interpolation parent is needed. Allow only float roundoff.
    parent = np.searchsorted(center, s - _EPS)
    return StackSupport(center, stacks[:, -1], stacks[:, -1] + step, s, parent, step)


def reconstruct(clock: StackSupport, values):
    """Recover each native knot from two points on its preceding line segment.

    Only the preceding segment is usable for prediction. A separate reconstruction
    from the following segment checks interpolation. Its values never enter the past
    estimate. Missing segments yield NaN, including at the beginning of the record.
    """
    y = np.asarray(values, dtype=float)
    x, c = clock.samples, clock.centers
    if y.ndim != 2 or y.shape[0] != len(x) or not y.shape[1] or not np.isfinite(y).all():
        raise ValueError("Expected finite sample-by-channel values.")

    def side(later):
        k = np.arange(len(c))
        p = np.searchsorted(x, c) if later else np.searchsorted(x, c, side="right") - 2
        mask = (p >= 0) & (p + 1 < len(x)) & (k < len(c) - 1 if later else k > 0)
        k, p = k[mask], p[mask]
        inside = x[p + 1] <= c[k + 1] if later else x[p] >= c[k - 1]
        k, p = k[inside], p[inside]
        result = np.full((len(c), y.shape[1]), np.nan)
        a = (c[k] - x[p]) / (x[p + 1] - x[p])
        result[k] = y[p] + (y[p + 1] - y[p]) * a[:, None]
        return result

    past, future = side(False), side(True)
    paired = np.isfinite(past[:, 0]) & np.isfinite(future[:, 0])
    if not paired.any():
        raise ValueError("No volume had two display samples on each side.")
    error = float(np.max(abs(past[paired] - future[paired])))
    # A display sample in the middle of a long segment might be used by neither
    # two-point construction. Also check the line at each supported display time.
    reference = np.where(np.isfinite(past), past, future)
    right = np.clip(np.searchsorted(c, x), 1, len(c) - 1)
    mask = np.isfinite(reference[right, 0]) & np.isfinite(reference[right - 1, 0])
    if mask.any():
        j = right[mask]
        a = (x[mask] - c[j - 1]) / (c[j] - c[j - 1])
        line = reference[j - 1] + a[:, None] * (reference[j] - reference[j - 1])
        error = max(error, float(np.max(abs(line - y[mask]))))
    if not np.isfinite(error) or error > 1e-7:
        raise ValueError("The two reconstructions disagree. Linear interpolation is unsupported.")
    return past, int(paired.sum()), error


def count_late(delays, horizons_ms):
    """Count contributing measurements strictly later than each target. Equality is on time."""
    a = np.asarray(delays, dtype=float)
    if a.ndim != 2 or not len(a) or a.shape[1] != 3 or not np.isfinite(a).all() or np.any(np.diff(a) < 0):
        raise ValueError("Expected ordered finite last-plane, end and buffered delays.")
    if np.min(a) < -_EPS:
        raise ValueError("A contributing image cannot precede its displayed interpolation support.")
    rows = []
    for h in horizons_ms:
        if type(h) is not int or h < 0:
            raise ValueError("Expected whole nonnegative milliseconds.")
        n = (a > h / 1000 + _EPS).sum(0).tolist()
        rows.append({"horizon_ms": h, "last_plane": n[0], "end": n[1], "guarded": n[2]})
    return rows
