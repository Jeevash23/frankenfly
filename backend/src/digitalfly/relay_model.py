"""One-relay leg projections, BANC-only calibration and matched wiring controls.

These quantities are functions of two anatomical matrices, not simulated or recorded activity.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import sparse

from . import nulls
from .relay_data import Paths, relay_counts

DRAWS = 499
PILOT_DRAWS = 39
SEED = 20261222
FAMILIES = (*nulls.FORECAST_FAMILIES, "segment", "local_sign", "identity", "lineage")
REFERENCES = ("own", "direct", "unsigned", "composition", "average", "binary", "counts",
              "segment_mean", "lineage_mean", "fine_mean")
LEGS = ("Same front", "Same middle", "Same hind", "Opposite front", "Opposite middle", "Opposite hind")


@dataclass(frozen=True)
class Network:
    inputs: np.ndarray
    outputs: sparse.csr_matrix
    signs: np.ndarray
    pool: np.ndarray
    segment: np.ndarray
    side: np.ndarray
    lineage: np.ndarray


@dataclass(frozen=True)
class Pattern:
    signed: np.ndarray
    unsigned: np.ndarray
    direct: np.ndarray
    contrast: np.ndarray


def network(paths: Paths, *, glutamate=True, mode="fraction"):
    n = len(paths.transmitter)
    kept = np.ones(n, bool) if glutamate else paths.transmitter != -2
    if not np.isin(paths.transmitter, [-2, -1, 1]).all() or not np.any(kept):
        raise ValueError("Expected known relay transmitter classes.")
    if set(paths.pool) != set(range(6)):
        raise ValueError("Expected six main leg-nerve pools.")
    signs = np.sign(paths.transmitter[kept])
    mask = np.r_[kept, np.ones(len(paths.pool), bool)]
    nodes = np.cumsum(mask) - 1
    size = int(mask.sum())

    def contacts(table):
        pre, post, count, total = table.T
        if mode == "fraction":
            weight = count / total
        elif mode == "binary":
            weight = np.ones(len(count))
        elif mode == "counts":
            weight = count
        else:
            raise ValueError("Unknown contact weighting.")
        return pre, post, weight

    x = np.zeros((size, len(paths.names) * 2))
    pre, post, w = contacts(paths.first)
    take = mask[post]
    x[nodes[post[take]], pre[take]] = w[take]
    pre, post, w = contacts(paths.second)
    take = mask[pre]
    sender = nodes[pre[take]]
    matrix = sparse.csr_matrix((signs[sender] * w[take], (nodes[post[take]], sender)), shape=(size, size))
    if matrix.nnz != take.sum() or not matrix.nnz:
        raise ValueError("Empty or duplicate terminal contacts.")
    return Network(x, matrix, signs, paths.pool, paths.segment[kept], paths.side[kept], paths.lineage[kept])


def _ratio(a, b):
    return np.divide(a, b, out=np.zeros_like(a, dtype=float), where=b > 0)


def pattern(outputs, inputs, pool):
    """Return type × source side × relative leg. Average motor cells before forming shares."""
    if len(inputs) != outputs.shape[0] or outputs.shape[0] != outputs.shape[1] or inputs.shape[1] % 2:
        raise ValueError("Misaligned relay projection.")
    average = np.eye(6)[pool] / np.bincount(pool)[None, :]
    w = outputs[-len(pool):]
    drive = sparse.csr_matrix(inputs.T)
    direct = inputs[-len(pool):].T @ average

    def relative(x):
        a = x.reshape(-1, 2, 6).copy()
        a[:, 1] = a[:, 1, [3, 4, 5, 0, 1, 2]]
        return a

    mass = relative(drive @ (abs(w).T @ average))
    total = mass.sum(axis=2, keepdims=True)
    unsigned = _ratio(mass, total)
    signed = _ratio(relative(drive @ (w.T @ average)), total)
    # Remove the component predicted by total inhibitory bias and unsigned destinations alone.
    contrast = signed - unsigned * signed.sum(axis=2, keepdims=True)
    if (not np.isfinite(contrast).all() or np.any(abs(signed) > unsigned + 1e-10)
            or np.any(abs(contrast.sum(2)) > 1e-10)):
        raise ValueError("Invalid signed motor projection.")
    return Pattern(signed, unsigned, relative(_ratio(direct, direct.sum(1, keepdims=True))), contrast)


def _profile(graph):
    return pattern(graph.outputs, graph.inputs, graph.pool)


def _strata(graph, *, signed=True, lineage=False, degree=False):
    items = [graph.side, graph.segment]
    if signed:
        items.append(graph.signs)
    if lineage:
        items.append(graph.lineage)
    if degree:
        out = np.bincount(graph.outputs.indices, minlength=len(graph.signs))
        items.append(np.digitize(out, [2, 5, 10, 20]))
    codes = [np.unique(x, return_inverse=True)[1] for x in items]
    return nulls._groups(codes, len(graph.signs))


def _group_mean(graph, groups):
    """Replace each relay input row by its class mean. Keep the measured motor weights."""
    a = graph.inputs.copy()
    total = np.zeros((groups.max() + 1, a.shape[1]))
    np.add.at(total, groups, a[:len(groups)])
    a[:len(groups)] = total[groups] / np.bincount(groups)[groups, None]
    return pattern(graph.outputs, a, graph.pool).contrast


def _draws(graph, draws):
    m, b, signs = graph.outputs, graph.inputs, graph.signs
    yield from nulls.forecast_draws(m, b, signs, draws=draws, seed=SEED)
    ids = np.arange(len(signs))
    strata = {"segment": _strata(graph), "local_sign": _strata(graph, signed=False, degree=True),
              "lineage": _strata(graph, lineage=True, degree=True)}
    for name, groups in strata.items():
        for j in range(draws):
            rng = np.random.default_rng([SEED, FAMILIES.index(name), j])
            if name == "local_sign":
                shuffled = nulls._permute_within(groups, signs, rng)
                matrix = m.copy()
                matrix.data = abs(matrix.data) * shuffled[m.indices]
                yield nulls.ForecastDraw(name, j, matrix, b)
            else:
                a = b.copy()
                a[:len(ids)] = b[nulls._permute_within(groups, ids, rng)]
                yield nulls.ForecastDraw(name, j, m, a)


def _calibrate(x, opposite):
    """Estimate one scale on BANC. Cross-fit by type for mirrors and pool both sides for transfer.

    With a single side, the denominator is the sum of squared predictor values. With a pair
    it is twice the squared norm of the mean. For identical predictors and responses before
    reflection this gives the Spearman–Brown reliability factor 2r/(1+r).
    """
    numerator = (x * opposite).sum(axis=(1, 2), keepdims=True)
    norm = (x * x).sum(axis=(1, 2), keepdims=True)
    loo = _ratio(numerator.sum() - numerator, norm.sum() - norm).clip(-1, 1)
    pooled = x.mean(1, keepdims=True)
    scale = float(np.clip(_ratio(numerator.sum(), 2 * (pooled * pooled).sum()), -1, 1))
    return loo * x, pooled * scale, scale


def _composition(p, y):
    """Leave out the entire descending type. No relay transmitter information in these features."""
    u, d = p.unsigned, p.direct
    side = np.array([1., 1., 1., -1., -1., -1.])
    legs = np.broadcast_to(np.eye(6), (*u.shape, 6))
    x = np.concatenate([legs, np.stack((u, d, u * side, d * side, u**2, d**2, u * d), axis=-1)], axis=-1)
    n = x.shape[-1]
    full = x.reshape(-1, n)
    gram = full.T @ full + 1e-3 * np.eye(n)
    rhs = full.T @ y.reshape(-1)
    predicted = np.empty_like(y)
    for j in range(len(y)):
        local = x[j].reshape(-1, n)
        beta = np.linalg.solve(gram - local.T @ local, rhs - local.T @ y[j].reshape(-1))
        predicted[j] = x[j] @ beta
    return predicted - predicted.mean(axis=-1, keepdims=True)


def _center(v):
    return v - v.mean(axis=-1, keepdims=True)


def _references(paths, graph, p):
    y = p.contrast[:, ::-1]
    if len(y) < 2:
        raise ValueError("The mirror analysis needs more than one descending type.")
    other = (y.sum(axis=(0, 1), keepdims=True) - y.sum(1, keepdims=True)) / (2 * (len(y) - 1))
    for name, a in (("average", np.broadcast_to(other, y.shape)), ("composition", _composition(p, y))):
        yield name, a, a.mean(1, keepdims=True)
    for name, a in (("direct", _center(p.direct)), ("unsigned", _center(p.unsigned))):
        yield name, *_calibrate(a, y)[:2]
    for mode in ("binary", "counts"):
        a = _profile(network(paths, mode=mode)).contrast
        yield mode, *_calibrate(a, y)[:2]
    for name, groups in (("segment_mean", _strata(graph)),
                         ("lineage_mean", _strata(graph, lineage=True)),
                         ("fine_mean", _strata(graph, lineage=True, degree=True))):
        yield name, *_calibrate(_group_mean(graph, groups), y)[:2]


def targets(paths, *, mirror):
    """Each side predicts its opposite in development. The new anatomy contributes just one bilateral mean."""
    def arrange(data):
        return data[:, ::-1] if mirror else data.mean(1, keepdims=True)
    return {"profile": arrange(_profile(network(paths)).contrast),
            "restricted_profile": arrange(_profile(network(paths, glutamate=False)).contrast),
            "support": relay_counts(paths)}


def prepare(paths, draws, *, progress=None):
    """Both products below use BANC only. The source sides are always kept together by type."""
    graph = network(paths)
    p = _profile(graph)
    y = p.contrast[:, ::-1]
    restricted = _profile(network(paths, glutamate=False)).contrast
    dev, test = {}, {}

    def put(name, early, later):
        dev[name] = early
        test[name] = later

    put("raw", p.contrast, p.contrast.mean(1, keepdims=True))
    put("no_glutamate", *_calibrate(restricted, restricted[:, ::-1])[:2])
    for item in _references(paths, graph, p):
        put(*item)
    for name in FAMILIES:
        put(name, np.full((draws, *y.shape), np.nan), np.full((draws, len(y), 1, 6), np.nan))
    for d in _draws(graph, draws):
        if progress is not None and d.index == 0:
            progress(d.family)
        z = pattern(d.matrix, d.inputs, graph.pool).contrast
        a, b, factor = _calibrate(z, y)
        if d.family in ("measured", "own"):
            put(d.family, a, b)
            if d.family == "measured":
                dev["scale"] = test["scale"] = np.array(factor)
        else:
            dev[d.family][d.index] = a
            test[d.family][d.index] = b
    # Shuffle whole type labels, including the two source sides together. Keep the measured calibration.
    for j in range(draws):
        rng = np.random.default_rng([SEED, FAMILIES.index("identity"), j])
        order = rng.permutation(len(y))
        for bank in (dev, test):
            bank["identity"][j] = bank["measured"][order]
    for bank in (dev, test):
        bank["names"] = np.array(paths.names)
        bank["source_support"] = relay_counts(paths)
        if any(not np.isfinite(bank[k]).all() for k in FAMILIES):
            raise ValueError("Incomplete shuffle panel.")
    return dev, test
