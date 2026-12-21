"""Controls for slower heading and fluorescence baselines. All history ends before the prediction."""
from __future__ import annotations

import numpy as np

from . import pfl3_archive as archive
from . import pfl3_model as model
from .pfl3_features import BALL_LAG, HORIZON, IMAGE_LAG, STEP, VOLUMES, blocks, panel, wrap

MEMORY = (140, 250, 500, 1000, 2750, 0)  # 0 means all earlier volumes in this recording
CHANNELS = ("left", "right", "common", "red", "stale")
EXTRA = ("bilateral", "both_long", "bilateral_older",
         "reversed_long", "bilateral_mae", "bilateral_rmse", "bilateral_ungated")
OPTIC_NAMES = tuple(f"{name}_{n}" for n in MEMORY for name in CHANNELS)
VERSIONS = (*OPTIC_NAMES, *("goal_" + k for k in OPTIC_NAMES), "heading")
SWEEP = tuple(f"{name}_w{j:02d}" for name in VERSIONS for j in model.GRID)
CONTROLS = (*model.CONTROLS, "reversed_long", *SWEEP)
METHODS = (*model.METHODS, *EXTRA, *SWEEP)
# Distinct names let a report identify the exact control from any bootstrapped table.
if len(set(METHODS)) != len(METHODS):
    raise ValueError("Duplicate PFL3 forecast name.")


def running(values, end, length, first=0):
    """Mean over a bounded trailing interval, including only samples already available."""
    start = np.maximum(first, end + 1 - length) if length else np.full_like(end, first)
    if (start < 0).any() or (start > end).any() or (end >= len(values)).any() or length < 0:
        raise ValueError("Invalid optical or movement history.")
    cs = np.r_[0., values.cumsum()]
    return (cs[end + 1] - cs[start]) / (end + 1 - start)


def _headings(a, i):
    t = a["t"]
    j = i - BALL_LAG
    lower = np.searchsorted(t, 0.)
    yaw = np.exp(1j * np.radians(a["heading"]))
    bar = np.exp(1j * np.radians(a["xstim"]))
    dt = np.diff(t, prepend=t[0] - .020)

    def v(x):
        return wrap(np.diff(x, prepend=x[0])) / dt

    speed, turn = v(a["forw"]), v(a["heading"])
    weights = np.tanh(np.maximum(speed, 0) / 60)
    columns = []
    for length in (1500, 3000, 6000, 15000, 0):
        for z in (bar, yaw):
            goal = running(z, j, length, lower) * z[j].conj()
            columns.extend([goal.real, goal.imag, abs(goal), goal.imag / (abs(goal) + .1)])
        moving = running(weights, j, length, lower)
        way = running(bar * weights, j, length, lower) * bar[j].conj() / (moving + .05)
        columns.extend([way.real, way.imag, abs(way), way.imag / (abs(way) + .1), moving])
        columns.extend(running(x, j, length, lower) for x in (speed, abs(speed), turn, abs(turn)))
    return np.column_stack(columns)


def _fraction(x, k, n):
    base = running(x, k - 1, n)
    return blocks(x, k, (0, 1, 2, 3, 5, 8, 13, 21)) / base[:, None] - 1


def histories(a, b, i):
    k = np.searchsorted(b["t"], a["t"][i], side="right") - 1 - IMAGE_LAG
    if (k < 300).any() or (i < 1102).any():
        raise ValueError("Insufficient past images or movement.")
    ans = {"heading": _headings(a, i)}
    for n in MEMORY:
        left, right, rl, rr = (_fraction(b[name], k, n) for name in VOLUMES[1:])
        old_left, old_right = (_fraction(b[name], k - 92, n) for name in VOLUMES[1:3])
        for key, x in zip(CHANNELS, (left, right, (right + left) / 2, rr - rl, old_right - old_left), strict=True):
            ans[f"{key}_{n}"] = x
    ans["bilateral"] = ans["right_0"] - ans["left_0"]
    ans["older"] = _fraction(b[VOLUMES[2]], k - 1, 0) - _fraction(b[VOLUMES[1]], k - 1, 0)
    return ans


