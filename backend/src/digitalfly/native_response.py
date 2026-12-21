"""Predictions from support changes, attempted neural updates and conditional spread."""
import json

import numpy as np
from scipy.signal import lfilter

from digitalfly import forecast_controls as controls
from digitalfly import foothold, motor_paths, native_data as data, steering, synchronized
from digitalfly.native_data import CAMERA, LOCK, MANIFEST, N, PLAN, START, STEP, STOP
from digitalfly.neural import cord

ZERO = "Zero"
STATIC = "Matched static"
DYNAMIC = "Dynamic support change"
PREVIOUS = "Original dynamic"
STEADY = "Original static"
SIMPLE = "Simple 20 ms"
SLOW = "Simple 30 ms"
SIGNED = "Side update"
REVERSE = "Reversed side"
ACTIVITY = "Population update"
RECENT = "Recent measured yaw"
NO_CHANGE = "Recovery and placement"
EXACT = "Exact integration"
CUT = "No recurrence"
A1 = "DNa01 only"
A2 = "DNa02 only"
POINTS = (ZERO, STATIC, DYNAMIC, PREVIOUS, STEADY, SIMPLE, SLOW, NO_CHANGE, A1, A2, CUT, EXACT,
          SIGNED, REVERSE, ACTIVITY)
PLAIN = "Leg history"
NEURAL = "Population gain"
MOTION = "Motion gain"
PRODUCT = "Motion and population"
OLDER = "Population 1 s old"
LATE = "Population 200 ms old"
INVERSE = "Inverse population"
CIRCULAR = "Shifted population (noncausal)"
SPREADS = (PLAIN, NEURAL, MOTION, PRODUCT, OLDER, LATE, INVERSE, CIRCULAR)


def completed(camera, scans, t):
    """Require a subsequent scan start at or before cutoff before using a native measurement."""
    if (any(x.ndim != 1 or not len(x) or not np.isfinite(x).all() or np.any(np.diff(x) <= 0.)
            for x in (camera, scans, t)) or not np.issubdtype(t.dtype, np.integer)
            or t[0] < 219 or t[-1] >= len(camera)):
        raise ValueError("Invalid camera, scan or cutoff clock.")
    selected = np.searchsorted(scans, camera, side="right")-2
    if selected[t[0]-219] < 0 or camera[t[-1]] >= scans[-1]:
        raise ValueError("Insufficient native scan history or coverage.")
    return selected


def signals(camera, scans, values, image_x, t):
    """Mean log fluorescence changes in held samples, with no future interpolation."""
    if (image_x.ndim != 1 or not np.isfinite(image_x).all() or values.shape != (len(image_x), len(scans))
            or not np.isfinite(values).all()):
        raise ValueError("Misaligned population readings.")
    right = image_x >= 320
    if right.all() or not right.any():
        raise ValueError("Both sides of the image are required.")
    selected = completed(camera, scans, t)
    log = np.log(np.maximum(.01, 1.+values/100.))
    total = np.mean(log, axis=0)
    side = np.mean(log[right], axis=0)-np.mean(log[~right], axis=0)

    def change(series, lag):
        take = selected[t[:, None]-lag-np.arange(120)]
        return series[take[:, :20]].mean(1)-series[take[:, 20:]].mean(1)

    return dict(scan=selected[t], age=camera[t]-scans[selected[t]], side=change(side, 0),
                population=change(total, 0), late=change(total, 20), older=change(total, 100))


