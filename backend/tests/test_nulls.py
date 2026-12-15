"""Shuffled-wiring comparisons (digitalfly.nulls): each null family keeps exactly what it claims, draws reproduce,
the preservation report catches broken draws, draws are loadable circuit files, and the harness is deterministic."""
from collections import Counter
import hashlib
import json
import subprocess
import sys
from pathlib import Path
import numpy as np
import pytest
from digitalfly import nulls, toolkit
from digitalfly.api.models import ConnectomeParameters
from digitalfly.neural import connectome
from digitalfly.neural.connectome import CircuitData, ConnectomeCircuit, load_circuit, transmitter_signs

ROOT = Path(__file__).resolve().parents[2]
TRANSMITTERS = ["acetylcholine", "gaba", "glutamate", "dopamine"]


def synthetic(folder: Path, name="synth-nulls", fmt="json", seed=7, neurons=96, edges=900) -> Path:
    """A random simple circuit: 12 cell types of 8 (4 left, 4 right), two of them visual projection (the input),
    one descending readout type DNx; mixed transmitters, so every sign class occurs."""
    rng = np.random.default_rng(seed)
    types = [f"T{k}" for k in range(11)] + ["DNx"]
    cell_type = np.repeat(np.arange(12), 8)[:neurons]
    side = np.tile([0, 0, 0, 0, 1, 1, 1, 1], 12)[:neurons]
    super_names = ["central", "descending", "visual_projection"]
    super_class = np.where(cell_type < 2, 2, np.where(cell_type == 11, 1, 0))
    transmitter = np.where(cell_type == 11, 0, rng.integers(0, 4, neurons))
    pairs = set()
    while len(pairs) < edges:
        a, b = (int(x) for x in rng.integers(0, neurons, 2))
        if a != b:
            pairs.add((a, b))
    pairs = sorted(pairs)
    header = {"format": "digitalfly-circuit", "version": 2, "name": f"Synthetic {name}", "kind": "Synthetic fixture",
              "future_field": {"kept": True},
              "provenance": {"dataset": "synthetic", "release": "test", "specimen": "none", "sex": "unknown",
                             "coverage": "test", "license": "test",
                             "seeds": [{"seed": "DNx", "cell_types": ["DNx"], "left": [], "right": [], "other": []}],
                             "build": {"synapse_threshold": 5}, "counts": {"neurons": neurons, "connections": edges}},
              "defaults": {"readout_types": ["DNx"], "input": "visual_projection"},
              "lookups": {"cell_type": types, "super_class": super_names, "cell_class": [""], "side": ["left", "right"],
                          "transmitter": TRANSMITTERS}}
    columns = {"id": [str(1000 + k) for k in range(neurons)], "cell_type": cell_type.tolist(),
               "super_class": super_class.tolist(), "cell_class": [0] * neurons, "transmitter": transmitter.tolist(),
               "side": side.tolist(), "hop": [1] * neurons}
    synapses = rng.integers(5, 40, len(pairs)).tolist()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.{fmt}"
    if fmt == "json":
        path.write_text(json.dumps({**header, "neurons": columns,
                                    "edges": {"pre": [p for p, _ in pairs], "post": [q for _, q in pairs], "synapses": synapses}}))
    else:
        np.savez_compressed(path, header=np.array(json.dumps(header)),
                            neuron_id=np.array([int(i) for i in columns.pop("id")], dtype=np.int64),
                            **{f"neuron_{k}": np.array(v, dtype=np.int32) for k, v in columns.items()},
                            edge_pre=np.array([p for p, _ in pairs], dtype=np.int32),
                            edge_post=np.array([q for _, q in pairs], dtype=np.int32),
                            edge_synapses=np.array(synapses, dtype=np.int32))
    return path


@pytest.fixture
def synth(tmp_path, monkeypatch):
    monkeypatch.setattr("digitalfly.neural.connectome.LOCAL_DIR", tmp_path / "local")
    path = synthetic(tmp_path / "local")
    return CircuitData(path), ConnectomeParameters(circuit="synth-nulls")


def counter(*columns):
    return Counter(zip(*(np.asarray(c).tolist() for c in columns)))


