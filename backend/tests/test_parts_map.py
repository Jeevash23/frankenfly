"""The map of a whole brain (digitalfly/partsmap.py, GET /api/parts/map), checked by hand on small circuits written
here: the toy fly of conftest.py, a six-region cortex with and without positions, a circuit with self-connections, one
with no sides, one with a single part, one whose every node sits at one point, an edited brain and a fitted brain.
The brains imported on this computer are used only when they are present."""
import json
import os
from pathlib import Path
import subprocess
import sys
import numpy as np
import pytest
from digitalfly import edits, fit, partsmap
from digitalfly.neural import connectome
from conftest import toy_circuit
from fitbox import fitbox
from test_parts import client, configs, local, ok, refused  # noqa: F401 (fixtures)
from test_region_level import region_recipe
from test_region_nulls import regions

ROOT = Path(__file__).resolve().parents[2]


def get(client, circuit, **params):
    return ok(client.get("/api/parts/map", params={"circuit": circuit, **params}))


def by_key(m):
    return {n["key"]: n for n in m["nodes"]}


def write(folder, name, neurons, edges, types, sides=("left", "right"), classes=("s",), transmitters=("acetylcholine",),
          input_=None, positions=None, space="a synthetic grid", version=3, weights=None,
          position_text="Synthetic positions, in what the file calls mm."):
    """A small format-3 (or 4) circuit. neurons: (id, type, side, class, transmitter); edges: (pre, post, amount)."""
    header = {"format": "digitalfly-circuit", "version": version, "name": name, "species": "Synthetic animal",
              "kind": "Synthetic fixture, not biological data",
              "provenance": {"dataset": "synthetic", "release": "test", "specimen": "none", "coverage": "test",
                             "license": "CC0", "citations": ["A test fixture."], "sources": [{"name": "x", "sha256": "1"}],
                             "counts": {"neurons": len(neurons), "connections": len(edges), "cell_types": len(types)},
                             "build": {"synapse_threshold": None if version == 4 else 1}},
              "sign_rule": {"basis": "transmitter", "signs": {"acetylcholine": 1, "gaba": -1, "unknown": None}},
              "defaults": {"body": "none", "readout_types": [], "input": input_},
              "lookups": {"cell_type": list(types), "super_class": list(classes), "cell_class": [""],
                          "transmitter": list(transmitters), "side": list(sides)}}
    if weights:
        header["weights"] = weights
    if positions is not None:
        header["positions"] = {"unit": "mm", "space": space, **({"text": position_text} if position_text else {})}
    table = {"id": [n[0] for n in neurons], "cell_type": [types.index(n[1]) for n in neurons],
             "side": [list(sides).index(n[2]) for n in neurons], "super_class": [list(classes).index(n[3]) for n in neurons],
             "cell_class": [0] * len(neurons), "transmitter": [list(transmitters).index(n[4]) for n in neurons],
             "hop": [0] * len(neurons), **({"position": positions} if positions is not None else {})}
    data = {"pre": [e[0] for e in edges], "post": [e[1] for e in edges], "synapses": [e[2] for e in edges]}
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps({**header, "neurons": table, "edges": data}))


# -------------------------------------------------------------------------------------------------------- levels

def test_a_small_brain_is_drawn_neuron_by_neuron_and_the_levels_switch_at_the_stated_sizes(client, monkeypatch):
    m = get(client, "toy-brain")
    assert m["level"] == "neuron" and len(m["nodes"]) == 10 and "at most 400" in m["level_text"]
    assert [(lv["level"], lv["nodes"], lv["available"]) for lv in m["levels"]] == \
        [("neuron", 10, True), ("cell_type", 10, True), ("class", 7, True)]
    partsmap.PartsMap.model_validate(m)
    monkeypatch.setattr(partsmap, "MEMBER_LIMIT", 9)
    m = get(client, "toy-brain")
    assert m["level"] == "cell_type" and "more than 9" in m["level_text"]
    # Inh has a neuron on each side, so two nodes; Spd has one neuron on neither side.
    assert {"left:Inh", "right:Inh", "other:Spd", "left:Solo"} <= set(by_key(m)) and len(m["nodes"]) == 10
    monkeypatch.setattr(partsmap, "TYPE_LIMIT", 5)
    m = get(client, "toy-brain")
    assert m["level"] == "class" and "more than 5" in m["level_text"] and "A class's row is the mean" in m["layout_text"]
    # The toy fly has no cell classes, so a class is its super class, on each side.
    descending = by_key(m)["left:descending:"]
    assert descending["part"] is None and descending["parts"] == ["DNx", "DNy"] and descending["neurons"] == 2
    assert descending["name"] == "descending, no class, left"
    assert sum(n["neurons"] for n in m["nodes"]) == 10
    refused(client.get("/api/parts/map", params={"circuit": "toy-brain", "level": "neuron"}), 422,
            "more than the 9 a map draws one by one. Ask for the cell_type or class level.")
    refused(client.get("/api/parts/map", params={"circuit": "toy-brain", "level": "cell_type"}), 422,
            "more than the 5 a map draws one by one. Ask for the class level.")


