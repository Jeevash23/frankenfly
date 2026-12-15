"""Null families for region-level graphs: undirected circuits rewired as unordered pairs (every family), the
strength-preserving annealing null (strength-sa, Milisav et al. 2025) and the geometry-preserving null (geometry,
Betzel and Bassett 2018), and the optional node positions they need in the circuit format and the importer.

Synthetic graphs only (not data), except where the downloaded human consensus connectome is on this computer.
Replay safety: draws of directed circuits are pinned against main's code at the end."""
import hashlib
import json
import math
from pathlib import Path
import numpy as np
import pytest
from digitalfly import nulls
from digitalfly.api.models import ConnectomeParameters
from digitalfly.data import experiments, importer
from digitalfly.neural import connectome
from digitalfly.neural.connectome import CircuitData
from test_region_level import HUMAN, local, rate, region_recipe  # noqa: F401 (fixtures)
from test_app_experiments import client, folders, start  # noqa: F401 (fixtures)


def regions(n: int, positions=None) -> str:
    """A region table of n nodes, two per region name (left and right), with x, y and z columns."""
    rows = "".join(f"R{k // 2},{'lh' if k % 2 == 0 else 'rh'},{'ab'[k % 3 == 0]},{positions[k][0]!r},{positions[k][1]!r},"
                   f"{positions[k][2]!r}\n" for k in range(n)) if positions is not None else \
        "".join(f"R{k // 2},{'lh' if k % 2 == 0 else 'rh'},{'ab'[k % 3 == 0]},{k}.0,{(k * 7) % 11}.5,{(k * 3) % 5}.0\n"
                for k in range(n))
    return "name,hemi,lobe,x,y,z\n" + rows


def random_matrix(n: int, density: float, seed: int, spread: float = 2., symmetric: bool = True) -> np.ndarray:
    rng = np.random.default_rng(seed)
    w = (rng.random((n, n)) < density) * rng.lognormal(-5, spread, (n, n))
    np.fill_diagonal(w, 0)
    if symmetric:
        w = np.triu(w, 1)
        w = w + w.T
    return w


def build(tmp_path, local, matrix, positions=True, direction="undirected", table=None, **changes):
    n = len(matrix)
    recipe = region_recipe(tmp_path, matrix, table or regions(n),
                           weights={"unit": "relative", "quantity": "synthetic", "direction": direction}, **changes)
    if positions:
        recipe["positions"] = {"columns": ["x", "y", "z"], "unit": "mm", "space": "a synthetic grid"}
    importer.build(recipe, out_dir=local)
    return connectome.load_circuit("toy-cortex")


def kept_everything_claimed(data, family, seed=0, p=None):
    p = p or rate()
    d = nulls.draw(data, family, seed, p)
    report = nulls.preservation(data, d, p)
    assert report["ok"], (family, report["violations"])
    return d, report


# ------------------------------------------------------------------------------------------------ node positions

def test_positions_are_optional_carried_by_the_importer_and_ignored_without_them(tmp_path, local):
    data = build(tmp_path, local, random_matrix(8, .5, 0))
    assert data.positions.shape == (8, 3) and data.position_info["unit"] == "mm"
    assert data.positions[3].tolist() == [3., 21 % 11 + .5, 4.]
    entry = next(c for c in connectome.list_circuits() if c["name"] == "toy-cortex")
    assert entry["positions"] == {"unit": "mm", "space": "a synthetic grid"}
    raw = json.loads(data.path.read_text())
    assert raw["positions"]["space"] == "a synthetic grid" and len(raw["neurons"]["position"]) == 8
    assert raw["provenance"]["import_report"]["positions"]["nodes"] == 8
    # Without positions in the recipe, nothing about them is written or listed.
    plain = build(tmp_path, local, random_matrix(8, .5, 0), positions=False)
    raw = json.loads(plain.path.read_text())
    assert plain.positions is None and "positions" not in raw and "position" not in raw["neurons"]
    assert "positions" not in next(c for c in connectome.list_circuits() if c["name"] == "toy-cortex")
    assert "positions" not in raw["provenance"]["import_report"]
    assert connectome.load_circuit("fafb783-dna02").positions is None
    assert "positions" not in next(c for c in connectome.list_circuits() if c["name"] == "fafb783-dna02")


