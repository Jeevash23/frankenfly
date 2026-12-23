"""Bilateral leg projections from measured BANC edges and matched controls.

Input shares are data-derived. Depth, transmitter signs and the link between
motor-pool magnitude and observed landmark speed are modeling assumptions.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
from pathlib import Path

import numpy as np
from scipy import sparse

from digitalfly import nulls, vnc

LINES = ("DNa01", "DNa02", "DNb02", "DNg14", "aDN1")
TYPES = ("DNa01", "DNa02", "DNb02", "DNg14", "DNg62")
POOLS = ("front_leg", "middle_leg", "hind_leg")
FAMILIES = (*nulls.FORECAST_FAMILIES, "segment")
SEED = 20261222
DRAWS = 999


@dataclass(frozen=True)
class Projection:
    matrix: sparse.csr_matrix
    inputs: np.ndarray
    signs: np.ndarray
    segment: np.ndarray
    motor_pool: np.ndarray
    node_digest: str


def compile_graph(root: Path) -> Projection:
    """Keep eligible relays even when a measured descending type never reaches them."""
    try:
        import pyarrow as pa
        import pyarrow.compute as pc
        import pyarrow.feather as ft
    except ImportError:
        raise ValueError("Use the optional BANC data builder environment.") from None

    files = vnc.verified(root / ".cache/banc", root / "data/banc/downloads.json")
    meta = ft.read_table(files["banc_888_meta.feather"], columns=[
        "banc_888_id", "cell_type", "super_class", "cell_class", "side", "body_part_effector",
        "neurotransmitter_predicted", "neuromere"])
    sign = {"acetylcholine": 1, "glutamate": -1, "gaba": -1}
    sources, relays, motors, segment = {}, {}, {}, {}
    count = Counter()
    for cell, kind, group, cls, side, leg, nt, zone in zip(*(x.to_pylist() for x in meta.columns)):
        if group == "descending" and kind in TYPES:
            sources[cell] = (TYPES.index(kind), sign[nt])
            count[kind, side] += 1
        if group == "ventral_nerve_cord_intrinsic" and nt in sign:
            relays[cell] = sign[nt]
            segment[cell] = zone or "NA"
        if group == "motor" and cls == "leg_motor_neuron" and f"{side}_{leg}" in vnc.LEGS:
            motors[cell] = vnc.LEGS.index(f"{side}_{leg}")
    if (len(sources) != 12 or any(count[t, s] != (2 if t == "DNb02" else 1)
                                  for t in TYPES for s in ("left", "right"))):
        raise ValueError("Unresolved bilateral descending type.")
    intrinsic = sorted(relays)
    outputs = sorted(motors)
    order = intrinsic + outputs
    index = {cell: i for i, cell in enumerate(order)}
    inputs = np.zeros((len(order), len(LINES)))
    nodes = pa.array(order)
    presynaptic = pa.array(intrinsic + list(sources))
    ed = pa.ipc.open_file(str(files["banc_888_edgelist_simple_v3.feather"]))
    entries = []
    for i in range(ed.num_record_batches):
        raw = ed.get_batch(i).select(["pre", "post", "count", "post_count"])
        strong = raw.filter(pc.greater_equal(raw["count"], 5))
        selected = strong.filter(pc.and_(pc.is_in(strong["pre"], value_set=presynaptic),
                                         pc.is_in(strong["post"], value_set=nodes)))
        for pre, post, number, total in zip(*(x.to_pylist() for x in selected.columns)):
            if pre in sources:
                column, polarity = sources[pre]
                inputs[index[post], column] += polarity * (number / total)
            elif pre != post:
                entries.append((index[post], index[pre], relays[pre] * (number / total)))
    row, col, weight = zip(*entries)
    matrix = sparse.csr_matrix((weight, (row, col)), shape=(len(order), len(order)))
    if matrix.nnz != len(entries) or not np.all(abs(inputs).sum(0) > 0):
        raise ValueError("Duplicate edges or unstimulated line in BANC.")
    return Projection(matrix, inputs, np.array([relays[u] for u in intrinsic]),
                      np.array([segment[u] for u in intrinsic]), np.array([motors[u] for u in outputs]),
                      hashlib.sha256("\n".join(order).encode()).hexdigest())


def wiring(graph, draws=DRAWS, seed=SEED):
    """Measured, direct, four usual controls plus neuromere and sign matched relay targets."""
    w, b, signs, seg = graph.matrix, graph.inputs, graph.signs, graph.segment
    if (len(graph.motor_pool) + len(signs) != len(b) or len(seg) != len(signs)
            or set(graph.motor_pool) != set(range(6)) or b.shape[1] != len(LINES)):
        raise ValueError("Expected six leg motor pools, five descending lines and aligned relay labels.")
    yield from nulls.forecast_draws(w, b, signs, draws=draws, seed=seed)
    groups = [np.flatnonzero((seg == s) & (signs == g)) for s in np.unique(seg) for g in (-1, 1)]
    for i in range(draws):
        rng = np.random.default_rng([seed, len(nulls.FORECAST_FAMILIES), i])
        mixed = b.copy()
        for group in groups:
            if len(group) > 1:
                mixed[group] = b[rng.permutation(group)]
        yield nulls.ForecastDraw("segment", i, w, mixed)


def profiles(draw, pool):
    """Right-side leg shares for signed magnitude and unsigned reach on identical graphs."""
    arms = np.asarray(pool)
    n = len(arms)
    b, w = draw.inputs, draw.matrix
    forecasts = []
    for x, a in ((b, w), (abs(b), abs(w))):
        first = a @ x
        response = abs(x[-n:] + first[-n:] + a[-n:] @ first)
        weights = np.stack([response[arms == g].mean(0) for g in (3, 4, 5)], axis=1)
        total = weights.sum(1, keepdims=True)
        # A group with no direct motor contacts gives no contrast, not a missing group.
        share = np.divide(weights, total, out=np.full_like(weights, 1 / 3), where=total > 0)
        if not np.isfinite(share).all():
            raise ValueError("Nonfinite projected motor share.")
        forecasts.append(share)
    return np.stack(forecasts)


def bank(graph, draws=DRAWS, seed=SEED):
    predictions, digests = [], []
    for draw in wiring(graph, draws, seed):
        predictions.append(profiles(draw, graph.motor_pool))
        digests.append(draw.sha256)
    return {"methods": ["signed", "unsigned"], "lines": list(LINES), "pools": list(POOLS),
            "families": list(FAMILIES), "seed": seed, "draws": draws,
            "node_order_sha256": graph.node_digest, "digests": digests,
            "relays": len(graph.signs), "edges": graph.matrix.nnz,
            "motor_counts": np.bincount(graph.motor_pool).tolist(),
            "prediction": np.asarray(predictions).tolist()}
