"""Batched replay of the two wiring-dependent primary rows in the Chen sensory studies."""
import numpy as np

from digitalfly import muscle, phase


def _leg_response(state, data, dynamic):
    # Time, draw, leg. The original functions operate on the same axes after moving draws last.
    if dynamic:
        state = phase.motor_state(state, data["cycle"], data["hz"])
    gate = data["gate"][:, None]
    if "recruitment" not in data:
        return phase.command(state.transpose(0, 2, 1), gate)
    activation = data["recruitment"][:, None]*np.clip(state[..., None], 0., 1.)
    if dynamic:
        activation = muscle.smooth(activation, .035, data["hz"])
    force = muscle.tension(activation, data["angle"][:, None], data["velocity"][:, None])
    return muscle.traction(force.transpose(0, 2, 3, 1), data["hz"])*gate


def replay(data, kernels, agreement):
    """Exact FIR application by matrix multiplication. Block draws to cap muscle-state memory."""
    x = data["feedback"]
    count, length, pools, channels = kernels.shape
    segments = np.lib.stride_tricks.sliding_window_view(np.pad(x, ((length-1, 0), (0, 0))), length, axis=0)
    history = segments[:, :, ::-1].reshape(len(x), channels*length)
    predictions = np.empty((2, len(x), count))
    width = max(1, 400_000//len(x))
    for start in range(0, count, width):
        batch = slice(start, start+width)
        h = kernels[batch]
        filters = h.transpose(0, 2, 3, 1).reshape(-1, channels*length)
        steady = h.sum(axis=1).reshape(-1, channels)
        for j, (features, weights) in enumerate(((history, filters), (x, steady))):
            contribution = (features @ weights.T).reshape(len(x), -1, pools)
            drive = data["direct"][:, None]+.75*contribution
            p = _leg_response(drive, data, j == 0)
            if agreement:
                p = np.where(p*data["direction"][:, None] > 0., p, 0.)
            predictions[j, :, batch] = p
    return predictions


def score(panel, unit, key, index, y, original):
    data = panel.inputs.pop(key)
    kernels = panel.bank.afferent(data["hz"])
    pair = replay(data, kernels, panel.cohort == "phase-agreement")
    model = muscle if panel.cohort == "muscle-test" else phase
    for label, forecasts in zip((model.DYNAMIC, model.STATIC), pair):
        panel.record(label, unit, y, original[label][index], forecasts[index])