def test_npz_circuits_carry_positions_too(tmp_path, local):
    recipe = region_recipe(tmp_path, random_matrix(8, .5, 1), regions(8))
    recipe["positions"] = {"columns": ["x", "y", "z"], "unit": "mm", "space": "grid"}
    importer.build(recipe, out_dir=local, fmt="npz")
    data = connectome.load_circuit("toy-cortex")
    assert data.path.suffix == ".npz" and data.positions.shape == (8, 3)
    d = nulls.draw(data, "geometry", 0, rate())
    loaded = CircuitData(nulls.write_draw(data, d, tmp_path / "draws"))
    assert np.array_equal(loaded.positions, data.positions) and loaded.provenance["null_draw"]["family"] == "geometry"


def test_positions_from_a_table_of_numbers_in_the_neuron_tables_order(tmp_path, local):
    (tmp_path / "xyz.csv").write_text("".join(f"{k}.25,{-k},{2 * k}\n" for k in range(8)))
    recipe = region_recipe(tmp_path, random_matrix(8, .5, 1), regions(8))
    recipe["positions"] = {"file": str(tmp_path / "xyz.csv"), "unit": "mm", "space": "grid", "text": "a test"}
    summary = importer.build(recipe, out_dir=local)
    data = connectome.load_circuit("toy-cortex")
    assert data.positions[5].tolist() == [5.25, -5., 10.] and summary["positions"]["text"] == "a test"
    assert any(s["file"] == "xyz.csv" for s in data.provenance["sources"])  # the extra file is hashed as a source


@pytest.mark.parametrize("change, message", [
    ({"unit": "cm"}, '"unit": "mm"'),
    ({"space": ""}, '"unit": "mm"'),
    ({"columns": ["x", "y"]}, "three neuron-table columns"),
    ({"file": "xyz.csv"}, "not both or neither"),
    ({"colour": "red"}, "Unknown positions settings: colour"),
])
def test_the_importer_refuses_bad_position_settings(tmp_path, local, change, message):
    recipe = region_recipe(tmp_path, random_matrix(8, .5, 1), regions(8))
    recipe["positions"] = {"columns": ["x", "y", "z"], "unit": "mm", "space": "grid", **change}
    with pytest.raises(importer.RecipeError, match=message):
        importer.build(recipe, out_dir=local)


def test_the_importer_refuses_positions_that_are_not_numbers_or_miss_a_node(tmp_path, local):
    table = regions(8).replace("R1,lh,a,2.0", "R1,lh,a,two")
    with pytest.raises(importer.RecipeError, match="not a number"):
        build(tmp_path, local, random_matrix(8, .5, 1), table=table)
    (tmp_path / "xyz.csv").write_text("".join(f"{k},0,0\n" for k in range(7)))
    recipe = region_recipe(tmp_path, random_matrix(8, .5, 1), regions(8))
    recipe["positions"] = {"file": str(tmp_path / "xyz.csv"), "unit": "mm", "space": "grid"}
    with pytest.raises(importer.RecipeError, match="each of the 8 rows"):
        importer.build(recipe, out_dir=local)
    (tmp_path / "xyz.csv").write_text("".join(f"{k},nan,0\n" for k in range(8)))
    with pytest.raises(importer.RecipeError, match="not three finite numbers"):
        importer.build(recipe, out_dir=local)


@pytest.mark.parametrize("change, message", [
    (lambda c: c["neurons"].pop("position"), "holds none"),
    (lambda c: c.pop("positions"), "need a positions block"),
    (lambda c: c["positions"].update(unit="cm"), '"unit": "mm"'),
    (lambda c: c["neurons"].update(position=[[0, 0]] * 8), "8 rows of three finite numbers"),
    (lambda c: c["neurons"]["position"].__setitem__(0, [0, float("nan"), 0]), "finite"),
    (lambda c: c["neurons"].update(position=[["a", "b", "c"]] * 8), "three finite numbers"),
])
def test_the_loader_refuses_malformed_positions(tmp_path, local, change, message):
    data = build(tmp_path, local, random_matrix(8, .5, 1))
    content = json.loads(data.path.read_text())
    change(content)
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(content))
    with pytest.raises(ValueError, match=message):
        CircuitData(bad)


# ---------------------------------------------------------------------------- undirected circuits stay undirected

