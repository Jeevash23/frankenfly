"""Availability-aware spike calls for the two fixed PFL3 development recordings."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy import signal

from .maze import digest
from .pfl3_archive import checked_table

SAMPLE_RATE = 10_000
DISTANCE = 50
TOLERANCE = 10
DELAYS = (15, 25, 45, 65)
MANIFEST = Path("data/recordings/pfl3-timing.json")
CACHE = Path(".cache/recordings/compass2024")
RAW = {"2021_07_12_0008": (115, .4), "2021_07_09_0003": (110, .3)}
FRAME_LABELS = ("t", "heading", "side", "forw", "xstim", "stimid", "temp", "vm_sp_subtracted", "sp_rate")


def _band(hz):
    if hz not in (110, 115):
        raise ValueError("Use the recording's published PFL3 band.")
    return signal.butter(8, [hz, 3000], btype="bandpass", fs=SAMPLE_RATE)


def kernel(hz, delay_ms):
    """Truncate a two-pass impulse, then remove its DC response before shifting it into the past."""
    if delay_ms not in DELAYS or not isinstance(delay_ms, int):
        raise ValueError("Unsupported PFL3 delay.")
    span = delay_ms * (SAMPLE_RATE // 1000) - DISTANCE
    impulse = np.zeros(10001)
    impulse[5000] = 1.
    centered = signal.filtfilt(*_band(hz), impulse)[5000 - span:5001 + span]
    return centered - centered.mean()


def available(voltage, hz, threshold, delay_ms=25):
    """Return report times, not backdated peaks, in samples at 10 kHz.

    Each candidate must beat all candidate peaks less than 5 ms away. The last
    possible competitor needs one further sample for a local-maximum check.
    Discard both edge regions without padding or looking beyond the prefix.
    """
    fir = kernel(hz, delay_ms)
    x = np.asarray(voltage)
    if (x.ndim != 1 or not np.isfinite(x).all() or not np.isfinite(threshold) or threshold <= 0):
        raise ValueError("A finite single-channel trace and positive threshold are required.")
    if len(x) < len(fir) + 2 * DISTANCE:
        return np.array([], dtype=np.int64)
    y = signal.lfilter(fir, [1.], x - x[0])
    candidates = np.flatnonzero((y[1:-1] > y[:-2]) & (y[1:-1] >= y[2:]) & (y[1:-1] >= threshold)) + 1
    values = y[candidates]
    start = np.searchsorted(candidates, candidates - DISTANCE + 1)
    stop = np.searchsorted(candidates, candidates + DISTANCE)
    keep = start + 1 == stop
    for j in np.flatnonzero(~keep):
        keep[j] = np.argmax(values[start[j]:stop[j]]) + start[j] == j
    peaks = candidates[keep]
    reports = peaks + DISTANCE
    return reports[(reports < len(x)) & (peaks >= len(fir) - 1 + DISTANCE)]


def agreement(reference, detected):
    """One-to-one agreement with released marks at ±1 ms, including edge losses."""
    for events in (reference, detected):
        if (events.ndim != 1 or events.dtype.kind not in "iu" or np.any(events < 0)
                or np.any(np.diff(events.astype(np.int64)) < DISTANCE)):
            raise ValueError("Expected sorted, separate spike indices.")
    ref, test = reference.astype(np.int64), detected.astype(np.int64)
    n, m = len(ref), len(test)
    if n and m:
        idx = np.searchsorted(ref, test)
        err = np.minimum(abs(test - ref[np.maximum(idx - 1, 0)]), abs(test - ref[np.minimum(idx, n - 1)]))
        hits, exact = int((err <= TOLERANCE).sum()), int((err == 0).sum())
    else:
        hits = exact = 0
    return {"reference": n, "detected": m, "hits": hits, "exact": exact,
            "precision": hits / m if m else None, "recall": hits / n if n else None,
            "f1": 2 * hits / (n + m) if n + m else None}


def align_frames(t, spike_rate, marks):
    """The source bins the interval starting at each camera timestamp."""
    if (t.ndim != 1 or len(t) < 2 or t.shape != spike_rate.shape
            or not np.isfinite(t).all() or not np.isfinite(spike_rate).all()):
        raise ValueError("Invalid frame times or rates.")
    lo = np.rint(t * SAMPLE_RATE).astype(int)
    hi = np.r_[lo[1:], min(len(marks), lo[-1] + 200)]
    if lo[0] < 0 or np.any(hi <= lo):
        raise ValueError("Frame clock outside voltage sample range.")
    count = np.r_[0, marks.cumsum(dtype=np.int64)]
    rates = SAMPLE_RATE * (count[hi] - count[lo]) / (hi - lo)
    return {"bins": len(lo), "matched_bins": int((abs(rates - spike_rate) <= 1e-4).sum()),
            "max_rate_error": float(max(abs(rates - spike_rate))),
            "frame_width_samples": int(np.median(hi - lo))}


def _load(root, entry):
    try:
        import h5py
    except ImportError as exc:
        raise ValueError("Raw PFL3 timing needs h5py from the optional NWB or vision environment.") from exc
    key = entry["recording"]
    if key not in RAW or RAW[key] != (entry["low_hz"], entry["threshold_mv"]):
        raise ValueError("Only the two July PFL3 development recordings are available.")
    raw, frames = entry["raw"], entry["frames"]
    for meta in (raw, frames):
        if meta["phase"] != "development" or meta["key"] != key:
            raise ValueError("Wrong PFL3 recording split.")
    path = root / CACHE / (key + "_orig.h5")
    if path.is_symlink() or path.stat().st_size != raw["size"] or digest(path) != raw["sha256"]:
        raise ValueError("Unexpected raw PFL3 source.")
    with h5py.File(path, "r") as f:
        if list(f) != ["df_orig"] or not isinstance(f.get("df_orig", getlink=True), h5py.HardLink):
            raise ValueError("Unexpected raw HDF5 layout.")
        table = f["df_orig"]
        if set(table) != {"axis0", "axis1", "block0_items", "block1_items", "block0_values", "block1_values"}:
            raise ValueError("Unexpected raw table.")
        for k in table:
            if not isinstance(table.get(k, getlink=True), h5py.HardLink):
                raise ValueError("External links are not supported.")
            d = table[k]
            if not isinstance(d, h5py.Dataset) or d.is_virtual or d.external or d.dtype.kind not in "Sif":
                raise ValueError("Expected plain numeric or text channels.")
        x, s = table["block0_values"], table["block1_values"]
        if (x.shape != (raw["rows"], 2) or s.shape != (raw["rows"], 1)
                or x.dtype != np.dtype("<f4") or s.dtype != np.dtype("<f8")
                or list(table["block0_items"][:]) != [b"t", b"vm"] or list(table["block1_items"][:]) != [b"sp"]):
            raise ValueError("Unexpected voltage or mark columns.")
        t, v = x[:].T
        sp = s[:, 0]
    if (not np.isfinite(v).all() or not np.isfinite(t).all() or not ((sp == 0) | (sp == 1)).all()
            or np.max(abs(t - np.arange(len(t)) / SAMPLE_RATE)) >= .00005):
        raise ValueError("Bad voltage sample, spike mark or time base.")
    frame = checked_table(root / CACHE / (key + ".h5"), frames, FRAME_LABELS)
    return v, sp, frame


def _jitter_check(voltage):
    """Compare increments in lower-amplitude windows with a three-sample centered mean."""
    z = voltage[:len(voltage) // 500 * 500].reshape(-1, 500)
    ranges = np.ptp(z, axis=1)
    quiet = z[ranges <= np.median(ranges)]
    delta = np.diff(quiet)
    box = (delta[:, :-2] + delta[:, 1:-1] + delta[:, 2:]) / 3

    def lag(diff):
        return float(np.corrcoef(diff[:, :-1].ravel(), diff[:, 1:].ravel())[0, 1])

    return lag(delta), lag(box)


def development(root):
    entries = json.loads((root / MANIFEST).read_text())["records"]
    if tuple(item["recording"] for item in entries) != tuple(RAW):
        raise ValueError("The PFL3 development set changed.")
    rows, checks = [], []
    for entry in entries:
        key = entry["recording"]
        hz, cutoff = RAW[key]
        v, marks, frame = _load(root, entry)
        native, centered = _jitter_check(v)
        bins = align_frames(frame["t"], frame["sp_rate"], marks)
        known = np.flatnonzero(marks)
        offline = signal.find_peaks(signal.filtfilt(*_band(hz), v), height=cutoff, distance=DISTANCE)[0]
        checks.append({"recording": key, **bins, "offline": agreement(known, offline),
                       "lag_increments": native, "lag_box": centered})
        for delay in DELAYS:
            times = available(v, hz, cutoff, delay)
            for end in (7891, 154422, 238650, 477761):
                if not np.array_equal(available(v[:end], hz, cutoff, delay), times[times < end]):
                    raise ValueError("Availability changed after truncation.")
            rows.append({"recording": key, "latency_ms": delay, "prefix_checks": 4,
                         **agreement(known, times - delay * (SAMPLE_RATE // 1000))})
        del v, marks, frame
    return {"command": "spike-latency", "phase": "development", "status": "exploratory",
            "tolerance_ms": 1, "checks": checks, "rows": rows}


def markdown(result):
    lines = ["# PFL3 spike timing", "", "Two July development recordings · 10 kHz · agreement within 1 ms", "",
             "The release uses an offline filter and a threshold chosen for each recording. "
             "The finite detector reports a timestamp only after the listed delay. "
             "Agreement with the release cannot establish biological sensitivity or specificity.", ""]
    for rec in result["checks"]:
        exact = rec["offline"]["exact"]
        lines.append(f"- {rec['recording']} · {exact} of {rec['offline']['reference']} exact offline marks, "
                     f"{rec['matched_bins']} of {rec['bins']} rate bins reproduced.")
    lines.extend(["", "| Recording | Delay (ms) | Matched | Precision | Recall | F1 |",
                  "| --- | ---: | ---: | ---: | ---: | ---: |"])
    for row in result["rows"]:
        lines.append(f"| {row['recording']} | {row['latency_ms']} | {row['hits']} | "
                     f"{row['precision']:.4f} | {row['recall']:.4f} | {row['f1']:.4f} |")
    return "\n".join(lines) + "\n"

RECEIPT = Path("runs/audit/pfl3-spikes.json")


def saved(root):
    """Check the small local audit without loading either voltage trace."""
    expected = json.loads((root / MANIFEST).read_text()).get("audit_sha256")
    path = root / RECEIPT
    if not path.is_file() or not expected or digest(path) != expected:
        raise ValueError("Missing or changed PFL3 timing measurements. Use --development to measure again.")
    result = json.loads(path.read_text())
    ids = [(r["recording"], r["latency_ms"]) for r in result["rows"]]
    if (result["command"] != "spike-latency" or result["status"] != "exploratory"
            or result["phase"] != "development" or result["tolerance_ms"] != 1
            or ids != [(rec, d) for rec in RAW for d in DELAYS]
            or [r["recording"] for r in result["checks"]] != list(RAW)):
        raise ValueError("Unexpected PFL3 measurement inventory.")
    for r in result["rows"]:
        n, m, hits = r["reference"], r["detected"], r["hits"]
        if (min(n, m) <= 0 or not 0 <= r["exact"] <= hits <= min(n, m)
                or r["f1"] != 2 * hits / (n + m) or r["precision"] != hits / m or r["recall"] != hits / n):
            raise ValueError("Inconsistent spike agreement.")
    return result
