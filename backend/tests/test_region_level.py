"""Region-level connectomes: circuit format 4 with relative (real-valued) weights. Every consumer of synapse counts
either handles relative weights or refuses them by name; the importer reads matrices without labels and MATLAB
variables and reports what it found; the rate dynamics scale relative weights by their spectral radius; null families
work on real weights; the app's experiment API takes such a circuit. A synthetic six-region "cortex" (not data) is
imported from CSV tables; the downloaded human consensus connectome is used only when it is on this computer.

Replay safety: formats 1 to 3 are pinned at the end against values computed with main's code before format 4 existed."""
import hashlib
import json
from pathlib import Path
import numpy as np
import pytest
from scipy import sparse
from digitalfly import explore, nulls, toolkit
from digitalfly.api.models import ConnectomeParameters
from digitalfly.data import experiments, importer
from digitalfly.neural import connectome
from digitalfly.neural.connectome import CircuitData, ConnectomeCircuit
from test_app_experiments import client, folders, follow, refused, start  # noqa: F401 (fixtures)

ROOT = Path(__file__).resolve().parents[2]

# Six regions, three per hemisphere, in this order: V (a visual area), M (motor), F (frontal). A symmetric matrix of
# fibre-density-like numbers over seven orders of magnitude; no labels, rows follow the table. Not biological data.
REGIONS = """name,hemi,lobe
V,lh,occipital
M,lh,central
F,lh,frontal
V,rh,occipital
M,rh,central
F,rh,frontal
"""
MATRIX = np.array([[0, .2, 1e-3, .05, 0, 0],
                   [.2, 0, .1, 0, 2e-8, 0],
                   [1e-3, .1, 0, 0, 0, .03],
                   [.05, 0, 0, 0, .2, 1e-3],
                   [0, 2e-8, 0, .2, 0, .1],
                   [0, 0, .03, 1e-3, .1, 0]])


def text(matrix) -> str:
    return "\n".join(",".join(repr(float(v)) for v in row) for row in matrix) + "\n"


def region_recipe(tmp_path, matrix=MATRIX, regions=REGIONS, weights=None, edges=None, **changes):
    (tmp_path / "regions.csv").write_text(regions)
    (tmp_path / "matrix.csv").write_text(matrix if isinstance(matrix, str) else text(matrix))
    base = {"format": importer.RECIPE_FORMAT, "version": 1, "name": "toy-cortex", "title": "Synthetic six-region cortex",
            "species": "Synthetic animal", "specimen": "none: a test fixture", "dataset": "synthetic", "release": "test",
            "coverage": "six regions", "license": "CC0 1.0", "citations": ["A test fixture, not biological data."],
            "neurons": {"file": str(tmp_path / "regions.csv"), "id": ["name", "hemi"], "cell_type": "name",
                        "side": "hemi", "side_values": {"lh": "left", "rh": "right"}, "super_class": "lobe"},
            "edges": edges or {"file": str(tmp_path / "matrix.csv"), "layout": "matrix", "labels": "order"},
            "weights": weights or {"unit": "relative", "quantity": "synthetic fibre density", "direction": "undirected"},
            "number_ids": True, "signs": {"basis": "none"},
            "defaults": {"body": "none", "suggested_parameters": {"synapse_threshold": 1, "other_transmitters": "excitatory",
                                                                  "global_gain": .8}}}
    base.update(changes)
    return base


@pytest.fixture
def local(tmp_path, monkeypatch):
    folder = tmp_path / "local"
    monkeypatch.setattr(connectome, "LOCAL_DIR", folder)
    return folder


@pytest.fixture
def cortex(tmp_path, local):
    summary = importer.build(region_recipe(tmp_path), out_dir=local)
    return connectome.load_circuit("toy-cortex"), summary


def rate(**settings):
    return ConnectomeParameters(**{"circuit": "toy-cortex", "synapse_threshold": 1, "other_transmitters": "excitatory",
                                   "global_gain": .8, **settings})


def pair(data, a, b):
    k = np.flatnonzero((data.pre == data.ids.index(a)) & (data.post == data.ids.index(b)))
    return data.synapses[k].tolist()


# ----------------------------------------------------------------------------------------------------- importer

def test_importer_writes_format4_with_exact_relative_weights_and_reports_what_it_found(cortex):
    data, summary = cortex
    assert data.version == 4 and data.weight_unit == "relative" and data.body == "none"
    assert data.weight_info["unit"] == "relative" and data.weight_info["direction"] == "undirected"
    assert data.build_threshold is None and data.provenance["build"]["synapse_threshold"] is None
    # Never rounded: the smallest weight keeps its value, and each undirected pair is two directed connections.
    names = [f"{n} {h}" for n, h in (line.split(",")[:2] for line in REGIONS.splitlines()[1:])]
    assert data.provenance["counts"] == {"neurons": 6, "connections": 18, "total_weight": pytest.approx(MATRIX.sum()),
                                         "cell_types": 3}
    assert "synapses" not in data.provenance["counts"] and summary["total_weight"] == pytest.approx(MATRIX.sum())
    ids = {name: str(k + 1) for k, name in enumerate(names)}
    assert pair(data, ids["M lh"], ids["M rh"]) == [2e-8] and pair(data, ids["M rh"], ids["M lh"]) == [2e-8]
    assert data.type_names == ["F", "M", "V"] and sorted(set(data.side)) == ["left", "right"]
    report = data.provenance["import_report"]
    assert report["asymmetry"]["without_the_reverse_connection"] == 0 and report["direction"] == "undirected"
    assert report["self_loops"] == {"count": 0, "weight": 0., "policy": "keep"}
    assert report["weight_range"]["min"] == 2e-8 and report["weight_range"]["max"] == .2
    assert report["weight_range"]["orders_of_magnitude"] == pytest.approx(np.log10(.2 / 2e-8))
    assert report["nodes_without_connections"]["count"] == 0
    listed = {c["name"]: c for c in connectome.list_circuits()}["toy-cortex"]
    assert listed["version"] == 4 and listed["weights"]["quantity"] == "synthetic fibre density"
    text = importer.describe(summary)
    assert "circuit format 4" in text and "not synapse counts" in text and "synapses" not in text.split("not synapse")[0]


