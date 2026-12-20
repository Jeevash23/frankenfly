"""Numeric-only Aymanns inputs, native scan timing, camera audit and separate FicTrac outcomes."""
import json
from pathlib import Path
import pickletools

import numpy as np

from digitalfly import population, steering, synchronized
from digitalfly.population import FLIES, N

PLAN = population.PLAN.with_name("NATIVE-PLAN.md")
LOCK = PLAN.with_name("NATIVE-FORECASTS.json")
MANIFEST = synchronized.MANIFEST.with_name("native-inputs.json")
TARGETS = MANIFEST.with_name("native-targets.json")
SESSIONS = ("003", "004", "005")
INPUTS = ("clock.f8", "first_roi.f8", "roi_centers.txt", "roi_dFF_2p.pkl", "post_processed.pkl", "config.txt")
CAMERA = 100
START = 500
STOP = 53000
STEP = 10


def paths(folder, *, outcomes=False):
    """Verify a separate manifest for the input phase. Never open the ball signal in that phase."""
    entries = json.loads((TARGETS if outcomes else MANIFEST).read_text())
    expected = len(SESSIONS)*len(FLIES)*(1 if outcomes else len(INPUTS))
    if len(entries) != expected or len({r["name"] for r in entries}) != expected:
        raise ValueError("Incomplete or duplicate native imaging file list.")
    files = {}
    for trial in SESSIONS:
        for fly in FLIES:
            prefix = f"aymanns{trial}-{fly}-"
            group = files[fly, trial] = {}
            for suffix in ((".dat",) if outcomes else INPUTS):
                match = [r for r in entries if r["name"].startswith(prefix) and r["name"].endswith(suffix)]
                if len(match) != 1 or Path(match[0]["name"]).name != match[0]["name"]:
                    raise ValueError(f"Expected one {suffix} for {fly}, session {trial}.")
                record = match[0]
                path = Path(folder)/record["name"]
                if (not path.is_file() or path.stat().st_size != record["bytes"]
                        or steering.digest(path) != record["sha256"]):
                    raise ValueError(f"Missing or changed {path.name}. Run scripts/fetch_recording.py --cohort native-test.")
                group[suffix] = path
    return files


def warped(path, regions):
    """Parse byte blocks in pinned pandas exports without unpickling the source or executing its code."""
    with path.open("rb") as stream:
        fields, blocks = [], []
        for _, value, _ in pickletools.genops(stream):
            if isinstance(value, str) and value in ("dFF", "ROI", "Source file", "Time", "warped", "denoised"):
                fields.append(value)
            if isinstance(value, bytes) and len(value) > 1024:
                blocks.append(value)
    if len(blocks) != 9 or fields != ["dFF", "ROI", "Source file", "Time", "warped", "denoised"]:
        raise ValueError("Unexpected native ROI table layout.")
    frames = np.frombuffer(blocks[0], "<i8")
    n = len(frames)
    if not 8500 <= n <= 9000 or not np.array_equal(frames, np.arange(n)):
        raise ValueError("Missing native scan numbers.")
    # First stack is warped. The denoised copy has a 30-frame offset and is not analyzed.
    def matrix(block, dtype):
        return np.frombuffer(block, dtype, count=regions*n).reshape(regions, n)
    frame, raw, index, times = [matrix(b, k) for b, k in zip(blocks[-4:], ("<i2", "<f8", "<i8", "<f8"))]
    if (not np.all(frame == frames) or not np.all(index == np.arange(regions)[:, None])
            or not np.all(times == times[0]) or not np.isfinite(raw).all()):
        raise ValueError("Mismatch in region identity, fluorescence or scan times.")
    return times[0].copy(), raw.copy()


def validate_clock(camera, scans, check, first):
    """Linear interpolation is used here only to compare the two published time bases."""
    if (camera.shape != (N,) or check.shape != camera.shape or scans.ndim != 1 or len(scans) < 2
            or scans.shape != first.shape or camera[0] != 0 or scans[0] != 0
            or not all(np.isfinite(a).all() for a in (camera, scans, check, first))
            or not np.all((np.diff(camera) > .009) & (np.diff(camera) < .011))
            or not np.all((np.diff(scans) > 0.) & (np.diff(scans) < .08))
            or scans[-1] < camera[-101]):
        raise ValueError("Unexpected camera or scan timing.")
    residual = abs(np.interp(camera[:-100], scans, first)-check[:-100])
    if residual.max() > 1.e-6:
        raise ValueError("Native scans and camera interpolation disagree.")
    return float(residual.max())


def read(group):
    config = group["config.txt"].read_text()
    if not any(line.replace(" ", "") == "c2a_r:{0,0,0}" for line in config.splitlines()):
        raise ValueError("Unexpected FicTrac orientation.")
    centers = np.loadtxt(group["roi_centers.txt"])
    if centers.ndim != 2 or centers.shape[1] != 2 or not np.isfinite(centers).all():
        raise ValueError("Expected finite two-dimensional ROI centers.")
    times, values = warped(group["roi_dFF_2p.pkl"], len(centers))
    camera, reference = [np.fromfile(group[k+".f8"], "<f8") for k in ("clock", "first_roi")]
    residual = validate_clock(camera, times, reference, values[0])
    claw, knee = population.pose(group["post_processed.pkl"])
    meta = dict(regions=len(centers), scans=len(times), frames=len(camera), camera_end=float(camera[-1]),
                clipped=int((values < -99.).sum()), interpolation_error=residual,
                time_sha256=synchronized.fingerprint(camera), native_time_sha256=synchronized.fingerprint(times))
    return (camera, times, values, centers[:, 0], claw, knee), meta


def measured(raw, camera, t):
    """Integrate the original signed angle increments with fractional endpoints on the camera clock."""
    population.target(raw)  # Reject non-consecutive or missing FicTrac rows.
    if (camera.shape != (N,) or not np.isfinite(camera).all() or np.any(np.diff(camera) <= 0.)
            or t.ndim != 1 or not t.size or not np.issubdtype(t.dtype, np.integer)
            or t.min() < STEP or t.max()+2*STEP >= N or camera[t[-1]]+.2 > camera[-1]
            or camera[t[0]] < .1 or np.any(np.diff(t) <= 0)):
        raise ValueError("Incomplete timing window for turning.")
    angle = -np.degrees(np.cumsum(raw[:, 1]))
    def at(offset):
        return np.interp(camera[t]+offset, camera, angle)
    return dict(future=10.*(at(.2)-at(.1)), recent=10.*(at(0.)-at(-.1)),
                frames=10.*(angle[t+20]-angle[t+10]))
