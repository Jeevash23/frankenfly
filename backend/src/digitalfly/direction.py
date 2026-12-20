"""Predictability by physical speed band. See docs/DIRECTION-PLAN.md for the fixed decisions."""
import json
import numpy as np

from digitalfly import contact_checks, foothold, persistence, travel, turn_range
from digitalfly.stride_study import corr

PLAN = persistence.PLAN.with_name("DIRECTION-PLAN.md")
LOCK = PLAN.with_name("DIRECTION-CLOCKS.json")
MANIFEST = persistence.MANIFEST.with_name("direction-downloads.json")
GROUPS = ("Gal4", "Split")
BANDS = ("quiet", "middle", "upper")
CHECKS = ("main", "epochs", "large", "rapid")
ZERO, RECENT, LIMIT, TAPER = "Zero", "Recent yaw", "Travel limit", "Tapered yaw"
LATEST, OLDER, MATCH = "Latest", "Older", "Speed matched"


def freeze(folder):
    previous = json.loads(persistence.LOCK.read_text())["records"]
    return persistence.freeze(folder, plan=PLAN, manifest=MANIFEST, groups=GROUPS, include_prefix=True,
                              previous={u["session"] for u in previous.values()})


def verified(folder, series, meta):
    return persistence.verified(folder, series, meta, plan=PLAN, manifest=MANIFEST, groups=GROUPS, lock=LOCK)


def speed_history(index):
    """Recover past speeds at the given cutoffs. A 39-bin prefix is stored per complete trial."""
    t, trial, v = (index[k] for k in ("time", "column", "speed"))
    columns = np.unique(trial)
    if (v.ndim != 1 or not len(v) or t.shape != v.shape or v.shape != trial.shape or np.any(np.diff(trial) < 0)
            or index["prefix"].shape != (len(columns), persistence.BINS-1)):
        raise ValueError("Incomplete or reordered speed sequence.")
    blocks = []
    for i, col in enumerate(columns):
        selected = trial == col
        if t[selected][0] != persistence.WARM or np.any(np.diff(t[selected]) != persistence.STEP):
            raise ValueError("Speed history requires contiguous bins within each trial.")
        seq = np.r_[index["prefix"][i], v[selected]]
        blocks.append(np.lib.stride_tricks.sliding_window_view(seq, persistence.BINS)[:, ::-1])
    return np.vstack(blocks)


def agreement(x, y, strata):
    """Expected sign agreement under within-stratum permutations, including zeros as misses."""
    if (x.ndim != 1 or not len(x) or x.shape != y.shape or x.shape != strata.shape
            or not all(np.isfinite(a).all() for a in (x, y, strata))):
        raise ValueError("Expected finite, aligned observations and stratum labels.")
    _, group, n = np.unique(strata, return_inverse=True, return_counts=True)
    def paired(a, b):
        return np.bincount(group, a)*np.bincount(group, b)/n
    observed = float(np.mean(((x > 0) & (y > 0)) | ((x < 0) & (y < 0))))
    expected = float((paired(x > 0, y > 0)+paired(x < 0, y < 0)).sum()/len(x))
    return dict(observed=observed, expected=expected, excess=observed-expected, correlation=corr(x, y),
                magnitude=float(np.mean(abs(y))))


def compare(index, x, y, check):
    speed, trial, t = (index[k] for k in ("speed", "column", "time"))
    if (check not in CHECKS or x.ndim != 1 or not len(x) or (speed < 0).any()
            or any(a.shape != x.shape or not np.isfinite(a).all() for a in (x, y, t, speed, trial))):
        raise ValueError("Unrecognized check or invalid speed-band inputs.")
    strata = trial
    if check == "epochs":
        _, strata = np.unique(np.column_stack((trial, t//500)), axis=0, return_inverse=True)
        strata = strata.ravel()
    use = (abs(x) >= 30.) & (abs(y) >= 30.) if check == "large" else np.ones(len(x), dtype=bool)
    sets = (speed < 1., (speed >= 1.) & (speed < 3.), speed >= (8. if check == "rapid" else 3.))
    bands = {}
    for name, inside in zip(BANDS, sets):
        sel = use & inside
        n = int(sel.sum())
        trials = len(np.unique(trial[sel]))
        stats = dict(n=n, trials=trials, eligible=n >= 30 and trials >= 3)
        if stats["eligible"]:
            stats.update(agreement(x[sel], y[sel], strata[sel]), share=n/len(x), speed=float(speed[sel].mean()))
        bands[name] = stats
    return dict(eligible=all(q["eligible"] for q in bands.values()), bands=bands)


def predictions(history, speeds):
    """No response argument. Each current and older bin pair contributes one size to the matched spread."""
    if (history.ndim != 2 or not len(history) or history.shape != speeds.shape or speeds.shape[1] != 40
            or (speeds < 0.).any() or not np.isfinite(speeds).all() or not np.isfinite(history).all()):
        raise ValueError("Need paired speed and yaw histories of 40 bins each.")
    v = speeds[:, 0]
    recent = foothold.DECAY*history[:, 0]
    gain = np.minimum(v*v, 1.)*np.clip((8.-v)/5., 0., 1.)
    points = {ZERO: np.zeros_like(v), RECENT: recent, LIMIT: recent*travel.fraction(v), TAPER: recent*gain}
    distance = abs(np.log1p(speeds)-np.log1p(v[:, None]))
    choose = distance[:, :20] <= distance[:, 20:]
    latest, older = history[:, :20], history[:, 20:]
    views = {LATEST: latest, OLDER: older, MATCH: np.where(choose, latest, older)}
    ranges = {name: turn_range.offsets(blocks)+points[TAPER][:, None] for name, blocks in views.items()}
    return points, ranges


def animal(index, signals):
    history, target = signals["history"], signals["target"]
    checks = {name: compare(index, history[:, 0], target, name) for name in CHECKS}
    if checks["main"]["eligible"]:
        points, ranges = predictions(history, speed_history(index))
        checks["main"]["point"] = {
            name: dict(contact_checks.errors(x, target), magnitude=float(abs(x).mean()),
                       p90=float(np.quantile(abs(x), .9)), measured=float(abs(target).mean()),
                       measured_p90=float(np.quantile(abs(target), .9))) for name, x in points.items()}
        checks["main"]["ranges"] = {name: turn_range.measures(samples, target)
                                    for name, samples in ranges.items()}
    return checks
