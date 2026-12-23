"""Preset movement matches and neural updates. The source table is indexed in 100 ms bins."""
import json
import numpy as np

from digitalfly import foothold, steering, synchronized, voltage_data as data
from digitalfly.voltage_data import FLY, FORWARD, RUN, TIME, VM, YAW

SIGNS = {"DopaMeander": 1, "MDN": -1}
FORWARD_NAMES = ("Zero forward", "Persistent forward", "Updated forward", "Older forward")
YAW_NAMES = ("Zero yaw", "Decayed yaw", "Updated yaw", "Older yaw")
CHANNELS = {"voltage": VM, "events3": data.LOW, "events6": data.MIDDLE, "events9": data.HIGH}


def cutoffs(table):
    """One-second matched epochs and all point-forecast bins, each with its own complete history."""
    if table.ndim != 2 or table.shape[1] != 9 or not len(table) or not np.isfinite(table).all():
        raise ValueError("Require a finite FlyID and motion table.")
    run, t = table[:, RUN], table[:, TIME]
    restart = np.r_[True, run[1:] != run[:-1]]
    if (np.any(table[:, :3] % 1) or np.any(np.diff(run) < 0) or np.any(t[restart] != 0)
            or np.any(np.diff(t)[~restart[1:]] != 1) or np.any(np.diff(table[:, FLY])[~restart[1:]] != 0)):
        raise ValueError("Non-consecutive voltage clock or mixed identities.")
    all_points = np.flatnonzero((t[:-2] >= 9) & (run[:-2] == run[2:]))
    epochs = np.flatnonzero((t[:-4] % 10 == 5) & (run[:-4] == run[4:]))
    return all_points, epochs


def baseline(table, index, channel):
    return table[index[:, None]-np.arange(1, 5), channel].mean(1)


def delta(table, index, channel):
    return table[index, channel]-baseline(table, index, channel)


def pair_indices(features, limit=2.):
    """Greedy disjoint matching ordered by Euclidean distance, then earlier epoch numbers."""
    if features.ndim != 2 or features.shape[1] != 4 or len(features) > 60 or not np.isfinite(features).all():
        raise ValueError("Need four movement features from at most one minute.")
    first, second = np.triu_indices(len(features), 1)
    distance = np.linalg.norm(features[first]-features[second], axis=1)
    used = np.zeros(len(features), dtype=bool)
    for i in np.argsort(distance, kind="stable"):
        if distance[i] > limit:
            break
        a, b = first[i], second[i]
        if not used[a] and not used[b]:
            used[a] = used[b] = True
            yield a, b, distance[i]


def match(table, epochs):
    """Use movement through 600 ms of each disjoint second. Neither voltage nor the endpoint is a matcher."""
    if not len(epochs):
        return np.empty((0, 2), dtype=int), np.empty(0)
    run, minute = table[epochs, RUN], table[epochs, TIME]//600
    boundaries = np.r_[0, np.flatnonzero((np.diff(run) != 0) | (np.diff(minute) != 0))+1, len(epochs)]
    features = np.column_stack([table[epochs, FORWARD]/2., baseline(table, epochs, FORWARD)/2.,
                                table[epochs, YAW]/45., baseline(table, epochs, YAW)/45.])
    matches, distances = [], []
    for start, end in zip(boundaries, boundaries[1:]):
        for a, b, distance in pair_indices(features[start:end]):
            matches.append((epochs[start+a], epochs[start+b]))
            distances.append(distance)
    return np.asarray(matches, dtype=int).reshape(-1, 2), np.asarray(distances)


def predictions(table, index, group):
    """Fixed additive forward and multiplicative yaw updates. No inference of recording side."""
    rise = np.tanh(delta(table, index, VM)/3.)
    older = np.tanh(delta(table, index-5, VM)/3.)
    f, yaw = table[index, FORWARD], foothold.DECAY*table[index, YAW]
    s = SIGNS[group]
    values = (np.zeros_like(f), f, f+s*rise, f+s*older,
              np.zeros_like(yaw), yaw, yaw*(1.+.5*rise), yaw*(1.+.5*older))
    return dict(zip(FORWARD_NAMES+YAW_NAMES, values))


def prepare(table, group):
    index, epochs = cutoffs(table)
    pairs, distances = match(table, epochs)
    rises = {k: np.diff(delta(table, pairs.ravel(), col).reshape(-1, 2), axis=1).ravel()
             for k, col in CHANNELS.items()}
    points = predictions(table, index, group)
    arrays = dict(index=index, epochs=epochs, pairs=pairs, distances=distances, **points, **rises)
    fingerprints = {k: synchronized.fingerprint(np.round(a, 8)) for k, a in arrays.items()}
    return dict(index=index, pairs=pairs, distances=distances, rises=rises, point=points, hashes=fingerprints)


def sources(records):
    return dict(plan=steering.digest(data.PLAN), manifest=steering.digest(data.MANIFEST),
                inputs={r["name"]: r["sha256"] for r in records})


def freeze(folder, *, save_cache=False):
    """Run once from the original compressed input. No movement contrasts or forecast errors are computed."""
    records = data.checked(folder)
    locked = dict(**sources(records), records={})
    for info in records:
        group = info["group"]
        table, stats = data.reduce_file(folder, info)
        if save_cache:
            path = data.cache_file(folder, group)
            if path.exists():
                data.verified_table(folder, info, stats)
            else:
                with path.open("xb") as handle:
                    np.save(handle, table, allow_pickle=False)
        p = prepare(table, group)
        locked["records"][group] = dict(reduction=stats, hashes=p["hashes"])
    return locked


def verified(folder):
    records = data.checked(folder)
    locked = json.loads(data.LOCK.read_text())
    if set(locked["records"]) != set(SIGNS) or locked != dict(**sources(records), records=locked["records"]):
        raise ValueError("Changed protocol, source or voltage cohort.")
    for info in records:
        group = info["group"]
        expected = locked["records"][group]
        table = data.verified_table(folder, info, expected["reduction"])
        p = prepare(table, group)
        if p["hashes"] != expected["hashes"]:
            raise ValueError("Movement matches or predictions differ from their locked values.")
        yield group, table, p, expected["reduction"]
