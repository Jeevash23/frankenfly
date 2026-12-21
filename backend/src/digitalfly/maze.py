"""Forecast a completed Y-maze exit using only information up to an inward crossing.

The engineered readout uses past centroid positions and counts, never yaw, neuronal
signals or a connectome. Each record identifies a fly together with its arena.
Lebovich et al. (2024), https://doi.org/10.5281/zenodo.13352340, CC BY 4.0.
"""
from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.io import loadmat, whosmat
from scipy.special import expit

SOURCE = "ShortYy"
SIMULATIONS = ("ShortABM_WF_00500", "ShortABM_NoWF")
TARGETS = ("LongYy", "ShortNompCYy", "ShortDumbYy")
WARM = 80
GAP = 10
FPS = 30
RIDGE = .01
# The last two columns are alternative updates to exactly the same reference.
COLUMNS = {"position": slice(0, 1), "reference": slice(None, -2),
           "updated": slice(None, -1), "same_arm": None}


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@dataclass(frozen=True)
class Geometry:
    origin: np.ndarray
    arms: np.ndarray
    radius: np.ndarray

    def assign(self, positions):
        d = np.sum((positions[:, None, :] - self.origin - self.arms)**2, axis=2)
        d /= self.radius**2
        return np.where(d.min(1) < .28, d.argmin(1), -1)


def locate(points: np.ndarray) -> Geometry | None:
    """Use just the initial arrivals to locate the three virtual arm thresholds."""
    if points.shape != (WARM, 2) or not np.isfinite(points).all():
        return None
    a = points[0]
    da = np.sum((points - a)**2, axis=1)
    b = points[np.argmax(da)]
    c = points[np.argmax(np.minimum(da, np.sum((points - b)**2, axis=1)))]
    centers = np.array([a, b, c])
    for _ in range(8):
        ix = np.sum((points[:, None, :] - centers)**2, axis=2).argmin(1)
        if np.bincount(ix, minlength=3).min() < 3:
            return None
        centers = np.array([np.median(points[ix == j], axis=0) for j in range(3)])
    mu = centers.mean(0)
    centered = centers - mu
    arms = centered[np.argsort(np.arctan2(centered[:, 1], centered[:, 0]))]
    radius = np.linalg.norm(arms, axis=1)
    if radius.min() <= 0 or radius.min() < .72 * radius.max():
        return None
    return Geometry(mu, arms, radius)


def _shape(g, arrivals, destinations):
    result = []
    for i, (arm, radius) in enumerate(zip(g.arms, g.radius)):
        u = arm / radius
        xy = (arrivals[destinations == i] - g.origin) / radius
        side = xy @ [-u[1], u[0]]
        result.append([*u, radius / g.radius.mean(), u[0]**2 - u[1]**2,
                       np.median(side), np.std(side), np.std(xy @ u)])
    return np.array(result)


def _prefix(x, y, g, arm):
    """Return the first crossing, lateral cues and motion. Ignore all later samples."""
    xy = np.column_stack((x.ravel(), y.ravel())).astype(float) - g.origin
    vec, r = g.arms[arm], g.radius[arm]
    along = xy @ vec / r**2
    hits = np.flatnonzero(along <= .65)
    if not len(hits) or hits[0] < 15:
        return None
    end = int(hits[0])
    xy, along = xy[:end + 1], along[:end + 1]
    step = np.diff(xy, axis=0)
    if not np.isfinite(xy).all() or np.max(np.abs(step)) > .35 * r:
        return None
    distance = np.linalg.norm(step, axis=1) / r
    lateral = xy @ [-vec[1], vec[0]] / r**2
    far = int(along.argmax())
    side = lateral[-1]
    speed = side - lateral[-5]
    # Causal analogue of position and midline-crossing summaries in the paper.
    signs = np.sign(lateral[far:])
    crossings = np.count_nonzero(np.diff(signs[signs != 0]))
    cues = [side, lateral[-5:].mean(), lateral[-10:-5].mean(), speed,
            lateral[-5] - lateral[-10], lateral[0], lateral[far], lateral.mean(),
            np.median(lateral), lateral[far:].mean(), side**3, speed**3, np.sign(side),
            np.sign(lateral[far]), side * np.log1p(crossings), lateral[far] * (-1)**crossings]
    motion = [along[-1] - along[-5], along[-5] - along[-10], along.max(),
              distance.sum(), np.log(end / FPS), lateral.std(), distance[-5:].mean()]
    return end, cues, motion


