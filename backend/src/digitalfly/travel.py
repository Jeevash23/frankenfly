"""Retrospective speed analysis and fixed displacement gate for overground transfer."""
import numpy as np
from scipy.signal import lfilter

from digitalfly import foothold, stride_phase, stride_study

GATED = "Dynamic with travel limit"
STEADY = "Static with travel limit"
RECENT = "Recent support with travel limit"
UNSCALED = "Recent support with fixed decay"
TRANSLATION = "Foot speed"
CLOCK = "Sample index"
LEVER = 1.5
HORIZON = .150


def recent(x, hz):
    return lfilter(np.ones(hz//10)/(hz//10), [1.], x)


def forward(claw, knee, rotation, hz):
    """Estimate translation from the same supports, compensating their rotational velocity."""
    if (hz not in (20, 30, 100) or claw.ndim != 3 or claw.shape[1:] != (6, 3)
            or len(claw) < hz//10+1 or rotation.shape != (len(claw),) or knee.shape != claw.shape[:2]
            or any(not np.isfinite(x).all() for x in (claw, knee, rotation))):
        raise ValueError("Need aligned, finite tips, angles and rotation.")
    velocity = hz*foothold.difference(claw)
    w = foothold.support_weight(claw, velocity, hz)
    w[abs(foothold.difference(knee)) > 1.] = 0.
    mid_y = claw[:, :, 1]-.5*velocity[:, :, 1]/hz
    estimate = -velocity[:, :, 0]-mid_y*np.radians(rotation)[:, None]
    speed = (w*estimate).sum(1)/np.maximum(.001, w.sum(1))
    return recent(speed, hz)


def taper(speed):
    """A speed magnitude in mm/s. Quiet and rapid movement reduce the fixed persistence estimate."""
    if not np.isfinite(speed).all() or (speed < 0.).any():
        raise ValueError("Expected nonnegative displacement speed.")
    return np.minimum(speed, 1.)**2*np.clip((8.-speed)/5., 0., 1.)


def fraction(speed):
    """Remaining fraction of a 1.5 mm foreleg reach after 150 ms at current forward speed."""
    return np.clip(1.-np.maximum(0., speed)*HORIZON/LEVER, 0., 1.)


def gate(dynamics, static, support, speed):
    if (dynamics.ndim != 1 or not dynamics.shape == static.shape == support.shape == speed.shape
            or not np.isfinite([dynamics, static, support, speed]).all()):
        raise ValueError("Require equal-length finite travel signals.")
    keep = fraction(speed)
    return {GATED: dynamics*keep, STEADY: static*keep, RECENT: foothold.DECAY*support*keep,
            UNSCALED: foothold.DECAY*support, TRANSLATION: speed}


def measured_speed(landmarks, clock):
    """Net travel of the midpoint of the wing bases in the preceding 100 ms, mm/s."""
    if (clock.min() < 80 or clock.max() >= len(landmarks) or landmarks.shape[1:] != (4, 2)):
        raise ValueError("Need a preceding 100 ms of planar landmarks.")
    origin = 5*(landmarks[:, 1]+landmarks[:, 2])
    return np.linalg.norm(origin[clock]-origin[clock-80], axis=1)*10


def strata(speed, bouts, previous, future, support, dynamic):
    """Within-unit thirds. Require at least three bouts and thirty windows in each extreme."""
    if (speed.ndim != 1 or not len(speed)
            or any(a.shape != speed.shape or not np.isfinite(a).all()
                   for a in (bouts, previous, future, support, dynamic, speed))):
        raise ValueError("Mismatched signals for speed comparison.")
    lo, hi = np.quantile(speed, [1/3, 2/3])
    groups = {}
    for name, keep in (("slow", speed <= lo), ("fast", speed > hi)):
        count = int(keep.sum())
        n = len(np.unique(bouts[keep]))
        stats = dict(windows=count, bouts=n)
        if count >= 30 and n >= 3:
            x, y, h, old = (a[keep] for a in (dynamic, future, support, previous))
            error = x-y
            stats.update(speed=float(speed[keep].mean()), movement=float(abs(y).mean()),
                         persistence=stride_study.corr(old, y), reconstructed=stride_study.corr(h, old),
                         contact=stride_study.corr(h, y), predicted=stride_study.corr(x, y),
                         excess_mae=float((abs(error)-abs(y)).mean()),
                         excess_rmse=float(np.sqrt((error**2).mean())-np.sqrt((y**2).mean())))
        groups[name] = stats
    groups["eligible"] = all(g.get("persistence") is not None for g in groups.values())
    return groups


def summarize(per_unit):
    values = [v for v in per_unit.values() if v["eligible"]]
    effects = {}
    for label in ("persistence", "contact", "reconstructed", "predicted", "movement", "speed",
                  "excess_mae", "excess_rmse"):
        pairs = [(g["slow"][label], g["fast"][label]) for g in values
                 if g["slow"][label] is not None and g["fast"][label] is not None]
        effects[label] = dict(slow=stride_phase.estimate(a for a, _ in pairs),
                              fast=stride_phase.estimate(b for _, b in pairs),
                              fast_minus_slow=stride_phase.estimate(b-a for a, b in pairs),
                              lower=sum(b < a for a, b in pairs))
    return dict(effects=effects, eligible=len(values), units=per_unit)