def test_every_family_keeps_an_undirected_circuit_symmetric(tmp_path, local):
    data = build(tmp_path, local, random_matrix(30, .25, 2))
    assert nulls.undirected(data) and "symmetric" in nulls.properties(data)
    p = rate(input_types=["R0"])
    for family in [*nulls.FAMILIES, *nulls.REGION]:
        for seed in (0, 1):
            d, report = kept_everything_claimed(data, family, seed, p)
            assert "symmetric" in report["claims"], family
            assert report["checks"]["symmetric"]["draw"] == {"without_reverse": 0, "reverse_with_other_weight": 0}
            matrix = np.zeros((30, 30))
            matrix[d.pre, d.post] = d.synapses
            assert np.array_equal(matrix, matrix.T), family
            assert sorted(d.synapses.tolist()) == sorted(data.synapses.tolist())
            if family not in ("weights", "weights-sign"):
                assert report["pairs_retained"] < 1, family  # something moved
        # Undirected swaps move a pair's far end, so output weight is never claimed by a family that moves partners.
        assert "out_strength" not in nulls.claims(family, data, p)
        assert "undirected" in report["description"], family


def test_directed_circuits_get_no_symmetric_property_and_keep_their_claims(tmp_path, local):
    data = build(tmp_path, local, random_matrix(12, .4, 3, symmetric=False), direction="directed", positions=False)
    assert not nulls.undirected(data) and "symmetric" not in nulls.properties(data)
    assert "out_strength" in nulls.claims("degree", data)
    for family in nulls.FAMILIES:
        if not family.startswith("boundary"):
            kept_everything_claimed(data, family)


def test_a_group_with_one_other_arrangement_does_not_always_return_to_the_measured_one(tmp_path, local):
    """Review: a stop after an even number of swaps sent every two-pair group back to where it started. Valid swaps are
    now made with probability 1/2, so such a group ends in either arrangement."""
    matrix = np.zeros((4, 4))
    matrix[0, 2] = matrix[2, 0] = 1.
    matrix[1, 3] = matrix[3, 1] = 2.
    table = "name,hemi,lobe,x,y,z\nA,lh,a,0,0,0\nA,rh,a,1,0,0\nB,lh,a,0,1,0\nB,rh,a,1,1,0\n"
    data = build(tmp_path, local, matrix, table=table)
    moved = {nulls.draw(data, "cell-type", seed, rate()).wiring_sha256 for seed in range(12)}
    assert len(moved) == 2


def test_the_keep_policy_is_refused_for_undirected_circuits(tmp_path, local):
    data = build(tmp_path, local, random_matrix(10, .4, 4))
    with pytest.raises(ValueError, match="nothing for multi_edges keep to keep"):
        nulls.draw(data, "degree", 0, rate(), "keep")
    with pytest.raises(ValueError, match="nothing for multi_edges keep to keep"):
        nulls.plan(rate(), ["side"], 1, scores=(), multi_edges="keep")
    nulls.draw(data, "weights", 0, rate(), "keep")  # families that do not repair take no policy


def test_an_undirected_file_whose_connections_lack_their_reverse_is_refused(tmp_path, local):
    data = build(tmp_path, local, random_matrix(10, .4, 4))
    content = json.loads(data.path.read_text())
    for key in ("pre", "post", "synapses"):
        content["edges"][key] = content["edges"][key][1:]
    bad = tmp_path / "local" / "toy-cortex.json"
    bad.write_text(json.dumps(content))
    with pytest.raises(ValueError, match="lack their reverse"):
        nulls.draw(connectome.load_circuit("toy-cortex"), "degree", 0, rate())


def test_self_connections_of_an_undirected_circuit_stay_where_they_are(tmp_path, local):
    matrix = random_matrix(12, .5, 5)
    matrix[3, 3], matrix[7, 7] = .5, .25
    data = build(tmp_path, local, matrix)
    for family in ("weights", "degree", "erdos-renyi", "strength-sa", "geometry"):
        d, _ = kept_everything_claimed(data, family)
        loops = d.pre == d.post
        assert sorted(zip(d.pre[loops].tolist(), d.synapses[loops].tolist())) == [(3, .5), (7, .25)], family


# ----------------------------------------------------------------------------------------------- strength-sa

