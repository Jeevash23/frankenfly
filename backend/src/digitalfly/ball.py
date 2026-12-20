"""Time-local transfer of a walking speed rule to new spherical treadmill recordings."""
import json
from pathlib import Path
import zlib

import numpy as np

from digitalfly import social_data, steering, synchronized, travel
from digitalfly.social_pose import TAPER, ZERO

PLAN = social_data.PLAN.with_name("BALL-PLAN.md")
MANIFEST = social_data.MANIFEST.with_name("ball-downloads.json")
LOCK = PLAN.with_name("BALL-FORECASTS.json")
FLIES = ("087", "089", "094", "097", "098", "099", "100", "101", "105")
COLUMNS = {"AnimalHeading": 1, "Position": 2, "MovementSpeed": 1, "RotationDeltaLabFrame": 3}
DECAY = "Decayed yaw"
POINTS = (ZERO, DECAY, TAPER)


def field(blob, row, n, columns):
    """Read a verified sequence of gzip-filtered HDF5 chunks, each one column wide."""
    block = row["block"]
    if (not 0 < block <= 4096 or len(row["columns"]) != columns
            or any(len(parts) != (n+block-1)//block for parts in row["columns"])):
        raise ValueError("Unexpected FicTrac column layout.")
    values = np.empty((n, columns), dtype="<f8")
    for j, parts in enumerate(row["columns"]):
        for i, (start, size) in zip(range(0, n, block), parts):
            if start < 0 or size <= 0 or start+size > len(blob):
                raise ValueError("Truncated FicTrac range.")
            decoder = zlib.decompressobj()
            try:
                raw = decoder.decompress(blob[start:start+size], 8*block+1)
            except zlib.error as exc:
                raise ValueError("Invalid FicTrac compression.") from exc
            if len(raw) != 8*block or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
                raise ValueError("Unexpected FicTrac block size.")
            values[i:i+block, j] = np.frombuffer(raw, dtype="<f8")[:n-i]
    if synchronized.fingerprint(values) != row["decoded_sha256"]:
        raise ValueError("Decoded FicTrac samples differ from the original NWB dataset.")
    return values


def read(folder, record):
    fly = record["subject"]
    if (fly not in FLIES or record["name"] != f"brezovec-{fly}.bin" or record["rate_hz"] != 50
            or not 201 < record["frames"] <= 100000 or record["fields"].keys() != COLUMNS.keys()):
        raise ValueError("Unexpected clock or track manifest for ball-test.")
    path = Path(folder)/record["name"]
    if not path.is_file() or path.stat().st_size != record["bytes"] or steering.digest(path) != record["sha256"]:
        raise ValueError(f"Missing or mismatched {path.name}. Use scripts/fetch_recording.py --cohort ball-test.")
    blob = path.read_bytes()
    return {k: field(blob, record["fields"][k], record["frames"], c) for k, c in COLUMNS.items()}


def principal(x):
    return (x+np.pi) % (2*np.pi)-np.pi


def channels(data):
    return data["AnimalHeading"][:, 0], data["Position"]*4.5


def unit_check(data):
    """Compare neighboring heading and displacement changes with other FicTrac columns."""
    h, p = channels(data)
    delta = principal(np.diff(h))
    z = data["RotationDeltaLabFrame"][1:, 2]
    step = np.linalg.norm(np.diff(p, axis=0), axis=1)
    scalar = data["MovementSpeed"][1:, 0]*4.5
    pairs = np.isfinite(delta+z+step+scalar)
    if not pairs.any():
        raise ValueError("No complete first differences in FicTrac.")
    def mae(v):
        return round(float(np.mean(abs(v[pairs]))), 12)
    return dict(pairs=int(pairs.sum()), same_mae_rad=mae(delta-z), opposite_mae_rad=mae(delta+z),
                step_mae_mm=mae(step-scalar), mean_step_mm=mae(step), mean_rotation_rad=mae(z))


def cutoffs(heading, position):
    """Eligibility uses only missingness and availability, with history and outcome kept separate."""
    if heading.ndim != 1 or position.shape != (len(heading), 2):
        raise ValueError("Expected matching ball heading and position.")
    t = np.arange(200, len(heading)-10, 5)
    missing = ~np.isfinite(heading) | ~np.isfinite(position).all(axis=1)
    cumulative = np.r_[0, np.cumsum(missing)]
    t = t[cumulative[t+11] == cumulative[t-200]]
    if not len(t):
        raise ValueError("No eligible four-second histories and future intervals.")
    return t


def prepare(heading, position, t):
    """History only. Valid even when the last available observation is the cutoff itself."""
    if (heading.ndim != 1 or position.shape != (len(heading), 2) or t.ndim != 1 or not t.size
            or t.dtype.kind != "i" or t.min() < 200 or t.max() >= len(heading)):
        raise ValueError("Expected one complete past per cutoff.")
    speed = np.linalg.norm(position[t]-position[t-5], axis=1)*10.
    j = t[:, None]-5*np.arange(40)
    fast = np.degrees(principal(heading[j]-heading[j-2]))*25.
    k = j[:, :20]
    slow = np.degrees(principal(heading[k]-heading[k-5]))*10.
    decayed = slow[:, 0]*np.exp(-1.25)
    result = dict(index=t, speed=speed, gain=np.clip(.3+.7*speed, .3, 1.3),
                  recent=fast[:, :20], older=fast[:, 20:], long=slow)
    result.update({ZERO: np.zeros_like(speed), DECAY: decayed, TAPER: decayed*travel.taper(speed)})
    if not all(np.isfinite(x).all() for x in result.values()):
        raise ValueError("Missing or invalid ball forecast inputs.")
    return result


def marks(series):
    return {k: synchronized.fingerprint(np.round(v, 6)) for k, v in series.items()}


def forecasts(folder):
    records = json.loads(MANIFEST.read_text())
    if tuple(r["subject"] for r in records) != FLIES:
        raise ValueError("Expected nine specified flies in ball-test.")
    lock = dict(plan=steering.digest(PLAN), manifest=steering.digest(MANIFEST), records={})
    for r in records:
        data = read(folder, r)
        h, p = channels(data)
        t = cutoffs(h, p)
        series = prepare(h, p, t)
        for i in (0, len(t)//2, len(t)-1):
            stop = t[i]+1
            prefix = prepare(h[:stop], p[:stop], t[i:i+1])
            if any(not np.array_equal(v[i:i+1], prefix[k]) for k, v in series.items()):
                raise ValueError("Ball forecast changed after a future observation was removed.")
        lock["records"][r["subject"]] = dict(date=r["date"], input_sha256=r["sha256"], windows=len(t),
                                             hashes=marks(series), checks=unit_check(data))
    return lock


def verified(folder):
    """Check all inputs and forecasts before constructing the first future interval."""
    expected = json.loads(LOCK.read_text())
    if expected["plan"] != steering.digest(PLAN) or expected["manifest"] != steering.digest(MANIFEST):
        raise ValueError("Ball plan or manifest differs from the original.")
    if forecasts(folder) != expected:
        raise ValueError("At least one ball forecast or source differs from the original.")
    for r in json.loads(MANIFEST.read_text()):
        h, p = channels(read(folder, r))
        t = cutoffs(h, p)
        series = prepare(h, p, t)
        if marks(series) != expected["records"][r["subject"]]["hashes"]:
            raise ValueError("Ball forecasts changed during replay.")
        y = np.degrees(principal(h[t+10]-h[t+5]))*10.
        yield r, series, y