def test_every_level_adds_up_to_the_brain(client):
    brain = ok(client.get("/api/parts", params={"circuit": "toy-brain"}))
    for level in partsmap.LEVELS:
        m = get(client, "toy-brain", level=level)
        assert sum(n["neurons"] for n in m["nodes"]) == brain["neurons"]
        assert sum(n["amount_out"] for n in m["nodes"]) == brain["total_weight"]
        assert m["amount_total"] + m["self_amount"] == brain["total_weight"]
        assert len({n["key"] for n in m["nodes"]}) == len(m["nodes"])


@pytest.mark.parametrize("params, status, words", [
    ({"circuit": "no-such-brain"}, 404, "There is no circuit named no-such-brain."),
    ({"circuit": "../configs"}, 422, "pattern"),
    ({"circuit": "toy-brain", "level": "region"}, 422, "level"),
    ({"circuit": "toy-brain", "edges": -1}, 422, "greater than or equal to 0"),
    ({"circuit": "toy-brain", "edges": 5001}, 422, "less than or equal to 5000"),
    ({"circuit": "toy-brain", "edges": "many"}, 422, "valid integer"),
])
def test_malformed_queries_are_refused_with_a_sentence(client, params, status, words):
    refused(client.get("/api/parts/map", params=params), status, words)


def test_the_function_refuses_what_the_endpoint_cannot_send(local):
    with pytest.raises(partsmap.PartsRefused, match="at most 5,000"):
        partsmap.brain_map("toy-brain", edges=6000)
    with pytest.raises(partsmap.PartsRefused, match="auto, neuron, cell_type or class"):
        partsmap.brain_map("toy-brain", level="region")


# -------------------------------------------------------------------------------------------------- the drawing

def test_a_circuit_without_positions_is_labelled_a_drawing_with_mirror_halves(client):
    m = get(client, "toy-brain", level="cell_type")
    assert m["layout"] == "a drawing of the wiring, not anatomy" and m["positions"] is None
    assert m["layout_text"].startswith("The file holds no positions, so this is a drawing of the wiring, not anatomy.")
    d = m["drawing"]
    assert d["mirrored"] and d["rank"] == "hops" and d["input"] == "visual_projection"
    nodes = by_key(m)
    for part in ("DNx", "DNy", "LCa"):
        left, right = nodes[f"left:{part}"], nodes[f"right:{part}"]
        assert left["x"] == -right["x"] < 0 and left["y"] == right["y"]
    # Nothing reaches Inh's right neuron, so its node sits on the unreached row, apart from its left twin.
    assert nodes["right:Inh"]["rank"] is None and nodes["left:Inh"]["rank"] == 2
    assert nodes["other:Spd"]["x"] == 0  # the middle column
    assert all(-1 <= n["x"] <= 1 and 0 <= n["y"] <= 1 and n["z"] is None for n in m["nodes"])
    # A super class keeps a column on each half: the stripes do not overlap.
    stripes = sorted((s["x0"], s["x1"]) for s in d["stripes"])
    assert all(a[1] <= b[0] for a, b in zip(stripes, stripes[1:])) and d["centre"]["x0"] == -d["centre"]["x1"]


def test_rows_count_connections_from_the_input_and_say_what_no_connection_reaches(client):
    m = get(client, "toy-brain", level="cell_type")
    nodes = by_key(m)
    # LCa is the input; LCa reaches DNx, DNy and Spd in one connection, Inh through Spd in two; nothing reaches Solo.
    assert [nodes[k]["rank"] for k in ("left:LCa", "left:DNx", "right:DNy", "other:Spd", "left:Inh")] == [0, 1, 1, 1, 2]
    # Solo and Inh's right neuron: nodes none of whose neurons anything reaches.
    assert nodes["left:Solo"]["rank"] is None and nodes["right:Inh"]["rank"] is None and m["drawing"]["unreached"] == 2
    assert [r["label"] for r in m["drawing"]["rows"]] == \
        ["the input", "a mean of 1 connection from the input", "a mean of 2 connections from the input",
         "not reached from the input"]
    assert nodes["left:Solo"]["row"] == 3 and nodes["left:LCa"]["row"] == 0
    rows = m["drawing"]["rows"]
    assert all(rows[n["row"]]["y0"] <= n["y"] <= rows[n["row"]]["y1"] for n in m["nodes"])


def test_the_layout_is_the_same_every_time_and_for_any_thread_count(client, local, tmp_path):
    first = get(client, "toy-brain")
    connectome._load.cache_clear()
    from digitalfly import parts
    parts._index.cache_clear()
    again = get(client, "toy-brain")
    assert json.dumps(first, sort_keys=True) == json.dumps(again, sort_keys=True)
    script = ("import json, sys; sys.path.insert(0, 'backend/src'); from pathlib import Path; "
              "from digitalfly.neural import connectome; from digitalfly import partsmap; "
              "connectome.LOCAL_DIR = Path(sys.argv[1]); "
              "print(json.dumps([partsmap.brain_map(c, level=l) for c in ('toy-brain', 'toy-cortex') "
              "for l in ('neuron', 'cell_type', 'class')], sort_keys=True))")
    answers = []
    for threads in ("1", "2"):
        env = {**os.environ, "OMP_NUM_THREADS": threads, "OPENBLAS_NUM_THREADS": threads, "MKL_NUM_THREADS": threads}
        done = subprocess.run([sys.executable, "-c", script, str(local)], cwd=ROOT, env=env, capture_output=True,
                              text=True, timeout=120)
        assert done.returncode == 0, done.stderr
        answers.append(done.stdout)
    assert answers[0] == answers[1]


