"""Retrospective diagnostics on locked forecasts. None of these change model selection or scoring."""
import numpy as np
from scipy.signal import lfilter

from digitalfly import foothold
from digitalfly.foothold import DYNAMIC, STATIC

RECENT = "Recent yaw"
ZERO = "Zero"
HORIZONS = tuple(range(-150, 451, 50))


def means(values):
    return {k: float(np.mean([v[k] for v in values])) for k in values[0]}


def errors(x, y):
    delta = x-y
    return dict(rmse=float(np.sqrt(np.mean(delta**2))), mae=float(np.mean(abs(delta))))


def scale_test(pairs):
    """Bound every positive multiplier in the allowed magnitude interval by convexity.

    Each within-fly error is a norm of an affine function. Each positive-weight
    mean is convex. At k where a norm vanishes, choose the subgradient zero.
    """
    def size(x):
        return np.mean(abs(x)), np.quantile(abs(x), .9)
    xp, yp = (np.mean([size(pair[i]) for pair in pairs], axis=0) for i in (0, 1))
    if np.min(xp) <= 0 or np.min(yp) <= 0:
        return dict(feasible=False, reason="Zero scale in predictions or observations.")
    ratios = xp/yp
    lo, hi = float(np.max(.8/ratios)), float(np.min(1.25/ratios))
    if lo > hi:
        return dict(feasible=False, reason="Empty scale intersection.", lower=lo, upper=hi)
    base = means([errors(np.zeros_like(y), y) for _, y in pairs])
    lower = means([errors(lo*x, y) for x, y in pairs])
    gradients = []
    for x, y in pairs:
        residual = lo*x-y
        length = np.sqrt(np.mean(residual**2))
        gradients.append(dict(rmse=np.mean(x*residual)/length if length else 0.,
                              mae=np.mean(x*np.sign(residual))))
    slopes = means(gradients)
    ruled_out = {k: slopes[k] >= 0 and lower[k] >= base[k] for k in base}
    return dict(feasible=True, lower=lo, upper=hi, at_lower=lower, subgradient=slopes,
                zero=base, cannot_beat_zero=ruled_out)


def interval(y, i, hz, start_ms):
    """Average piecewise-constant camera increments including any fractional endpoints."""
    first = int(hz == 100)
    a = start_ms*hz/1000
    b = a+hz/10
    steps = np.arange(int(np.floor(a)), int(np.ceil(b)))
    weights = np.minimum(steps+1, b)-np.maximum(steps, a)
    j = i[:, None]+first+steps
    if not len(i) or j.min() < 0 or j.max() >= len(y):
        raise ValueError("Timing window outside the trial.")
    return (y[j]*weights).sum(1)/weights.sum()


