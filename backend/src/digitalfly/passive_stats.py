"""Small-sample summaries for paired leg sweeps, with each recording counted once."""
from __future__ import annotations

from itertools import combinations_with_replacement, permutations, product
from math import factorial, prod

import numpy as np

from . import passive_model as model
from .passive_steps import SHIFTS


def _resampling(gains):
    """Exact distribution of the ordinary recording bootstrap. Reselect the reference."""
    n = len(gains)
    if not 1 <= n <= 7:
        raise ValueError("Expected one to seven recording differences.")
    values = []
    for sample in combinations_with_replacement(range(n), n):
        counts = np.bincount(sample, minlength=n)
        mass = factorial(n) // prod(factorial(int(x)) for x in counts)
        values.append((float((counts @ gains).min() / n), mass))
    margin, weight = zip(*sorted(values))
    cdf = np.cumsum(weight) / n**n
    interval = [margin[np.searchsorted(cdf, q)] for q in (.025, .975)]
    # One-sided paired sign flips under symmetry of within-recording loss differences.
    # Every comparison must meet the cutoff, hence the largest individual tail.
    signs = np.asarray(list(product((-1., 1.), repeat=n)))
    tails = (signs @ gains >= gains.sum(axis=0) - 1.e-12).mean(axis=0)
    return {"interval": interval, "sign_tail": dict(zip(model.REFERENCES, tails.tolist())),
            "worst_tail": float(tails.max()), "patterns": len(signs)}


def _swap(rows):
    """Swap residuals among recordings at the same frame rate and exact step only."""
    counts = []
    groups = []
    for fps in sorted({r["fps"] for r in rows}):
        block = [r for r in rows if r["fps"] == fps]
        common = sorted(set.intersection(*(set(r["steps"]) for r in block)))
        if len(common) < 12:
            return {"available": False, "reason": "Fewer than 12 shared positions."}
        matrix = []
        for record in block:
            src = record["swap"]
            i = np.searchsorted(record["steps"], common)

            def term(v):
                return np.clip((v - src["center"]) / src["sd"], -4, 4) * src["coefficient"]
            residual = np.asarray(record["main"]["errors"]["matched"])[i]
            held = []
            for other in block:
                donor = other["swap"]
                j = np.searchsorted(other["steps"], common)
                delta = np.asarray(donor["innovation"])[j] * src["gain"]
                substitute = np.asarray(src["neighborhood"])[i] + delta
                error = residual + term(substitute) - term(np.asarray(src["previous"])[i])
                held.append(float(np.sqrt(np.mean(error**2))))
            matrix.append(held)
        n = len(block)
        losses = np.asarray(matrix)
        counts.append([float(losses[np.arange(n), order].sum()) for order in permutations(range(n))])
        groups.append({"fps": fps, "ids": [r["fly"] for r in block], "shared": common,
                       "rmse_matrix": matrix})
    values = np.array([sum(v) for v in product(*counts)]) / len(rows)
    total = len(values)
    at_least = int(np.sum(values <= values[0] + 1.e-12))
    return {"available": True, "groups": groups, "identity": float(values[0]),
            "median": float(np.median(values)), "assignments": total, "as_good": at_least,
            "fraction": at_least / total}


def evaluate(panel, fit):
    """Make all required predictions together, retaining errors for independent checking."""
    result = {"fly": panel["fly"], "timing": panel["timing"], "fps": round(panel["timing"]["fps"]),
              "steps": [r["step"] for r in panel["rows"]]}
    for clock in SHIFTS:
        predictions = model.predict(fit, panel, clock)
        observed = model.outcome(panel, clock)
        result[clock] = {"outcomes": observed.tolist(),
                         "errors": {k: (v - observed).tolist() for k, v in predictions.items()}}
    f = model.features(panel, "main")
    p = fit["ridge"]["matched"]
    result["swap"] = {"gain": f["scale"], "neighborhood": f["neighbor"].tolist(),
                      "previous": f["copy"].tolist(),
                      "innovation": ((f["copy"] - f["neighbor"]) / f["scale"]).tolist(),
                      "center": p["center"][-1], "sd": p["scale"][-1], "coefficient": p["coef"][-1]}
    return result


def _metrics(row, clock):
    steps = row["steps"]
    result = row[clock]
    if (not 18 <= len(steps) <= 22 or sorted(set(steps)) != steps or min(steps) < 0
            or max(steps) > 21 or steps[7] > 10 or steps[-8] < 11
            or len(result["outcomes"]) != len(steps) or not np.isfinite(result["outcomes"]).all()
            or set(result["errors"]) != set(model.METHODS)):
        raise ValueError("Invalid paired steps or methods.")
    e = np.asarray([result["errors"][k] for k in model.METHODS])
    if e.shape != (len(model.METHODS), len(steps)) or not np.isfinite(e).all():
        raise ValueError("Invalid voltage errors.")
    if not np.allclose(e[0], -np.asarray(result["outcomes"]), rtol=0., atol=1.e-12):
        raise ValueError("Baseline does not reproduce the recorded response.")
    return np.column_stack([np.sqrt(np.mean(e**2, axis=1)), np.mean(abs(e), axis=1)])


