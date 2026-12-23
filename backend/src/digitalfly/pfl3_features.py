"""Time checks and past-only designs for the lateral accessory lobe imaging study."""
from __future__ import annotations

import numpy as np

from .pfl3_archive import BALL, VOLUMES

STEP = 5
BALL_LAG = 2
IMAGE_LAG = 1
HORIZON = 8


class Unusable(ValueError):
    """Acquisition, timing or coverage is outside the predeclared scope."""


def wrap(values):
    return (values + 180.) % 360. - 180.


def _lag(x):
    if len(x) < 3 or min(x[:-1].std(), x[1:].std()) < 1e-10:
        raise Unusable("No measurable variation in a timing channel.")
    return float(np.corrcoef(x[1:], x[:-1])[0, 1])


def _probe(x, angular=False):
    raw = wrap(np.diff(x)) if angular else x
    box = (raw[2:] + raw[1:-1] + raw[:-2]) / 3
    native, smoothed = _lag(np.diff(raw)), _lag(np.diff(box))
    if native >= 0 or smoothed - native < .2:
        raise Unusable("A timing diagnostic fell outside the development range.")
    return [native, smoothed]


def timing(a, b):
    """Check clocks, missingness and the effect of additional centered smoothing before modeling."""
    t, u = a["t"], b["t"]
    for data, fields in ((a, BALL), (b, VOLUMES)):
        if any(data[k].shape != data["t"].shape or not np.isfinite(data[k]).all() for k in fields):
            raise Unusable("Missing, mismatched or nonfinite acquisition channels.")
    if (len(t) < 2000 or len(u) < 400 or (np.diff(t) <= 0).any()
            or not np.all((np.diff(u) > .09) & (np.diff(u) < .13))
            or u[0] < t[0] or u[-1] > t[-1] or u[0] > .5):
        raise Unusable("Time bases do not cover the imaging epoch.")
    if any((b[key] <= 0).any() for key in VOLUMES[1:]):
        raise Unusable("Cannot normalize raw fluorescence against its past.")
    # The ball file can include long acquisition leads or tails. Use the simultaneous epoch.
    mask = (t >= u[0]) & (t <= u[-1])
    dt = np.diff(t[mask])
    if len(dt) < 1500 or not np.all((dt > .018) & (dt < .022)):
        raise Unusable("The simultaneous ball clock is incomplete or irregular.")
    probes = {k: _probe(a[k][mask], True) for k in BALL[1:5]}
    probes.update({k: _probe(b[k]) for k in VOLUMES[1:]})
    for c in (1, 2):
        left, right = (b[f"ps_c{c}_roi_{i}_F"] for i in (1, 2))
        probes[f"diff{c}"] = _probe(right - left)
        probes[f"common{c}"] = _probe((right + left) / 2)
    return {"increments_vs_centered": probes, "ball_dt": limits(dt), "volume_dt": limits(np.diff(u))}


def limits(x):
    return np.quantile(x, [0, .5, 1]).tolist()


def mean(x, end, width):
    """Mean over the last width samples ending at end, inclusive."""
    if width < 1 or (end < width - 1).any() or (end >= len(x)).any():
        raise ValueError("History outside the trace.")
    cs = np.r_[0., x.cumsum()]
    return (cs[end + 1] - cs[end + 1 - width]) / width


def blocks(x, end, lags):
    cs = np.r_[0., x.cumsum()]
    return np.column_stack([(cs[end + 1 - a] - cs[end + 1 - b]) / (b - a)
                            for a, b in zip(lags, lags[1:])])


def _velocity(a, key):
    x, t = a[key], a["t"]
    return wrap(np.diff(x, prepend=x[0])) / np.diff(t, prepend=t[0] - .020)


