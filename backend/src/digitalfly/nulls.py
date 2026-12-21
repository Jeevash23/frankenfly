"""Shuffled-wiring comparisons: score a circuit against many null (rewired) versions of itself.

    from digitalfly import nulls
    from digitalfly.api.models import ConnectomeParameters
    from digitalfly.neural.connectome import load_circuit
    p = ConnectomeParameters(circuit="fafb783-steering")
    data = load_circuit(p.circuit)
    d = nulls.draw(data, "cell-type", seed=3, parameters=p)
    nulls.preservation(data, d, p)["violations"]          # [] when the draw kept all it claims to keep
    path = nulls.write_draw(data, d, folder)               # a digitalfly-circuit file any analysis can load
    rows = nulls.run(p, ["degree", "cell-type"], draws=100, workers=2)
    nulls.compare(rows)

Every family keeps the neurons and their labels (cell type, side, super class, transmitter) and the number of
connections, and changes only which neurons connect and with how many synapses. Families that move connections keep
each connection's presynaptic neuron and synapse count and permute postsynaptic ends among the connections of a group
(stub permutation), so out-degree, in-degree within the group, out-strength and the sign of every connection (which
sits on the presynaptic neuron here) stay as they were:

  weights        topology fixed; synapse counts permuted across all connections
  degree         one group: every connection
  strength       groups by synapse count: every neuron also keeps its input synapses (in-strength) exactly
  side           groups by (presynaptic side, postsynaptic side)
  super-class    groups by (presynaptic super class, postsynaptic super class)
  cell-type      groups by (presynaptic cell type, postsynaptic cell type)
  boundary       connections out of the sensor-input population and onto the readout population fixed; the interior
                 connections form one group (an interior shuffle, after Park 2026)
  erdos-renyi    the same neurons and number of connections, pairs drawn uniformly (no self-loops or repeats) and the
                 synapse counts permuted onto them
  <family>-sign  the same, with groups also split by the presynaptic neuron's sign class under the model's sign rule:
                 every neuron keeps how many excitatory, inhibitory and sign-excluded inputs it has (weights-sign
                 permutes synapse counts within a sign class; erdos-renyi-sign draws each class's connections from that
                 class's neurons)

Self-loops and repeated pairs. Permuting postsynaptic ends can create both. By default ("repair") they are removed by
random swaps of postsynaptic ends between connections of the same group, which keep every count above; a group that
cannot be repaired in 200 rounds keeps its measured wiring and the draw says so. Self-connections that the measured
wiring itself has (the larva's; the FlyWire circuits have none) stay where they are under "repair" and in the
Erdős–Rényi families. multi_edges="keep" leaves self-loops and repeats and lets measured self-connections move, as an
earlier whole-brain null study did; the model then sums a repeated pair's synapses.

Each draw is reproducible from (circuit SHA-256, family, the settings the family uses, seed), has a content hash of its
wiring, and comes with a preservation report that checks what the family claims to keep against the measured wiring
and flags anything claimed but not kept. It also gives how far every neuron's input and output synapses (in- and
out-strength) moved, since degree-preserving rewiring can keep every degree and still move these a lot.

The harness scores each wiring in one or both modes (Liu 2026 shows the verdict can depend on this): "fixed", the same
parameters for the measured circuit and every draw, and "retuned" (engineered), where each draw's global gain is first
set by a stated rule (RETUNE) so that it sits at the measured circuit's operating point. It reports the weight-placement
effect (the weights null) and the wiring effect (the degree and strength nulls) side by side, never summed (Bertamini et
al. 2026), and lists the scores whose effect has opposite signs in the two modes.

Circuits with relative weights (format 4, such as a region-level connectome) get the same families with weights in
place of synapse counts, except `strength`. Real weights are almost never equal, so grouping by equal weight would
leave every connection alone. For them `strength` groups connections into STRENGTH_BINS equal-count bins of the
measured weights instead (engineered): every node keeps its number of inputs in each bin ("in_degree_by_weight_bin",
claimed and checked), its input weight is not kept and how far it moved is reported, and each draw states the bin edges.
These families keep degrees or blocks, not the geometry or the exact strengths that null models for dense, spatially
embedded region graphs often keep (docs/NULLS.md). On a complete graph the degree-preserving families have nothing to
swap, so their draws keep the measured wiring; the report counts those draws.

Labels: the neurons are data-derived, the rewired wiring is a null model (engineered), re-tuning is engineered, and
results describe this simulation, not flies.
"""
from dataclasses import dataclass, field
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import tempfile
import uuid
import numpy as np
from scipy import sparse
from digitalfly import toolkit
from digitalfly.api.models import ConnectomeParameters
from digitalfly.neural import connectome
from digitalfly.neural.connectome import (CircuitData, input_population, load_circuit, relative_weights,
                                         transmitter_signs)

BASE = ("weights", "degree", "strength", "side", "super-class", "cell-type", "boundary", "erdos-renyi")
FAMILIES = tuple(f for base in BASE for f in (base, f"{base}-sign"))
# Families for region-level graphs, named explicitly (never in "base" or "all", so older command lines run as before):
# strength-sa needs relative weights, geometry needs node positions.
REGION = ("strength-sa", "geometry")
KNOWN = FAMILIES + REGION
# Undirected circuits (relative weights declared undirected): every family rewires unordered pairs and writes both
# directions. Grouped families use Maslov-Sneppen double-edge swaps within each group. A valid swap is made with
# probability 1/2 (a lazy chain, so that a group with one other arrangement does not return to the measured one after an
# even number of swaps), and a group stops after 2 × SWAP_ROUNDS valid swaps per pair, about SWAP_ROUNDS made, or after
# SWAP_ATTEMPTS attempts per pair (fewer swaps in dense groups).
SWAP_ROUNDS = 10
SWAP_ATTEMPTS = 100
# strength-sa (Milisav et al. 2025): the annealing schedule of the paper and of netneurotools' strength_preserving_rand_sa.
# Energy: mean squared error between the measured and the drawn strength of every node (in- and out-strength summed for
# directed graphs), in units of the mean measured strength so that one schedule serves every weight unit (engineered).
ANNEAL = {"stages": 100, "iterations_per_stage": 10_000, "initial_temperature": 1000., "cooling": .5,
          "energy": "mean squared error of node strengths in units of the mean measured strength",
          "accept": "lower energy, or with probability exp(−Δenergy / temperature)", "returns": "the lowest energy seen"}
# geometry (Betzel and Bassett 2018, the bin rule of the authors' code as netneurotools ports it): connection lengths are
# the Euclidean distances between node positions, cut into GEOMETRY_BINS equal-width bins between the shortest and the
# longest distance of any two nodes at different positions (nodes at one position form a bin of their own). A swap of
# (x, y) and (u, v) to (x, u) and (y, v) is made only when each new connection falls in the bin of the one it replaces.
GEOMETRY = {"bins": 10, "swaps_per_node": 20, "max_nodes": 2000,
            "rule": "equal-width bins of the Euclidean distance between node positions, from the shortest to the longest "
                    "distance between two nodes at different positions; nodes at one position form a bin of their own",
            "weights": "measured weights, sorted by the measured connections' lengths, given to the drawn connections "
                       "sorted by length (ties by connection order)"}
GROUPED = ("degree", "strength", "side", "super-class", "cell-type", "boundary")
MODES = ("fixed", "retuned")
# Re-tuning (engineered): each draw's global gain is set so that the draw sits at the measured circuit's operating point,
# the quantity behind the default gain's half-saturation criterion (docs/RESEARCH.md, "Parameters and how the defaults
# were chosen"): the largest mean readout activity over readout types and sides, both sensor inputs held at 1.0.
RETUNE = {"statistic": "largest mean readout activity over readout types and sides, both sensor inputs held at 1.0 for "
                       "500 ms (rate dynamics)",
          "search": "bisection on log(global gain) between the set gain ÷ 256 and × 256 (at most 1), 12 steps",
          "match": "the closer end of the final bracket; matched when within 0.01 of the target",
          "ms": 500, "input": 1.0, "span": 256, "steps": 12, "tolerance": .01}
MULTI_EDGES = ("repair", "keep")
STRENGTH_BINS = 10  # relative weights: the strength family's equal-count weight bins (engineered)
REPAIR_ROUNDS = 200
REPAIR_STALL = 50  # rounds without fewer bad connections before giving up (a fully connected block has no other way)
QUANTILES = (.025, .25, .5, .75, .975)
SCOPE = ("Null wirings keep the circuit's neurons and change its connections; scores are properties of this model on "
         "measured and rewired wiring, with assumed signs and engineered input and output, not evidence about flies.")
SCOPE_RELATIVE = ("Null wirings keep the circuit's nodes and change its connections; scores are properties of this model "
                  "on measured and rewired relative weights, with assumed signs and engineered input, not evidence about "
                  "the brain the weights were measured in.")
DESCRIPTIONS = {
    "weights": "Topology fixed; synapse counts permuted across all connections.",
    "degree": "Directed degree-preserving: postsynaptic ends permuted across all connections; each connection keeps its "
              "presynaptic neuron and synapse count.",
    "strength": "As degree, permuted only among connections with the same synapse count, so every neuron also keeps its "
                "input synapses (in-strength).",
    "side": "As degree, permuted only among connections with the same (presynaptic side, postsynaptic side).",
    "super-class": "As degree, permuted only among connections with the same (presynaptic, postsynaptic) super class.",
    "cell-type": "As degree, permuted only among connections with the same (presynaptic, postsynaptic) cell type.",
    "boundary": "Connections out of the sensor-input population and onto the readout population fixed; the other "
                "(interior) connections get the degree permutation among themselves.",
    "erdos-renyi": "The same neurons and number of connections; pairs drawn uniformly without self-loops or repeats; "
                   "synapse counts permuted onto them.",
    "strength-sa": "Degree-preserving Maslov-Sneppen rewiring of unordered pairs (connectedness kept when the measured "
                   "graph is connected), then the weights permuted by simulated annealing so that every node's strength "
                   "comes close to the measured one (Milisav et al. 2025). Strengths are kept approximately, not exactly.",
    "geometry": "Degree-preserving swaps made only when each new connection has the length bin of the one it replaces, "
                "so the number of connections in every length bin is kept; the measured weights are then given to the "
                "drawn connections by rank of length (Betzel and Bassett 2018).",
}
# What each check measures, for reports.
PROPERTIES = {
    "connections": "number of connections",
    "same_pairs": "the same connected (pre, post) pairs",
    "out_degree": "every neuron's out-degree",
    "in_degree": "every neuron's in-degree",
    "out_strength": "every neuron's output synapses",
    "in_strength": "every neuron's input synapses",
    "weights": "the multiset of synapse counts",
    "type_blocks": "connections between every pair of cell types",
    "type_block_synapses": "synapses between every pair of cell types",
    "super_class_blocks": "connections between every pair of super classes",
    "side_blocks": "connections between every pair of sides",
    "sign_connections": "connections from excitatory, inhibitory and sign-excluded neurons",
    "sign_synapses": "synapses from excitatory, inhibitory and sign-excluded neurons",
    "sign_in_degree": "every neuron's excitatory, inhibitory and sign-excluded in-degree",
    "boundary_connections": "every connection out of the input population or onto the readout population, with its synapses",
    "reciprocity": "the fraction of connected pairs whose reverse is connected",
    "simple": "no repeated pairs, and no self-connections except the measured ones, each left in place",
    "input_readout_hops": "the fewest active connections from each side's input population to each readout type and side",
}
# Relative weights (format 4): the same checks in words about weight, and one more, kept by the binned strength family.
RELATIVE_PROPERTIES = {
    **{k: v.replace("synapse counts", "relative weights").replace("synapses", "weight") for k, v in PROPERTIES.items()},
    "in_degree_by_weight_bin": "every node's number of inputs in each weight bin of the strength family",
}
# Only for circuits declared undirected, and only for circuits with node positions.
SYMMETRIC = {"symmetric": "every connection's reverse is present with the same weight (as many exceptions as measured)"}
LENGTHS = {"length_bins": "the number of connections in each length bin of the geometry family"}


def undirected(data) -> bool:
    """Whether a circuit's weights are declared undirected (relative weights only): each pair is two connections."""
    return relative_weights(data) and (getattr(data, "weight_info", None) or {}).get("direction") == "undirected"


def has_positions(data) -> bool:
    return getattr(data, "positions", None) is not None


def geometry_applies(data) -> bool:
    """Node positions and at most GEOMETRY["max_nodes"] nodes: the geometry null and the length measures need every
    pairwise distance. Other families never compute lengths, so they run on any circuit."""
    return has_positions(data) and len(data.ids) <= GEOMETRY["max_nodes"]


def properties(data: CircuitData | None = None) -> dict:
    """What the preservation report checks: PROPERTIES, and for relative weights RELATIVE_PROPERTIES; `symmetric`
    for an undirected circuit and `length_bins` for one with node positions. Other circuits' reports are unchanged."""
    base = RELATIVE_PROPERTIES if data is not None and relative_weights(data) else PROPERTIES
    if data is None or not (undirected(data) or geometry_applies(data)):
        return base
    return {**base, **(SYMMETRIC if undirected(data) else {}), **(LENGTHS if geometry_applies(data) else {})}


UNDIRECTED_KEEP = ("The {key} circuit is undirected, and its draws swap unordered pairs, which never makes a self-loop or "
                   "a repeated pair, so there is nothing for multi_edges keep to keep. Use repair.")
DIRECTED_SA = ("The degree family's rewiring (postsynaptic ends permuted, then repaired), then the weights permuted by "
               "simulated annealing so that every node's input and output strength comes close to the measured one "
               "(Milisav et al. 2025). Strengths are kept approximately, not exactly.")
UNDIRECTED_NOTE = (" On this undirected circuit the family rewires unordered pairs, by double-edge swaps within the same "
                   "groups where it moves partners, and writes both directions of each, so every draw stays symmetric.")


def describe_family(family: str, relative: bool = False, symmetric: bool = False) -> str:
    """The family in words; `relative` for a circuit with relative weights (format 4), `symmetric` for one declared
    undirected."""
    base, sign = _split(family)
    text = DESCRIPTIONS[base]
    if base == "strength-sa" and not symmetric:
        return DIRECTED_SA
    if base in REGION:
        return text + (UNDIRECTED_NOTE if symmetric else "")
    if relative:
        text = (f"As degree, permuted only among connections in the same weight bin ({STRENGTH_BINS} equal-count bins "
                "of the measured relative weights): every node keeps its number of inputs in each bin, and its input "
                "weight changes only within bins (reported, not kept)." if base == "strength" else
                text.replace("synapse counts", "relative weights").replace("synapse count", "weight"))
    if sign:
        text += (" Also within the presynaptic neuron's sign class: each neuron keeps its excitatory, inhibitory and "
                 "sign-excluded in-degree." if base in GROUPED else
                 " Synapse counts permuted only within a sign class." if base == "weights" else
                 " Each sign class keeps its number of connections, drawn from that class's neurons.")
    return text + (UNDIRECTED_NOTE if symmetric else "")