def test_strength_sa_matches_strengths_far_better_than_the_degree_null(tmp_path, local):
    data = build(tmp_path, local, random_matrix(30, .4, 6, spread=1.))
    sa, report = kept_everything_claimed(data, "strength-sa")
    _, degree = kept_everything_claimed(data, "degree")
    assert "in_strength" not in report["claims"] and "out_strength" not in report["claims"]  # approximate: not claimed
    fit, other = report["strength_fit"]["in"], degree["strength_fit"]["in"]
    assert fit["pearson"] > .99 and fit["median_relative_error"] < .05
    assert fit["largest_relative_error"] < other["largest_relative_error"] and fit["pearson"] > other["pearson"]
    record = sa.details["annealing"]
    assert record["lowest_energy"] < record["initial_energy"] and record["schedule"]["stages"] == 100
    assert record["keep_connected"] in (True, False) and record["rewiring"]["swaps"] > 0
    assert sa.settings["anneal"]["initial_temperature"] == 1000 and sa.settings["direction"] == "undirected"
    assert "strength-sa" in sa.name and "approximately" in report["description"]


def test_strength_sa_depends_on_its_seed_only(tmp_path, local):
    data = build(tmp_path, local, random_matrix(16, .4, 7))
    a, b = (nulls.draw(data, "strength-sa", 4, rate()) for _ in range(2))
    assert a.wiring_sha256 == b.wiring_sha256 and a.details == b.details
    assert nulls.draw(data, "strength-sa", 5, rate()).wiring_sha256 != a.wiring_sha256
    spec = nulls.open_loop_score(["R3"], [("R0", "both", .5)])
    one = nulls.run(rate(), ["strength-sa"], draws=2, scores=(spec,), workers=1)
    two = nulls.run(rate(), ["strength-sa"], draws=2, scores=(spec,), workers=2)
    assert [r["wiring_sha256"] for r in one] == [r["wiring_sha256"] for r in two]
    assert [r["score.open_loop.activity.R3"] for r in one] == [r["score.open_loop.activity.R3"] for r in two]


def test_strength_sa_keeps_a_connected_graph_connected_and_takes_a_disconnected_one(tmp_path, local):
    from scipy.sparse import csgraph, csr_matrix
    data = build(tmp_path, local, random_matrix(20, .3, 8))
    d = nulls.draw(data, "strength-sa", 0, rate())
    assert d.details["annealing"]["keep_connected"] is True
    assert csgraph.connected_components(csr_matrix((d.synapses, (d.pre, d.post)), shape=(20, 20)))[0] == 1
    matrix = np.zeros((20, 20))
    matrix[:10, :10] = random_matrix(10, .6, 9)
    matrix[10:, 10:] = random_matrix(10, .6, 10)
    split = build(tmp_path, local, matrix)
    d, _ = kept_everything_claimed(split, "strength-sa")
    assert d.details["annealing"]["keep_connected"] is False


def test_strength_sa_on_graphs_it_cannot_improve(tmp_path, local):
    # All weights equal: degrees kept means strengths kept, so the energy is 0 from the start.
    equal = (random_matrix(14, .4, 11) > 0) * .3
    d, report = kept_everything_claimed(build(tmp_path, local, equal), "strength-sa")
    assert d.details["annealing"]["initial_energy"] < 1e-20 and report["strength_fit"]["in"]["largest_relative_error"] < 1e-12
    # A complete graph: nothing to swap, so only the weights move, and annealing returns to an exact fit or close.
    complete = (np.ones((8, 8)) - np.eye(8)) * np.add.outer(np.arange(8), np.arange(8)) / 10 + .01
    d, report = kept_everything_claimed(build(tmp_path, local, complete), "strength-sa")
    assert report["pairs_retained"] == 1 and d.details["annealing"]["rewiring"]["swaps"] == 0
    # One pair: no move exists at all.
    one = np.zeros((4, 4))
    one[0, 1] = one[1, 0] = 2.
    d, report = kept_everything_claimed(build(tmp_path, local, one), "strength-sa")
    assert d.details["annealing"]["accepted_moves"] == 0 and report["strength_fit"]["in"]["largest_relative_error"] == 0


