"""A locked movement ensemble plus a bounded bilateral fluorescence correction.

Only offline development fitting uses the optional scikit-learn installation.
Scoring uses numeric JSON coefficients and trees, never pickled estimators.
"""
from __future__ import annotations

import numpy as np

from . import pfl3_archive as archive
from .pfl3_features import panel

BASE = ("flexible",)
OPTICAL = (*BASE, "red", "reference", "common")
RIDGES = {
    "yaw": ("yaw",), "movement": ("motion",), "landmark": ("landmark",), "flexible": BASE,
    "neural_only": ("green",), "linear_green": ("landmark", "green"),
    "with_green": (*BASE, "green"), "optical": OPTICAL, "full": (*OPTICAL, "green"),
    "common": (*BASE, "common"), "red": (*BASE, "red", "reference"),
    "green_left": (*BASE, "red", "reference", "left"),
    "green_right": (*BASE, "red", "reference", "right"),
    "old": (*OPTICAL, "old"), "delayed": (*BASE, "delayed"),
}
# The grid is used for competitors only. The candidate never chooses a weight on the new day.
GRID = tuple(range(21))
BASELINES = ("zero", "persistence", "yaw", "movement", "landmark", "flexible", "red", "common",
             "optical", "matched", "red_only", "common_only", "optical_only", "shifted",
             "left_only", "right_only", "reversed")
SWEEPS = ("motion", "optics", "stale", "left", "right")
CONTROLS = (*BASELINES, *(f"{k}_{j:02d}" for k in SWEEPS for j in GRID))
EXTRA = ("neural_only", "linear_green", "with_green", "full", "plus_optics", "delayed",
         "full_strength", "half_strength", "candidate")
METHODS = (*CONTROLS, *EXTRA)


def _stats(x, y):
    result = {}
    for key, fields in RIDGES.items():
        z = np.column_stack([np.ones(len(y)), *(x[k] for k in fields)])
        result[key] = z.T @ z / len(y), z.T @ y / len(y)
    return result


def _fit_ridges(train):
    # Equal session weight within fly, equal weight across flies.
    out = {}
    for key in RIDGES:
        def average(index):
            return np.mean([np.mean([r["stats"][key][index] for r in train if r["fly"] == f], axis=0)
                            for f in sorted({r["fly"] for r in train})], axis=0)

        gram, target = average(0), average(1)
        var = np.maximum(np.diag(gram) - gram[0] ** 2, 1e-6)
        var[0] = 0
        out[key] = np.linalg.solve(gram + .1 * np.diag(var), target).tolist()
    return out


def _tree_list(estimator):
    trees = []
    for stage in estimator._predictors:
        nodes = stage[0].nodes
        if len(stage) != 1 or nodes["is_categorical"].any():
            raise ValueError("Only plain regression trees are supported.")
        trees.append([[float(n["value"])] if n["is_leaf"] else
                      [int(n["feature_idx"]), float(n["num_threshold"]), int(n["left"]), int(n["right"])]
                      for n in nodes])
    return {"constant": estimator._baseline_prediction.item(), "trees": trees}


def tree_forecast(x, model):
    """Evaluate numeric splits in original units after float32 feature quantization."""
    data = np.asarray(x, dtype=np.float32)
    if data.ndim != 2 or not np.isfinite(data).all():
        raise ValueError("Expected a finite tree feature matrix.")
    result = np.full(len(data), model["constant"], dtype=float)
    for tree in model["trees"]:
        pending = [(np.arange(len(data)), 0)]
        seen = set()
        while pending:
            rows, k = pending.pop()
            if not isinstance(k, int) or k in seen or k < 0 or k >= len(tree):
                raise ValueError("Invalid decision tree index.")
            seen.add(k)
            node = tree[k]
            if len(node) == 1:
                result[rows] += node[0]
                continue
            col, threshold, left, right = node
            if not isinstance(col, int) or col < 0 or col >= data.shape[1] or not np.isfinite(threshold):
                raise ValueError("Invalid tree split.")
            lower = data[rows, col].astype(float) <= threshold
            pending.extend(((rows[lower], left), (rows[~lower], right)))
        if len(seen) != len(tree):
            raise ValueError("Unreachable tree nodes.")
    if not np.isfinite(result).all():
        raise ValueError("Nonfinite tree prediction.")
    return result