def _split(family: str) -> tuple[str, bool]:
    if family not in KNOWN:
        raise ValueError(f"{family!r} is not a null family; choose from {', '.join(KNOWN)}.")
    return family.removesuffix("-sign"), family.endswith("-sign")


def families(text: str | None) -> list[str]:
    """Family names from a comma-separated list; "all" is the sixteen families of every circuit, "base" the eight
    without -sign. The region-level families (REGION) are named one by one."""
    if not text or text == "base":
        return list(BASE)
    if text == "all":
        return list(FAMILIES)
    names = [f.strip() for f in text.split(",") if f.strip()]
    for name in names:
        _split(name)
    return list(dict.fromkeys(names))


def settings_for(family: str, parameters: ConnectomeParameters, multi_edges: str = "repair",
                 data: CircuitData | None = None) -> dict:
    """The settings a family's draws depend on (with the circuit's SHA-256, the family and the seed, they fix a draw).
    With `data` of relative weights, the strength family's number of weight bins too."""
    base, sign = _split(family)
    if multi_edges not in MULTI_EDGES:
        raise ValueError(f"multi_edges must be one of {', '.join(MULTI_EDGES)}.")
    result = {}
    if base in GROUPED:
        result["multi_edges"] = multi_edges
    if sign:
        result["other_transmitters"] = parameters.other_transmitters
    if base == "boundary":
        result["input_types"], result["readout_types"] = parameters.input_types, parameters.readout_types
    if base == "strength" and data is not None and relative_weights(data):
        result["weight_bins"] = STRENGTH_BINS
    if base == "strength-sa":
        result.update(swap_rounds=SWAP_ROUNDS, anneal={k: v for k, v in ANNEAL.items() if not isinstance(v, str)})
    if base == "geometry":
        result["length_bins"], result["swaps_per_node"] = GEOMETRY["bins"], GEOMETRY["swaps_per_node"]
    if data is not None and undirected(data):  # only undirected circuits: their draws are made from unordered pairs
        result["direction"] = "undirected"
        if base in GROUPED:
            result.update(swap_rounds=SWAP_ROUNDS, swap_attempts=SWAP_ATTEMPTS)
    return result


def claims(family: str, data: CircuitData | None = None, parameters: ConnectomeParameters | None = None,
           multi_edges: str = "repair") -> list[str]:
    """What a family keeps by construction (the preservation report checks each). Only what is kept exactly is
    claimed: strength-sa keeps strengths approximately, and the report gives by how much instead."""
    base, sign = _split(family)
    pairs = data is not None and undirected(data)
    if base in REGION:
        kept = ["connections", "out_degree", "in_degree", "weights", "sign_connections", "simple", "symmetric"]
        if base == "geometry":
            kept.append("length_bins")
        return [p for p in properties(data) if p in kept]
    if base == "weights":
        kept = ["connections", "same_pairs", "out_degree", "in_degree", "weights", "type_blocks", "super_class_blocks",
                "side_blocks", "sign_connections", "sign_in_degree", "reciprocity", "simple"]
        if data is not None and parameters is not None and connectome.kept(data, parameters.synapse_threshold).all():
            kept.append("input_readout_hops")  # no connection can fall below the threshold
        if sign:
            kept.append("sign_synapses")
    elif base == "erdos-renyi":
        kept = ["connections", "weights", "simple"] + (["sign_connections", "sign_synapses"] if sign else [])
    else:
        kept = ["connections", "out_degree", "in_degree", "out_strength", "weights", "sign_connections", "sign_synapses"]
        kept += {"strength": ["in_strength"], "side": ["side_blocks"], "super-class": ["super_class_blocks"],
                 "cell-type": ["type_blocks", "type_block_synapses"], "boundary": ["boundary_connections"]}.get(base, [])
        if base == "strength" and data is not None and relative_weights(data):  # binned: keeps in-degree per bin
            kept = [k for k in kept if k != "in_strength"] + ["in_degree_by_weight_bin"]
        if sign:
            kept.append("sign_in_degree")
        if multi_edges == "repair":
            kept.append("simple")
        if pairs:  # a swap moves a pair's far end, so output weight and, without sign groups, sign weights move
            kept = [k for k in kept if k != "out_strength" and (sign or k != "sign_synapses")]
    if pairs:
        kept.append("symmetric")
    return [p for p in properties(data) if p in kept]


@dataclass
class Draw:
    """One null wiring of a circuit: the new connection arrays and what made them."""
    family: str
    seed: int
    settings: dict
    parent_key: str
    parent_sha256: str
    pre: np.ndarray
    post: np.ndarray
    synapses: np.ndarray
    repair: dict = field(default_factory=dict)
    binning: dict = field(default_factory=dict)  # relative weights, strength family: the weight bins (weight_bins)
    details: dict = field(default_factory=dict)  # strength-sa: the annealing record; geometry: the swaps and length bins

    @property
    def wiring_sha256(self) -> str:
        return wiring_hash(self.pre, self.post, self.synapses)

    @property
    def name(self) -> str:
        """A circuit name (file stem) that cannot be mistaken for the measured circuit's."""
        tail = f"-{self.family}-s{self.seed}-{self.wiring_sha256[:8]}"
        return f"null-{self.parent_key[:64 - 5 - len(tail)]}{tail}"


def wiring_hash(pre, post, synapses) -> str:
    """SHA-256 of the connections as a set: sorted (pre, post, synapses), little-endian int64, int64, float64."""
    pre, post, synapses = (np.asarray(a) for a in (pre, post, synapses))
    order = np.lexsort((synapses, post, pre))
    digest = hashlib.sha256()
    for array, kind in ((pre, "<i8"), (post, "<i8"), (synapses, "<f8")):
        digest.update(np.ascontiguousarray(array[order], dtype=kind).tobytes())
    return digest.hexdigest()


def _rng(data: CircuitData, family: str, settings: dict, seed: int) -> np.random.Generator:
    text = json.dumps({"circuit_sha256": data.sha256, "family": family, "settings": settings, "seed": int(seed)},
                      sort_keys=True)
    return np.random.default_rng(int.from_bytes(hashlib.sha256(text.encode()).digest()[:16], "little"))


def weight_bins(weights, bins: int = STRENGTH_BINS) -> tuple[np.ndarray, dict]:
    """(bin of each weight, description): equal-count bins of the measured relative weights, cut at their quantiles;
    equal weights share a bin, so tied quantiles leave some bins empty. The description gives the edges, the counts and
    the largest ratio of the highest to the lowest weight within a bin."""
    weights = np.asarray(weights, dtype=np.float64)
    edges = np.quantile(weights, np.linspace(0, 1, bins + 1)) if weights.size else np.zeros(bins + 1)
    index = np.searchsorted(edges[1:-1], weights, side="right").astype(np.int64)
    counts = np.bincount(index, minlength=bins)
    ratios = [float(weights[index == b].max() / weights[index == b].min()) for b in range(bins) if counts[b]]
    return index, {"bins": bins, "rule": "equal-count bins of the measured weights, cut at their quantiles (engineered)",
                   "edges": edges.tolist(), "counts": counts.tolist(),
                   "largest_ratio_within_bin": max(ratios, default=1.)}


def _codes(values) -> np.ndarray:
    return np.unique(np.asarray(values, dtype=str), return_inverse=True)[1].astype(np.int64)


def _sign_class(data: CircuitData, other_transmitters: str) -> np.ndarray:
    """0 for inhibitory, 1 for sign-excluded, 2 for excitatory: per neuron, under the model's sign rule."""
    return (transmitter_signs(data, other_transmitters) + 1).astype(np.int64)


def _groups(columns: list[np.ndarray], size: int) -> np.ndarray:
    if not columns:
        return np.zeros(size, dtype=np.int64)
    return np.unique(np.stack(columns, axis=1), axis=0, return_inverse=True)[1].reshape(-1).astype(np.int64)


def _permute_within(groups: np.ndarray, values: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Values permuted uniformly among positions with the same group (as an earlier whole-brain null study did)."""
    base = np.argsort(groups, kind="stable")
    shuffled = np.lexsort((rng.random(groups.size), groups))
    out = values.copy()
    out[base] = values[shuffled]
    return out


def _bad(n: int, pre, post, rng, fixed=None) -> np.ndarray:
    """Self-loops, and every copy of a repeated pair but one (chosen at random, but a `fixed` connection first, so
    that the copies marked are ones that may move)."""
    key = pre * n + post
    order = np.lexsort((rng.random(key.size), key) if fixed is None else (rng.random(key.size), ~fixed, key))
    repeated = np.zeros(key.size, dtype=bool)
    repeated[order[1:][key[order][1:] == key[order][:-1]]] = True
    return repeated | (pre == post)


def _repair(n, pre, post, groups, movable, rng, rounds=REPAIR_ROUNDS, hold_fixed=False) -> tuple[np.ndarray, dict]:
    """Remove self-loops and repeated pairs among movable connections by swapping postsynaptic ends with random
    connections of the same group; each swap keeps every degree and every group's count. Stops after `rounds` rounds,
    or after REPAIR_STALL rounds without progress, and returns the groups still bad, which the caller restores to their
    measured wiring. With `hold_fixed`, a repeated pair of a fixed and a movable connection moves the movable one."""
    post = post.copy()
    fixed = None if movable.all() or not hold_fixed else ~movable
    members = np.flatnonzero(movable)
    if not members.size:
        return post, {"swaps": 0, "rounds": 0, "unrepaired_groups": []}
    members = members[np.argsort(groups[members], kind="stable")]
    labels, first, counts = np.unique(groups[members], return_index=True, return_counts=True)
    swaps, fewest, since = 0, None, 0
    for round_ in range(rounds):
        bad = np.flatnonzero(_bad(n, pre, post, rng, fixed) & movable)
        if not bad.size:
            return post, {"swaps": swaps, "rounds": round_, "unrepaired_groups": []}
        if fewest is None or bad.size < fewest:
            fewest, since = bad.size, 0
        else:
            since += 1
            if since >= REPAIR_STALL:
                break
        slot = np.searchsorted(labels, groups[bad])
        partner = members[first[slot] + (rng.random(bad.size) * counts[slot]).astype(np.int64)]
        new_a, new_b = pre[bad] * n + post[partner], pre[partner] * n + post[bad]
        keys = np.sort(pre * n + post)
        def taken(k):
            at = np.searchsorted(keys, k)
            return (at < keys.size) & (keys[np.minimum(at, keys.size - 1)] == k)
        ok = (partner != bad) & (pre[bad] != post[partner]) & (pre[partner] != post[bad]) & (new_a != new_b) \
            & ~taken(new_a) & ~taken(new_b)
        bad, partner, new_a, new_b = bad[ok], partner[ok], new_a[ok], new_b[ok]
        # One swap per connection and per new pair in a round, so accepted swaps cannot collide with each other.
        involved, seen = np.concatenate([bad, partner]), np.concatenate([new_a, new_b])
        _, inv, cnt = np.unique(involved, return_inverse=True, return_counts=True)
        _, kinv, kcnt = np.unique(seen, return_inverse=True, return_counts=True)
        single = (cnt[inv] == 1) & (kcnt[kinv] == 1)
        keep = single[:bad.size] & single[bad.size:]
        bad, partner = bad[keep], partner[keep]
        post[bad], post[partner] = post[partner], post[bad]
        swaps += int(bad.size)
    bad = np.flatnonzero(_bad(n, pre, post, rng, fixed) & movable)
    return post, {"swaps": swaps, "rounds": round_ + 1, "unrepaired_groups": sorted(set(groups[bad].tolist()))}


def _erdos_renyi(n: int, count: int, pres: np.ndarray, rng, taken: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """`count` distinct pairs (pre from `pres`, post any neuron), no self-loops and none of the keys in `taken`."""
    if count > pres.size * (n - 1):
        raise ValueError("Too many connections for an Erdős–Rényi draw from these neurons.")
    chosen = np.array([], dtype=np.int64)
    while chosen.size < count:
        want = int((count - chosen.size) * 1.2) + 64
        a, b = pres[rng.integers(0, pres.size, want)], rng.integers(0, n, want)
        key = a[a != b] * n + b[a != b]
        key = key[~np.isin(key, taken) & ~np.isin(key, chosen)]
        _, first = np.unique(key, return_index=True)
        chosen = np.concatenate([chosen, key[np.sort(first)]])
    chosen = chosen[:count]
    return chosen // n, chosen % n


# ---------------------------------------------------------------------------------------------------------------------
# Undirected circuits: unordered pairs, double-edge swaps, and the two region-level families.

def _pairs(data: CircuitData):
    """An undirected circuit's connections as unordered pairs: (indices of the self-connections, x, y with x < y, the
    index of x → y, the index of y → x). Refused when a connection lacks its reverse."""
    n, pre, post = len(data.ids), data.pre, data.post
    key = pre * n + post
    order = np.argsort(key, kind="stable")
    forward = np.flatnonzero(pre < post)
    reverse = post[forward] * n + pre[forward]
    at = np.minimum(np.searchsorted(key[order], reverse), max(key.size - 1, 0))
    found = key[order][at] == reverse if key.size else np.zeros(0, dtype=bool)
    if not found.all() or int((pre > post).sum()) != forward.size:
        raise ValueError(f"The {data.key} circuit declares undirected weights, but {int((~found).sum()) or 'some'} of its "
                         "connections lack their reverse connection, so it cannot be rewired as unordered pairs.")
    return np.flatnonzero(pre == post), pre[forward].copy(), post[forward].copy(), forward, order[at]


def _undirected_wiring(data: CircuitData, loops, x, y, forward_weight, backward_weight):
    """Both directions of every pair, after the measured self-connections: (pre, post, weights)."""
    return (np.concatenate([data.pre[loops], x, y]), np.concatenate([data.post[loops], y, x]),
            np.concatenate([data.synapses[loops], forward_weight, backward_weight]))


def _orient(x, y, wf, wb, left, right):
    """Orient each pair so that its x side has the smaller label (left = label of x's side, right = of y's side): the
    pair keeps its weights, swapped with its ends. Returns the oriented arrays and each side's label code."""
    rows = np.unique(np.concatenate([left, right]), axis=0, return_inverse=True)[1].reshape(-1)
    lx, ly = rows[:x.size], rows[x.size:]
    flip = ly < lx
    return (np.where(flip, y, x), np.where(flip, x, y), np.where(flip, wb, wf), np.where(flip, wf, wb),
            np.where(flip, ly, lx), np.where(flip, lx, ly))


