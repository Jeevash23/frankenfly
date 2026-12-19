"""Offline angular readout for the five Aymanns animals. See docs/JOINT-PLAN.md."""
import numpy as np
from scipy.ndimage import minimum_filter1d
from scipy.signal import lfilter

from digitalfly.neural import cord

HZ = 100
DYNAMIC = "Dynamic VNC + joints"
STATIC = "Static + joints"
ZERO = "Zero"


def average(x, width):
    return lfilter(np.ones(width) / width, [1.], x, axis=0)


def lag(x, steps):
    out = np.zeros_like(x)
    out[steps:] = x[:-steps]
    return out


def rotation(midpoint, velocity, weights):
    """Planar rigid motion. Remove common velocity before measuring angular velocity."""
    s = weights.sum(1, keepdims=True)
    def center(x):
        return x - (x * weights[..., None]).sum(1, keepdims=True) / np.maximum(s[..., None], 1.e-10)
    r = center(midpoint)
    v = center(velocity)
    torque = r[..., 0]*v[..., 1] - r[..., 1]*v[..., 0]
    inertia = (weights * np.sum(r*r, axis=2)).sum(1)
    return np.degrees((weights * torque).sum(1) / np.maximum(inertia, 1.e-10)), inertia


def legs(claw, pitch):
    """Six tracked claws in mm and femur-tibia angles in radians. Infer support, never read force."""
    if (claw.ndim != 3 or claw.shape[1:] != (6, 3) or pitch.shape != claw.shape[:2]
            or len(claw) < 100 or not np.isfinite(claw).all() or not np.isfinite(pitch).all()):
        raise ValueError("Expected six finite claw positions and joint angles in cord order.")
    v = HZ*np.diff(claw, axis=0, prepend=claw[:1])
    # Approximate curvature of the 5 mm radius ball. Each leg has its own tracking offset.
    height = claw[..., 2] + (claw[..., :2]**2).sum(2)/10
    smooth = average(height, 3)
    floor = minimum_filter1d(smooth, 51, axis=0, origin=25, mode="nearest")
    support = np.exp(-np.maximum(height-floor, 0.)/.10)
    support *= np.exp(-np.maximum(v[..., 0], 0.)/5)
    support = np.minimum(support, lag(support, 1))
    support[claw[..., 2] > -.5] = 0.
    w, lever = rotation((claw[..., :2]+lag(claw[..., :2], 1))/2, v[..., :2], support)
    # Suppress poorly constrained rotations and limit single-frame tracking spikes.
    w = np.clip(w, -720., 720.) * np.minimum(lever/1.5, 1.)
    speed = HZ * abs(np.diff(pitch, axis=0, prepend=pitch[:1]))
    activity = average(np.tanh(speed/15), 8)
    return w, activity, support


def responses(channel=1, recurrent=True):
    """Signed response of the six motor pools to one unit of bilateral contrast."""
    model = cord.Cord(cord.load(), recurrent=recurrent)
    h = np.empty((160, 6))
    impulse = np.eye(3)[channel]
    for t in range(len(h)):
        model.integrate(impulse * (t == 0), 1/HZ)
        h[t] = model.legs
    h[:, :3] *= -1
    h /= model.gains[channel]
    if not np.isclose(h.sum(), 1., atol=1.e-10, rtol=0):
        raise ValueError("Incomplete steering impulse.")
    return h


def relay(signal, h, gain):
    pools = np.stack([lfilter(k, [1.], signal) for k in h.T], axis=1)
    return (pools * gain).sum(1)


def forecasts(claw, pitch, log_contrast):
    w, activity, support = legs(claw, pitch)
    if log_contrast.shape != w.shape or not np.isfinite(log_contrast).all():
        raise ValueError("One finite neural contrast per frame required.")
    speed = HZ*abs(np.diff(pitch, axis=0, prepend=pitch[:1]))
    penalty = .4*support*np.tanh(speed/30.)
    alpha = -np.expm1(-1/(HZ*.030))
    gain = 1+lfilter([alpha], [1., alpha-1], penalty.mean(1, keepdims=True)-penalty, axis=0)
    confidence = np.minimum(2*activity.mean(1), 1.)
    neural = 25*np.tanh(4*(log_contrast-lag(log_contrast, 10)))
    neural[:10] = 0.
    drive = confidence*(w + neural)
    h = responses()
    steady = h.sum(0)
    full = relay(drive, h, gain)
    static = drive*(gain @ steady)
    cut = responses(recurrent=False)
    cut *= steady / cut.sum(0)
    beta = -np.expm1(-1/(HZ*cord.TAU))
    shift = len(w)//2
    shifted = np.roll(confidence, shift)*(np.roll(w, shift)+neural)
    variants = {
        ZERO: np.zeros_like(w), DYNAMIC: full, STATIC: static,
        "No recurrence": relay(drive, cut, gain),
        "Simple filter": lfilter([beta], [1., beta-1], drive)*(gain @ steady),
        "Joint only": relay(confidence*w, h, gain),
        "Neural only": relay(neural, h, 1.),
        "Shifted joints": relay(shifted, h, np.roll(gain, shift, axis=0)),
        "No angle modulation": relay(w+neural, h, 1.),
        "Old cap": 25*np.tanh(full/25.),
        "DNa01 routing": relay(drive, responses(0), gain),
    }
    pred = {k: lag(v, 15) for k, v in variants.items()}
    pred.update({"Dynamic 60 ms": lag(full, 6), "Static 60 ms": lag(static, 6)})
    return pred
