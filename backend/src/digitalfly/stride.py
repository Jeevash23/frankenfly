"""Guarded HS cell and leg signals from the Fujiwara et al. optogenetic walking clips."""
import io
import json
import zipfile
from contextlib import contextmanager

import numpy as np

from digitalfly import phase, steering, vnc

MANIFEST = vnc.ROOT / "data/recordings/hs-downloads.json"
PLAN = vnc.ROOT / "docs/STRIDE-PLAN.md"
LOCK = PLAN.with_name("STRIDE-FORECASTS.json")
SIDES = {"Left": 11, "Right": 19}
TIMES = (40, 50, 60, 70)
HS = "HS rise"
LEG = "Left foreleg"
BOTH = "HS and leg"
PAST = "Prior yaw"
SLOW = "HS 120 ms guard"
REVERSE = "Reversed HS"
SHIFT = "Rotated HS (noncausal)"


def archive(folder):
    return vnc.verified(folder, MANIFEST)["fujiwara2022-Data2.zip"]


def members(z, group, n):
    paths = [f"{group}/Cell{i}.mat" for i in range(1, n+1)]
    actual = [k for k in z.namelist() if k.startswith(group+"/") and k.endswith(".mat")]
    if sorted(actual) != sorted(paths):
        raise ValueError(f"Inconsistent recording list in {group}.")
    return paths


@contextmanager
def cell(z, path):
    """Read one named MATLAB 7.3 member of the checksum-verified archive in memory."""
    try:
        import h5py
    except ImportError as exc:
        raise ValueError("The stride replay needs HDF5 support. Use ./scripts/setup.sh --with nwb.") from exc
    with h5py.File(io.BytesIO(z.read(path)), "r") as data:
        yield data


def channel(data, name, front=False):
    node = data[name]
    if front:
        if node.shape != (3, 1) or node.dtype.kind != "O":
            raise ValueError(f"Expected three leg channels in {name}.")
        node = data[node[0, 0]]
    if node.ndim != 2 or min(node.shape) != 1 or node.dtype.kind not in "fiu":
        raise ValueError(f"Unexpected vector in {name}.")
    return node[:].ravel().astype(float)


def opt_runs(z):
    for side, n in SIDES.items():
        for i, path in enumerate(members(z, f"OptRunsLeftLegs{side}HS", n), 1):
            yield f"{side}-{i:02}", side, path


def contrast(traces, end, width, prior):
    """Recent sample mean minus immediately preceding mean, within each clip."""
    if (traces.ndim != 2 or not len(end) or min(width, prior) < 1
            or min(end) < width+prior-1 or max(end) >= traces.shape[1]):
        raise ValueError("Insufficient within-clip history.")
    indices = np.asarray(end)[:, None] + np.arange(1-width-prior, 1)
    history = traces[:, indices]
    return history[:, :, prior:].mean(2) - history[:, :, :prior].mean(2)


def signals(vm, horizontal, borders, side):
    if (side not in SIDES or vm.ndim != 1 or len(vm) < 200 or len(vm) % 100
            or not vm.shape == horizontal.shape == borders.shape
            or not np.isfinite([vm, horizontal, borders]).all()
            or not np.array_equal(borders, np.arange(len(vm)) % 100 == 0)):
        raise ValueError("Require finite aligned data and one-second clip boundaries.")
    clips = vm.reshape(-1, 100)
    end = np.asarray(TIMES)-6
    sign = 1 if side == "Left" else -1
    hs = sign * contrast(clips, end, 5, 15)
    slow = sign * contrast(clips, end-6, 5, 15)
    # A speed at frame j is obtained from positions j-1 and j. The first difference ends at 1.
    speed = abs(np.diff(horizontal.reshape(-1, 100), axis=1)) * (100/1000)
    leg = -contrast(speed, end-1, 10, 20)
    return {HS: hs, LEG: leg, BOTH: hs+leg/5., SLOW: slow, REVERSE: -hs,
            SHIFT: np.roll(hs, len(hs)//2, axis=0)}


def freeze(path):
    predictions, info = {}, {}
    with zipfile.ZipFile(path) as z:
        for key, side, member in opt_runs(z):
            with cell(z, member) as data:
                scores = signals(channel(data, "Vm"), channel(data, "XposTT", True),
                                 channel(data, "boarder"), side)
            predictions[key] = scores
            info[key] = dict(side=side, clips=len(scores[HS]), member=member)
    if sum(r["clips"] for r in info.values()) != 3250:
        raise ValueError("Missing optogenetic walking clips.")
    return predictions, dict(plan=steering.digest(PLAN), archive=steering.digest(path),
                             times=list(TIMES), records=info, hashes=phase.hashes(predictions))


def validate(predictions, meta, lock):
    if (meta != lock or meta["plan"] != steering.digest(PLAN) or meta["times"] != list(TIMES)
            or meta["hashes"] != phase.hashes(predictions)
            or any(a.shape != (meta["records"][k]["clips"], len(TIMES))
                   for k, scores in predictions.items() for a in scores.values())):
        raise ValueError("Stride plan, clip structure or predictions changed. Refusing to read angular velocity.")


def targets(path, predictions, meta):
    validate(predictions, meta, json.loads(LOCK.read_text()))
    if steering.digest(path) != meta["archive"]:
        raise ValueError("HS archive changed.")
    yaw = {}
    with zipfile.ZipFile(path) as z:
        for key, record in meta["records"].items():
            with cell(z, record["member"]) as data:
                values = channel(data, "Va")
                if len(values) != record["clips"]*100 or not np.isfinite(values).all():
                    raise ValueError(f"Unexpected angular velocity samples in {key}.")
                yaw[key] = values.reshape(-1, 100)
    return yaw


def outcomes(yaw, horizon):
    """Return complete within-clip trapezoids, plus recent and preceding behavior."""
    if (yaw.ndim != 2 or yaw.shape[1] != 100 or not np.isfinite(yaw).all()
            or horizon not in (-50, 50, 150, 250)):
        raise ValueError("Expected finite 100 Hz clips and a predeclared horizon.")
    offset = horizon//10
    keep = np.asarray(TIMES) + offset + 5 < 100
    t = np.asarray(TIMES)[keep, None]
    samples = yaw[:, t + offset + np.arange(-5, 6)]
    y = (.5*(samples[:, :, 0]+samples[:, :, -1]) + samples[:, :, 1:-1].sum(2))/10
    recent = yaw[:, t-6+np.arange(-9, 1)].mean(2)
    previous = yaw[:, t-6+np.arange(-19, -9)].mean(2)
    return keep, y, recent, previous