@dataclass(frozen=True)
class History:
    geometry: Geometry
    shape: np.ndarray
    starts: np.ndarray
    destinations: np.ndarray
    turns: np.ndarray
    counts: np.ndarray
    departures: np.ndarray
    lengths: np.ndarray
    contiguous: np.ndarray

    def features(self, j, x, y):
        """At the start of trip j, turns[:j] and lengths[:j] are already observed."""
        i = self.starts[j]
        past = self.turns[:j]
        if (j < WARM + 20 or i < 0 or self.destinations[j - 1] != i
                or not past[-GAP:].all() or not self.contiguous[j - GAP:j].all()):
            return None
        prefix = _prefix(x, y, self.geometry, i)
        if prefix is None:
            return None
        end, cues, motion = prefix
        positive, negative = (i - 1) % 3, (i + 1) % 3
        arrivals = self.counts[:j + 1, positive] - self.counts[:j + 1, negative]
        early = past[:WARM]
        valid = early != 0
        early_arm = (self.starts[:WARM] == i) & valid
        same = (self.starts[:j] == i) & (past != 0)
        last = past[-1]
        bias = past.sum() / (np.count_nonzero(past) + 12)
        repeat = (past[1:] * past[:-1]).mean() - bias**2
        state = [early[valid].mean(), bias, repeat * last, *past[-5:],
                 past[-10:].mean(), past[-20:].mean(), past[-40:].mean(),
                 past[-80:].mean(), past[-40:-20].mean(),
                 (early[1:] * early[:-1]).mean() * last]
        g = self.geometry
        angle = g.arms[i] @ (g.arms[positive] - g.arms[negative]) / g.radius[i]**2
        geometry = [*self.shape[i], *(self.shape[positive] - self.shape[negative]),
                    angle, (self.departures[i] - WARM / 3) / WARM]
        motion.append(np.log(self.lengths[j - 1] / FPS))
        side, speed = cues[0], cues[3]
        products = [m * v for m in motion for v in (side, speed, last)]
        interactions = [*(abs(side) * v for v in state[:3]), side * speed * last,
                        speed * geometry[2], side * geometry[2]]
        recent = [(arrivals[j] - arrivals[j - n]) / n for n in (5, 10, 20, 40)]
        fixed = [arrivals[WARM] / WARM, early[early_arm].mean(), *recent]
        # Lagged counts: nothing from the ten latest choices. Also compare the equivalent
        # directional history from this origin with its own denominator and shrinkage.
        cut = j - GAP
        updated = arrivals[cut] / (self.counts[cut].sum() + 36)
        arm_mean = past[same].sum() / (same.sum() + 12)
        return end, [*cues, *state, *geometry, *motion, *products, *interactions,
                     *fixed, updated, arm_mean]


def _history(row, counts):
    origins = np.array([[x.flat[0], y.flat[0]] for x, y, _, _ in row], float)
    exits = np.array([[x.flat[-1], y.flat[-1]] for x, y, _, _ in row], float)
    geometry = locate(exits[:WARM])
    if geometry is None:
        counts["unstable_geometry"] += 1
        return None
    start = geometry.assign(origins)
    dest = geometry.assign(exits)
    ok = (start >= 0) & (dest >= 0) & (start != dest)
    # Increasing polar angle in these camera coordinates is label zero in real data.
    turns = np.choose((dest - start) % 3, [0, -1, 1]) * ok
    warm = ok[:WARM]
    departures = np.bincount(start[:WARM][warm], minlength=3)
    arrivals = np.bincount(dest[:WARM][warm], minlength=3)
    if warm.sum() < .9 * WARM or min(departures.min(), arrivals.min()) < 5:
        counts["sparse_warmup"] += 1
        return None
    shape = _shape(geometry, exits[:WARM][warm], dest[:WARM][warm])
    bank = np.vstack([np.zeros(3, int), np.cumsum(np.eye(3, dtype=int)[dest] * ok[:, None], axis=0)])
    lengths = np.array([x.size for x in row[:, 0]], int)
    frames = np.array([q.item() for q in row[:, 2]], float)
    if not np.isfinite(frames).all() or np.any(frames != np.floor(frames)) or np.any(np.diff(frames) <= 0):
        counts["bad_frames"] += 1
        return None
    contiguous = (np.diff(frames) == lengths[:-1]) & (start[1:] == dest[:-1])
    return History(geometry, shape, start, dest, turns, bank, departures, lengths, contiguous)


