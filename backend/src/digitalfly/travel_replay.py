"""Prepare two independent overground tests from locally supplied, checksum-pinned HDF5."""
from collections import Counter
import json

import numpy as np

from digitalfly import forecast_controls as controls
from digitalfly import foothold, overground as run, phase, steering, travel
from digitalfly.foothold import DYNAMIC, STATIC, ZERO

PLAN = run.PLAN.with_name("TRAVEL-PLAN.md")
LOCK = PLAN.with_name("TRAVEL-FORECASTS.json")
PAIR = "Full_courtship_dataset.h5"
STAIR = "Stairs_dataset.h5"
SOURCES = {
    PAIR: (1241393484, "5858daa62592ac23e95f8ac31b745d01fd2440fe6de58315f555302a0305021d"),
    STAIR: (71121574, "422b443cabaeb0570dae6074d1210c0ba6a02ac85847bf089d27af698d21b909"),
}
LIMBS = np.array([[13, 14, 15, 18], [26, 27, 28, 31], [38, 39, 40, 43],
                  [20, 21, 22, 25], [32, 33, 34, 37], [44, 45, 46, 49]])
REQUIRED = np.r_[:4, LIMBS.ravel()]
# Columns in the per-window index that is hashed with the forecasts.
TRACK, END, BOUT, SEX, STRICT, BOTH = range(6)


def read(path):
    size, sha = SOURCES[path.name]
    if not path.is_file() or path.stat().st_size != size or steering.digest(path) != sha:
        raise ValueError(f"Expected the original local {path.name}. See docs/OVERGROUND.md.")
    try:
        import h5py
    except ImportError as exc:
        raise ValueError("The travel replay needs ./scripts/setup.sh --with nwb.") from exc
    return h5py.File(path, "r")


def descriptors(data, stairs):
    info = data["info"]
    starts, stops = info["start_frames"][:], info["end_frames"][:]
    if stairs:
        names = [info["kp_names"][str(i)][()].decode() for i in range(50)]
        expected = [[f"{leg}_{joint}" for joint in run.JOINTS] for leg in run.LEGS]
        if (len(starts) != 17 or len({v[()] for v in info["fly_ids"].values()}) != 1
                or np.asarray(names)[LIMBS].tolist() != expected):
            raise ValueError("Unexpected stairs layout.")
        for j, n in enumerate(info["clip_lengths"][:]):
            yield j, int(n), 0, "Stairs", j, 0, bool(n == stops[j]-starts[j]+1), True
        return
    lengths, keys = data["clip_lengths"][:], info["bout_keys"][:]
    ids, units, sexes = (info[k][:] for k in ("fly_ids", "fly_uid", "sex"))
    _, pairs = np.unique(ids, return_inverse=True)
    _, bouts = np.unique(keys, return_inverse=True)
    if (data.attrs["source_hz"] != 800 or len(lengths) != 369 or len(set(ids)) != 13
            or len(set(units)) != 26 or set(sexes) != {b"male", b"female"}
            or not np.array_equal(stops-starts, lengths)):
        raise ValueError("Unexpected pair clock or identities.")
    last = {}
    for j in np.lexsort((starts, units)):
        number = int(j)
        unit = units[j]
        trim = max(0, int(last.get(unit, 0)-starts[j]))
        last[unit] = max(last.get(unit, 0), int(stops[j]))
        yield (number, int(lengths[j]), trim, f"Pair-{pairs[j]+1:02}", int(bouts[j]),
               int(sexes[j] == b"male"), True, bool(info["status"][j] == b"ok"))


def upright(pts, t):
    """Gate each planar estimate from its trailing 88 frames, including the cutoff."""
    a, b = pts[:, 2]-pts[:, 1], pts[:, 3]-pts[:, 0]
    axis = np.cross(a, b)
    height = np.median(pts[:, LIMBS[:, 3], 2]-pts[:, :1, 2], axis=1)
    good = (height <= -.075) & (axis[:, 2] > .6*run.norm(axis))
    if t.min() < 87 or t.max() >= len(pts):
        raise ValueError("Insufficient posture history.")
    return good[t[:, None]+np.arange(-87, 1)].all(1), bool(good.all())


