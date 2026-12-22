"""Locked comparison of a BANC prediction and a signed target profile in a second reconstruction."""
from __future__ import annotations

import numpy as np

from .relay_model import DRAWS, FAMILIES, LEGS, PILOT_DRAWS, REFERENCES, SEED

CHECKS = ("coverage", "references", "shuffles", "margin", "breadth", "influence", "glutamate")
KNOWN = ("DNa01", "DNa02", "DNg13", "DNp09")
LABELS = {
    "measured": "Signed relay estimate", "own": "No relay contrast", "unsigned": "Unsigned relay share",
    "direct": "Direct contacts", "average": "Other types’ mean", "composition": "Direct and unsigned fit",
    "binary": "Unweighted edges", "counts": "Contact counts", "segment_mean": "Segment mean",
    "lineage_mean": "Lineage mean", "fine_mean": "Lineage and degree mean", "raw": "No shrinkage",
    "weights": "Weights", "degree": "Directed degrees", "target": "Descending targets", "sign": "Signs",
    "segment": "Segment and sign", "local_sign": "Local signs", "identity": "Type labels",
    "lineage": "Lineage and degree",
}
TIE = 1.e-12


def _loss(prediction, truth):
    """Last three dimensions are type, one or two predictions and six relative motor pools."""
    d = prediction - truth
    axes = (-3, -2, -1)
    return np.stack((np.sqrt(np.mean(d*d, axis=axes)), np.mean(abs(d), axis=axes)), axis=-1)


def _holm(values):
    adjusted, previous = {}, 0.
    for i, name in enumerate(sorted(values, key=values.get)):
        previous = min(1., max(previous, (len(values) - i) * values[name]))
        adjusted[name] = previous
    return adjusted


def _randomized(bank, y, error):
    families = {}
    for name in FAMILIES:
        loss = _loss(bank[name], y)
        wins = (loss <= error + TIE).sum(0)
        p = (1 + wins) / (len(loss) + 1)
        families[name] = {"label": LABELS[name], "mean": loss.mean(0).tolist(), "best": loss.min(0).tolist(),
                          "wins": wins.tolist(), "p": p.tolist(), "joint": float(p.max())}
    corrected = _holm({k: v["joint"] for k, v in families.items()})
    for k, value in corrected.items():
        families[k]["holm"] = value
    return families


def _check_arrays(bank, target, names, draws, mirror):
    n = len(names)
    shape = (n, 2 if mirror else 1, 6)
    methods = {"measured", "raw", "no_glutamate", *REFERENCES}
    if (len(set(names)) != n or n != 71 or not set(KNOWN) <= set(names)
            or set(bank) != {*methods, *FAMILIES, "names", "scale", "source_support"}
            or set(target) != {"profile", "restricted_profile", "support"}
            or tuple(bank["names"]) != tuple(names)):
        raise ValueError("Wrong relay map keys, panel identity or order.")
    for a in (target["support"], bank["source_support"]):
        if a.shape != (n, 2) or a.dtype.kind not in "iu" or np.any(a < 0):
            raise ValueError("Missing relay coverage.")
    if np.min(bank["source_support"]) < 10 or (mirror and not np.array_equal(bank["source_support"], target["support"])):
        raise ValueError("Unverified development coverage.")
    if (bank["scale"].shape != () or not 0 < float(bank["scale"]) <= 1 or np.any(bank["own"] != 0)
            or (mirror and not np.array_equal(bank["raw"], target["profile"][:, ::-1]))):
        raise ValueError("Incorrect calibration, mirror or own-pathway control.")
    if not mirror and not np.allclose(bank["measured"], bank["scale"] * bank["raw"], rtol=0, atol=TIE):
        raise ValueError("Inconsistent bilateral relay prediction.")
    for values, keys in ((bank, methods | set(FAMILIES)), (target, ("profile", "restricted_profile"))):
        for key in keys:
            a = values[key]
            expected = (draws, *shape) if key in FAMILIES else shape
            if (a.shape != expected or not np.isfinite(a).all() or np.max(abs(a.sum(-1))) > 1.e-9
                    or (key in ("profile", "restricted_profile", "raw") and np.max(abs(a)) > .5 + TIE)):
                raise ValueError(f"Invalid or incomplete relay map for {key}.")


def _robust(x, y, names):
    mask = ~np.isin(names, KNOWN)
    reduced = _loss(0, y[mask]) - _loss(x[mask], y[mask])
    worst = []
    for i, exponent in enumerate((2, 1)):
        improvements = (abs(y)**exponent - abs(x - y)**exponent).mean(axis=(1, 2))
        subset = np.argsort(improvements, kind="stable")[:-10]
        worst.append(float((_loss(0, y[subset]) - _loss(x[subset], y[subset]))[i]))
    return {"without_four": reduced.tolist(), "drop_ten": worst}


