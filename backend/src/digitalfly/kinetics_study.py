"""Retrospective signed path, time-step and shuffled-sign checks of the two contact replays."""
from collections import defaultdict

import numpy as np
from scipy.signal import lfilter

from digitalfly import foothold, foothold_study, motor_paths as paths, steering, synchronized
from digitalfly.foothold import DYNAMIC, STATIC, ZERO
from digitalfly.neural import cord
from digitalfly.stride_phase import estimate

PLAN = foothold_study.PLAN.with_name("KINETICS-PLAN.md")
DIRECT = "Direct"
TWO = "Two terms"
EXACT = "Continuous"
LATE_STATIC = "Static delayed"
LATE = "Dynamic delayed"
METHODS = (ZERO, STATIC, DYNAMIC, DIRECT, TWO, EXACT, LATE_STATIC, LATE)
STUDIES = ("Chen", "Aymanns")


def trial(sta, dyn, indices, y, mixed, bank, exact):
    """Filter the whole trial before indexing. Reset all states at each boundary."""
    if (sta.ndim != 1 or dyn.shape != sta.shape or not len(indices) or indices.shape != y.shape
            or indices.min() < 1 or indices.max() >= len(sta)
            or not np.isfinite(sta).all() or not np.isfinite(dyn).all() or not np.isfinite(y).all()):
        raise ValueError("Mismatched angle series or cutoff indices.")
    # Reusing the signed path responses avoids rerunning 199 complete graphs for each recording.
    bases = np.column_stack([lfilter(h, [1.], sta) for h in bank.T])
    reconstructed = bases @ mixed[0]
    discrepancy = float(np.max(abs(reconstructed-dyn)))
    if discrepancy > 1.e-8:
        raise ValueError("Path response changed a locked forecast.")
    direct = bases[indices, 0]
    x = np.column_stack([np.zeros(len(indices)), sta[indices], dyn[indices], direct,
                         1.6*direct-.6*bases[indices, 1], lfilter(exact, [1.], sta)[indices],
                         sta[indices-1], dyn[indices-1]])
    residual = x-y[:, None]
    totals = np.column_stack([(residual**2).sum(0), abs(residual).sum(0), ((x-dyn[indices, None])**2).sum(0)])
    null = np.zeros((len(mixed)-1, 2))
    for start in range(0, len(indices), 4096):
        subset = slice(start, start+4096)
        delta = bases[indices[subset]] @ mixed[1:].T-y[subset, None]
        null[:, 0] += np.sum(delta**2, axis=0)
        null[:, 1] += np.sum(abs(delta), axis=0)
    return totals, null, discrepancy


def unit_scores(pieces):
    count = sum(n for n, *_ in pieces)
    values = sum(p[1] for p in pieces)/count
    values[:, [0, 2]] = np.sqrt(values[:, [0, 2]])
    null = sum(p[2] for p in pieces)/count
    null[:, 0] = np.sqrt(null[:, 0])
    return values, null, count


def augmented(mixed):
    """Post hoc controls. Preserve each direct coefficient, then hold it fixed at the original value."""
    simple = np.zeros_like(mixed[1:])
    simple[:, 0] = mixed[1:, 0]
    simple[:, 1] = 1.-simple[:, 0]
    fixed = mixed[1:].copy()
    fixed[:, 0] = mixed[0, 0]
    fixed[:, 1] = 1.-fixed[:, 0]-fixed[:, 2:].sum(1)
    return np.vstack((mixed, simple, fixed))


def balance(null, simple, fixed):
    """Describe variation across modeled perturbations. There are no additional animal observations."""
    stats = {}
    for i, field in enumerate(("rmse", "mae")):
        q, s, f = null[:, i], simple[:, i], fixed[:, i]
        stats[field] = dict(original_sd=float(q.std()), fixed_sd=float(f.std()),
                            simple_mean_distance=float(abs(s-q).mean()),
                            simple_r=float(np.corrcoef(q, s)[0, 1]) if q.std() and s.std() else None)
    return dict(metrics=stats, simple=simple.tolist(), fixed=fixed.tolist(),
                note="Post hoc. Collapse the shuffled prediction to the direct term and its complement, "
                     "or fix the direct term and compensate at the one-relay term, preserving the longer paths.")


