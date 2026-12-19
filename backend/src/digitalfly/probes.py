"""Opt-in paired interventions on fresh CPU rate models. Never mutate the cached model or circuit."""
import numpy as np
from typing import Literal
from pydantic import Field
from digitalfly.api.models import CellTypeName, StrictModel
from digitalfly.neural.connectome import ConnectomeCircuit


class Probe(StrictModel):
    kind: Literal["cut", "gap", "patch"]
    source: CellTypeName
    target: CellTypeName
    strength: float = Field(default=.1, gt=0, le=1)
    source_id: str | None = Field(default=None, max_length=160)
    target_id: str | None = Field(default=None, max_length=160)

    def members(self, data):
        def group(name, neuron):
            group = data.members(name)
            if neuron is not None:
                group = np.array([i for i in group if str(data.ids[i]) == neuron], dtype=int)
            if not len(group):
                raise ValueError(f"No matching neuron for {name}.")
            return group
        a, b = group(self.source, self.source_id), group(self.target, self.target_id)
        if self.kind == "gap" and np.intersect1d(a, b).size:
            raise ValueError("Choose disjoint groups for an electrical link.")
        return a, b

    def check(self, p, data, combined):
        if p.backend != "cpu" or p.dynamics != "rate" or combined or data.provenance.get("fit"):
            raise ValueError("Use an unfitted CPU rate circuit, with a constant drive and no other interventions.")
        if len(data.ids) > 50000:
            raise ValueError("Choose a circuit with at most 50,000 neurons for a paired probe.")
        a, b = self.members(data)
        if self.kind == "cut":
            from digitalfly.neural.connectome import kept, transmitter_signs
            signs = transmitter_signs(data, p.other_transmitters)
            active = kept(data, p.synapse_threshold) & (signs[data.pre] != 0)
            if not p.global_gain or not np.any(active & np.isin(data.pre, a) & np.isin(data.post, b)):
                raise ValueError("No active connections in this direction at these settings.")


def mix(rates, a, b, fraction):
    """Symmetric all-to-all exchange, bounded and conservative even for unequal group sizes."""
    x, y = rates[a], rates[b]
    k = fraction / (len(a) + len(b))
    rates[a] += k * (y.sum() - len(b) * x)
    rates[b] += k * (x.sum() - len(a) * y)


class ProbedCircuit(ConnectomeCircuit):
    def configure_probe(self, probe, seed):
        self.probe = probe
        self.a, self.b = probe.members(self.data)
        self.donor = None
        if probe.kind == "cut":
            edges = self.W.tocoo(copy=True)
            cut = np.isin(edges.col, self.a) & np.isin(edges.row, self.b) & (edges.data != 0)
            if not cut.any():
                raise ValueError("No active connections in this direction at these settings.")
            edges.data[cut] = 0
            self.W = edges.tocsr()
            self.W.eliminate_zeros()
            return f"Cut {int(cut.sum())} active directed connections from {probe.source} to {probe.target}."
        if probe.kind == "patch":
            self.donor = ConnectomeCircuit(self.parameters, path=self.data.path, open_loop=True)
            self.donor.reset(seed)
            drive = np.zeros(len(self.rates))
            drive[self.a] = probe.strength
            self.donor.set_drive(drive)
            return (f"Replace {probe.target} activity every step with the corresponding donor neurons. "
                    f"The donor receives only {probe.source} drive at {probe.strength:g}.")
        return (f"Exchange activity between {probe.source} and {probe.target} after each step "
                f"(fraction {probe.strength:g} per ms). Assumed electrical coupling, no measured conductance.")

    def advance(self, sensors, interventions, dt=.001):
        super().advance(sensors, interventions, dt)
        if self.donor is not None:
            self.donor.advance(sensors, interventions, dt)
            self.rates[self.b] = self.donor.rates[self.b]
        elif self.probe.kind == "gap":
            mix(self.rates, self.a, self.b, self.probe.strength)


class Uncertainty(StrictModel):
    """A single reproducible wiring assumption shared by both arms of the experiment."""
    seed: int = Field(ge=0, le=2**31-1)
    spread: float = Field(default=.2, ge=0, le=1)
    unknown_excitatory_probability: float | None = Field(default=None, ge=0, le=1)

    def check(self, p, data, combined):
        from digitalfly.neural.connectome import relative_weights
        if p.backend != "cpu" or p.dynamics != "rate" or combined or relative_weights(data):
            raise ValueError("Sample weights in a CPU rate brain with synapse counts, without another probe.")
        if self.unknown_excitatory_probability is not None and p.other_transmitters != "excitatory":
            raise ValueError("Include unknown transmitters as excitatory before sampling their signs.")
        if not self.spread and self.unknown_excitatory_probability is None:
            raise ValueError("Choose a nonzero weight spread or sample the unknown signs.")

    def apply(self, model):
        from digitalfly.neural.connectome import transmitter_signs
        rng = np.random.default_rng(self.seed)
        w = model.W
        summary = (f"Assumed wiring draw {self.seed} shared by both runs. Active weights multiplied independently "
                   f"by uniform factors from {1-self.spread:g} to {1+self.spread:g}.")
        if self.unknown_excitatory_probability is not None:
            unknown = transmitter_signs(model.data, "excluded") == 0
            flip = unknown & (rng.random(len(unknown)) >= self.unknown_excitatory_probability)
            w.data[flip[w.indices]] *= -1
            summary += (f" Unknown transmitters sampled once per presynaptic neuron, "
                        f"P(excitatory) = {self.unknown_excitatory_probability:g}. "
                        f"{int(flip.sum())} of {int(unknown.sum())} assigned inhibitory.")
        if self.spread:
            w.data *= rng.uniform(1-self.spread, 1+self.spread, w.nnz)
        return summary
