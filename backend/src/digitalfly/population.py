"""Read only the pinned numeric blocks from Aymanns trial 001. Never unpickle downloads."""
import json
import pickletools
from pathlib import Path

import numpy as np

from digitalfly import frame_study, joint_motion as jm, steering, synchronized, vnc
from digitalfly.neural import cord

N = 54000
FLIES = tuple(f"Fly{i}" for i in range(1, 6))
ORDER = ("LF", "LM", "LH", "RF", "RM", "RH")
PLAN = vnc.ROOT / "docs/JOINT-PLAN.md"


def checked(folder, fly, suffix):
    manifest = json.loads((vnc.ROOT / "data/recordings/downloads.json").read_text())
    matches = [r for r in manifest if r["name"].startswith(f"aymanns2022-{fly}-") and r["name"].endswith(suffix)]
    if len(matches) != 1:
        raise ValueError(f"Expected a pinned {suffix} for {fly}.")
    entry, = matches
    path = Path(folder)/entry["name"]
    if not path.is_file() or path.stat().st_size != entry["bytes"] or steering.digest(path) != entry["sha256"]:
        raise ValueError(f"Missing or mismatched {path.name}. Use scripts/fetch_recording.py.")
    return path


def pose(path):
    names, blocks = [], []
    with path.open("rb") as stream:
        for _, val, _ in pickletools.genops(stream):
            if isinstance(val, str) and val.startswith(("Pose__", "Angle__")):
                names.append(val)
            if isinstance(val, bytes) and len(val) >= N*8:
                blocks.append(np.frombuffer(val, "<f8").reshape(-1, N))
    if len(names) != 132 or not np.array_equal(blocks[0].view("<i8")[0], np.arange(N)):
        raise ValueError("Unexpected camera index or joint layout.")
    # Pinned pandas exports store the first 101 columns together and 31 singleton blocks.
    data = dict(zip(names, np.vstack(blocks[1:]), strict=True))
    claws = np.stack([np.stack([data[f"Pose__{leg}_leg_Claw_{a}"] for a in "xyz"], 1) for leg in ORDER], 1)
    pitch = np.stack([data[f"Angle__{leg}_leg_FTi_pitch"] for leg in ORDER], 1)
    return claws, pitch


def population(path, centers):
    right = centers[:, 0] >= 320
    if not right.any() or right.all():
        raise ValueError("Both neural sides must be represented.")
    # The first records are the warped stack, one camera-length series per ROI.
    n = N * len(right)
    arrays = []
    with path.open("rb") as stream:
        for _, val, _ in pickletools.genops(stream):
            if isinstance(val, bytes) and len(val) >= 4*n:
                arrays.append(val)
                if len(arrays) == 3:
                    break
    frames, dff, ids = [np.frombuffer(raw, dtype, count=n).reshape(-1, N)
                        for raw, dtype in zip(arrays, ("<i4", "<f8", "<i8"), strict=True)]
    if not ((frames == np.arange(N)).all() and (ids == np.arange(len(right))[:, None]).all()
            and np.isfinite(dff).all() and (dff[:, :-1] > -100).all()):
        raise ValueError("Unexpected neural frames, fluorescence values or region indices.")
    # The last interpolated frame has six impossible values and is outside all forecasts.
    log = np.log1p(dff[:, :-1]/100.)
    return np.pad(log[right].mean(0)-log[~right].mean(0), (0, 1), mode="edge")


def freeze(folder):
    trials = {}
    for fly in FLIES:
        claw, pitch = pose(checked(folder, fly, "post_processed.pkl"))
        centers = np.loadtxt(checked(folder, fly, "roi_centers.txt"))
        contrast = population(checked(folder, fly, "roi_dFF.pkl"), centers)
        trials[fly] = jm.forecasts(claw, pitch, contrast)
    return trials


def hashes(trials):
    return {fly: {k: synchronized.fingerprint(v) for k, v in pred.items()} for fly, pred in trials.items()}


def target(raw):
    """Each increment ends on its row's frame. Sample t uses rows t-4 to t+5 inclusive."""
    if (raw.shape != (N, 2) or not np.isfinite(raw).all() or raw[0, 0] not in (0, 1)
            or not (np.diff(raw[:, 0]) == 1).all()):
        raise ValueError("Unexpected FicTrac frame count, gap or invalid rotation.")
    return jm.average(-np.degrees(raw[:, 1])*jm.HZ, 10)[205:]


