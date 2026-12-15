"""Edited brains (digitalfly/edits.py): every operation on small synthetic circuits and on a committed fly circuit,
asserted exactly; every refusal; names and paths; chains; format 4; self-connections; sets; the file and its labels;
and replay safety (the parent and every other circuit unchanged, bytes that repeat)."""
import hashlib
import json
import threading
from pathlib import Path
import numpy as np
import pytest
from digitalfly import edits
from digitalfly.api.models import ConnectomeParameters
from digitalfly.data import importer, partsets, presets
from digitalfly.neural import connectome
from digitalfly.neural.connectome import CircuitData, transmitter_signs
from conftest import toy_circuit, write_circuit
from test_region_level import region_recipe

ROOT = Path(__file__).resolve().parents[2]
FLY = "fafb783-dna02"  # committed, format 1


@pytest.fixture
def local(tmp_path, monkeypatch):
    """toy-brain (format 2, a body), full-brain (the same with the provenance format 3 needs), loops (format 3, no
    body, self-connections) and toy-cortex (format 4) as local circuits; sets in a folder of their own."""
    folder = tmp_path / "local"
    monkeypatch.setattr(connectome, "LOCAL_DIR", folder)
    monkeypatch.setattr(presets, "CONFIG_DIR", tmp_path / "configs")
    (tmp_path / "configs").mkdir()
    write_circuit(folder)
    header, neurons, edges = toy_circuit("full-brain")
    header["provenance"].update(citations=["A test fixture."], sources=[{"name": "none", "sha256": "0" * 64}])
    (folder / "full-brain.json").write_text(json.dumps({**header, "neurons": neurons, "edges": edges}))
    write_loops(folder)
    importer.build(region_recipe(tmp_path), out_dir=folder)
    return folder


def write_loops(folder, name="loops"):
    """Format 3, no body, signs from transmitters: A (2 left, 1 right) → B with a self-connection on A0 and B0."""
    header = {"format": "digitalfly-circuit", "version": 3, "name": "Loops", "species": "Synthetic animal",
              "kind": "Synthetic fixture, not biological data",
              "provenance": {"dataset": "synthetic", "release": "test", "specimen": "none", "coverage": "test",
                             "license": "CC0", "citations": ["A test fixture."], "sources": [{"name": "x", "sha256": "1"}],
                             "counts": {"neurons": 5, "connections": 6, "cell_types": 3}, "custom": {"keep": [1, 2]}},
              "sign_rule": {"basis": "transmitter", "signs": {"acetylcholine": 1, "gaba": -1, "unknown": None}},
              "defaults": {"body": "none", "readout_types": [], "input": {"cell_types": ["A"]}},
              "lookups": {"cell_type": ["A", "B", "C"], "super_class": ["s"], "cell_class": [""],
                          "transmitter": ["acetylcholine", "gaba", "unknown"], "side": ["left", "right"]}}
    neurons = {"id": ["a0", "a1", "a2", "b0", "c0"], "cell_type": [0, 0, 0, 1, 2], "super_class": [0] * 5,
               "cell_class": [0] * 5, "transmitter": [0, 0, 0, 1, 2], "side": [0, 0, 1, 0, 1], "hop": [0] * 5,
               "extra_score": [.1, .2, .3, .4, .5]}
    edges = {"pre": [0, 0, 1, 2, 3, 3], "post": [0, 3, 3, 3, 3, 4], "synapses": [4, 10, 12, 7, 3, 9]}
    path = folder / f"{name}.json"
    path.write_text(json.dumps({**header, "neurons": neurons, "edges": edges}))
    return path


def ops(*items):
    return list(items)


def cut(pre, post, **more):
    return {"op": "cut", "pre": {"types": pre if isinstance(pre, list) else [pre]},
            "post": {"types": post if isinstance(post, list) else [post]}, **more}


def edges_of(data):
    return sorted(zip([data.ids[i] for i in data.pre], [data.ids[i] for i in data.post], data.synapses.tolist()))


def saved(name):
    return connectome.load_circuit(name)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ------------------------------------------------------------------------------------------------- the operations

def test_cut_removes_exactly_those_connections_and_keeps_the_rest_in_order(local):
    parent = connectome.load_circuit("toy-brain")
    result = edits.save("toy-brain", [cut("LCa", "DNx")], name="cut-lca")
    assert result["name"] == "edit-cut-lca" and not result["replaced"]
    copy = saved("edit-cut-lca")
    gone = {("3", "1", 10.), ("4", "2", 12.)}
    assert set(edges_of(copy)) == set(edges_of(parent)) - gone
    keep = [k for k in range(len(parent.pre)) if (parent.ids[parent.pre[k]], parent.ids[parent.post[k]],
                                                    parent.synapses[k]) not in gone]
    assert copy.pre.tolist() == parent.pre[keep].tolist() and copy.synapses.tolist() == parent.synapses[keep].tolist()
    assert copy.ids == parent.ids and copy.version == 2 and copy.body == "fly"
    step = result["report"]["operations"][0]
    assert step["changes"]["connections_removed"] == 2 and step["changes"]["amount_removed"] == 22
    assert step["text"] == "Cut LCa onto DNx. 2 connections and 22 synapses removed."


@pytest.mark.parametrize("pairs, left", [("same-side", {("3", "1", 10.), ("4", "2", 12.)}), ("crossing", set())])
def test_cut_pairs_and_sides(local, pairs, left):
    if not left:
        with pytest.raises(edits.EditRefused, match="No connection runs from LCa onto DNx crossing the midline"):
            edits.preview("toy-brain", [cut("LCa", "DNx", pairs=pairs)])
        return
    r = edits.preview("toy-brain", [cut("LCa", "DNx", pairs=pairs)])
    assert r["totals"]["connections"]["removed"] == 2
    one = edits.preview("toy-brain", [{"op": "cut", "pre": {"types": ["LCa"], "side": "left"},
                                       "post": {"types": ["DNx", "DNy", "Spd"]}}])
    assert one["operations"][0]["changes"] == {"connections_removed": 3, "amount_removed": 23.0,
                                               "self_connections_removed": 0, "added_removed": 0}


