"""Pose-only steering forecasts. Coordinate assumptions and controls in docs/FOOTHOLD-PLAN.md."""
import numpy as np
from scipy.ndimage import minimum_filter1d
from scipy.signal import lfilter

from digitalfly import joint_motion, phase
from digitalfly.muscle import smooth
from digitalfly.neural import cord

ANGLES = ("yaw", "pitch", "roll", "th_fe", "roll_tr", "th_ti", "th_ta")
DYNAMIC = "Dynamic contact"
STATIC = "Static contact"
ZERO = "Zero"
SHIFT = "Shifted pose (noncausal)"
DECAY = np.exp(-.150/.120)
# Six leg order LF, LM, LH, RF, RM, RH. Dimensions in mm from the df3dPostProcessing templates.
COXA = np.array([[.35, .27, .4], [0., .125, 0.], [-.215, .087, -.073]]*2)
COXA[3:, 1] *= -1
LENGTH = np.array([[.425, .706, .518, .663], [.182, .783, .668, .695], [.199, .836, .685, .795]]*2)


def feet(angles, *, legacy):
    """Propagate the seven measured rotations along each chain. Return estimated tips in mm.

    The earlier df3d template locates LF at negative y and stores middle/hind roll
    relative to a different neutral pose. Keep the original native coordinates.
    """
    if angles.ndim != 3 or angles.shape[1:] != (6, 7) or not len(angles) or not np.isfinite(angles).all():
        raise ValueError("Expected finite frames of six legs with seven angles each.")
    yaw, pitch, roll, flex, twist, knee, ankle = angles.transpose(2, 0, 1)
    anchors, lengths = COXA.copy(), LENGTH.copy()
    if legacy:
        anchors[::3] = [[.345, .216, .327], [.345, -.216, .327]]
        anchors[:, 1] *= -1
        lengths[::3, 0] = .352
        roll = roll*np.array([1, -1, -1, 1, 1, 1]) + np.pi/2*np.array([0, -1, -1, 0, 1, 1])
    coxa, femur, tibia, tarsus = lengths.T
    # Work from the distal segments back to the thorax, using extrinsic z, y, x rotations.
    x = -tibia*np.sin(knee)-tarsus*np.sin(knee+ankle)
    z = -femur-tibia*np.cos(knee)-tarsus*np.cos(knee+ankle)
    x, y = x*np.cos(twist), x*np.sin(twist)
    c, s = np.cos(flex), np.sin(flex)
    x, z = x*c+z*s, z*c-x*s-coxa
    c, s = np.cos(roll), np.sin(roll)
    x, y = x*c-y*s, x*s+y*c
    c, s = np.cos(pitch), np.sin(pitch)
    x, z = x*c+z*s, z*c-x*s
    c, s = np.cos(yaw), np.sin(yaw)
    return anchors + np.stack((x, y*c-z*s, y*s+z*c), axis=2)


def difference(x):
    return np.diff(x, axis=0, prepend=x[:1])


