"""Recording-level inference for the prespecified 200 → 400 Hz comparison."""
from __future__ import annotations

from collections import Counter
from itertools import combinations_with_replacement
import math

import numpy as np

from . import vibration_archive as archive
from .vibration_spectrum import CONTROLS

RULES = ("coverage", "magnitude", "interval", "signs", "phase", "timing", "sensitivity")


def median_interval(x):
    """Exact percentile bootstrap. Each sorted draw represents its multinomial count."""
    n = len(x)
    if not 1 <= n <= 10:
        raise ValueError("The exact median distribution needs one to ten records.")
    counts = Counter()
    ordered = sorted(x)
    mult = [math.factorial(i) for i in range(n + 1)]
    for draw in combinations_with_replacement(range(n), n):
        a, b = draw[(n - 1) // 2], draw[n // 2]
        value = (ordered[a] + ordered[b]) / 2
        counts[value] += mult[n] // math.prod(mult[c] for c in Counter(draw).values())
    total = n**n
    if sum(counts.values()) != total:
        raise ArithmeticError("Bootstrap weights failed verification.")
    def percentile(tail):
        cumulative = 0
        for value, weight in sorted(counts.items()):
            cumulative += weight
            if cumulative * 40 >= total * tail:
                return float(value)
        raise ArithmeticError("Missing bootstrap tail.")

    return [percentile(1), percentile(39)]


def sign_probability(n, wins):
    return sum(math.comb(n, k) for k in range(wins, n + 1)) / 2**n


def _recheck(row):
    if "excluded" in row:
        return {"fly": row["fly"], "excluded": row["excluded"]}
    pairs = np.asarray(row["aligned_uv"], dtype=float)
    if pairs.shape not in ((2, 2), (3, 2)) or not np.isfinite(pairs).all():
        raise ValueError("Unexpected repeated phasors.")
    v = pairs[:, 0] + 1j * pairs[:, 1]
    expected = {
        "amplitude_uv": float(abs(v.mean())),
        "phase_lock": float(abs((v / np.maximum(abs(v), 1e-15)).mean())),
        "quiet_uv": float(np.quantile(row["quiet_samples_uv"], .95)),
        "neighbor_uv": float(np.quantile(row["neighbor_samples_uv"], .95)),
        "other_uv": float(np.quantile(row["other_samples_uv"], .95)),
        "direct_uv": 5 * row["monitor_harmonic"] * row["direct_gain"],
        "pickup_uv": 5 * row["monitor_harmonic"] * row["fundamental_gain"],
    }
    expected["margin_uv"] = expected["amplitude_uv"] - max(expected[k] for k in CONTROLS)
    if any(not math.isclose(row[k], value, abs_tol=1e-10, rel_tol=1e-10) for k, value in expected.items()):
        raise ValueError("Inconsistent vibration amplitudes or controls.")
    clean = {k: row[k] for k in ("fly", "amplitude_uv", *CONTROLS, "margin_uv", "phase_lock", "piece_lock",
                                 "min_projection_uv", "rank", "states", "distortion_percent", "direct_response_uv",
                                 "fundamental_uv")}
    clean.update(repeats=len(v), reference_uv=max(row[k] for k in CONTROLS),
                 limiting=max(CONTROLS, key=row.get), weakest_second_uv=min(row["seconds_uv"]))
    return clean


def summarize(records, development=False):
    ids = archive.EARLY if development else archive.RESERVED
    if tuple(r["fly"] for r in records) != ids:
        raise ValueError("Incorrect ordered vibration IDs.")
    rows = [_recheck(r) for r in records]
    used = [r for r in rows if "excluded" not in r]
    n = len(used)
    margins = [r["margin_uv"] for r in used]
    wins = sum(g > 0 for g in margins)
    phase = sum(r["phase_lock"] >= .9 and r["piece_lock"] >= .7 and r["rank"] == 1
                and r["min_projection_uv"] > 0 and r["margin_uv"] > 0 for r in used)
    timing = sum(r["weakest_second_uv"] > r["reference_uv"] and r["margin_uv"] > 0 for r in used)
    interval = median_interval(margins) if n else [None, None]
    median = float(np.median(margins)) if n else None
    lower = min(float(np.median(margins[:i] + margins[i + 1:])) for i in range(n)) if n > 1 else None
    prob = sign_probability(n, wins)
    rules = dict(coverage=n >= 8, magnitude=n > 0 and median >= 1.,
                 interval=n > 0 and interval[0] > 0, signs=prob <= .05,
                 phase=n > 0 and phase * 10 >= 7 * n, timing=n > 0 and timing * 5 >= 3 * n,
                 sensitivity=n > 1 and lower > 0)
    if development:
        status = "exploratory"
    elif not rules["coverage"]:
        status = "inconclusive"
    else:
        status = "passed" if all(rules.values()) else "failed"
    return {"command": "leg-vibration", "phase": "development" if development else "confirmation",
            "status": status, "n": n, "total": len(ids), "wins": wins, "phase_matches": phase,
            "timing_matches": timing, "median_uv": median, "interval_uv": interval, "sign_p": prob,
            "leave_one_out_min_uv": lower, "rules": {} if development else rules, "rows": rows}