def _connected(n: int, x, y) -> bool:
    """Whether the graph of these pairs links every node into one component."""
    if n <= 1:
        return True
    from scipy.sparse import csgraph
    graph = sparse.csr_matrix((np.ones(x.size), (x, y)), shape=(n, n))
    return csgraph.connected_components(graph, directed=False)[0] == 1


def _swap_pairs(n: int, x, y, wf, wb, groups, flippable, rng, keep_connected: bool = False):
    """Maslov-Sneppen double-edge swaps of unordered pairs: (a, b) and (c, d) become (a, d) and (c, b) when the four
    nodes differ and neither new pair exists, so every node keeps its number of pairs. Only pairs of the same group are
    swapped, oriented so that a and c share a label and b and d share one; a pair of a group whose two sides share a
    label may also be turned round first (a coin per attempt). A pair keeps its weights with its x end. Groups below 0
    stay where they are. A valid swap is made with probability 1/2 (a lazy chain), and each group stops after
    2 × SWAP_ROUNDS valid swaps per pair or SWAP_ATTEMPTS attempts per pair. With `keep_connected`, a swap that would
    split the graph is not valid (as in BCT's randmio_und_connected)."""
    x, y, wf, wb = x.tolist(), y.tolist(), wf.tolist(), wb.tolist()
    present = {min(a, b) * n + max(a, b) for a, b in zip(x, y)}
    neighbours = None
    if keep_connected:
        neighbours = [set() for _ in range(n)]
        for a, b in zip(x, y):
            neighbours[a].add(b), neighbours[b].add(a)

    def rewire(old, new):
        for p, q in old:
            neighbours[p].discard(q), neighbours[q].discard(p)
        for p, q in new:
            neighbours[p].add(q), neighbours[q].add(p)

    def stays_connected(a, b, c, d) -> bool:
        """After the swap, a still reaches b, c and d, so no node is cut off (the graph was connected before)."""
        rewire(((a, b), (c, d)), ((a, d), (c, b)))
        seen, todo, goals = {a}, [a], {b, c, d}
        while todo and goals:
            for nxt in neighbours[todo.pop()]:
                if nxt not in seen:
                    seen.add(nxt), todo.append(nxt), goals.discard(nxt)
        rewire(((a, d), (c, b)), ((a, b), (c, d)))
        return not goals
    attempts = swaps = valid = unchanged = moved_groups = 0
    groups = np.asarray(groups)
    for g in np.unique(groups[groups >= 0]).tolist():
        members = np.flatnonzero(groups == g)
        m = members.size
        if m < 2:
            continue
        moved_groups += 1
        target, limit, done, proposed, tried = 2 * SWAP_ROUNDS * m, SWAP_ATTEMPTS * m, 0, 0, 0
        flip_ok = bool(flippable[g])
        while tried < limit and proposed < target:
            chunk = rng.random((min(limit - tried, 65_536), 4))
            picks = (chunk[:, :2] * m).astype(np.int64).clip(0, m - 1)
            for (i, j), coin, lazy in zip(members[picks].tolist(), (chunk[:, 2] < .5).tolist(),
                                          (chunk[:, 3] < .5).tolist()):
                tried += 1
                if i == j:
                    continue
                a, b, c, d = x[i], y[i], x[j], y[j]
                turned = flip_ok and coin
                if turned:
                    c, d = d, c
                k1, k2 = min(a, d) * n + max(a, d), min(c, b) * n + max(c, b)
                if a == c or a == d or b == c or b == d or k1 in present or k2 in present:
                    continue
                if neighbours is not None and not stays_connected(a, b, c, d):
                    continue
                proposed += 1
                if not lazy:
                    present.discard(min(a, b) * n + max(a, b)), present.discard(min(c, d) * n + max(c, d))
                    present.add(k1), present.add(k2)
                    if neighbours is not None:
                        rewire(((a, b), (c, d)), ((a, d), (c, b)))
                    y[i] = d
                    if turned:
                        wf[j], wb[j] = wb[j], wf[j]
                    x[j], y[j] = c, b
                    done += 1
                if proposed >= target:
                    break
        attempts, swaps, valid, unchanged = attempts + tried, swaps + done, valid + proposed, unchanged + (done == 0)
    info = {"method": "Maslov-Sneppen double-edge swaps of unordered pairs within groups, each valid swap made with "
                      "probability 1/2", "attempts": attempts, "valid_swaps": valid, "swaps": swaps,
            "groups_with_two_or_more_pairs": moved_groups, "groups_restored": unchanged, "keep_connected": keep_connected}
    return (np.array(x, dtype=np.int64), np.array(y, dtype=np.int64), np.array(wf, dtype=np.float64),
            np.array(wb, dtype=np.float64), info)


