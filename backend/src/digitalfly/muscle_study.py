"""Prospectively locked animal-level comparison. See docs/MUSCLE-PLAN.md."""
import csv
import json

import numpy as np

from digitalfly import afferents, forecast_controls as controls, frame_study, phase, steering, synchronized
from digitalfly.muscle import DYNAMIC, STATIC, ZERO, forecast, kernels

PLAN = phase.PLAN.with_name("MUSCLE-PLAN.md")
LOCK = PLAN.with_name("MUSCLE-FORECASTS.json")
LINES = ("MAN", "R36G04", "R70H06", "R85A11", "SS28596", "SS29579",
         "SS40619", "SS42740", "SS42749", "SS45363", "SS49172")


def clock(path):
    with path.open() as f:
        reader = csv.reader(f)
        col = next(reader).index("Frame_times")
        a, b = float(next(reader)[col]), float(next(reader)[col])
    for hz in (20, 30):
        if abs(b-a-1/hz) <= .003:
            return hz
    raise ValueError("Unsupported camera interval.")


def read(path, line, hz, target=False):
    pair = (2, 4) if line == "R85A11" else (0, 1)
    return phase.table(path, line, target, pair=pair, hz=hz)


def neural_errors(contrast, forecasts, hz):
    # Fluorescence is a point observation, unlike integrated treadmill intervals.
    i = np.arange(2*hz, len(contrast)-int(np.ceil(.15*hz)))
    truth = np.interp(i+.15*hz, np.arange(len(contrast)), contrast)
    return np.stack([x[i]-truth for x in forecasts])


def freeze(folder):
    seen = {tuple(map(int, name.split("-")[1:3])) for prefix in ("PHASE", "AGREEMENT")
            for name in json.loads(PLAN.with_name(prefix+"-FORECASTS.json").read_text())["hashes"]}
    trials, clocks, banks, diagnostics = {}, {}, {}, {}
    for line in LINES:
        path = phase.path_for(folder, line)
        hz = clocks[line] = clock(path)
        if hz not in banks:
            banks[hz] = kernels(hz)
        parts = read(path, line, hz)
        identity = next(iter(parts))[1:3]
        if identity in seen:
            raise ValueError(f"Repeated animal in {line}.")
        seen.add(identity)
        errors = []
        for key, (pose, contrast) in parts.items():
            panel = controls.current()
            capture = panel.inputs.setdefault(phase.trial_name(key), {}) if panel is not None else None
            pred, states = forecast(pose, contrast, banks[hz], hz, capture=capture)
            trials[phase.trial_name(key)] = pred
            errors.append(neural_errors(contrast, states, hz))
        diagnostics[line] = {name: dict(rmse=float(np.mean(e**2)**.5), mae=float(abs(e).mean()))
                             for name, e in zip(("projected", "held"), np.hstack(errors))}
    meta = dict(plan=steering.digest(PLAN), cord=afferents.cord.SHA, afferents=afferents.SHA,
                clocks=clocks, neural=diagnostics, hashes=phase.hashes(trials))
    return trials, meta


def targets(folder, trials, meta):
    locked = json.loads(LOCK.read_text())
    if (meta != locked or phase.hashes(trials) != locked["hashes"]
            or steering.digest(PLAN) != locked["plan"]):
        raise ValueError("Forecast or protocol mismatch. Refusing to load yaw.")
    yaw = {}
    for line in LINES:
        data = read(phase.path_for(folder, line), line, meta["clocks"][line], True)
        yaw.update({phase.trial_name(key): v for key, v in data.items()})
    if yaw.keys() != trials.keys():
        raise ValueError("Trial mismatch.")
    return yaw