def test_a_circuit_without_an_input_is_ranked_by_trophic_level(local, client):
    # A → B → C, and A → C: A only sends, C only receives.
    write(local, "chain", [("a", "A", "left", "s", "acetylcholine"), ("b", "B", "left", "s", "acetylcholine"),
                           ("c", "C", "left", "s", "acetylcholine")], [(0, 1, 5), (1, 2, 5), (0, 2, 5)],
          ["A", "B", "C"])
    m = get(client, "chain")
    assert m["drawing"]["rank"] == "trophic" and "trophic level" in m["layout_text"]
    ranks = {n["part"]: n["rank"] for n in m["nodes"]}
    assert ranks["A"] == 0 and 0 < ranks["B"] < ranks["C"]
    assert [r["label"] for r in m["drawing"]["rows"]][0] == "level 0"


def test_an_undirected_brain_without_an_input_or_positions_falls_back_to_its_hierarchy(client):
    m = get(client, "toy-cortex")
    assert m["layout"] == "a drawing of the wiring, not anatomy" and m["drawing"]["rank"] == "hierarchy"
    assert [r["label"] for r in m["drawing"]["rows"]] == m["groups"]
    assert m["words"]["amount"] == "weight" and "relative weights" in m["weights"]
    assert m["direction"] == "undirected" and not m["signed"]
    data = connectome.load_circuit("toy-cortex")
    # Each pair once with its weight: half the stored total, which holds both directions.
    assert m["amount_total"] == pytest.approx(data.synapses.sum() / 2) and m["edges_total"] == 9
    assert all(e[0] < e[1] for e in m["edges"])
    weights = {(m["nodes"][a]["name"], m["nodes"][b]["name"]): w for a, b, w, *_ in m["edges"]}
    assert weights[("M, left", "M, right")] == pytest.approx(2e-8)  # never rounded


# ------------------------------------------------------------------------------------------------- the edges

def test_the_cap_keeps_the_strongest_and_the_left_out_totals_add_up(client):
    every = get(client, "toy-brain", edges=5000)
    assert every["left_out"] == {"edges": 0, "amount": 0} and every["edges_shown"] == every["edges_total"] == 10
    amounts = [e[2] for e in every["edges"]]
    assert amounts == sorted(amounts, reverse=True)
    for cap in (0, 1, 3, 7):
        m = get(client, "toy-brain", edges=cap)
        assert m["edge_cap"] == cap and m["edges_shown"] == min(cap, 10)
        assert m["edges_shown"] + m["left_out"]["edges"] == m["edges_total"]
        assert m["amount_shown"] + m["left_out"]["amount"] == pytest.approx(m["amount_total"])
        assert m["amount_shown"] == sum(e[2] for e in m["edges"])
        assert all(e[2] == pytest.approx(e[3] + e[4] + e[5]) for e in m["edges"])
    # Each edge carries its sign: Inh's neurons (GABA, glutamate) inhibit DNx.
    m = get(client, "toy-brain", level="cell_type")
    nodes = m["nodes"]
    inhibits = [e for e in m["edges"] if nodes[e[0]]["part"] == "Inh"]
    assert inhibits and all(e[4] == e[2] and e[3] == 0 for e in inhibits)


def test_every_node_keeps_its_strongest_input_and_output_before_the_rest(local, client, monkeypatch):
    # Four parts wired all to all, strongly, and one weak pair elsewhere that the strongest alone would leave out.
    monkeypatch.setattr(partsmap, "PER_NODE", 1)
    types = ["A", "B", "C", "D", "W", "V"]
    neurons = [(t.lower(), t, "left", "s", "acetylcholine") for t in types]
    edges = [(i, j, 50 + 10 * i + 3 * j) for i in range(4) for j in range(4) if i != j] + [(4, 5, 1)]
    write(local, "clique", neurons, edges, types)
    full = get(client, "clique", edges=5000)
    assert full["edges_total"] == 13
    strongest = set()
    for end in (0, 1):  # each node's strongest output, then its strongest input
        for node in range(6):
            mine = [e for e in full["edges"] if e[end] == node]
            if mine:
                strongest.add(tuple(max(mine, key=lambda e: e[2])[:2]))
    m = get(client, "clique", edges=len(strongest))
    assert {tuple(e[:2]) for e in m["edges"]} == strongest and m["per_node"] == 1
    names = {(m["nodes"][a]["part"], m["nodes"][b]["part"]) for a, b, *_ in m["edges"]}
    assert ("W", "V") in names and m["left_out"]["edges"] == 13 - len(strongest)
    # Fewer places than those: the strongest of them.
    m = get(client, "clique", edges=2)
    assert [e[2] for e in m["edges"]] == sorted((e[2] for e in full["edges"] if tuple(e[:2]) in strongest),
                                                reverse=True)[:2]