def prepare(pts, bank, stairs, *, unit=None):
    if not np.isfinite(pts[:, REQUIRED]).all():
        return None, "nonfinite input"
    legs = pts[:, LIMBS[:, :3]]
    if (np.min(run.norm(pts[:, 3, :2]-pts[:, 0, :2])) < 1.e-6
            or np.min(run.norm(np.diff(legs, axis=2))) < 1.e-4):
        return None, "degenerate input"
    length = (len(pts)-run.LOOKAHEAD)//run.BLOCK*run.BLOCK
    x = np.zeros((length, 50, 3))
    x[:, REQUIRED] = pts[:length, REQUIRED]
    tip, knee = run.body_inputs(x, LIMBS)
    p, _ = foothold.forecast(tip, knee, 100, bank, short=True)
    rot = p["Instant support rotation"]
    speed = travel.forward(tip, knee, rot, 100)
    averaged = travel.recent(rot, 100)
    updated = travel.gate(p[DYNAMIC], p[STATIC], averaged, speed)
    updated.update({k: p[k] for k in (DYNAMIC, STATIC, ZERO)})
    updated[run.CURRENT] = averaged
    at = np.arange(run.WARM, len(tip))
    t = (at+1)*run.BLOCK-1
    keep, strict = (np.ones(len(t), dtype=bool), True) if stairs else upright(pts, t)
    if not keep.any():
        return None, "no upright windows"
    if unit is not None and not stairs and (panel := controls.current()):
        panel.segment(p[STATIC], at[keep], 100, key=unit)
    return (t[keep], strict, {k: v[at[keep]] for k, v in updated.items()}, int((~keep).sum())), None


def cohort(data, stairs, bank):
    counts, by_unit = Counter(), {}
    for j, n, skip, key, bout, male, clean, ok in descriptors(data, stairs):
        ds = data[f"bout_{j:03}"]["kp_data"]
        if ds.shape != (n, 150):
            raise ValueError("Unexpected track length.")
        counts["tracks"] += 1
        counts["trimmed frames"] += skip
        if not ok:
            counts["source quality"] += 1
            continue
        if n-skip < run.MINIMUM:
            counts["short"] += 1
            continue
        pts = ds[skip:].astype(float).reshape(-1, 50, 3)
        result, exclusion = prepare(pts, bank, stairs, unit=key)
        if exclusion:
            counts[exclusion] += 1
            continue
        t, strict, selected, dropped = result
        counts["admitted"] += 1
        counts["nonupright windows in admitted tracks"] += dropped
        counts["windows"] += len(t)
        clock = np.zeros((len(t), 6), dtype=int)
        clock[:, TRACK], clock[:, END], clock[:, BOUT] = j, t+skip, bout
        clock[:, SEX], clock[:, STRICT] = male, int(clean and strict)
        selected[travel.CLOCK] = clock
        by_unit.setdefault(key, []).append(selected)
    results = run.concatenate(by_unit)
    if not stairs:
        for row in results.values():
            clock = row[travel.CLOCK]
            for b in np.unique(clock[:, BOUT]):
                which = clock[:, BOUT] == b
                clock[which, BOTH] = int(len(np.unique(clock[which, SEX])) == 2)
    return results, dict(counts)


def freeze(folder):
    series, audit = {}, {}
    bank = foothold.kernels(100)
    for name in SOURCES:
        with read(folder/name) as data:
            values, info = cohort(data, name == STAIR, bank)
        series.update(values)
        audit[name] = info
    if not series or "Stairs" not in series:
        raise ValueError("Incomplete travel sample.")
    return series, dict(plan=steering.digest(PLAN), graph=foothold.cord.SHA, audit=audit,
                        sources={name: values[1] for name, values in SOURCES.items()},
                        sizes={k: len(x[travel.CLOCK]) for k, x in series.items()}, hashes=phase.hashes(series))


def targets(folder, series, meta):
    if (json.loads(LOCK.read_text()) != meta or steering.digest(PLAN) != meta["plan"]
            or meta["graph"] != foothold.cord.SHA or phase.hashes(series) != meta["hashes"]
            or any(a.shape != ((meta["sizes"][key], 6) if k == travel.CLOCK else (meta["sizes"][key],))
                   for key, part in series.items() for k, a in part.items())):
        raise ValueError("Travel forecasts changed. Refusing to decode future heading.")
    by_unit = {}
    for name in SOURCES:
        with read(folder/name) as data:
            for key, x in series.items():
                if (name == STAIR) != (key == "Stairs"):
                    continue
                index = x[travel.CLOCK]
                pieces = []
                order = []
                for j in dict.fromkeys(index[:, TRACK]):
                    use = np.flatnonzero(index[:, TRACK] == j)
                    order.extend(use)
                    clock = index[use, END]
                    pts = data[f"bout_{j:03}"]["kp_data"][:, :12].astype(float).reshape(-1, 4, 3)[:, :, :2]
                    r = run.responses(pts, clock)
                    r["speed"] = travel.measured_speed(pts, clock)
                    pieces.append(r)
                if not np.array_equal(order, np.arange(len(index))):
                    raise ValueError("Interleaved track order.")
                by_unit[key] = pieces
    targets = run.concatenate(by_unit)
    if (panel := controls.current()) and panel.cohort == "travel-test":
        for key, values in targets.items():
            if key != "Stairs":
                x = series[key]
                panel.consume("Pairs", key, values["primary"], x[travel.GATED], key=key,
                              gain=travel.fraction(x[travel.TRANSLATION]))
    return targets