def collect(yaw, trials, clocks, offset):
    rows = []
    for line, hz in clocks.items():
        parts = []
        for key, v in yaw.items():
            if not key.startswith(line+"-"):
                continue
            i, y, quiet = phase.windows(v, offset, hz)
            if any(x.shape != v.shape for x in trials[key].values()):
                raise ValueError("Incomplete prediction.")
            if offset == 0 and (panel := controls.current()):
                from digitalfly import forecast_sensory
                forecast_sensory.score(panel, line, key, i, y, trials[key])
            parts.append((y, quiet, {k: x[i] for k, x in trials[key].items()}))
        y = np.concatenate([q[0] for q in parts])
        quiet = np.concatenate([q[1] for q in parts])
        predictions = {k: np.concatenate([q[2][k] for q in parts]) for k in parts[0][2]}
        p90 = float(np.quantile(abs(y), .9))
        for row in phase.measurements(line, y, predictions, quiet):
            x = predictions[row["predictor"]]
            large = abs(y) >= 30.
            row.update(p90=float(np.quantile(abs(x), .9)), measured_p90=p90,
                       large_windows=int(large.sum()), large_correct=int(((x*y > 0) & large).sum()),
                       correlation=float(np.corrcoef(x, y)[0, 1]) if x.std() and y.std() else None)
            rows.append(row)
    return rows


def comparison(rows):
    pairs = {name: frame_study.paired(rows, name, DYNAMIC) for name in (STATIC, ZERO)}
    return dict(pairs=pairs, lower_all=all(p["lower_both"] for p in pairs.values()))


def magnitude(metrics):
    ratios = {k: metrics[k]/metrics[o] if metrics[o] > 0 else None
              for k, o in (("magnitude", "measured"), ("p90", "measured_p90"))}
    return dict(ratios=ratios, passed=all(v is not None and .8 <= v <= 1.25 for v in ratios.values()))


def score(yaw, trials, meta):
    rows = collect(yaw, trials, meta["clocks"], 0)
    averages = phase.summarize(rows)
    for key, entry in averages.items():
        subset = [row for row in rows if row["predictor"] == key]
        for field in ("p90", "measured_p90"):
            entry[field] = float(np.mean([row[field] for row in subset]))
        entry["scale"] = magnitude(entry)
        entry["dynamic_minus"] = frame_study.paired(rows, key, DYNAMIC)
    return dict(cohort="muscle-test", primary=DYNAMIC, **comparison(rows), averages=averages, rows=rows,
                trials=len(trials), graph_sha256=meta["cord"], predictions_sha256=meta["hashes"],
                target_sha256={k: synchronized.fingerprint(v) for k, v in yaw.items()},
                clocks=meta["clocks"], neural=meta["neural"],
                omit={line: comparison([r for r in rows if r["source"] != line]) for line in LINES},
                sensitivity={str(s): comparison(collect(yaw, trials, meta["clocks"], s)) for s in (-1, 1)},
                protocol_sha256=meta["plan"], afferents_sha256=meta["afferents"],
                source="Chen et al. 2023, doi:10.7910/DVN/MR7CH8 v1.0 CC0. BANC v888 CC BY 4.0.",
                assumptions="Previously unused flies from the same study with preprocessed joints and ascending "
                            "fluorescence. Muscle and contact mechanics are estimates. No measured DNa02. "
                            "The shifted signal is a noncausal diagnostic.")


def replay(folder):
    trials, meta = freeze(folder)
    return score(targets(folder, trials, meta), trials, meta)


def markdown(result):
    a = result["averages"][DYNAMIC]
    size = a["scale"]
    header = phase.markdown(result).replace("# Sensory phase", "# Muscle and neural forecast")
    lines = [header, "## Magnitude and neural controls", "",
             f'Mean absolute speed was {a["magnitude"]:.3f} versus {a["measured"]:.3f} observed. '
             f'The 90th percentiles averaged {a["p90"]:.3f} versus {a["measured_p90"]:.3f} degrees/s. '
             'Both ratios must fall between 80% and 125%. Criterion '+("met." if size["passed"] else "missed."),
             "", "Future fluorescence contrast at 150 ms, equal-fly means in source dFF units.", "",
             "| Method | RMSE | MAE |", "| --- | ---: | ---: |"]
    for model in ("projected", "held"):
        rmse, mae = [np.mean([v[model][field] for v in result["neural"].values()]) for field in ("rmse", "mae")]
        lines.append(f"| {model} | {rmse:.4f} | {mae:.4f} |")
    return "\n".join(lines)+"\n"