def _compare(matrix):
    means = {k: {"rmse": float(a), "mae": float(b)} for k, (a, b) in zip(model.METHODS, matrix.mean(0))}

    def best(keys, metric):
        return min(keys, key=lambda k: means[k][metric])
    rmse = best(model.REFERENCES, "rmse")
    mae = best(model.REFERENCES, "mae")
    return {"means": means, "best": rmse, "best_mae": mae,
            "gain": means[rmse]["rmse"] - means["matched"]["rmse"],
            "mae_gain": means[mae]["mae"] - means["matched"]["mae"]}


RULES = {
    "coverage": "At least six eligible recordings",
    "minimum": "At least 0.020 mV less RMSE than every unmatched reference",
    "interval": "Positive lower recording bootstrap bound",
    "tails": "All paired sign-flip tails at most 0.05",
    "absolute": "Lower MAE than every unmatched reference",
    "consistency": "At least 80% improve against the strongest pooled reference",
    "influence": "Improvement after each single-recording omission",
    "timing": "RMSE improvement under both clock shifts",
    "assignment": "No more than 5% of frame-rate-matched assignments as good",
    "simple": "Lower RMSE and MAE than copying or averaging the matched step",
    "onset": "Earlier response also improves both errors after seeing the onset",
}


def summarize(records, *, development=False):
    mode = "development" if development else "confirmation"
    rows = [r for r in records if "excluded" not in r]
    if len({r["fly"] for r in records}) != len(records) or len(records) != 7:
        raise ValueError("Expected all seven distinct planned recording receipts.")
    excluded = [{"fly": r["fly"], "reason": r["excluded"]} for r in records if "excluded" in r]
    if len(rows) < 6:
        return {"command": "leg-voltage", "phase": mode, "status": "inconclusive",
                "n": len(rows), "excluded": excluded, "pairs": sum(len(r["steps"]) for r in rows),
                "rules": {"coverage": False},
                "rows": [{"fly": r["fly"], "fps": r["fps"], "steps": len(r["steps"]),
                          **dict(zip(model.METHODS, _metrics(r, "main")[:, 0].tolist()))} for r in rows]}
    values = {k: np.asarray([_metrics(r, k) for r in rows]) for k in SHIFTS}
    main = values["main"]
    combined = _compare(main)
    means = combined["means"]
    paired = main[:, :len(model.REFERENCES), 0] - main[:, [model.METHODS.index("matched")], 0]
    uncertainty = _resampling(paired)
    margin = paired[:, model.REFERENCES.index(combined["best"])]
    omissions = [float(np.delete(paired, j, axis=0).mean(0).min()) for j in range(len(rows))]
    shifts = {k: _compare(v) for k, v in values.items() if k != "main"}
    swaps = _swap(rows)
    wins = int((margin > 0).sum())

    def beats(method, others):
        return all(means[method][key] < means[ref][key] for ref in others for key in ("rmse", "mae"))
    rules = {
        "coverage": len(rows) >= 6, "minimum": combined["gain"] >= .020,
        "interval": uncertainty["interval"][0] > 0., "tails": uncertainty["worst_tail"] <= .05,
        "absolute": combined["mae_gain"] > 0., "consistency": wins * 5 >= len(rows) * 4,
        "influence": min(omissions) > 0., "timing": all(r["gain"] > 0. for r in shifts.values()),
        "assignment": swaps["available"] and swaps["fraction"] <= .05,
        "simple": beats("matched", ("copy", "average")),
        "onset": beats("onset_repeat", ("onset", "onset_motion", "recent")),
    }
    detail = [{"fly": row["fly"], "fps": row["fps"], "steps": len(row["steps"]),
               "gain": float(margin[i]), "omitted": omissions[i],
               "scores": dict(zip(model.METHODS, main[i].tolist()))} for i, row in enumerate(rows)]
    table = [{"fly": row["fly"], "fps": row["fps"], "steps": row["steps"], "gain": row["gain"],
              "omitted": row["omitted"], **{k: v[0] for k, v in row["scores"].items()},
              "matched_mae": row["scores"]["matched"][1]} for row in detail]
    return {"command": "leg-voltage", "phase": mode, "rows": table,
            "status": "exploratory" if development else "pass" if all(rules.values()) else "fail",
            "n": len(rows), "pairs": sum(r["steps"] for r in detail), "excluded": excluded,
            **combined, **uncertainty, "wins": wins, "shifts": shifts, "swap": swaps, "rules": rules,
            "records": detail, "timing": {str(r["fly"]): r["timing"] for r in rows}}
