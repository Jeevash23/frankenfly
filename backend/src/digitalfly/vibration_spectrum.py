"""Within-recording harmonic measurement. No behavioural prediction or fitted neural model."""
from __future__ import annotations

from itertools import groupby, product

import numpy as np
from scipy.signal.windows import hann

from .vibration_archive import RATE

CARRIERS = (200, 400, 800, 1200, 1600, 2000)
OFFSETS = (-15, -12, -8, -5, -3, 3, 5, 8, 12, 15)
CONTROLS = ("neighbor_uv", "quiet_uv", "other_uv", "direct_uv", "pickup_uv")


class Unusable(ValueError):
    """A raw recording does not meet the fixed eligibility criteria."""


def clock(x):
    """Lag of increments in the quietest 25 ms blocks, before and after a centered boxcar."""
    blocks = x[:len(x) // 500 * 500].reshape(-1, 500)
    span = np.ptp(blocks, axis=1)
    small = blocks[span <= np.quantile(span, .25)]
    delta = np.diff(small)
    avg = (delta[:, 2:] + delta[:, 1:-1] + delta[:, :-2]) / 3

    def lag(d):
        left = d[:, :-1].ravel()
        right = d[:, 1:].ravel()
        if left.std() < 1e-15 or right.std() < 1e-15:
            raise Unusable("No variation in quiet blocks.")
        return float(np.corrcoef(left, right)[0, 1])

    return {"increments": lag(delta), "boxcar_increments": lag(avg)}


def epochs(piezo):
    """Find bouts from the monitor only. Ignore stray detections shorter than half a second."""
    width = RATE // 10
    chunks = piezo[:len(piezo) // width * width].reshape(-1, width)
    bands = abs(np.fft.rfft(chunks)[:, np.array(CARRIERS) // 10]) * (2 / width)
    labels = np.where(bands.max(1) > .001, np.array(CARRIERS)[bands.argmax(1)], 0)
    offset, result = 0, []
    for freq, group in groupby(labels):
        n = sum(1 for _ in group)
        if freq and n >= 5:
            if not 38 <= n <= 42:
                raise Unusable("Incomplete or ambiguous vibration bout.")
            mid = (2 * offset + n) * (width // 2)
            if mid < RATE * 7.5 or mid + RATE * 7.5 > len(piezo):
                raise Unusable("No bracketing quiet windows.")
            if result and mid - result[-1][1] < 10 * RATE:
                raise Unusable("Overlapping baseline and vibration.")
            result.append((int(freq), mid))
        offset += n
    if any(not 2 <= sum(freq == f for freq, _ in result) <= 3 for f in CARRIERS):
        raise Unusable("Expected two or three full bouts at each carrier.")
    return result


def spectrum(x, mid, frequencies, seconds=3):
    """Complex peak amplitude, in the input units, relative to the first sample of the window."""
    width = RATE * seconds
    a = mid - width // 2
    if a < 0 or a + width > len(x):
        raise Unusable("Truncated spectral window.")
    segment = x[a:a + width]
    w = hann(width, sym=False)
    transform = np.fft.rfft((segment - segment.mean()) * w)
    return transform[np.asarray(frequencies) * seconds] * (2 / w.sum())


def unit(z):
    return z / np.maximum(abs(z), 1e-15)


def phase_check(signal):
    """Rank aligned amplitude against all quarter-turn offsets of later repeats."""
    aligned = abs(signal.mean())
    trials = [abs(np.mean(signal * np.array((1, *p)))) for p in product((1, 1j, -1, -1j), repeat=len(signal) - 1)]
    tied_or_larger = sum(v >= aligned - 1e-12 for v in trials)
    return int(tied_or_larger), len(trials)


def measure(voltage, piezo, bouts):
    # VoltageData is recorded in mV. Keep the sensor in the release's own units.
    targets = [m for f, m in bouts if f == 200]
    direct = [m for f, m in bouts if f == 400]
    higher = [m for f, m in bouts if f > 400]
    quiet = [m + s * RATE for m in targets for s in (-6, 6)]
    if any(abs(spectrum(piezo, m, 200)) >= .001 for m in quiet):
        raise Unusable("The monitor is active in a quiet window.")
    centers = targets + direct
    tag = np.array([spectrum(piezo, m, [200, 400]) for m in centers])
    v = np.array([spectrum(voltage, m, [200, 400]) for m in centers]) * 1000
    n = len(targets)
    first = tag[:n, 0]
    if min(abs(first).min(), abs(tag[n:, 1]).min()) < .001:
        raise Unusable("Weak carrier reference.")
    phasors = v[:n, 1] * unit(first.conj()) ** 2
    synchronized = float(abs(phasors.mean()))
    projection = (phasors * unit((phasors.sum() - phasors).conj())).real
    rank, states = phase_check(phasors)
    segment = []
    for m in targets:
        part = []
        for at in (m - RATE, m, m + RATE):
            ref = spectrum(piezo, at, 200, 1)
            if abs(ref) < .001:
                raise Unusable("Interrupted vibration.")
            part.append(spectrum(voltage, at, 400, 1) * 1000 * unit(ref.conjugate()) ** 2)
        segment.append(part)
    pieces = np.asarray(segment)
    neighbors = [abs(spectrum(voltage, m, 400 + np.array(OFFSETS))) * 1000 for m in targets]
    baseline = [abs(spectrum(voltage, m, 400)) * 1000 for m in quiet]
    other = [abs(spectrum(voltage, m, 400)) * 1000 for m in higher]
    distortion = max(abs(tag[:n, 1]))
    controls = {
        "neighbor_uv": float(np.quantile(neighbors, .95)),
        "quiet_uv": float(np.quantile(baseline, .95)),
        "other_uv": float(np.quantile(other, .95)),
        "direct_uv": float(5 * distortion * max(abs(v[n:, 1] / tag[n:, 1]))),
        "pickup_uv": float(5 * distortion * max(abs(v[:n, 0] / first))),
    }
    return {
        "amplitude_uv": synchronized,
        **controls,
        "margin_uv": synchronized - max(controls.values()),
        "phase_lock": float(abs(unit(phasors).mean())),
        "piece_lock": float(abs(unit(pieces).mean())),
        "min_projection_uv": float(min(projection)),
        "rank": rank, "states": states,
        "distortion_percent": float(100 * np.median(abs(tag[:n, 1] / first))),
        "direct_response_uv": float(np.median(abs(v[n:, 1]))),
        "fundamental_uv": float(np.median(abs(v[:n, 0]))),
        "seconds_uv": abs(pieces.mean(0)).tolist(),
        "aligned_uv": np.column_stack([phasors.real, phasors.imag]).tolist(),
        "quiet_samples_uv": [float(x) for x in baseline],
        "other_samples_uv": [float(x) for x in other],
        "neighbor_samples_uv": np.asarray(neighbors).tolist(),
        "monitor_harmonic": float(distortion),
        "direct_gain": float(max(abs(v[n:, 1] / tag[n:, 1]))),
        "fundamental_gain": float(max(abs(v[:n, 0] / first))),
    }


def evaluate(fly, voltage, piezo):
    if (len(voltage) != len(piezo) or len(voltage) < 100 * RATE
            or not np.isfinite(voltage).all() or not np.isfinite(piezo).all()):
        raise Unusable("Truncated, missing or misaligned voltage and piezo samples.")
    timing = {"voltage": clock(voltage), "piezo": clock(piezo)}
    if any(v["increments"] >= 0 for v in timing.values()):
        raise Unusable("Timing diagnostic outside the prespecified range.")
    bouts = epochs(piezo)
    return {"fly": fly, "clock": timing, "bouts": [list(b) for b in bouts], **measure(voltage, piezo, bouts)}