def assert_keeps(data: CircuitData, d: nulls.Draw, p: ConnectomeParameters):
    """Independent checks (plain NumPy and Counters, not the report's code) of what each family claims."""
    n = len(data.ids)
    pre, post, syn = d.pre, d.post, d.synapses
    base, sign = d.family.removesuffix("-sign"), d.family.endswith("-sign")
    assert len(pre) == len(post) == len(syn) == len(data.pre)
    assert sorted(syn.tolist()) == sorted(data.synapses.tolist())  # every family keeps the synapse-count multiset
    s = transmitter_signs(data, p.other_transmitters)
    simple = d.settings.get("multi_edges", "repair") == "repair" or base in ("weights", "erdos-renyi")
    if simple:
        assert not (pre == post).any() and len(set(zip(pre.tolist(), post.tolist()))) == len(pre)
    if base == "weights":
        assert np.array_equal(pre, data.pre) and np.array_equal(post, data.post)
        if sign:
            assert counter(s[pre], syn) == counter(s[data.pre], data.synapses)
        return
    if base == "erdos-renyi":
        if sign:
            assert Counter(s[pre].tolist()) == Counter(s[data.pre].tolist())
            assert counter(s[pre], syn) == counter(s[data.pre], data.synapses)
        return
    assert np.array_equal(pre, data.pre)  # each connection keeps its presynaptic neuron and synapse count
    assert np.array_equal(syn, data.synapses)
    assert np.array_equal(np.bincount(post, minlength=n), np.bincount(data.post, minlength=n))
    assert np.array_equal(np.bincount(pre, weights=syn, minlength=n), np.bincount(data.pre, weights=data.synapses, minlength=n))
    if sign:
        assert counter(post, s[pre]) == counter(data.post, s[data.pre])
    if base == "strength":  # every neuron keeps the multiset of its input synapse counts, so its in-strength
        assert counter(post, syn) == counter(data.post, data.synapses)
        assert np.array_equal(np.bincount(post, weights=syn, minlength=n), np.bincount(data.post, weights=data.synapses, minlength=n))
    if base == "side":
        assert counter(data.side[pre], data.side[post]) == counter(data.side[data.pre], data.side[data.post])
    if base == "super-class":
        assert counter(data.super_class[pre], data.super_class[post]) == \
            counter(data.super_class[data.pre], data.super_class[data.post])
    if base == "cell-type":
        t = data.type_index
        assert counter(t[pre], t[post]) == counter(t[data.pre], t[data.post])
        assert counter(t[pre], t[post], syn) == counter(t[data.pre], t[data.post], data.synapses)
    if base == "boundary":
        left, right, readouts = nulls.populations(data, p)
        inputs = set(np.concatenate([left, right]).tolist())
        outputs = set(np.concatenate([data.type_members[t] for t, _, _ in readouts]).tolist())

        def fixed(a, b, w):
            return sorted((x, y, z) for x, y, z in zip(a.tolist(), b.tolist(), w.tolist()) if x in inputs or y in outputs)
        assert fixed(pre, post, syn) == fixed(data.pre, data.post, data.synapses)


@pytest.mark.parametrize("family", nulls.FAMILIES)
def test_every_family_keeps_exactly_what_it_claims_on_a_synthetic_circuit(synth, family):
    data, p = synth
    for seed in range(4):
        d = nulls.draw(data, family, seed, p)
        assert_keeps(data, d, p)
        report = nulls.preservation(data, d, p)
        assert report["ok"] and report["violations"] == [], report["violations"]
        assert set(report["claims"]) == {k for k, c in report["checks"].items() if c["claimed"]}
        assert all(report["checks"][k]["preserved"] for k in report["claims"])
        if family.startswith(("degree", "erdos-renyi")):
            assert report["pairs_retained"] < .5  # really rewired


def test_multi_edges_keep_is_plain_stub_permutation(synth):
    data, p = synth
    d = nulls.draw(data, "degree", 0, p, multi_edges="keep")
    assert "simple" not in nulls.claims("degree", multi_edges="keep") and "simple" in nulls.claims("degree")
    assert_keeps(data, d, p)
    assert nulls.preservation(data, d, p)["ok"] and d.repair == {"policy": "keep"}
    # The same seed with repair differs only by the swaps that removed self-loops and repeats.
    repaired = nulls.draw(data, "degree", 0, p)
    assert repaired.settings != d.settings and repaired.wiring_sha256 != d.wiring_sha256