def test_strength_sa_handles_weights_over_many_orders_of_magnitude(tmp_path, local):
    data = build(tmp_path, local, random_matrix(24, .35, 12, spread=6.))
    assert math.log10(data.synapses.max() / data.synapses.min()) > 8
    d, report = kept_everything_claimed(data, "strength-sa")
    record = d.details["annealing"]
    assert np.isfinite(d.synapses).all() and record["lowest_energy"] < record["initial_energy"]
    # Heavy tails can leave strengths far from a fit (one huge weight must land on a node's own connections): the
    # report says how far, and nothing about strength is claimed.
    assert set(report["strength_fit"]["in"]) == {"largest_relative_error", "median_relative_error", "pearson", "spearman"}
    # Energy is in units of the mean strength, so one schedule serves any unit: weights times 10⁶ anneal alike.
    x, y = d.pre[d.pre < d.post].tolist(), d.post[d.pre < d.post].tolist()
    weights = [(w, w) for w in d.synapses[d.pre < d.post].tolist()]
    target = np.bincount(data.pre, data.synapses, 24).tolist()
    runs = [nulls._anneal(24, x, y, y, x, [(a * c, b * c) for a, b in weights], [t * c for t in target],
                          [t * c for t in target], np.random.default_rng(1), directed=False) for c in (1., 1e6)]
    assert runs[0][1]["initial_energy"] == pytest.approx(runs[1][1]["initial_energy"], rel=1e-9)
    assert runs[0][1]["lowest_energy"] == pytest.approx(runs[1][1]["lowest_energy"], rel=1e-6, abs=1e-12)


def test_strength_sa_on_a_directed_relative_circuit_matches_in_and_out_strength(tmp_path, local):
    data = build(tmp_path, local, random_matrix(20, .4, 13, spread=1., symmetric=False), direction="directed",
                 positions=False)
    d, report = kept_everything_claimed(data, "strength-sa")
    assert "symmetric" not in report["claims"] and d.details["annealing"]["keep_connected"] is None
    _, degree = kept_everything_claimed(data, "degree")
    for side in ("in", "out"):
        assert report["strength_fit"][side]["pearson"] > .98
    assert report["strength_fit"]["in"]["largest_relative_error"] < degree["strength_fit"]["in"]["largest_relative_error"]


def test_strength_sa_is_refused_for_synapse_counts():
    data = connectome.load_circuit("fafb783-dna02")
    assert nulls.applicable(data) == []
    with pytest.raises(ValueError, match="holds synapse counts"):
        nulls.draw(data, "strength-sa", 0, ConnectomeParameters(circuit=data.key))
    with pytest.raises(ValueError, match="holds synapse counts"):
        nulls.plan(ConnectomeParameters(circuit=data.key), ["strength-sa"], 1, scores=())


# -------------------------------------------------------------------------------------------------- geometry

def test_geometry_keeps_degrees_and_every_length_bin_exactly(tmp_path, local):
    rng = np.random.default_rng(14)
    positions = rng.random((30, 3)) * 100
    distance = np.sqrt(((positions[:, None] - positions[None]) ** 2).sum(-1))
    matrix = random_matrix(30, .5, 14) * (distance < 60)  # a spatially embedded graph: short connections only
    data = build(tmp_path, local, matrix, table=regions(30, positions.tolist()))
    for seed in range(3):
        d, report = kept_everything_claimed(data, "geometry", seed)
        assert "length_bins" in report["claims"] and report["pairs_retained"] < 1
        assert report["lengths"]["ks_distance"] < .2  # lengths kept approximately, within bins
        assert d.details["geometry"]["swaps"] > 0
    _, degree = kept_everything_claimed(data, "degree")
    assert "length_bins" not in degree["claims"] and not degree["checks"]["length_bins"]["preserved"]
    assert degree["lengths"]["mean_mm"]["draw"] > report["lengths"]["mean_mm"]["draw"]
    distance_, label, described = nulls.length_bins(data)
    assert described["bins"] == 10 and len(described["edges_mm"]) == 11 and (label[np.eye(30, dtype=bool)] == -1).all()


def test_geometry_gives_the_weights_by_rank_of_length(tmp_path, local):
    rng = np.random.default_rng(15)
    positions = rng.random((24, 3)) * 50
    data = build(tmp_path, local, random_matrix(24, .4, 15), table=regions(24, positions.tolist()))
    d, report = kept_everything_claimed(data, "geometry")
    rho = report["lengths"]["weight_length_spearman"]
    assert rho["real"] == pytest.approx(rho["draw"], abs=.05)  # the weight-length relationship, approximately
    assert d.details["geometry"]["lengths"]["rule"] == nulls.GEOMETRY["rule"]


def test_geometry_is_refused_without_positions_and_runs_on_directed_circuits(tmp_path, local):
    data = build(tmp_path, local, random_matrix(10, .4, 16), positions=False)
    assert nulls.applicable(data) == ["strength-sa"]
    with pytest.raises(ValueError, match="no node positions"):
        nulls.draw(data, "geometry", 0, rate())
    with pytest.raises(ValueError, match="no node positions"):
        nulls.plan(rate(), ["geometry"], 1, scores=())
    directed = build(tmp_path, local, random_matrix(20, .4, 17, symmetric=False), direction="directed")
    assert nulls.applicable(directed) == ["strength-sa", "geometry"]
    for seed in range(3):
        d, report = kept_everything_claimed(directed, "geometry", seed)
        assert "symmetric" not in report["claims"] and "length_bins" in report["claims"]