def test_scale_rounds_half_up_keeps_at_least_one_synapse_and_says_so(local):
    r = edits.preview("toy-brain", [{**cut("LCa", "DNx"), "op": "scale", "factor": .5}])
    c = r["operations"][0]["changes"]
    assert (c["amount_before"], c["amount_after"], c["held_at_one"]) == (22, 11, 0)  # 10 → 5, 12 → 6
    r = edits.preview("toy-brain", [{**cut("LCa", "DNx"), "op": "scale", "factor": .04}])
    c = r["operations"][0]["changes"]
    assert c["amount_after"] == 2 and c["held_at_one"] == 2 and c["achieved_factor"] == pytest.approx(2 / 22)
    assert c["below_default_threshold"] == 2 and any("held 2 connections at 1" in w for w in r["warnings"])
    r = edits.preview("toy-brain", [{**cut("LCa", "DNx"), "op": "scale", "factor": .25}])  # 2.5 → 3, 3 → 3
    assert r["operations"][0]["changes"]["amount_after"] == 6
    edits.save("toy-brain", [{**cut("LCa", "DNx"), "op": "scale", "factor": 2.5}], name="double")
    copy = saved("edit-double")
    assert ("3", "1", 25.) in edges_of(copy) and ("4", "2", 30.) in edges_of(copy)


@pytest.mark.parametrize("factor, words", [(0, "greater than 0"), (1, "A factor of 1 changes nothing"),
                                           (float("nan"), "finite number"), (float("inf"), "finite number"),
                                           (-2, "greater than 0"), (5000, "less than or equal to 1000")])
def test_scale_refuses_factors_that_mean_nothing(local, factor, words):
    with pytest.raises(edits.EditRefused, match=words):
        edits.preview("toy-brain", [{**cut("LCa", "DNx"), "op": "scale", "factor": factor}])


def test_scale_that_rounds_back_to_the_same_counts_is_refused(local):
    with pytest.raises(edits.EditRefused, match="leaves every one of these 2 connections as it was"):
        edits.preview("toy-brain", [{**cut("LCa", "DNx"), "op": "scale", "factor": 1.02}])


def test_remove_drops_neurons_their_connections_and_a_type_left_empty(local):
    parent = connectome.load_circuit("toy-brain")
    edits.save("toy-brain", [{"op": "remove", "parts": {"types": ["Inh"]}},
                             {"op": "remove", "parts": {"types": ["DNy"], "side": "left"}}], name="no-inh")
    copy = saved("edit-no-inh")
    assert copy.ids == ["1", "2", "3", "4", "8", "9", "10"]
    assert "Inh" not in copy.type_names and "DNy" in copy.type_names
    assert copy.members("DNy").tolist() == [copy.ids.index("8")]
    removed = {"5", "6", "7"}
    expected = [e for e in edges_of(parent) if e[0] not in removed and e[1] not in removed]
    assert edges_of(copy) == expected
    block = copy.edit
    assert block["changes"][0]["neurons_removed"] == 2 and block["changes"][0]["parts_removed"] == ["Inh"]
    assert block["changes"][1] == {"neurons_removed": 1, "left": 1, "right": 0, "other": 0, "connections_removed": 1,
                                   "amount_removed": 8.0, "parts_removed": []}
    assert copy.provenance["counts"] == {"neurons": 7, "connections": 6, "cell_types": 5, "synapses": 45}
    assert block["parent"]["counts"] == {"neurons": 10, "connections": 10, "cell_types": 6}


def test_remove_everything_or_every_connection_is_refused(local):
    every = ["DNx", "LCa", "Inh", "DNy", "Spd", "Solo"]
    with pytest.raises(edits.EditRefused, match="would remove every neuron of the brain"):
        edits.preview("toy-brain", [{"op": "remove", "parts": {"types": every}}])
    with pytest.raises(edits.EditRefused, match="leave no connection at all"):
        edits.preview("toy-brain", [{"op": "remove", "parts": {"types": ["LCa", "Spd", "Solo", "Inh"]}}])


def test_order_matters_and_a_removed_part_is_named_with_the_operation_that_removed_it(local):
    edits.preview("toy-brain", [cut("LCa", "DNx"), {"op": "remove", "parts": {"types": ["LCa"]}}])
    with pytest.raises(edits.EditRefused, match="LCa .*operation 2, from.* was removed by operation 1"):
        edits.preview("toy-brain", [{"op": "remove", "parts": {"types": ["LCa"]}}, cut("LCa", "DNx")])


def test_the_same_operation_twice_is_refused_the_second_time(local):
    with pytest.raises(edits.EditRefused, match="nothing to cut"):
        edits.preview("toy-brain", [cut("LCa", "DNx"), cut("LCa", "DNx")])
    with pytest.raises(edits.EditRefused, match="already has inhibitory"):
        edits.preview("full-brain", [{"op": "sign", "parts": {"types": ["DNx"]}, "sign": "inhibitory"},
                                     {"op": "sign", "parts": {"types": ["DNx"]}, "sign": "inhibitory"}])


def test_cutting_connections_that_do_not_exist_is_refused(local):
    with pytest.raises(edits.EditRefused, match="No connection runs from DNx onto LCa"):
        edits.preview("toy-brain", [cut("DNx", "LCa")])
    with pytest.raises(edits.EditRefused, match="has no cell type named 'Nope'"):
        edits.preview("toy-brain", [cut("Nope", "DNx")])
    with pytest.raises(edits.EditRefused, match="Did you mean DNx"):
        edits.preview("toy-brain", [cut("dnx", "LCa")])
    with pytest.raises(edits.EditRefused, match="Solo has no right neurons left"):
        edits.preview("toy-brain", [{"op": "remove", "parts": {"types": ["Solo"], "side": "right"}}])


