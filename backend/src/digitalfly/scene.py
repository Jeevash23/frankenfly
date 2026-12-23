"""Predict turning from recent leg support and location in a circular arena. See SCENE-PLAN.md."""
import json

import numpy as np

from digitalfly import forecast_controls as controls
from digitalfly import consistency, foothold, social_data, social_pose as pose, steering, travel

PLAN = social_data.PLAN.with_name("SCENE-PLAN.md")
MANIFEST = social_data.MANIFEST.with_name("scene-downloads.json")
CONTROLS = PLAN.with_name("SCENE-CONTROLS.md")
LOCK = PLAN.with_name("SCENE-FORECASTS.json")
SPLITS = {"usertrain": (69, 3545746)}
SLOTS = 10
RADIUS = 26.689
DYNAMIC = "Wall and dynamic legs"
STATIC = "Wall and static legs"
WALL = "Wall alone"
MEASURED = "Wall and tapered yaw"
MIX = "Wall and dynamic blend"
SIMPLE = "Wall and static blend"
REVERSE = "Reversed wall"
DIRECT = "Wall and direct filter"
TWO = "Wall and two terms"
REDUCED = "Wall and 80% static"
AVERAGE = "Wall and 40 ms static"
SIGN = "Wall and dynamic direction"
SIZE = "Wall and dynamic size"
PRIMARY_REFS = (pose.ZERO, STATIC)
POINTS = (pose.ZERO, STATIC, DYNAMIC, WALL, consistency.STATIC, consistency.DYNAMIC, pose.TAPER,
          MEASURED, MIX, SIMPLE, REVERSE, DIRECT, TWO, REDUCED, AVERAGE, SIGN, SIZE)


def location(position, axis, velocity):
    """All rows refer to the current cutoff. Position, axis and displacement velocity in arena axes."""
    if (position.ndim != 2 or position.shape[1] != 2 or not len(position)
            or not all(a.shape == position.shape and np.isfinite(a).all() for a in (position, axis, velocity))
            or np.any(pose.norm(axis) == 0.)):
        raise ValueError("Expected a finite position, nonzero heading and velocity for every cutoff.")
    radius = pose.norm(position)
    normal = position/np.maximum(.01, radius[:, None])
    forward = axis/pose.norm(axis)[:, None]
    return dict(radius=radius, speed=pose.norm(velocity), outward=(normal*forward).sum(1),
                bearing=pose.cross(normal, forward), radial=(normal*velocity).sum(1),
                tangential=pose.cross(normal, velocity))


def boundary(state):
    speed, radius = state["speed"], state["radius"]
    proximity = np.clip((radius+.15*state["radial"]-(RADIUS-8.))/4., 0., 1.)
    bearing = np.clip(speed/5., 0., 1.)*np.clip(1.5*state["outward"], 0., 1.)*np.clip(3.*state["bearing"], -1., 1.)
    angular = np.minimum(60., abs(np.degrees(state["tangential"]/np.maximum(1., radius))))
    return proximity*bearing*(30.+.5*angular)


def prepare(position, axis, antenna, feet, bank):
    """Match the earlier leg-only replay, including resets, uncertainty history and speed taper."""
    raw = consistency.prepare(position, axis, antenna, feet, bank)
    t = raw["time"]
    state = location(position[t], axis[t], 10.*(position[t]-position[t-pose.STEP]))
    # Keep the previous speed's order of multiplication for bitwise replay of the measured control.
    state["speed"] = raw["speed"]
    wall = boundary(state)
    d, s, yaw = (raw[k] for k in (consistency.DYNAMIC, consistency.STATIC, pose.TAPER))
    # At this stage there is one continuous segment. Its first 39 support estimates predate cutoff one.
    rotation = raw["history"][39:]
    if rotation.shape != t.shape:
        raise ValueError("Unexpected prefix for the 40 ms support control.")
    average = raw["consistency"]*travel.taper(raw["inferred"])*(foothold.DECAY*rotation)
    points = {SIGN: wall+np.sign(d)*abs(s), SIZE: wall+np.sign(s)*abs(d),
              REDUCED: wall+.8*s, AVERAGE: wall+average, DYNAMIC: wall+d, STATIC: wall+s, WALL: wall, MEASURED: wall+yaw,
              MIX: wall+.5*(yaw+d), SIMPLE: wall+.5*(yaw+s), REVERSE: d-wall,
              DIRECT: wall+raw[pose.DIRECT], TWO: wall+raw[pose.TWO]}
    keep = ("time", "history", "recent", "inferred", "consistency", pose.ZERO, consistency.STATIC,
            consistency.DYNAMIC, pose.TAPER, pose.DIRECT, pose.TWO)
    return {**{k: raw[k] for k in keep}, **state, **points, "gain": np.clip(.3+.7*state["speed"], .3, 1.3)}


def inputs(folder):
    verified = social_data.check_inputs(folder, splits=SPLITS, plan=PLAN, manifest=MANIFEST)
    return dict(**verified, controls=steering.digest(CONTROLS), first=steering.digest(social_data.LOCK), second=steering.digest(consistency.LOCK))


def forecasts(folder):
    previous = set(json.loads(social_data.LOCK.read_text())["records"])
    previous.update(json.loads(consistency.LOCK.read_text())["records"])
    yield from social_data.forecasts(folder, splits=SPLITS, previous=previous, predictor=prepare, slots=SLOTS)


def verified(folder):
    locked = json.loads(LOCK.read_text())
    if dict(**inputs(folder), records=locked["records"]) != locked:
        raise ValueError("Unexpected arena protocol, cohort, input fingerprint or graph.")
    seen = set()
    for name, meta, series, video in forecasts(folder):
        if name in seen or locked["records"].get(name) != meta:
            raise ValueError(f"Unexpected cutoff or arena prediction for {name}.")
        seen.add(name)
        values = social_data.target(video, series)
        if panel := controls.current():
            panel.consume(meta["split"], name, values[0], series[DYNAMIC], offset=series[WALL])
        yield name, meta, series, values
    if seen != set(locked["records"]):
        raise ValueError("Incomplete arena study.")