def test_both_file_formats_keep_relative_weights_exactly(tmp_path, local):
    for fmt in ("json", "npz"):
        summary = importer.build(region_recipe(tmp_path), out_dir=local, fmt=fmt, name=f"cortex-{fmt}")
        data = CircuitData(Path(summary["path"]))
        expected = MATRIX[MATRIX != 0]
        assert sorted(data.synapses.tolist()) == sorted(expected.tolist())


def test_a_directed_matrix_is_kept_as_it_is_and_its_asymmetry_reported(tmp_path, local):
    matrix = MATRIX.copy()
    matrix[0, 1], matrix[2, 0] = .3, 0.  # V lh → M lh differs from its reverse; F lh → V lh is gone
    recipe = region_recipe(tmp_path, matrix, weights={"unit": "relative", "quantity": "q", "direction": "directed"})
    report = importer.build(recipe, out_dir=local)["report"]
    assert report["asymmetry"]["without_the_reverse_connection"] == 1
    assert report["asymmetry"]["reciprocal_with_a_different_weight"] == 2
    assert report["asymmetry"]["largest_relative_difference"] == pytest.approx(1 / 3)


def test_an_undirected_edge_list_becomes_two_directed_connections_per_pair(tmp_path, local):
    (tmp_path / "list.csv").write_text("a,b,w\nV lh,M lh,0.5\nM lh,F lh,1e-6\nF lh,F lh,0.25\nV rh,V lh,0.1\n")
    recipe = region_recipe(tmp_path, edges={"file": str(tmp_path / "list.csv"), "pre": "a", "post": "b", "weight": "w"})
    summary = importer.build(recipe, out_dir=local)
    data = connectome.load_circuit("toy-cortex")
    assert summary["connections"] == 7 and summary["report"]["self_loops"] == {"count": 1, "weight": .25, "policy": "keep"}
    assert pair(data, "2", "1") == [.5] and pair(data, "3", "2") == [1e-6]
    no_links = summary["report"]["nodes_without_connections"]
    assert no_links == {"count": 2, "examples": ["M rh", "F rh"]}
    (tmp_path / "list.csv").write_text("a,b,w\nV lh,M lh,0.5\nM lh,V lh,0.5\n")
    with pytest.raises(importer.RecipeError, match="both orders"):
        importer.build(recipe, out_dir=local)


@pytest.mark.parametrize("change, message", [
    (dict(matrix=text(MATRIX).replace("0.2,", "nan,", 1)), "not a finite number above 0"),
    (dict(matrix=text(-MATRIX)), "not a finite number above 0"),
    (dict(matrix=text(MATRIX).replace("0.2,", "inf,", 1)), "not a finite number above 0"),
    (dict(matrix=text(MATRIX).replace("0.2,", "x,", 1)), "not a number"),
    (dict(matrix=text(MATRIX[:5, :5])), "the neuron table 6"),
    (dict(matrix=text(MATRIX[:, :5])), "square"),
    (dict(matrix=text(np.triu(MATRIX))), "not symmetric"),
    (dict(weights={"unit": "densities", "quantity": "q"}), "weights.unit"),
    (dict(weights={"unit": "relative"}), "weights.quantity"),
    (dict(weights={"unit": "relative", "quantity": "q", "direction": "both"}), "weights.direction"),
    (dict(weights={"unit": "synapses", "direction": "undirected"}), "Synapse counts take no"),
    (dict(defaults={"body": "fly", "readout_types": ["V"]}), "no body"),
    (dict(defaults={"body": "none", "suggested_parameters": {"dynamics": "spiking"}}), "rate dynamics"),
    (dict(defaults={"body": "none", "suggested_parameters": {"synapse_threshold": 5}}), "synapse_threshold"),
])
def test_the_importer_refuses_bad_relative_weights_with_the_reason(tmp_path, local, change, message):
    with pytest.raises(importer.RecipeError, match=message):
        importer.build(region_recipe(tmp_path, **change), out_dir=local)


def test_synapse_counts_still_refuse_fractions_and_name_format_4(tmp_path, local):
    """A table that claims synapse counts (no weights block) but holds fractions is refused, as before."""
    recipe = region_recipe(tmp_path, weights=None)
    recipe.pop("weights")
    recipe["defaults"] = {"body": "none"}
    with pytest.raises(importer.RecipeError, match="whole synapse counts"):
        importer.build(recipe, out_dir=local)


def test_matlab_tables_and_matrices_are_read_through_struct_and_cell_paths(tmp_path, local):
    import scipy.io
    labels = np.empty((6, 3), dtype=object)
    for k, line in enumerate(REGIONS.splitlines()[1:]):
        name, hemi, lobe = line.split(",")
        labels[k] = [np.array([name]), np.array([hemi]), np.array([lobe + "\r\n"])]  # cells, a trailing line end
    cells = np.empty((1, 2), dtype=object)
    cells[0, 0], cells[0, 1] = MATRIX, labels
    scipy.io.savemat(tmp_path / "c.mat", {"S": {"Matrices": cells, "Readme": "test"}})
    spec = {"file": str(tmp_path / "c.mat"), "format": "mat"}
    recipe = region_recipe(tmp_path, edges={**spec, "layout": "matrix", "labels": "order", "variable": ["S", "Matrices", [0, 0]]})
    recipe["neurons"] = {**recipe["neurons"], **spec, "variable": ["S", "Matrices", [0, 1]], "columns": ["name", "hemi", "lobe"]}
    importer.build(recipe, out_dir=local)
    data = connectome.load_circuit("toy-cortex")
    assert sorted(set(data.super_class)) == ["central", "frontal", "occipital"]  # stripped
    assert data.provenance["counts"]["connections"] == 18
    for variable, message in ((["T"], "nothing at"), (["S", "Nope"], "nothing at"), (["S", "Matrices", [0, 9]], "nothing at")):
        bad = {**recipe, "edges": {**recipe["edges"], "variable": variable}}
        with pytest.raises(importer.RecipeError, match=message):
            importer.build(bad, out_dir=local)
    with pytest.raises(importer.RecipeError, match="columns"):
        importer.build({**recipe, "neurons": {**recipe["neurons"], "columns": ["name", "hemi"]}}, out_dir=local)