def _movement(a, i):
    j = i - BALL_LAG
    yaw, side, forward = (_velocity(a, k) for k in BALL[1:4])
    y = blocks(yaw, j, (0, 1, 2, 3, 4, 5, 7, 10, 15, 25, 40, 65, 100))
    s = blocks(side, j, (0, 1, 2, 3, 5, 8, 12, 20, 35, 65))
    u = blocks(forward, j, (0, 1, 2, 3, 5, 8, 12, 20, 35, 65))
    motion = np.column_stack([y, s, u])
    # The source advances only ball channels. The displayed landmark is available at its own time.
    jump = _velocity(a, "xstim")
    z = np.exp(1j * np.radians(a["xstim"]))
    scene = [z[i].real, z[i].imag, a["stimid"][i],
             blocks(np.clip(jump, -900, 900), i, (0, 1, 2, 3, 5, 8, 12, 20, 35)),
             blocks(np.where(abs(jump) > 1000, jump / 50, 0.), i, (0, 2, 5, 10, 15, 25, 40, 65, 100))]
    goals = []
    for n in (25, 100, 250, 500, 1000):
        g = mean(z, i, n) * np.conj(z[i])
        scene.extend([g.real, g.imag, abs(g), g.imag / (abs(g) + .1)])
        goals.append(g.imag)
    landmark = np.column_stack([motion, *scene])
    speed, turn = u[:, :3].mean(1), y[:, :4].mean(1)
    state = np.column_stack([np.tanh(speed / 60), np.tanh(abs(speed) / 100), np.tanh(turn / 90),
                             np.tanh(abs(turn) / 130), np.tanh(s[:, :3].mean(1) / 75)])
    memory = np.column_stack([y[:, :8], s[:, :6], u[:, :4], *goals[1:]])
    compact = np.column_stack([landmark, state, *(blocks(abs(v), j, (0, 2, 6, 15, 40, 100))
                                                for v in (yaw, side, forward))])
    flexible = np.column_stack([compact, *(memory * col[:, None] for col in state.T)])
    return {"yaw": y, "motion": motion, "landmark": landmark, "compact": compact, "flexible": flexible}


def _fluorescence(x, k):
    # Only reference volumes strictly earlier than the newest observed volume.
    base = mean(x, k - 1, 140)
    return blocks(x, k, (0, 1, 2, 3, 5, 8, 13, 21)) / base[:, None] - 1


def features(a, b, i):
    """Compute inputs only. No target, interpolation or whole-session normalization."""
    k = np.searchsorted(b["t"], a["t"][i], side="right") - 1 - IMAGE_LAG
    if (i < 1102).any() or (k < 300).any():
        raise ValueError("Insufficient movement or imaging history.")
    left, right, ref_left, ref_right = (_fluorescence(b[name], k) for name in VOLUMES[1:])
    old_left, old_right = (_fluorescence(b[name], k - 92) for name in VOLUMES[1:3])
    late_left, late_right = (_fluorescence(b[name], k - 1) for name in VOLUMES[1:3])
    x = _movement(a, i)
    x.update(left=left, right=right, green=right - left, common=(right + left) / 2,
             red=ref_right - ref_left, reference=(ref_left + ref_right) / 2,
             old=old_right - old_left, delayed=late_right - late_left)
    return x, k


def _check_prefix(a, b, i, x):
    for index in (5, len(i) // 2, len(i) - 11):
        t = i[index]
        end = np.searchsorted(b["t"], a["t"][t], side="right")
        first = {k: v[:t + 1] for k, v in a.items()}
        images = {k: v[:end] for k, v in b.items()}
        probe, _ = features(first, images, i[index:index + 1])
        if any(not np.allclose(x[key][index], probe[key][0], rtol=1e-10, atol=1e-10) for key in x):
            raise ValueError("A predictor changed when the future was removed.")


def panel(name, fly, a, b):
    checks = timing(a, b)
    t, u = a["t"], b["t"]
    i = np.arange(np.searchsorted(t, 36.), min(np.searchsorted(t, u[-1]), len(t) - 11), STEP)
    if len(i) < 14_000:
        raise Unusable("Insufficient simultaneous samples.")
    if any(np.max(abs(wrap(np.diff(a[k][i[0] - 1102:i[-1] + 9])))) >= 30 for k in BALL[1:4]):
        raise Unusable("Large unwrapped ball increment in the analysis interval.")
    lead = (t[i + HORIZON - 1] + t[i + HORIZON]) / 2 - t[i]
    if not np.all((lead >= .140) & (lead <= .160)):
        raise Unusable("The target clock differs from the 150 ms design.")
    x, k = features(a, b, i)
    if np.any(t[i] - t[i - BALL_LAG] <= .030) or np.any(u[k + 1] > t[i]):
        raise Unusable("A measurement could be unavailable at the forecast time.")
    _check_prefix(a, b, i, x)
    checks.update(lead=limits(lead), image_age=limits(t[i] - u[k]),
                  motion_age=limits(t[i] - t[i - BALL_LAG]), prefixes=3)
    target = _velocity(a, "heading")[i + HORIZON]
    return {"name": name, "fly": fly, "n": len(i), "x": x, "y": target, "timing": checks}