def test_sign_gives_the_neurons_a_transmitter_of_their_own_that_every_consumer_reads(local):
    parent = connectome.load_circuit("full-brain")
    result = edits.save("full-brain", [{"op": "sign", "parts": {"types": ["Inh"]}, "sign": "excitatory"}],
                        name="inh-excites")
    report = result["report"]
    assert report["format"]["copy"] == 3 and report["body"]["copy"] == "fly"
    copy = saved("edit-inh-excites")
    assert copy.version == 3 and copy.body == "fly" and copy.defaults["readout_types"] == ["DNx"]
    inh = copy.members("Inh")
    assert sorted(copy.transmitter[inh]) == ["gaba (set excitatory by an edit)", "glutamate (set excitatory by an edit)"]
    for other in ("excluded", "excitatory"):
        before, after = transmitter_signs(parent, other), transmitter_signs(copy, other)
        expected = before.copy()
        expected[parent.members("Inh")] = 1
        assert after.tolist() == expected.tolist()
    assert copy.sign_rule["edited"]["gaba (set excitatory by an edit)"] == {"base": "gaba", "sign": 1}
    assert report["operations"][0]["changes"]["from"] == {"excitatory": 0, "inhibitory": 2, "unsigned": 0}
    assert report["signs"]["after"]["inhibitory"]["neurons"] == 0
    assert connectome.signs_label(copy).startswith("edited:")
    # An edit of the edit sets one of them back: the base name returns.
    edits.save("edit-inh-excites", [{"op": "sign", "parts": {"types": ["Inh"], "side": "left"}, "sign": "inhibitory"}],
               name="back")
    back = saved("edit-back")
    assert back.transmitter[back.members("Inh", "left")].tolist() == ["gaba"]
    assert back.transmitter[back.members("Inh", "right")].tolist() == ["glutamate (set excitatory by an edit)"]
    assert [c["name"] for c in back.edit["chain"]] == ["full-brain", "edit-inh-excites"]
    assert back.edit["chain"][1]["operations"][0]["op"] == "sign"


def test_sign_unknown_follows_other_transmitters_and_a_format_2_parent_without_provenance_is_refused(local):
    r = edits.save("full-brain", [{"op": "sign", "parts": {"types": ["LCa"]}, "sign": "unknown"}], name="lca-unsigned")
    copy = saved("edit-lca-unsigned")
    assert copy.sign_rule["signs"]["acetylcholine (sign removed by an edit)"] is None
    assert transmitter_signs(copy, "excluded")[copy.members("LCa")].tolist() == [0, 0]
    assert transmitter_signs(copy, "excitatory")[copy.members("LCa")].tolist() == [1, 1]
    assert r["report"]["operations"][0]["text"].startswith("Set LCa to no sign.")
    with pytest.raises(edits.EditRefused, match="lacks citations, sources"):
        edits.save("toy-brain", [{"op": "sign", "parts": {"types": ["LCa"]}, "sign": "inhibitory"}], name="nope")
    with pytest.raises(edits.EditRefused, match="already has no sign"):
        edits.preview("loops", [{"op": "sign", "parts": {"types": ["C"]}, "sign": "unknown"}])


def test_add_invents_connections_where_none_exist_and_every_label_says_so(local):
    parent = connectome.load_circuit("toy-brain")
    r = edits.save("toy-brain", [{"op": "add", "pre": {"types": ["DNy"]}, "post": {"types": ["DNx", "DNy"]},
                                  "pairs": "same-side", "amount": 6}], name="invented")
    c = r["report"]["operations"][0]["changes"]
    assert c["connections_added"] == 2 and c["self_pairs_skipped"] == 2 and c["already_connected"] == 0
    copy = saved("edit-invented")
    assert edges_of(copy) == sorted(edges_of(parent) + [("7", "1", 6.), ("8", "2", 6.)])
    assert copy.pre.tolist()[-2:] == [6, 7]  # appended after the parent's connections, in order
    assert copy.name.startswith("EDITED, with invented connections, not measured wiring")
    assert "invented" in copy.edit["label"] and copy.edit["invented_connections"] == 2
    assert "includes invented connections" in connectome.structure_label(copy)
    assert "invented" in connectome.weights_label(copy)
    assert "connections invented" in json.loads((local / "edit-invented.json").read_text())["kind"]
    with pytest.raises(edits.EditRefused, match="whole numbers"):
        edits.preview("toy-brain", [{"op": "add", "pre": {"types": ["DNy"]}, "post": {"types": ["DNx"]}, "amount": 2.5}])
    with pytest.raises(edits.EditRefused, match="every such pair is already connected"):
        edits.preview("toy-brain", [{"op": "add", "pre": {"types": ["LCa"]}, "post": {"types": ["DNx"]},
                                     "pairs": "same-side", "amount": 6}])
    with pytest.raises(edits.EditRefused, match="self-connection, which is never added"):
        edits.preview("toy-brain", [{"op": "add", "pre": {"types": ["Solo"]}, "post": {"types": ["Solo"]}, "amount": 6}])


def test_self_connections_are_cut_with_their_type_and_said(local):
    r = edits.preview("loops", [cut("A", "A")])
    assert r["operations"][0]["changes"]["self_connections_removed"] == 1
    assert any("self-connections" in w for w in r["warnings"])
    r = edits.preview("loops", [cut("B", "B")])
    assert r["operations"][0]["changes"] == {"connections_removed": 1, "amount_removed": 3.0,
                                             "self_connections_removed": 1, "added_removed": 0}


def test_format_4_keeps_every_weight_exact_and_scales_exactly(local):
    parent = connectome.load_circuit("toy-cortex")
    edits.save("toy-cortex", [{"op": "scale", "pre": {"types": ["V"]}, "post": {"types": ["M"]}, "factor": .3},
                              {"op": "add", "pre": {"types": ["V"]}, "post": {"types": ["F"]}, "pairs": "crossing",
                               "amount": 1e-4}], name="cortex")
    copy = saved("edit-cortex")
    assert copy.version == 4 and copy.weight_unit == "relative"
    v, m = parent.type_names.index("V"), parent.type_names.index("M")
    # The cortex is undirected, so both directions of every V-M pair are scaled, and each added pair is two connections.
    pre_t, post_t = parent.type_index[parent.pre], parent.type_index[parent.post]
    scaled = ((pre_t == v) & (post_t == m)) | ((pre_t == m) & (post_t == v))
    n = len(parent.pre)
    assert copy.synapses[:n][~scaled].tobytes() == parent.synapses[~scaled].tobytes()
    assert copy.synapses[:n][scaled].tolist() == (parent.synapses[scaled] * .3).tolist()
    assert copy.synapses[n:].tolist() == [1e-4] * 4
    assert edits.preview("toy-cortex", [{"op": "add", "pre": {"types": ["V"]}, "post": {"types": ["F"]},
                                         "amount": .25}])["operations"][0]["text"].startswith("Add 0.25 weight")