def support_weight(claw, velocity, hz, *, flat=False):
    x, y, z = claw.transpose(2, 0, 1)
    # Low feet on a spherical treadmill, moving backwards relative to the fly, are likely loaded.
    height = z if flat else z+(x*x+y*y)/10.
    width = hz//2
    floor = minimum_filter1d(height, width, axis=0, origin=(width-1)//2, mode="nearest")
    support = np.exp(-(height-floor)/.15)
    support[z > -.4] = 0.
    support = np.minimum(support, support[np.maximum(np.arange(len(x))-1, 0)])
    support *= np.exp(-np.maximum(velocity[:, :, 0], 0.)/5.)
    return support


def signals(claw, knee, hz, *, quality=True, short=False, flat=False):
    """Current support rotation, signed foreleg recovery motion and placement. No ball data."""
    if (hz not in (20, 30, 100) or claw.ndim != 3 or claw.shape[1:] != (6, 3)
            or len(claw) < (11 if short and hz == 100 else 2*hz) or knee.shape != claw.shape[:2]
            or not np.isfinite(claw).all() or not np.isfinite(knee).all()):
        raise ValueError("Expected synchronized finite tips and knee angles on a supported clock.")
    x, y, z = claw.transpose(2, 0, 1)
    delta = difference(claw)
    velocity = hz*delta
    support = support_weight(claw, velocity, hz, flat=flat)
    motion = abs(difference(knee))
    jump = motion > 1. if quality else np.zeros_like(motion, dtype=bool)
    reliability = smooth(jump.astype(float), .25, hz)
    support[jump] = 0.
    turn, spread = joint_motion.rotation((claw-.5*delta)[:, :, :2], velocity[:, :, :2], support)
    turn = np.clip(turn, -720., 720.)*np.minimum(spread/1.5, 1.)
    # Suppress grooming and repeated tracking discontinuities in the anticipatory cues.
    movement = np.tanh(hz*motion/15.)*np.clip(1.-reliability/.2, 0., 1.)
    locomotion = smooth(movement[:, [1, 2, 4, 5]].mean(1), .08, hz)
    gate = np.minimum(1., 3*locomotion)*np.clip((.18-reliability.max(1))/.10, 0., 1.)
    # Elevated and supporting feet move in opposite directions over a step.
    lift = np.clip((z-smooth(z, .15, hz))/.2, -1., 1.)
    lateral = -lift*np.clip(velocity[:, :, 1], -30., 30.)*(~jump)
    recovery = np.degrees(lateral[:, [0, 3]].mean(1)/1.5)*gate
    midline = y[:, [0, 3]].mean(1)
    placement = np.degrees((smooth(midline, 1., hz)-midline)/(1.5*.15))*gate
    return turn, recovery, placement, jump


def impulse(graph, hz, channel, *, recurrent=True, tau=.012):
    """Normalized signed DNa channel in the BANC leg circuit with fast muscle activation."""
    if hz not in (20, 30, 100) or channel not in (0, 1) or not np.isfinite(tau) or tau < 0:
        raise ValueError("Invalid sampling rate, descending channel or activation time.")
    model = cord.Cord(graph, recurrent=recurrent)
    hz_inner = 200 if hz == 100 else 180
    dt = 1./hz_inner
    onset = np.eye(3)[channel]
    alpha = -np.expm1(-dt/tau) if tau else 1.
    state = np.zeros(6)
    response = np.zeros((int(np.ceil(2.5*hz)), 6))
    for i in range(len(response)):
        for _ in range(hz_inner//hz):
            model.integrate(onset*(i == 0), dt)
            state += alpha*(model.legs-state)
        response[i] = state
    response[:, :3] *= -1
    response /= model.gains[channel]
    if not np.isclose(response.sum(), 1., rtol=0., atol=1.e-9):
        raise ValueError("Incomplete motor response.")
    return response.sum(1)


def kernels(hz):
    graph = cord.load()
    def mixed(**kwargs):
        return (2*impulse(graph, hz, 1, **kwargs)+impulse(graph, hz, 0, **kwargs))/3
    return {"mixed": mixed(), "cut": mixed(recurrent=False), "neural": mixed(tau=0.),
            "a1": impulse(graph, hz, 0), "a2": impulse(graph, hz, 1)}


def forecast(claw, knee, hz, bank, *, short=False):
    """Causal camera replay, except the explicitly marked circular control."""
    contact, swing, pose, jumps = signals(claw, knee, hz, short=short)
    speed = .5*(contact+swing)
    command = speed+pose
    def route(x, name="mixed"):
        return DECAY*lfilter(bank[name], [1.], x)
    dynamic = route(command)
    unfiltered = signals(claw, knee, hz, quality=False, short=short)[:3]
    return {
        ZERO: np.zeros_like(contact),
        STATIC: DECAY*command,
        DYNAMIC: dynamic,
        "Contact alone": route(contact),
        "No placement": route(speed),
        "No recovery": route(contact+pose),
        "No contact": route(swing+pose),
        "No jump guard": route(.5*(unfiltered[0]+unfiltered[1])+unfiltered[2]),
        "No recurrence": route(command, "cut"),
        "No activation lag": route(command, "neural"),
        "DNa01 route": route(command, "a1"),
        "DNa02 route": route(command, "a2"),
        "Steady cord with activation": DECAY*smooth(command, .012, hz),
        "Simple 20 ms filter": DECAY*smooth(command, .02, hz),
        "Unattenuated dynamics": dynamic/DECAY,
        "Instant support rotation": contact,
        SHIFT: np.roll(dynamic, len(dynamic)//2),
    }, jumps
