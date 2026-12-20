"""Limits on rescaling an existing signed forecast. See docs/MAGNITUDE.md for proofs.

These are retrospective inequalities on a fixed set of outcomes. There is no fitted predictor.
Curves may differ by recording, direction and any explicitly allowed state.
"""
from heapq import heappop, heappush

import numpy as np


def absolute_weights(aligned, parts=4):
    """Allocate at most n parts of weight in every suffix of n ordered samples."""
    if parts not in (3, 4):
        raise ValueError("Expected thirds or quarters.")
    pending = []
    allocated = np.zeros(len(aligned), dtype=np.int64)
    for i, value in enumerate(aligned):
        if value > 0:
            heappush(pending, (-float(value), i))
        # The part released at i can only be spent on an index <= i.
        if pending:
            j = pending[0][1]
            allocated[j] += 1
            if allocated[j] == parts:
                heappop(pending)
    if (np.any(allocated > parts) or np.any(np.cumsum(allocated[::-1]) > np.arange(1, len(aligned)+1))):
        raise ArithmeticError("Invalid absolute-error certificate.")
    return allocated/parts


def squared_envelope(aligned):
    """Pool adjacent decreasing means, then verify domination of every suffix sum."""
    totals, counts = [], []
    for value in aligned:
        totals.append(float(value))
        counts.append(1)
        while len(counts) > 1 and totals[-2]*counts[-1] > totals[-1]*counts[-2]:
            total, count = totals.pop(), counts.pop()
            totals[-1] += total
            counts[-1] += count
    means = np.maximum(np.array(totals)/np.array(counts), 0.)
    envelope = np.repeat(means, np.asarray(counts, dtype=int))
    # Round up by the largest numerical shortfall in any suffix mean.
    error = np.cumsum((aligned-envelope)[::-1])/np.arange(1, len(aligned)+1)
    envelope += max(0., float(np.max(error, initial=0.)))
    return envelope


def measure(x, y, state=None):
    """Return independently aggregatable constants for a single scoring unit."""
    x, y = (np.asarray(v, dtype=float) for v in (x, y))
    if (x.ndim != 1 or not x.size or x.shape != y.shape
            or not np.isfinite(x).all() or not np.isfinite(y).all()):
        raise ValueError("Supply equal nonempty finite vectors of signed predictions and observations.")
    state = np.zeros(len(x), dtype=int) if state is None else np.asarray(state)
    if state.shape != x.shape or state.dtype.kind not in "biu":
        raise ValueError("Need one integer state per forecast.")
    unpaid = {3: 0., 4: 0.}
    envelope = np.zeros_like(y)
    for label in np.unique(state):
        for side in (-1., 1.):
            use = np.flatnonzero((state == label) & (side*x > 0.))
            if not len(use):
                continue
            # Stable ties allow more freedom than any function of magnitude alone.
            order = use[np.argsort(abs(x[use]), kind="stable")]
            aligned = side*y[order]
            for k in unpaid:
                weight = absolute_weights(aligned, k)
                unpaid[k] += float(np.sum((1.-weight)*np.maximum(0., aligned)))
            envelope[order] = squared_envelope(aligned)
    residual = float(np.mean(y*y-envelope*envelope))
    if residual < -1.e-8:
        raise ArithmeticError("Invalid squared-error certificate.")
    return dict(windows=len(y), zero_rmse=float(np.sqrt(np.mean(y*y))), zero_mae=float(abs(y).mean()),
                rmse=float(np.sqrt(np.mean((x-y)**2))), mae=float(abs(x-y).mean()),
                magnitude=float(abs(x).mean()), deficit=unpaid[4]/len(x), third_deficit=unpaid[3]/len(x),
                projected=float(envelope.mean()), residual=float(np.sqrt(max(0., residual))))


def bounds(records, fraction=.8):
    """Average the component bounds before imposing a single aggregate size requirement."""
    if not records or not np.isfinite(fraction) or fraction < 0:
        raise ValueError("Need observations and a nonnegative size requirement.")
    columns = ("zero_rmse", "zero_mae", "rmse", "mae", "magnitude", "deficit", "third_deficit",
               "projected", "residual")
    avg = {k: float(np.mean([r[k] for r in records])) for k in columns}
    measured = avg["zero_mae"]
    if measured <= 0. or not all(np.isfinite(v) for v in avg.values()):
        raise ValueError("Measured mean absolute turn size must be positive.")
    size = fraction*measured
    # The lower bound on MAE holds at every nonnegative mean size.
    mae = measured+max(.5*size-2.*avg["deficit"], size/3.-2.*avg["third_deficit"])
    rmse = float(np.hypot(avg["residual"], max(0., size-avg["projected"])))
    return dict(**avg, fraction=fraction, observed=measured, minimum_size=size,
                actual_ratio=avg["magnitude"]/measured, mae_floor=max(0., mae), rmse_floor=rmse,
                necessary_mae_ratio=min(4.*avg["deficit"], 6.*avg["third_deficit"])/measured,
                rules_out_mae=mae >= avg["zero_mae"]+1.e-8, rules_out_rmse=rmse >= avg["zero_rmse"]+1.e-8)