def test_self_connections_stay_on_their_node_and_never_become_edges(local, client):
    write(local, "loops", [("a0", "A", "left", "s", "acetylcholine"), ("a1", "A", "right", "s", "acetylcholine"),
                           ("b0", "B", "left", "s", "gaba")],
          [(0, 0, 4), (0, 2, 10), (1, 2, 12), (2, 2, 3), (2, 0, 2)], ["A", "B"],
          transmitters=("acetylcholine", "gaba"), input_={"cell_types": ["A"]})
    m = get(client, "loops")
    nodes = {n["id"]: n for n in m["nodes"]}
    assert nodes["a0"]["self_amount"] == 4 and nodes["b0"]["self_amount"] == 3 and m["self_amount"] == 7
    assert all(e[0] != e[1] for e in m["edges"]) and m["amount_total"] == 24
    assert nodes["b0"]["sign"] == "inhibitory" and nodes["a0"]["transmitter"] == "acetylcholine"


def test_a_brain_with_no_sides_and_one_with_a_single_part_are_drawn(local, client):
    write(local, "nosides", [("x", "X", "center", "s", "acetylcholine"), ("y", "Y", "center", "t", "acetylcholine")],
          [(0, 1, 3)], ["X", "Y"], sides=("center",), classes=("s", "t"))
    m = get(client, "nosides", level="cell_type")
    assert not m["drawing"]["mirrored"] and "no halves" in m["layout_text"]
    assert {n["side"] for n in m["nodes"]} == {"other"} and all(-1 <= n["x"] <= 1 for n in m["nodes"])
    assert m["nodes"][0]["x"] != m["nodes"][1]["x"]  # each super class has a column of its own
    write(local, "single", [("a", "A", "left", "s", "acetylcholine"), ("b", "A", "right", "s", "acetylcholine")],
          [(0, 1, 6)], ["A"])
    for level in partsmap.LEVELS:
        m = get(client, "single", level=level)
        assert len(m["nodes"]) == 2 and m["edges_total"] == 1 and m["nodes"][0]["x"] == -m["nodes"][1]["x"]
    write(local, "empty", [("a", "A", "left", "s", "acetylcholine")], [], ["A"])
    m = get(client, "empty")
    assert m["edges"] == [] and m["largest"] == m["smallest"] == 0 and len(m["nodes"]) == 1


# ------------------------------------------------------------------------------------------------- positions

def positioned(tmp_path, local, space="a synthetic grid", table=None):
    recipe = region_recipe(tmp_path, np.array([[0, .2, .01, .05], [.2, 0, 0, 0], [.01, 0, 0, .3], [.05, 0, .3, 0]]),
                           table or regions(4))
    recipe["positions"] = {"columns": ["x", "y", "z"], "unit": "mm", "space": space,
                           "text": "Millimetres are assumed: the record gives no unit."}
    from digitalfly.data import importer
    importer.build(recipe, out_dir=local)
    return connectome.load_circuit("toy-cortex")


def test_measured_positions_pass_through_unchanged_with_their_unit_and_space(tmp_path, local, client):
    data = positioned(tmp_path, local)
    m = get(client, "toy-cortex")
    assert m["layout"] == "measured positions" and m["drawing"] is None and m["level"] == "neuron"
    p = m["positions"]
    assert (p["unit"], p["space"], p["text"]) == ("mm", "a synthetic grid",
                                                  "Millimetres are assumed: the record gives no unit.")
    assert p["axes"] is None and "planes of its coordinates" in p["axes_text"]
    for node in m["nodes"]:
        i = data.ids.index(node["id"])
        assert [node["x"], node["y"], node["z"]] == data.positions[i].tolist() and node["rank"] is None
    assert p["low"] == data.positions.min(axis=0).tolist() and p["high"] == data.positions.max(axis=0).tolist()
    # Above one node, a node sits at the mean of its neurons on its side. A region belongs to the group most of its
    # nodes have (here R0's two nodes are in groups b and a, so R0 is in a, as is R1).
    from digitalfly import parts
    group_of = dict(zip(parts.index("toy-cortex").type_names, parts.index("toy-cortex").type_class))
    groups = get(client, "toy-cortex", level="class")
    assert sum(n["neurons"] for n in groups["nodes"]) == 4
    for node in groups["nodes"]:
        members = [i for i in range(4) if data.side[i] == node["side"]
                   and group_of[data.type_names[data.type_index[i]]] == node["group"]]
        assert [node["x"], node["y"], node["z"]] == pytest.approx(data.positions[members].mean(axis=0).tolist())


def test_axes_are_named_only_when_the_file_names_all_three_and_its_sides_agree(tmp_path, local, client):
    words = "axes running from front to back, from right to left and from bottom to top"
    # regions(4): left nodes at x 0 and 2, right nodes at 1 and 3; y and z vary.
    table = "name,hemi,lobe,x,y,z\nR0,lh,a,0.0,9.0,1.0\nR0,rh,a,0.0,1.0,1.0\nR1,lh,b,5.0,8.0,2.0\nR1,rh,b,5.0,2.0,2.0\n"
    positioned(tmp_path, local, space=words, table=table)
    m = get(client, "toy-cortex")
    assert m["positions"]["axes"] == {"x": "front to back", "y": "right to left", "z": "bottom to top"}
    assert m["positions"]["space"] == words
    flipped = table.replace("9.0", "-9.0").replace("8.0", "-8.0")  # the left nodes now lie toward the right
    positioned(tmp_path, local, space=words, table=flipped)
    m = get(client, "toy-cortex")
    assert m["positions"]["axes"] is None and "do not lie that way" in m["positions"]["axes_text"]