# ------------------------------------------------------------------------------------------------------- loader

def test_the_loader_never_takes_a_density_for_a_synapse_count(cortex, tmp_path):
    _, summary = cortex
    payload = json.loads(Path(summary["path"]).read_text())

    def load(changed):
        path = tmp_path / "edited.json"
        path.write_text(json.dumps(changed))
        return CircuitData(path)
    # Format 3 holding fractions, or declaring relative weights, is refused and points to format 4.
    with pytest.raises(ValueError, match="format 4"):
        load({**payload, "version": 3})
    whole = {**payload, "version": 3, "edges": {**payload["edges"], "synapses": [1] * 18}}
    with pytest.raises(ValueError, match="format 4"):
        load(whole)
    for weights, message in (({"unit": "synapses"}, "declares relative weights"), ({"unit": "relative"}, "quantity"),
                             (None, "declares relative weights")):
        with pytest.raises(ValueError, match=message):
            load({**payload, "weights": weights})
    with pytest.raises(ValueError, match="has no body"):
        load({**payload, "defaults": {**payload["defaults"], "body": "fly", "readout_types": ["V"]}})
    for value in (0, -1e-3, float("nan")):
        with pytest.raises(ValueError, match="finite numbers above 0"):
            load({**payload, "edges": {**payload["edges"], "synapses": [value] + payload["edges"]["synapses"][1:]}})
    # Weights below 1 are fine in format 4, which formats 1 to 3 refuse.
    assert load(payload).synapses.min() == 2e-8


# ------------------------------------------------------------------------------------------------ the dynamics

def test_relative_weights_are_scaled_so_the_gain_is_the_couplings_spectral_radius(cortex):
    data, _ = cortex
    for gain in (.3, .8, 1.):
        model = ConnectomeCircuit(rate(global_gain=gain), open_loop=True)
        rho = float(np.abs(np.linalg.eigvals(abs(model.W).toarray())).max())
        assert rho == pytest.approx(gain, rel=1e-12) and model.weight_scale["rule"] == "spectral radius"
    described = model.description()
    assert "/ rho" in described["equation"] and described["weights"]["label"].startswith("data-derived relative weights")
    # The same wiring with every weight a million times larger computes exactly the same: the unit drops out.
    result = toolkit.open_loop(rate(), [{"name": "M", "mode": "silence"}], [("V", "left", .5)], ms=300)
    assert result["weights"]["coupling_spectral_radius"] == .8
    assert result["labels"]["weights"].startswith("data-derived relative weights")
    assert "not a neural-mass model" in result["labels"]["dynamics"]
    assert result["counts"]["excluded_below_threshold"] == 0


def test_the_weight_unit_drops_out_of_the_dynamics(tmp_path, local):
    importer.build(region_recipe(tmp_path), out_dir=local, name="cortex-a")
    importer.build(region_recipe(tmp_path, MATRIX * 1e6), out_dir=local, name="cortex-b")
    rows = {}
    for name in ("cortex-a", "cortex-b"):
        p = rate(circuit=name)
        rows[name] = {r["cell_type"]: (r["baseline"], r["manipulated"])
                      for r in toolkit.open_loop(p, [{"name": "F", "mode": "silence"}], [("V", "both", .5)])["rows"]}
    for t in rows["cortex-a"]:
        assert rows["cortex-a"][t] == pytest.approx(rows["cortex-b"][t], rel=1e-9, abs=1e-15)


def test_below_gain_1_the_rates_settle_and_spread_from_the_driven_region(cortex):
    p = rate()
    short = toolkit.open_loop(p, None, [("V", "left", .5)], ms=1000, average_ms=50)
    long = toolkit.open_loop(p, None, [("V", "left", .5)], ms=3000, average_ms=50)
    a = {r["cell_type"]: (r["baseline"], r["change_left"]) for r in short["rows"]}
    b = {r["cell_type"]: (r["baseline"], r["change_left"]) for r in long["rows"]}
    for t in a:  # settled: the slowest mode decays with tau / (1 − 0.8) = 100 ms, so e^-9.5 is left after 1 s
        assert a[t][0] == pytest.approx(b[t][0], rel=1e-3)
    assert a["V"][0] > a["M"][0] > a["F"][0] > 0
    assert max(v for v, _ in a.values()) < 1  # below the rate ceiling


def test_a_relative_circuit_without_cycles_is_scaled_by_its_largest_in_strength(tmp_path, local):
    (tmp_path / "list.csv").write_text("a,b,w\nV lh,M lh,0.5\nM lh,F lh,0.25\nV rh,F lh,0.5\n")
    recipe = region_recipe(tmp_path, edges={"file": str(tmp_path / "list.csv"), "pre": "a", "post": "b", "weight": "w"},
                           weights={"unit": "relative", "quantity": "q", "direction": "directed"})
    importer.build(recipe, out_dir=local)
    model = ConnectomeCircuit(rate(), open_loop=True)
    assert model.weight_scale["rule"] == "largest in-strength" and model.weight_scale["value"] == .75