def test_geometry_with_one_bin_more_bins_than_connections_and_nodes_at_one_position(tmp_path, local, monkeypatch):
    table = regions(12).replace(",0.0,0.5,0.0\n", ",1.0,7.5,3.0\n")  # node 0 at node 1's position
    data = build(tmp_path, local, random_matrix(12, .5, 18), table=table)
    assert data.positions[0].tolist() == data.positions[1].tolist()
    distance, label, _ = nulls.length_bins(data)
    assert label[0, 1] == -1 == label[1, 0]  # nodes at one position form a bin of their own
    for bins in (1, 500):
        monkeypatch.setitem(nulls.GEOMETRY, "bins", bins)
        d, report = kept_everything_claimed(data, "geometry")
        assert d.settings["length_bins"] == bins and len(report["details"]["geometry"]["lengths"]["edges_mm"]) == bins + 1
    # With one bin every degree-preserving swap is allowed; with 500 almost none, and the draw says it stopped early.
    assert d.details["geometry"]["stopped"] == "no connection left with a partner to swap"


def test_geometry_on_a_complete_graph_cannot_move(tmp_path, local):
    complete = (np.ones((6, 6)) - np.eye(6)) * .2
    d, report = kept_everything_claimed(build(tmp_path, local, complete), "geometry")
    assert report["pairs_retained"] == 1 and d.details["geometry"]["swaps"] == 0


@pytest.mark.parametrize("shape", ["none", "one pair", "near complete", "one position", "directed chain"])
def test_every_family_takes_degenerate_graphs(tmp_path, local, shape):
    """Break-it cases: no connection at all, one pair, a complete graph but one pair, every node at one position, and a
    directed chain. Every family draws, and every draw keeps what it claims."""
    n = 3 if shape == "directed chain" else 6
    matrix = np.zeros((n, n))
    if shape == "one pair":
        matrix[0, 1] = matrix[1, 0] = 1.
    elif shape == "near complete":
        matrix = (np.ones((n, n)) - np.eye(n)) * .3
        matrix[0, 1] = matrix[1, 0] = 0
    elif shape == "one position":
        matrix = random_matrix(n, .6, 3)
    elif shape == "directed chain":
        matrix[0, 1], matrix[1, 2] = 1., 2.
    table = ("name,hemi,lobe,x,y,z\n" + "".join(f"R{k // 2},{'lh' if k % 2 == 0 else 'rh'},a,0,0,0\n" for k in range(n))
             if shape == "one position" else regions(n))
    data = build(tmp_path, local, matrix, table=table, direction="directed" if shape == "directed chain" else "undirected")
    for family in [*nulls.FAMILIES, *nulls.REGION]:
        if not family.startswith("boundary"):
            kept_everything_claimed(data, family)


# -------------------------------------------------------------------------------- the harness, the app and files

def test_the_comparison_reports_how_closely_strengths_and_lengths_were_kept(tmp_path, local, capsys):
    build(tmp_path, local, random_matrix(16, .4, 19))
    spec = nulls.open_loop_score(["R3"], [("R0", "both", .5)])
    rows = nulls.run(rate(), ["degree", "strength-sa", "geometry"], draws=2, scores=(spec,))
    assert all(r["error"] is None for r in rows)
    found = {f["family"]: f for f in nulls.compare(rows)["families"]}
    assert found["strength-sa"]["strength_fit"]["in"]["pearson_min"] > found["degree"]["strength_fit"]["in"]["pearson_min"]
    assert found["geometry"]["lengths"]["ks_median"] <= found["degree"]["lengths"]["ks_median"]
    assert all(r["symmetric"] for r in rows if r["family"] != "real")
    import importlib.util
    spec_ = importlib.util.spec_from_file_location("toolkit_cli", Path(__file__).resolve().parents[2] / "scripts/toolkit.py")
    cli = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(cli)
    text = cli.null_report_markdown(rate(), nulls.compare(rows), 2, True)
    assert "How closely each family kept the strengths" in text and "Connection lengths" in text