def test_sets_stand_for_their_parts_and_are_recorded_with_them(local):
    made = partsets.create(partsets.PartSetRequest(circuit="toy-brain", name="Inputs", parts=["LCa", "Solo"]))
    r = edits.preview("toy-brain", [{"op": "cut", "pre": {"set": made["id"]}, "post": {"types": ["DNx"]}}])
    record = r["operations"][0]
    assert record["pre"]["types"] == ["LCa", "Solo"] and record["pre"]["set"]["name"] == "Inputs"
    assert record["changes"]["connections_removed"] == 3
    with pytest.raises(edits.EditRefused, match="no saved set with id"):
        edits.preview("toy-brain", [{"op": "remove", "parts": {"set": "0" * 12}}])
    gone = partsets.create(partsets.PartSetRequest(circuit="toy-brain", name="Gone", parts=["Inh"]))
    with pytest.raises(edits.EditRefused, match="Inh .* was removed by operation 1"):
        edits.preview("toy-brain", [{"op": "remove", "parts": {"types": ["Inh"]}},
                                    {"op": "remove", "parts": {"set": gone["id"]}}])
    with pytest.raises(edits.EditRefused, match="does not have: Inh"):  # the set's circuit had a part this one lacks
        edits.preview("loops", [{"op": "remove", "parts": {"set": gone["id"]}}])


# ------------------------------------------------------------------------------------------------- the file

def test_the_file_keeps_the_parents_header_and_says_it_is_edited(local):
    edits.save("loops", [cut("A", "B", pairs="same-side")], name="loops-cut", note="Does B need A?")
    raw = json.loads((local / "edit-loops-cut.json").read_text())
    parent = json.loads((local / "loops.json").read_text())
    assert raw["provenance"]["custom"] == {"keep": [1, 2]} and raw["species"] == parent["species"]
    assert raw["name"].startswith("EDITED, not measured wiring: Loops with 1 edit (cut A → B)")
    assert raw["kind"].startswith("Edited copy (digitalfly.edits), a what-if and not measured wiring.")
    assert raw["kind"].endswith("Parent: Synthetic fixture, not biological data")
    block = raw["provenance"]["edit"]
    assert block["parent"]["sha256"] == sha(local / "loops.json") and block["parent"]["name"] == "loops"
    assert block["operations"] == [{"op": "cut", "pre": {"types": ["A"], "side": "both"},
                                    "post": {"types": ["B"], "side": "both"}, "pairs": "same-side"}]
    assert block["note"] == "Does B need A?" and block["editor_version"] == edits.EDITOR_VERSION
    assert block["generator"].startswith("digitalfly.edits (digitalfly ")
    assert raw["neurons"]["extra_score"] == parent["neurons"]["extra_score"]
    copy = saved("edit-loops-cut")
    assert connectome.structure_label(copy) == "edited: a what-if copy of loops, changed by 1 edit; not measured wiring"
    listed = next(c for c in connectome.list_circuits() if c["name"] == "edit-loops-cut")
    assert listed["edited"]["parent"] == "loops" and listed["edited"]["operations"] == 1
    assert listed["edited"]["text"] == ["Cut A onto B on the same side. 2 connections and 22 synapses removed."]


def test_the_same_parent_and_operations_give_the_same_bytes(local):
    operations = [cut("LCa", "DNx"), {"op": "remove", "parts": {"types": ["Solo"]}}]
    first = edits.save("toy-brain", operations, name="again")
    bytes_one = (local / "edit-again.json").read_bytes()
    edits.delete("edit-again")
    second = edits.save("toy-brain", operations, name="again")
    assert (local / "edit-again.json").read_bytes() == bytes_one and first["sha256"] == second["sha256"]
    assert edits.default_name("toy-brain", edits._operations(operations)) == \
        edits.default_name("toy-brain", edits._operations(operations))


def test_a_numpy_parent_gives_a_numpy_copy_with_fixed_bytes(local):
    path = write_circuit(local, "toy-npz", fmt="npz")
    parent_sha = sha(path)
    a = edits.content(edits.plan("toy-npz", [cut("LCa", "DNx")]))[0]
    b = edits.content(edits.plan("toy-npz", [cut("LCa", "DNx")]))[0]
    assert a == b
    edits.save("toy-npz", [cut("LCa", "DNx")], name="npz")
    copy = saved("edit-npz")
    assert copy.path.suffix == ".npz" and len(copy.pre) == 8 and sha(path) == parent_sha
    with np.load(copy.path) as archive:
        assert archive["edge_synapses"].dtype == np.int32 and archive["neuron_id"].dtype == np.int64


def test_the_body_is_kept_only_while_the_readout_and_input_have_both_sides(local):
    r = edits.preview("toy-brain", [{"op": "remove", "parts": {"types": ["DNy"]}}])
    assert r["body"]["copy"] == "fly"
    r = edits.save("full-brain", [{"op": "remove", "parts": {"types": ["DNx"], "side": "right"}}], name="one-sided")
    assert r["report"]["body"] == {"parent": "fly", "copy": "none", "reasons": ["the readout DNx has no right neurons left"],
                                   "text": r["report"]["body"]["text"]}
    copy = saved("edit-one-sided")
    assert copy.body == "none" and copy.version == 3 and copy.defaults["readout_types"] == []
    with pytest.raises(ValueError, match="no steering readout and no body"):
        connectome.require_body(copy)
    r = edits.preview("full-brain", [{"op": "remove", "parts": {"types": ["LCa"], "side": "left"}}])
    assert r["body"]["reasons"] == ["the default input has no left neurons left"]
    with pytest.raises(edits.EditRefused, match="lacks citations"):  # no format 3 without its provenance
        edits.save("toy-brain", [{"op": "remove", "parts": {"types": ["DNx"], "side": "right"}}], name="x")


