"""Short support updates with a causal agreement check across inferred translations."""
import json

import numpy as np
from scipy.signal import lfilter

from digitalfly import forecast_controls as controls
from digitalfly import foothold, social_data, social_pose as pose, steering, travel

PLAN = social_data.PLAN.with_name("CONSISTENCY-PLAN.md")
MANIFEST = social_data.MANIFEST.with_name("consistency-downloads.json")
LOCK = PLAN.with_name("CONSISTENCY-FORECASTS.json")
SPLITS = {"testtrain": (33, 1662647)}
DYNAMIC = "Dynamic 20 ms"
STATIC = "Static 20 ms"
OLD_STATIC = "Previous static 100 ms"
OLD_DYNAMIC = "Previous dynamic 100 ms"
LONG = "Consistent static 100 ms"
RAW = "Dynamic without consistency"
RAW_STATIC = "Static without consistency"
SIDE = "Dynamic with lateral motion"
PRIMARY_REFS = (pose.ZERO, STATIC)
POINTS = (pose.ZERO, STATIC, DYNAMIC, OLD_STATIC, OLD_DYNAMIC, LONG, RAW_STATIC, RAW, pose.DIRECT, pose.TWO,
          SIDE, pose.TAPER)


def smooth(signal, n):
    return lfilter(np.full(n, 1./n), [1.], signal, axis=0)


def movement(velocity):
    """A value of one requires unchanged velocity. Opposing translations cancel before squaring."""
    if velocity.ndim != 2 or velocity.shape[1] != 2 or not len(velocity) or not np.isfinite(velocity).all():
        raise ValueError("Need a finite planar velocity trace.")
    speed = pose.norm(smooth(velocity, pose.BIN))
    power = smooth((velocity**2).sum(1), pose.BIN)
    return speed, np.clip(speed**2/np.maximum(power, 1.e-10), 0., 1.)


def leg_signals(local, bank):
    n = len(local)//pose.BLOCK
    if len(local) < pose.MINIMUM or local.shape[1:] != (6, 2):
        raise ValueError("Insufficient 150 Hz foot history.")
    turn, velocity = pose.ground(local[:n*pose.BLOCK].reshape(n, pose.BLOCK, 6, 2).mean(1))
    i = np.arange(pose.WARM, n-2*pose.BIN, pose.BIN)
    speed, consistency = movement(velocity)
    gate = travel.taper(speed[i])
    gain = gate*consistency[i]
    long = smooth(turn, pose.BIN)
    def filtered(command, channel=pose.DYNAMIC):
        return lfilter(bank[channel], [1.], foothold.DECAY*command)[i]
    if panel := controls.current():
        panel.segment(foothold.DECAY*turn, i, pose.HZ, gain)
    core = filtered(turn)
    lateral = np.degrees(velocity[:, 1]/1.5)
    points = {
        pose.ZERO: np.zeros(len(i)), STATIC: gain*(foothold.DECAY*turn[i]), DYNAMIC: gain*core,
        OLD_STATIC: gate*(foothold.DECAY*long[i]), OLD_DYNAMIC: gate*filtered(long),
        LONG: gain*(foothold.DECAY*long[i]), RAW_STATIC: gate*(foothold.DECAY*turn[i]), RAW: gate*core,
        pose.DIRECT: gain*filtered(turn, pose.DIRECT), pose.TWO: gain*filtered(turn, pose.TWO),
        SIDE: gain*filtered(.5*(turn+lateral)),
    }
    prefix = slice(pose.BIN, i[-1]+1, pose.BIN)
    return dict(time=i*pose.BLOCK+pose.BLOCK-1, history=smooth(turn, 2)[prefix], long=long[prefix],
                consistency=consistency[i], inferred=speed[i], **points)


def prepare(position, axis, antenna, feet, bank):
    item = leg_signals(pose.relative(position, axis, feet), bank)
    t = item["time"]
    v = 10.*pose.norm(position[t]-position[t-pose.STEP])
    x = pose.yaw(axis[t-pose.STEP], axis[t])
    item.update(speed=v, recent=x)
    item[pose.TAPER] = travel.taper(v)*foothold.DECAY*x
    return item


def inputs(folder):
    sources = social_data.check_inputs(folder, splits=SPLITS, plan=PLAN, manifest=MANIFEST)
    return dict(**sources, previous=steering.digest(social_data.LOCK))


def forecasts(folder):
    previous = json.loads(social_data.LOCK.read_text())["records"]
    yield from social_data.forecasts(folder, splits=SPLITS, previous=previous, predictor=prepare)


def freeze(folder):
    return dict(**inputs(folder), records={name: meta for name, meta, _, _ in forecasts(folder)})


def verified(folder):
    locked = json.loads(LOCK.read_text())
    if dict(**inputs(folder), records=locked["records"]) != locked:
        raise ValueError("Changed source, plan, graph or development cohort.")
    seen = set()
    for name, meta, series, video in forecasts(folder):
        if locked["records"].get(name) != meta:
            raise ValueError(f"Changed short forecasts or clocks for {name}.")
        seen.add(name)
        values = social_data.target(video, series)[0]
        if panel := controls.current():
            panel.consume(meta["split"], name, values, series[DYNAMIC])
        yield name, meta, series, values
    if seen != set(locked["records"]):
        raise ValueError("Incomplete consistency cohort.")