def compare(bank, target, names, *, mirror=False):
    draws = PILOT_DRAWS if mirror else DRAWS
    _check_arrays(bank, target, names, draws, mirror)
    x, y = bank["measured"], target["profile"]
    support = target["support"]
    supported = int(np.sum(support.min(axis=1) >= 5))
    loss = {k: _loss(bank[k], y) for k in ("measured", *REFERENCES, "raw")}
    error = loss["measured"]
    best = [min(REFERENCES, key=lambda k: loss[k][j]) for j in range(2)]
    gain = np.array([loss[k][j] - error[j] for j, k in enumerate(best)])
    families = _randomized(bank, y, error)
    robust = _robust(x, y, names)
    reduced = target["restricted_profile"]
    sensitivity = {"measured": _loss(bank["no_glutamate"], reduced).tolist(), "own": _loss(0, reduced).tolist()}
    rows = []
    for j, name in enumerate(names):
        own = _loss(0, y[j:j+1])
        measured = _loss(x[j:j+1], y[j:j+1])
        rows.append({"name": str(name), "rmse": float(measured[0]), "mae": float(measured[1]),
                     "own_rmse": float(own[0]), "own_mae": float(own[1]),
                     "both": bool(np.all(measured < own - TIE)),
                     "source_relays": bank["source_support"][j].tolist(), "target_relays": support[j].tolist(),
                     "prediction": x[j].tolist(), "profile": y[j].tolist()})
    both = sum(row["both"] for row in rows)
    # A 39-draw screen cannot resolve 0.05/8. The full family-wise decision is only made at transfer.
    checks = {"coverage": supported >= 60, "references": bool(np.min(gain) > TIE),
              "shuffles": all(f["joint" if mirror else "holm"] <= .05 for f in families.values()),
              "margin": bool(np.all(error < .90 * loss["own"] - TIE)),
              "breadth": both > len(names) / 2, "influence": min(robust["without_four"] + robust["drop_ten"]) > TIE,
              "glutamate": all(a < b - TIE for a, b in zip(sensitivity["measured"], sensitivity["own"], strict=True))}
    return {"command": "relay-map", "status": "exploratory" if mirror else "passed" if all(checks.values()) else "failed",
            "phase": "development" if mirror else "confirmation", "n": len(names), "supported": supported,
            "legs": list(LEGS), "draws": draws, "seed": SEED, "checks": checks, "both": both, "best": best,
            "gain": gain.tolist(), "joint": float(gain.min()), "scale": float(bank["scale"]),
            "methods": {k: {"label": LABELS[k], "rmse": float(e[0]), "mae": float(e[1])} for k, e in loss.items()},
            "families": families, "robust": robust, "no_glutamate": sensitivity, "rows": rows}


def csv_rows(report):
    """One leg per line. In the mirror panel, left predicts right first, then right predicts left."""
    labels = ["L to R", "R to L"] if report["phase"] == "development" else ["BANC to MaleCNS"]
    out = []
    for row in report["rows"]:
        for direction, x, y in zip(labels, row["prediction"], row["profile"], strict=True):
            for leg, a, b in zip(LEGS, x, y, strict=True):
                out.append({"type": row["name"], "comparison": direction, "leg": leg, "prediction": a,
                            "profile": b, "difference": a - b, "absolute": abs(a - b), "squared": (a - b)**2})
    return out


def markdown(report):
    early = report["phase"] == "development"
    best = [LABELS[k] for k in report["best"]]
    rules = sum(report["checks"].values())
    lines = [
        "# Do signed relay patterns repeat across the six leg nerves?", "",
        "BANC, left and right sides of one reconstruction. Development only." if early
        else "BANC to MaleCNS. One female and one male reconstruction with related annotations.",
        "", f"**{report['status'].capitalize()}** · {rules} of {len(CHECKS)} checks · "
        f"{report['both']} of {report['n']} types beat zero on both errors.", "",
        "Each type has equal weight. Estimates are dimensionless signed deviations from unsigned leg shares "
        "times the overall sign balance. Transmitter signs are assumptions. No motor activity or turns were measured.",
        "", "## Equal-type errors", "", "| Model | RMSE | MAE |", "| --- | ---: | ---: |",
    ]
    for key in ("measured", *REFERENCES, "raw"):
        v = report["methods"][key]
        lines.append(f"| {v['label']} | {v['rmse']:.6f} | {v['mae']:.6f} |")
    lines.extend([
        "", f"Best reference for RMSE was {best[0]} and for MAE was {best[1]}. "
        f"The smaller error reduction was {report['joint']:+.6f}. The unscaled map is a sensitivity check.",
        "", "## Wiring controls", "",
        f"Each family has {report['draws']} draws. Ties count against the estimate. The joint value is the larger "
        "of the two add-one probabilities. Holm adjusts over families. These are conditional wiring comparisons. "
        "They do not quantify variation among flies.",
        "", "| Family | Mean RMSE | Mean MAE | Joint | Holm |", "| --- | ---: | ---: | ---: | ---: |",
    ])
    for key in FAMILIES:
        f = report["families"][key]
        lines.append(f"| {f['label']} | {f['mean'][0]:.6f} | {f['mean'][1]:.6f} | {f['joint']:.4f} | {f['holm']:.4f} |")
    if early:
        lines.extend(["", "The mirror screen uses the unadjusted family values. Only the transfer uses Holm for its decision."])
    lines.extend(["", "## Checks", ""])
    lines.extend(f"- {k.capitalize()} · {'met' if report['checks'][k] else 'missed'}" for k in CHECKS)
    lines.extend(["", f"{report['supported']} types have five or more eligible relays on both sides of the target. "
                  "The panel stays fixed even with sparse coverage. See the CSV for every leg and cell type.", ""])
    return "\n".join(lines)
