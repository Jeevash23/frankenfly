"""Frozen timing controls and paired closed-loop trials. See docs/MOTOR-PLAN.md."""
import csv
import json
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

from digitalfly import steering, transfer, unseen, vnc
from digitalfly.neural import cord

PLAN = vnc.ROOT / "docs/MOTOR-PLAN.md"
A1 = ("s_02", "s_03", "s_05", "s_06", "s_07", "s_08", "d_07", "d_09")
PRIMARY = "Input threshold 150 ms"
MODES = ("dynamic", "feedback", "stance")


def kernels(channel):
    """Impulse responses in DNa02 units. Keep the original DNa01 relative strength."""
    if channel not in ("DNa01", "DNa02"):
        raise ValueError("Unknown descending cell type.")
    graph = cord.load()
    result = {}
    impulse = np.eye(3)[cord.TYPES.index(channel)]
    for name, recurrent in (("full", True), ("cut", False)):
        model = cord.Cord(graph, recurrent=recurrent)
        h = np.array([model.integrate(impulse * (j == 0), transfer.DT) for j in range(160)])
        if not np.isclose(h.sum(), model.gains[cord.TYPES.index(channel)] / model.scale, atol=1e-10, rtol=0):
            raise ValueError("Incomplete impulse response.")
        result[name] = h
    result["cut"] *= result["full"].sum()/result["cut"].sum()
    return result