@pytest.mark.parametrize("family", nulls.FAMILIES)
def test_every_family_keeps_what_it_claims_on_a_committed_circuit(family):
    p = ConnectomeParameters(circuit="fafb783-dna02-balanced")
    data = load_circuit(p.circuit)
    d = nulls.draw(data, family, 11, p)
    assert_keeps(data, d, p)
    report = nulls.preservation(data, d, p)
    assert report["ok"], report["violations"]
    assert report["checks"]["connections"]["real"] == report["checks"]["connections"]["draw"] == 78510


@pytest.mark.parametrize("family", nulls.FAMILIES)
def test_measured_self_connections_stay_in_place(tmp_path, monkeypatch, family):
    """A circuit with self-connections of its own (an imported one, such as the larva): under "repair" and in the
    Erdős–Rényi families each stays where it is, no new one appears, and the report's `simple` check holds. It keeps
    its synapse count too, except in the weights families, which permute counts over every connection. Under "keep"
    they move like any other connection."""
    monkeypatch.setattr("digitalfly.neural.connectome.LOCAL_DIR", tmp_path / "local")
    path = synthetic(tmp_path / "local", name="synth-loops")
    raw = json.loads(path.read_text())
    loops = {3: 9, 40: 6, 41: 12, 90: 30}  # neuron → synapses, across cell types, sides and sign classes
    for neuron, count in loops.items():
        raw["edges"]["pre"].append(neuron), raw["edges"]["post"].append(neuron), raw["edges"]["synapses"].append(count)
    path.write_text(json.dumps(raw))
    data, p = CircuitData(path), ConnectomeParameters(circuit="synth-loops")
    assert int((data.pre == data.post).sum()) == len(loops)
    for seed in range(3):
        d = nulls.draw(data, family, seed, p)
        own = d.pre == d.post
        assert sorted(d.pre[own].tolist()) == sorted(loops)  # the same neurons, and no new self-connection
        if not family.startswith("weights"):  # the weights families permute synapse counts over every connection
            assert dict(zip(d.pre[own].tolist(), d.synapses[own].tolist())) == loops
        assert len(set(zip(d.pre.tolist(), d.post.tolist()))) == len(d.pre)
        report = nulls.preservation(data, d, p)
        assert report["ok"], report["violations"]
        assert report["checks"]["simple"]["draw"] == {"self_loops": len(loops), "repeated_pairs": 0}
    if not family.startswith(("weights", "erdos-renyi")):  # these two keep them under either policy
        kept = [nulls.draw(data, family, seed, p, "keep") for seed in range(20)]
        assert any(set(d.pre[d.pre == d.post].tolist()) != set(loops) for d in kept)
        assert all(nulls.preservation(data, d, p)["ok"] for d in kept[:3])  # "keep" claims no simple graph


def test_restored_strength_groups_cannot_leave_repeated_pairs():
    # Strength groups are keyed by synapse count, so a group restored to its measured wiring can repeat a pair that
    # another group moved into place; the repair then holds it and moves the other (this draw once kept a repeat).
    p = ConnectomeParameters()
    data = load_circuit(p.circuit)
    d = nulls.draw(data, "strength-sign", 2, p)
    assert d.repair["groups_restored"] >= 1 and d.repair["passes"] == 2
    assert nulls.preservation(data, d, p)["ok"]
    assert len(set(zip(d.pre.tolist(), d.post.tolist()))) == len(d.pre) and not (d.pre == d.post).any()


def test_draws_reproduce_and_differ_by_seed_family_and_circuit(synth, tmp_path):
    data, p = synth
    for family in ("degree", "cell-type-sign", "erdos-renyi", "weights"):
        a, b = nulls.draw(data, family, 3, p), nulls.draw(data, family, 3, p)
        assert a.wiring_sha256 == b.wiring_sha256 and np.array_equal(a.post, b.post) and np.array_equal(a.synapses, b.synapses)
        assert nulls.draw(data, family, 4, p).wiring_sha256 != a.wiring_sha256
    assert nulls.draw(data, "degree", 3, p).wiring_sha256 != nulls.draw(data, "side", 3, p).wiring_sha256
    other = CircuitData(synthetic(tmp_path / "other", seed=8))
    assert other.sha256 != data.sha256
    assert nulls.draw(other, "degree", 3, p).wiring_sha256 != nulls.draw(data, "degree", 3, p).wiring_sha256
    # The sign rule is part of a -sign draw's settings, and not of the others'.
    excitatory = p.model_copy(update={"other_transmitters": "excitatory"})
    assert nulls.draw(data, "degree-sign", 3, p).settings != nulls.draw(data, "degree-sign", 3, excitatory).settings
    assert nulls.draw(data, "degree", 3, p).wiring_sha256 == nulls.draw(data, "degree", 3, excitatory).wiring_sha256
    # The content hash is of the connections as a set, so their order does not matter.
    d = nulls.draw(data, "degree", 3, p)
    order = np.random.default_rng(0).permutation(len(d.pre))
    assert nulls.wiring_hash(d.pre[order], d.post[order], d.synapses[order]) == d.wiring_sha256


