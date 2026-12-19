"""BANC leg subnetwork. Signed rate deviations around tonic activity, all kinetics assumed."""
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import spsolve

CACHE = Path(__file__).resolve().parents[4] / ".cache/banc/cord-v1.json"
SHA = "aed9b73f2a7a5367a9dd5baa639f6723e4bc0520818e5d7d0e9d33c30ec61cf7"
TYPES = ("DNa01", "DNa02", "DNp09")
LEGS = tuple(s + "_" + leg + "_leg" for s in ("left", "right") for leg in ("front", "middle", "hind"))
SIGNS = {"acetylcholine": 1, "gaba": -1, "glutamate": -1}
TAU = .020
BASELINE_TAU = 1.
LIMIT = 25.


def load():
    try:
        raw = CACHE.read_bytes()
    except OSError as exc:
        raise ValueError("Dynamic VNC requires the local BANC cache. Run scripts/build_vnc.py.") from exc
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("Dynamic VNC cache does not match the pinned BANC graph.")
    return json.loads(raw)


def checked(data, names):
    graph = load()
    if data.sha256 != graph["brain"] or sorted(names) != list(TYPES):
        raise ValueError("Dynamic VNC requires the original balanced steering circuit with all three readouts.")
    return graph


class Cord:
    """Stateful linear relay and motor deviations with a bounded nonlinear steering readout.

    Each incoming weight is the contact fraction of the target, signed at its source.
    Left/right differences drive the two homologs as opposite half deviations. The
    single-channel recording experiment uses a zero change for the missing side.
    """
    def __init__(self, graph, recurrent=True, feedback=False):
        self.feedback = feedback
        relays, motors = graph["relays"], graph["motors"]
        nodes = {key: i for i, key in enumerate([*relays, *motors])}
        self.n = len(relays)
        self.pool = np.zeros((6, len(motors)))
        for i, leg in enumerate(motors.values()):
            self.pool[LEGS.index(leg), i] = 1.
        self.inputs = np.zeros((len(nodes), len(TYPES)))
        rows, cols, weights = [], [], []
        self.recurrent_edges = self.excluded = 0
        for pre, post, count, total in graph["edges"]:
            weight = count / total
            if pre in graph["sources"]:
                name, side = graph["sources"][pre].split("_")
                self.inputs[nodes[post], TYPES.index(name)] += weight * (.5 if side == "right" else -.5)
                continue
            sign = SIGNS.get(relays[pre])
            if not sign:
                self.excluded += 1
                continue
            if post in relays:
                if not recurrent:
                    continue
                self.recurrent_edges += 1
            rows.append(nodes[post])
            cols.append(nodes[pre])
            weights.append(weight * sign)
        self.matrix = sparse.csr_matrix((weights, (rows, cols)), shape=(len(nodes), len(nodes)))
        self.bound = float(abs(self.matrix).sum(axis=1).max())
        if self.bound >= 1:
            raise ValueError("Expected a contractive recurrent subnetwork.")
        steady = spsolve(sparse.eye(len(nodes), format="csr") - self.matrix, self.inputs)
        leg = self.pool @ steady[self.n:]
        self.gains = leg[3:].sum(axis=0) - leg[:3].sum(axis=0)
        self.scale = float(self.gains[1])
        if abs(self.scale) < 1e-8 or not np.isfinite(self.gains).all():
            raise ValueError("No DNa02 motor contrast in this network.")
        self.reset()

    def reset(self):
        self.state = np.zeros(self.matrix.shape[0])
        self.baseline = None
        self.legs = np.zeros(6)
        self.turn_hz = 0.
        self.previous_angle = None
        self.gain = np.ones(6)

    def sense_joints(self, angles, dt, contact=None):
        """Use the last completed body interval only. Six tibia angles in leg order, radians."""
        angles = np.asarray(angles, dtype=float)
        if not self.feedback or angles.shape != (6,) or not np.isfinite(angles).all() or not math.isfinite(dt) or dt <= 0:
            raise ValueError("Joint feedback requires six finite tibia angles and a positive interval.")
        if self.feedback == "stance":
            contact = np.asarray(contact)
            if contact.shape != (6,) or contact.dtype != np.bool_:
                raise ValueError("Stance feedback requires six boolean foot contacts.")
        if self.previous_angle is not None:
            speed = np.abs(angles - self.previous_angle) / dt
            # Assumed divisive inhibition. Smooth the bounded gains over 30 ms.
            if self.feedback == "stance":
                penalty = .4 * np.tanh(speed / 30.) * contact
                target = 1. + penalty.mean() - penalty
            else:
                target = 1. - .4 * np.tanh(speed / 30.)
            self.gain += -math.expm1(-dt / .030) * (target - self.gain)
        self.previous_angle = angles.copy()

    def integrate(self, contrast, dt):
        """One synchronous step of the linear cord, without baseline adaptation or saturation."""
        target = self.matrix @ self.state + self.inputs @ contrast
        self.state += -math.expm1(-dt / TAU) * (target - self.state)
        self.legs = self.pool @ self.state[self.n:]
        if self.feedback:
            if self.previous_angle is None:
                raise ValueError("Joint feedback needs a FlyGym observation before advancing.")
            self.legs *= self.gain
        return float((self.legs[3:].sum() - self.legs[:3].sum()) / self.scale)

    def advance(self, contrast, dt):
        contrast = np.asarray(contrast, dtype=float)
        if contrast.shape != (3,) or not np.isfinite(contrast).all() or not math.isfinite(dt) or dt <= 0:
            raise ValueError("Expected three finite side differences and a positive time step.")
        if self.baseline is None:
            self.baseline = contrast.copy()
        change = contrast - self.baseline
        self.baseline += -math.expm1(-dt / BASELINE_TAU) * change
        self.turn_hz = LIMIT * math.tanh(self.integrate(change, dt) / LIMIT)
        return self.turn_hz

    def describe(self):
        feedback = dict(signal="absolute tibia angular velocity", scale_rad_s=30., inhibition=.4,
                        smoothing_ms=30., source="FlyGym previous joint states", assumed=True)
        if self.feedback == "stance":
            feedback.update(mode="stance", contact="previous ground contact", centering="mean over six legs")
        return dict(**({"proprioception": feedback} if self.feedback else {}), graph_sha256=SHA, source="BANC v888 v3, doi:10.7910/DVN/7WTH1N, CC BY 4.0",
                    relays=self.n, motor_cells=self.pool.shape[1], recurrent_edges=self.recurrent_edges,
                    excluded_edges=self.excluded, row_sum_bound=self.bound, tau_s=TAU, baseline_s=BASELINE_TAU,
                    limit_hz=LIMIT, steady_contrast=dict(zip(TYPES, self.gains.tolist())),
                    note="Engineered signed deviations. ACh positive, GABA and glutamate negative, other signs "
                         "excluded. Assumed kinetics, bilateral pooling and DNa02 normalization.")