def timing(yaw, series, info):
    """Use exactly the same indices at every horizon. Never span a trial boundary."""
    fly_parts = {}
    for key, y in yaw.items():
        hz = info[key]["hz"]
        i = np.arange(2*hz, len(y)-int(hz == 100)-hz//2+1)
        if not len(i):
            raise ValueError("Trial too short for retrospective timing checks.")
        pred = {name: series[key][name][i] for name in (DYNAMIC, STATIC, ZERO)}
        pred[RECENT] = foothold.DECAY*interval(y, i, hz, -100)
        targets = [interval(y, i, hz, h-50) for h in HORIZONS]
        fly_parts.setdefault(info[key]["fly"], []).append((pred, targets))
    results = {}
    for j, h in enumerate(HORIZONS):
        units = {}
        for fly, parts in fly_parts.items():
            y = np.concatenate([v[1][j] for v in parts])
            unit = {}
            for name in parts[0][0]:
                x = np.concatenate([v[0][name] for v in parts])
                unit[name] = errors(x, y)
                if name != ZERO and x.std() and y.std():
                    unit[name]["correlation"] = float(np.corrcoef(x, y)[0, 1])
            units[fly] = unit
        aggregate = {}
        for name in next(iter(units.values())):
            aggregate[name] = {k: float(np.mean([u[name][k] for u in units.values()])) for k in ("mae", "rmse")}
            r = [u[name]["correlation"] for u in units.values() if "correlation" in u[name]]
            if r:
                aggregate[name].update(correlation=float(np.mean(r)), n_correlated=len(r))
        results[str(h)] = dict(averages=aggregate, flies=units)
    return results


def aggregate_kernel(kernel, stride):
    """Rectangular hold of the input for stride frames, evaluated at each hold endpoint."""
    if (not isinstance(stride, int) or stride <= 0 or kernel.ndim != 1
            or not len(kernel) or not np.isfinite(kernel).all()):
        raise ValueError("Expected impulse vector and integer stride.")
    return np.add.reduceat(kernel, np.arange(0, len(kernel), stride))


def held(command, kernel, stride):
    """Return every phase of a downsample-and-hold replay, interleaved on the original clock."""
    h = aggregate_kernel(kernel, stride)
    y = np.empty_like(command, dtype=float)
    for j in range(stride):
        y[j::stride] = lfilter(h, [1.], command[j::stride])
    return y


def alternatives(command, h, hz):
    """Unit steady gains. Preserve the leading coefficient in the two simple filters."""
    if not 0 < h[0] < 1:
        raise ValueError("Simple matched filters require first coefficient in (0, 1).")
    controls = {"Two samples": lfilter([h[0], 1.-h[0]], [1.], command),
                "One pole": lfilter([h[0]], [1., h[0]-1.], command)}
    if hz == 100:
        for d in (2, 3, 4, 5):
            controls[f"Hold {d}"] = held(command, h, d)
    return controls


def diagnostics(yaw, series, info, window_fn):
    """Compare gain, timing, recurrence and controls with no access to unscored recordings."""
    bank, groups = {}, {}
    for k, y in yaw.items():
        hz = info[k]["hz"]
        if hz not in bank:
            bank[hz] = foothold.kernels(hz)["mixed"]
        h = bank[hz]
        p = series[k]
        i, truth, _, _ = window_fn(y, hz)
        other = alternatives(p[STATIC], h, hz)
        if not np.allclose(held(p[STATIC], h, 1), p[DYNAMIC], rtol=1e-10, atol=1e-10):
            raise ValueError("Native-rate replay no longer reproduces locked dynamics.")
        selected = {name: x[i] for name, x in {**other, STATIC: p[STATIC], DYNAMIC: p[DYNAMIC],
                                              "No recurrence": p["No recurrence"]}.items()}
        groups.setdefault(info[k]["fly"], []).append((truth, selected))
    per_fly, pairs = {}, []
    for fly, pieces in groups.items():
        y = np.concatenate([item[0] for item in pieces])
        methods = {name: np.concatenate([item[1][name] for item in pieces]) for name in pieces[0][1]}
        per_fly[fly] = {name: errors(x, y) for name, x in methods.items()}
        pairs.append((methods[DYNAMIC], y))
    weights = {}
    for hz, h in bank.items():
        for step in (range(1, 6) if hz == 100 else (1,)):
            g = aggregate_kernel(h, step)
            weights[f"{hz}/{step}"] = dict(hz=hz/step, first=float(g[0]),
                                          signed_center_ms=float(g @ np.arange(len(g))*1000*step/hz))
    return dict(scale=scale_test(pairs), timing=timing(yaw, series, info),
                rates=dict(kernels=weights, flies=per_fly,
                           averages={name: means([row[name] for row in per_fly.values()]) for name in methods}),
                scope="Retrospective. Hold controls change only how often the locked command is sampled. "
                      "They do not re-estimate the measured feet or change the primary comparison.")


def markdown(checks):
    bound = checks["scale"]
    parts = ["", "## Retrospective controls", "", checks["scope"], ""]
    if bound["feasible"]:
        base = bound["at_lower"]
        parts += [f'The two magnitude constraints allow gains from {bound["lower"]:.4f} to {bound["upper"]:.4f}. '
                  f'At the smallest gain RMSE is {base["rmse"]:.4f} and MAE is {base["mae"]:.4f}°/s.', ""]
        if all(bound["cannot_beat_zero"].values()):
            parts += ["Both errors already reach or exceed zero's errors at the lower endpoint and have "
                      "nonnegative slopes there. Convexity rules out a successful global multiplier.", ""]
    else:
        parts += [bound["reason"], ""]
    parts += ["| Input timing control | RMSE (°/s) | MAE (°/s) |", "| --- | ---: | ---: |"]
    for name, v in checks["rates"]["averages"].items():
        parts.append(f'| {name} | {v["rmse"]:.5f} | {v["mae"]:.5f} |')
    parts += ["", "Holds last the indicated number of native frames. The horizon sweep uses a common subset of "
              "complete windows. Negative times describe preceding motion. See the JSON for all comparisons.", ""]
    return "\n".join(parts)