def test_the_preservation_report_catches_a_broken_draw(synth):
    data, p = synth
    d = nulls.draw(data, "cell-type", 0, p)
    # Move one connection onto a neuron of another cell type that it does not reach yet.
    k = 0
    target = next(int(x) for x in np.flatnonzero(data.type_index != data.type_index[d.post[k]])
                  if x != d.pre[k] and (d.pre[k], x) not in set(zip(d.pre.tolist(), d.post.tolist())))
    broken = nulls.Draw(**{**d.__dict__, "post": d.post.copy()})
    broken.post[k] = target
    report = nulls.preservation(data, broken, p)
    assert not report["ok"] and {"in_degree", "type_blocks", "type_block_synapses"} <= set(report["violations"])
    assert "out_degree" not in report["violations"]
    # A repeated pair breaks the simple-graph claim of a repaired degree draw.
    d = nulls.draw(data, "degree", 0, p)
    repeated = nulls.Draw(**{**d.__dict__, "pre": d.pre.copy(), "post": d.post.copy()})
    repeated.pre[1], repeated.post[1] = repeated.pre[0], repeated.post[0]
    assert "simple" in nulls.preservation(data, repeated, p)["violations"]
    # Changed synapse counts on fixed topology break the weight-shuffle claims too.
    w = nulls.draw(data, "weights", 0, p)
    heavier = nulls.Draw(**{**w.__dict__, "synapses": w.synapses + 1})
    assert "weights" in nulls.preservation(data, heavier, p)["violations"]
    with pytest.raises(ValueError, match="another version"):
        nulls.preservation(data, nulls.Draw(**{**d.__dict__, "parent_sha256": "0" * 64}), p)


@pytest.mark.parametrize("fmt", ["json", "npz"])
def test_a_draw_is_a_circuit_file_that_loads_and_runs(tmp_path, monkeypatch, fmt):
    monkeypatch.setattr("digitalfly.neural.connectome.LOCAL_DIR", tmp_path / "local")
    parent_path = synthetic(tmp_path / "local", fmt=fmt)
    before = parent_path.read_bytes()
    data, p = CircuitData(parent_path), ConnectomeParameters(circuit="synth-nulls")
    d = nulls.draw(data, "side-sign", 2, p)
    path = nulls.write_draw(data, d, tmp_path / "draws")
    assert parent_path.read_bytes() == before and path.suffix == f".{fmt}" and path.stem == d.name
    assert d.name.startswith("null-synth-nulls-side-sign-s2-") and connectome.NAME_PATTERN.fullmatch(d.name)
    loaded = CircuitData(path)
    assert loaded.sha256 != data.sha256 and loaded.key == d.name and loaded.name.startswith("NULL DRAW")
    assert nulls.wiring_hash(loaded.pre, loaded.post, loaded.synapses) == d.wiring_sha256
    assert loaded.ids == data.ids and np.array_equal(loaded.type_index, data.type_index)
    assert np.array_equal(loaded.side, data.side) and np.array_equal(loaded.transmitter, data.transmitter)
    block = loaded.provenance["null_draw"]
    assert block["parent"]["sha256"] == data.sha256 and block["family"] == "side-sign" and block["seed"] == 2
    assert block["settings"] == d.settings and block["wiring_sha256"] == d.wiring_sha256
    # Every header field other than the title, the kind and the added provenance block is the parent's, unknown ones too.
    def header(where):
        if where.suffix == ".npz":
            with np.load(where) as archive:
                return json.loads(str(archive["header"]))
        return {k: v for k, v in json.loads(where.read_text()).items() if k not in ("neurons", "edges")}
    mine, parent = header(path), header(parent_path)
    mine["provenance"] = {k: v for k, v in mine["provenance"].items() if k != "null_draw"}
    assert {k: v for k, v in mine.items() if k not in ("name", "kind")} == \
        {k: v for k, v in parent.items() if k not in ("name", "kind")}
    assert mine["future_field"] == {"kept": True} and "not data-derived" in mine["kind"]
    model = ConnectomeCircuit(p, path=path)
    assert model.data.key == d.name and model.counts["connections_total"] == len(data.pre)
    held = toolkit.hold(p, .3, .7, ms=50, path=path)
    assert np.isfinite(held["turn"])
    with pytest.raises(FileExistsError):
        nulls.write_draw(data, d, tmp_path / "draws")
    with pytest.raises(ValueError, match="null-"):
        nulls.write_draw(data, d, tmp_path / "draws", name="synth-nulls")