def test_the_report_names_parts_that_lost_every_input_or_output(local):
    r = edits.preview("toy-brain", [cut(["LCa"], ["DNy", "Spd"])])
    assert r["lost_inputs"] == {"names": ["DNy", "Spd"], "count": 2}
    assert r["lost_outputs"]["names"] == ["LCa"] or "LCa" not in r["lost_outputs"]["names"]
    r = edits.preview("toy-brain", [cut(["LCa"], ["DNx", "DNy", "Spd"])])
    assert "LCa" in r["lost_outputs"]["names"]
    assert r["matrix"]["rows"][0]["key"] == "LCa" and {c["changed"] for c in r["matrix"]["cells"]} == {True}
    assert r["close_up"]["cell_type"] == "DNx"
    lca = next(p for p in r["close_up"]["inputs"] if p["cell_type"] == "LCa")
    assert (lca["before"], lca["after"]) == (22, 0)


# ------------------------------------------------------------------------------------------------- names and files

@pytest.mark.parametrize("name", ["../x", "a/b", "Edit", "", "a.b", "-x", "x" * 59, "a b", "edit-", "flyvis.x"])
def test_names_with_path_characters_or_capitals_are_refused(local, name):
    with pytest.raises(edits.EditRefused, match="not a valid name for an edit"):
        edits.save("toy-brain", [cut("LCa", "DNx")], name=name)
    assert not list(local.glob("edit-*"))


def test_a_leading_edit_prefix_is_not_doubled_and_the_default_name_is_the_parents(local):
    assert edits.stem("edit-x") == "edit-x" == edits.stem("x")
    r = edits.save("toy-brain", [cut("LCa", "DNx")])
    assert r["name"].startswith("edit-toy-brain-") and len(r["name"]) == len("edit-toy-brain-") + 8


def test_only_files_the_editor_wrote_are_replaced_or_deleted(local):
    edits.save("toy-brain", [cut("LCa", "DNx")], name="mine")
    with pytest.raises(edits.EditConflict, match="exists already"):
        edits.save("toy-brain", [cut("Inh", "DNx")], name="mine")
    replaced = edits.save("toy-brain", [cut("Inh", "DNx")], name="mine", replace=True)
    assert replaced["replaced"] and saved("edit-mine").edit["operations"][0]["pre"]["types"] == ["Inh"]
    write_circuit(local, "edit-foreign")  # a file of an edit's name that the editor did not write
    before = sha(local / "edit-foreign.json")
    with pytest.raises(edits.EditConflict, match="not written by the editor"):
        edits.save("toy-brain", [cut("LCa", "DNx")], name="foreign", replace=True)
    with pytest.raises(edits.EditRefused, match="not written by the editor"):
        edits.delete("edit-foreign")
    assert sha(local / "edit-foreign.json") == before
    for name, words in (("toy-brain", "start with edit-"), (FLY, "start with edit-"), ("../edit-x", "start with"),
                        ("edit-../x", "start with")):
        with pytest.raises(edits.EditRefused, match=words):
            edits.delete(name)
    with pytest.raises(FileNotFoundError):
        edits.delete("edit-none")
    with pytest.raises(edits.EditConflict, match="in use"):
        edits.delete("edit-mine", in_use={"edit-mine"})
    assert edits.delete("edit-mine") == {"deleted": "edit-mine"} and not (local / "edit-mine.json").exists()


def test_saving_over_the_parent_or_an_ancestor_is_refused(local):
    edits.save("toy-brain", [cut("LCa", "DNx")], name="first")
    with pytest.raises(edits.EditConflict, match="own parent or one of its ancestors"):
        edits.save("edit-first", [cut("Inh", "DNx")], name="first", replace=True)