def test_self_connections_count_in_the_spectral_radius(tmp_path, local):
    importer.build(region_recipe(tmp_path, MATRIX + np.eye(6) * .4), out_dir=local)
    model = ConnectomeCircuit(rate(), open_loop=True)
    assert len(model.data.synapses) == 24
    assert float(np.abs(np.linalg.eigvals(model.W.toarray())).max()) == pytest.approx(.8, rel=1e-12)


# ------------------------------------------------------------------------- every consumer: handle or refuse

def test_spiking_dynamics_and_synapse_thresholds_are_refused_by_name(cortex):
    data, _ = cortex
    for settings, message in ((dict(dynamics="spiking"), "spiking dynamics cannot run"),
                              (dict(synapse_threshold=5), "synapse threshold of 5 has no meaning"),
                              (dict(synapse_threshold=2), "synapse threshold of 2")):
        p = rate(**settings)
        with pytest.raises(ValueError, match=message):
            ConnectomeCircuit(p, open_loop=True)
        with pytest.raises(ValueError, match=message):
            toolkit.open_loop(p, None, [("V", "both", .5)])
        with pytest.raises(ValueError, match=message):
            toolkit.open_loop_scan(p, ["F"], [("V", "both", .5)])
        with pytest.raises(ValueError, match=message):
            nulls.plan(p, ["degree"], 1, scores=(nulls.open_loop_score(["F"], [("V", "both", .5)]),))
        if "synapse_threshold" in settings:
            with pytest.raises(ValueError, match=message):
                connectome.circuit_summary(p)
            with pytest.raises(ValueError, match=message):
                connectome.trace_paths(p, "V", "F")
            with pytest.raises(ValueError, match="has no meaning"):
                toolkit.sign_coverage("toy-cortex", 5)
            with pytest.raises(ValueError, match=message):
                nulls.preservation(data, nulls.draw(data, "degree", 0, rate()), p)
    # A live parameter edit to spiking is refused before anything changes.
    model = ConnectomeCircuit(rate(), open_loop=True)
    with pytest.raises(ValueError, match="spiking"):
        model.configure(rate(dynamics="spiking"))
    assert model.parameters.dynamics == "rate" and model.spiking is None


def test_the_fly_body_and_turn_analyses_refuse_a_region_level_circuit(cortex):
    p = rate()
    with pytest.raises(ValueError, match="no steering readout and no body"):
        ConnectomeCircuit(p)
    with pytest.raises(ValueError, match="no steering readout and no body"):
        toolkit.hold(p, .5, .5)
    with pytest.raises(ValueError, match="no steering readout and no body"):
        toolkit.ablation_scan(p)
    with pytest.raises(ValueError, match="no steering readout and no body"):
        p.check_against_circuit()


def test_the_explorer_shows_weights_never_synapse_counts(cortex):
    graph = explore.load_graph("toy-cortex")
    for call in (lambda: explore.partners(graph, "V"), lambda: explore.paths(graph, "V", "F"),
                 lambda: explore.influence(graph, "V", threshold=3)):
        with pytest.raises(explore.ExploreError, match="has relative weights.*threshold of [35]"):
            call()
    up = explore.partners(graph, "M", "upstream", threshold=1, other_transmitters="excitatory")
    assert up["total_synapses"] is None and up["total_weight"] == pytest.approx(.2 + .1 + 2e-8 + .2 + .1 + 2e-8)
    assert all(r["synapses"] is None and r["weight"] > 0 for r in up["rows"])
    assert up["rows"][0]["cell_type"] in ("V", "F") and "relative weights" in up["rule"]
    tiny = next(r for r in explore.partners(graph, "M", group="neuron", threshold=1)["rows"] if r["cell_type"] == "M")
    assert tiny["weight"] == 2e-8  # never truncated to 0
    route = explore.paths(graph, "V", "F", threshold=1, other_transmitters="excitatory")
    assert route["paths"][0]["edges"][0]["synapses"] is None and route["paths"][0]["edges"][0]["weight"] > 0
    reach = explore.influence(graph, "V", threshold=1, other_transmitters="excitatory")
    assert reach["rows"] and "relative weights of every connection" in reach["rule"]
    trace = connectome.trace_paths(rate(), "V", "F")
    assert trace["paths"] and "relative weight" in trace["rule"]


def test_the_circuit_view_and_sign_coverage_sum_weights_without_rounding(cortex):
    view = connectome.circuit_summary(rate())
    assert view["weights"]["note"].startswith("the synapses fields hold sums of relative weights")
    assert min(view["edges"]["synapses"]) == pytest.approx(2 * 2e-8)  # M → M across sides, both directions
    coverage = toolkit.sign_coverage("toy-cortex")
    total = coverage["rows"][-1]
    assert "synapses" not in total and total["weight"] == pytest.approx(MATRIX.sum())
    assert total["weight_signed"] == 0 and coverage["weights"]["unit"] == "relative"


# ----------------------------------------------------------------------------------------------------- nulls

def test_every_null_family_keeps_what_it_claims_on_relative_weights(cortex):
    data, _ = cortex
    p = rate(input_types=["V"])
    for family in nulls.FAMILIES:
        d = nulls.draw(data, family, 1, p)
        report = nulls.preservation(data, d, p)
        assert report["ok"], (family, report["violations"])
        assert sorted(d.synapses.tolist()) == sorted(data.synapses.tolist())  # the same weights, moved
        assert "synapse counts" not in report["description"]
    binned = nulls.draw(data, "strength", 1, p)
    report = nulls.preservation(data, binned, p)
    assert "in_strength" not in report["claims"] and "in_degree_by_weight_bin" in report["claims"]
    assert report["weight_bins"]["bins"] == nulls.STRENGTH_BINS and len(report["weight_bins"]["edges"]) == 11
    assert binned.settings["weight_bins"] == nulls.STRENGTH_BINS
    assert "weight bin" in report["description"] and report["properties"]["in_degree_by_weight_bin"]