def summarize(label, yaw, series, info, mixed, responses):
    if yaw.keys() != series.keys() or yaw.keys() != info.keys() or not yaw:
        raise ValueError("Incomplete contact trials.")
    expanded = augmented(mixed)
    grouped = defaultdict(list)
    for k, trace in yaw.items():
        hz = info[k]["hz"]
        ix, y, _, _ = foothold_study.windows(trace, hz)
        bank, exact, _ = responses[hz]
        stats = trial(series[k][STATIC], series[k][DYNAMIC], ix, y, expanded, bank, exact)
        grouped[info[k]["fly"]].append((len(ix), *stats))
    rows, scores, draws = [], [], []
    for fly, pieces in grouped.items():
        values, null, windows = unit_scores(pieces)
        scores.append(values)
        draws.append(null)
        for method, (rmse, mae, rms) in zip(METHODS, values):
            rows.append(dict(study=label, source=fly, predictor=method, samples=windows,
                             rmse_deg_s=float(rmse), mae_deg_s=float(mae), rms_from_original=float(rms)))
    stack = np.array(scores)
    null, simple, fixed = np.split(np.mean(draws, axis=0), 3)
    means = stack.mean(0)
    averages = {name: dict(rmse=float(r), mae=float(a), rms_from_original=float(v))
                for name, (r, a, v) in zip(METHODS, means)}
    better = null < means[METHODS.index(DYNAMIC), :2]
    shuffles = dict(rmse_lower=int(better[:, 0].sum()), mae_lower=int(better[:, 1].sum()),
                    both_lower=int(better.all(1).sum()), draws=len(null), errors=null.tolist(),
                    quantiles=np.quantile(null, [.025, .5, .975], axis=0).tolist())
    def effect(method, reference):
        delta = stack[:, METHODS.index(method), :2]-stack[:, METHODS.index(reference), :2]
        return dict(rmse=estimate(delta[:, 0]), mae=estimate(delta[:, 1]), both_lower=int((delta < 0.).all(1).sum()))
    contrasts = {key: {ref: effect(key, ref) for ref in (DYNAMIC, STATIC, ZERO) if ref != key}
                 for key in (DYNAMIC, EXACT, TWO, DIRECT, LATE)}
    contrasts[LATE][LATE_STATIC] = effect(LATE, LATE_STATIC)
    return rows, dict(subjects=len(grouped), averages=averages, shuffles=shuffles, contrasts=contrasts,
                      balance=balance(null, simple, fixed),
                      reconstruction_max=max(piece[-1] for batch in grouped.values() for piece in batch),
                      samples=sum(r["samples"] for r in rows if r["predictor"] == DYNAMIC))


def score(cohorts, graph):
    if set(cohorts) != set(STUDIES):
        raise ValueError("Need both contact cohorts.")
    mixed, details = paths.coefficients(graph)
    rates = {u["hz"] for _, _, info in cohorts.values() for u in info.values()}
    responses = {hz: paths.kernels(graph, mixed, hz) for hz in sorted(rates)}
    rows, groups, averages, targets = [], {}, {}, {}
    for label, (yaw, series, info) in cohorts.items():
        targets[label] = {k: synchronized.fingerprint(a) for k, a in yaw.items()}
        part, group = summarize(label, yaw, series, info, mixed, responses)
        rows += part
        groups[label] = group
        averages.update({label+" "+name: stats for name, stats in group["averages"].items()})
    return dict(cohort="kinetics-test", primary=DYNAMIC, rows=rows, averages=averages, groups=groups,
                unit="fly within study", graph_sha256=cord.SHA, protocol_sha256=steering.digest(PLAN),
                contact_locks={name: steering.digest(foothold_study.lock_path(bool(i))) for i, name in enumerate(STUDIES)},
                target_sha256=targets, paths=details, kernels={str(k): response[2] for k, response in responses.items()},
                source="Chen et al. doi:10.7910/DVN/MR7CH8 and Aymanns et al. doi:10.7910/DVN/QQMNQK, "
                       "CC0. BANC v888, doi:10.7910/DVN/7WTH1N, CC BY 4.0.",
                assumptions="Retrospective check of the linear contact simulation. The two terms use signed "
                            "gains rounded from this graph. Transmitter permutations are descriptive. "
                            "The two studies reuse the previously scored flies and are kept separate.")


def replay(folder):
    cohorts = {}
    for i, label in enumerate(STUDIES):
        series, meta = foothold_study.freeze(folder, bool(i))
        yaw = foothold_study.targets(folder, series, meta, bool(i))
        cohorts[label] = yaw, series, meta["trials"]
    return score(cohorts, cord.load())


def markdown(result):
    lines = ["# Signed paths and numerical timing at 150 ms", "", result["source"], "", result["assumptions"], "",
             "All values below are per-fly means in °/s. The final column gives RMS distance to the locked prediction.",
             "", "| Study | Method | RMSE | MAE | Distance |", "| --- | --- | ---: | ---: | ---: |"]
    for label, group in result["groups"].items():
        for name, q in group["averages"].items():
            lines.append(f'| {label} | {name} | {q["rmse"]:.5f} | {q["mae"]:.5f} | {q["rms_from_original"]:.5f} |')
    lines += ["", "## Permuting signs across relay sources", "",
              "Counts below give permutations with lower errors than the original. No significance claim.", "",
              "| Study | Draws | Lower RMSE | Lower MAE | Lower both |", "| --- | ---: | ---: | ---: | ---: |"]
    for label, group in result["groups"].items():
        s = group["shuffles"]
        lines.append(f'| {label} | {s["draws"]} | {s["rmse_lower"]} | {s["mae_lower"]} | {s["both_lower"]} |')
    return "\n".join(lines+["", "The JSON has path gains, integration checks, all draws and paired differences.", ""])
