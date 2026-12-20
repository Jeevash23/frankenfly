"""Offline BANC sensory input builder. The existing cord graph is read-only."""
import json
from collections import Counter

import numpy as np

from digitalfly import steering, vnc
from digitalfly.neural import cord

CACHE = cord.CACHE.with_name("afferents-v1.json")
CHANNELS = ("position", "direction")


def build(folder):
    """Keep annotated position and direction afferents reaching the existing relay or motor pools."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.feather as ft

    graph = cord.load()
    nodes = set(graph["relays"]) | set(graph["motors"])
    files = vnc.verified(folder, vnc.ROOT / "data/banc/downloads.json")
    meta = ft.read_table(files["banc_888_meta.feather"], columns=[
        "banc_888_id", "side", "body_part_sensory", "cell_class", "cell_sub_class", "cell_function_detailed"])
    sources = {}
    for cell, side, leg, kind, label, signal in zip(*(c.to_pylist() for c in meta.columns)):
        if kind != "chordotonal_organ_neuron" or signal not in CHANNELS:
            continue
        name = f"{side}_{leg}"
        receptor = "claw" if signal == "position" else "hook"
        if name in cord.LEGS and f"_{receptor}_" in (label or ""):
            sources[cell] = (CHANNELS.index(signal), cord.LEGS.index(name))
    source_ids = pa.array(sorted(sources))
    edges = pa.ipc.open_file(str(files["banc_888_edgelist_simple_v3.feather"]))
    contacts = []
    for i in range(edges.num_record_batches):
        batch = edges.get_batch(i).select(["pre", "post", "count", "post_count"])
        subset = batch.filter(pc.is_in(batch["pre"], value_set=source_ids))
        for pre, post, count, total in zip(*(c.to_pylist() for c in subset.columns)):
            if post in nodes and count >= 5:
                contacts.append((pre, post, count, total))
    reached = {a for a, *_ in contacts}
    groups = Counter(sources[k] for k in reached)
    if len(groups) != 12:
        raise ValueError("Missing a leg or afferent class in the BANC projection.")
    return dict(cord=cord.SHA, sources={k: sources[k] for k in sorted(reached)}, edges=sorted(contacts),
                candidates=len(sources), source="BANC v888, doi:10.7910/DVN/7WTH1N v3.0 CC BY 4.0")


def write():
    data = build(CACHE.parent)
    CACHE.write_text(json.dumps(data, sort_keys=True, separators=(",", ":"))+"\n")
    print(steering.digest(CACHE), data["candidates"], len(data["sources"]), len(data["edges"]))


if __name__ == "__main__":
    write()


SHA = "d38cec9957d19da91bbbcc12894faa1947e179256a161396f2706c07c55d9294"


def load():
    if not CACHE.is_file() or steering.digest(CACHE) != SHA:
        raise ValueError("Build the pinned BANC sensory edges with python -m digitalfly.afferents.")
    return json.loads(CACHE.read_text())


def projection(graph, aff):
    nodes = {k: i for i, k in enumerate([*graph["relays"], *graph["motors"]])}
    inputs = np.zeros((len(nodes), 12))
    for pre, post, count, total in aff["edges"]:
        kind, leg = aff["sources"][pre]
        inputs[nodes[post], kind*6+leg] += count / total
    return inputs


def kernel(recurrent=True, hz=30, *, inhibition=True):
    """Input pulses held across 180 Hz substeps. One column per sensory class and leg."""
    from scipy.sparse import eye
    from scipy.sparse.linalg import spsolve
    graph = cord.load()
    model = cord.Cord(graph, recurrent=recurrent)
    if not inhibition:
        # Remove negative relay outputs without changing the remaining synapse fractions.
        model.matrix.data[model.matrix.data < 0] = 0.
        model.matrix.eliminate_zeros()
    inputs = projection(graph, load())
    steady = model.pool @ spsolve(eye(len(inputs), format="csr")-model.matrix, inputs)[model.n:]
    state = np.zeros_like(inputs)
    h = np.empty((48, 6, 12))
    alpha = -np.expm1(-1/(180*cord.TAU))
    if hz not in (20, 30):
        raise ValueError("Expected a 20 or 30 Hz camera.")
    for i in range(len(h)):
        for _ in range(180//hz):
            state += alpha * (model.matrix @ state + inputs*(i == 0) - state)
        h[i] = model.pool @ state[model.n:]
    if not np.allclose(h.sum(0), steady, rtol=0, atol=1.e-10):
        raise ValueError("Incomplete sensory impulse response.")
    return h
