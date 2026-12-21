"""Scalar path sums for the linear offline contact model. No changes to live neural dynamics."""
import numpy as np
from scipy.linalg import expm

from digitalfly import foothold
from digitalfly.neural import cord

TERMS = 20
DRAWS = 199
SEED = 42
MUSCLE = .012
WEIGHTS = np.array([1., 2.])/3.


def coefficients(graph, draws=DRAWS, seed=SEED):
    """Evaluate c W^j B for actual and sign-permuted networks in one sparse batch."""
    if not isinstance(draws, int) or draws < 1:
        raise ValueError("Need at least one permutation.")
    m = cord.Cord(graph)
    raw_sign = np.array([cord.SIGNS.get(v, 0) for v in graph["relays"].values()])
    if m.excluded or not np.all(abs(raw_sign) == 1):
        raise ValueError("All relays must have a modeled sign.")
    rng = np.random.default_rng(seed)
    signs = np.stack([raw_sign]+[rng.permutation(raw_sign) for _ in range(draws)])
    flip = (signs*raw_sign).T[:, :, None]
    b = m.inputs[:, :2]
    n, motors = m.n, m.pool.shape[1]
    c = m.pool[3:].sum(0)-m.pool[:3].sum(0)
    matrix = m.matrix[:, :n]
    if m.matrix[:, n:].nnz or np.any(abs(c) != 1.):
        raise ValueError("Expected a terminal, signed motor readout.")
    count = draws+1
    state = np.broadcast_to(b[:, None, :], (len(b), count, 2))
    bound = abs(b)
    signed = np.empty((count, TERMS, 2))
    for j in range(TERMS):
        signed[:, j] = (c @ state[n:].reshape(motors, -1)).reshape(count, 2)
        state = (matrix @ (state[:n]*flip).reshape(n, -1)).reshape(len(b), count, 2)
        bound = abs(matrix) @ bound[:n]
    tail = motors*bound.max(0)/(1.-m.bound)
    gains = signed.sum(1)
    minimum = abs(gains).min(0)
    if (not np.isfinite(gains).all() or np.any(minimum <= 1.e-10) or np.any(tail > minimum*1.e-9)
            or not np.allclose(gains[0], m.gains[:2], rtol=1.e-10, atol=1.e-13)):
        raise ValueError("Check the path tail and channel normalization.")
    normalized = signed/gains[:, None, :]
    mixed = normalized @ WEIGHTS
    details = dict(terms=TERMS, seed=seed, draws=draws, relays=n, motors=motors, positive=int((raw_sign > 0).sum()),
                   recurrent_edges=m.recurrent_edges, row_bound=m.bound, tail=tail.tolist(),
                   gains=gains[0].tolist(), min_absolute_gain=minimum.tolist(),
                   sign_reversals=(gains[1:]*gains[0] < 0).sum(0).tolist(),
                   channel_coefficients=normalized[0].T.tolist(), mixed=mixed[0].tolist(),
                   shuffled_gains=gains[1:].tolist(), shuffled_coefficients=mixed[1:].tolist())
    return mixed, details


def basis(hz, rate=None, *, terms=TERMS):
    """Response of each path to one held camera frame, including activation after its last neural state."""
    if hz not in (20, 30, 50, 100) or (rate is not None and (not isinstance(rate, int) or rate < hz or rate % hz)):
        raise ValueError("Require an integer number of internal updates per camera frame.")
    n = terms
    bank = np.empty((int(np.ceil(2.5*hz)), n))
    if rate is None:
        # State is neural cascade, activated copies, and a piecewise constant input.
        a = np.zeros((2*n+1, 2*n+1))
        a[:n, :n] = (np.eye(n, k=-1)-np.eye(n))/cord.TAU
        a[0, -1] = 1./cord.TAU
        a[n:2*n, :n] = np.eye(n)/MUSCLE
        a[n:2*n, n:2*n] = -np.eye(n)/MUSCLE
        advance = expm(a/hz)
        state = np.zeros(len(a))
        for i in range(len(bank)):
            state[-1] = float(i == 0)
            state = advance @ state
            bank[i] = state[n:2*n]
    else:
        neural = np.zeros(n)
        muscle = np.zeros(n)
        drive = np.empty(n)
        alpha, beta = -np.expm1(-1./(rate*np.array([cord.TAU, MUSCLE])))
        for i in range(len(bank)):
            drive[0] = float(i == 0)
            for _ in range(rate//hz):
                drive[1:] = neural[:-1]
                neural += alpha*(drive-neural)
                muscle += beta*(neural-muscle)
            bank[i] = muscle
    if not np.allclose(bank.sum(0), 1., atol=1.e-10, rtol=0):
        raise ValueError("Incomplete path response.")
    return bank


def kernels(graph, mixed, hz):
    rate = 200 if hz == 100 else 180
    sampled = basis(hz, rate)
    exact = basis(hz) @ mixed[0]
    original = (foothold.impulse(graph, hz, 0)+2*foothold.impulse(graph, hz, 1))/3.
    reconstruction = sampled @ mixed[0]
    if not np.allclose(original, reconstruction, atol=1.e-11, rtol=0.):
        raise ValueError("Decomposition disagrees with the original graph.")
    distances = {r: float(abs((basis(hz, r) @ mixed[0])-exact).sum()) for r in (rate, 900, 9000)}
    details = dict(hz=hz, original_rate=rate, original=original.tolist(), continuous=exact.tolist(),
                   reconstruction_max=float(abs(original-reconstruction).max()), l1_to_continuous=distances)
    return sampled, exact, details
