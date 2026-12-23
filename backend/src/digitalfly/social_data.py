"""Validated, read-only slices of FlyMABe v3. Separate clock and forecast preparation from scoring."""
import json
from pathlib import Path
import re

import numpy as np

from digitalfly import forecast_controls as controls
from digitalfly import phase, social_pose as pose, steering, synchronized
from digitalfly.neural import cord

PLAN = phase.PLAN.with_name("SOCIAL-PLAN.md")
LOCK = PLAN.with_name("SOCIAL-FORECASTS.json")
MANIFEST = synchronized.MANIFEST.with_name("social-downloads.json")
SPLITS = {"test1": (21, 1054376), "test2": (27, 1396758)}
INPUTS = ("expdirs", "kpnames", "ids", "frames", "videoidx")
SLICES = {"thorax": (5, 8), "antenna": (2, 3), "tips": (13, 19)}
IDENTITY = ("antennae_midpoint", "left_front_thorax", "right_front_thorax", "base_thorax",
            "right_front_leg_tip", "right_middle_leg_tip", "right_back_leg_tip",
            "left_back_leg_tip", "left_middle_leg_tip", "left_front_leg_tip")


def check_inputs(folder, *, manifest=MANIFEST, plan=PLAN, splits=SPLITS):
    """Only use the expected ranges and names from the pinned manifest."""
    records = json.loads(manifest.read_text())
    expected = {f"mabe-{split}-{key}.npy" for split in splits for key in INPUTS}
    expected.update(f"mabe-{split}-{key}.bin" for split in splits for key in SLICES)
    if len(records) != len(expected) or {r["name"] for r in records} != expected:
        raise ValueError("Incomplete FlyMABe range manifest.")
    for r in records:
        path = Path(folder)/r["name"]
        if not path.is_file() or path.stat().st_size != r["bytes"] or steering.digest(path) != r["sha256"]:
            cohort = manifest.stem.removesuffix("-downloads")+"-test"
            raise ValueError(f"Missing or mismatched {path.name}. Use scripts/fetch_recording.py --cohort {cohort}.")
    return dict(plan=steering.digest(plan), manifest=steering.digest(manifest), graph=cord.SHA,
                inputs={r["name"]: r["sha256"] for r in records})


def arrays(folder, split, *, splits=SPLITS, slots=11):
    number, length = splits[split]
    def path(name):
        return Path(folder)/f"mabe-{split}-{name}"
    data = {k: np.load(path(k+".npy"), mmap_mode="r", allow_pickle=False) for k in INPUTS}
    kp = data["kpnames"]
    if (kp.shape != (21,) or tuple(kp[[2, 5, 6, 7, 13, 14, 15, 16, 17, 18]]) != IDENTITY
            or data["expdirs"].shape != (number,) or data["ids"].shape != (length, slots)
            or data["frames"].shape != (length, 1) or data["videoidx"].shape != (length, 1)):
        raise ValueError("Unexpected recording geometry, clock or landmark names.")
    for k, (start, stop) in SLICES.items():
        data[k] = np.memmap(path(k+".bin"), mode="r", dtype="<f4", shape=(stop-start, 2, length, slots))
    return data


def videos(data):
    """Never join cameras, acquisition dates or videos."""
    v, t = data["videoidx"].ravel(), data["frames"].ravel()
    cut = np.r_[0, np.flatnonzero(np.diff(v))+1, len(v)]
    if (len(cut) != len(data["expdirs"])+1 or not np.array_equal(v[cut[:-1]], np.arange(len(cut)-1))
            or not np.isfinite(t).all() or not np.issubdtype(t.dtype, np.integer)):
        raise ValueError("Unexpected FlyMABe video order or clock.")
    for i, (a, b) in enumerate(zip(cut, cut[1:])):
        name = Path(data["expdirs"][i]).name
        stamp = re.search(r"_(\d{8})T\d{6}$", name)
        if stamp is None or np.any(np.diff(t[a:b]) <= 0):
            raise ValueError("Unidentified acquisition or non-increasing frame numbers.")
        video = {k: data[k][:, :, a:b] for k in SLICES}
        video.update(ids=data["ids"][a:b], frames=t[a:b])
        yield name, stamp[1], video


