"""Offline antagonistic leg muscle approximation. All physical parameters are assumed."""
import numpy as np
from scipy.signal import lfilter

from digitalfly import afferents, phase

DYNAMIC = "Muscle VNC"
STATIC = "Static muscle"
ZERO = phase.ZERO
SHIFT = "Shifted calcium (noncausal)"
LOAD = [1, 2, 4, 5]
FORCE_UN = 30.0
ARM_MM = .03
TIBIA_MM = .6
TRACK_RADIUS_MM = 1.2
DRAG_UN_MM_S = .5


def smooth(x, seconds, hz):
    decay = np.exp(-1/(hz*seconds))
    return lfilter([1-decay], [1., -decay], x-x[0], axis=0)+x[0]


def calcium(contrast, hz):
    """Bounded projection of observed contrast, not an estimate of spike counts."""
    if hz not in (20, 30) or contrast.ndim != 1 or len(contrast) < 90 or not np.isfinite(contrast).all():
        raise ValueError("Expected a complete 20 or 30 Hz fluorescence trace.")
    guard = hz//10
    visible = contrast[np.maximum(0, np.arange(len(contrast))-guard)]
    center = smooth(visible, 1., hz)
    slope = smooth(np.diff(visible, prepend=visible[0])*hz, .1, hz)
    # Integrate a velocity decaying with 150 ms time constant across guard + forecast.
    horizon = .15 + guard/hz
    step = .15*(-np.expm1(-horizon/.15))*slope
    projected = visible + 30*np.tanh(step/30)
    return projected, visible, center


def tension(activation, angle, velocity):
    """Paired flexor/extensor force in microNewtons. Increasing angle denotes extension."""
    length = np.exp(-((angle-np.pi/2)/1.3)**2)
    shortening = velocity[..., None]*np.array([-1., 1.])/60.
    # Normalized shortening reduces force, lengthening adds at most 30%.
    fv = np.where(shortening >= 0, np.maximum(0., 1.-shortening)/(1.+np.maximum(shortening, 0.)),
                  1.+.3*np.tanh(-shortening))
    return FORCE_UN*activation*length[..., None]*fv


def traction(force, hz):
    """Cycle-averaged propulsive work proxy, not instantaneous signed joint torque."""
    # Assume alternating support phases can transmit either muscle's pull to the substrate.
    foot = force.sum(axis=2)*ARM_MM/TIBIA_MM
    torque = (foot[:, 0]-foot[:, 3])*TRACK_RADIUS_MM
    load = foot[:, LOAD].mean(1)/(FORCE_UN*ARM_MM/TIBIA_MM)
    return np.degrees(smooth(torque/(DRAG_UN_MM_S*(1.+load)), .08, hz))


def kernels(hz):
    return tuple(phase.normalized(h) for h in (
        afferents.kernel(hz=hz), afferents.kernel(False, hz),
        afferents.kernel(hz=hz, inhibition=False)))


def forecast(angles, contrast, bank, hz, *, capture=None):
    """All state starts afresh per trial. The explicitly marked shift alone looks ahead."""
    if contrast.shape != (len(angles),):
        raise ValueError("Expected synchronized angles and fluorescence.")
    predicted, held, center = calcium(contrast, hz)
    position, movement, proximal, cycle = phase.activity(angles, hz)
    h, cut, excitatory = bank
    angle = angles[:, :, 0]
    v = np.diff(angle, axis=0, prepend=angle[:1])*hz
    extension = .5+.5*np.tanh(v/5.)
    recruitment = np.stack((1.-extension, extension), axis=2)
    hook = movement*(1.-.4*cycle)
    # Hook suppression follows recent movement. The claw channel stays available.
    suppress = 1.-.6*smooth(movement, .08, hz)
    feedback = np.column_stack((position, hook*suppress))
    drive = .25*proximal + .75*phase.propagate(feedback, h)
    steady = .25*proximal + .75*(feedback @ h.sum(0).T)

    def mechanics(signal, *, memory=True, kinetics=True, modulate=True):
        if memory:
            signal = phase.motor_state(signal, cycle, hz)
        activation = recruitment*np.clip(signal[..., None], 0., 1.)
        if kinetics:
            activation = smooth(activation, .035, hz)
        force = tension(activation, angle, v) if modulate else FORCE_UN*activation
        return traction(force, hz)

    raw = mechanics(drive)
    walking = np.clip(3*smooth(movement[:, LOAD].mean(1), .1, hz), 0., 1.)
    # Agreement over roughly one stride reduces alternating unilateral noise.
    asymmetry = movement[:, 0]-movement[:, 3]
    coherent = abs(smooth(asymmetry, .125, hz))/(smooth(abs(asymmetry), .125, hz)+.05)
    support = walking*coherent

    def confidence(state):
        return .75+.25*np.tanh(abs(state-center)/15.)

    neural = confidence(predicted)
    gate = support*neural
    if capture is not None:
        capture.update(feedback=feedback, direct=.25*proximal, cycle=cycle, gate=gate, hz=hz,
                       angle=angle, velocity=v, recruitment=recruitment)
    full = raw*gate
    old = phase.forecast(angles, contrast, h, cut, hz)
    output = {
        ZERO: np.zeros_like(contrast), DYNAMIC: full,
        STATIC: mechanics(steady, memory=False, kinetics=False)*gate,
        "Previous static": old[phase.STATIC], "Previous phase": old[phase.DYNAMIC],
        "Steady cord with memory": mechanics(steady)*gate,
        "No inhibitory relays": mechanics(.25*proximal+.75*phase.propagate(feedback, excitatory))*gate,
        "No recurrence": mechanics(.25*proximal+.75*phase.propagate(feedback, cut))*gate,
        "No hook suppression": mechanics(.25*proximal+.75*phase.propagate(
            np.column_stack((position, hook)), h))*gate,
        "Instant muscle": mechanics(drive, kinetics=False)*gate,
        "Constant force factors": mechanics(drive, modulate=False)*gate,
        "Held calcium": raw*support*confidence(held),
        "No calcium": raw*support,
        SHIFT: raw*support*np.roll(neural, len(neural)//2),
        "Unattenuated mechanics": raw,
        "Half gain": .5*full, "Double gain": 2*full,
    }
    return output, (predicted, held)