def test_a_region_family_draw_file_records_its_settings_and_claims(tmp_path, local):
    data = build(tmp_path, local, random_matrix(12, .5, 20))
    for family in nulls.REGION:
        d = nulls.draw(data, family, 1, rate())
        block = CircuitData(nulls.write_draw(data, d, tmp_path / "draws")).provenance["null_draw"]
        assert block["settings"] == d.settings and block["claims"] == nulls.claims(family, data)
        assert "symmetric" in block["claims"] and block["details"].keys() == d.details.keys()
    assert "anneal" in nulls.draw(data, "strength-sa", 1, rate()).settings


def test_families_and_requests_name_the_region_families_one_by_one():
    assert nulls.families("all") == list(nulls.FAMILIES) and "strength-sa" not in nulls.families("base")
    assert nulls.families("strength-sa,geometry") == ["strength-sa", "geometry"]
    with pytest.raises(ValueError, match="not a null family"):
        nulls.families("geometry-sign")
    request = experiments.NullsRequest(circuit="fafb783-dna02", families=["strength-sa"], open_loop=None)
    assert request.families == ["strength-sa"]


def test_the_app_refuses_region_families_where_they_do_not_apply(client):  # noqa: F811
    refused = client.post("/api/experiments/nulls", json={"circuit": "fafb783-dna02", "families": ["geometry"],
                                                           "draws": 1})
    assert refused.status_code == 422 and "no node positions" in refused.text
    refused = client.post("/api/experiments/nulls", json={"circuit": "fafb783-dna02", "families": ["strength-sa"],
                                                           "draws": 1})
    assert refused.status_code == 422 and "holds synapse counts" in refused.text


@pytest.mark.skipif(not HUMAN.is_file(), reason="the Shafiei et al. consensus connectome is not downloaded "
                                                "(scripts/import_connectome.py build human-shafiei2019-dk68 --fetch)")
def test_the_human_recipe_carries_the_records_region_coordinates(tmp_path, local):
    summary = importer.build(importer.load_recipe("human-shafiei2019-dk68"), out_dir=local)
    data = connectome.load_circuit("human-shafiei2019-dk68")
    assert data.positions.shape == (68, 3) and summary["report"]["positions"]["pairs_at_one_position"] == 0
    names = [n.split()[0] for n in json.loads(data.path.read_text())["neurons"]["name"]]
    left, right = names.index("precentral"), len(names) - 1 - names[::-1].index("precentral")
    assert abs(data.positions[left, 1] - data.positions[right, 1]) > 50  # the hemispheres lie apart on the second axis
    assert len(data.provenance["sources"]) == 1  # the same file as the weights
    assert nulls.applicable(data) == ["strength-sa", "geometry"]
    for family in ("degree", "strength-sa", "geometry"):
        kept_everything_claimed(data, family, 0, ConnectomeParameters(circuit=data.key,
                                                                      **data.defaults["suggested_parameters"]))


# --------------------------------------------------------------------------- replay safety: directed circuits

def _digest(name: str, seeds=(0,)) -> str:
    data = connectome.load_circuit(name)
    p = ConnectomeParameters(circuit=name)
    hashes = []
    for family in nulls.FAMILIES:
        for policy in ("repair", "keep"):
            for seed in seeds:
                hashes.append(f"{family}|{policy}|{seed}|{nulls.draw(data, family, seed, p, policy).wiring_sha256}")
    return hashlib.sha256("\n".join(hashes).encode()).hexdigest()[:16]


# Wiring hashes of every family's draw (seed 0, both multi-edge policies) of the committed fly circuits, computed with
# main's code at a5fb025, before the region-level families and the undirected rewiring existed.
DIRECTED_DRAWS = {"fafb783-dna02": "b78be26a97761e26", "fafb783-steering-balanced": "4a6f325367512983"}


@pytest.mark.parametrize("name", sorted(DIRECTED_DRAWS))
def test_draws_of_directed_circuits_are_identical_to_mains(name):
    assert _digest(name) == DIRECTED_DRAWS[name]


# ------------------------------------------------------------------------------------- review fixes (third review)