def expanded(data):
    """Run timing and three full prefix checks on each session, also for the added histories."""
    name, fly, a, b = data
    r = panel(name, fly, a, b)
    t, u = a["t"], b["t"]
    i = np.arange(np.searchsorted(t, 36.), min(np.searchsorted(t, u[-1]), len(t) - 11), STEP)
    h = histories(a, b, i)
    for idx in (5, len(i) // 2, len(i) - 11):
        at = i[idx]
        end = np.searchsorted(u, t[at], side="right")
        before = histories({k: v[:at + 1] for k, v in a.items()}, {k: v[:end] for k, v in b.items()}, i[idx:idx + 1])
        if any(not np.allclose(h[k][idx], before[k][0], rtol=1e-10, atol=1e-10) for k in h):
            raise ValueError("An extended history used later data.")
    r["history"] = h
    r["timing"]["extended_prefixes"] = 3
    # Known stimulus jumps are diagnostic labels only. Count the preceding two seconds.
    delta = wrap(np.diff(a["xstim"], prepend=a["xstim"][0])) / np.diff(t, prepend=t[0] - .02)
    r["jump"] = running((abs(delta) > 1500).astype(float), i, 100) > 0
    r["target_bounds"] = [int(i[0] + HORIZON), int(i[-1] + HORIZON)]
    return r


def cross_products(r):
    fields = {"base": np.column_stack([np.ones(r["n"]), r["x"]["flexible"]]), **r["history"]}
    design = np.column_stack(list(fields.values()))
    seg = np.r_[0, np.cumsum([v.shape[1] for v in fields.values()])]
    cols = {name: np.arange(seg[i], seg[i + 1]) for i, name in enumerate(fields)}
    n = len(design)
    return {"name": r["name"], "fly": r["fly"], "gram": design.T @ design / n,
            "response": design.T @ r["y"] / n, "cols": cols}


def prepare(root):
    return [cross_products(expanded(data)) for data in archive.development(root)]


def fit(train):
    flies = sorted({r["fly"] for r in train})
    if not flies or any(f not in archive.EARLY for f in flies):
        raise ValueError("Only July 1 can contribute to a fit.")
    if [r["name"] for r in train] != [k for k, v in archive.SESSIONS.items() if v in flies]:
        raise ValueError("Incomplete context training set.")

    def avg(k):
        return np.mean([np.mean([r[k] for r in train if r["fly"] == f], 0) for f in flies], 0)

    gram, target = avg("gram"), avg("response")
    scale = np.maximum(np.diag(gram) - gram[0] ** 2, 1e-6)
    scale[0] = 0
    gram += np.diag(.1 * scale)
    cols = train[0]["cols"]

    def solve(*names):
        indices = np.concatenate([cols[k] for k in ("base", *names)])
        beta = np.zeros(len(target))
        beta[indices] = np.linalg.solve(gram[np.ix_(indices, indices)], target[indices])
        return beta

    base = solve()
    changes = {"heading": solve("heading") - base, "bilateral": solve("bilateral") - base,
               "both_long": solve("heading", "bilateral") - base, "older": solve("older") - base}
    for key in OPTIC_NAMES:
        changes[key] = solve(key) - base
        changes["goal_" + key] = solve("heading", key) - base
    return {"source": [r["name"] for r in train], "fields": list(cols), "names": list(changes),
            "changes": np.column_stack(list(changes.values())).tolist()}


def corrections(x, history, context):
    """Compute all partial adjustments with no access to targets."""
    fields = {"base": np.column_stack([np.ones(len(x["flexible"])), x["flexible"]]), **history}
    if tuple(fields) != tuple(context["fields"]):
        raise ValueError("Unexpected history layout.")
    z = np.column_stack(list(fields.values())).astype("f4")
    values = z @ np.asarray(context["changes"])
    if not np.isfinite(values).all():
        raise ValueError("Nonfinite context correction.")
    return dict(zip(context["names"], values.T, strict=True))


def forecast_stream(x, history, fit, context):
    """Yield one fixed candidate and the same panel of competitors for every session."""
    if fit["source"] != context["source"]:
        raise ValueError("PFL3 source fits disagree.")
    p = model.forecasts(x, fit)
    yield from p.items()
    d = corrections(x, history, context)
    base = p["motion_13"]
    scale = np.tanh(abs(base) / 10)
    delta = d["bilateral"]
    yield "bilateral", base + scale * delta
    yield "both_long", base + scale * d["both_long"]
    yield "bilateral_older", base + scale * d["older"]
    yield "reversed_long", base - scale * delta
    yield "bilateral_mae", p["motion_20"] + np.tanh(abs(p["motion_20"]) / 10) * delta
    yield "bilateral_rmse", p["motion_00"] + np.tanh(abs(p["motion_00"]) / 10) * delta
    yield "bilateral_ungated", base + delta
    for j in model.GRID:
        movement = p[f"motion_{j:02d}"]
        scale = np.tanh(abs(movement) / 10)
        for key in VERSIONS:
            yield f"{key}_w{j:02d}", movement + scale * d[key]
