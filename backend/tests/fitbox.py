"""A small format-3 brain for the fit tests: an input type, two cell types with no sign (U1 reaches the measured
output, U2 reaches only a part no target reads), a known inhibitory type and two outputs."""
import json

# id, cell type, transmitter, side
NEURONS = [("i0", "IN", "acetylcholine", "left"), ("i1", "IN", "acetylcholine", "right"),
           ("u0", "U1", "unknown", "left"), ("u1", "U1", "unknown", "right"),
           ("v0", "U2", "unknown", "left"), ("v1", "U2", "unknown", "right"),
           ("k0", "K", "gaba", "left"), ("k1", "K", "gaba", "right"),
           ("o0", "OUT", "acetylcholine", "left"), ("o1", "OUT", "acetylcholine", "right"),
           ("p0", "OUT2", "acetylcholine", "left"), ("p1", "OUT2", "acetylcholine", "right")]
# pre → post: synapses
EDGES = [(0, 2, 30), (1, 3, 30), (0, 8, 40), (1, 9, 40), (2, 8, 25), (3, 9, 25), (0, 4, 20), (1, 5, 20),
         (4, 10, 30), (5, 11, 30), (0, 6, 10), (1, 7, 10), (6, 8, 8), (7, 9, 8), (8, 10, 12), (9, 11, 12)]


def fitbox(folder, name="fitbox", edges=EDGES, other="unknown"):
    types = sorted({n[1] for n in NEURONS})
    transmitters = sorted({n[2] for n in NEURONS})
    header = {"format": "digitalfly-circuit", "version": 3, "name": "Fit box", "species": "Synthetic animal",
              "kind": "Synthetic fixture, not biological data",
              "provenance": {"dataset": "synthetic", "release": "test", "specimen": "none", "coverage": "test",
                             "license": "CC0", "citations": ["A test fixture."], "sources": [{"name": "x", "sha256": "1"}],
                             "counts": {"neurons": len(NEURONS), "connections": len(edges), "cell_types": len(types)},
                             "build": {"synapse_threshold": 1}},
              "sign_rule": {"basis": "transmitter", "signs": {"acetylcholine": 1, "gaba": -1, "unknown": None}},
              "defaults": {"body": "none", "readout_types": [], "input": {"cell_types": ["IN"]},
                           "suggested_parameters": {"synapse_threshold": 1}},
              "lookups": {"cell_type": types, "super_class": ["s"], "cell_class": [""], "transmitter": transmitters,
                          "side": ["left", "right"]}}
    neurons = {"id": [n[0] for n in NEURONS], "cell_type": [types.index(n[1]) for n in NEURONS],
               "super_class": [0] * len(NEURONS), "cell_class": [0] * len(NEURONS),
               "transmitter": [transmitters.index(n[2]) for n in NEURONS],
               "side": [0 if n[3] == "left" else 1 for n in NEURONS], "hop": [0] * len(NEURONS)}
    data = {"pre": [e[0] for e in edges], "post": [e[1] for e in edges], "synapses": [e[2] for e in edges]}
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.json"
    path.write_text(json.dumps({**header, "neurons": neurons, "edges": data}))
    return path
