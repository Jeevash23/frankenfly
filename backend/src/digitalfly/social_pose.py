"""Body-relative planar support estimate for FlyMABe. All state resets at tracking gaps."""
import numpy as np
from scipy.signal import lfilter

from digitalfly import forecast_controls as controls
from digitalfly import foothold, motor_paths, travel
from digitalfly.neural import cord

FPS = 150
BLOCK = 3
HZ = FPS // BLOCK
BIN = HZ // 10
STEP = BIN * BLOCK
WARM = HZ * 4
MINIMUM = (WARM + 1) * BLOCK + 2 * STEP
ZERO = "Zero"
STATIC = "Static legs"
DYNAMIC = "Dynamic legs"
OPEN = "Untapered legs"
MEASURED = "Legs with measured speed"
DIRECT = "Direct filter"
TWO = "Two terms"
RECENT = "Decayed yaw"
TAPER = "Tapered yaw"
POINTS = (ZERO, STATIC, DYNAMIC, OPEN, MEASURED, DIRECT, TWO, RECENT, TAPER)
CONTROLS = (ZERO, STATIC)


def kernels():
    """Integrate the signed graph continuously over each 20 ms input interval."""
    weights, _ = motor_paths.coefficients(cord.load(), draws=1)
    basis = motor_paths.basis(HZ)
    return {DYNAMIC: basis @ weights[0], DIRECT: basis[:, 0], TWO: 1.6*basis[:, 0]-.6*basis[:, 1]}


def norm(x):
    return np.hypot(x[..., 0], x[..., 1])


def cross(a, b):
    return a[..., 0]*b[..., 1] - a[..., 1]*b[..., 0]


def yaw(start, end):
    """Signed principal displacement over 100 ms. Keep angles near the wrap boundary small."""
    if (start.ndim != 2 or start.shape != end.shape or start.shape[1] != 2
            or not np.isfinite(start).all() or not np.isfinite(end).all()
            or np.any(norm(start) == 0) or np.any(norm(end) == 0)):
        raise ValueError("Expected paired, nonzero planar directions.")
    return 10.*np.degrees(np.arctan2(cross(start, end), (start*end).sum(1)))


def relative(position, axis, feet):
    """Project each frame independently before taking any differences or averages."""
    n = len(position)
    if (position.shape != (n, 2) or axis.shape != (n, 2) or feet.shape != (n, 6, 2)
            or not np.isfinite(position).all() or not np.isfinite(axis).all() or not np.isfinite(feet).all()
            or np.any(norm(axis) == 0)):
        raise ValueError("Expected planar positions, axes and six finite foot tips.")
    forward = (axis/norm(axis)[:, None])[:, None]
    delta = feet-position[:, None]
    return np.stack(((forward*delta).sum(2), cross(forward, delta)), axis=2)


def ground(tips):
    """Infer rigid planar motion from pairs with stable separation. No height or force data."""
    if tips.ndim != 3 or tips.shape[1:] != (6, 2) or len(tips) < 2 or not np.isfinite(tips).all():
        raise ValueError("Expected a complete planar foot sequence.")
    previous = np.concatenate([tips[:1], tips[:-1]])
    mid = .5*(tips+previous)
    vel = HZ*(tips-previous)
    quality = np.exp(-np.maximum(0., vel[:, :, 0])/5.)
    total = np.zeros_like(quality)
    torque, leverage = np.zeros((2, len(tips)))
    for i in range(6):
        for j in range(i):
            distance = norm(tips[:, i]-tips[:, j])
            change = np.diff(distance, prepend=distance[:1])
            w = quality[:, i]*quality[:, j]*np.exp(-.5*(change/.12)**2)
            r = mid[:, i]-mid[:, j]
            torque -= w*cross(r, vel[:, i]-vel[:, j])
            leverage += w*(r[:, 0]**2+r[:, 1]**2)
            total[:, i] += w
            total[:, j] += w
    turn = np.clip(np.degrees(torque/np.maximum(leverage, 1.5)), -720., 720.)
    omega = np.radians(turn)[:, None]
    # A planted foot moves as -translation - omega × radius in the body frame.
    flow = np.stack((-vel[:, :, 0]+omega*mid[:, :, 1], -vel[:, :, 1]-omega*mid[:, :, 0]), axis=2)
    translation = (flow*total[:, :, None]).sum(1)/np.maximum(1., total.sum(1, keepdims=True))
    return turn, translation


def leg_signals(local, bank):
    """One prediction every 100 ms following four seconds of motion history."""
    n = len(local)//BLOCK
    if len(local) < MINIMUM or local.shape[1:] != (6, 2):
        raise ValueError("Need at least one whole forecast window with six tips.")
    turn, translation = ground(local[:n*BLOCK].reshape(n, BLOCK, 6, 2).mean(1))
    index = np.arange(WARM, n-2*BIN, BIN)
    # Each support bin ends on a sampled frame. Keep a 39-bin prefix for the two spread controls.
    avg = np.full(BIN, 1./BIN)
    rotation = lfilter(avg, [1.], turn)
    speed = norm(lfilter(avg, [1.], translation, axis=0)[index])
    gain = travel.taper(speed)
    command = foothold.DECAY*rotation
    if panel := controls.current():
        panel.segment(command, index, HZ, gain)
    raw = {name: lfilter(h, [1.], command)[index] for name, h in bank.items()}
    preds = {STATIC: gain*command[index], OPEN: raw[DYNAMIC], **{k: gain*v for k, v in raw.items()}}
    return index*BLOCK+BLOCK-1, speed, rotation[BIN:index[-1]+1:BIN], preds


def prepare(position, axis, antenna, feet, bank):
    """Add behavior references after computing the isolated leg forecast. No target argument."""
    t, inferred, history, forecasts = leg_signals(relative(position, axis, feet), bank)
    speed = 10.*norm(position[t]-position[t-STEP])
    gain = travel.taper(speed)
    recent = yaw(axis[t-STEP], axis[t])
    forecasts.update({ZERO: np.zeros(len(t)), MEASURED: gain*forecasts[OPEN], RECENT: foothold.DECAY*recent,
                      TAPER: gain*foothold.DECAY*recent})
    return dict(time=t, speed=speed, inferred=inferred, recent=recent, head=yaw(antenna[t-STEP], antenna[t]),
                history=history, **forecasts)