def test_saving_a_draw_never_takes_the_measured_circuits_name(synth, tmp_path):
    data, p = synth
    d = nulls.draw(data, "boundary", 0, p)
    saved = nulls.save_draw(data, d)
    assert saved.parent == tmp_path / "local" and saved.stem == d.name != data.key
    assert load_circuit(d.name).provenance["null_draw"]["parent"]["name"] == "synth-nulls"
    assert load_circuit("synth-nulls").sha256 == data.sha256  # the measured circuit still loads by its own name
    with pytest.raises(FileExistsError):
        nulls.save_draw(data, d)
    saved.unlink()


def test_the_real_circuits_numbers_are_unchanged():
    p = ConnectomeParameters()
    path = connectome.circuit_path(p.circuit)
    assert toolkit.hold(p, .5, .5) == toolkit.hold(p, .5, .5, path=path)
    scores = nulls.builtin_scores(p)
    assert scores == nulls.builtin_scores(p, path)
    # The DNa02 circuit's published bias-test values (docs/RESEARCH.md, "What the circuits compute").
    assert scores["equal_input_turn"] == pytest.approx(-.179, abs=5e-4)
    assert scores["turn_target_right"] == pytest.approx(-.025, abs=5e-4)
    assert scores["turn_target_left"] == pytest.approx(-.240, abs=5e-4)
    assert scores["mirror_asymmetry"] == pytest.approx(1.07, abs=5e-3)
    assert scores["toward_right"] == 0 and scores["toward_left"] == 1 and scores["toward_both"] == 0
    assert scores["DNa02_right_minus_left_equal"] == pytest.approx(scores["equal_input_turn"], abs=2e-6)


def test_the_harness_gives_the_same_numbers_with_one_and_two_workers():
    p = ConnectomeParameters()
    one = nulls.run(p, ["degree", "weights-sign"], draws=2, workers=1)
    two = nulls.run(p, ["degree", "weights-sign"], draws=2, workers=2)
    assert [r["error"] for r in one] == [None] * 5
    assert json.dumps(one, sort_keys=True, default=str) == json.dumps(two, sort_keys=True, default=str)
    assert one[0]["family"] == "real" and one[0]["scores"] == nulls.builtin_scores(p)
    assert [r["seed"] for r in one[1:]] == [0, 1, 0, 1] and all(r["ok"] for r in one[1:])
    assert {r["mode"] for r in one[1:]} == {"fixed"}
    comparison = nulls.compare(two)
    degree = comparison["families"][0]
    assert degree["family"] == "degree" and degree["draws"] == 2 and degree["scores"]["equal_input_turn"]["n"] == 2


def test_both_modes_of_one_draw_never_share_a_temporary_file():
    """The fixed and re-tuned tasks of one draw each write and delete their own file. With two workers they run at the
    same time, and neither may remove the file the other is reading: no error rows, and the same rows as one worker."""
    p = ConnectomeParameters()  # a committed circuit: worker processes load it by name
    kwargs = dict(family_names=["degree"], draws=3, modes=("fixed", "retuned"))

    def numbers(rows):
        return [{k: v for k, v in r.items() if k.startswith("score.") or k == "tuned_global_gain"} for r in rows]
    one = nulls.run(p, workers=1, **kwargs)
    assert [r["error"] for r in one] == [None] * 7
    for _ in range(2):
        two = nulls.run(p, workers=2, **kwargs)
        assert [r["error"] for r in two] == [None] * 7 and numbers(two) == numbers(one)