def test_a_circuit_with_positions_above_the_geometry_limit_runs_every_other_family(tmp_path, local):
    """Review: the length measures ran in every family's report, so every family failed on a circuit with positions
    and more than 2,000 nodes. They now run only where geometry applies, and geometry is refused before anything runs."""
    n, rng = 2002, np.random.default_rng(0)
    table = "id,type,side,x,y,z\n" + "".join(f"{k},T{k % 7},{'left' if k % 2 else 'right'},{k}.0,{k % 13}.0,0\n"
                                             for k in range(n))
    pairs = {(int(a), int(b)) for a, b in rng.integers(0, n, (8000, 2)) if a != b}
    (tmp_path / "neurons.csv").write_text(table)
    (tmp_path / "edges.csv").write_text("pre,post,w\n" + "".join(f"{a},{b},{1 + (a + b) % 4}\n" for a, b in sorted(pairs)))
    recipe = region_recipe(tmp_path, positions=None, weights={"unit": "synapses"},
                           neurons={"file": str(tmp_path / "neurons.csv"), "id": "id", "cell_type": "type", "side": "side"},
                           edges={"file": str(tmp_path / "edges.csv"), "pre": "pre", "post": "post", "weight": "w"},
                           number_ids=False, defaults={"body": "none"})
    recipe["positions"] = {"columns": ["x", "y", "z"], "unit": "mm", "space": "grid"}
    importer.build(recipe, out_dir=local)
    data = connectome.load_circuit("toy-cortex")
    assert data.positions.shape == (n, 3) and not nulls.relative_weights(data)
    p = ConnectomeParameters(circuit="toy-cortex", synapse_threshold=1, other_transmitters="excitatory")
    assert nulls.applicable(data) == [] and "length_bins" not in nulls.properties(data)
    for family in ("weights", "degree"):
        report = nulls.preservation(data, nulls.draw(data, family, 0, p), p)
        assert report["ok"] and "lengths" not in report
    rows = nulls.run(p, ["degree"], draws=1, scores=())
    assert all(r["error"] is None for r in rows)
    with pytest.raises(ValueError, match="above its limit of 2,000"):
        nulls.plan(p, ["geometry"], 1, scores=())


@pytest.mark.parametrize("value", ["1e308", "-2e6", "1.5e6"])
def test_positions_too_far_out_to_measure_distances_are_refused(tmp_path, local, value):
    """Review: coordinates near 1e308 overflowed when squared and wrote Infinity and NaN into circuit and draw files."""
    table = regions(8).replace("R1,lh,a,2.0", f"R1,lh,a,{value}")
    with pytest.raises(importer.RecipeError, match="within ±1,000,000 mm"):
        build(tmp_path, local, random_matrix(8, .5, 1), table=table)
    data = build(tmp_path, local, random_matrix(8, .5, 1))
    content = json.loads(data.path.read_text())
    content["neurons"]["position"][2][0] = float(value)
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(content))
    with pytest.raises(ValueError, match="within ±1,000,000 mm"):
        CircuitData(bad)


def test_positions_at_the_bound_give_finite_files_and_reports(tmp_path, local):
    far = [[1e6 * (1 if k % 2 else -1), 1e6 if k % 3 else -1e6, 0.] for k in range(8)]
    data = build(tmp_path, local, random_matrix(8, .5, 2), table=regions(8, far))
    json.loads(data.path.read_text(), parse_constant=lambda c: pytest.fail(f"{c} in the circuit file"))
    for family in ("degree", "geometry"):
        d = nulls.draw(data, family, 0, rate())
        json.dumps(nulls.compact(nulls.preservation(data, d, rate())), allow_nan=False)
        path = nulls.write_draw(data, d, tmp_path / "draws", overwrite=True)
        json.loads(path.read_text(), parse_constant=lambda c: pytest.fail(f"{c} in the draw file"))


def test_an_undirected_file_without_its_reverse_connections_is_refused_before_anything_runs(tmp_path, local, client):  # noqa: F811
    """Review: plan() and the app's API accepted such a file and the draws failed later in the job."""
    data = build(tmp_path, local, random_matrix(10, .4, 4))
    content = json.loads(data.path.read_text())
    for key in ("pre", "post", "synapses"):
        content["edges"][key] = content["edges"][key][1:]
    data.path.write_text(json.dumps(content))
    with pytest.raises(ValueError, match="lack their reverse"):
        nulls.plan(rate(), ["weights"], 1, scores=())
    request = {"circuit": "toy-cortex", "families": ["weights"], "draws": 1, "suggested": True,
               "open_loop": {"drive": [{"cell_type": "R0", "side": "both", "value": .5}], "measure": ["R1"]}}
    refused = client.post("/api/experiments/nulls", json=request)
    assert refused.status_code == 422 and "lack their reverse" in refused.text