def test_the_binned_strength_null_moves_connections_that_grouping_by_equal_weight_would_leave(tmp_path, local):
    rng = np.random.default_rng(0)
    n = 30
    upper = np.triu(rng.random((n, n)) < .3, 1) * rng.lognormal(-5, 2, (n, n))
    matrix = upper + upper.T  # every weight distinct
    regions = "name,hemi,lobe\n" + "".join(f"R{k // 2},{'lh' if k % 2 == 0 else 'rh'},x\n" for k in range(n))
    importer.build(region_recipe(tmp_path, matrix, regions), out_dir=local)
    data = connectome.load_circuit("toy-cortex")
    d = nulls.draw(data, "strength", 0, rate())
    report = nulls.preservation(data, d, rate())
    assert report["ok"] and report["pairs_retained"] < .9
    assert report["strength_change"]["in"]["changed"] > 0  # input weight is not kept, and the report says how far it moved


def test_nulls_on_a_complete_graph_report_draws_that_could_not_move(tmp_path, local):
    n = 8
    matrix = np.ones((n, n)) - np.eye(n)
    matrix *= np.arange(1, n + 1)[:, None] * np.arange(1, n + 1)[None, :] / 10
    regions = "name,hemi,lobe\n" + "".join(f"R{k // 2},{'lh' if k % 2 == 0 else 'rh'},x\n" for k in range(n))
    importer.build(region_recipe(tmp_path, matrix, regions), out_dir=local)
    data = connectome.load_circuit("toy-cortex")
    spec = nulls.open_loop_score(["R1"], [("R0", "both", .5)])
    rows = nulls.run(rate(), ["weights", "degree", "erdos-renyi"], draws=2, scores=(spec,))
    assert all(r["error"] is None for r in rows)
    comparison = nulls.compare(rows)
    found = {f["family"]: f for f in comparison["families"]}
    # Degree draws keep every pair (nothing else is free) and can only move weights among a node's own outputs.
    degree = [r for r in rows if r["family"] == "degree"]
    assert all(r["pairs_retained"] == 1 for r in degree) and found["degree"]["groups_restored"] > 0
    assert found["degree"]["draws_same_as_measured"] == sum(r["same_as_measured"] for r in degree)
    assert found["erdos-renyi"]["draws_same_as_measured"] == 0  # the same pairs, weights moved
    assert found["weights"]["draws_same_as_measured"] == 0
    assert all(r.get("weight_unit") == "relative" for r in rows if r["family"] != "real")
    assert len(data.synapses) == n * (n - 1)


def test_a_relative_null_draw_saves_and_loads_as_format_4(cortex, tmp_path):
    data, _ = cortex
    d = nulls.draw(data, "degree", 2, rate())
    path = nulls.write_draw(data, d, tmp_path / "draws")
    loaded = CircuitData(path)
    assert loaded.version == 4 and loaded.weight_unit == "relative"
    assert sorted(loaded.synapses.tolist()) == sorted(data.synapses.tolist())
    header = json.loads(path.read_text())["provenance"]["null_draw"]
    assert "in_strength" not in header["claims"] and "synapse" not in header["description"]
    assert loaded.provenance["null_draw"]["label"].startswith("null model")


def test_the_comparison_splits_wiring_and_weight_placement_with_the_binned_label(cortex):
    spec = nulls.open_loop_score(["F"], [("V", "both", .5)])
    comparison = nulls.compare(nulls.run(rate(), ["weights", "degree", "strength"], draws=2, scores=(spec,)))
    parts = comparison["wiring_vs_weight_placement"]["fixed"]["open_loop.activity.F"]
    assert set(parts) == {"weight_placement", "wiring", "wiring_keeping_in_degree_per_weight_bin"}


def _whole_then_fractions(tmp_path, local, later):
    """A directed 60-node format-4 circuit whose first 1,500 weights are whole numbers 1 to 49. Later ones are "half"
    (each gets 0.5 more) or "small" (0.25, below 1)."""
    n, rng = 60, np.random.default_rng(0)
    matrix = np.zeros((n, n))
    a, b = np.nonzero(~np.eye(n, dtype=bool))
    matrix[a, b] = rng.integers(1, 50, a.size).astype(float)
    matrix[a[1500:], b[1500:]] = matrix[a[1500:], b[1500:]] + .5 if later == "half" else .25
    regions = "name,hemi,lobe\n" + "".join(f"R{k // 2},{'lh' if k % 2 == 0 else 'rh'},x\n" for k in range(n))
    recipe = region_recipe(tmp_path, matrix, regions, weights={"unit": "relative", "quantity": "q", "direction": "directed"})
    importer.build(recipe, out_dir=local)
    return connectome.load_circuit("toy-cortex")


@pytest.mark.parametrize("later", ["half", "small"])
def test_a_saved_null_draw_keeps_every_relative_weight_exactly(tmp_path, local, later):
    """Review: the number type of a draw file was chosen from its first 1,000 weights, so later halves were truncated
    (and weights below 1 became 0). It now follows the weight kind and every weight."""
    data = _whole_then_fractions(tmp_path, local, later)
    assert data.synapses[:1000].tolist() == np.round(data.synapses[:1000]).tolist()  # whole at first
    d = nulls.draw(data, "weights", 0, rate())
    loaded = CircuitData(nulls.write_draw(data, d, tmp_path / "draws"))
    assert loaded.synapses.tolist() == d.synapses.tolist()
    spec = nulls.open_loop_score(["R5"], [("R0", "both", .5)])
    row = nulls.run(rate(), ["weights"], draws=1, scores=(spec,))[1]
    good = tmp_path / "good"
    exact = nulls.write_draw(data, nulls.draw(data, "weights", 0, rate()), good)
    assert row["score.open_loop.activity.R5"] == nulls.open_loop_scores(rate(), exact, spec)["open_loop.activity.R5"]


