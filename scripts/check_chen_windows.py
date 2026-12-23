"""Measure how often the published Chen signals are zero in the original forecast windows."""
import csv
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
from digitalfly import muscle_study, phase  # noqa: E402


def count(flow, hz):
    """Count zero mean yaw, zero yaw throughout, and no measured change on any axis separately."""
    if flow.ndim != 2 or flow.shape[1] != 3 or not np.isfinite(flow).all():
        raise ValueError("Expected three finite ball signals.")
    i, y, *_ = phase.windows(360.*flow[:, 2], hz=hz)
    w = hz//10
    target = flow[i[:, None]+np.arange(w, 2*w)]
    return np.array([len(y), np.sum(y == 0.), np.sum((target[:, :, 2] == 0.).all(1)),
                     np.sum((target == 0.).all((1, 2)))])


def animal(path):
    keys = ["Trial", "ROI", "Frame_times", "Pitch", "Roll", "Yaw"]
    with path.open() as f:
        header = next(csv.reader(f))
    x = np.loadtxt(path, delimiter=",", skiprows=1, usecols=[header.index(k) for k in keys])
    hz = muscle_study.clock(path)
    counts = []
    for trial in np.unique(x[:, 0]):
        rows = x[x[:, 0] == trial]
        # Each ROI repeats the same ball measurements. Count each time only once.
        rois = np.unique(rows[:, 1])
        seq = rows[rows[:, 1] == rois[0], 2:]
        if (not np.isfinite(seq).all() or np.max(abs(np.diff(seq[:, 0])-1/hz)) > .003
                or any(not np.array_equal(rows[rows[:, 1] == roi, 2:], seq) for roi in rois[1:])):
            raise ValueError(f"Unexpected time or ROI data for {path.name} trial {trial}.")
        counts.append(count(seq[:, 1:], hz))
    n, mean, yaw, all_axes = map(int, np.sum(counts, axis=0))
    return dict(hz=hz, windows=n, zero_mean_yaw=mean/n, all_yaw_zero=yaw/n, all_axes_zero=all_axes/n)


def main():
    result = {}
    for group, ids in [("phase-test", phase.PAIRS), ("phase-agreement", phase.FOLLOW),
                       ("muscle-test", muscle_study.LINES)]:
        flies = {key: animal(phase.path_for(ROOT/".cache/recordings", key)) for key in ids}
        means = {k: float(np.mean([fly[k] for fly in flies.values()]))
                 for k in ("zero_mean_yaw", "all_yaw_zero", "all_axes_zero")}
        result[group] = dict(flies=flies, means=means, windows=sum(fly["windows"] for fly in flies.values()))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