def evaluate(fly, pred, y):
    rows = []
    for method, series in pred.items():
        x = series[200:-5]
        if y.shape != x.shape or not np.isfinite(x).all():
            raise ValueError("Expected finite, aligned predictions.")
        rows.append(dict(source=fly, predictor=method, samples=len(y),
                         rmse_deg_s=float(np.mean((x-y)**2)**.5), mae_deg_s=float(abs(x-y).mean()),
                         predicted_magnitude=float(abs(x).mean()), measured_magnitude=float(abs(y).mean()),
                         **frame_study.errors(y, x)))
    return rows


def paired(rows, reference):
    delta = frame_study.paired(rows, reference, jm.DYNAMIC)
    omitted = {}
    for fly in FLIES:
        subset = [r for r in rows if r["source"] != fly]
        values = frame_study.paired(subset, reference, jm.DYNAMIC)
        omitted[fly] = {k: values[k]["change"] for k in ("rmse", "mae")}
    return dict(delta, leave_out=omitted)


def score(folder, trials):
    if set(trials) != set(FLIES):
        raise ValueError("The independent comparison requires all five flies.")
    locked = hashes(trials)
    rows, targets = [], {}
    for fly in FLIES:
        config = checked(folder, fly, "config.txt").read_text()
        if not any(line.replace(" ", "") == "c2a_r:{0,0,0}" for line in config.splitlines()):
            raise ValueError("Unexpected FicTrac camera orientation.")
        y = target(np.loadtxt(checked(folder, fly, ".dat"), delimiter=",", usecols=(0, 6)))
        targets[fly] = synchronized.fingerprint(y)
        rows.extend(evaluate(fly, trials[fly], y))
    averages = {}
    for method in trials[FLIES[0]]:
        subset = [r for r in rows if r["predictor"] == method]
        means = {k.removesuffix("_deg_s"): float(np.mean([r[k] for r in subset]))
                 for k in ("rmse_deg_s", "mae_deg_s", "predicted_magnitude", "measured_magnitude",
                           "below_ten", "larger", "still", "opposite", "overshoot", "correct")}
        averages[method] = dict(means, primary_minus=paired(rows, method))
    success = all(averages[k]["primary_minus"]["lower_both"] for k in (jm.STATIC, jm.ZERO))
    return dict(cohort="joint-test", primary=jm.DYNAMIC, success=success,
                source="Aymanns et al., doi:10.7910/DVN/QQMNQK v1.0, CC0. Trial 001.",
                graph_sha256=cord.SHA, protocol_sha256=steering.digest(PLAN),
                predictions_sha256=locked, target_sha256=targets, rows=rows, averages=averages,
                assumptions="Offline population proxy routed through BANC. Joint-derived movement, inferred "
                            "support and engineered feedback. Shifted control uses future inputs. No training.")


def markdown(result):
    verdict = "met" if result["success"] else "missed"
    lines = ["# Independent joint replay", "", result["source"], "", result["assumptions"], "",
             f"The dynamic VNC {verdict} the four comparisons at 150 ms. Equal weight per fly. "
             "Lower errors are better. All speeds are in degrees/s.", "",
             "| Method | RMSE | MAE | Mean absolute prediction |", "| --- | ---: | ---: | ---: |"]
    for label, v in result["averages"].items():
        lines.append(f'| {label} | {v["rmse"]:.4f} | {v["mae"]:.4f} | {v["predicted_magnitude"]:.4f} |')
    lines.extend(["", "Paired differences are dynamic minus reference. Intervals resample five animals.", ""])
    for ref in (jm.ZERO, jm.STATIC, "Joint only", "No recurrence", "Simple filter"):
        d = result["averages"][ref]["primary_minus"]
        def show(k):
            lo, hi = d[k]["interval"]
            return f'{k.upper()} {d[k]["change"]:+.4f} [{lo:+.4f}, {hi:+.4f}]'
        lines.append(f'- Against {ref}, {show("rmse")}, {show("mae")}. Both lower in {d["wins"]}/5.')
    return "\n".join(lines)+"\n"