# Draw files of the committed fly circuit, written by main's code at 865ad2e: they must not change by one byte.
FLY_DRAWS = {"weights": "3df5c5eb64b11465", "strength": "789ec1dbacc98f49", "degree": "e391452eb5f11ff7"}


def test_draw_files_of_synapse_count_circuits_are_byte_identical_to_mains(tmp_path, monkeypatch):
    # A draw file names the version that wrote it, so the bytes are compared at the version those hashes were made by.
    import digitalfly
    monkeypatch.setattr(digitalfly, "__version__", "0.7.0")
    data = connectome.load_circuit("fafb783-dna02")
    for family, expected in FLY_DRAWS.items():
        path = nulls.write_draw(data, nulls.draw(data, family, 3, ConnectomeParameters(circuit=data.key)), tmp_path)
        assert hashlib.sha256(path.read_bytes()).hexdigest()[:16] == expected, family


def _graph(n, pre, post, weight):
    from types import SimpleNamespace
    return SimpleNamespace(ids=list(range(n)), pre=np.asarray(pre), post=np.asarray(post),
                           synapses=np.asarray(weight, dtype=np.float64))


def test_a_large_graph_without_a_cycle_is_recognised_at_any_size():
    """Review: above 2,000 nodes ARPACK returned noise for a nilpotent matrix (a 2,100-node chain gave 0.387)."""
    rng = np.random.default_rng(1)
    n = 2100
    chain = _graph(n, np.arange(n - 1), np.arange(1, n), rng.random(n - 1) + .1)
    scale = connectome.relative_scale(chain, np.ones(n - 1, dtype=bool))
    assert scale["rule"] == "largest in-strength" and scale["value"] == chain.synapses.max()
    n = 2500
    a, b = rng.integers(0, n, 20_000), rng.integers(0, n, 20_000)
    keep = a < b  # edges go from lower to higher index: no cycle
    dag = _graph(n, a[keep], b[keep], rng.random(int(keep.sum())) + .01)
    assert connectome.relative_scale(dag, np.ones(int(keep.sum()), dtype=bool))["rule"] == "largest in-strength"
    assert connectome.perron_root(sparse.csr_matrix((dag.synapses, (dag.post, dag.pre)), shape=(n, n)))["value"] == 0


def test_the_spectral_radius_of_a_large_graph_is_exact_or_says_how_far_it_may_be():
    rng = np.random.default_rng(2)
    n = 2100
    weights = rng.random(n) + .5
    ring = sparse.csr_matrix((weights, (np.r_[1:n, 0], np.arange(n))), shape=(n, n))  # a directed cycle
    root = connectome.perron_root(ring)
    true = float(np.exp(np.log(weights).mean()))  # a cycle's spectral radius is the geometric mean of its weights
    assert root["cycles"] and abs(root["value"] - true) <= max(root["relative_bound"], 1e-12) * true
    if root["relative_bound"] > connectome.PERRON["tolerance"]:
        assert "did not converge" in root["method"]
    a, b = rng.integers(0, n, 40_000), rng.integers(0, n, 40_000)
    dense = sparse.csr_matrix((rng.random(a.size), (a, b)), shape=(n, n))
    root = connectome.perron_root(dense)
    assert root["method"].startswith("power iteration with") and root["relative_bound"] <= connectome.PERRON["tolerance"]
    assert root["value"] == pytest.approx(float(np.abs(np.linalg.eigvals(dense.toarray())).max()), rel=1e-11)


THREADS = """import json, sys
sys.path.insert(0, {src!r})
import numpy as np
from types import SimpleNamespace
from digitalfly.neural import connectome
rng = np.random.default_rng(3)
n = 448
upper = np.triu(rng.random((n, n)) < .05, 1) * rng.lognormal(-6, 2, (n, n))
matrix = upper + upper.T
pre, post = np.nonzero(matrix)
graph = SimpleNamespace(ids=list(range(n)), pre=pre, post=post, synapses=matrix[pre, post])
print(json.dumps([repr(connectome.relative_scale(graph, np.ones(pre.size, dtype=bool))["value"]),
                  repr(float(np.abs(np.linalg.eigvals(matrix)).max()))]))
"""


def test_the_spectral_radius_does_not_depend_on_the_number_of_threads(tmp_path):
    """Review: dense eigenvalues moved in the last bits between 1 and 4 BLAS threads at 219 regions and more, and null
    workers get cpu_count // workers threads. The scale now uses serial sparse arithmetic only."""
    import os
    import subprocess
    import sys
    script = tmp_path / "threads.py"
    script.write_text(THREADS.format(src=str(ROOT / "backend/src")))
    found = []
    for threads in ("1", "4"):
        env = {**os.environ, **{v: threads for v in toolkit.THREAD_VARIABLES}}
        done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, env=env, timeout=300)
        assert done.returncode == 0, done.stderr
        found.append(json.loads(done.stdout))
    assert found[0][0] == found[1][0]  # the scale, to the last bit
    assert float(found[0][0]) == pytest.approx(float(found[0][1]), rel=1e-11)  # and the same number as LAPACK's


def test_null_comparisons_record_the_scale_of_every_wiring(cortex):
    spec = nulls.open_loop_score(["F"], [("V", "both", .5)])
    rows = nulls.run(rate(), ["degree"], draws=2, scores=(spec,))
    assert rows[0]["family"] == "real" and rows[0]["weight_scale_rule"] == "spectral radius"
    assert all(r["weight_scale"] > 0 for r in rows)
    assert rows[0]["weight_scale"] == ConnectomeCircuit(rate(), open_loop=True).weight_scale["value"]


def test_weights_too_large_to_sum_are_refused_with_a_sentence(tmp_path, local, cortex):
    with pytest.raises(importer.RecipeError, match="Divide every weight by one constant"):
        importer.build(region_recipe(tmp_path, MATRIX * 1e308), out_dir=local, name="huge")
    _, summary = cortex
    payload = json.loads(Path(summary["path"]).read_text())
    payload["edges"]["synapses"] = [1e308] * len(payload["edges"]["synapses"])
    (tmp_path / "huge.json").write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="cannot be computed"):
        CircuitData(tmp_path / "huge.json")