def prepare(root):
    """Use only July 1 and retain sufficient statistics instead of full ridge matrices."""
    result = []
    for data in archive.development(root):
        r = panel(*data)
        x = r.pop("x")
        r.update(stats=_stats(x, r["y"]), compact=x["compact"].astype("f4"))
        result.append(r)
        del x
    if tuple(r["name"] for r in result) != tuple(k for k, v in archive.SESSIONS.items() if v in archive.EARLY):
        raise ValueError("Unexpected development sessions.")
    return result


def fit(train):
    from sklearn.ensemble import HistGradientBoostingRegressor

    flies = sorted({r["fly"] for r in train})
    if not flies or any(f not in archive.EARLY for f in flies):
        raise ValueError("Fitting is restricted to July 1.")
    for r in train:
        if archive.SESSIONS.get(r["name"]) != r["fly"]:
            raise ValueError("Incorrect training ID.")
    y = np.concatenate([r["y"] for r in train])
    x = np.concatenate([r["compact"] for r in train])
    weights = np.concatenate([np.full(r["n"], len(y) / len(flies)
                                      / sum(k["fly"] == r["fly"] for k in train) / r["n"]) for r in train])
    model = {"source": [r["name"] for r in train], "flies": flies, "ridges": _fit_ridges(train)}
    for key, loss in (("mean", "squared_error"), ("median", "absolute_error")):
        reg = HistGradientBoostingRegressor(loss=loss, max_leaf_nodes=12, max_iter=115, learning_rate=.07,
                                            l2_regularization=60, min_samples_leaf=180,
                                            early_stopping=False, random_state=118)
        reg.fit(x, y, sample_weight=weights)
        model[key] = _tree_list(reg)
        if not np.allclose(tree_forecast(x, model[key]), reg.predict(x), atol=1e-12, rtol=0):
            raise ValueError("Numeric export changed a development prediction.")
    return model


def _ridge_predictions(x, model):
    p = {}
    for key, fields in RIDGES.items():
        c = np.asarray(model["ridges"][key])
        if c.shape != (1 + sum(x[k].shape[1] for k in fields),):
            raise ValueError("Invalid ridge width.")
        offset = 1
        value = np.full(len(x[fields[0]]), c[0], dtype=float)
        for field in fields:
            arr = x[field].astype("f4")
            size = arr.shape[1]
            value += arr @ c[offset:offset + size]
            offset += size
        p[key] = value
    return p


def forecasts(x, model):
    """One set of predictions. No observed targets or test identifiers enter this function."""
    mean = tree_forecast(x["compact"], model["mean"])
    median = tree_forecast(x["compact"], model["median"])
    movement = (mean + 2 * median) / 3
    scale = np.tanh(abs(movement) / 10)
    p = _ridge_predictions(x, model)
    delta = p["with_green"] - p["flexible"]
    controls = {
        "optics": p["optical"] - p["flexible"],
        "stale": p["old"] - p["optical"],
        "left": p["green_left"] - p["flexible"],
        "right": p["green_right"] - p["flexible"],
    }
    preds = {
        "zero": np.zeros(len(mean)), "persistence": x["yaw"][:, :3].mean(1),
        **{key: p[key] for key in ("yaw", "movement", "landmark", "flexible", "red", "common", "optical",
                                   "neural_only", "linear_green", "with_green", "full")},
        "matched": movement, "red_only": movement + scale * (p["red"] - p["flexible"]),
        "common_only": movement + scale * (p["common"] - p["flexible"]),
        "optical_only": movement + scale * controls["optics"], "shifted": movement + scale * controls["stale"],
        "left_only": movement + scale * controls["left"], "right_only": movement + scale * controls["right"],
        "reversed": movement - scale * delta, "plus_optics": movement + scale * (p["full"] - p["optical"]),
        "delayed": movement + scale * (p["delayed"] - p["flexible"]),
        "full_strength": movement + delta, "half_strength": movement + .5 * delta,
        "candidate": movement + scale * delta,
    }
    for j in GRID:
        base = (1 - j / 20) * mean + (j / 20) * median
        preds[f"motion_{j:02d}"] = base
        gate = np.tanh(abs(base) / 10)
        for key, change in controls.items():
            preds[f"{key}_{j:02d}"] = base + gate * change
    if set(preds) != set(METHODS) or not all(np.isfinite(z).all() for z in preds.values()):
        raise ValueError("Incomplete or nonfinite prediction set.")
    return preds
