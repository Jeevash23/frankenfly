"""Predefined line-by-leg comparison with independent fly, identity and wiring checks."""
from __future__ import annotations

from collections import Counter
from itertools import permutations
from math import factorial

import numpy as np

from . import leg_motion as motion, leg_projection as graph

TOLERANCE = 1.e-12
MIN_FLIES = 3
BOOTSTRAPS = 10_000
SEED = 20261223


def unit(x):
    """Remove common offsets for line and leg. Zero interactions receive zero similarity."""
    a = np.asarray(x, dtype=float)
    if a.ndim < 2 or a.shape[-1] != 3 or not np.isfinite(a).all():
        raise ValueError("Expected finite right-leg profiles.")
    a = a - a.mean(-1, keepdims=True)
    a = a - a.mean(-2, keepdims=True)
    norm = np.sqrt((a**2).sum((-1, -2), keepdims=True))
    return np.divide(a, norm, out=np.zeros_like(a), where=norm > TOLERANCE)


def similarity(x, y):
    return np.sum(unit(x) * unit(y), axis=(-1, -2))


def probability(score, shuffled):
    return float((1 + np.count_nonzero(shuffled >= score - TOLERANCE)) / (len(shuffled) + 1))


def linear_reference(lines):
    """The differential DNa02 input of a Rayshubskiy yaw filter cancels under equal bilateral drive.

    A constant zero contrast is the analytic output for any causal linear kernel.
    No spikes were recorded here. There is no conversion from yaw to individual legs.
    """
    active = np.array([name == "DNa02" for name in lines], dtype=float)
    left, right = active, active.copy()
    return np.repeat((right - left)[:, None], 3, axis=1)


def grouped_prior(lines):
    """Simple grooming versus other prior. Only aDN1 specifies a foreleg preference."""
    return np.array([[1., 0., 0.] if line == "aDN1" else [1 / 3] * 3 for line in lines])


def _interval(by_line, prediction):
    rng = np.random.default_rng(SEED)
    sampled = []
    for records in by_line:
        n = len(records)
        indices = rng.integers(n, size=(BOOTSTRAPS, n))
        sampled.append(np.asarray(records)[indices].mean(axis=1))
    values = similarity(np.stack(sampled, axis=1), prediction)
    return np.quantile(values, [.025, .975]).tolist()


def _fetch_bank(bank, lines):
    n = bank["draws"]
    nrows = 2 + len(graph.FAMILIES) * n
    raw = np.asarray(bank["prediction"], dtype=float)
    if (n < 1 or tuple(bank["families"]) != graph.FAMILIES or tuple(bank["lines"]) != graph.LINES
            or tuple(bank["methods"]) != ("signed", "unsigned") or tuple(bank["pools"]) != graph.POOLS
            or raw.shape != (nrows, 2, len(graph.LINES), 3) or len(bank["digests"]) != nrows
            or not np.allclose(raw.sum(axis=-1), 1.) or (raw < 0).any()):
        raise ValueError("Missing or inconsistent wiring controls.")
    return raw[:, :, [graph.LINES.index(line) for line in lines], :]


def _top(row):
    # A flat pool distribution does not select a leg.
    winners = np.flatnonzero(np.max(row) - row <= TOLERANCE)
    return graph.POOLS[winners[0]] if len(winners) == 1 else "tie"


def _controls(target, predicted, draws):
    scores = similarity(predicted, target)
    observed = float(scores[0])
    rows = {}
    for i, name in enumerate(graph.FAMILIES):
        start = 2 + i * draws
        values = scores[start:start + draws]
        rows[name] = dict(draws=len(values), rank_p=probability(observed, values),
                          median=float(np.median(values)),
                          interval=np.quantile(values, [.025, .975]).tolist(),
                          ties=int((np.abs(values - observed) <= TOLERANCE).sum()))
    # Enumerate, including the identity assignment. No pseudocount for an exact test.
    q = len(target)
    permuted = predicted[0][np.array(list(permutations(range(q))))]
    exact = np.count_nonzero(similarity(permuted, target) >= observed - TOLERANCE)
    return {"similarity": observed, "direct": float(scores[1]), "controls": rows,
            "max_rank_p": max(v["rank_p"] for v in rows.values()),
            "assignments": factorial(q), "assignment_p": float(exact / factorial(q)),
            "matches": sum(_top(a) == _top(b) and _top(a) != 'tie' for a, b in zip(predicted[0], target))}