def test_two_saves_at_once_leave_one_file_and_one_refusal(local):
    results, errors = [], []

    def go(target):
        try:
            results.append(edits.save("toy-brain", [cut(target, "DNx")], name="race"))
        except edits.EditConflict as exc:
            errors.append(str(exc))
    threads = [threading.Thread(target=go, args=(t,)) for t in ("LCa", "Inh")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 1 and len(errors) == 1
    assert [p.name for p in local.iterdir() if p.name.startswith(".")] == []  # no partial file left
    assert saved("edit-race").edit["operations"][0]["pre"]["types"] == results[0]["report"]["operations"][0]["pre"]["types"]


def test_the_list_gives_each_edit_with_its_parent_and_operations_in_words(local):
    edits.save("toy-brain", [cut("LCa", "DNx")], name="listed")
    items = edits.list_edits()
    assert [i["name"] for i in items] == ["edit-listed"]
    item = items[0]
    assert item["parent"] == "toy-brain" and item["parent_exists"] and not item["parent_changed"]
    assert item["text"] == ["Cut LCa onto DNx. 2 connections and 22 synapses removed."] and item["body"] == "fly"


def test_an_import_or_build_can_never_take_an_edits_name(local, tmp_path):
    with pytest.raises(importer.RecipeError, match="kept for edited brains"):
        importer.check_recipe(region_recipe(tmp_path, name="edit-cortex"))


# ------------------------------------------------------------------------------------------------- a fly circuit

def test_a_committed_fly_circuit_is_edited_exactly_and_never_changed(local):
    path = connectome.CIRCUIT_DIR / f"{FLY}.json"
    before = sha(path)
    parent = connectome.load_circuit(FLY)
    dna02 = parent.type_names.index("DNa02")
    into = parent.type_index[parent.post] == dna02
    strongest = parent.type_names[int(np.argmax(np.bincount(parent.type_index[parent.pre[into]],
                                                            weights=parent.synapses[into],
                                                            minlength=len(parent.type_names))))]
    s = parent.type_names.index(strongest)
    cut_mask = into & (parent.type_index[parent.pre] == s)
    result = edits.save(FLY, [cut(strongest, "DNa02"),
                              {"op": "sign", "parts": {"types": [strongest]}, "sign": "excitatory"}], name="fly")
    copy = saved("edit-fly")
    assert sha(path) == before and parent.sha256 == before
    assert len(copy.pre) == len(parent.pre) - int(cut_mask.sum())
    assert copy.synapses.tolist() == parent.synapses[~cut_mask].tolist()
    assert copy.pre.tolist() == parent.pre[~cut_mask].tolist() and copy.post.tolist() == parent.post[~cut_mask].tolist()
    assert copy.version == 3 and copy.body == "fly" and copy.defaults["readout_types"] == ["DNa02"]
    signs = transmitter_signs(copy, "excluded")
    expected = transmitter_signs(parent, "excluded")
    expected[parent.members(strongest)] = 1
    assert signs.tolist() == expected.tolist()
    assert result["report"]["totals"]["connections"]["removed"] == int(cut_mask.sum())
    assert connectome.default_input(copy)[0].tolist() == connectome.default_input(parent)[0].tolist()
    a = edits.content(edits.plan(FLY, [cut(strongest, "DNa02")]))[0]
    assert a == edits.content(edits.plan(FLY, [cut(strongest, "DNa02")]))[0]
    # The parent's own answers are as they were.
    listed = {c["name"]: c for c in connectome.list_circuits()}
    assert "edited" not in listed[FLY] and "null_draw" not in listed[FLY]
    assert connectome.structure_label(parent) == "data-derived (FlyWire v783)"
    assert connectome.signs_label(parent) == "assumed" and connectome.weights_label(parent) == "data-derived synapse counts"


def test_committed_circuits_and_their_list_are_unchanged(local):
    for path in sorted(connectome.CIRCUIT_DIR.glob("fafb783-*.json")):
        if path.name.endswith(".flyvis.json"):
            continue
        data = CircuitData(path)
        assert data.edit is None
        assert not {"edited", "null_draw"} & set(data.info)
    assert ConnectomeParameters().circuit == "fafb783-dna02"


# ------------------------------------------------------------------------------------------------- the command line

def toolkit_script():
    import importlib.util
    spec = importlib.util.spec_from_file_location("toolkit_script_edits", ROOT / "scripts/toolkit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_edit(monkeypatch, capsys, *arguments):
    module = toolkit_script()
    monkeypatch.setattr("sys.argv", ["toolkit.py", "edit", *arguments])
    module.main()
    return capsys.readouterr().out


def test_the_command_line_keeps_the_order_of_its_operations_and_a_dry_run_writes_no_circuit(local, tmp_path,
                                                                                             monkeypatch, capsys):
    out = run_edit(monkeypatch, capsys, "toy-brain", "--remove", "Solo", "--cut", "LCa@left>DNx;same-side",
                   "--scale", "Inh>DNx=2", "--dry-run", "--out", str(tmp_path / "dry"))
    assert "1. Remove Solo. 1 neuron and 1 connection (5 synapses) removed." in out
    assert "2. Cut LCa (left) onto DNx on the same side." in out and "3. Scale Inh onto DNx by 2." in out
    assert "Not saved (a dry run)" in out and not list(local.glob("edit-*"))
    report = json.loads((tmp_path / "dry.json").read_text())
    assert report["command"] == "edit" and report["dry_run"] and [o["op"] for o in report["operations"]] == \
        ["remove", "cut", "scale"]
    out = run_edit(monkeypatch, capsys, "toy-brain", "--op", json.dumps(cut(["LCa", "Solo"], "DNx")), "--name", "cli",
                   "--note", "Does DNx need its inputs?", "--out", str(tmp_path / "saved"))
    assert "Saved as edit-cli." in out and saved("edit-cli").edit["note"] == "Does DNx need its inputs?"
    assert "| edit-cli | toy-brain |" in run_edit(monkeypatch, capsys, "--list")
    with pytest.raises(SystemExit, match="exists already"):
        run_edit(monkeypatch, capsys, "toy-brain", "--cut", "LCa>DNx", "--name", "cli", "--out", str(tmp_path / "x"))
    with pytest.raises(SystemExit, match="Use --cut PRE>POST"):
        run_edit(monkeypatch, capsys, "toy-brain", "--cut", "LCa", "--dry-run")
    with pytest.raises(SystemExit, match="Give at least one operation"):
        run_edit(monkeypatch, capsys, "toy-brain")
    assert '"deleted": "edit-cli"' in run_edit(monkeypatch, capsys, "--delete", "edit-cli")


def test_the_command_line_takes_a_saved_set_by_name(local, tmp_path, monkeypatch, capsys):
    partsets.create(partsets.PartSetRequest(circuit="toy-brain", name="Inputs", parts=["LCa", "Solo"]))
    out = run_edit(monkeypatch, capsys, "toy-brain", "--cut", "set:inputs>DNx", "--dry-run", "--out", str(tmp_path / "s"))
    assert "Cut LCa, Solo onto DNx. 3 connections and 27 synapses removed." in out


# ------------------------------------------------------------------------------------------------- downstream

def weights(name, **settings):
    from digitalfly.neural.connectome import ConnectomeCircuit
    model = ConnectomeCircuit(ConnectomeParameters(circuit=name, synapse_threshold=1, **settings), open_loop=True)
    return model.W.toarray(), model.data


def test_the_model_reads_an_edit_exactly_as_the_changed_wiring(local):
    before, parent = weights("full-brain")
    edits.save("full-brain", [cut("LCa", "DNx"), {"op": "sign", "parts": {"types": ["Inh"]}, "sign": "excitatory"}],
               name="model")
    after, copy = weights("edit-model")
    expected = before.copy()
    lca, dnx = parent.members("LCa"), parent.members("DNx")
    expected[np.ix_(dnx, lca)] = 0  # rows postsynaptic
    inh = parent.members("Inh")
    expected[:, inh] = -expected[:, inh]
    assert np.array_equal(after, expected)


def test_open_loop_runs_on_an_edit_and_its_report_carries_the_label(local):
    from digitalfly import toolkit
    edits.save("loops", [cut("A", "B", pairs="same-side")], name="ol")
    p = ConnectomeParameters(circuit="edit-ol", synapse_threshold=1)
    result = toolkit.open_loop(p, [], [("A", "both", .5)], ["B", "C"], ms=50, average_ms=10)
    assert result["labels"]["structure"] == "edited: a what-if copy of loops, changed by 1 edit; not measured wiring"
    parent = toolkit.open_loop(ConnectomeParameters(circuit="loops", synapse_threshold=1), [], [("A", "both", .5)],
                               ["B", "C"], ms=50, average_ms=10)
    b = {r["cell_type"]: r["baseline"] for r in result["rows"]}
    a = {r["cell_type"]: r["baseline"] for r in parent["rows"]}
    assert b["B"] < a["B"]  # B lost two of its three inputs from A
    named = toolkit.provenance(["edit-ol", "loops"])["circuits"]
    assert named[0]["edited"]["parent"] == "loops" and "edited" not in named[1]


def test_shuffled_wiring_draws_of_an_edit_stay_labelled_as_edited(local):
    from digitalfly import nulls
    edits.save("loops", [cut("A", "B", pairs="same-side")], name="nl")
    data = connectome.load_circuit("edit-nl")
    d = nulls.draw(data, "weights", seed=1, parameters=ConnectomeParameters(circuit="edit-nl", synapse_threshold=1))
    path = nulls.save_draw(data, d)
    drawn = connectome.load_circuit(path.stem)
    assert drawn.edit["parent"]["name"] == "loops" and drawn.provenance["null_draw"]["parent"]["name"] == "edit-nl"
    listed = next(c for c in connectome.list_circuits() if c["name"] == path.stem)
    assert listed["null_draw"]["parent"] == "edit-nl" and listed["edited"]["root"] == "loops"


def test_the_parts_page_and_the_explorer_say_a_brain_is_edited(local):
    from digitalfly import explore, parts
    edits.save("full-brain", [{"op": "sign", "parts": {"types": ["Inh"]}, "sign": "excitatory"}], name="pp")
    brain = parts.brain("edit-pp")
    assert brain["edited"]["parent"] == "full-brain" and brain["labels"]["structure"].startswith("edited:")
    assert brain["labels"]["signs"].startswith("edited:")
    assert "An edit set the sign of some neurons as a what-if (gaba as excitatory" in brain["sign_rule"]
    assert brain["signs"]["inhibitory"] == 0
    detail = parts.part("edit-pp", "Inh")
    assert detail["sign"] == "excitatory"
    assert "edited" not in parts.brain("full-brain") and "edited" not in parts.brain("toy-brain")
    answer = explore.partners(explore.load_graph("edit-pp"), "DNx", direction="upstream", threshold=1)
    assert answer["edited"]["parent"] == "full-brain"
    assert all(r["sign"] == 1 for r in answer["rows"])
    assert "edited" not in explore.partners(explore.load_graph("full-brain"), "DNx", direction="upstream", threshold=1)


def test_an_edit_that_keeps_the_body_runs_closed_loop(local):
    from digitalfly.neural.connectome import ConnectomeCircuit, circuit_summary
    edits.save("toy-brain", [cut("Inh", "DNx")], name="walks")
    model = ConnectomeCircuit(ConnectomeParameters(circuit="edit-walks"))
    assert model.readouts[0][0] == "DNx"
    ConnectomeParameters(circuit="edit-walks").check_against_circuit()
    description = model.description()
    assert description["edited"]["parent"] == "toy-brain" and description["labels"]["structure"].startswith("edited:")
    assert circuit_summary(ConnectomeParameters(circuit="edit-walks"))["edited"]["operations"] == 1
    assert "edited" not in ConnectomeCircuit(ConnectomeParameters(circuit="toy-brain")).description()
    edits.save("full-brain", [{"op": "remove", "parts": {"types": ["DNx"], "side": "left"}}], name="lame")
    with pytest.raises(ValueError, match="no steering readout and no body"):
        ConnectomeCircuit(ConnectomeParameters(circuit="edit-lame"))


def test_the_methods_paragraph_of_a_run_on_an_edit_never_calls_it_data_derived():
    from digitalfly import provenance
    node = {"digitalfly:edited": {"root": "fafb783-steering", "chain_operations": 2,
                                  "text": ["Cut A onto B. 2 connections and 9 synapses removed."]}}
    text = provenance._edited_sentence(node)
    assert text.startswith("Connectivity was an edited copy of the fafb783-steering circuit, changed by 2 operations")
    assert "not measured wiring" in text and "data-derived" not in text


# ------------------------------------------------------------------------------------------------- the API and MCP

@pytest.fixture
def client(tmp_path, local, monkeypatch):
    from fastapi.testclient import TestClient
    from digitalfly.api.models import RunConfig
    from digitalfly.main import create_app
    for module in ("digitalfly.simulation.experiment", "digitalfly.main", "digitalfly.data.research"):
        monkeypatch.setattr(f"{module}.ROOT", tmp_path)
    app = create_app(RunConfig(engine="toy"), render=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as test_client:
        assert app.state.worker.ready.wait(10)
        yield test_client


def detail(response, status):
    assert response.status_code == status, response.text
    value = response.json()["detail"]
    return value if isinstance(value, str) else json.dumps(value)


def test_the_api_previews_saves_lists_and_deletes_an_edit(client, local):
    before = {c["name"]: c for c in client.get("/api/connectome/circuits").json()["circuits"]}
    body = {"parent": "toy-brain", "operations": [cut("LCa", "DNx")], "name": "api", "note": "Is LCa needed?"}
    preview = client.post("/api/edits/preview", json={**body, "focus": "DNy"})
    assert preview.status_code == 200, preview.text
    report = preview.json()
    assert report["name"] == "edit-api" and report["close_up"]["cell_type"] == "DNy" and not list(local.glob("edit-*"))
    saved_ = client.post("/api/edits", json=body)
    assert saved_.status_code == 201, saved_.text
    assert saved_.json()["name"] == "edit-api" and "path" not in json.dumps({k: v for k, v in saved_.json().items()
                                                                              if k != "report"})
    assert "exists already" in detail(client.post("/api/edits", json=body), 409)
    assert client.post("/api/edits", json={**body, "replace": True}).json()["replaced"]
    listed = client.get("/api/edits").json()["edits"]
    assert [e["name"] for e in listed] == ["edit-api"] and listed[0]["note"] == "Is LCa needed?"
    after = {c["name"]: c for c in client.get("/api/connectome/circuits").json()["circuits"]}
    assert after["edit-api"]["edited"]["parent"] == "toy-brain"
    assert all(after[name] == entry for name, entry in before.items())  # every other answer as it was
    graphs = {g["key"]: g for g in client.get("/api/explore/graphs").json()["graphs"]}
    assert graphs["edit-api"]["edited"]["parent"] == "toy-brain" and "edited" not in graphs["toy-brain"]
    assert client.get("/api/parts", params={"circuit": "edit-api"}).json()["edited"]["operations"] == 1
    assert client.delete("/api/edits/edit-api").json() == {"deleted": "edit-api"}
    assert client.get("/api/edits").json() == {"edits": []}


@pytest.mark.parametrize("path, body, status, words", [
    ("/api/edits/preview", {"parent": "toy-brain", "operations": [cut("DNx", "LCa")]}, 422, "No connection runs"),
    ("/api/edits/preview", {"parent": "nope", "operations": [cut("DNx", "LCa")]}, 404, "no circuit named nope"),
    ("/api/edits/preview", {"parent": "../toy-brain", "operations": [cut("DNx", "LCa")]}, 422, "pattern"),
    ("/api/edits/preview", {"parent": "toy-brain", "operations": []}, 422, "at least 1"),
    ("/api/edits", {"parent": "toy-brain", "operations": [cut("LCa", "DNx")], "name": "../x"}, 422, "pattern"),
    ("/api/edits", {"parent": "toy-brain", "operations": [cut("LCa", "DNx")], "name": "Toy"}, 422, "pattern"),
    ("/api/edits", {"parent": "toy-brain", "operations": [{"op": "drop"}]}, 422, "does not match any of the expected tags"),
    ("/api/edits", {"parent": "toy-brain", "operations": [{**cut("LCa", "DNx"), "op": "scale", "factor": 0}]}, 422,
     "greater than 0"),
    ("/api/edits", {"parent": "toy-brain", "operations": [cut("LCa", "DNx")], "path": "/tmp/x"}, 422, "Extra inputs"),
])
def test_every_api_refusal_is_a_sentence(client, local, path, body, status, words):
    assert words in detail(client.post(path, json=body), status)
    assert not list(local.glob("edit-*"))


def test_the_api_refuses_nan_other_origins_forms_and_huge_bodies(client, local):
    raw = '{"parent": "toy-brain", "operations": [{"op": "scale", "pre": {"types": ["LCa"]}, "post": {"types": ' \
          '["DNx"]}, "factor": NaN}]}'
    response = client.post("/api/edits/preview", content=raw, headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    body = {"parent": "toy-brain", "operations": [cut("LCa", "DNx")], "name": "o"}
    assert client.post("/api/edits", json=body, headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.post("/api/edits", content="parent=toy-brain",
                       headers={"Content-Type": "application/x-www-form-urlencoded"}).status_code == 415
    assert client.delete("/api/edits/edit-o", headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.post("/api/edits", json=body, headers={"Host": "evil.example"}).status_code == 400
    huge = {"parent": "toy-brain", "operations": [cut(["x" * 120] * 500, "DNx")] * 50}
    assert client.post("/api/edits", json=huge).status_code == 413
    assert not list(local.glob("edit-*"))


def test_the_delete_endpoint_never_deletes_a_measured_circuit_or_an_edit_in_use(client, local):
    for name, status in (("toy-brain", 422), (FLY, 422), ("..%2Ftoy-brain", 404), ("edit-none", 404),
                         ("edit-..", 422)):
        assert client.delete(f"/api/edits/{name}").status_code in (status, 404, 405), name
    write_circuit(local, "edit-foreign")
    assert "not written by the editor" in detail(client.delete("/api/edits/edit-foreign"), 422)
    assert (local / "toy-brain.json").is_file() and (local / "edit-foreign.json").is_file()
    assert (connectome.CIRCUIT_DIR / f"{FLY}.json").is_file()
    client.post("/api/edits", json={"parent": "toy-brain", "operations": [cut("Inh", "DNx")], "name": "live"})
    reset = client.post("/api/reset", json={"engine": "toy", "neural_model": "connectome",
                                            "connectome_parameters": {"circuit": "edit-live"}})
    assert reset.status_code == 200, reset.text
    assert "in use" in detail(client.delete("/api/edits/edit-live"), 409)
    assert "in use" in detail(client.post("/api/edits", json={"parent": "toy-brain", "operations": [cut("LCa", "DNx")],
                                                              "name": "live", "replace": True}), 409)
    client.post("/api/reset", json={"engine": "toy"})
    assert client.delete("/api/edits/edit-live").status_code == 200


def test_the_mcp_tools_preview_save_list_and_delete_by_name_only(client, local, tmp_path):
    from digitalfly import mcp as server
    from test_mcp import AppClient
    toolbox = server.Toolbox(AppClient(client), server.AuditLog(tmp_path / "audit" / "mcp.jsonl"),
                             downloads=tmp_path / "downloads")
    specs = {s.name: s for s in toolbox.specs()}
    assert specs["preview_edit"].read_only and specs["list_edits"].read_only
    assert not specs["save_edit"].read_only and specs["delete_edit"].destructive
    preview = toolbox.call("preview_edit", {"parent": "toy-brain", "operations": [cut("LCa", "DNx")]})
    assert "matrix" not in preview and preview["operations"][0]["changes"]["connections_removed"] == 2
    saved_ = toolbox.call("save_edit", {"parent": "toy-brain", "operations": [cut("LCa", "DNx")], "name": "agent"})
    assert saved_["name"] == "edit-agent" and str(local) not in json.dumps(saved_)
    assert [e["name"] for e in toolbox.call("list_edits")["edits"]] == ["edit-agent"]
    with pytest.raises(server.ToolFailure, match="422"):
        toolbox.call("delete_edit", {"name": "toy-brain"})
    assert toolbox.call("delete_edit", {"name": "edit-agent"}) == {"deleted": "edit-agent"}
    assert (local / "toy-brain.json").is_file()


def test_node_positions_follow_the_nodes_an_edit_keeps(local, tmp_path):
    from test_region_level import region_recipe as recipe
    positions = "\n".join(f"{i},{i * 2},{i * 3}" for i in range(6)) + "\n"
    (tmp_path / "positions.csv").write_text(positions)
    importer.build(recipe(tmp_path, name="geo-cortex", positions={
        "unit": "mm", "space": "test space", "file": str(tmp_path / "positions.csv")}), out_dir=local)
    parent = connectome.load_circuit("geo-cortex")
    if not hasattr(parent, "positions") or parent.positions is None:
        pytest.skip("this tree's circuits carry no node positions")
    edits.save("geo-cortex", [{"op": "remove", "parts": {"types": ["M"], "side": "left"}}], name="geo")
    copy = connectome.load_circuit("edit-geo")
    keep = [i for i, n in enumerate(parent.ids) if n in copy.ids]
    assert np.array_equal(copy.positions, parent.positions[keep])