def test_saving_draws_in_both_modes_reuses_the_saved_file(synth):
    """--save with both modes: the re-tuned task finds the draw its fixed twin saved and uses it, and a rerun does too.
    A file of that name that holds some other wiring is still refused."""
    data, p = synth
    p = p.model_copy(update={"synapse_threshold": 5, "global_gain": .003})
    for _ in range(2):  # the second pass is a rerun onto the saved files
        rows = nulls.run(p, ["degree"], draws=2, modes=("fixed", "retuned"), save=True)
        assert [r["error"] for r in rows] == [None] * 5
        assert rows[1]["saved"] == rows[3]["saved"] and rows[2]["saved"] == rows[4]["saved"]
    saved = Path(rows[1]["saved"])
    assert saved.parent == connectome.LOCAL_DIR and saved.name.startswith("null-synth-nulls-degree-s0-")
    same = nulls.draw(data, "degree", 0, p)
    assert nulls.save_draw(data, same, exist_ok=True) == saved
    with pytest.raises(FileExistsError):
        nulls.save_draw(data, same)  # without exist_ok a saved draw is never reused
    held = json.loads(saved.read_text())
    held["provenance"]["null_draw"]["wiring_sha256"] = "0" * 64  # the file now claims another wiring
    saved.write_text(json.dumps(held))
    with pytest.raises(FileExistsError):
        nulls.save_draw(data, same, exist_ok=True)


def test_boundary_is_refused_for_a_circuit_without_a_boundary(tmp_path, monkeypatch):
    """No input population and no readout population: boundary would be the degree null under another name."""
    monkeypatch.setattr("digitalfly.neural.connectome.LOCAL_DIR", tmp_path / "local")
    path = synthetic(tmp_path / "local", name="synth-open")
    raw = json.loads(path.read_text())
    raw["defaults"] = {"readout_types": [], "input": "visual_projection"}
    raw["lookups"]["super_class"] = ["central", "descending", "other"]  # so the default input is empty
    path.write_text(json.dumps(raw))
    data, p = CircuitData(path), ConnectomeParameters(circuit="synth-open")
    with pytest.raises(ValueError, match="boundary null"):
        nulls.draw(data, "boundary", 0, p)
    with pytest.raises(ValueError, match="boundary null"):
        nulls.plan(p, ["degree", "boundary-sign"], 2, scores=())
    assert nulls.preservation(data, nulls.draw(data, "degree", 0, p), p)["ok"]
    named = p.model_copy(update={"input_types": ["T3"]})
    assert nulls.preservation(data, nulls.draw(data, "boundary", 0, named), named)["ok"]  # a named input gives it a boundary


def test_strength_change_is_reported_for_every_draw(synth):
    data, p = synth
    degree = nulls.preservation(data, nulls.draw(data, "degree", 0, p), p)["strength_change"]
    strength = nulls.preservation(data, nulls.draw(data, "strength", 0, p), p)["strength_change"]
    weights = nulls.preservation(data, nulls.draw(data, "weights", 0, p), p)["strength_change"]
    # Degree keeps out-strength (each connection keeps its presynaptic neuron and synapses) but moves in-strength.
    assert degree["out"]["max"] == 0 and degree["in"]["median"] > 0 and degree["in"]["changed"] > .5
    assert strength["in"] == strength["out"] == {"median": 0., "p90": 0., "max": 0., "changed": 0., "gained_from_zero": 0}
    assert weights["in"]["median"] > 0 and weights["out"]["median"] > 0
    real = np.bincount(data.post, weights=data.synapses, minlength=len(data.ids))
    moved = real.copy()
    moved[np.flatnonzero(real)[0]] *= 3
    assert nulls.strength_change(real, moved)["max"] == 2.
    assert nulls.strength_change(np.array([0., 4.]), np.array([5., 4.]))["gained_from_zero"] == 1