def summarize(records, bank, *, development=False):
    """Scores use one vote per line. Rows without any valid session are excluded explicitly."""
    counts = Counter()
    profiles = {line: [] for line in graph.LINES}
    hashes, file_ids = set(), set()
    for row in records:
        if row["file_id"] in file_ids or row["line"] not in profiles:
            raise ValueError("Duplicate archive or unsupported driver.")
        file_ids.add(row["file_id"])
        sessions = row["sessions"]
        if not sessions:
            continue
        for session in sessions.values():
            if session["trace_sha256"] in hashes:
                raise ValueError("A tracked session appears more than once.")
            hashes.add(session["trace_sha256"])
            counts[row["line"]] += session["used"]
        profiles[row["line"]].append(motion.fly_profiles(sessions.values()))

    lines = tuple(k for k in graph.LINES if profiles[k] or not development)
    result = {"command": "leg-response", "phase": "development" if development else "confirmation",
              "counts": {k: {"flies": len(profiles[k]), "pulses": counts[k]} for k in lines},
              "sessions": sum(len(r["sessions"]) for r in records),
              "dropped_pulses": {str(r["file_id"]) + "/" + name: s["dropped"] for r in records
                                 for name, s in r["sessions"].items() if s.get("dropped")},
              "discarded": {str(r["file_id"]): r["exclusions"] for r in records if r["exclusions"]}}
    if len(lines) < 2 or (not development and any(len(profiles[k]) < MIN_FLIES for k in lines)):
        return dict(result, status="inconclusive", rows=[])

    estimates = _fetch_bank(bank, lines)
    by_line = [[fly["change"] for fly in profiles[k]] for k in lines]
    means = {name: np.stack([np.mean([f[name] for f in profiles[k]], axis=0) for k in lines])
             for name in ("change", "past", "trend", "camera")}
    target = means["change"]
    signed, unsigned = estimates[0]
    checks = {name: _controls(target, estimates[:, i], bank["draws"])
              for i, name in enumerate(bank["methods"])}
    controls = {"past": means["past"], "trend": means["trend"], "grooming": grouped_prior(lines),
                "bilateral_linear": linear_reference(lines)}
    benchmarks = {key: float(similarity(target, value)) for key, value in controls.items()}
    interval = _interval(by_line, signed)
    actual = checks["signed"]
    score = actual["similarity"]
    gates = {"positive_interval": interval[0] > 0, "identity": actual["assignment_p"] <= .05,
             "wiring": actual["max_rank_p"] <= .05, "direct": score > actual["direct"] + TOLERANCE,
             "unsigned": score > checks["unsigned"]["similarity"] + TOLERANCE,
             "other_baselines": score > max(benchmarks.values()) + TOLERANCE}
    rows = []
    for i, line in enumerate(lines):
        keep = np.arange(len(lines)) != i
        row = {"line": line, **result["counts"][line],
               "observed_top": _top(target[i]),
               "predicted_top": _top(signed[i]),
               "similarity_without": float(similarity(signed[keep], target[keep])) if len(lines) > 2 else None}
        for name, arr in (("signed", signed), ("unsigned", unsigned), ("direct", estimates[1, 0]),
                          ("change", target), *controls.items(), ("camera", means["camera"])):
            row.update({f"{name}_{leg}": float(arr[i, j]) for j, leg in enumerate(graph.POOLS)})
        rows.append(row)
    status = "exploratory" if development else "pass" if all(gates.values()) else "fail"
    return dict(result, rows=rows, status=status, scores=checks, baselines=benchmarks,
                interval=interval, signed_camera=float(similarity(signed, means["camera"])),
                rules={} if development else gates, bootstrap_draws=BOOTSTRAPS, seed=SEED)