def test_a_brain_whose_nodes_all_sit_at_one_point_says_so(tmp_path, local, client):
    table = "name,hemi,lobe,x,y,z\n" + "".join(f"R{k // 2},{'lh' if k % 2 == 0 else 'rh'},a,3.0,3.0,3.0\n"
                                               for k in range(4))
    positioned(tmp_path, local, table=table)
    m = get(client, "toy-cortex")
    assert m["positions"]["spread"] == 0 and {(n["x"], n["y"], n["z"]) for n in m["nodes"]} == {(3., 3., 3.)}


# ----------------------------------------------------------------------------------------- copies of brains

def test_an_edited_brain_is_mapped_with_its_label(client, local):
    edits.save("toy-brain", [{"op": "cut", "pre": {"types": ["LCa"]}, "post": {"types": ["DNx"]}}], name="cut")
    m = get(client, "edit-cut")
    assert m["edited"]["parent"] == "toy-brain" and m["labels"]["structure"].startswith("edited")
    parent = get(client, "toy-brain")
    assert m["amount_total"] + m["self_amount"] == parent["amount_total"] + parent["self_amount"] - 22


def test_a_fitted_brain_is_mapped_with_its_label(tmp_path, monkeypatch, client, local):
    from test_fit import FAST, target
    fitbox(local)
    request = fit.FitRequest.model_validate({
        "circuit": "fitbox", "parameters": {"synapse_threshold": 1, "global_gain": .005},
        "free": [{"kind": "global_gain", "low": .001, "high": .1}],
        "targets": [target("OUT", .3), target("U1", .3)], **FAST, "holdout": "none", "starts": 1})
    fit.save(fit.run(request), "mapped")
    m = get(client, "edit-fit-mapped")
    assert m["edited"] and m["labels"]["structure"].startswith("fitted") and m["drawing"]["rank"] == "hops"


def test_the_other_parts_answers_do_not_change(client):
    before = [ok(client.get(path, params=params)) for path, params in (
        ("/api/parts", {"circuit": "toy-brain"}), ("/api/parts/matrix", {"circuit": "toy-brain"}),
        ("/api/parts/type", {"circuit": "toy-brain", "cell_type": "DNx"}))]
    for level in partsmap.LEVELS:
        get(client, "toy-brain", level=level)
    after = [ok(client.get(path, params=params)) for path, params in (
        ("/api/parts", {"circuit": "toy-brain"}), ("/api/parts/matrix", {"circuit": "toy-brain"}),
        ("/api/parts/type", {"circuit": "toy-brain", "cell_type": "DNx"}))]
    assert before == after


def test_the_map_reads_and_never_writes(client, local):
    before = {p.name: p.read_bytes() for p in local.iterdir()}
    for level in partsmap.LEVELS:
        get(client, "toy-brain", level=level)
    assert {p.name: p.read_bytes() for p in local.iterdir()} == before


# -------------------------------------------------------------------------------- the brains on this computer

@pytest.mark.parametrize("name", ["fafb783-dna02", "human-shafiei2019-dk68", "celegans-witvliet2021",
                                  "larva-winding2023-signed", "fafb783-whole-brain"])
def test_the_brains_on_this_computer_are_mapped(name):
    try:
        connectome.circuit_path(name)
    except FileNotFoundError:
        pytest.skip(f"{name} is not on this computer (import or build it to run this test)")
    m = partsmap.brain_map(name)
    partsmap.PartsMap.model_validate(m)
    assert len(m["nodes"]) <= 3000 and m["edges_shown"] <= partsmap.EDGES_DEFAULT
    assert m["amount_shown"] + m["left_out"]["amount"] == pytest.approx(m["amount_total"])
    if m["edges_total"] <= partsmap.EDGES_LIMIT:  # every connection fits in one answer: check the stated rule against it
        full = partsmap.brain_map(name, edges=partsmap.EDGES_LIMIT)
        for cap in (68, 300, partsmap.EDGES_DEFAULT):
            check_edge_claim(full, partsmap.brain_map(name, edges=cap), undirected=m["direction"] == "undirected")
    if name.startswith("human"):
        assert m["layout"] == "measured positions" and m["level"] == "neuron" and len(m["nodes"]) == 68
        assert m["positions"]["axes"] == {"x": "front to back", "y": "right to left", "z": "bottom to top"}
        assert "Millimetres are assumed" in m["positions"]["text"]
    else:
        assert m["layout"] == "a drawing of the wiring, not anatomy"
    if name == "fafb783-whole-brain":
        assert m["level"] == "class" and sum(n["neurons"] for n in m["nodes"]) == 134_180


# ------------------------------------------------------------------------------------------- after the review

def plain_hops(data):
    """Breadth first from the default input with wide integers, written independently of partsmap."""
    from scipy import sparse
    mask, _ = connectome.default_input(data)
    n = len(data.ids)
    forward = sparse.csr_matrix((np.ones(len(data.pre), np.int64), (data.post, data.pre)), shape=(n, n))
    distance, frontier, step = np.full(n, np.inf), mask.copy(), 0
    while frontier.any():
        distance[frontier] = step
        frontier = ((forward @ frontier.astype(np.int64)) > 0) & ~np.isfinite(distance)
        step += 1
    return distance


