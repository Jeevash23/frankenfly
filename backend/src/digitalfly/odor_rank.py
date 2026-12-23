"""Transfer response ranks between recorded odor presentations without matching cells across flies.

These are retrospective optical measurements. Registering regions across runs,
fluorescence processing and the absence of simultaneous body motion limit all
biological interpretation. No behavior, neural timing or wiring is predicted.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby
import warnings

import numpy as np
from scipy.stats import rankdata

CATEGORIES = (("EA", "PA", "EH", "Ace"), ("Fa", "MP", "ML", "cVA"), ("BB", "Hex", "Non", "Pyr"))
PANEL = tuple(name for group in CATEGORIES for name in group)
GROUP = {odor: i for i, group in enumerate(CATEGORIES) for odor in group}
MIN_STIMULI = 7
MIN_CELLS = 20
MIN_PAIRS = 5
RIDGE = .1
DRAWS = 999
SEED = 20261224
CHANNELS = ("cell", "contrast")


@dataclass(frozen=True)
class Block:
    index: int
    odors: tuple[str, ...]
    cells: np.ndarray
    ranks: dict[str, np.ndarray]


@dataclass(frozen=True)
class Example:
    odor: str
    features: dict[str, np.ndarray]
    labels: np.ndarray
    observed: np.ndarray


def fractional_ranks(values):
    """Scale within each presentation using average ranks, with zero at the midpoint."""
    a = np.asarray(values, float)
    if a.ndim != 2 or not a.shape[1] or not np.isfinite(a).all():
        raise ValueError("Expected finite presentation-by-cell measurements.")
    return (rankdata(a, axis=1, method="average") - .5) / a.shape[1] - .5


def _measure(a, b, *, rate):
    """The paired soma and annulus were observed simultaneously in one earlier session."""
    if a.ndim != 2 or b.shape != a.shape or a.shape[1] != 29 or not .75 <= rate <= 1.2:
        raise ValueError("Unexpected odor response rate or shape.")
    pre = slice(0, 16)   # −20 to −5
    post = slice(21, 26)  # +1 to +5
    valid = np.ones(len(a), bool)
    for x in (a, b):
        valid &= ((np.isfinite(x[:, pre]).sum(1) >= 7) & (np.isfinite(x[:, post]).sum(1) >= 3)
                  & ~np.isinf(x).any(1))
    valid &= (np.isfinite(a[:, post]) & np.isfinite(b[:, post])).sum(1) >= 3
    with warnings.catch_warnings(), np.errstate(invalid="ignore", divide="ignore"):
        warnings.simplefilter("ignore", RuntimeWarning)  # Entire frames are masked in some sessions.
        f0, n0 = (np.nanmean(x[:, pre], axis=1) for x in (a, b))
        valid &= (f0 > 0) & (n0 > 0)
        c, n = a / f0[:, None] - 1., b / n0[:, None] - 1.
        cell = np.nanmean(c[:, post], axis=1)
        ring = np.nanmean(n[:, post], axis=1)
        # A comparator following the public normalization, including its inclusive baseline.
        ff, nn = (np.nanmean(x[:, :21], axis=1) for x in (a, b))
        use = slice(20, 20 + int(np.rint(5 * rate)))
        adjusted = (a[:, use] / ff[:, None] - 1.
                    - .7 * np.maximum(b[:, use] / nn[:, None] - 1., 0.))
        published = np.nanmean(np.maximum(adjusted, 0.), axis=1)
        timecourse = {f"f{i}": np.where(np.isfinite(c[:, i]), c[:, i], cell) for i in range(21, 26)}
        timecourse.update({f"n{i}": np.where(np.isfinite(n[:, i]), n[:, i], ring) for i in range(21, 26)})
        fallback = np.maximum(cell - .7 * np.maximum(ring, 0.), 0.)
        data = dict(cell=cell, ring=ring, contrast=np.nanmean((c - .7 * n)[:, post], axis=1),
                    baseline=f0, noise=np.nanstd(c[:, pre], axis=1),
                    drift=np.nan_to_num(np.nanmean(c[:, 11:16], axis=1), nan=0.),
                    peak=np.nanmax(c[:, post], axis=1),
                    tail=np.where(np.isfinite(c[:, 25]), c[:, 25], cell),
                    rectified=np.where(np.isfinite(published), published, fallback), **timecourse)
    if not all(np.isfinite(value[valid]).all() for value in data.values()):
        raise ValueError("Nonfinite fluorescence summary.")
    return valid, data


def blocks(soma, annulus, *, rate, repeated=()):
    """Find usable sessions independently. Never take the response rank on a future-selected subset."""
    if not soma or set(soma) != set(annulus):
        raise ValueError("Unpaired cell and annulus observations.")
    if (any(v.ndim != 2 or not len(v) for v in soma.values())
            or len({v.shape[0] for v in soma.values()}) != 1):
        raise ValueError("Inconsistent registered cell axis.")
    notes, sessions = [], []
    for index, group in groupby(sorted(soma), key=lambda key: key[0]):
        items = {}
        excluded = []
        for key in group:
            odor = key[1]
            if odor not in PANEL:
                if odor != "oil":
                    raise ValueError("Unrecognized stimulus.")
                continue
            if key in repeated:
                excluded.append([odor, "duplicate within session"])
                continue
            valid, data = _measure(soma[key], annulus[key], rate=rate)
            if valid.mean() < .9:
                excluded.append([odor, "coverage"])
                continue
            items[odor] = valid, data
        cells = np.flatnonzero(np.logical_and.reduce([v for v, _ in items.values()])) if items else np.array([], int)
        odors = tuple(o for o in PANEL if o in items)
        notes.append(dict(index=index, cells=len(cells), odors=list(odors), excluded=excluded))
        if len(items) < MIN_STIMULI or len(cells) < MIN_CELLS:
            continue
        measures = {k: fractional_ranks([items[o][1][k][cells] for o in odors])
                    for k in items[odors[0]][1]}
        sessions.append(Block(index, odors, cells, measures))
        if len(sessions) == 2:
            break
    return sessions, notes


def _design(first: Block, odor: str, channel: str):
    """Only earlier-session values enter this function. The stimulus name is known."""
    if channel not in CHANNELS:
        raise ValueError("Unsupported response.")
    i = first.odors.index(odor)
    other = np.arange(len(first.odors)) != i
    same_class = other & np.array([GROUP[o] == GROUP[odor] for o in first.odors])
    other_class = other & ~same_class
    r = first.ranks
    s = r[channel][i]
    g = r[channel][other].mean(0)
    def average(k):
        return r[k][other].mean(0)

    background = np.column_stack((r["baseline"][i], average("baseline"), r["noise"][i], average("noise"),
                                  r["drift"][i], average("drift")))
    nuisance = np.column_stack((background, r["ring"][i], average("ring"),
                                r["ring"][same_class if same_class.any() else other].mean(0)))
    specific = np.column_stack((s, s**3, r["peak"][i], r["tail"][i], r["rectified"][i]))
    general = np.column_stack((g, r[channel][same_class].mean(0) if same_class.any() else g,
                               r[channel][other].std(0)))
    distant = r[channel][other_class]
    # A stronger alternative for each reduced model. Include all five response frames
    # and let the effect of an earlier response depend on brightness and noise.
    timing = np.column_stack([r[f"f{t}"][i] for t in range(21, 26)])
    brightness = np.column_stack((average("baseline"), average("noise")))
    same = np.column_stack((specific, timing, np.abs(s), s[:, None] * brightness))
    broad = np.column_stack((general, *[average(f"f{t}") for t in range(21, 26)],
                             average("peak"), average("rectified"), np.abs(g), g[:, None] * brightness))
    ring_frames = np.column_stack([r[f"n{t}"][i] for t in range(21, 26)]
                               + [average(f"n{t}") for t in range(21, 26)])
    optics = np.column_stack((nuisance, ring_frames))
    full = np.column_stack((optics, same, broad))
    return {"pre": background, "optical": optics, "same_rank": s[:, None],
            "other_mean": g[:, None], "two_ranks": np.column_stack((s, g)),
            "rectified": r["rectified"][i, :, None],
            "specific": np.column_stack((optics, same)),
            "general": np.column_stack((optics, broad)),
            "compact": np.column_stack((nuisance, specific, general)),
            "across_groups": np.column_stack((nuisance, specific, distant.mean(0), distant.std(0))),
            "specific_time": np.column_stack((nuisance, same)),
            "general_time": np.column_stack((nuisance, broad)),
            "both_time": np.column_stack((nuisance, same, broad)), "combined": full}


def examples(first, second, channel):
    """Score only common cell IDs and odors, preserving every predictor across future masks."""
    if channel not in CHANNELS:
        raise ValueError("Unsupported response.")
    if first.index >= second.index:
        raise ValueError("Expected distinct sessions in order.")
    _, left, right = np.intersect1d(first.cells, second.cells, return_indices=True)
    rows = []
    for odor in first.odors:
        if odor not in second.odors or len(left) < MIN_CELLS:
            continue
        features = _design(first, odor, channel)
        response = second.ranks[channel][second.odors.index(odor)]
        rows.append(Example(odor, features, response[right], left))
    return rows


def fit(records, *, ridge=RIDGE):
    """One weight per fly, then odor and cell. Center scores on the full earlier cell set."""
    if not records or min(map(len, records)) < MIN_PAIRS or not ridge > 0:
        raise ValueError("Insufficient matched development data or invalid ridge.")
    rows = [r for t in records for r in t]
    w = np.concatenate([np.full(len(r.labels), 1. / (len(r.labels) * len(t) * len(records)))
                        for t in records for r in t])
    y = np.concatenate([r.labels for r in rows])
    model = {}
    for key in rows[0].features:
        parts = [r.features[key] for r in rows]
        x = np.vstack([(p - p.mean(0))[r.observed] for r, p in zip(rows, parts)])
        sd = np.sqrt((x*x).T @ w) + 1.e-8
        design = x / sd
        wt = design.T * w
        coef = np.linalg.solve(wt @ design + ridge * np.eye(x.shape[1]), wt @ y)
        model[key] = (coef / sd).tolist()
    return model


def _predict(x, beta):
    v = x @ beta
    return v - v.mean()


def predictions(row, model):
    values = {name: _predict(x, model[name]) for name, x in row.features.items()}
    n = len(values["combined"])
    values["repeat"] = row.features["same_rank"][:, 0]
    values["zero"] = np.zeros(n)
    if not all(np.isfinite(v).all() for v in values.values()):
        raise ValueError("Invalid odor rank prediction.")
    return values


def _permute(x, by, rng, draws):
    # Shuffle only among cells in the same fifth of the retained response.
    # This preserves broad rank differences and makes the control harder.
    groups = np.array_split(np.argsort(by, kind="stable"), 5)
    p = np.empty((draws, len(x)), float)
    for group in groups:
        p[:, group] = x[group][np.argsort(rng.random((draws, len(group))), axis=1)]
    return p


def evaluate(rows, model, *, index, draws=DRAWS):
    """Per-fly errors for all forecasts and diagnostic matched shuffles."""
    if len(rows) < MIN_PAIRS or draws < 1:
        raise ValueError("Need more matched odors or at least one control draw.")
    rng = np.random.default_rng([SEED, index])
    control = {"break_other": np.zeros(draws), "break_same": np.zeros(draws)}
    results, details = {}, []
    for row in rows:
        y = row.labels
        take = row.observed
        scores = predictions(row, model)
        per_odor = {}
        for key, forecast in scores.items():
            pred = forecast[take]
            errors = pred - y
            a = rankdata(pred)
            b = rankdata(y)
            rho = float(np.corrcoef(a, b)[0, 1]) if np.ptp(a) > 0 and np.ptp(b) > 0 else 0.
            metrics = [float(np.mean(errors**2)), float(np.abs(errors).mean()), rho]
            per_odor[key] = metrics
            results.setdefault(key, []).append(metrics)
        details.append({"odor": row.odor, "n": len(y), "mse_mae_spearman": per_odor})
        weights = np.asarray(model["combined"])
        fields = row.features["combined"]
        cut = row.features["optical"].shape[1]
        end = row.features["specific"].shape[1]
        for label, section, by in [("break_other", slice(end, None), "same_rank"),
                                   ("break_same", slice(cut, end), "other_mean")]:
            change = _predict(fields[:, section], weights[section])
            random = _permute(change, row.features[by][:, 0], rng, draws)
            altered = (scores["combined"] - change)[take] + random[:, take]
            control[label] += ((altered - y)**2).mean(axis=1) / len(rows)
    scores = {}
    for key, metrics in results.items():
        mse, mae, rho = np.mean(metrics, axis=0)
        scores[key] = {"rmse": float(np.sqrt(mse)), "mae": float(mae), "spearman": float(rho)}
    return {"scores": scores, "trials": details,
            "control_rmse": {k: np.sqrt(v).tolist() for k, v in control.items()}}