def test_retuning_matches_the_measured_operating_point():
    p = ConnectomeParameters()
    path = connectome.circuit_path(p.circuit)
    target = nulls.operating_point(p)
    assert 0 < target < .5  # the default gain's half-saturation criterion
    # The measured circuit re-tuned to its own operating point keeps (nearly) the set gain.
    own = nulls.retune(p, path, target)
    assert own["status"] == "matched" and own["global_gain"] == pytest.approx(p.global_gain, rel=5e-3)
    rows = nulls.run(p, ["degree"], draws=2, modes=("fixed", "retuned"))
    assert [(r["family"], r["mode"]) for r in rows] == [("real", None)] + [("degree", "fixed")] * 2 + [("degree", "retuned")] * 2
    fixed, tuned = rows[1], rows[3]
    assert fixed["wiring_sha256"] == tuned["wiring_sha256"] and "tuned_global_gain" not in fixed
    for row in rows[3:]:  # matched within the tolerance, or honestly not reached
        assert row["retune_status"] == "matched" and row["operating_point"] == pytest.approx(target, abs=.01) \
            or row["retune_status"].startswith("not reached") and abs(row["operating_point"] - target) > .01
    assert tuned["tuned_global_gain"] != p.global_gain and tuned["scores"] != fixed["scores"]
    # Fixed rows keep the hashes they had before modes existed, so earlier outputs resume.
    assert fixed["config_hash"] == nulls.task_hash(p, rows[0]["circuit_sha256"], "degree", 0, ["builtin"], "repair", 0)
    comparison = nulls.compare(rows)
    assert [(f["family"], f["mode"]) for f in comparison["families"]] == [("degree", "fixed"), ("degree", "retuned")]
    assert comparison["families"][1]["retune"]["not_reached"] == sum(r["retune_status"] != "matched" for r in rows[3:])
    with pytest.raises(ValueError, match="spiking"):
        nulls.operating_point(p.model_copy(update={"dynamics": "spiking"}))
    with pytest.raises(ValueError, match="modes"):
        nulls.plan(p, ["degree"], 1, modes=("tuned",))


def fake(family, mode, value, real=False):
    return {"family": "real" if real else family, "mode": None if real else mode, "draw": 0, "error": None,
            "scores": {"s": value}, "ok": True}


def test_compare_keeps_wiring_and_weight_placement_apart_and_flags_mode_disagreements():
    rows = [fake(None, None, 1., real=True)]
    rows += [fake("weights", "fixed", v) for v in (0., .5, .2)] + [fake("degree", "fixed", v) for v in (2., 3., 2.5)]
    rows += [fake("weights", "retuned", v) for v in (0., .1, .2)] + [fake("degree", "retuned", v) for v in (0., .5, .2)]
    c = nulls.compare(rows)
    split = c["wiring_vs_weight_placement"]
    assert set(split) == {"fixed", "retuned"} and set(split["fixed"]["s"]) == {"weight_placement", "wiring"}
    assert split["fixed"]["s"]["weight_placement"]["family"] == "weights" and split["fixed"]["s"]["wiring"]["mean"] == 2.5
    # Degree: measured below the null in fixed mode (1 − 2.5) and above it re-tuned: a disagreement in sign.
    assert [(d["family"], d["score"]) for d in c["mode_disagreements"]] == [("degree", "s")]
    assert c["mode_disagreements"][0]["fixed_effect"] == pytest.approx(-1.5)


def test_null_statistics_by_hand():
    s = nulls.null_statistics(3., [1., 2., 3., 4.])
    assert s["n"] == 4 and s["mean"] == 2.5 and s["sd"] == pytest.approx(np.std([1, 2, 3, 4], ddof=1))
    assert s["percentile"] == 62.5 and s["p_two_sided"] == 1. and s["effect_size"] == pytest.approx(.5 / s["sd"])
    top = nulls.null_statistics(10., list(range(1, 10)))
    assert top["percentile"] == 100 and top["p_two_sided"] == pytest.approx(2 / 10)
    bottom = nulls.null_statistics(-1., [0.] * 99)
    assert bottom["percentile"] == 0 and bottom["p_two_sided"] == pytest.approx(2 / 100) and bottom["effect_size"] is None
    assert nulls.null_statistics(1., [])["mean"] is None and nulls.null_statistics(None, [1., 2.])["percentile"] is None


def test_user_scores_and_failures_become_columns_and_error_rows(synth, tmp_path):
    data, p = synth
    good = tmp_path / "score.py"
    good.write_text("from digitalfly.neural.connectome import CircuitData\n"
                    "def score(parameters, path):\n"
                    "    data = CircuitData(path)\n"
                    "    return {'connections': len(data.pre), 'first_post': int(data.post[0])}\n"
                    "def bad(parameters, path):\n    return [1]\n")
    rows = nulls.run(p, ["degree"], draws=2, scores=[f"{good}:score"])
    assert rows[0]["scores"] == {"score.connections": 900., "score.first_post": float(data.post[0])}
    assert rows[0]["score.score.connections"] == 900. and all(r["error"] is None for r in rows)
    assert {r["score.score.first_post"] for r in rows} != {rows[0]["score.score.first_post"]}
    failed = nulls.run(p, ["degree"], draws=1, scores=[f"{good}:bad"])
    assert all("TypeError" in r["error"] for r in failed)
    with pytest.raises(ValueError, match="no function"):
        nulls.plan(p, ["degree"], 1, scores=[f"{good}:missing"])
    with pytest.raises(ValueError, match="not a null family"):
        nulls.plan(p, ["rewire"], 1)
    # Temporary draw files are gone afterwards.
    assert not list(Path(nulls.tempfile.gettempdir()).glob("digitalfly-nulls-*/null-synth-nulls-*"))
    # Editing a score file changes every hash, so --resume recomputes with the new score.
    hashes = {s["hash"] for s in nulls.plan(p, ["degree"], 2, scores=[f"{good}:score"])}
    good.write_text(good.read_text() + "\n# edited\n")
    assert hashes.isdisjoint(s["hash"] for s in nulls.plan(p, ["degree"], 2, scores=[f"{good}:score"]))


