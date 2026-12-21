"""Test step matching after controlling for the movement and the rest of a sweep."""
from __future__ import annotations

import numpy as np

# The three time variants have the same events, model and coefficients.
REFERENCES = ("unchanged", "schedule", "curve", "movement", "neighbor", "local", "history",
              "narrow", "broad", "shift_left", "shift_right", "shift_half")
MATCHED = ("matched", "copy", "average")
CURRENT = ("recent", "onset", "onset_motion", "onset_repeat")
METHODS = REFERENCES + MATCHED + CURRENT
LABELS = {
    "unchanged": "No voltage change",
    "schedule": "Mean at this step in other records",
    "curve": "Direction and normalized position",
    "movement": "Movement and step timing",
    "neighbor": "Nearby earlier responses",
    "local": "Movement and nearby responses",
    "history": "Movement, baseline and nearby responses",
    "narrow": "Narrower neighborhood",
    "broad": "Broader neighborhood",
    "shift_left": "Previous step substituted",
    "shift_right": "Next step substituted",
    "shift_half": "Half a direction shifted",
    "matched": "Same step added",
    "copy": "Repeat the first change",
    "average": "Average of first change and step mean",
    "recent": "Last 200 ms before the guard",
    "onset": "Early voltage in this hold",
    "onset_motion": "Early voltage and movement",
    "onset_repeat": "Early voltage and the first response",
}


def _mean_others(x, same):
    weights = same.astype(float)
    np.fill_diagonal(weights, 0.)
    return weights @ x / weights.sum(1)


def _shift(x, direction, distance):
    moved = np.empty_like(x)
    for d in (-1, 1):
        moved[direction == d] = np.roll(x[direction == d], -distance)
    return moved


def _basis(angle):
    return np.exp(-.5 * ((angle[:, None] - np.arange(18, 168, 25)) / 18.) ** 2)


def features(panel: dict, clock: str) -> dict:
    """Features exclude the second middle voltage. Onset methods have a separate input."""
    rows = panel["rows"]
    step = np.array([r["step"] for r in rows])
    direction = np.where(step < 11, -1., 1.)
    same = direction[None, :] == direction[:, None]

    def angles(sweep, tag):
        return np.array([r[sweep][tag + "_angle"] for r in rows])

    def volts(sweep, tag):
        return np.array([r[sweep][clock][tag] for r in rows])

    a, p = angles("second", "middle"), angles("second", "before")
    u, q = angles("first", "middle"), angles("first", "before")
    b0, b1 = volts("first", "before"), volts("second", "before")
    earlier = volts("first", "middle")
    x = earlier - b0
    center, high = np.quantile(b0, [.05, .95])
    scale = max(high - center, .25)
    first_shape = (earlier - earlier.min()) / max(float(np.ptp(earlier)), .25)
    movement = np.column_stack([
        direction, a - p, _basis(a), _basis(a) * direction[:, None], a - u, p - q,
        angles("second", "early") - p, angles("second", "peak") - p,
        angles("second", "recent") - a, step % 11 == 0, step % 11 == 10,
    ])
    state = np.column_stack([
        b1 - b0, b1 - b1[0], b0 - b0[0], volts("second", "baseline_sd"),
        volts("first", "baseline_sd"), (b1 - b1[0]) * direction, direction * scale,
        _mean_others(x, same),
    ])

    def neighborhood(width):
        k = same * np.exp(-.5 * ((u[:, None] - u) / width) ** 2)
        np.fill_diagonal(k, 0.)
        return (k @ x) / np.maximum(k.sum(1), 1.e-30)

    def history(width):
        near = neighborhood(width)
        return np.column_stack([movement, state, near, near * direction])

    neighbor = neighborhood(20)
    base = history(20)
    onset = np.column_stack([volts("second", key) - b1 for key in ("peak", "early", "recent")])
    first_onset = np.column_stack([volts("first", key) - b0 for key in ("peak", "early", "recent")])
    inputs = {
        "movement": movement, "local": np.column_stack([movement, neighbor]),
        "history": base, "narrow": history(9), "broad": history(32),
        "matched": np.column_stack([base, x]),
        "onset": onset, "onset_motion": np.column_stack([movement, onset]),
        "onset_repeat": np.column_stack([onset, first_onset, x]),
    }
    for name, distance in (("shift_left", -1), ("shift_right", 1), ("shift_half", 5)):
        inputs[name] = np.column_stack([base, _shift(x, direction, distance)])
    return {"inputs": inputs, "step": step, "copy": x, "neighbor": neighbor, "recent": onset[:, -1],
            "angle": a, "before": p, "scale": scale, "first_angle": u, "first_shape": first_shape}


def outcome(panel, clock):
    return np.array([r["second"][clock]["middle"] - r["second"][clock]["before"]
                     for r in panel["rows"]])


def _fit_ridge(x, y):
    center = x.mean(0)
    scale = x.std(0).clip(min=.025)
    design = np.column_stack([np.ones(len(y)), ((x - center) / scale).clip(-4, 4)])
    coef = np.linalg.solve(design.T @ design + 12 * np.eye(design.shape[1]),
                           design.T @ y.clip(-2.5, 2.5))
    return {"center": center.tolist(), "scale": scale.tolist(), "coef": coef.tolist()}


def fit(panels: list[dict]) -> dict:
    """Fit population curves, means and regression coefficients on the specified source IDs."""
    data = [features(panel, "main") for panel in panels]
    y = np.concatenate([outcome(panel, "main") for panel in panels])
    step = np.concatenate([row["step"] for row in data])
    if len(set(step)) != 22:
        raise ValueError("Incomplete schedule in source data.")
    means = [float(y[step == j].mean()) for j in range(22)]
    ridge = {key: _fit_ridge(np.vstack([r["inputs"][key] for r in data]), y)
             for key in data[0]["inputs"]}
    # Direction-specific normalized steady-state curves follow the authors' descriptive
    # analysis. This conversion to a voltage difference is our predictive baseline.
    curves = []
    for direction in (0, 1):
        rows = []
        for r in data:
            mask = r["step"] // 11 == direction
            angle = r["first_angle"][mask]
            order = np.argsort(angle)
            rows.append(np.interp(np.arange(181), angle[order], r["first_shape"][mask][order]))
        curves.append(np.mean(rows, axis=0).tolist())
    return {"source": [p["fly"] for p in panels], "means": means, "curves": curves, "ridge": ridge}


def predict(model, panel, clock):
    """No response from sweep two is needed except for the separately labelled onset checks."""
    if panel["fly"] in model["source"]:
        raise ValueError("A recording cannot test its own fit.")
    r = features(panel, clock)
    means = np.array(model["means"])[r["step"]]
    curve = np.zeros_like(means)
    for direction, fitted in enumerate(model["curves"]):
        mask = r["step"] // 11 == direction
        end = np.interp(r["angle"][mask], np.arange(181), fitted)
        start = np.interp(r["before"][mask], np.arange(181), fitted)
        curve[mask] = r["scale"] * (end - start)
    result = {"unchanged": np.zeros_like(means), "copy": r["copy"], "schedule": means,
              "average": .5 * (r["copy"] + means), "neighbor": r["neighbor"], "curve": curve,
              "recent": r["recent"]}
    for name, params in model["ridge"].items():
        z = ((r["inputs"][name] - params["center"]) / params["scale"]).clip(-4, 4)
        result[name] = params["coef"][0] + z @ params["coef"][1:]
    if set(result) != set(METHODS) or not np.isfinite(list(result.values())).all():
        raise ValueError("Invalid response predictions.")
    return {key: result[key] for key in METHODS}