# ------------------------------------------------------------------------------------------------- the app API

def test_the_app_api_checks_a_relative_circuit_before_queueing(cortex):
    def resolve(**body):
        return experiments.resolve_parameters(experiments.OpenLoopRequest(circuit="toy-cortex", **body))
    with pytest.raises(experiments.Refused, match="synapse threshold of 5.*suggested parameters"):
        resolve(drive=[{"cell_type": "V", "value": .5}])
    with pytest.raises(experiments.Refused, match="spiking"):
        resolve(suggested=True, parameters={"dynamics": "spiking"})
    p, data, _ = resolve(suggested=True)
    assert p.synapse_threshold == 1 and p.global_gain == .8 and data.weight_unit == "relative"
    experiments._check_spreads(p, data)
    with pytest.raises(experiments.Refused, match="excluded by its sign rule"):
        experiments._check_spreads(p.model_copy(update={"other_transmitters": "excluded"}), data)


def test_the_app_runs_experiments_on_a_relative_circuit_and_refuses_what_counts_synapses(client, folders, tmp_path):
    """Through the running app: the circuit list, an open-loop job and a shuffled-wiring job on a format-4 circuit,
    and refusals before anything is queued."""
    work = tmp_path / "cortex-tables"
    work.mkdir()
    importer.build(region_recipe(work), out_dir=folders["local"])
    listed = {c["name"]: c for c in client.get("/api/connectome/circuits").json()["circuits"]}["toy-cortex"]
    assert listed["version"] == 4 and listed["weights"]["unit"] == "relative"
    # The Explorer's graph list says which graphs have relative weights, and only those.
    graphs = {g["key"]: g for g in client.get("/api/explore/graphs").json()["graphs"]}
    assert graphs["toy-cortex"]["weights"]["unit"] == "relative" and "weights" not in graphs["mini-brain"]
    for kind, query in (("partners", {"query": "M"}), ("paths", {"source": "V", "target": "F"}),
                        ("influence", {"query": "V"})):
        answer = client.get(f"/api/explore/{kind}", params={"graph": "toy-cortex", "threshold": 1, **query}).json()
        assert answer["weights"]["unit"] == "relative", kind
        assert "synapse" not in answer["rule"].lower(), kind
    body = {"circuit": "toy-cortex", "suggested": True, "drive": [{"cell_type": "V", "side": "left", "value": .5}],
            "manipulations": [{"name": "M", "mode": "silence"}], "measure": ["F", "M"], "ms": 400}
    job = follow(client, start(client, "/api/experiments/open-loop", body)["job"])
    assert job["status"] == "done", job
    detail = client.get(f"/api/reports/{job['result']['report']}").json()
    assert detail["summary"]["weights"]["coupling_spectral_radius"] == .8
    direct = toolkit.open_loop(rate(), [{"name": "M", "mode": "silence"}], [("V", "left", .5)], ["F", "M"], ms=400)
    assert {r["cell_type"]: r["change"] for r in detail["summary"]["rows"]}["F"] == \
        pytest.approx({r["cell_type"]: r["change"] for r in direct["rows"]}["F"], abs=1e-12)
    nulls_body = {"circuit": "toy-cortex", "suggested": True, "families": ["weights", "strength"], "draws": 2,
                  "open_loop": {"drive": [{"cell_type": "V", "value": .5}], "measure": ["F"]}}
    job = follow(client, start(client, "/api/experiments/nulls", nulls_body)["job"])
    assert job["status"] == "done", job
    for path, request, message in (
            ("/api/experiments/open-loop", {**body, "suggested": False}, "synapse threshold of 5"),
            ("/api/experiments/open-loop", {**body, "parameters": {"dynamics": "spiking"}}, "spiking dynamics cannot run"),
            ("/api/experiments/open-loop-scan", {"circuit": "toy-cortex", "suggested": True, "target": ["F"],
                                                 "parameters": {"synapse_threshold": 3}}, "synapse threshold of 3"),
            ("/api/experiments/nulls", {**nulls_body, "parameters": {"dynamics": "spiking"}}, "spiking")):
        assert message in refused(client, path, request)


def test_the_command_lines_import_and_explore_a_relative_matrix(tmp_path, local, monkeypatch, capsys):
    import sys
    from test_open_brain import _script
    rows = REGIONS.splitlines()
    (tmp_path / "regions.csv").write_text("id,name,side,lobe\n" + "".join(
        f"{k + 1},{line.replace(',lh,', ',left,').replace(',rh,', ',right,')}\n" for k, line in enumerate(rows[1:])))
    (tmp_path / "matrix.csv").write_text(text(MATRIX))
    flags = ["table", "--name", "toy-cortex", "--neurons", str(tmp_path / "regions.csv"), "--edges",
             str(tmp_path / "matrix.csv"), "--edge-layout", "matrix", "--matrix-labels", "order", "--id-column", "id",
             "--cell-type-column", "name", "--side-column", "side", "--super-class-column", "lobe",
             "--relative", "synthetic fibre density", "--undirected", "--species", "Synthetic animal", "--dataset",
             "synthetic", "--release", "test", "--coverage", "six regions", "--license", "CC0 1.0", "--citation",
             "A test fixture.", "--out-dir", str(local)]
    _script("import_connectome").main(flags)
    assert "circuit format 4" in capsys.readouterr().out
    assert connectome.load_circuit("toy-cortex").weight_unit == "relative"
    with pytest.raises(SystemExit, match="--undirected applies"):
        _script("import_connectome").main([f for f in flags if f not in ("--relative", "synthetic fibre density")])
    cli = _script("toolkit")
    for argv, expected in ((["partners", "--graph", "toy-cortex", "--query", "M", "--threshold", "1"], "| Weight |"),
                           (["route", "--graph", "toy-cortex", "--source", "V", "--target", "F", "--threshold", "1"],
                            "relative weights"),
                           (["sign-coverage", "toy-cortex"], "Weight signed"),
                           (["open-loop", "--set", "circuit=toy-cortex", "--set", "synapse_threshold=1", "--set",
                             "global_gain=0.8", "--set", "other_transmitters=excitatory", "--drive", "V=0.5"], "| F |")):
        monkeypatch.setattr(sys, "argv", ["toolkit.py", *argv, "--out", str(tmp_path / argv[0])])
        cli.main()
        assert expected in capsys.readouterr().out, argv