def geometry(video, index, slot):
    """Source landmark axes are (keypoint, xy, video frame, slot)."""
    left, right, base = video["thorax"][:, :, index, slot].astype(float)
    front = (left+right)/2.
    head = video["antenna"][0][:, index, slot].astype(float)
    return ((base+front)/2.).T, (front-base).T, (head-base).T


def segments(ids, frames, valid):
    """Yield complete runs of the same tracked identity and consecutive clock ticks."""
    if ids.ndim != 1 or not len(ids) or not ids.shape == frames.shape == valid.shape or valid.dtype != bool:
        raise ValueError("Expected a slot clock, identity and validity mask.")
    active = (ids >= 0) & valid
    split = (np.diff(frames) != 1) | (ids[1:] != ids[:-1]) | (active[1:] != active[:-1])
    edge = np.r_[0, np.flatnonzero(split)+1, len(active)]
    for a, b in zip(edge, edge[1:]):
        if active[a] and b-a >= pose.MINIMUM:
            yield slice(a, b)


def prepare(video, bank, *, predictor=pose.prepare):
    """Forecast one video at a time. A slot switch or missing measurement resets the full history."""
    pieces = []
    for slot, ids in enumerate(video["ids"].T):
        if not (ids >= 0).any():
            continue
        pos, axis, antenna = geometry(video, slice(None), slot)
        tips = video["tips"][:, :, :, slot].transpose(2, 0, 1).astype(float)
        valid = (np.isfinite(pos).all(1) & np.isfinite(axis).all(1) & np.isfinite(antenna).all(1)
                 & np.isfinite(tips).all((1, 2)) & (pose.norm(axis) > 0.) & (pose.norm(antenna) > 0.))
        for run in segments(ids, video["frames"], valid):
            part = predictor(pos[run], axis[run], antenna[run], tips[run], bank)
            t = part["time"]
            part.update(column=np.full_like(t, len(pieces)), slot=np.full_like(t, slot),
                        index=run.start+t, identity=ids[run][t])
            pieces.append(part)
    if not pieces:
        raise ValueError("Video has no complete tracked windows.")
    return {k: np.concatenate([p[k] for p in pieces]) for k in pieces[0]}


def audit(data):
    """Use one fingerprint per named array, with floating quantities rounded to 1e-6 for portability."""
    if not all(np.isfinite(v).all() for v in data.values()):
        raise ValueError("Non-finite social forecast.")
    return {k: synchronized.fingerprint(np.round(v, 6)) for k, v in data.items()}


def target(video, data):
    """Only used after checking the stored forecast and clock hashes."""
    t = data["index"]
    slots = data["slot"]
    if np.min(t) < 0 or np.max(t)+2*pose.STEP >= len(video["frames"]):
        raise ValueError("Incomplete future interval.")
    _, start, head_start = geometry(video, t+pose.STEP, slots)
    _, end, head_end = geometry(video, t+2*pose.STEP, slots)
    return pose.yaw(start, end), pose.yaw(head_start, head_end)


def forecasts(folder, *, splits=SPLITS, previous=(), predictor=pose.prepare, slots=11):
    bank = pose.kernels()
    seen = set(previous)
    for split in splits:
        for name, day, video in videos(arrays(folder, split, splits=splits, slots=slots)):
            if name in seen:
                raise ValueError("Repeated video identifier across test sets.")
            seen.add(name)
            series = prepare(video, bank, predictor=predictor)
            meta = dict(split=split, day=day, frames=len(video["frames"]), windows=len(series["time"]),
                        tracks=int(series["column"].max()+1), ids=int(len(np.unique(series["identity"]))),
                        hashes=audit(series))
            yield name, meta, series, video


def freeze(folder):
    info = check_inputs(folder)
    info["records"] = {name: meta for name, meta, _, _ in forecasts(folder)}
    return info


def verified(folder):
    info = check_inputs(folder)
    locked = json.loads(LOCK.read_text())
    if {**info, "records": locked["records"]} != locked:
        raise ValueError("Source, graph, or protocol differs from the frozen FlyMABe replay.")
    seen = set()
    for name, meta, series, video in forecasts(folder):
        if locked["records"].get(name) != meta:
            raise ValueError(f"Changes in sampling or forecast values for {name}.")
        seen.add(name)
        values = target(video, series)
        if panel := controls.current():
            panel.consume(meta["split"], name, values[0], series[pose.DYNAMIC])
        yield name, meta, series, values
    if seen != set(locked["records"]):
        raise ValueError("Incomplete frozen video list.")
