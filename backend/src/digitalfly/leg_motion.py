"""Read three homologous landmarks in the supported, headless Braun recordings.

The archived coordinates have centered filters. Compare sustained movement in
separated windows only. No yaw, inferred behavior class, or neural signal is read.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import tarfile

import numpy as np

from . import _tracking_columns as tables

TRACKS = ("frtita", "mrtita", "hrtita", "frcofe")
CLOCKS = ("t", "laser_stim", "laser_start", "laser_stop", "laser_power_uW")
WANTED = CLOCKS + tuple(f"{p}_{axis}" for p in TRACKS for axis in "xy")
FPS = 100
GUARD = 50
LENGTH = 250
TRIALS = 5


def _average(motion, starts, first):
    return np.array([motion[i + first:i + first + LENGTH].mean(0) for i in starts])


def session(frame):
    """Calculate synchronized summaries. No exclusions based on change in motion."""
    t = np.asarray(frame["t"], dtype=float)
    if (t.ndim != 1 or len(t) < 2 * LENGTH or any(np.shape(frame[k]) != t.shape for k in WANTED)
            or any(not np.isfinite(frame[k]).all() for k in CLOCKS)):
        raise ValueError("Invalid tracking clock or unequal columns.")
    ticks = np.diff(t)
    if (abs(np.median(ticks) - 1 / FPS) > .0002 or (ticks <= 0).any()):
        raise ValueError("Expected a monotone 100 Hz recording.")
    stim = frame["laser_stim"]
    if not np.isin(stim, [0, 1]).all() or stim[0] or stim[-1]:
        raise ValueError("Incomplete or invalid stimulus channel.")
    starts = np.flatnonzero(np.diff(stim.astype(int)) == 1) + 1
    stops = np.flatnonzero(np.diff(stim.astype(int)) == -1) + 1
    if (not np.array_equal(starts, np.flatnonzero(frame["laser_start"]))
            or not np.array_equal(stops, np.flatnonzero(frame["laser_stop"]))):
        raise ValueError("Digital onsets disagree with the recorded markers.")
    xy = np.stack([np.column_stack([frame[p + "_x"], frame[p + "_y"]]) for p in TRACKS], axis=1)
    valid, dropped = [], {}
    for on, off in zip(starts, stops):
        lo, hi = on - GUARD - 2 * LENGTH, on + GUARD + LENGTH
        if lo < 0 or hi >= len(t):
            dropped[str(on)] = "incomplete window"
        elif off - on not in range(480, 521):
            dropped[str(on)] = "duration"
        elif stim[lo:on].any():
            dropped[str(on)] = "overlapping baseline"
        elif np.median(frame["laser_power_uW"][on:off]) != 10:
            dropped[str(on)] = "power label"
        elif not np.isfinite(xy[lo:hi + 1]).all():
            dropped[str(on)] = "missing landmark"
        elif not np.all((ticks[lo:hi] > .008) & (ticks[lo:hi] < .012)):
            dropped[str(on)] = "frame interval"
        elif np.abs(np.diff(xy[lo:hi + 1], axis=0)).max() >= 80:
            dropped[str(on)] = "coordinate step"
        else:
            valid.append(int(on))
    if len(valid) < TRIALS:
        raise ValueError("Fewer than five complete matched pulses.")
    # Subtract a simultaneous thoracic landmark instead of fitting against the full session.
    relative = xy[:, :3] - xy[:, 3:4]
    speed = np.linalg.norm(np.diff(relative, axis=0), axis=2) * FPS
    unanchored = np.linalg.norm(np.diff(xy[:, :3], axis=0), axis=2) * FPS
    before = _average(speed, valid, -GUARD - LENGTH)
    after = _average(speed, valid, GUARD)
    return {"pulses": len(starts), "used": len(valid), "start_frames": valid, "dropped": dropped,
            "median_dt_s": float(np.median(ticks)), "duration_frames": (stops - starts).tolist(),
            "trace_sha256": hashlib.sha256(xy.astype("<f8").tobytes()).hexdigest(),
            "previous": _average(speed, valid, -GUARD - 2 * LENGTH).tolist(),
            "before": before.tolist(), "during": after.tolist(),
            "camera_before": _average(unanchored, valid, -GUARD - LENGTH).tolist(),
            "camera_during": _average(unanchored, valid, GUARD).tolist()}


def archive(path: Path, sessions, sha256):
    """Stream selected members from a checked archive. No file extraction or object loading."""
    if (not sessions or len(set(sessions)) != len(sessions)
            or any(Path(s).name != s or not s.endswith("_nohead_t1_p10") for s in sessions)):
        raise ValueError("Expected unique supported, headless session names.")
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != sha256:
            raise ValueError("Archive checksum mismatch.")
    prefix = path.name.removesuffix("_novideo.tar.gz")
    targets = {f"{prefix}/{s}/processed/beh_df.pkl": s for s in sessions}
    results, exclusions = {}, {}
    with tarfile.open(path, "r|gz", bufsize=256 * 1024) as tar:
        for entry in tar:
            if entry.name not in targets:
                continue
            key = targets[entry.name]
            if (key in results or key in exclusions or not entry.isfile()
                    or not 0 < entry.size <= 64_000_000):
                raise ValueError("Repeated or invalid behavior table.")
            with tar.extractfile(entry) as part:
                raw = part.read()
            try:
                frame = tables.read_columns(raw, WANTED)
                results[key] = session(frame)
            except (ValueError, TypeError, AttributeError, IndexError, KeyError, OverflowError) as exc:
                exclusions[key] = f"{type(exc).__name__} · {exc}"
    for key in sessions:
        if key not in results and key not in exclusions:
            exclusions[key] = "Missing session in the archive."
    return {"sessions": results, "exclusions": exclusions}


def contrast(early, late):
    """Velocity change relative to total speed on both sides of the comparison."""
    denominator = np.sum(early + late)
    return (late - early) / denominator if denominator > 0 else np.zeros(3)


def fly_profiles(sessions):
    """Pulses share a session's weight and sessions share a fly's weight."""
    if not sessions:
        raise ValueError("No eligible sessions.")
    profiles = []
    for measurement in sessions:
        previous, before, during, raw_pre, raw_post = (
            np.mean(measurement[k], axis=0) for k in
            ("previous", "before", "during", "camera_before", "camera_during"))
        if any(x.shape != (3,) or not np.isfinite(x).all() or x.min() < 0
               for x in (previous, before, during, raw_pre, raw_post)):
            raise ValueError("Expected three finite nonnegative leg speeds.")
        profiles.append({"change": contrast(before, during),
                         "past": contrast(np.zeros(3), before),
                         "trend": contrast(previous, before),
                         "camera": contrast(raw_pre, raw_post)})
    return {key: np.mean([p[key] for p in profiles], axis=0).tolist() for key in profiles[0]}