def _erdos_renyi_pairs(n: int, count: int, first, second, rng, taken: set) -> tuple[np.ndarray, np.ndarray]:
    """`count` distinct unordered pairs, one end from `first` and the other from `second` (the same set for pairs
    within one class), no self-loops and none of the keys in `taken`, which is updated."""
    first, second = np.asarray(first), np.asarray(second)
    same = np.array_equal(first, second)
    room = first.size * (first.size - 1) // 2 if same else int(np.intersect1d(first, second).size == 0) * first.size * second.size
    if not same and np.intersect1d(first, second).size:
        raise ValueError("Pair classes must be the same set or disjoint.")
    if count > room - sum(1 for k in taken if (k // n in first and k % n in second) or (k // n in second and k % n in first)):
        raise ValueError("Too many connections for an Erdős–Rényi draw of unordered pairs from these nodes.")
    xs, ys = [], []
    while len(xs) < count:
        want = int((count - len(xs)) * 1.2) + 64
        a, b = first[rng.integers(0, first.size, want)], second[rng.integers(0, second.size, want)]
        for p, q in zip(a.tolist(), b.tolist()):
            k = min(p, q) * n + max(p, q)
            if p != q and k not in taken:
                taken.add(k), xs.append(p), ys.append(q)
                if len(xs) == count:
                    break
    return np.array(xs, dtype=np.int64), np.array(ys, dtype=np.int64)


def _draw_undirected(data: CircuitData, base: str, sign: bool, settings: dict, rng, parameters, sign_of, made: dict):
    """A draw of an undirected circuit: unordered pairs are rewired and written in both directions, so the draw is as
    symmetric as the measured wiring. Measured self-connections stay where they are with their weights."""
    n = len(data.ids)
    loops, x, y, i_xy, i_yx = _pairs(data)
    wf, wb = data.synapses[i_xy].copy(), data.synapses[i_yx].copy()
    node_label = sign_of if sign else np.zeros(n, dtype=np.int64)
    if base in ("weights", "erdos-renyi"):
        x, y, wf, wb, lx, ly = _orient(x, y, wf, wb, node_label[x][:, None], node_label[y][:, None])
        groups = _groups([lx, ly], x.size)
        if base == "weights":
            order = _permute_within(groups, np.arange(x.size), rng)
            return Draw(**made, **dict(zip(("pre", "post", "synapses"), _undirected_wiring(data, loops, x, y, wf[order], wb[order]))))
        taken = set((data.pre[loops] * n + data.post[loops]).tolist())
        new_x, new_y, new_f, new_b = [], [], [], []
        for g in np.unique(groups).tolist():
            members = np.flatnonzero(groups == g)
            first = np.flatnonzero(node_label == node_label[x[members[0]]])
            second = np.flatnonzero(node_label == node_label[y[members[0]]])
            a, b = _erdos_renyi_pairs(n, members.size, first, second, rng, taken)
            order = members[rng.permutation(members.size)]
            new_x.append(a), new_y.append(b), new_f.append(wf[order]), new_b.append(wb[order])
        cat = (lambda parts: np.concatenate(parts) if parts else np.zeros(0))
        return Draw(**made, **dict(zip(("pre", "post", "synapses"), _undirected_wiring(
            data, loops, cat(new_x).astype(np.int64), cat(new_y).astype(np.int64), cat(new_f), cat(new_b)))))
    # Grouped families: double-edge swaps within the groups the directed family uses, read on each side of a pair.
    columns_x, columns_y, binning = [node_label[x]], [node_label[y]], {}
    if base == "strength" and relative_weights(data):
        index, binning = weight_bins(data.synapses, settings["weight_bins"])
        columns_x.append(index[i_xy]), columns_y.append(index[i_yx])
    elif base == "strength":
        codes = _codes(data.synapses)
        columns_x.append(codes[i_xy]), columns_y.append(codes[i_yx])
    elif base == "side":
        side = _codes(data.side)
        columns_x.append(side[x]), columns_y.append(side[y])
    elif base == "super-class":
        sc = _codes(data.super_class)
        columns_x.append(sc[x]), columns_y.append(sc[y])
    elif base == "cell-type":
        columns_x.append(data.type_index[x]), columns_y.append(data.type_index[y])
    movable = np.ones(x.size, dtype=bool)
    if base == "boundary":
        left, right, readouts = populations(data, parameters)
        inputs = np.zeros(n, dtype=bool)
        inputs[np.concatenate([left, right])] = True
        outputs = np.zeros(n, dtype=bool)
        for name, _, _ in readouts:
            outputs[data.type_members[name]] = True
        if not inputs.any() and not outputs.any():
            raise ValueError(f"The boundary null keeps the connections out of the input population and onto the readout "
                             f"population, and the {data.key} circuit has neither, so it would be the degree null "
                             "under another name. Name input cell types (input_types) or use degree.")
        movable = ~(inputs[x] | inputs[y] | outputs[x] | outputs[y])  # either direction touches the boundary
    x, y, wf, wb, lx, ly = _orient(x, y, wf, wb, np.stack(columns_x, axis=1), np.stack(columns_y, axis=1))
    groups = _groups([lx, ly], x.size)
    flippable = np.zeros(int(groups.max(initial=-1)) + 1, dtype=bool)
    flippable[groups[lx == ly]] = True
    groups = np.where(movable, groups, -1)
    x, y, wf, wb, info = _swap_pairs(n, x, y, wf, wb, groups, flippable, rng)
    pre, post, synapses = _undirected_wiring(data, loops, x, y, wf, wb)
    return Draw(**made, pre=pre, post=post, synapses=synapses, repair={"policy": "repair", **info}, binning=binning)


def _anneal(n: int, out_a, out_b, in_a, in_b, weights, target_out, target_in, rng, directed: bool) -> tuple[list, dict]:
    """Simulated annealing of weight placement (Milisav et al. 2025, ANNEAL's schedule): a move swaps the weights of
    two connection slots and is accepted when it lowers the energy, or with probability exp(−Δ / temperature). Slot k
    adds weights[k][0] to the output strength of out_a[k] and the input strength of in_a[k], and weights[k][1] (a pair's
    reverse weight, or 0) to out_b[k] and in_b[k]. Energy: mean squared strength error over nodes, in units of the mean
    measured strength, for output strength (undirected) or output plus input strength (directed). Pure Python floats
    and the seeded generator only, so the result depends on the seed alone. Returns the order of the weights at the
    lowest energy seen and a record."""
    m = len(weights)
    scale = sum(target_out) / n if n else 0.
    scale = scale if scale > 0 else 1.
    f = [w[0] / scale for w in weights]
    b = [w[1] / scale for w in weights]
    r_out = [-t / scale for t in target_out]
    r_in = [-t / scale for t in target_in]
    for k in range(m):
        r_out[out_a[k]] += f[k]; r_out[out_b[k]] += b[k]
        r_in[in_a[k]] += f[k]; r_in[in_b[k]] += b[k]
    def energy():
        e = math.fsum(v * v for v in r_out) / n
        return e + math.fsum(v * v for v in r_in) / n if directed else e
    order, start = list(range(m)), energy()
    current = best = start
    best_order, accepted, temperature = order[:], 0, ANNEAL["initial_temperature"]
    if m >= 2:
        for _ in range(ANNEAL["stages"]):
            picks = rng.integers(0, m, size=(ANNEAL["iterations_per_stage"], 2)).tolist()
            draws = rng.random(ANNEAL["iterations_per_stage"]).tolist()
            for (i, j), u in zip(picks, draws):
                if i == j:
                    continue
                ti, tj = order[i], order[j]
                df, db = f[tj] - f[ti], b[tj] - b[ti]
                if df == 0 and db == 0:
                    order[i], order[j] = tj, ti
                    continue
                change_out, change_in = {}, {}
                for table, node, delta in ((change_out, out_a[i], df), (change_out, out_b[i], db),
                                           (change_out, out_a[j], -df), (change_out, out_b[j], -db)):
                    table[node] = table.get(node, 0.) + delta
                if directed:
                    for table, node, delta in ((change_in, in_a[i], df), (change_in, in_b[i], db),
                                               (change_in, in_a[j], -df), (change_in, in_b[j], -db)):
                        table[node] = table.get(node, 0.) + delta
                delta_energy = sum((r_out[k] + v) ** 2 - r_out[k] ** 2 for k, v in change_out.items())
                delta_energy += sum((r_in[k] + v) ** 2 - r_in[k] ** 2 for k, v in change_in.items())
                delta_energy /= n
                if delta_energy <= 0 or (delta_energy < 700 * temperature and u < math.exp(-delta_energy / temperature)):
                    for k, v in change_out.items():
                        r_out[k] += v
                    for k, v in change_in.items():
                        r_in[k] += v
                    order[i], order[j] = tj, ti
                    current += delta_energy
                    accepted += 1
                    if current < best:
                        best, best_order = current, order[:]
            temperature *= ANNEAL["cooling"]
    return best_order, {"schedule": {k: v for k, v in ANNEAL.items()}, "strength_unit": scale,
                        "initial_energy": start, "lowest_energy": best, "accepted_moves": accepted,
                        "final_temperature": temperature}


def _strength_sa(data: CircuitData, settings: dict, rng, parameters, made: dict) -> "Draw":
    """strength-sa: degree-preserving rewiring, then weights placed by simulated annealing so that every node's strength
    comes close to the measured one (Milisav et al. 2025). Undirected circuits: Maslov-Sneppen swaps of unordered pairs,
    keeping the graph connected when the measured one is (as netneurotools does), and output strength matched.
    Directed circuits: the degree family's rewiring (stub permutation and repair), and in- and output strength matched."""
    if not relative_weights(data):
        raise ValueError(f"The strength-sa null places relative weights to match each node's strength, and the {data.key} "
                         "circuit holds synapse counts. Use the strength null, which keeps input synapses exactly.")
    n = len(data.ids)
    target_out = _sums(data.pre, data.synapses, n, True).tolist()
    target_in = _sums(data.post, data.synapses, n, True).tolist()
    if undirected(data):
        loops, x, y, i_xy, i_yx = _pairs(data)
        connected = _connected(n, x, y)
        x, y, wf, wb, info = _swap_pairs(n, x, y, data.synapses[i_xy], data.synapses[i_yx], np.zeros(x.size, dtype=np.int64),
                                         np.array([True]), rng, keep_connected=connected)
        lw = data.synapses[loops]
        # Self-connections stay in place, so they are taken out of the target and not moved.
        for node, w in zip(data.pre[loops].tolist(), lw.tolist()):
            target_out[node] -= w
            target_in[node] -= w
        weights = list(zip(wf.tolist(), wb.tolist()))
        order, record = _anneal(n, x.tolist(), y.tolist(), y.tolist(), x.tolist(), weights, target_out, target_in, rng,
                                directed=False)
        wf, wb = np.array([weights[k][0] for k in order]), np.array([weights[k][1] for k in order])
        pre, post, synapses = _undirected_wiring(data, loops, x, y, wf, wb)
    else:
        post_new, repair, _ = _directed_grouped(data, "degree", False, {"multi_edges": "repair"}, rng, parameters, "repair")
        info = {"method": "the degree family's rewiring: postsynaptic ends permuted, then repaired", **repair}
        loops = data.pre == post_new
        fixed = loops & (data.pre == data.post)
        for node, w in zip(data.pre[fixed].tolist(), data.synapses[fixed].tolist()):
            target_out[node] -= w
            target_in[node] -= w
        slots = np.flatnonzero(~fixed)
        weights = [(w, 0.) for w in data.synapses[slots].tolist()]
        a, c = data.pre[slots].tolist(), post_new[slots].tolist()
        order, record = _anneal(n, a, a, c, c, weights, target_out, target_in, rng, directed=True)
        pre, post, synapses = data.pre.copy(), post_new, data.synapses.copy()
        synapses[slots] = [weights[k][0] for k in order]
        connected = None
    record.update(rewiring=info, keep_connected=connected)
    return Draw(**made, pre=pre, post=post, synapses=synapses,
                repair={"policy": "repair", **{k: info.get(k) for k in ("swaps", "attempts", "groups_restored")}},
                details={"annealing": record})


_length_cache = {}


def length_bins(data: CircuitData, bins: int | None = None) -> tuple[np.ndarray, np.ndarray, dict]:
    """(distance matrix in mm, length-bin label matrix, description) from a circuit's node positions: GEOMETRY's rule,
    equal-width bins between the shortest and the longest distance of two nodes at different positions; label −1 for
    nodes at one position (and for a node with itself)."""
    if not has_positions(data):
        raise ValueError(f"The geometry null keeps connection lengths, and the {data.key} circuit has no node positions "
                         "(a positions block and a position per node, which a recipe can add).")
    n, bins = len(data.ids), bins or GEOMETRY["bins"]
    if n > GEOMETRY["max_nodes"]:
        raise ValueError(f"The geometry null compares every pair of nodes, and the {data.key} circuit has {n:,} nodes, "
                         f"above its limit of {GEOMETRY['max_nodes']:,}.")
    key = (data.sha256, bins)
    if key not in _length_cache:
        p = data.positions
        distance = np.sqrt(((p[:, None, :] - p[None, :, :]) ** 2).sum(axis=-1))
        positive = distance[distance > 0]
        lo, hi = (float(positive.min()), float(positive.max())) if positive.size else (0., 0.)
        edges = np.linspace(lo, hi, bins + 1)
        label = np.clip(np.searchsorted(edges, distance, side="right") - 1, 0, bins - 1).astype(np.int64)
        label[distance == 0] = -1
        _length_cache.clear()
        _length_cache[key] = (distance, label, {"bins": bins, "rule": GEOMETRY["rule"], "edges_mm": edges.tolist(),
                                                "unit": "mm", "space": data.position_info["space"]})
    return _length_cache[key]


def _geometry(data: CircuitData, settings: dict, rng, made: dict) -> "Draw":
    """geometry (Betzel and Bassett 2018, the swap rule of the authors' code as netneurotools' match_length_degree_
    distribution ports it, with replacement): pick a connection (x, y) at random, list every other connection (u, v)
    with four different nodes such that the new connections (x, u) and (y, v) are absent and fall in the length bins
    of (x, y) and (u, v), and make one of them at random; a connection with no such partner leaves the list. Undirected
    pairs may also be turned round, (u, v) as (v, u). Directed: (x → y) and (u → v) become (x → v) and (u → y). It
    stops after swaps_per_node × nodes swaps or when the list is too short. Degrees and the number of connections in
    every length bin are kept exactly. The measured weights are then given to the drawn connections by rank of length,
    so the weight-length relationship is kept approximately."""
    distance, label, described = length_bins(data, settings["length_bins"])
    n = len(data.ids)
    symmetric = undirected(data)
    if symmetric:
        loops, x, y, i_xy, i_yx = _pairs(data)
        weights_f, weights_b = data.synapses[i_xy], data.synapses[i_yx]
    else:
        loops = np.flatnonzero(data.pre == data.post)
        moving = np.flatnonzero(data.pre != data.post)
        x, y = data.pre[moving].copy(), data.post[moving].copy()
        weights_f = data.synapses[moving]
    measured_x, measured_y = x.copy(), y.copy()
    adjacency = np.zeros((n, n), dtype=bool)
    adjacency[data.pre, data.post] = True
    candidates = np.arange(x.size)
    target, swaps, tries = settings["swaps_per_node"] * n, 0, 0
    while candidates.size >= 2 and swaps < target:
        r = int(candidates[rng.integers(candidates.size)])
        tries += 1
        a, b = x[r], y[r]
        others = candidates[candidates != r]
        u, v = x[others], y[others]
        ok = (u != a) & (u != b) & (v != a) & (v != b)
        if symmetric:  # (a, b), (u, v) → (a, u), (b, v), or with (u, v) turned round, (a, v), (b, u)
            one = ok & (label[a, u] == label[a, b]) & (label[b, v] == label[u, v]) & ~adjacency[a, u] & ~adjacency[b, v]
            two = ok & (label[a, v] == label[a, b]) & (label[b, u] == label[u, v]) & ~adjacency[a, v] & ~adjacency[b, u]
        else:  # (a → b), (u → v) → (a → v), (u → b)
            one = ok & (label[a, v] == label[a, b]) & (label[u, b] == label[u, v]) & ~adjacency[a, v] & ~adjacency[u, b]
            two = np.zeros_like(one)
        options = np.concatenate([np.flatnonzero(one), np.flatnonzero(two) + others.size])
        if not options.size:
            candidates = candidates[candidates != r]
            continue
        pick = int(options[rng.integers(options.size)])
        q, turned = int(others[pick % others.size]), pick >= others.size
        u, v = (y[q], x[q]) if turned else (x[q], y[q])
        if symmetric:
            adjacency[[a, b, u, v], [b, a, v, u]] = False
            adjacency[[a, u, b, v], [u, a, v, b]] = True
            x[r], y[r], x[q], y[q] = a, u, b, v
        else:
            adjacency[[a, u], [b, v]] = False
            adjacency[[a, u], [v, b]] = True
            y[r], y[q] = v, b
        swaps += 1
    # Weights by rank of length: the measured weights sorted by their connection's length go to the drawn connections
    # sorted by theirs (ties broken by connection order), so the weight multiset is exact.
    before = np.lexsort((np.arange(x.size), distance[measured_x, measured_y]))
    after = np.lexsort((np.arange(x.size), distance[x, y]))
    placed_f = np.empty(x.size)
    placed_f[after] = weights_f[before]
    if symmetric:
        placed_b = np.empty(x.size)
        placed_b[after] = weights_b[before]
        pre, post, synapses = _undirected_wiring(data, loops, x, y, placed_f, placed_b)
    else:
        pre = np.concatenate([data.pre[loops], x])
        post = np.concatenate([data.post[loops], y])
        synapses = np.concatenate([data.synapses[loops], placed_f])
    record = {"swaps": swaps, "target_swaps": target, "tries": tries,
              "stopped": "target reached" if swaps >= target else "no connection left with a partner to swap",
              "lengths": described}
    return Draw(**made, pre=pre, post=post, synapses=synapses, repair={"policy": "repair", "swaps": swaps},
                details={"geometry": record})


def populations(data: CircuitData, parameters: ConnectomeParameters):
    """(left input neurons, right input neurons, [(readout type, left neurons, right neurons)]) as the model uses them."""
    left, right = input_population(data, parameters.input_types)
    types = parameters.readout_types or data.defaults["readout_types"]
    return left, right, [(t, data.members(t, "left"), data.members(t, "right")) for t in types]


def draw(data: CircuitData, family: str, seed: int, parameters: ConnectomeParameters | None = None,
         multi_edges: str = "repair") -> Draw:
    """One null wiring of `data` from `family`, reproducible from the circuit's SHA-256, the family, its settings
    (`settings_for`: the sign rule for -sign families, the populations for boundary, the multi-edge policy) and the
    seed. `parameters` supplies the sign rule and the input and readout populations (default parameters otherwise)."""
    parameters = parameters or ConnectomeParameters(circuit=data.key if connectome.NAME_PATTERN.fullmatch(data.key) else
                                                    connectome.DEFAULT_CIRCUIT)
    base, sign = _split(family)
    settings = settings_for(family, parameters, multi_edges, data)
    rng = _rng(data, family, settings, seed)
    n, pre, post, syn = len(data.ids), data.pre, data.post, data.synapses
    sign_of = _sign_class(data, parameters.other_transmitters) if sign else None
    made = {"family": family, "seed": int(seed), "settings": settings, "parent_key": data.key,
            "parent_sha256": data.sha256}
    if base == "strength-sa":
        return _strength_sa(data, settings, rng, parameters, made)
    if base == "geometry":
        return _geometry(data, settings, rng, made)
    if undirected(data):  # unordered pairs, both directions written: directed circuits never reach this
        if base in GROUPED and multi_edges != "repair":
            raise ValueError(UNDIRECTED_KEEP.format(key=data.key))
        return _draw_undirected(data, base, sign, settings, rng, parameters, sign_of, made)
    if base == "weights":
        groups = sign_of[pre] if sign else np.zeros(pre.size, dtype=np.int64)
        return Draw(**made, pre=pre.copy(), post=post.copy(), synapses=_permute_within(groups, syn, rng))
    if base == "erdos-renyi":
        classes = sign_of[pre] if sign else np.zeros(pre.size, dtype=np.int64)
        loops = pre == post  # measured self-connections stay where they are (none in the FlyWire circuits)
        new_pre, new_post, new_syn = [pre[loops]], [post[loops]], [syn[loops]]
        taken = pre[loops] * n + post[loops]
        for c in np.unique(classes):
            edges = np.flatnonzero((classes == c) & ~loops)
            pres = np.flatnonzero(sign_of == c) if sign else np.arange(n)
            a, b = _erdos_renyi(n, edges.size, pres, rng, taken)
            taken = np.concatenate([taken, a * n + b])
            new_pre.append(a), new_post.append(b), new_syn.append(syn[edges][rng.permutation(edges.size)])
        return Draw(**made, pre=np.concatenate(new_pre), post=np.concatenate(new_post), synapses=np.concatenate(new_syn))
    new_post, repair, binning = _directed_grouped(data, base, sign, settings, rng, parameters, multi_edges, sign_of)
    return Draw(**made, pre=pre.copy(), post=new_post, synapses=syn.copy(), repair=repair, binning=binning)


def _directed_grouped(data: CircuitData, base: str, sign: bool, settings: dict, rng, parameters, multi_edges: str,
                      sign_of=None):
    """The grouped families on a directed circuit: postsynaptic ends permuted within groups (a stub permutation),
    then self-loops and repeated pairs repaired under the "repair" policy. Returns (new post, repair record, the
    weight bins of the binned strength family)."""
    n, pre, post, syn = len(data.ids), data.pre, data.post, data.synapses
    if sign and sign_of is None:
        sign_of = _sign_class(data, parameters.other_transmitters)
    columns, binning = [], {}
    if base == "strength" and relative_weights(data):  # real weights are rarely equal: equal-count weight bins
        index, binning = weight_bins(syn, settings["weight_bins"])
        columns.append(index)
    elif base == "strength":
        columns.append(_codes(syn))
    elif base == "side":
        side = _codes(data.side)
        columns += [side[pre], side[post]]
    elif base == "super-class":
        sc = _codes(data.super_class)
        columns += [sc[pre], sc[post]]
    elif base == "cell-type":
        columns += [data.type_index[pre], data.type_index[post]]
    movable = np.ones(pre.size, dtype=bool)
    if base == "boundary":
        left, right, readouts = populations(data, parameters)
        inputs = np.zeros(n, dtype=bool)
        inputs[np.concatenate([left, right])] = True
        outputs = np.zeros(n, dtype=bool)
        for name, _, _ in readouts:
            outputs[data.type_members[name]] = True
        if not inputs.any() and not outputs.any():
            raise ValueError(f"The boundary null keeps the connections out of the input population and onto the readout "
                             f"population, and the {data.key} circuit has neither, so it would be the degree null "
                             "under another name. Name input cell types (input_types) or use degree.")
        movable = ~(inputs[pre] | outputs[post])
        columns.append(movable.astype(np.int64))  # fixed connections are their own group, restored below
    loops = pre == post
    if multi_edges == "repair" and loops.any():
        # Self-connections the measured wiring has (the larva's, none in the FlyWire circuits) stay where they are, so
        # "simple" means the same thing for every circuit: the measured self-connections and no repeated pairs.
        movable = movable & ~loops
        if base == "boundary":
            columns[-1] = movable.astype(np.int64)
        else:
            columns.append(movable.astype(np.int64))
    if sign:
        columns.append(sign_of[pre])
    groups = _groups(columns, pre.size)
    new_post = _permute_within(groups, post, rng)
    new_post[~movable] = post[~movable]
    repair = {"policy": multi_edges}
    if multi_edges == "repair":
        new_post, info = _repair(n, pre, new_post, groups, movable, rng)
        restored = np.isin(groups, info["unrepaired_groups"]) & movable
        new_post[restored] = post[restored]
        swaps, rounds, passes = info["swaps"], info["rounds"], 1
        # Groups keyed by neuron labels cannot collide with each other, but groups keyed by synapse count (strength) can:
        # a restored measured pair may repeat a pair another group moved into place. Hold the restored connections
        # and repair the others again, restoring any group that still cannot be repaired, a few times at most.
        while restored.any() and passes < 6:
            held = movable & ~restored
            new_post, info = _repair(n, pre, new_post, groups, held, rng, hold_fixed=True)
            swaps, rounds, passes = swaps + info["swaps"], rounds + info["rounds"], passes + 1
            more = np.isin(groups, info["unrepaired_groups"]) & held
            if not more.any():
                break
            new_post[more] = post[more]
            restored |= more
        repair.update(swaps=swaps, rounds=rounds, groups_restored=len(np.unique(groups[restored])),
                      connections_restored=int(restored.sum()))
        if passes > 1:
            repair["passes"] = passes
    return new_post, repair, binning


# ---------------------------------------------------------------------------------------------------------------------
# The preservation report.

def _blocks(a, b, weights=None, exact=False):
    key = a.astype(np.int64) * (int(max(a.max(initial=0), b.max(initial=0))) + 1) + b
    keys, inverse = np.unique(key, return_inverse=True)
    if weights is not None and exact:
        return keys, _sums(inverse, weights, len(keys), True)
    return keys, np.bincount(inverse, weights=weights) if weights is not None else np.bincount(inverse)


def _sums(index, weights, size: int, exact: bool) -> np.ndarray:
    """Weights summed per index. Synapse counts sum exactly in any order; relative weights are summed with math.fsum,
    which rounds the exact sum once, so a permutation of the same weights gives the same total to the last bit and the
    preservation report can compare exactly."""
    if not exact:
        return np.bincount(index, weights=weights, minlength=size)
    order = np.argsort(index, kind="stable")
    bounds = np.searchsorted(index[order], np.arange(size + 1))
    values = np.asarray(weights, dtype=np.float64)[order]
    return np.array([math.fsum(values[bounds[k]:bounds[k + 1]]) for k in range(size)])


def _hops(n, pre, post, active, sources, targets) -> int | None:
    """Fewest connections from any source to any target, over active connections (None if unreachable)."""
    graph = sparse.csr_matrix((np.ones(int(active.sum())), (pre[active], post[active])), shape=(n, n))
    seen = np.zeros(n, dtype=bool)
    frontier = np.unique(sources)
    seen[frontier] = True
    goal = np.zeros(n, dtype=bool)
    goal[targets] = True
    for depth in range(n):
        if goal[frontier].any():
            return depth
        nxt = np.unique(graph[frontier].indices)
        frontier = nxt[~seen[nxt]]
        if not frontier.size:
            return None
        seen[frontier] = True
    return None


def measures(data: CircuitData, pre, post, synapses, parameters: ConnectomeParameters) -> dict:
    """Every quantity the preservation report compares, for one wiring of the circuit's neurons."""
    n = len(data.ids)
    pre, post, synapses = np.asarray(pre, dtype=np.int64), np.asarray(post, dtype=np.int64), np.asarray(synapses, dtype=np.float64)
    signs = transmitter_signs(data, parameters.other_transmitters)
    sign_class = (signs + 1).astype(np.int64)
    key = pre * n + post
    pairs = np.unique(key)
    distinct = pairs[pairs // n != pairs % n]
    reverse = (distinct % n) * n + distinct // n
    side, sc = _codes(data.side), _codes(data.super_class)
    left, right, readouts = populations(data, parameters)
    inputs = np.zeros(n, dtype=bool)
    inputs[np.concatenate([left, right])] = True
    outputs = np.zeros(n, dtype=bool)
    for name, _, _ in readouts:
        outputs[data.type_members[name]] = True
    boundary = inputs[pre] | outputs[post]
    order = np.lexsort((synapses[boundary], post[boundary], pre[boundary]))
    active = (np.ones(pre.size, dtype=bool) if relative_weights(data) and connectome.kept(data, parameters.synapse_threshold).all()
              else synapses >= parameters.synapse_threshold) & (signs[pre] != 0)
    hops = {f"{src_side} input → {name} {side_name}": _hops(n, pre, post, active, src, target)
            for src_side, src in (("left", left), ("right", right))
            for name, a, b in readouts for side_name, target in (("left", a), ("right", b))}
    side_names, sc_names = np.unique(np.asarray(data.side, dtype=str)), np.unique(np.asarray(data.super_class, dtype=str))
    sign_names = {0: "inhibitory", 1: "excluded", 2: "excitatory"}
    extra, relative = {}, relative_weights(data)
    if relative:  # the binned strength family's claim: each node's inputs per measured weight bin
        edges = weight_bins(data.synapses, STRENGTH_BINS)[1]["edges"]
        index = np.searchsorted(np.asarray(edges[1:-1]), synapses, side="right").astype(np.int64)
        extra["in_degree_by_weight_bin"] = np.bincount(post * STRENGTH_BINS + index, minlength=STRENGTH_BINS * n)
    if undirected(data):  # connections without their reverse, and reverses with another weight
        lookup = np.argsort(key, kind="stable")
        rev = post * n + pre
        at = np.minimum(np.searchsorted(key[lookup], rev), max(key.size - 1, 0))
        found = key[lookup][at] == rev if key.size else np.zeros(0, dtype=bool)
        other = found & (pre != post) & (synapses[lookup][at] != synapses)
        extra["symmetric"] = {"without_reverse": int((~found).sum()), "reverse_with_other_weight": int(other.sum())}
    if geometry_applies(data):  # connections per length bin, and the lengths themselves for the report
        distance, label, _ = length_bins(data)
        extra["length_bins"] = np.bincount(label[pre, post] + 1, minlength=GEOMETRY["bins"] + 1)
        extra["_lengths"], extra["_length_weights"] = distance[pre, post], synapses
    return {
        **extra,
        "connections": int(pre.size),
        "same_pairs": np.sort(key),
        "out_degree": np.bincount(pre, minlength=n), "in_degree": np.bincount(post, minlength=n),
        "out_strength": _sums(pre, synapses, n, relative),
        "in_strength": _sums(post, synapses, n, relative),
        "weights": np.sort(synapses),
        "type_blocks": _blocks(data.type_index[pre], data.type_index[post]),
        "type_block_synapses": _blocks(data.type_index[pre], data.type_index[post], synapses, relative),
        "super_class_blocks": _blocks(sc[pre], sc[post]),
        "side_blocks": _side_table(side[pre], side[post], side_names),
        "sign_connections": {sign_names[c]: int((sign_class[pre] == c).sum()) for c in range(3)},
        "sign_synapses": {sign_names[c]: (math.fsum if relative else lambda v: float(v.sum()))(synapses[sign_class[pre] == c])
                          for c in range(3)},
        "sign_in_degree": np.bincount(post * 3 + sign_class[pre], minlength=3 * n),
        "boundary_connections": (pre[boundary][order], post[boundary][order], synapses[boundary][order]),
        "reciprocity": float(np.isin(reverse, distinct).mean()) if distinct.size else 0.,
        "simple": {"self_loops": int((pre == post).sum()), "repeated_pairs": int(key.size - pairs.size)},
        "input_readout_hops": hops,
        "_super_class_names": sc_names.tolist(),
        "_active_connections": int(active.sum()),
        "_distinct_pairs": pairs,
    }


def _side_table(a, b, names) -> dict:
    """Connections between every pair of sides, as {"left → right": count}."""
    counts = np.bincount(a * len(names) + b, minlength=len(names) ** 2)
    return {f"{names[k // len(names)]} → {names[k % len(names)]}": int(c) for k, c in enumerate(counts) if c}


def _equal(x, y) -> bool:
    if isinstance(x, tuple):
        return len(x) == len(y) and all(np.array_equal(a, b) for a, b in zip(x, y))
    if isinstance(x, np.ndarray):
        return np.array_equal(x, y)
    return x == y


def _shown(value):
    """A short form of a measure for the report: small tables in full, arrays by size."""
    if isinstance(value, (dict, int, float)) or value is None:
        return value
    if isinstance(value, tuple):
        return {"entries": int(len(value[0]))}
    return {"entries": int(len(value))}


_real_cache = {}


def _real_measures(data: CircuitData, parameters: ConnectomeParameters) -> dict:
    key = (data.sha256, parameters.synapse_threshold, parameters.other_transmitters,
           tuple(parameters.input_types or ()), tuple(parameters.readout_types or ()), GEOMETRY["bins"])
    if key not in _real_cache:
        _real_cache.clear()
        _real_cache[key] = measures(data, data.pre, data.post, data.synapses, parameters)
    return _real_cache[key]


def preservation(data: CircuitData, d: Draw, parameters: ConnectomeParameters | None = None) -> dict:
    """The honesty report for one draw: for every property, whether the family claims to keep it and whether the
    draw kept it, compared exactly with the measured wiring; `violations` lists what was claimed and not kept."""
    parameters = parameters or ConnectomeParameters()
    if d.parent_sha256 != data.sha256:
        raise ValueError("This draw was made from another version of the circuit.")
    real = _real_measures(data, parameters)
    mine = measures(data, d.pre, d.post, d.synapses, parameters)
    claimed = claims(d.family, data, parameters, d.settings.get("multi_edges", "repair"))
    checks, relative = {}, relative_weights(data)
    fits = {}
    if relative:  # how closely strengths were kept: approximate, so measured and reported, never claimed
        fits["strength_fit"] = {side: strength_fit(real[f"{side}_strength"], mine[f"{side}_strength"])
                                for side in ("in", "out")}
    if geometry_applies(data):
        fits["lengths"] = length_fit(real, mine)
    for prop in properties(data):
        kept = _equal(real[prop], mine[prop])
        checks[prop] = {"claimed": prop in claimed, "preserved": kept}
        if not isinstance(real[prop], (np.ndarray, tuple)):
            checks[prop].update(real=_shown(real[prop]), draw=_shown(mine[prop]))
    violations = [p for p in claimed if not checks[p]["preserved"]]
    weights_q = [0, .25, .5, .75, .9, .99, 1]
    return {"family": d.family, "description": describe_family(d.family, relative, undirected(data)), "seed": d.seed,
            "settings": d.settings,
            "parent": {"name": d.parent_key, "sha256": d.parent_sha256}, "wiring_sha256": d.wiring_sha256,
            "claims": claimed, "violations": violations, "ok": not violations, "checks": checks,
            "pairs_retained": float(np.isin(mine["_distinct_pairs"], real["_distinct_pairs"]).mean())
                              if mine["_distinct_pairs"].size else 1.,  # a graph without connections keeps them all
            "active_connections": {"real": real["_active_connections"], "draw": mine["_active_connections"]},
            "weight_quantiles": {"quantiles": weights_q,
                                 "real": np.quantile(real["weights"], weights_q).tolist() if real["weights"].size else None,
                                 "draw": np.quantile(mine["weights"], weights_q).tolist() if mine["weights"].size else None},
            "strength_change": {"in": strength_change(real["in_strength"], mine["in_strength"]),
                                "out": strength_change(real["out_strength"], mine["out_strength"])},
            "repair": d.repair, **fits, **({"details": d.details} if d.details else {}),
            **({"weights": data.weight_info, "weight_bins": d.binning or None} if relative else {}),
            "properties": properties(data),
            "note": "Each check compares the draw with the measured wiring exactly. Active connections and hops use "
                    "the model's synapse threshold and sign rule. Unclaimed properties may be kept by chance."}


def strength_change(real: np.ndarray, draw: np.ndarray) -> dict:
    """How much each neuron's input (or output) synapses changed: |draw − measured| / measured over the neurons with
    any in the measured wiring (median, 90th percentile, maximum, the fraction that changed at all), and how many
    neurons without any gained some. Degree-preserving rewiring can keep every degree and still move these a lot."""
    has = real > 0
    change = np.abs(draw[has] - real[has]) / real[has]
    if not change.size:
        return {"median": 0., "p90": 0., "max": 0., "changed": 0., "gained_from_zero": int((draw > 0).sum())}
    return {"median": float(np.median(change)), "p90": float(np.quantile(change, .9)), "max": float(change.max()),
            "changed": float((change > 0).mean()), "gained_from_zero": int(((~has) & (draw > 0)).sum())}


def _pearson(a, b) -> float | None:
    """Pearson correlation in correctly rounded sums (no BLAS, so no thread count can change it); None when either
    side is constant."""
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    if a.size < 2:
        return None
    da, db = a - math.fsum(a) / a.size, b - math.fsum(b) / b.size
    sa, sb = math.fsum(da * da), math.fsum(db * db)
    if not sa > 0 or not sb > 0:
        return None
    return math.fsum(da * db) / math.sqrt(sa * sb)


def strength_fit(real: np.ndarray, draw: np.ndarray) -> dict:
    """How closely a draw kept every node's strength: the largest and median relative error over nodes with any
    measured strength (as strength_change), and the Pearson and Spearman correlations of measured and drawn strength."""
    from scipy.stats import rankdata
    change = strength_change(real, draw)
    return {"largest_relative_error": change["max"], "median_relative_error": change["median"],
            "pearson": _pearson(real, draw), "spearman": _pearson(rankdata(real), rankdata(draw))}


def length_fit(real: dict, mine: dict) -> dict:
    """How the draw's connection lengths compare with the measured ones (mm): the mean of each, the largest gap between
    their distribution functions (Kolmogorov-Smirnov distance) and the Spearman correlation of weight with length in
    each. Reported, not claimed: only the counts per length bin are kept exactly."""
    from scipy.stats import rankdata
    a, b = np.sort(real["_lengths"]), np.sort(mine["_lengths"])
    grid = np.concatenate([a, b])
    gap = float(np.abs(np.searchsorted(a, grid, side="right") / max(a.size, 1)
                       - np.searchsorted(b, grid, side="right") / max(b.size, 1)).max(initial=0.))
    def rho(lengths, weights):
        return _pearson(rankdata(lengths), rankdata(weights))
    return {"mean_mm": {"real": math.fsum(a) / max(a.size, 1), "draw": math.fsum(b) / max(b.size, 1)},
            "ks_distance": gap, "weight_length_spearman": {"real": rho(real["_lengths"], real["_length_weights"]),
                                                          "draw": rho(mine["_lengths"], mine["_length_weights"])}}


def _short_details(details: dict) -> dict:
    """The per-draw record of strength-sa and geometry without the long lists."""
    out = {}
    if "annealing" in details:
        a = details["annealing"]
        out["annealing"] = {k: a[k] for k in ("initial_energy", "lowest_energy", "accepted_moves", "keep_connected")}
        out["annealing"]["rewiring_swaps"] = a["rewiring"].get("swaps")
    if "geometry" in details:
        g = details["geometry"]
        out["geometry"] = {k: g[k] for k in ("swaps", "target_swaps", "stopped")}
    return out


def compact(report: dict) -> dict:
    """A short preservation report for per-draw rows: claims, violations, what else happened to be kept, and the
    draw's values of the small measures (side table, sign counts, reciprocity, self-loops and repeats, hops)."""
    checks = report["checks"]
    return {"claims": report["claims"], "violations": report["violations"], "ok": report["ok"],
            "kept_unclaimed": [p for p, c in checks.items() if c["preserved"] and not c["claimed"]],
            "draw": {p: checks[p]["draw"] for p in ("side_blocks", "sign_connections", "reciprocity", "simple",
                                                    "input_readout_hops")},
            "pairs_retained": report["pairs_retained"], "active_connections": report["active_connections"]["draw"],
            "strength_change": report["strength_change"], "repair": report["repair"],
            **({"weight_bins": report["weight_bins"]} if report.get("weight_bins") else {}),
            **{k: report[k] for k in ("strength_fit", "lengths") if k in report},
            **({"details": _short_details(report["details"])} if report.get("details") else {})}


# ---------------------------------------------------------------------------------------------------------------------
# Draws as circuit files.

def write_draw(data: CircuitData, d: Draw, folder: Path, name: str | None = None, overwrite: bool = False) -> Path:
    """Write a draw as a digitalfly-circuit file (the parent's format) in `folder`, named `d.name` unless `name` is
    given. Its header is the parent's, every field kept, except the title, which says it is a null draw, the kind,
    which says the wiring is not data-derived, and a `null_draw` block added to its provenance."""
    if d.parent_sha256 != data.sha256:
        raise ValueError("This draw was made from another version of the circuit.")
    raw = data.path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != data.sha256:
        raise ValueError(f"{data.path.name} changed on disk since it was loaded.")
    name = name or d.name
    if not connectome.NAME_PATTERN.fullmatch(name) or not name.startswith("null-"):
        raise ValueError(f"{name!r} is not a valid null-draw name: it must start with null- and be a valid circuit name.")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}{data.path.suffix}"
    if path.exists() and not overwrite:
        raise FileExistsError(f"{path} exists.")
    from digitalfly import __version__

    def label(header):
        header = dict(header)
        provenance = dict(header["provenance"])
        provenance["null_draw"] = {
            "generator": f"digitalfly.nulls (digitalfly {__version__})", "family": d.family,
            "description": describe_family(d.family, relative_weights(data), undirected(data)), "settings": d.settings,
            "seed": d.seed,
            "parent": {"name": data.key, "title": data.name, "sha256": data.sha256},
            "wiring_sha256": d.wiring_sha256,
            # The claims as for any circuit of this weight unit (the threshold-dependent hops claim is left out here).
            "claims": claims(d.family, data if relative_weights(data) or has_positions(data) else None,
                             multi_edges=d.settings.get("multi_edges", "repair")),
            "repair": d.repair, **({"weight_bins": d.binning} if d.binning else {}),
            **({"details": d.details} if d.details else {}),
            "label": "null model (engineered rewiring of data-derived neurons); not measured wiring"}
        header["provenance"] = provenance
        # A draw of a fitted brain is not a fitted brain: its fit record, gains and multipliers stay with the parent.
        if isinstance(provenance.get("fit"), dict):
            header["defaults"] = dict(header.get("defaults") or {})
            provenance["null_draw"]["fitted_parent"] = connectome.unfit_header(header, data)
        header["name"] = f"NULL DRAW, not measured wiring: {d.family} null of {data.name} (seed {d.seed})"
        if "kind" in header:
            header["kind"] = (f"Null draw ({d.family}): the neurons and their labels are the parent's; the connections "
                              f"were rewired by digitalfly.nulls and are not data-derived. Parent: {header['kind']}")
        return header
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.part")
    if data.path.suffix == ".npz":
        with np.load(io.BytesIO(raw), allow_pickle=False) as archive:
            arrays = {key: archive[key] for key in archive.files}
        header = label(json.loads(str(arrays["header"])))
        arrays["header"] = np.array(json.dumps(header, allow_nan=False))  # draw files are strict JSON
        for key, values in (("edge_pre", d.pre), ("edge_post", d.post), ("edge_synapses", d.synapses)):
            relative = key == "edge_synapses" and relative_weights(data)  # relative weights stay float64, whatever the
            arrays[key] = np.asarray(values).astype(np.float64 if relative else arrays[key].dtype)  # parent's dtype
        with tmp.open("wb") as handle:
            np.savez_compressed(handle, **arrays)
    else:
        content = json.loads(raw)
        content = label(content)
        # The number type comes from the parent's declared weight kind and from every weight, never a sample:
        # relative weights stay real numbers; synapse counts are written as whole numbers when every one is whole.
        whole = not relative_weights(data) and all(float(s).is_integer() for s in d.synapses.tolist())
        kind = int if whole else float
        content["edges"] = {**content["edges"], "pre": d.pre.tolist(), "post": d.post.tolist(),
                            "synapses": [kind(s) for s in d.synapses.tolist()]}
        tmp.write_text(json.dumps(content, separators=(",", ":"), allow_nan=False))  # never NaN or Infinity
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def _saved_draw(path: Path) -> dict | None:
    """The null_draw block of a saved draw's header, or None when the file is not a draw (or cannot be read)."""
    try:
        if path.suffix == ".npz":
            with np.load(path, allow_pickle=False) as archive:
                header = json.loads(str(archive["header"]))
        else:
            header = json.loads(path.read_bytes())
        return header["provenance"]["null_draw"]
    except Exception:
        return None


def save_draw(data: CircuitData, d: Draw, exist_ok: bool = False) -> Path:
    """Write a draw into data/circuits/local/ under its own name (never the measured circuit's), so the app and every
    analysis can load it by name. A circuit of that name is never replaced. With `exist_ok`, a file that is this very
    draw (same parent and wiring hash, as when both modes of a comparison save it) is returned as it is."""
    for suffix in (".json", ".npz"):
        path = connectome.LOCAL_DIR / f"{d.name}{suffix}"
        if path.is_file():
            block = _saved_draw(path) if exist_ok else None
            if block and block.get("wiring_sha256") == d.wiring_sha256 and block.get("parent", {}).get("sha256") == data.sha256:
                return path
            raise FileExistsError(f"A circuit named {d.name} exists already.")
    if d.name in {c.get("name") for c in connectome.list_circuits()}:
        raise FileExistsError(f"A circuit named {d.name} exists already.")
    return write_draw(data, d, connectome.LOCAL_DIR, overwrite=exist_ok)  # two workers may write the same draw at once


# ---------------------------------------------------------------------------------------------------------------------
# Scores and the harness.

def builtin_scores(parameters: ConnectomeParameters, path: Path | None = None, seed: int = 0) -> dict:
    """The open-loop scores of the bias curve (toolkit.bias_curve, held as robustness.HOLD_MS gives for "bias"):
    turn commands for input 0.3 / 0.7 (target right), 0.7 / 0.3 (target left) and 0.5 / 0.5, whether the first two
    turn toward the stronger input (1 or 0, a turn within ±0.01 counts as none), the steering contrast (right − left
    turn), the mirror asymmetry, each readout type's right − left activity, and the mean readout activity."""
    from digitalfly import robustness
    ms, average = robustness.HOLD_MS["bias"][parameters.dynamics]
    curve = toolkit.bias_curve(parameters, ms=ms, average_ms=average, seed=seed, path=path)
    rows = {(r["level"], r["right_minus_left"]): r for r in curve["rows"]}
    right, left, equal = rows[(.5, .4)], rows[(.5, -.4)], rows[(.5, 0.)]
    types = [u[:-2] for u in equal["readout"] if u.endswith(" L") and u[:-2] + " R" in equal["readout"]
             and not u.startswith(("Visual input", "Input"))]
    scores = {"turn_target_right": right["turn"], "turn_target_left": left["turn"], "equal_input_turn": equal["turn"],
              "abs_equal_input_turn": abs(equal["turn"]),
              "steering_contrast": right["turn"] - left["turn"],
              "toward_right": float(robustness.direction(right["turn"]) == "right"),
              "toward_left": float(robustness.direction(left["turn"]) == "left"),
              "mirror_asymmetry": curve["mirror_asymmetry"]}
    scores["toward_both"] = float(scores["toward_right"] and scores["toward_left"])
    for t in types:
        for label, row in (("equal", equal), ("target_right", right), ("target_left", left)):
            scores[f"{t}_right_minus_left_{label}"] = row["readout"][f"{t} R"] - row["readout"][f"{t} L"]
    scores["readout_activity_equal"] = float(np.mean([equal["readout"][f"{t} {s}"] for t in types for s in "LR"]))
    return scores


SCORE_NOTES = {
    "turn_target_right": "turn command, input 0.3 / 0.7 (positive = rightward, toward the stronger input)",
    "turn_target_left": "turn command, input 0.7 / 0.3 (negative = toward the stronger input)",
    "equal_input_turn": "turn command, input 0.5 / 0.5: the side bias",
    "abs_equal_input_turn": "size of the side bias",
    "steering_contrast": "turn (target right) − turn (target left); positive steers toward the stronger input",
    "toward_right": "1 when the target-right turn is rightward (beyond ±0.01)",
    "toward_left": "1 when the target-left turn is leftward (beyond ±0.01)",
    "toward_both": "1 when both turn toward the stronger input",
    "mirror_asymmetry": "toolkit.bias_curve's mirror test (0 for a left-right symmetric circuit)",
    "readout_activity_equal": "mean readout activity with input 0.5 / 0.5 (near 0: a silent readout)",
}


# The declarative open-loop score: no code, so the app and agents may use it. A score spec is "builtin", a
# "file.py:function" text, or {"open_loop": {...}} as open_loop_score makes it.
OPEN_LOOP_LIMITS = {"drive": 32, "manipulations": 32, "measure": 32}


def open_loop_score(measure, drive=(), manipulations=(), ms: int = 500, average_ms: int = 100) -> dict:
    """A score spec that needs no code: drive cell types with sensor-style input (0 to 1, as toolkit.open_loop),
    apply the manipulations, and take each measured type's mean activity over the last `average_ms` of `ms` as a score
    (`open_loop.activity.<type>`); with manipulations, also its change against the same run without them
    (`open_loop.change.<type>`). It works on every circuit, with or without a body. `drive` items are (cell type,
    side, value) or {"cell_type", "side", "value"}; manipulations are CellTypeIntervention fields. Returns the spec in
    one canonical form, which is what the task hash records."""
    from digitalfly.api.models import CellTypeIntervention, Interventions
    names = [str(n) for n in (measure or [])]
    if not names:
        raise ValueError("An open-loop score needs at least one cell type to measure.")
    if len(set(names)) != len(names):
        raise ValueError("List each measured cell type once.")
    items = toolkit._drive_items(drive)
    changes = [m if isinstance(m, CellTypeIntervention) else CellTypeIntervention.model_validate(m)
               for m in manipulations or []]
    Interventions(cell_types=changes)  # one manipulation per side of a type
    for key, values in (("drive", items), ("manipulations", changes), ("measure", names)):
        if len(values) > OPEN_LOOP_LIMITS[key]:
            raise ValueError(f"An open-loop score takes at most {OPEN_LOOP_LIMITS[key]} {key} items.")
    if not isinstance(ms, int) or not isinstance(average_ms, int) or not 1 <= ms <= 10_000 or not 0 <= average_ms <= ms:
        raise ValueError("Choose 1-10,000 ms and an averaging window no longer than the run.")
    return {"open_loop": {"drive": [{"cell_type": n, "side": s, "value": v} for n, s, v in items],
                          "manipulations": [c.model_dump(mode="json") for c in changes],
                          "measure": names, "ms": ms, "average_ms": average_ms}}


def describe_open_loop_score(spec: dict) -> str:
    from digitalfly.api.models import CellTypeIntervention
    s = spec["open_loop"]
    def side(item):
        return "" if item["side"] == "both" else f" ({item['side']})"
    driven = ", ".join(f"{d['cell_type']}{side(d)} at {d['value']:g}" for d in s["drive"]) or "nothing"
    changed = "; ".join(CellTypeIntervention.model_validate(m).label() for m in s["manipulations"]) or "none"
    return (f"open-loop mean activity of {', '.join(s['measure'])} over the last {s['average_ms']} of {s['ms']} ms; "
            f"drive {driven}; manipulations {changed}")


def _open_loop_spec(spec) -> dict | None:
    return spec["open_loop"] if isinstance(spec, dict) and "open_loop" in spec else None


def open_loop_scores(parameters: ConnectomeParameters, path: Path | None, spec: dict, seed: int = 0) -> dict:
    """The declarative score of one wiring (`path`, or the circuit `parameters` names): the numbers toolkit.open_loop
    reports for the same drive, manipulations, length and seed, without the second run when nothing is manipulated."""
    from digitalfly.api.models import Interventions
    s = spec["open_loop"]
    toolkit._check_open_loop(parameters, s["ms"], s["average_ms"])
    changes = toolkit.check_open_interventions(parameters, toolkit._interventions(s["manipulations"]), path)
    model = toolkit._open_model(parameters, path)
    data = model.data
    vector = toolkit._drive_vector(data, toolkit._drive_items(s["drive"]))
    index = []
    for name in s["measure"]:
        data.members(name)  # a ValueError naming a type the circuit lacks
        index.append(data.type_names.index(name))
    def means(interventions):
        activity = toolkit._window_activity(model, interventions, vector, s["ms"], s["average_ms"], seed)
        return toolkit._type_means(data, activity)
    base = means(Interventions())
    scores = {}
    if s["manipulations"]:
        manipulated = means(changes)
        for name, t in zip(s["measure"], index):
            scores[f"open_loop.activity.{name}"] = float(manipulated[t])
        for name, t in zip(s["measure"], index):
            scores[f"open_loop.change.{name}"] = float(manipulated[t] - base[t])
    else:
        for name, t in zip(s["measure"], index):
            scores[f"open_loop.activity.{name}"] = float(base[t])
    return scores


def load_score(spec: str):
    """`path/to/file.py:function` → the function, which takes (ConnectomeParameters, circuit file path) and returns a
    dict of floats."""
    file, sep, name = spec.rpartition(":")
    if not sep or not file or not name:
        raise ValueError(f"Give a score as path/to/file.py:function, not {spec!r}.")
    path = Path(file).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"There is no score file {file}.")
    module_spec = importlib.util.spec_from_file_location(f"digitalfly_null_score_{path.stem}", path)
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    function = getattr(module, name, None)
    if not callable(function):
        raise ValueError(f"{file} has no function {name}.")
    return function


def score_identity(specs) -> list:
    """What the scores are, for hashes: "builtin", a user score's spec and its file's SHA-256, or a declarative
    open-loop score as it is (open_loop_score's canonical form)."""
    result = []
    for spec in specs:
        if spec == "builtin":
            result.append(spec)
        elif _open_loop_spec(spec) is not None:
            result.append(open_loop_score(**_open_loop_spec(spec)))
        else:
            file = spec.rpartition(":")[0]
            result.append({"score": spec, "sha256": hashlib.sha256(Path(file).read_bytes()).hexdigest()})
    return result


def _score(parameters, path, specs, seed, file=None) -> dict:
    """Every score of one wiring. Built-in scores run `path` (None: the circuit `parameters` names); score functions
    receive `path`, or `file` (the measured circuit's file) when `path` is None."""
    scores = {}
    for spec in specs:
        if spec == "builtin":
            values = builtin_scores(parameters, path, seed)
        elif _open_loop_spec(spec) is not None:
            values = open_loop_scores(parameters, path or file, spec, seed)
        else:
            values = load_score(spec)(parameters, path or file)
            if not isinstance(values, dict):
                raise TypeError(f"Score {spec} returned {type(values).__name__}, not a dict of floats.")
            name = spec.rpartition(":")[2]
            values = {f"{name}.{k}": v for k, v in values.items()}
        for key, value in values.items():
            if value is not None and not isinstance(value, (int, float, np.integer, np.floating)):
                raise TypeError(f"Score {key} is {type(value).__name__}, not a number.")
            scores[key] = None if value is None else float(value)
    return scores


def _readout_peak(held: dict, types) -> float:
    return max(held["readout"][f"{t} {side}"] for t in types for side in "LR")


def operating_point(parameters: ConnectomeParameters, path: Path | None = None, types=None) -> float:
    """RETUNE's statistic: the largest mean readout activity over readout types and sides with both sensor inputs held
    at 1.0 for 500 ms. The default global gain was chosen to keep this below half saturation (docs/RESEARCH.md)."""
    if parameters.dynamics != "rate":
        raise ValueError("Re-tuning sets the global gain of rate dynamics; spiking dynamics are not re-tuned.")
    if types is None:
        types = parameters.readout_types or load_circuit(path or parameters.circuit).defaults["readout_types"]
    return _readout_peak(toolkit.hold(parameters, RETUNE["input"], RETUNE["input"], RETUNE["ms"], path=path), types)


def retune(parameters: ConnectomeParameters, path: Path, target: float, types=None) -> dict:
    """Re-tuning (engineered): the global gain at which the wiring in `path` reaches `target`, RETUNE's statistic of
    the measured circuit. Bisection on log(gain) between the set gain ÷ 256 and × 256 (at most 1), 12 steps; when the
    target lies outside what the two ends reach, or the operating point jumps across it, the closest gain found is used
    and the status says "not reached"."""
    g0 = parameters.global_gain
    if not g0 > 0:
        raise ValueError("Re-tuning needs a global gain above 0 to start from.")
    if types is None:
        types = parameters.readout_types or load_circuit(path).defaults["readout_types"]

    def at(gain):
        return operating_point(parameters.model_copy(update={"global_gain": gain}), path, types)
    lo, hi = g0 / RETUNE["span"], min(g0 * RETUNE["span"], 1.)
    f_lo, f_hi = at(lo), at(hi)
    if (f_lo - target) * (f_hi - target) > 0:
        gain, value = (lo, f_lo) if abs(f_lo - target) <= abs(f_hi - target) else (hi, f_hi)
        return {"global_gain": gain, "operating_point": value, "target": target, "status": "not reached",
                "evaluations": 2}  # status: the target lies outside what the two ends reach
    for _ in range(RETUNE["steps"]):
        mid = math.sqrt(lo * hi)
        f_mid = at(mid)
        if (f_mid - target) * (f_lo - target) > 0:
            lo, f_lo = mid, f_mid
        else:
            hi, f_hi = mid, f_mid
    gain, value = (lo, f_lo) if abs(f_lo - target) <= abs(f_hi - target) else (hi, f_hi)
    # The operating point can jump as the gain rises (activity running away), so a bracket is not a match.
    status = "matched" if abs(value - target) <= RETUNE["tolerance"] else "not reached (jumps across the target)"
    return {"global_gain": gain, "operating_point": value, "target": target, "status": status,
            "evaluations": RETUNE["steps"] + 2}


def task_hash(parameters: ConnectomeParameters, circuit_sha256: str, family: str, seed, specs, multi_edges: str,
              score_seed: int, mode: str = "fixed", data: CircuitData | None = None) -> str:
    """A short identity of one scored wiring, for --resume: the parameters, circuit, family, its settings, seed,
    scores and, for re-tuned scoring, the mode and the re-tuning rule. `data` adds the settings that depend on the
    circuit's weight unit (the binned strength family of relative weights)."""
    settings = None if family == "real" else settings_for(family, parameters, multi_edges, data)
    identity = {"parameters": toolkit.hashable(parameters.model_dump(mode="json")), "circuit_sha256": circuit_sha256,
                "family": family, "settings": settings, "seed": seed, "scores": score_identity(specs),
                "score_seed": score_seed}
    if mode != "fixed":  # fixed rows keep the hashes they had before modes existed
        identity.update(mode=mode, retune=RETUNE)
    return hashlib.sha256(json.dumps(identity, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _flat(row: dict) -> dict:
    """The row with each score also as its own column (score.<name>), for CSV."""
    return {**row, **{f"score.{k}": v for k, v in (row.get("scores") or {}).items()}}


def _scale_row(data: CircuitData, pre, post, synapses, parameters: ConnectomeParameters) -> dict:
    """Relative weights: the value and rule of the scale the rate dynamics use for one wiring (connectome.relative_scale,
    which no thread or worker count changes), so a report records the number each score was computed with."""
    from types import SimpleNamespace
    wiring = SimpleNamespace(ids=data.ids, pre=np.asarray(pre), post=np.asarray(post), synapses=np.asarray(synapses))
    signs = transmitter_signs(data, parameters.other_transmitters)
    scale = connectome.relative_scale(wiring, signs[wiring.pre] != 0)
    return {"weight_scale": scale["value"], "weight_scale_rule": scale["rule"]}


def _task(task):
    """(index, row): score the measured circuit (family "real") or one draw written to a temporary file, with the
    parameters as given (mode "fixed") or with its global gain re-tuned (mode "retuned")."""
    index, spec = task
    p = ConnectomeParameters.model_validate(spec["parameters"])
    row = {"family": spec["family"], "mode": spec["mode"], "draw": spec["draw"], "seed": spec["seed"],
           "config_hash": spec["hash"]}
    path = None
    try:
        # The file the planning process resolved, so a worker process never loads another circuit of the same name.
        data = load_circuit(Path(spec["circuit_path"]) if spec.get("circuit_path") else p.circuit)
        if data.sha256 != spec["circuit_sha256"]:
            raise ValueError(f"The {p.circuit} circuit changed while the comparison ran.")
        if spec["family"] == "real":
            row.update(wiring_sha256=wiring_hash(data.pre, data.post, data.synapses), circuit_sha256=data.sha256)
            if relative_weights(data):  # format 4: the scale the rate dynamics divide this wiring's weights by
                row.update(weight_unit="relative", **_scale_row(data, data.pre, data.post, data.synapses, p))
            row["scores"] = _score(p, data.path, spec["scores"], spec["score_seed"]) if spec["scores"] else {}
            return index, _flat({**row, "error": None})
        d = draw(data, spec["family"], spec["seed"], p, spec["multi_edges"])
        report = preservation(data, d, p)
        change = report["strength_change"]
        row.update(wiring_sha256=d.wiring_sha256, draw_name=d.name, circuit_sha256=data.sha256, ok=report["ok"],
                   violations="+".join(report["violations"]) or None, pairs_retained=report["pairs_retained"],
                   in_strength_change_median=change["in"]["median"], in_strength_change_max=change["in"]["max"],
                   out_strength_change_median=change["out"]["median"], out_strength_change_max=change["out"]["max"],
                   reciprocity=report["checks"]["reciprocity"]["draw"],
                   self_loops=report["checks"]["simple"]["draw"]["self_loops"],
                   repeated_pairs=report["checks"]["simple"]["draw"]["repeated_pairs"],
                   active_connections=report["active_connections"]["draw"],
                   groups_restored=d.repair.get("groups_restored"), preservation=compact(report))
        if relative_weights(data):  # format 4 only: the weight unit, and whether the draw kept the measured wiring
            fit = report["strength_fit"]
            row.update(weight_unit="relative",
                       same_as_measured=d.wiring_sha256 == wiring_hash(data.pre, data.post, data.synapses),
                       in_strength_pearson=fit["in"]["pearson"], in_strength_spearman=fit["in"]["spearman"],
                       out_strength_pearson=fit["out"]["pearson"], out_strength_spearman=fit["out"]["spearman"],
                       **_scale_row(data, d.pre, d.post, d.synapses, p))
        if "lengths" in report:  # circuits with node positions: how far the connection lengths moved
            row.update(length_ks=report["lengths"]["ks_distance"], mean_length_mm=report["lengths"]["mean_mm"]["draw"])
        if "symmetric" in report["checks"]:
            row["symmetric"] = report["checks"]["symmetric"]["preserved"]
        if spec["save"]:
            row["saved"] = str(save_draw(data, d, exist_ok=True))
            target = Path(row["saved"])
        elif spec["scores"] or spec["mode"] == "retuned":
            # A folder of its own: the fixed and re-tuned tasks of one draw write the same file name, and each
            # deletes its file when done, so in a shared folder one could remove the file the other is reading.
            folder = (Path(spec["folder"]) if spec["folder"] else Path(tempfile.gettempdir())) / f"task-{spec['hash']}"
            target = path = write_draw(data, d, folder, overwrite=True)
        if spec["mode"] == "retuned":
            tuned = retune(p, target, spec["retune_target"])
            row.update(tuned_global_gain=tuned["global_gain"], retune_status=tuned["status"],
                       operating_point=tuned["operating_point"], operating_point_target=tuned["target"])
            p = p.model_copy(update={"global_gain": tuned["global_gain"]})
        row["scores"] = _score(p, target, spec["scores"], spec["score_seed"]) if spec["scores"] else {}
        return index, _flat({**row, "error": None})
    except Exception as exc:
        return index, {**row, "error": f"{type(exc).__name__}: {exc}"}
    finally:
        if path is not None:
            path.unlink(missing_ok=True)
            try:
                path.parent.rmdir()
            except OSError:
                pass


def check_family(data: CircuitData, family: str, multi_edges: str = "repair"):
    """Refuse, before anything runs, a family that cannot apply to this circuit: strength-sa needs relative weights,
    geometry needs node positions (and at most 2,000 nodes), and an undirected circuit has no multi_edges keep."""
    base = _split(family)[0]
    if base == "strength-sa" and not relative_weights(data):
        raise ValueError(f"The strength-sa null places relative weights to match each node's strength, and the {data.key} "
                         "circuit holds synapse counts. Use the strength null, which keeps input synapses exactly.")
    if base == "geometry":
        length_bins(data)
    if undirected(data) and base in GROUPED and multi_edges != "repair":
        raise ValueError(UNDIRECTED_KEEP.format(key=data.key))
    if undirected(data):  # every family rewires its pairs: a connection without its reverse is refused here, not later
        _pairs(data)


def applicable(data: CircuitData) -> list[str]:
    """The region-level families this circuit can use (REGION): strength-sa with relative weights, geometry with
    node positions."""
    return [f for f in REGION if (f != "strength-sa" or relative_weights(data))
            and (f != "geometry" or geometry_applies(data))]


def plan(parameters: ConnectomeParameters, family_names, draws: int, seed: int = 0, scores=("builtin",),
         multi_edges: str = "repair", score_seed: int = 0, save: bool = False, modes=("fixed",)) -> list[dict]:
    """The wirings to score: the measured circuit first, then `draws` draws of every family with seeds
    seed, seed + 1, …, once per mode; each with the hash --resume uses. Re-tuned mode needs rate dynamics; its target
    is the measured circuit's operating point (RETUNE), whose own gain is the set one by construction."""
    data = load_circuit(parameters.circuit)
    connectome.check_weights(data, parameters.dynamics, parameters.synapse_threshold)  # relative weights: refused early
    for f in family_names:
        check_family(data, f, multi_edges)
        if _split(f)[0] == "boundary":  # fails here, before anything runs, when the circuit has no boundary
            left, right, readouts = populations(data, parameters)
            if not len(left) and not len(right) and not readouts:
                raise ValueError(f"The boundary null needs an input or a readout population, and the {data.key} circuit "
                                 "has neither. Name input cell types (--set input_types=…) or leave boundary out.")
    unknown = set(modes) - set(MODES)
    if unknown or not modes:
        raise ValueError(f"Choose modes from {', '.join(MODES)}.")
    for spec in scores:
        if _open_loop_spec(spec) is not None:
            s = open_loop_score(**_open_loop_spec(spec))["open_loop"]
            for item in [*s["drive"], *s["manipulations"]]:  # unknown types and empty sides fail before anything runs
                name, side = item.get("cell_type", item.get("name")), item["side"]
                if not len(data.members(name, None if side == "both" else side)):
                    raise ValueError(f"{name} has no {side} neurons in the {data.key} circuit.")
            for name in s["measure"]:
                data.members(name)
            toolkit.check_open_interventions(parameters, toolkit._interventions(s["manipulations"]), data.path)
        elif spec != "builtin":
            load_score(spec)  # a missing file or function fails before anything runs
    if getattr(data, "body", "fly") != "fly" and ("builtin" in scores or "retuned" in modes):
        # A circuit imported without a body (format 3) has no turn command, which the built-in scores and re-tuning read.
        raise ValueError(connectome.no_body_text(data, "the built-in turn scores or re-tuning")
                         + " Score its null draws with the open-loop score (--open-measure, with --open-drive), or a "
                           "function of your own built on toolkit.open_loop (--no-builtin --score file.py:function), "
                           "in fixed mode.")
    target = operating_point(parameters) if "retuned" in modes else None
    base = {"parameters": parameters.model_dump(mode="json"), "circuit_sha256": data.sha256, "scores": list(scores),
            "multi_edges": multi_edges, "score_seed": score_seed, "save": save, "retune_target": target,
            "circuit_path": str(data.path)}
    specs = [{**base, "family": "real", "mode": None, "draw": None, "seed": None}]
    specs += [{**base, "family": f, "mode": m, "draw": k, "seed": seed + k}
              for m in modes for f in family_names for k in range(draws)]
    for spec in specs:
        spec["hash"] = task_hash(parameters, data.sha256, spec["family"], spec["seed"], scores, multi_edges, score_seed,
                                 spec["mode"] or "fixed", data)
    return specs


def run(parameters: ConnectomeParameters, family_names=BASE, draws: int = 100, seed: int = 0, scores=("builtin",),
        workers: int = 1, on_result=None, skip=(), multi_edges: str = "repair", score_seed: int = 0,
        save: bool = False, specs: list[dict] | None = None, modes=("fixed",)) -> list[dict]:
    """Score the measured circuit and `draws` draws of each family, in each mode. Rows follow `plan`'s order (specs
    whose hash is in `skip` are left out and come back as None); each draw is written to a temporary file, scored and
    deleted (with `save`, written into data/circuits/local/ and kept). Every draw and score depends only on its own
    seed, so the rows do not depend on the number of workers. A wiring that fails becomes a row with an `error` text; a
    worker process that dies costs no rows (as in toolkit.run_trials). `on_result(index, row)` is called as each
    finishes."""
    specs = specs if specs is not None else plan(parameters, family_names, draws, seed, scores, multi_edges, score_seed,
                                                 save, modes)
    rows = [None] * len(specs)
    with tempfile.TemporaryDirectory(prefix="digitalfly-nulls-") as folder:
        tasks = [(k, {**s, "folder": folder}) for k, s in enumerate(specs) if s["hash"] not in set(skip)]

        def finished(index, row):
            rows[index] = row
            if on_result is not None:
                on_result(index, row)
        if workers <= 1:
            for task in tasks:
                finished(*_task(task))
        else:
            def failed(task, error):
                s = task[1]
                return {"family": s["family"], "mode": s["mode"], "draw": s["draw"], "seed": s["seed"],
                        "config_hash": s["hash"], "error": error}
            with toolkit.thread_limit(workers):
                toolkit._parallel(_task, tasks, workers, finished, failed)
    return rows


def null_statistics(real: float | None, values) -> dict:
    """The real value against a null distribution: mean, SD (n − 1), quantiles, the real value's percentile (mid-rank:
    100 × (below + half the ties) / n), a standardised effect size (real − mean) / SD and an empirical two-sided p-value
    with the +1 correction, min(1, 2 × min(1 + #null ≥ real, 1 + #null ≤ real) / (n + 1))."""
    values = np.asarray([v for v in values if v is not None and math.isfinite(v)], dtype=np.float64)
    n = int(values.size)
    result = {"real": real, "n": n, "mean": None, "sd": None, "quantiles": None, "percentile": None,
              "effect_size": None, "p_two_sided": None}
    if not n:
        return result
    result.update(mean=float(values.mean()), sd=float(values.std(ddof=1)) if n > 1 else None,
                  quantiles=dict(zip([f"{q:g}" for q in QUANTILES], np.quantile(values, QUANTILES).tolist())),
                  min=float(values.min()), max=float(values.max()))
    if real is None or not math.isfinite(real):
        return result
    below, equal, above = int((values < real).sum()), int((values == real).sum()), int((values > real).sum())
    result["percentile"] = 100 * (below + equal / 2) / n
    result["effect_size"] = (real - result["mean"]) / result["sd"] if result["sd"] else None
    result["p_two_sided"] = min(1., 2 * min(1 + above + equal, 1 + below + equal) / (n + 1))
    return result


# Bertamini et al. 2026: report the effect of where the weights sit apart from the effect of which neurons connect.
DECOMPOSITION = {"weight_placement": "weights", "wiring": "degree", "wiring_keeping_in_strength": "strength"}


def _median(values):
    values = [v for v in values if v is not None]
    return float(np.median(values)) if values else None


def compare(rows: list[dict]) -> dict:
    """Per family and mode: how its draws kept what it claims (draws with violations, which properties, pairs
    retained, how much in- and out-strength moved), the re-tuned gains, and for every score the real value against
    the family's draws (null_statistics). Then, side by side and never summed, the weight-placement effect (weights
    null) and the wiring effect (degree null, and the strength null that also keeps in-strength), and every family and
    score whose effect (measured − null mean) has opposite signs in the fixed and re-tuned modes. Rows with an error
    are left out."""
    rows = [r for r in rows if r is not None]
    relative = any(r.get("weight_unit") == "relative" for r in rows)  # a circuit with relative weights (format 4)
    symmetric = any("symmetric" in r for r in rows)  # a circuit declared undirected
    real = next((r for r in rows if r["family"] == "real" and not r.get("error")), None)
    real_scores = (real or {}).get("scores") or {}
    names = list(dict.fromkeys(k for r in rows if not r.get("error") for k in (r.get("scores") or {})))
    result = []
    for family, mode in dict.fromkeys((r["family"], r.get("mode") or "fixed") for r in rows if r["family"] != "real"):
        group = [r for r in rows if r["family"] == family and (r.get("mode") or "fixed") == mode]
        ok = [r for r in group if not r.get("error")]
        violated = {}
        for r in ok:
            for p in (r.get("violations") or "").split("+"):
                if p:
                    violated[p] = violated.get(p, 0) + 1
        retained = [r["pairs_retained"] for r in ok if r.get("pairs_retained") is not None]
        item = {"family": family, "mode": mode, "description": describe_family(family, relative, symmetric),
                "draws": len(group),
                "errors": len(group) - len(ok), "draws_with_violations": sum(not r.get("ok", True) for r in ok),
                "violated": violated, "claims": (ok[0].get("preservation") or {}).get("claims") if ok else None,
                "pairs_retained_mean": float(np.mean(retained)) if retained else None,
                "strength_change": {side: {"median_of_medians": _median([r.get(f"{side}_strength_change_median") for r in ok]),
                                           "largest": max((r.get(f"{side}_strength_change_max") or 0 for r in ok), default=None)}
                                    for side in ("in", "out")},
                "groups_restored": sum(r.get("groups_restored") or 0 for r in ok),
                "repeated_pairs": sum(r.get("repeated_pairs") or 0 for r in ok),
                "self_loops": sum(r.get("self_loops") or 0 for r in ok),
                "scores": {name: null_statistics(real_scores.get(name), [(r.get("scores") or {}).get(name) for r in ok])
                           for name in names}}
        if relative:  # draws that could not move a connection (a complete graph has nothing to swap) are the measured wiring
            item["draws_same_as_measured"] = sum(bool(r.get("same_as_measured")) for r in ok)
            # How closely strengths were kept, over the draws (approximate for every family but by construction none).
            item["strength_fit"] = {side: {
                "largest_error_median": _median([r.get(f"{side}_strength_change_max") for r in ok]),
                "largest_error_max": max((r.get(f"{side}_strength_change_max") or 0 for r in ok), default=None),
                "median_error_median": _median([r.get(f"{side}_strength_change_median") for r in ok]),
                "pearson_min": min((r[f"{side}_strength_pearson"] for r in ok if r.get(f"{side}_strength_pearson") is not None), default=None),
                "pearson_median": _median([r.get(f"{side}_strength_pearson") for r in ok]),
                "spearman_min": min((r[f"{side}_strength_spearman"] for r in ok if r.get(f"{side}_strength_spearman") is not None), default=None)}
                for side in ("in", "out")}
        if any(r.get("length_ks") is not None for r in ok):
            item["lengths"] = {"ks_median": _median([r.get("length_ks") for r in ok]),
                               "ks_max": max((r.get("length_ks") or 0 for r in ok), default=None),
                               "mean_length_mm_median": _median([r.get("mean_length_mm") for r in ok])}
        if mode == "retuned":
            gains = [r["tuned_global_gain"] for r in ok if r.get("tuned_global_gain") is not None]
            item["retune"] = {"median_global_gain": _median(gains), "min_global_gain": min(gains, default=None),
                              "max_global_gain": max(gains, default=None),
                              "not_reached": sum(r.get("retune_status", "").startswith("not reached") for r in ok)}
        result.append(item)
    found = {(f["family"], f["mode"]): f for f in result}
    decomposition = {}
    # Relative weights: the binned strength family keeps each node's inputs per weight bin, not its input weight.
    split = {("wiring_keeping_in_degree_per_weight_bin" if part == "wiring_keeping_in_strength" else part): family
             for part, family in DECOMPOSITION.items()} if relative else DECOMPOSITION
    for mode in dict.fromkeys(f["mode"] for f in result):
        parts = {part: found[(family, mode)] for part, family in split.items() if (family, mode) in found}
        if "weight_placement" in parts and "wiring" in parts:
            decomposition[mode] = {name: {part: {"family": f["family"], **{k: f["scores"][name][k] for k in
                                                 ("mean", "sd", "effect_size", "p_two_sided", "percentile")}}
                                          for part, f in parts.items()} for name in names}
    disagreements = []
    for family in dict.fromkeys(f["family"] for f in result):
        fixed, tuned = found.get((family, "fixed")), found.get((family, "retuned"))
        if not fixed or not tuned:
            continue
        for name in names:
            a, b = fixed["scores"][name], tuned["scores"][name]
            if a["real"] is None or a["mean"] is None or b["mean"] is None:
                continue
            da, db = a["real"] - a["mean"], b["real"] - b["mean"]
            if np.sign(da) * np.sign(db) < 0:
                disagreements.append({"family": family, "score": name, "fixed_effect": da, "retuned_effect": db,
                                      "fixed_p": a["p_two_sided"], "retuned_p": b["p_two_sided"]})
    return {"real": real and {"scores": real.get("scores"), "wiring_sha256": real.get("wiring_sha256")},
            "families": result, "wiring_vs_weight_placement": decomposition, "mode_disagreements": disagreements,
            "retune_rule": RETUNE, "scope": SCOPE_RELATIVE if relative else SCOPE, "score_notes": SCORE_NOTES,
            "method": "Each family's draws come from seeds seed … seed + draws − 1. Percentile: mid-rank. Effect size: "
                      "(real − null mean) / null SD. p: empirical two-sided with the +1 correction. Fixed mode scores "
                      "every wiring with the same parameters; re-tuned mode (engineered) first sets each draw's global "
                      "gain by RETUNE's rule. Weight placement and wiring are reported separately and never summed. "
                      "Rows with an error are left out."}


# Offline forecast controls. The signed target fractions in the cord are already
# normalized. Going via unsigned CircuitData would silently normalize them twice.
FORECAST_FAMILIES = ("weights", "degree", "sign", "target")
FORECAST_DRAWS = 99
FORECAST_SEED = 20261221


@dataclass(frozen=True)
class ForecastDraw:
    family: str
    index: int
    matrix: sparse.csr_matrix
    inputs: np.ndarray
    own_leg: bool = False

    @property
    def sha256(self):
        digest = hashlib.sha256(b"own-leg" if self.own_leg else b"all")
        for x, dtype in ((self.matrix.indptr, "<i8"), (self.matrix.indices, "<i8"),
                         (self.matrix.data, "<f8"), (self.inputs, "<f8")):
            digest.update(np.asarray(x.shape, dtype="<i8").tobytes())
            digest.update(np.asarray(x, dtype=dtype).tobytes())
        return digest.hexdigest()


def forecast_draws(matrix, inputs, relay_signs, *, sensory=False, draws=FORECAST_DRAWS, seed=FORECAST_SEED):
    """Measured, own pathway and four exchangeability checks for a relay-to-motor network.

    The matrix is target by source, with relay nodes first and terminal outputs last.
    Own for sensory forecasts is a mask on the *response*, before gain normalization.
    Descending targets move among relays only. Afferents can target any node.
    Generate independent, prefix-stable streams so scoring more draws preserves earlier ones.
    A malformed network or failed repair stops scoring. Never substitute a measured draw.
    """
    if type(draws) is not int or draws < 1 or type(seed) is not int or seed < 0:
        raise ValueError("Use a positive number of draws per family and a nonnegative seed.")
    m = sparse.csr_matrix(matrix, dtype=float, copy=True)
    m.sort_indices()
    b = np.asarray(inputs, dtype=float).copy()
    signs = np.asarray(relay_signs)
    n = m.shape[0]
    if (m.shape != (n, n) or signs.ndim != 1 or not 0 < len(signs) < n
            or b.ndim != 2 or b.shape[0] != n or not b.shape[1] or not np.isfinite(b).all()
            or not np.all(abs(signs) == 1) or not m.has_canonical_format or not m.nnz):
        raise ValueError("Expected a simple signed relay graph with aligned inputs.")
    edges = m.tocoo()
    post, pre, weight = edges.row.astype(np.int64), edges.col.astype(np.int64), edges.data
    if (np.any(pre >= len(signs)) or np.any(pre == post) or not np.isfinite(weight).all()
            or not np.array_equal(np.sign(weight), signs[pre])):
        raise ValueError("Expected signed relay outputs without loops or terminal sources.")
    yield ForecastDraw("measured", 0, m.copy(), b.copy())
    yield ForecastDraw("own", 0, m.copy() if sensory else sparse.csr_matrix(m.shape), b.copy(), sensory)
    groups = np.zeros_like(pre)
    for code, family in enumerate(FORECAST_FAMILIES):
        for index in range(draws):
            rng = np.random.default_rng([seed, code, index])
            target, w, drive = post, weight, b.copy()
            if family == "weights":
                w = signs[pre] * rng.permutation(abs(weight))
            elif family == "degree":
                target, repair = _repair(n, pre, rng.permutation(post), groups, np.ones(len(pre), bool), rng)
                if repair["unrepaired_groups"] or not np.array_equal(np.bincount(target), np.bincount(post)):
                    raise ValueError(f"Failed to preserve directed degrees on draw {index}.")
            elif family == "sign":
                w = rng.permutation(signs)[pre] * abs(weight)
            else:
                limit = n if sensory else len(signs)
                for source in drive[:limit].T:
                    values = source[source != 0.]
                    source[:] = 0.
                    source[rng.choice(limit, size=len(values), replace=False)] = values
            graph = sparse.csr_matrix((w, (target, pre)), shape=m.shape)
            if graph.nnz != m.nnz or np.any(graph.diagonal()):
                raise ValueError(f"Invalid {family} draw {index}.")
            yield ForecastDraw(family, index, graph, drive)


def forecast_comparison(errors, draws=FORECAST_DRAWS, *, excluded=()):
    """Compare matched, equally weighted unit errors in forecast_draws order.

    One-sided Monte Carlo ranks count ties against the measured graph. Numerical
    near ties are conservative too. Joint means both errors for every family.
    The deterministic own-pathway comparison has no randomization p-value.
    """
    e = np.asarray(errors, dtype=float)
    if type(draws) is not int or draws < 1:
        raise ValueError("Expected a positive draw count.")
    size = 2 + len(FORECAST_FAMILIES)*draws
    keep = np.ones(size, bool)
    for i in excluded:
        if type(i) is not int or not 2 <= i < size or not keep[i]:
            raise ValueError("Invalid exclusion index.")
        keep[i] = False
    if (e.shape != (keep.sum(), 2)
            or not np.isfinite(e).all() or (e < 0).any()):
        raise ValueError("Require finite RMSE and MAE from every forecast, including all requested draws.")
    names = ("rmse", "mae")
    real, own = e[:2]
    limit = real + 1.e-10 + 1.e-12*real
    families = {}
    raw = []
    group = np.repeat(FORECAST_FAMILIES, draws)[keep[2:]]
    for name in FORECAST_FAMILIES:
        sample = e[2:][group == name]
        n = len(sample)
        if not n:
            raise ValueError(f"No supported {name} controls. Increase --wiring-draws.")
        raw.extend(sample.tolist())
        scores = {}
        for j, metric in enumerate(names):
            values = sample[:, j]
            k = int((values <= limit[j]).sum())
            scores[metric] = dict(**null_statistics(float(real[j]), values), at_least_as_good=k,
                                  p_lower=(1+k)/(1+n), p_worst=(1+k+draws-n)/(1+draws))
        families[name] = dict(**scores, missing=draws-n, p_joint=max(v["p_lower"] for v in scores.values()),
                              p_worst=max(v["p_worst"] for v in scores.values()))
    return dict(measured=dict(zip(names, real.tolist())), own=dict(zip(names, own.tolist())),
                beats_own=bool(np.all(own > limit)), families=families,
                p_joint=max(s["p_joint"] for s in families.values()),
                p_worst=max(s["p_worst"] for s in families.values()), draws=raw)