@dataclass(frozen=True)
class Record:
    row: int
    fingerprint: str
    features: np.ndarray
    labels: np.ndarray
    remaining: np.ndarray
    openings: np.ndarray
    indices: np.ndarray
    visits: np.ndarray


def _fingerprint(row):
    # Exact duplicated position sequences, including copies translated in the image plane.
    h = hashlib.sha256()
    initial = np.array([row[0, 0].flat[0], row[0, 1].flat[0]], float)
    for x, y, _, _ in row[:16]:
        xy = np.column_stack((x.ravel(), y.ravel())).astype(float)
        h.update(len(xy).to_bytes(8, "little"))
        h.update(np.round(xy - initial, 5).astype("<f8").tobytes())
    return h.hexdigest()


def extract(turns, *, seen=(), simulation=False):
    """Read the published cell layout. Endpoint checks determine eligibility, never a predictor."""
    if turns.ndim != 3 or turns.shape[-1] != 4 or turns.dtype != object:
        raise ValueError("Expected an unflattened record × trip × 4 cell array.")
    counts = Counter(rows=len(turns))
    records = []
    excluded = set(seen)
    for index, row in enumerate(turns):
        present = np.flatnonzero([x.size >= 2 and y.size == x.size and t.size == 1
                                  for x, y, t, _ in row])
        n = len(present)
        if n < 140 or present[-1] != n - 1:
            counts["short_or_incomplete"] += 1
            continue
        row = row[:n]
        key = _fingerprint(row)
        if key in excluded:
            counts["duplicate"] += 1
            continue
        hist = _history(row, counts)
        if hist is None:
            continue
        features, labels, remaining, openings, indices = [], [], [], [], []
        for j in range(WARM + 20, n):
            info = hist.features(j, *row[j, :2])
            if info is None:
                counts["no_valid_prefix"] += 1
                continue
            end, values = info
            turn = hist.turns[j]
            label = row[j, 3]
            if not turn or end >= hist.lengths[j] - 1:
                counts["no_resolved_exit"] += 1
                continue
            if label.size != 1 or label.item() not in (0, 1):
                counts["invalid_label"] += 1
                if not simulation:
                    continue
            elif (2 * label.item() - 1) * (-1 if simulation else 1) != turn:
                counts["label_disagreement"] += 1
            # No selection on the sign of the supplied label. In simulations and
            # experiments, the geometric exit is always the event being predicted.
            indices.append(j)
            features.append(values)
            labels.append(turn)
            remaining.append((hist.lengths[j] - 1 - end) / FPS)
            openings.append(hist.starts[j])
        if len(labels) < 25:
            counts["too_few_choices"] += 1
            continue
        excluded.add(key)
        records.append(Record(index, key, np.array(features), np.array(labels),
                              np.array(remaining), np.array(openings), np.array(indices), hist.counts))
    counts.update(eligible=len(records), choices=sum(len(r.labels) for r in records))
    return records, dict(counts)


def load(path, sha256, *, seen=(), simulation=False):
    """Read only a verified member of the 2024 archive. Nothing is downloaded."""
    if digest(path) != sha256:
        raise ValueError(f"Recording failed the integrity check: {path.name}")
    keys = [name for name, shape, kind in whosmat(path)
            if name in ("Turncell", "Turncell_L") and len(shape) == 3 and shape[-1] == 4
            and kind == "cell" and np.prod(shape) <= 25_000_000]
    if len(keys) != 1:
        raise ValueError(f"Unexpected trajectory layout in {path.name}")
    return extract(loadmat(path, variable_names=keys)[keys[0]], seen=seen, simulation=simulation)