# ------------------------------------------------------------------------- the downloaded human connectome

HUMAN = importer.CACHE / "shafiei2019" / "Consensus_Connectomes.mat"


def test_the_committed_human_recipe_and_its_download_record_agree():
    recipe = importer.check_recipe(importer.load_recipe("human-shafiei2019-dk68"))
    record = importer.downloads()["shafiei2019-consensus"]
    assert recipe["sources"] == ["shafiei2019-consensus"] and recipe["license"] == "CC BY 4.0"
    assert record["bytes"] == 10738481 and len(record["sha256"]) == 64 and "CC BY 4.0" in record["license"]
    assert recipe["weights"]["unit"] == "relative" and recipe["defaults"]["body"] == "none"


@pytest.mark.skipif(not HUMAN.is_file(), reason="the Shafiei et al. consensus connectome is not downloaded "
                                                "(scripts/import_connectome.py build human-shafiei2019-dk68 --fetch)")
def test_the_human_consensus_connectome_imports_and_runs_open_loop(tmp_path, local):
    assert not importer.verify_file(HUMAN, importer.downloads()["shafiei2019-consensus"])
    summary = importer.build(importer.load_recipe("human-shafiei2019-dk68"), out_dir=local)
    assert summary["neurons"] == 68 and summary["connections"] == 1282 and summary["cell_types"] == 34
    report = summary["report"]
    assert report["asymmetry"]["without_the_reverse_connection"] == 0 and report["self_loops"]["count"] == 0
    data = connectome.load_circuit("human-shafiei2019-dk68")
    assert set(data.side) == {"left", "right"} and "visual" in set(data.super_class)
    p = ConnectomeParameters(circuit=data.key, **data.defaults["suggested_parameters"])
    result = toolkit.open_loop(p, None, [("pericalcarine", "both", .5)], ms=500)
    top = [r["cell_type"] for r in result["rows"][:3]]
    assert top[0] == "pericalcarine" and "cuneus" in top


# ---------------------------------------------------------------------------- replay safety: formats 1 to 3

def _hash(value) -> str:
    text = json.dumps(value, sort_keys=True, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def fingerprints() -> dict:
    """Analyses of the committed fly circuit whose numbers and texts must not move. The pinned values below were
    computed with main's code at 865ad2e, before format 4 existed."""
    out, name = {}, "fafb783-dna02"
    d = connectome.load_circuit(name)
    types = d.type_names
    p = ConnectomeParameters(circuit=name, other_transmitters="excitatory", synapse_threshold=1, global_gain=.002)
    drive = [(types[0], "both", .5), (types[3], "both", .3)]
    out["open_loop"] = _hash(toolkit.open_loop(p, [{"name": types[1], "mode": "silence"}], drive, ms=200, average_ms=50))
    out["sign_coverage"] = _hash(toolkit.sign_coverage(name, 1))
    g = explore.load_graph(name)
    for threshold in (1, 5):
        out[f"partners.{threshold}"] = _hash(explore.partners(g, str(types[0]), "downstream", threshold=threshold,
                                                              other_transmitters="excitatory"))
        out[f"paths.{threshold}"] = _hash(explore.paths(g, str(types[0]), str(types[-1]), threshold=threshold,
                                                        other_transmitters="excitatory"))
        out[f"influence.{threshold}"] = _hash(explore.influence(g, str(types[0]), threshold=threshold,
                                                                other_transmitters="excitatory"))
    for family in ("weights", "strength", "cell-type-sign"):
        draw = nulls.draw(d, family, 3, p)
        out[f"null.{family}"] = _hash([draw.pre, draw.post, draw.synapses, draw.repair, draw.settings,
                                       nulls.preservation(d, draw, p)])
    out["circuit_summary"] = _hash(connectome.circuit_summary(ConnectomeParameters(circuit=name)))
    model = ConnectomeCircuit(ConnectomeParameters(circuit=name))
    out["description"] = _hash(model.description())
    out["hold"] = _hash(toolkit.hold(ConnectomeParameters(circuit=name), .3, .7, 200))
    return out


# Main at 865ad2e, before format 4. Influence uses LAPACK eigenvalues and a sparse LU solve, whose last bits may differ
# between platforms, so it is compared with main's code on this computer only (docs/CONNECTOMES.md), not pinned here.
PINNED = {
    "open_loop": "5342439001261cc4", "sign_coverage": "e92e26947c5da7a3",
    "partners.1": "a1966b69316bd60f", "partners.5": "c2e0ba9fe87d334b", "paths.1": "eac17e3ac5e7eca3",
    "paths.5": "2eae19f819d8fca9", "influence.1": None, "influence.5": None,
    "null.weights": "d535177ce77dfb28", "null.strength": "ee3b3cca5b187360", "null.cell-type-sign": "d34d3fbc6fce2f26",
    "circuit_summary": "8db6e3017321b9b7", "description": "efd8df227364d671", "hold": "e6902078295924cf",
}


def test_formats_1_to_3_compute_exactly_as_on_main():
    found = fingerprints()
    for key, value in PINNED.items():
        if value is not None:
            assert found[key] == value, key