@pytest.mark.parametrize("k", [127, 128, 200, 255, 256, 300])
def test_a_neuron_with_many_inputs_from_the_frontier_is_reached(local, client, k):
    neurons = [(f"i{j}", "IN", "left", "s", "acetylcholine") for j in range(k)] + [("t", "T", "left", "s", "acetylcholine")]
    write(local, f"fan{k}", neurons, [(j, k, 1) for j in range(k)], ["IN", "T"], input_={"cell_types": ["IN"]})
    m = get(client, f"fan{k}", level="cell_type")
    target = by_key(m)["left:T"]
    assert target["rank"] == 1 and target["unreached"] == 0
    assert m["drawing"]["rows"][target["row"]]["label"] == "a mean of 1 connection from the input"
    distance, _ = partsmap._breadth_first(connectome.load_circuit(f"fan{k}"))
    assert distance[k] == 1


@pytest.mark.parametrize("name", ["larva-winding2023", "fafb783-whole-brain", "fafb783-dna02"])
def test_hops_agree_with_a_plain_breadth_first_search_on_the_brains_here(name):
    try:
        connectome.circuit_path(name)
    except FileNotFoundError:
        pytest.skip(f"{name} is not on this computer")
    data = connectome.load_circuit(name)
    got, _ = partsmap._breadth_first(data)
    want = plain_hops(data)
    assert np.array_equal(np.isinf(got), np.isinf(want)) and np.array_equal(got[np.isfinite(got)], want[np.isfinite(want)])


def test_rows_round_half_up_and_only_the_input_sits_on_the_input_row():
    ranks = np.array([0.0, 0.2, 0.25, 0.5, 0.75, 1.0, 1.25, 1.75, 2.25])
    row, rows = partsmap._rows(ranks, {"rank": "hops"}, ["g"], {"group": "super class"}, mean=True)
    said = [rows[r]["rank"] for r in row]
    assert said == [0, 0.5, 0.5, 0.5, 1, 1, 1.5, 2, 2.5]
    assert rows[row[0]]["label"] == "the input" and rows[row[1]]["label"] == "a mean of 0.5 connections from the input"
    row, rows = partsmap._rows(np.array([0.0, 1.0, 2.0]), {"rank": "hops"}, ["g"], {"group": "super class"})
    assert [r["label"] for r in rows] == ["the input", "1 connection from the input", "2 connections from the input"]


def test_a_node_nothing_reaches_is_on_the_unreached_row_and_a_partly_reached_one_says_so(local, client):
    # IN → X left and Y left (one of Y's two left neurons); X right and the other Y neuron receive nothing.
    neurons = [("i", "IN", "left", "s", "acetylcholine"), ("xl", "X", "left", "s", "acetylcholine"),
               ("xr", "X", "right", "s", "acetylcholine"), ("y1", "Y", "left", "s", "acetylcholine"),
               ("y2", "Y", "left", "s", "acetylcholine"), ("z", "Z", "left", "s", "acetylcholine")]
    write(local, "partly", neurons, [(0, 1, 4), (0, 3, 4), (2, 5, 1)], ["IN", "X", "Y", "Z"], input_={"cell_types": ["IN"]})
    m = get(client, "partly", level="cell_type")
    nodes, rows = by_key(m), m["drawing"]["rows"]
    unreached_row = next(k for k, r in enumerate(rows) if r["rank"] is None)
    assert nodes["right:X"]["row"] == unreached_row and nodes["right:X"]["rank"] is None
    assert nodes["right:X"]["unreached"] == 1 and nodes["left:X"]["unreached"] == 0 and nodes["left:X"]["rank"] == 1
    assert nodes["left:Y"]["unreached"] == 1 and nodes["left:Y"]["rank"] == 1 and nodes["left:Y"]["row"] != unreached_row
    assert m["drawing"]["unreached"] == 2 and m["drawing"]["partly_reached"] == 1  # right:X and left:Z; left:Y
    # Neuron by neuron, each neuron has its own count.
    m = get(client, "partly", level="neuron")
    ids = {n["id"]: n for n in m["nodes"]}
    assert ids["y1"]["rank"] == 1 and ids["y2"]["rank"] is None and ids["y2"]["unreached"] == 1
    assert m["drawing"]["rows"][ids["y1"]["row"]]["label"] == "1 connection from the input"


def per_node_set(full, k, undirected=False):
    """Each node's k strongest connections out and in (either way when undirected), from every connection."""
    chosen = set()
    for node in range(len(full["nodes"])):
        ends = [lambda e: e[0] == node or e[1] == node] if undirected else [lambda e: e[0] == node, lambda e: e[1] == node]
        for mine in ends:
            ranked = sorted((e for e in full["edges"] if mine(e)), key=lambda e: (-e[2], e[0], e[1]))
            chosen.update(tuple(e[:2]) for e in ranked[:k])
    return chosen


