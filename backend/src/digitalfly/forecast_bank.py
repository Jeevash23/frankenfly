"""Path expansion of the offline linear BANC kernels. Each draw keeps the original gain rule."""
from functools import cached_property

import numpy as np

from digitalfly import motor_paths, nulls
from digitalfly.neural import cord

TERMS = 40


def _paths(draw, pool):
    """Return c W^j b and a rigorous upper bound on the absolute tail.

    Group successive powers of |W| into blocks of TERMS. The maximum row sum of
    the first omitted power bounds the geometric ratio between blocks, even if
    one individual row sum exceeds one after rewiring.
    """
    w = draw.matrix
    n = len(draw.inputs)
    absolute, backward = abs(w), w.T.tocsr()
    upper = np.ones(n)
    row_sum = 0.
    readout = np.zeros((n, len(pool)))
    readout[-pool.shape[1]:] = pool.T
    paths = np.empty((TERMS, len(pool), draw.inputs.shape[1]))
    for j in range(TERMS):
        paths[j] = readout.T @ draw.inputs
        readout = backward @ readout
        row_sum += upper.max()
        upper = absolute @ upper
    ratio = upper.max()
    if ratio >= 1.:
        raise ValueError("Cannot establish contraction of a forecast draw.")
    tail = pool.sum()*abs(draw.inputs).max()*row_sum*ratio/(1.-ratio)
    if draw.own_leg:
        paths *= np.tile(np.eye(6), (1, 2))
    return paths, float(tail)


def _neural_basis(hz, steps, rate):
    """Unit pulse lasting one sample, no muscle. Integrate the same synchronous substeps as Cord."""
    state, target = np.zeros(TERMS), np.zeros(TERMS)
    alpha = -np.expm1(-1./(rate*cord.TAU))
    response = np.empty((steps, TERMS))
    for i in range(steps):
        target[0] = float(i == 0)
        for _ in range(rate//hz):
            target[1:] = state[:-1]
            state += alpha*(target-state)
        response[i] = state
    return response


class Bank:
    def __init__(self, *, sensory=False, positive_a1=False, draws=nulls.FORECAST_DRAWS, seed=nulls.FORECAST_SEED):
        graph = cord.load()
        model = cord.Cord(graph)
        signs = [cord.SIGNS[t] for t in graph["relays"].values()]
        self.metadata = dict(graph_sha256=cord.SHA, draws_per_family=draws, seed=seed,
                             families=list(nulls.FORECAST_FAMILIES), terms=TERMS,
                             own="same leg" if sensory else "direct to motor",
                             targets="all sensory targets" if sensory else "descending relay targets")
        inputs = model.inputs
        if sensory:
            from digitalfly import afferents
            self.metadata.update(afferent_sha256=afferents.SHA)
            inputs = afferents.projection(graph, afferents.load())
        paths, hashes, tails = [], [], []
        for draw in nulls.forecast_draws(model.matrix, inputs, signs, sensory=sensory, draws=draws, seed=seed):
            values, bound = _paths(draw, model.pool)
            if bound > 1.e-13 or not np.isfinite(values).all():
                raise ValueError(f"Incomplete path expansion for {draw.family} draw {draw.index}.")
            paths.append(values)
            hashes.append(draw.sha256)
            tails.append(bound)
        self.metadata.update(max_tail=max(tails), wiring_sha256=hashes)
        values = np.stack(paths)
        # Decide support from wiring alone, before scoring or consulting any targets.
        if sensory:
            gains = values.sum(axis=1).reshape(len(values), 6, 2, 6).sum(axis=3)
            valid = gains.min(axis=(1, 2)) > 1.e-8
            rule = "Each sensory class must give positive support above 1e-8 to every leg."
        else:
            gains = values[:, :, 3:].sum(axis=(1, 2))-values[:, :, :3].sum(axis=(1, 2))
            valid = abs(gains[:, 1]) >= 1.e-8
            rule = "Absolute DNa02 gain must reach 1e-8."
            if positive_a1:
                valid &= gains[:, 0]/gains[:, 1] > 1.e-8
                rule += " Frame forecasts require positive DNa01 gain in DNa02 units."
        if not valid[:2].all():
            raise ValueError("Measured and own pathways must both be supported.")
        self.metadata.update(support=rule, excluded=np.flatnonzero(~valid).tolist())
        self.paths = values[valid]
        self.sensory = sensory
        self._cache = {}
        if not sensory:
            self.paths[:, :, :3] *= -1
            self.gains = self.paths.sum(axis=(1, 2))
            if (abs(self.gains[:, 1]).min() < 1.e-8
                    or not np.allclose(self.gains[0], model.gains, atol=1.e-12, rtol=0)):
                raise ValueError("Check path normalization against measured cord gains.")

    @cached_property
    def descending(self):
        """Impulse responses in DNa02 units, indexed by draw, time, leg and input."""
        if self.sensory:
            raise ValueError("Expected descending pathways.")
        basis = _neural_basis(100, 160, 100)
        h = basis @ self.paths.reshape(len(self.paths), TERMS, -1)
        return h.reshape(-1, 160, 6, 3) / self.gains[:, None, None, 1, None]

    @cached_property
    def scalar(self):
        return self.descending.sum(axis=2)

    def mixed(self, hz, *, continuous=False):
        """Each descending channel normalized separately before mixing, as in foothold."""
        if self.sensory or np.any(abs(self.gains[:, 0]) < 1.e-10):
            raise ValueError("Expected two descending channels with nonzero gains.")
        if (hz, continuous) not in self._cache:
            rate = None if continuous else (200 if hz == 100 else 180)
            basis = motor_paths.basis(hz, rate, terms=TERMS)
            mixed = (self.paths.sum(axis=2)[:, :, :2]/self.gains[:, None, :2]) @ motor_paths.WEIGHTS
            self._cache[hz, continuous] = mixed @ basis.T
        return self._cache[hz, continuous]

    def afferent(self, hz):
        """Keep phase's two within-leg-class gain constraints after each shuffle."""
        from digitalfly import phase
        if not self.sensory or hz not in (20, 30):
            raise ValueError("Expected 20 or 30 Hz sensory pathways.")
        if hz not in self._cache:
            h = _neural_basis(hz, 48, 180) @ self.paths.reshape(len(self.paths), TERMS, -1)
            self._cache[hz] = np.stack([phase.normalized(v) for v in h.reshape(-1, 48, 6, 12)])
        return self._cache[hz]