def design(x, model):
    if model == "same_arm":
        return np.column_stack((x[:, :-2], x[:, -1]))
    return x[:, COLUMNS[model]]


def _fit(x, y, w):
    """Equal-record logistic ridge with fixed regularization. Clip on source scales."""
    mu = w @ x
    sd = np.sqrt(w @ (x - mu)**2) + 1e-6
    d = np.column_stack((np.ones(len(y)), np.clip((x - mu) / sd, -5, 5)))
    b = np.zeros(d.shape[1])
    penalty = np.diag([0] + [RIDGE] * x.shape[1])
    for _ in range(20):
        p = expit(d @ b)
        grad = d.T @ (w * (p - y)) + penalty @ b
        h = d.T @ (d * (w * p * (1 - p))[:, None]) + penalty
        step = np.linalg.solve(h, grad)
        b -= step
        if np.max(abs(step)) < 1e-9:
            return {"mean": mu.tolist(), "scale": sd.tolist(), "beta": b.tolist()}
    raise ValueError("The source ridge fit did not converge.")


def train(records):
    if len(records) < 2:
        raise ValueError("Too few independent source records.")
    x = np.vstack([r.features for r in records])
    y = np.concatenate([r.labels for r in records])
    if not np.all(np.isfinite(x)) or set(y) != {-1, 1}:
        raise ValueError("Need finite inputs and both exit directions.")
    w = np.concatenate([np.full(len(r.labels), 1 / (len(r.labels) * len(records))) for r in records])
    return {model: _fit(design(x, model), (y + 1) / 2, w) for model in COLUMNS}


def predict(x, model, coefficients):
    c = coefficients[model]
    beta = np.asarray(c["beta"])
    z = (design(x, model) - c["mean"]) / c["scale"]
    if not np.isfinite(z).all() or not np.isfinite(beta).all() or np.any(np.asarray(c["scale"]) <= 0):
        raise ValueError("Nonfinite features or invalid fit.")
    return beta[0] + np.clip(z, -5, 5) @ beta[1:]


def metrics(labels, scores):
    """Log loss, Brier score, fraction correct (at 0.5, predict the positive exit)."""
    return (float(np.logaddexp(0, -labels * scores).mean()),
            float(((expit(scores) - (labels + 1) / 2)**2).mean()),
            float(((scores >= 0) == (labels > 0)).mean()))


def evaluate(record, coefficients, donor=None):
    row = {"row": record.row, "n": len(record.labels), "fingerprint": record.fingerprint,
           "median_seconds_left": float(np.median(record.remaining))}
    for model in COLUMNS:
        s = predict(record.features, model, coefficients)
        for metric, value in zip(("loss", "brier", "accuracy"), metrics(record.labels, s)):
            row[f"{model}_{metric}"] = value
    if donor is not None:
        # A diagnostic only. Exchange the visit counts with the next record in
        # file order at matched trip numbers and polar arm indices. No refit.
        times = np.minimum(record.indices - GAP, len(donor.visits) - 1)
        counts = donor.visits[times]
        ix = np.arange(len(counts))
        i = record.openings
        x = record.features.copy()
        x[:, -2] = (counts[ix, (i - 1) % 3] - counts[ix, (i + 1) % 3]) / (counts.sum(1) + 36)
        row["donor_loss"] = metrics(record.labels, predict(x, "updated", coefficients))[0]
    row["gain"] = row["reference_loss"] - row["updated_loss"]
    return row


def evaluate_all(records, coefficients):
    if len(records) < 2:
        return [evaluate(r, coefficients) for r in records]
    return [evaluate(r, coefficients, records[(i + 1) % len(records)]) for i, r in enumerate(records)]


def cross_validate(records):
    """Source screen only. Never called in the locked evaluation."""
    result = []
    for fold in range(7):
        test = [r for r in records if r.row % 7 == fold]
        if test:
            fit = train([r for r in records if r.row % 7 != fold])
            result.extend(evaluate_all(test, fit))
    return sorted(result, key=lambda r: r["row"])