def check_edge_claim(full, m, undirected=False):
    """The connections drawn are what the answer says: each node's per_node strongest, then the strongest of the rest."""
    shown = [tuple(e[:2]) for e in m["edges"]]
    k = m["per_node"]
    first = per_node_set(full, k, undirected) if k else set()
    assert m["per_node_kept"] == len(first) and first <= set(shown)
    rest = [e for e in full["edges"] if tuple(e[:2]) not in first]
    assert [tuple(e[:2]) for e in rest[:m["edges_shown"] - len(first)]] == [s for s in shown if s not in first]
    assert m["edges_shown"] == min(m["edge_cap"], m["edges_total"])


def test_the_drawn_connections_follow_the_rule_the_answer_states_at_every_cap(local, client):
    types = ["A", "B", "C", "D", "W", "V"]
    neurons = [(t.lower(), t, "left", "s", "acetylcholine") for t in types]
    edges = [(i, j, 50 + 10 * i + 3 * j) for i in range(4) for j in range(4) if i != j] + [(4, 5, 1)]
    write(local, "clique", neurons, edges, types)
    full = get(client, "clique", edges=5000)
    for cap in range(0, 14):
        m = get(client, "clique", edges=cap)
        check_edge_claim(full, m)
        if m["per_node"] == 0:  # not even each node's strongest fits: the strongest overall
            assert [tuple(e[:2]) for e in m["edges"]] == [tuple(e[:2]) for e in full["edges"][:cap]]
    assert get(client, "clique", edges=13)["per_node"] == 2
    assert get(client, "clique", edges=2)["per_node"] == 0


def test_an_undirected_brain_ranks_a_node_s_links_by_strength_at_either_end(local, client):
    # A0 B1 C2 D3 E4 F5 G6: A–F 30, A–E 20, A–B 10, B–C 1, B–D 1, B–G 0.5. B's strongest are A–B, then B–C or B–D.
    pairs = [(0, 5, 30), (0, 4, 20), (0, 1, 10), (1, 2, 1), (1, 3, 1), (1, 6, .5)]
    types = list("ABCDEFG")
    neurons = [(t.lower(), t, "left", "s", "unknown") for t in types]
    edges = [(a, b, w) for a, b, w in pairs] + [(b, a, w) for a, b, w in pairs]
    write(local, "links", neurons, edges, types, transmitters=("unknown",), version=4,
          weights={"unit": "relative", "quantity": "synthetic", "direction": "undirected"})
    full = get(client, "links", edges=5000)
    m = get(client, "links", edges=len(per_node_set(full, 2, True)))
    check_edge_claim(full, m, undirected=True)
    names = {(m["nodes"][a]["part"], m["nodes"][b]["part"]) for a, b, *_ in m["edges"]}
    assert ("A", "B") in names


def test_the_axes_sentence_says_when_the_sides_could_not_be_checked(local, client):
    words = "axes running from front to back, from right to left and from bottom to top"
    write(local, "posnoside", [("a", "A", "center", "s", "acetylcholine"), ("b", "B", "center", "s", "acetylcholine")],
          [(0, 1, 2)], ["A", "B"], sides=("center",), positions=[[0, 0, 0], [1, 2, 0]], space=words)
    p = get(client, "posnoside")["positions"]
    assert p["axes"] is not None and "could not be checked" in p["axes_text"] and "lie as it says" not in p["axes_text"]


def test_an_assumed_unit_is_said_to_be_assumed_and_a_recorded_one_is_not(local, client):
    said = ("One position per region. The record names them coordinates and gives no unit. Millimetres are assumed "
            "from their spread. The record's fibre lengths have no unit either.")
    write(local, "assumed", [("a", "A", "left", "s", "acetylcholine"), ("b", "A", "right", "s", "acetylcholine")],
          [(0, 1, 2)], ["A"], positions=[[0, 0, 0], [5, 0, 0]], position_text=said)
    m = get(client, "assumed")
    p = m["positions"]
    assert p["unit_assumed"] is True
    assert p["unit_text"] == "The record names them coordinates and gives no unit. Millimetres are assumed from their spread."
    assert "assumed" in m["layout_text"]
    write(local, "recorded", [("a", "A", "left", "s", "acetylcholine"), ("b", "A", "right", "s", "acetylcholine")],
          [(0, 1, 2)], ["A"], positions=[[0, 0, 0], [5, 0, 0]], position_text="Soma positions in millimetres, as measured.")
    m = get(client, "recorded")
    assert m["positions"]["unit_assumed"] is False and "assumed" not in m["layout_text"]
    write(local, "silent", [("a", "A", "left", "s", "acetylcholine"), ("b", "A", "right", "s", "acetylcholine")],
          [(0, 1, 2)], ["A"], positions=[[0, 0, 0], [5, 0, 0]], position_text=None)
    m = get(client, "silent")
    assert m["positions"]["unit_assumed"] is False and m["positions"]["unit_text"] is None


def test_a_level_too_large_falls_back_to_the_automatic_one_when_asked_to(client, monkeypatch):
    monkeypatch.setattr(partsmap, "MEMBER_LIMIT", 5)
    m = get(client, "toy-brain", level="neuron", fallback="true")
    assert m["level"] == "cell_type" and m["asked_level"] == "neuron" and m["fell_back"] is True
    assert m["level_text"].startswith("This brain has 10 neurons, too many to draw one by one, so")
    m = get(client, "toy-brain", level="class", fallback="true")
    assert m["level"] == "class" and m["fell_back"] is False
    refused(client.get("/api/parts/map", params={"circuit": "toy-brain", "level": "neuron"}), 422, "more than the 5")