def predictions(rate, bank, bilateral=False):
    if rate.ndim != 1 or len(rate) <= 50 or not np.isfinite(rate).all():
        raise ValueError("Expected more than 500 ms of finite signed activity.")
    h = bank["full"]
    gain = h.sum()
    x = transfer.adapted(rate[None, :])
    softened = unseen.shrink(x)
    z = lfilter(h, [1.], x, axis=1)
    def delayed(values, steps):
        return transfer.delay(25*np.tanh(values/25), steps)[0, 50:]
    primary = delayed(lfilter(h, [1.], softened, axis=1), 15)
    # A first-order low-pass with the same signed first moment as DNa02.
    # DNa01 has a negative signed moment, so this control only applies to DNa02.
    result = {
        "zero": np.zeros_like(primary),
        "Static 160 ms": delayed(softened*gain, 16),
        "Old VNC 120 ms": delayed(unseen.shrink(z), 12),
        "Aligned VNC 150 ms": delayed(unseen.shrink(z), 15),
        PRIMARY: primary,
        "No recurrence": delayed(lfilter(bank["cut"], [1.], softened, axis=1), 15),
        "Shifted": np.roll(primary, len(primary)//2),
    }
    if np.isclose(gain, 1.):
        moment = np.arange(len(h)) @ h / gain
        decay = moment / (1 + moment)
        low = lfilter([1-decay], [1., -decay], x, axis=1)
        result["Static 130 ms"] = delayed(softened, 13)
        result["Smoothed static 150 ms"] = delayed(unseen.shrink(low), 15)
        result["Old VNC without recurrence"] = delayed(unseen.shrink(lfilter(bank["cut"], [1.], x, axis=1)), 12)
    else:
        result["Unit static 160 ms"] = delayed(softened, 16)
    # Post hoc controls. A single ipsilateral channel cannot confirm activity
    # on the opposite side. Preserve both directions when both were recorded.
    for method, key in ((PRIMARY, "Exploratory VNC"), ("Static 160 ms", "Exploratory static")):
        result[key] = result[method].copy() if bilateral else np.maximum(0., result[method])
    return result


def paired_delta(values, *, seed=42):
    delta = np.asarray(values, dtype=float)
    if delta.ndim != 1 or not len(delta) or not np.isfinite(delta).all():
        raise ValueError("Expected finite paired results.")
    boot = np.random.default_rng(seed).choice(delta, size=(5000, len(delta))).mean(axis=1)
    return dict(change=float(delta.mean()), interval=np.percentile(boot, [2.5, 97.5]).tolist(),
                wins=int((delta < 0).sum()), n=len(delta))


def scores(rows):
    summary = unseen.aggregate(rows)
    reference = {r["source"]: r for r in rows if r["predictor"] == "Static 160 ms"}
    for name, group in summary.items():
        for metric in ("rmse", "mae"):
            field = metric + "_deg_s"
            group[metric+"_vs_static"] = paired_delta([r[field]-reference[r["source"]][field]
                                                       for r in rows if r["predictor"] == name])
    return summary


def timing(folder, cohort):
    if cohort not in ("a1", "a2", "collie"):
        raise ValueError("Choose a1, a2 or collie.")
    bank = kernels("DNa01" if cohort == "a1" else "DNa02")
    groups = {}
    if cohort == "collie":
        rows = unseen.development_rows(folder, bank, forecast=predictions)
        files = []
    else:
        ids = ["a1_"+n for n in A1] if cohort == "a1" else ["a2_s_"+n for n in unseen.IDS]
        rows, files = unseen.electrode_rows(folder, bank, ids, forecast=predictions,
                                           bilateral_forecast=lambda r, b: predictions(r, b, bilateral=True))
        if cohort == "a1":
            for key, mark in (("single", "a1_s_"), ("bilateral", "a1_d_")):
                groups[key] = scores([r for r in rows if mark in r["source"]])
    return dict(protocol_sha256=steering.digest(PLAN), cohort=cohort, primary=PRIMARY,
                graph_sha256=cord.SHA, recordings=files, rows=rows, averages=scores(rows),
                subgroups=groups, kernels={k: h.tolist() for k, h in bank.items()},
                signed_moment_ms=float(np.arange(160) @ bank["full"] * 10 / bank["full"].sum()))


def timing_report(result):
    lines = [f'# Timing study · {result["cohort"]}', '',
             'Offline decoding, equal weight per animal. Errors and paired changes are in °/s. '
             'Negative changes favor the listed method. Intervals in JSON resample whole flies.',
             'The primary rule thresholds neural changes before propagation. The old and aligned rules '
             'apply the same threshold after the cord. No measured leg signal enters this comparison.', '',
             'Exploratory rows were added after viewing scores. They suppress opposite-side commands for '
             'unilateral recordings only. The static comparator uses the same steady gain as the cord.', '']
    for title, stats in (("All flies", result["averages"]), *result["subgroups"].items()):
        lines.extend([f"## {title}", "", "| Method | RMSE | MAE | RMSE vs static | MAE vs static | Beat zero on both |",
                      "| --- | ---: | ---: | ---: | ---: | ---: |"])
        for k, s in stats.items():
            lines.append(f'| {k} | {s["rmse"]:.4f} | {s["mae"]:.4f} | {s["rmse_vs_static"]["change"]:+.4f} | '
                         f'{s["mae_vs_static"]["change"]:+.4f} | {s["both_wins"]}/{s["flies"]} |')
        lines.append("")
    return "\n".join(lines)


def walk_row(root, mode, seed):
    from digitalfly.data.presets import load_config
    job = json.loads((root / f"runs/toolkit/stride-{mode}-{seed}.json").read_text())
    expected = load_config("steering-"+mode).model_dump()
    expected["seed"] = seed
    directory = (root / job["run"]["path"]).resolve()
    if (directory.parent != (root / "runs/compare").resolve() or job["config"] != expected
            or job["command"] != "jump" or job["jump_seed"] != 11 or job["duration_s"] != 10
            or job["every_s"] != 2 or job["distance_mm"] != 10 or job["max_bearing_deg"] != 120):
        raise ValueError("Expected the fixed ten-second walking protocol.")
    meta = json.loads((directory / "metadata.json").read_text())
    if (meta["initial_config"] != expected or meta["run_id"] != job["run"]["run_id"]
            or meta["neural"]["dynamic_vnc"]["graph_sha256"] != cord.SHA or meta["error"]):
        raise ValueError("Walking configuration or graph mismatch.")
    path = directory / "telemetry.csv"
    with path.open() as stream:
        data = np.array([[float(r[k]) for k in ("time_s", "target_distance_mm", "target_bearing_deg", "speed_mm_s")]
                         for r in csv.DictReader(stream)])
    if (data.shape != (1001, 4) or not np.isfinite(data).all()
            or not np.allclose(data[:, 0], np.arange(1001)*.01) or np.min(data[:, 1]) < 0):
        raise ValueError("Invalid walking samples.")
    return dict(mode=mode, seed=seed, run=directory.name, distance=float(data[:, 1].mean()),
                bearing=float(abs(data[:, 2]).mean()), speed=float(data[:, 3].mean()),
                telemetry_sha256=steering.digest(path))


def walks(root):
    rows = [walk_row(root, mode, seed) for seed in range(5, 13) for mode in MODES]
    averages = {m: {} for m in MODES}
    for field in ("distance", "bearing", "speed"):
        data = np.array([r[field] for r in rows]).reshape(-1, len(MODES))
        for i, name in enumerate(MODES):
            averages[name][field] = float(data[:, i].mean())
            for j in (0, 1):
                averages[name][field+"_vs_"+MODES[j]] = paired_delta(data[:, i]-data[:, j])
    return dict(protocol_sha256=steering.digest(PLAN), rows=rows, cohort="walks", averages=averages)


def walk_report(result):
    lines = ["# Matched FlyGym walks", "",
             "Ten seconds per seed, jump seed 11. Means include the initial sample. Lower distance is better. "
             "Targets move relative to the current pose. These are simulated walks.", "",
             "| Mode | Distance (mm) | Absolute bearing (°) | Speed (mm/s) | Distance change vs old feedback | Wins |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for mode, s in result["averages"].items():
        d = s["distance_vs_feedback"]
        lo, hi = d["interval"]
        lines.append(f'| {mode} | {s["distance"]:.3f} | {s["bearing"]:.3f} | {s["speed"]:.3f} | '
                     f'{d["change"]:+.3f} [{lo:+.3f}, {hi:+.3f}] | {d["wins"]}/{d["n"]} |')
    lines.extend(["", "Intervals resample eight matched seeds 5,000 times. See CSV for individual walks."])
    return "\n".join(lines)+"\n"