def test_degree_rewiring_agrees_with_networkx(synth):
    nx = pytest.importorskip("networkx")
    data, p = synth
    d = nulls.draw(data, "degree", 5, p)
    real, null = nx.DiGraph(), nx.DiGraph()
    real.add_nodes_from(range(len(data.ids)))
    null.add_nodes_from(range(len(data.ids)))
    real.add_edges_from(zip(data.pre.tolist(), data.post.tolist()))
    null.add_edges_from(zip(d.pre.tolist(), d.post.tolist()))
    assert null.number_of_edges() == len(d.pre) and nx.number_of_selfloops(null) == 0
    assert dict(null.in_degree()) == dict(real.in_degree()) and dict(null.out_degree()) == dict(real.out_degree())
    report = nulls.preservation(data, d, p)
    assert report["checks"]["reciprocity"]["draw"] == pytest.approx(nx.overall_reciprocity(null))
    assert report["checks"]["reciprocity"]["real"] == pytest.approx(nx.overall_reciprocity(real))
    # Fewest active hops from the left input population to the left readout neurons, as networkx counts them.
    left, _, readouts = nulls.populations(data, p)
    signs = transmitter_signs(data, p.other_transmitters)
    active = nx.DiGraph()
    active.add_edges_from((a, b) for a, b, w in zip(d.pre.tolist(), d.post.tolist(), d.synapses.tolist())
                          if signs[a] != 0 and w >= p.synapse_threshold)
    lengths = nx.multi_source_dijkstra_path_length(active, set(left.tolist()) & set(active))
    expected = min((lengths[t] for t in readouts[0][1].tolist() if t in lengths), default=None)
    assert report["checks"]["input_readout_hops"]["draw"]["left input → DNx left"] == expected


def test_nulls_command_saves_reports_and_resumes(tmp_path):
    out = tmp_path / "n"
    command = [sys.executable, str(ROOT / "scripts/toolkit.py"), "nulls", "--set", "circuit=fafb783-dna02",
               "--families", "weights,erdos-renyi-sign", "--draws", "2", "--out", str(out)]
    done = subprocess.run(command, capture_output=True, text=True, cwd=ROOT, timeout=600)
    assert done.returncode == 0, done.stderr
    assert "| weights | 2 | 2/2 |" in done.stdout and "**equal_input_turn**" in done.stdout
    report = json.loads(out.with_suffix(".json").read_text())
    assert report["command"] == "nulls" and report["errors"] == 0 and len(report["rows"]) == 5
    assert report["provenance"]["circuits"][0]["name"] == "fafb783-dna02"
    assert set(report["first_draw_preservation"]) == {"weights", "erdos-renyi-sign"}
    assert all(r["ok"] for r in report["first_draw_preservation"].values())
    assert (tmp_path / "n.md").read_text().startswith("Circuit fafb783-dna02") and (tmp_path / "n-statistics.csv").is_file()
    assert "score.equal_input_turn" in (tmp_path / "n.csv").read_text().splitlines()[0]
    again = subprocess.run(command + ["--resume"], capture_output=True, text=True, cwd=ROOT, timeout=600)
    assert again.returncode == 0 and "Scoring 0 of 5" in again.stdout
    assert json.loads(out.with_suffix(".json").read_text())["comparison"] == report["comparison"]
    checked = subprocess.run(command[:-2] + ["--check-only", "--out", str(tmp_path / "c")], capture_output=True,
                             text=True, cwd=ROOT, timeout=600)
    assert checked.returncode == 0 and "**equal_input_turn**" not in checked.stdout