def test_words_have_no_colons_counts_agree_and_class_names_can_be_told_apart(local, client, monkeypatch):
    write(local, "one", [("a", "A", "left", "s", "acetylcholine")], [], ["A"])
    m = get(client, "one")
    assert "1 neuron," in m["level_text"] and "1 neurons" not in m["level_text"]
    for lv in m["levels"]:
        assert ":" not in lv["text"]
    monkeypatch.setattr(partsmap, "MEMBER_LIMIT", 3)
    m = get(client, "toy-brain", level="cell_type")
    assert ":" not in m["level_text"] and ":" not in m["layout_text"]
    # The same cell class in two super classes: each name says its super class.
    neurons = [("a", "A", "left", "s", "acetylcholine"), ("b", "B", "left", "t", "acetylcholine")]
    path = local / "dupes.json"
    write(local, "dupes", neurons, [(0, 1, 3)], ["A", "B"], classes=("s", "t"))
    raw = json.loads(path.read_text())
    raw["lookups"]["cell_class"] = ["cluster 1"]
    path.write_text(json.dumps(raw))
    m = get(client, "dupes", level="class")
    assert sorted(n["name"] for n in m["nodes"]) == ["cluster 1 (s), left", "cluster 1 (t), left"]


HAND_GRAPHS = {
    "chain": [[0, 1, 0], [0, 0, 1], [0, 0, 0]],
    "cycle": [[0, 1, 0], [0, 0, 1], [1, 0, 0]],
    "cycle and tail": [[0, 1, 0, 0], [0, 0, 1, 0], [1, 0, 0, 1], [0, 0, 0, 0]],
    "self-connections": [[3, 1, 0], [0, 7, 1], [0, 0, 2]],
    "two parts": [[0, 1, 0, 0], [0, 0, 0, 0], [0, 0, 0, 2], [0, 0, 0, 0]],
    "isolated": [[0, 0], [0, 0]],
    "uneven pair": [[0, 3], [1, 0]],
}


@pytest.mark.parametrize("name", HAND_GRAPHS)
def test_trophic_levels_match_an_independent_least_squares_solve(name):
    from scipy import sparse
    from scipy.sparse import csgraph
    w = np.array(HAND_GRAPHS[name], float)
    np.fill_diagonal(w, 0)
    u, v = w.sum(0) + w.sum(1), w.sum(0) - w.sum(1)
    laplace = np.diag(u) - w - w.T
    want = np.zeros(len(w))
    _, label = csgraph.connected_components(sparse.csr_matrix(w), directed=True, connection="weak")
    for c in set(label.tolist()):
        m = np.flatnonzero(label == c)
        if len(m) > 1:
            h = np.linalg.lstsq(laplace[np.ix_(m, m)], v[m], rcond=None)[0]
            want[m] = h - h.min()
    got = partsmap._trophic(sparse.csr_matrix(np.array(HAND_GRAPHS[name], float)))
    assert np.allclose(got, want, atol=1e-8)


def test_the_map_is_the_same_at_1_and_4_threads_on_a_larger_brain_and_the_brains_here(local):
    rng = np.random.default_rng(3)
    n, types = 1600, [f"T{k}" for k in range(240)]
    neurons = [(f"n{i}", types[i % 240], ("left", "right", "center")[i % 3], ("s", "t", "u")[(i // 240) % 3],
                ("acetylcholine", "gaba")[i % 5 == 0]) for i in range(n)]
    pre, post = rng.integers(0, n, 9000), rng.integers(0, n, 9000)
    edges = sorted({(int(a), int(b)): int(w) for a, b, w in zip(pre, post, rng.integers(1, 40, 9000)) if a != b}.items())
    write(local, "big", neurons, [(a, b, w) for (a, b), w in edges], types, sides=("left", "right", "center"),
          classes=("s", "t", "u"), transmitters=("acetylcholine", "gaba"), input_={"cell_types": ["T0", "T1"]})
    names = ["big"] + [c for c in ("larva-winding2023-signed", "celegans-witvliet2021", "human-shafiei2019-dk68")
                       if (connectome.LOCAL_DIR / f"{c}.npz").exists() or (connectome.LOCAL_DIR / f"{c}.json").exists()]
    script = ("import hashlib, json, sys; sys.path.insert(0, 'backend/src'); from pathlib import Path; "
              "from digitalfly.neural import connectome; from digitalfly import partsmap; "
              "connectome.LOCAL_DIR = Path(sys.argv[1]); "
              "print(hashlib.sha256(json.dumps([partsmap.brain_map(c, level=l, fallback=True) for c in sys.argv[2:] "
              "for l in ('neuron', 'cell_type', 'class')], sort_keys=True).encode()).hexdigest())")
    answers = []
    for threads in ("1", "4"):
        env = {**os.environ, "OMP_NUM_THREADS": threads, "OPENBLAS_NUM_THREADS": threads, "MKL_NUM_THREADS": threads}
        done = subprocess.run([sys.executable, "-c", script, str(local), *names], cwd=ROOT, env=env,
                              capture_output=True, text=True, timeout=300)
        assert done.returncode == 0, done.stderr
        answers.append(done.stdout)
    assert answers[0] == answers[1]