def gains(history, neural):
    """Condition scale on recent movement and fluorescence separately, preserving the signed center."""
    if (history.ndim != 2 or history.shape[1] != 20 or not np.isfinite(history).all() or not len(history)
            or any(neural[k].shape != (len(history),) or not np.isfinite(neural[k]).all()
                   for k in ("population", "late", "older"))):
        raise ValueError("Inconsistent leg or population histories.")
    size = abs(history)
    motion = np.sqrt((size[:, :5].mean(1)+10.)/(size[:, 5:].mean(1)+10.)).clip(.6, 1.5)
    pop = np.exp(neural["population"])
    return {PLAIN: np.ones_like(pop), NEURAL: pop, MOTION: motion, PRODUCT: motion*pop,
            OLDER: motion*np.exp(neural["older"]), LATE: motion*np.exp(neural["late"]),
            INVERSE: motion/pop, CIRCULAR: motion*np.roll(pop, len(pop)//2)}


def kernels():
    bank = foothold.kernels(CAMERA)
    weights, _ = motor_paths.coefficients(cord.load(), draws=1)
    bank["exact"] = motor_paths.basis(CAMERA) @ weights[0]
    return bank


def legs(claw, knee, bank, t):
    z, s, p, _ = foothold.signals(claw, knee, CAMERA)
    previous = lfilter(np.full(STEP, 1./STEP), [1.], z)
    history = previous[t[:, None]-STEP*np.arange(20)]
    change = s+p+.5*(z-previous)
    original = .5*(z+s)+p

    def respond(x, route="mixed"):
        return foothold.DECAY*lfilter(bank[route], [1.], x)[t]

    def simple(tau):
        gain = -np.expm1(-.01/tau)
        return foothold.DECAY*lfilter([gain], [1., gain-1.], change)[t]

    points = {ZERO: np.zeros(len(t)), STATIC: foothold.DECAY*change[t], DYNAMIC: respond(change),
              STEADY: foothold.DECAY*original[t], PREVIOUS: respond(original), SIMPLE: simple(.020),
              SLOW: simple(.030), NO_CHANGE: respond(s+p), A1: respond(change, "a1"), A2: respond(change, "a2"),
              CUT: respond(change, "cut"), EXACT: respond(change, "exact")}
    return dict(history=history, support=z, recovery=s, placement=p, **points)


def forecast(camera, scans, values, image_x, claw, knee, bank):
    if camera.shape != (N,) or len(claw) != N or len(knee) != N:
        raise ValueError("Incomplete native session.")
    t = np.arange(START, STOP, STEP)
    neural = signals(camera, scans, values, image_x, t)
    outputs = legs(claw, knee, bank, t)
    dynamic = outputs[DYNAMIC]
    scale = gains(outputs["history"], neural)
    adjustment = 25.*neural["side"]*np.minimum(1., abs(dynamic)/10.)
    outputs.update({SIGNED: dynamic+adjustment, REVERSE: dynamic-adjustment, ACTIVITY: dynamic*scale[NEURAL]})
    return dict(index=t, camera=camera, **neural, **outputs, **scale)


def metadata():
    return dict(graph=cord.SHA, plan=steering.digest(PLAN), manifest=steering.digest(MANIFEST))


def prepared(folder):
    bank = kernels()
    for (fly, trial), group in data.paths(folder).items():
        inputs, detail = data.read(group)
        issued = forecast(*inputs, bank)
        if not all(np.isfinite(a).all() for a in issued.values()):
            raise ValueError("Nonfinite native forecast.")
        hashes = {k: synchronized.fingerprint(np.round(a, 7)) for k, a in issued.items()}
        record = dict(fly=fly, trial=trial, windows=len(issued["index"]), hashes=hashes, **detail)
        yield f"{fly}-{trial}", record, issued


def freeze(folder):
    return dict(**metadata(), records={k: v for k, v, _ in prepared(folder)})


def verified(folder):
    """All input and prediction fingerprints must match before the first target file is opened."""
    frozen = json.loads(LOCK.read_text())
    if frozen != dict(**metadata(), records=frozen["records"]):
        raise ValueError("Native protocol, input list or graph changed.")
    records, inputs = {}, {}
    for key, meta, values in prepared(folder):
        if key in records or meta != frozen["records"].get(key):
            raise ValueError(f"Native forecasts or timing differ for {key}.")
        records[key], inputs[key] = meta, values
    if records != frozen["records"]:
        raise ValueError("Incomplete native replay.")
    for (fly, trial), group in data.paths(folder, outcomes=True).items():
        key = f"{fly}-{trial}"
        series = inputs[key]
        raw = np.loadtxt(group[".dat"], delimiter=",", usecols=(0, 6))
        y = data.measured(raw, series["camera"], series["index"])
        if panel := controls.current():
            support = series["support"]
            average = lfilter(np.full(STEP, 1./STEP), [1.], support)
            change = series["recovery"]+series["placement"]+.5*(support-average)
            panel.segment(foothold.DECAY*change, series["index"], CAMERA)
            if panel.cohort == "magnitude-test":
                panel.consume("Native sessions", key, y["future"], series[DYNAMIC])
            else:
                panel.consume("Aymanns", fly, y["future"], series[DYNAMIC],
                              block=key if panel.cohort == "native-test" else None)
        yield key, records[key], series, y, raw[:, 1]
