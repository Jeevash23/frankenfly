"""Circuit format 3 and the generic importer: any wiring table as a brain, signs from the file, and circuits without a
body that run open loop only. A small synthetic "brain" is imported from CSV tables; nothing here needs the network
or the larval download (the larva test skips without it)."""
import io
import sys
import json
import zipfile
from pathlib import Path
import numpy as np
import pytest
from digitalfly import explore, scorecard, toolkit
from digitalfly.api.models import CellTypeIntervention, ConnectomeParameters, Interventions, RunConfig
from digitalfly.data import importer
from digitalfly.neural import connectome
from digitalfly.neural.connectome import CircuitData, ConnectomeCircuit, circuit_summary, list_circuits, transmitter_signs

ROOT = Path(__file__).resolve().parents[2]

# A synthetic two-sided brain (not biological data). Sensors excite InterB; InterB excites OutD and InhC, InhC inhibits
# OutD, as long as glutamate counts as excitatory (a mammal-style rule). Under the fly rule glutamate inhibits.
NEURONS = """id,type,side,class,nt
11,SensA,L,sensory,acetylcholine
12,SensA,R,sensory,acetylcholine
21,InterB,L,inter,Glutamate
22,InterB,R,inter,glutamate
31,InhC,L,inter,gaba
32,InhC,R,inter,gaba
41,OutD,L,output,acetylcholine
42,OutD,R,output,acetylcholine
"""
EDGES = """pre,post,syn
11,21,10
12,22,10
21,41,8
22,42,8
31,41,6
32,42,6
21,31,3
22,32,3
11,21,2
41,41,1
"""
MAMMAL = {"basis": "transmitter", "text": "Assumed for this test: glutamate excites, as in mammalian cortex.",
          "table": {"acetylcholine": 1, "glutamate": 1, "gaba": -1}}


def recipe(tmp_path, neurons=NEURONS, edges=EDGES, neuron_spec=None, edge_spec=None, **changes):
    """A recipe for the synthetic tables (`neurons`, `edges` are their text); `neuron_spec` and `edge_spec` update
    the column mapping (None values remove a key); other keyword arguments replace top-level recipe keys."""
    (tmp_path / "neurons.csv").write_text(neurons)
    (tmp_path / "edges.csv").write_text(edges)
    base = {"format": importer.RECIPE_FORMAT, "version": 1, "name": "mini-brain", "title": "Synthetic mini brain",
            "species": "Synthetic animal", "specimen": "none: a test fixture", "dataset": "synthetic",
            "release": "test", "coverage": "eight neurons", "license": "CC0 1.0",
            "citations": ["A test fixture, not biological data."],
            "neurons": {"file": str(tmp_path / "neurons.csv"), "id": "id", "cell_type": "type", "side": "side",
                        "side_values": {"L": "left", "R": "right"}, "super_class": "class", "transmitter": "nt"},
            "edges": {"file": str(tmp_path / "edges.csv"), "pre": "pre", "post": "post", "weight": "syn"},
            "signs": MAMMAL, "defaults": {"body": "none", "input": {"super_class": "sensory"}}}
    for key, spec in (("neurons", neuron_spec), ("edges", edge_spec)):
        base[key] = {k: v for k, v in {**base[key], **(spec or {})}.items() if v is not None}
    for key, value in changes.items():
        if value is None:
            base.pop(key, None)
        else:
            base[key] = value
    return base


@pytest.fixture
def local(tmp_path, monkeypatch):
    folder = tmp_path / "local"
    monkeypatch.setattr(connectome, "LOCAL_DIR", folder)
    return folder


@pytest.fixture
def mini(tmp_path, local):
    summary = importer.build(recipe(tmp_path), out_dir=local)
    return connectome.load_circuit("mini-brain"), summary


def parameters(**settings):
    return ConnectomeParameters(circuit="mini-brain", global_gain=.05, synapse_threshold=1, **settings)


# ------------------------------------------------------------------------------------------------------ importer

def test_importer_writes_a_validated_format3_circuit(mini):
    data, summary = mini
    assert data.version == 3 and data.species == "Synthetic animal" and data.body == "none"
    assert summary["neurons"] == 8 and summary["connections"] == 9 and summary["synapses"] == 57
    report = data.provenance["import_report"]
    assert report["duplicate_edges_summed"] == 1 and report["self_loops"] == {"count": 1, "synapses": 1, "policy": "keep"}
    pair = (data.pre == data.ids.index("11")) & (data.post == data.ids.index("21"))
    assert data.synapses[pair].tolist() == [12]  # 10 + 2, summed
    assert data.type_names == ["InhC", "InterB", "OutD", "SensA"] and sorted(set(data.side)) == ["left", "right"]
    assert data.transmitter[data.ids.index("21")] == "glutamate"  # names are normalised to lower case
    assert data.hop[[data.ids.index(i) for i in ("11", "21", "41", "31")]].tolist() == [0, 1, 2, 2]
    assert data.defaults["readout_types"] == [] and data.defaults["input"] == {"super_class": "sensory"}
    prov = data.provenance
    for key in connectome.REQUIRED_PROVENANCE:
        assert prov[key]
    assert {s["file"] for s in prov["sources"]} == {"neurons.csv", "edges.csv"}
    assert all(len(s["sha256"]) == 64 and s["bytes"] > 0 for s in prov["sources"])
    assert data.sign_rule["signs"] == {"acetylcholine": 1, "gaba": -1, "glutamate": 1}
    listed = {c["name"]: c for c in list_circuits()}["mini-brain"]
    assert listed["species"] == "Synthetic animal" and listed["body"] == "none" and listed["sign_rule"] == "transmitter"
    assert listed["readout_types"] == [] and listed["seeds"] == [] and listed["version"] == 3


def test_older_circuits_list_without_the_new_keys():
    listed = {c["name"]: c for c in list_circuits()}["fafb783-dna02"]
    assert not {"species", "body", "sign_rule"} & set(listed)


@pytest.mark.parametrize("change, message", [
    (dict(neurons=NEURONS + "11,SensA,L,sensory,acetylcholine\n"), "unique"),
    (dict(edges=EDGES + "11,99,4\n"), "not in the neuron table"),
    (dict(edges=EDGES + "11,41,2.5\n"), "whole synapse counts"),
    (dict(edges=EDGES + "11,41,0.4\n"), "whole synapse counts"),
    (dict(edges=EDGES + "11,41,0\n"), "positive number"),
    (dict(edges=EDGES + "11,41,-3\n"), "positive number"),
    (dict(edges=EDGES + "11,41,many\n"), "not a number"),
    (dict(neurons=NEURONS.replace("41,OutD,L", "41,,L")), "no cell type"),
    (dict(neurons=NEURONS.replace("41,OutD,L", "41,OutD,")), "no side"),
    (dict(neurons=NEURONS.replace("41,OutD,L", "41,OutD,up")), "Sides are"),
    (dict(neurons=NEURONS.replace("\n41,", "\nn41,"), edges=EDGES.replace("41", "n41")), "whole numbers"),
    (dict(license=""), "license"),
    (dict(citations=[]), "citations"),
    (dict(signs={"basis": "transmitter", "text": "t", "table": {"acetylcholine": 1, "gaba": -1}}), "no sign for glutamate"),
    (dict(signs={"basis": "transmitter", "text": "t", "table": {"acetylcholine": 1, "gaba": -1, "glutamate": 2}}), "1, -1, 0 or null"),
    (dict(signs={"basis": "none"}), "transmitter column"),
    (dict(duplicates="error"), "repeat a neuron pair"),
    (dict(defaults={"body": "none", "readout_types": ["OutD"]}), "no steering readout"),
    (dict(defaults={"body": "fly"}), "readout_types"),
    (dict(name="Bad Name"), "not a valid circuit name"),
    (dict(neurons=NEURONS.replace("OutD", "O" * 130)), "longer than 120 characters"),
])
def test_importer_refuses_bad_tables_with_the_reason(tmp_path, local, change, message):
    tables = {k: change.pop(k) for k in ("neurons", "edges") if k in change}
    with pytest.raises(importer.RecipeError, match=message):
        importer.build(recipe(tmp_path, **tables, **change), out_dir=local)
    assert not list(local.glob("mini-brain.*")) if local.is_dir() else True


def test_importer_options_for_unlisted_neurons_missing_values_loops_and_ids(tmp_path, local):
    extra = EDGES + "11,99,4\n"
    dropped = importer.build(recipe(tmp_path, edges=extra, unlisted_neurons="drop"), out_dir=local)
    assert dropped["neurons"] == 8 and dropped["report"]["unlisted_neurons"]["edges_dropped"] == 1
    with pytest.raises(importer.RecipeError, match="neurons without a value are 'unknown'"):
        importer.build(recipe(tmp_path, edges=extra, unlisted_neurons="keep", missing_cell_type="unannotated",
                              missing_side="unknown"), out_dir=local)
    signs = {**MAMMAL, "table": {**MAMMAL["table"], "unknown": None}}
    kept = importer.build(recipe(tmp_path, edges=extra, unlisted_neurons="keep", missing_cell_type="unannotated",
                                 missing_side="unknown", self_loops="drop", signs=signs), out_dir=local)
    data = connectome.load_circuit("mini-brain")
    assert kept["neurons"] == 9 and data.type_names[-1] == "unannotated" and data.side[data.ids.index("99")] == "unknown"
    assert kept["report"]["self_loops"]["policy"] == "drop" and not (data.pre == data.post).any()
    named = NEURONS.replace("\n11,", "\nASEL,").replace("\n12,", "\nASER,")
    edges = EDGES.replace("11,", "ASEL,").replace("12,", "ASER,")
    importer.build(recipe(tmp_path, neurons=named, edges=edges, number_ids=True), out_dir=local, fmt="json")
    raw = json.loads((local / "mini-brain.json").read_text())
    assert raw["neurons"]["id"][:2] == ["1", "2"] and raw["neurons"]["name"][:2] == ["ASEL", "ASER"]


def test_importer_reads_matrices_pairs_zips_tsv_and_parquet(tmp_path, local):
    # A pairs table (one row per left/right pair, sides from the columns) and a dense matrix inside a zip.
    (tmp_path / "pairs.tsv").write_text("left\tright\tkind\n1\t2\tA\n3\tno pair\tB\n")
    matrix = ",1,2,3\n1,0,4,0\n2,0,0,2\n3,1,0,0\n"
    with zipfile.ZipFile(tmp_path / "bundle.zip", "w") as archive:
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w") as nested:
            nested.writestr("data/matrix.csv", matrix)
        archive.writestr("inner.zip", inner.getvalue())
    spec = recipe(tmp_path, neuron_spec={"file": str(tmp_path / "pairs.tsv"), "layout": "pairs", "left_id": "left",
                                         "right_id": "right", "missing": ["no pair"], "cell_type": "kind", "id": None,
                                         "side": None, "side_values": None, "super_class": None, "transmitter": None},
                  edge_spec={"file": str(tmp_path / "bundle.zip"), "member": "inner.zip/data/matrix.csv",
                             "layout": "matrix", "pre": None, "post": None, "weight": None},
                  signs=None, defaults={"body": "none"})
    summary = importer.build(spec, out_dir=local)
    data = connectome.load_circuit("mini-brain")
    assert summary["neurons"] == 3 and summary["connections"] == 3 and summary["synapses"] == 7
    assert data.side.tolist() == ["left", "right", "left"] and data.type_names == ["A", "B"]
    assert data.sign_rule["basis"] == "none" and data.transmitter.tolist() == ["unknown"] * 3
    assert data.provenance["sources"][1]["members"][0]["member"] == "inner.zip/data/matrix.csv"
    assert data.hop.tolist() == [-1, -1, -1]  # no default input, so no hop distances
    pytest.importorskip("pyarrow")
    import pyarrow as pa
    import pyarrow.parquet as pq
    pq.write_table(pa.table({"pre": [1, 2], "post": [2, 3], "n": [4, 2]}), tmp_path / "edges.parquet")
    spec["edges"] = {"file": str(tmp_path / "edges.parquet"), "pre": "pre", "post": "post", "weight": "n"}
    assert importer.build(spec, out_dir=local)["synapses"] == 6


def test_cell_types_join_split_parts_without_repeats_up_to_a_limit(tmp_path, local):
    table = NEURONS.replace("id,type,side", "id,type,note,side").replace(",L,", ",-,L,").replace(",R,", ",-,R,")
    table = table.replace("21,InterB,-", "21,InterB,b1; InterB; deep; long").replace("22,InterB,-", "22,InterB,b1; wide")
    summary = importer.build(recipe(tmp_path, neurons=table, neuron_spec={
        "cell_type": ["type", "note"], "cell_type_skip": ["-"], "cell_type_split": ";", "cell_type_max_parts": 2}),
        out_dir=local)
    data = connectome.load_circuit("mini-brain")
    assert "InterB / b1" in data.type_names and len(data.members("InterB / b1")) == 2
    assert summary["report"]["cell_types_merging_annotations"] == 1  # "InterB / b1 / deep / long" and "… / wide"


def test_edge_rows_without_a_weight_count_one_synapse_each(tmp_path, local):
    rows = "pre,post\n11,21\n11,21\n11,21\n21,41\n"
    summary = importer.build(recipe(tmp_path, edges=rows, edge_spec={"weight": None}), out_dir=local)
    assert summary["connections"] == 2 and summary["synapses"] == 4 and summary["report"]["duplicate_edges_summed"] == 2


def test_polyadic_rows_count_one_synapse_per_listed_partner_and_tables_may_sit_beside_the_recipe(tmp_path, local):
    rows = 'pre,post\n11,"21,41"\n11,"21, 21"\n21,41\n'
    spec = recipe(tmp_path, edges=rows, edge_spec={"weight": None, "post_split": ","})
    folder = tmp_path / "recipes"
    folder.mkdir()
    (tmp_path / "neurons.csv").rename(folder / "neurons.csv")
    spec = {**spec, "_folder": str(folder), "neurons": {**spec["neurons"], "file": "neurons.csv"}}
    summary = importer.build(spec, out_dir=local)
    data = connectome.load_circuit("mini-brain")
    pair = (data.pre == data.ids.index("11")) & (data.post == data.ids.index("21"))
    assert data.synapses[pair].tolist() == [3] and summary["synapses"] == 5 and summary["connections"] == 3
    assert data.provenance["sources"][0]["file"] == "neurons.csv"
    (tmp_path / "bad.csv").write_text('pre,post\n11,"21,"\n')
    with pytest.raises(importer.RecipeError, match="empty neuron name"):
        importer.build({**spec, "edges": {**spec["edges"], "file": str(tmp_path / "bad.csv")}}, out_dir=local)


def test_fetch_checks_each_bundle_member_and_keeps_nothing_on_a_mismatch(tmp_path, monkeypatch):
    member = b"left_id,right_id\n1,2\n"
    record = {"name": "demo", "url": "https://example.invalid/bundle", "folder": "demo", "bytes": None,
              "members": [{"member": "S2.csv", "save_as": "S2.csv", "bytes": len(member),
                           "sha256": importer._sha256(member)}]}
    monkeypatch.setattr(importer, "downloads", lambda: {"demo": record})

    def fake(url, path, size, **kwargs):
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("S2.csv", payload["bytes"])
            archive.writestr("figure.jpg", b"not needed")
    payload = {"bytes": member}
    saved = importer.fetch("demo", cache=tmp_path, log=lambda m: None, download=fake)
    assert saved == [tmp_path / "demo/S2.csv"] and saved[0].read_bytes() == member
    assert not list((tmp_path / "demo").glob(".*.part"))
    assert importer.fetch("demo", cache=tmp_path, log=lambda m: None, download=None) == saved  # verified: no download
    saved[0].unlink()
    payload["bytes"] = member + b"3,4\n"
    with pytest.raises(importer.RecipeError, match="does not match"):
        importer.fetch("demo", cache=tmp_path, log=lambda m: None, download=fake)
    assert not (tmp_path / "demo/S2.csv").exists()


TABLE = """column,value,transmitter,evidence,citation
type,InhC,gaba,measured,A test fixture
type,InterB,glutamate,measured,A test fixture
class,sensory,acetylcholine,class,A test fixture
class,inter,acetylcholine,class,A test fixture
type,Ghost,gaba,measured,names no neuron
"""
TABLE_SIGNS = {**MAMMAL, "table": {**MAMMAL["table"], "unknown": None}}


def table_recipe(tmp_path, table=TABLE, **spec):
    (tmp_path / "recipes").mkdir(exist_ok=True)
    (tmp_path / "recipes/signs.csv").write_text(table)
    neuron_spec = {"transmitter": None, "transmitter_table": {"file": "signs.csv", "columns": ["type", "class"], **spec}}
    return {**recipe(tmp_path, neuron_spec=neuron_spec, signs=TABLE_SIGNS), "_folder": str(tmp_path / "recipes")}


def test_a_transmitter_table_names_transmitters_by_column_value_most_specific_first(tmp_path, local):
    summary = importer.build(table_recipe(tmp_path), out_dir=local)
    data = connectome.load_circuit("mini-brain")
    nt = {i: data.transmitter[data.ids.index(i)] for i in ("11", "21", "31", "41")}
    # InterB and InhC match by type before their class; OutD's class "output" has no row, so it is unknown (other).
    assert nt == {"11": "acetylcholine", "21": "glutamate", "31": "gaba", "41": "unknown"}
    assert data.sign_rule["basis"] == "transmitter" and data.sign_rule["signs"]["unknown"] is None
    t = summary["report"]["transmitter_table"]
    assert t["neurons_matched"] == {"type": 4, "class": 2} and t["neurons_unmatched"] == 2
    assert t["rows_deciding_no_neuron"] == ["class = inter", "type = Ghost"]
    table = [s for s in data.provenance["sources"] if s.get("role") == "transmitter table"]
    assert table[0]["file"] == "signs.csv" and len(table[0]["sha256"]) == 64 and table[0]["license"] == "CC0 1.0"
    assert "Transmitter table signs.csv" in importer.describe(summary)


def test_sign_coverage_counts_what_has_a_sign_by_presynaptic_super_class(tmp_path, local):
    importer.build(table_recipe(tmp_path), out_dir=local)
    result = toolkit.sign_coverage("mini-brain")
    rows = {r["super_class"]: r for r in result["rows"]}
    # OutD (output) is unknown, so its two connections (41→41 and none else) are unsigned; the rest are signed.
    assert rows["output"]["neurons_signed"] == 0 and rows["output"]["synapses_signed"] == 0
    assert rows["inter"]["neurons_signed"] == 4 and rows["inter"]["synapses_inhibitory"] == 12  # InhC → OutD, gaba
    assert rows["all"]["neurons"] == 8 and rows["all"]["synapses"] == 57 and rows["all"]["synapses_signed"] == 56
    assert result["transmitters"]["unknown"] == {"neurons": 2, "sign": None}
    assert toolkit.sign_coverage("mini-brain", synapse_threshold=10)["rows"][-1]["connections"] == 2  # 12-synapse pairs
    fly = {r["super_class"]: r for r in toolkit.sign_coverage("fafb783-dna02")["rows"]}["all"]
    assert 0 < fly["synapses_signed"] <= fly["synapses"]


def test_a_transmitter_table_matches_parts_of_a_split_cell_and_is_found_in_the_cache(tmp_path, local, monkeypatch):
    spec = table_recipe(tmp_path, table="column,value,transmitter\nclass,deep,gaba\n", columns=["class"], split=";")
    (tmp_path / "neurons.csv").write_text(NEURONS.replace("21,InterB,L,inter", "21,InterB,L,inter; deep"))
    cache = tmp_path / "cache"
    (cache / "nt").mkdir(parents=True)
    (tmp_path / "recipes/signs.csv").rename(cache / "nt/signs.csv")
    spec["neurons"]["transmitter_table"]["file"] = "nt/signs.csv"
    monkeypatch.setattr(importer, "CACHE", cache)
    summary = importer.build(spec, out_dir=local)
    data = connectome.load_circuit("mini-brain")
    assert data.transmitter[data.ids.index("21")] == "gaba" and data.transmitter[data.ids.index("22")] == "unknown"
    assert summary["report"]["transmitter_table"]["neurons_matched"] == {"class": 1}


@pytest.mark.parametrize("table, spec, message", [
    (TABLE + "type,InhC,glutamate,x,y\n", {}, "repeats type = 'InhC'"),
    (TABLE + "side,L,gaba,x,y\n", {}, "not one of"),
    (TABLE.replace("column,", "col,"), {}, "needs the columns"),
    (TABLE + "type,OutD,,x,y\n", {}, "empty value or transmitter"),
    (TABLE.replace("class,sensory,acetylcholine", "class,sensory,serotonin"), {}, "no sign for serotonin"),
    (TABLE, {"columns": ["type", "class", "nonexistent"]}, "no column 'nonexistent'"),
    (TABLE, {"columns": []}, "needs columns"),
    (TABLE, {"file": ""}, "needs a file"),
])
def test_a_transmitter_table_is_refused_when_it_is_ambiguous_or_malformed(tmp_path, local, table, spec, message):
    with pytest.raises(importer.RecipeError, match=message):
        importer.build(table_recipe(tmp_path, table=table, **spec), out_dir=local)
    both = table_recipe(tmp_path)
    both["neurons"]["transmitter"] = "nt"
    with pytest.raises(importer.RecipeError, match="not more than one"):
        importer.build(both, out_dir=local)


def test_a_transmitter_table_refuses_parts_that_disagree(tmp_path, local):
    spec = table_recipe(tmp_path, columns=["class"], split=";")
    spec["neurons"]["transmitter_table"]["file"] = "signs.csv"
    (tmp_path / "recipes/signs.csv").write_text("column,value,transmitter\nclass,inter,gaba\nclass,deep,glutamate\n")
    (tmp_path / "neurons.csv").write_text(NEURONS.replace("21,InterB,L,inter", "21,InterB,L,inter; deep"))
    with pytest.raises(importer.RecipeError, match="different transmitters"):
        importer.build(spec, out_dir=local)


def test_committed_larva_recipe_and_download_record_agree():
    recipe = importer.check_recipe(importer.load_recipe("larva-winding2023"))
    records = importer.downloads()
    assert recipe["sources"] == ["winding2023-supplement"] and recipe["license"] == "CC BY 4.0"
    record = records["winding2023-supplement"]
    saved = {m["save_as"] for m in record["members"]}
    assert Path(recipe["neurons"]["file"]).name in saved and Path(recipe["edges"]["file"]).name in saved
    assert all(len(m["sha256"]) == 64 and m["bytes"] < importer.MAX_DOWNLOAD for m in record["members"])
    assert recipe["signs"]["basis"] == "none" and recipe["defaults"]["body"] == "none"


# --------------------------------------------------------------------------------------------- format 3 signs

def test_the_file_sign_rule_replaces_the_fly_rule(mini, tmp_path, local):
    data, _ = mini
    signs = transmitter_signs(data, "excluded")
    assert signs[data.ids.index("21")] == 1 and signs[data.ids.index("31")] == -1  # glutamate excites here
    fly = importer.build(recipe(tmp_path, name="mini-fly", signs={"basis": "transmitter", "text": "The fly rule.",
                                                                   "table": "fly"}), out_dir=local)
    assert fly["sign_rule"] == "transmitter"
    flydata = connectome.load_circuit("mini-fly")
    assert transmitter_signs(flydata, "excluded")[flydata.ids.index("21")] == -1
    # Null means "other": excluded, or +1 with other_transmitters excitatory.
    importer.build(recipe(tmp_path, name="mini-other", signs={"basis": "transmitter", "text": "Glutamate unknown.",
                                                               "table": {"acetylcholine": 1, "gaba": -1, "glutamate": None}}),
                   out_dir=local)
    other = connectome.load_circuit("mini-other")
    i = other.ids.index("21")
    assert transmitter_signs(other, "excluded")[i] == 0 and transmitter_signs(other, "excitatory")[i] == 1
    model = ConnectomeCircuit(ConnectomeParameters(circuit="mini-brain"), open_loop=True)
    described = model.description()
    assert described["signs"]["glutamate"] == "+1 (assumed)" and "assumed from the transmitter" in described["signs"]["rule"]
    assert described["species"] == "Synthetic animal" and described["labels"]["signs"].startswith("assumed")
    assert "FlyWire" not in json.dumps(circuit_summary(ConnectomeParameters(circuit="mini-brain"))["labels"])


def test_the_mammal_rule_changes_what_the_simulation_computes(tmp_path, local):
    importer.build(recipe(tmp_path), out_dir=local)
    importer.build(recipe(tmp_path, name="mini-fly", signs={"basis": "transmitter", "text": "fly", "table": "fly"}),
                   out_dir=local)
    drive = [("SensA", "both", .5)]
    mammal = toolkit.open_loop(parameters(), drive=drive, measure=["OutD"])["rows"][0]
    fly = toolkit.open_loop(ConnectomeParameters(circuit="mini-fly", global_gain=.05, synapse_threshold=1), drive=drive, measure=["OutD"])
    assert mammal["baseline"] > .05 and fly["rows"][0]["baseline"] == 0  # inhibited by glutamate under the fly rule


def test_format3_loader_checks_its_own_fields(tmp_path, mini, monkeypatch):
    _, summary = mini
    with np.load(summary["path"]) if summary["path"].endswith(".npz") else open(summary["path"]) as handle:
        payload = json.load(handle)
    bad = [("sign_rule", {"basis": "guess", "signs": {}}, "sign_rule"),
           ("sign_rule", {"basis": "transmitter", "signs": {"acetylcholine": 1}}, "no sign for"),
           ("defaults", {"body": "none", "readout_types": ["OutD"]}, "readout_types must be"),
           ("defaults", {"body": "car", "readout_types": []}, "body"),
           ("species", None, "species")]
    for key, value, message in bad:
        broken = {k: v for k, v in payload.items() if not (key == "species" and k == "species")}
        if value is not None:
            broken[key] = value
        path = tmp_path / "broken.json"
        path.write_text(json.dumps(broken))
        with pytest.raises(ValueError, match=message):
            CircuitData(path)
    fractional = {**payload, "edges": {**payload["edges"], "synapses": [1.5] + payload["edges"]["synapses"][1:]}}
    (tmp_path / "broken.json").write_text(json.dumps(fractional))
    with pytest.raises(ValueError, match="whole synapse counts"):
        CircuitData(tmp_path / "broken.json")
    sourceless = {**payload, "provenance": {**payload["provenance"], "sources": [{"file": "x"}]}}
    (tmp_path / "broken.json").write_text(json.dumps(sourceless))
    with pytest.raises(ValueError, match="SHA-256"):
        CircuitData(tmp_path / "broken.json")


# --------------------------------------------------------------------------------------- circuits without a body

def test_bodiless_circuits_are_refused_wherever_the_fly_body_or_a_turn_is_needed(mini):
    with pytest.raises(ValueError, match="no steering readout and no body"):
        ConnectomeCircuit(parameters())
    with pytest.raises(ValueError, match="no steering readout and no body"):
        parameters().check_against_circuit()
    with pytest.raises(ValueError, match="no steering readout and no body"):
        RunConfig(engine="toy", neural_model="connectome", connectome_parameters=parameters())
    for call in (lambda: toolkit.hold(parameters(), .5, .5, ms=5),
                 lambda: toolkit.bias_curve(parameters(), levels=(.5,), differences=(0.,), ms=5),
                 lambda: toolkit.ablation_scan(parameters(), ms=5),
                 lambda: scorecard.run(scorecard.Target("connectome", circuit="mini-brain"), seeds=[1])):
        with pytest.raises(ValueError, match="no steering readout and no body"):
            call()
    model = ConnectomeCircuit(parameters(), open_loop=True)
    with pytest.raises(ValueError, match="no steering readout"):
        model.turn()
    with pytest.raises(ValueError, match="no steering readout"):
        model.motor()


def test_bodiless_circuits_work_in_the_explorer_and_circuit_view(mini):
    graph = explore.load_graph("mini-brain")
    result = explore.partners(graph, "OutD", "upstream", threshold=1)
    signs = {r["cell_type"]: r["sign"] for r in result["rows"]}
    assert signs == {"InterB": 1, "InhC": -1, "OutD": 1}  # glutamate +1 from the file's rule
    assert "the circuit file's rule" in result["rule"] and "glutamate +1" in result["rule"]
    route = explore.paths(graph, "SensA", "OutD", threshold=1)
    assert route["paths"][0]["cell_types"] == ["SensA", "InterB", "OutD"] and route["paths"][0]["net_sign"] == 1
    assert explore.influence(graph, "SensA", threshold=1)["rows"]
    with pytest.raises(explore.ExploreError, match="no Neuroglancer link"):
        explore.neuroglancer(graph, [{"cell_type": "OutD"}])
    summary = circuit_summary(ConnectomeParameters(circuit="mini-brain"))
    assert summary["readouts"] == [] and summary["species"] == "Synthetic animal"
    assert summary["labels"]["structure"] == "data-derived (synthetic test)"


def test_open_loop_activate_silence_and_drive_against_the_baseline(mini):
    drive = [("SensA", "both", .5)]
    silenced = toolkit.open_loop(parameters(), [{"name": "InterB", "mode": "silence"}], drive=drive)
    rows = {r["cell_type"]: r for r in silenced["rows"]}
    assert rows["OutD"]["baseline"] > .05 and rows["OutD"]["manipulated"] == 0 and rows["OutD"]["change"] < 0
    assert rows["SensA"]["change"] == 0 and rows["SensA"]["driven"] and rows["InterB"]["manipulated_type"]
    assert silenced["body"] == "none" and silenced["interventions"][0]["cell_type"] == "InterB"
    assert silenced["labels"]["result"] == "describes this simulation, not the animal"
    inhibited = {r["cell_type"]: r for r in toolkit.open_loop(
        parameters(), [{"name": "InhC", "mode": "silence"}], drive=drive, measure=["OutD"])["rows"]}
    assert inhibited["OutD"]["change"] > 0  # removing inhibition raises OutD
    activated = toolkit.open_loop(parameters(), Interventions(cell_types=[CellTypeIntervention(
        name="InterB", side="left", mode="activate", value=.8)]), measure=["OutD"])["rows"][0]
    assert activated["baseline"] == 0 and activated["change_left"] > 0 and activated["change_right"] == 0
    scaled = toolkit.open_loop(parameters(), [{"name": "InterB", "mode": "scale", "value": 2}], drive=drive,
                               measure=["OutD"])["rows"][0]
    assert scaled["change"] > 0
    with pytest.raises(ValueError, match="not a cell type"):
        toolkit.open_loop(parameters(), measure=["Nope"])
    with pytest.raises(ValueError, match="sensor-style input"):
        toolkit.open_loop(parameters(), drive=[("SensA", "both", 3.)])
    spiking = toolkit.open_loop(parameters(dynamics="spiking", spiking={"synapse_weight_mv": 2}), drive=drive,
                                measure=["SensA", "InterB"], ms=200, average_ms=100)
    assert spiking["units"].startswith("firing rate") and all(r["baseline"] > 0 for r in spiking["rows"])


def test_open_loop_scan_ranks_types_by_their_effect_on_a_target(mini):
    scan = toolkit.open_loop_scan(parameters(), target=["OutD"], drive=[("SensA", "both", .5)])
    rows = {r["cell_type"]: r for r in scan["rows"]}
    assert set(rows) == {"SensA", "InterB", "InhC"} and scan["errors"] == 0  # the target is never scanned
    assert scan["rows"][0]["cell_type"] in ("SensA", "InterB") and rows["InterB"]["change"] < 0 < rows["InhC"]["change"]
    assert rows["SensA"]["change"] == pytest.approx(-scan["baseline_target_activity"])
    both = toolkit.open_loop_scan(parameters(), target=["OutD"], drive=[("SensA", "both", .5)], workers=2)
    assert [r["change"] for r in both["rows"]] == [r["change"] for r in scan["rows"]]


def test_open_loop_refuses_a_circuit_whose_signs_exclude_every_connection(tmp_path, local):
    importer.build(recipe(tmp_path, signs={"basis": "none", "text": "No signs."}, neuron_spec={"transmitter": None}),
                   out_dir=local)
    with pytest.raises(ValueError, match="other_transmitters=excitatory"):
        toolkit.open_loop(parameters(), drive=[("SensA", "both", .5)])
    result = toolkit.open_loop(parameters(other_transmitters="excitatory"), drive=[("SensA", "both", .5)])
    assert {r["cell_type"]: r["baseline"] for r in result["rows"]}["OutD"] > 0
    assert "assumed: other_transmitters is excitatory" in result["signs"]["unknown"]


def test_shuffled_wiring_comparisons_score_a_bodiless_circuit_open_loop(mini, tmp_path):
    """digitalfly.nulls on an imported circuit without a body: the built-in turn scores and re-tuning are refused by
    name before anything runs, and a score function built on toolkit.open_loop runs on the measured file and on each
    draw's file."""
    from digitalfly import nulls
    data, _ = mini
    p = parameters()
    for kwargs in ({}, {"scores": (), "modes": ("retuned",)}):
        with pytest.raises(ValueError, match="no steering readout and no body") as refused:
            nulls.plan(p, ["degree"], 2, **kwargs)
        assert "toolkit.open_loop" in str(refused.value)
    score = tmp_path / "open_score.py"
    score.write_text("from digitalfly import toolkit\n\n\ndef out(parameters, path):\n"
                     "    result = toolkit.open_loop(parameters, drive=[('SensA', 'both', .5)], measure=['OutD'], path=path)\n"
                     "    return {'outd': result['rows'][0]['baseline'], 'file': float('null-' in str(path))}\n")
    spec = f"{score}:out"
    rows = nulls.run(p, ["weights", "erdos-renyi"], draws=3, scores=(spec,))
    assert [r["error"] for r in rows] == [None] * 7 and [r["family"] for r in rows][:2] == ["real", "weights"]
    direct = toolkit.open_loop(p, drive=[("SensA", "both", .5)], measure=["OutD"])["rows"][0]["baseline"]
    assert rows[0]["score.out.outd"] == pytest.approx(direct, abs=1e-12) and direct > 0
    assert rows[0]["score.out.file"] == 0 and all(r["score.out.file"] == 1 for r in rows[1:])  # each draw ran its own file
    assert all(r["ok"] for r in rows[1:])  # every draw kept what its family claims
    assert len({r["score.out.outd"] for r in rows}) > 1  # rewiring changes the measured activity
    assert connectome.load_circuit("mini-brain").sha256 == data.sha256  # the measured circuit is untouched


def test_a_refused_open_loop_run_is_refused_every_time(mini):
    """The model is cached only once it has passed its check: with every connection excluded, the second identical
    call must refuse like the first, never return rows of zeros."""
    silent = parameters().model_copy(update={"synapse_threshold": 1000})
    for _ in range(3):
        with pytest.raises(ValueError, match="Every connection of the mini-brain circuit is excluded"):
            toolkit.open_loop(silent, drive=[("SensA", "both", .5)], measure=["OutD"])
    assert toolkit.open_loop(parameters(), drive=[("SensA", "both", .5)], measure=["OutD"])["rows"][0]["baseline"] > 0


def test_an_import_never_replaces_or_shadows_another_circuit(tmp_path, local):
    """An import replaces only its own earlier output of the same name (and reports it). A circuit made by another
    tool is never touched, in either format, and a committed circuit's name is refused, since the committed file would
    load instead."""
    first = importer.build(recipe(tmp_path), out_dir=local, fmt="json")
    assert first["replaced"] == []
    again = importer.build(recipe(tmp_path), out_dir=local, fmt="npz")  # its own earlier import: the json goes
    assert again["replaced"] == ["mini-brain.json"] and [p.name for p in local.glob("mini-brain.*")] == ["mini-brain.npz"]
    for suffix, raw in ((".npz", b"another tool's archive"), (".json", json.dumps({"format": "digitalfly-circuit", "version": 2}).encode())):
        other = local / f"keep{suffix}"
        other.write_bytes(raw)
        for fmt in ("json", "npz"):
            with pytest.raises(importer.RecipeError, match="was not written by the importer"):
                importer.build(recipe(tmp_path, name="keep"), out_dir=local, fmt=fmt)
        assert other.read_bytes() == raw and len(list(local.glob("keep.*"))) == 1
        other.unlink()
    with pytest.raises(importer.RecipeError, match="committed circuit"):
        importer.build(recipe(tmp_path, name="fafb783-dna02"), out_dir=local)
    assert not list(local.glob("fafb783-dna02.*"))


def test_huge_synapse_counts_are_kept_whole_in_both_formats(tmp_path, local):
    big = 4294967301  # 2**32 + 5: would read back as 5 if it were stored in 32 bits
    edges = EDGES.replace("11,21,10", f"11,21,{big}")
    for fmt in ("npz", "json"):
        summary = importer.build(recipe(tmp_path, edges=edges), out_dir=local, fmt=fmt)
        data = CircuitData(Path(summary["path"]))
        assert data.synapses.max() == big + 2 and summary["synapses"] == int(data.synapses.sum())  # 11→21 repeats (+2)


def test_sign_tables_and_download_records_cannot_be_ambiguous(tmp_path, local, monkeypatch):
    clash = {**MAMMAL, "table": {"ACETYLCHOLINE": 1, "acetylcholine": -1, "glutamate": 1, "gaba": -1}}
    with pytest.raises(importer.RecipeError, match="acetylcholine more than once"):
        importer.build(recipe(tmp_path, signs=clash), out_dir=local)
    record = {"name": "loose", "folder": "loose", "url": "https://example.org/x.csv", "save_as": "x.csv"}
    monkeypatch.setattr(importer, "downloads", lambda: {"loose": record})
    called = []
    with pytest.raises(importer.RecipeError, match="no size or SHA-256"):
        importer.fetch("loose", cache=tmp_path / "cache", download=lambda *a, **k: called.append(a))
    assert not called  # refused before anything is downloaded


@pytest.mark.parametrize("change", [{"sign_rule": "transmitter"}, {"sign_rule": {"basis": ["transmitter"], "signs": {}}},
                                    {"defaults": ["none"]}, {"lookups": "none"}])
def test_a_malformed_circuit_file_is_listed_with_its_error_and_refused_as_a_value_error(mini, local, change):
    data, summary = mini
    path = Path(summary["path"])
    broken = {**json.loads(path.read_text()), **change}
    (local / "broken.json").write_text(json.dumps(broken))
    listed = {c["name"]: c for c in list_circuits()}  # one bad file never hides the others
    assert "error" not in listed["mini-brain"] and "fafb783-dna02" in listed
    with pytest.raises(ValueError):
        CircuitData(local / "broken.json")
    with pytest.raises(ValueError):
        ConnectomeCircuit(parameters().model_copy(update={"circuit": "broken"}), open_loop=True)


def test_open_loop_works_on_fly_circuits_too(toy_brain):
    result = toolkit.open_loop(ConnectomeParameters(circuit="toy-brain", global_gain=.05), drive=[("LCa", "both", 1.)],
                               manipulations=[{"name": "Inh", "mode": "silence"}], measure=["DNx", "Spd"])
    rows = {r["cell_type"]: r for r in result["rows"]}
    assert rows["DNx"]["baseline"] > 0 and rows["DNx"]["change"] > 0 and result["body"] == "fly"
    assert "signs" in result and result["signs"]["glutamate"] == "-1 (assumed)"


# ------------------------------------------------------------------------------------------------------- larva

LARVA = importer.CACHE / "winding2023"


@pytest.mark.skipif(not (LARVA / "Supplementary_Data_S2.csv").is_file(),
                    reason="the larval connectome is not downloaded (scripts/import_connectome.py fetch larva-winding2023)")
def test_larva_recipe_imports_the_published_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(connectome, "LOCAL_DIR", tmp_path)
    summary = importer.build(importer.load_recipe("larva-winding2023"), out_dir=tmp_path)
    data = connectome.load_circuit("larva-winding2023")
    # 2,952 neurons in the all-all matrix plus 4 in the pairs table without connections in it.
    assert summary["neurons"] == 2956 and summary["connections"] == 110677 and summary["synapses"] == 352611
    report = summary["report"]
    assert report["unlisted_neurons"]["count"] == 346 and report["missing_cell_type"] == 346
    assert data.sign_rule["basis"] == "none" and set(data.transmitter) == {"unknown"} and data.body == "none"
    assert (data.side == "left").sum() == 1300 and (data.side == "right").sum() == 1310
    result = toolkit.open_loop(ConnectomeParameters(circuit="larva-winding2023", other_transmitters="excitatory"),
                               drive=[("sensory / olfactory", "both", .5)], measure=["KC"], ms=200)
    assert result["rows"][0]["baseline"] > 0


def test_the_signed_larva_recipe_reads_a_cited_table_and_leaves_the_unsigned_recipe_alone():
    unsigned = importer.check_recipe(importer.load_recipe("larva-winding2023"))
    signed = importer.check_recipe(importer.load_recipe("larva-winding2023-signed"))
    assert unsigned["signs"]["basis"] == "none" and "transmitter_table" not in unsigned["neurons"]
    assert {k: v for k, v in signed.items() if k not in ("name", "title", "citations", "signs", "neurons", "notes",
                                                         "defaults", "_folder")} == \
        {k: v for k, v in unsigned.items() if k not in ("name", "title", "citations", "signs", "neurons", "notes",
                                                        "defaults", "_folder")}
    table = importer.read_table(importer.transmitter_table_path(signed))
    rule = signed["signs"]["table"]
    assert set(table["transmitter"]) <= set(rule) and rule["unknown"] is None and rule["acetylcholine"] == 1
    assert set(table["column"]) <= set(signed["neurons"]["transmitter_table"]["columns"])
    assert set(table["evidence"]) <= {"measured in this cell type", "measured for the class", "inferred"}
    assert all("doi:10." in source for source in table["source"]) and all(table["where"])
    cited = " ".join(signed["citations"])
    assert all(source.split("doi:")[1] in cited for source in table["source"])  # every source is a recipe citation


@pytest.mark.skipif(not (LARVA / "Supplementary_Data_S2.csv").is_file(),
                    reason="the larval connectome is not downloaded (scripts/import_connectome.py fetch larva-winding2023)")
def test_signed_larva_recipe_gives_published_transmitters_by_type(tmp_path, monkeypatch):
    monkeypatch.setattr(connectome, "LOCAL_DIR", tmp_path)
    summary = importer.build(importer.load_recipe("larva-winding2023-signed"), out_dir=tmp_path)
    data = connectome.load_circuit("larva-winding2023-signed")
    assert summary["neurons"] == 2956 and summary["synapses"] == 352611
    t = summary["report"]["transmitter_table"]
    assert t["rows_deciding_no_neuron"] == [] and t["neurons_unmatched"] == 2597
    nt = {name: set(data.transmitter[data.members(name)]) for name in ("KC", "MBON / MBON-e2", "LN / APL", "LN",
                                                                       "MBIN / DAN-d1", "sensory / olfactory")}
    assert nt["KC"] == {"acetylcholine"} and nt["MBON / MBON-e2"] == {"glutamate"} and nt["LN / APL"] == {"gaba"}
    assert nt["LN"] == {"gaba", "glutamate", "unknown"} and nt["MBIN / DAN-d1"] == {"dopamine"}
    assert nt["sensory / olfactory"] == {"acetylcholine"}
    coverage = toolkit.sign_coverage("larva-winding2023-signed")["rows"][-1]
    assert coverage["neurons_signed"] == 339 and coverage["synapses_signed"] == 95044


# --------------------------------------------------------------------------------------------------------- worm

WORM = importer.CACHE / "witvliet2021"


def test_committed_worm_recipe_its_tables_and_download_record_agree():
    recipe = importer.check_recipe(importer.load_recipe("celegans-witvliet2021"))
    record = importer.downloads()["witvliet2021-bossdb"]
    assert recipe["sources"] == ["witvliet2021-bossdb"] and recipe["license"] == "CC BY 4.0" == record["license"][:9]
    assert record["save_as"] == Path(recipe["edges"]["file"]).name and len(record["sha256"]) == 64
    assert record["bytes"] < importer.MAX_DOWNLOAD and recipe["edges"]["post_split"] == ","
    neurons = importer.read_table(importer._resolve(recipe, recipe["neurons"]))
    assert len(neurons["neuron"]) == len(set(neurons["neuron"])) == 180
    assert all(n.startswith(c) for n, c in zip(neurons["neuron"], neurons["class"]))
    assert set(neurons["side"]) == {"left", "right", "center"}
    table = importer.read_table(importer.transmitter_table_path(recipe))
    assert set(neurons["class"]) <= set(table["value"]) and set(table["column"]) == {"class"}
    assert set(table["transmitter"]) <= set(recipe["signs"]["table"])
    # Glutamate counts as excitatory by default (an assumption the rule's text states with its known exceptions).
    assert recipe["signs"]["table"]["glutamate"] == 1 == recipe["signs"]["table"]["acetylcholine and glutamate"]
    assert recipe["signs"]["table"]["acetylcholine"] == 1 and recipe["signs"]["table"]["gaba"] == -1
    assert recipe["signs"]["table"]["acetylcholine and gaba"] is None and recipe["signs"]["table"]["dopamine"] is None
    assert "GLC-3" in recipe["signs"]["text"] and "doi:10.1038/nn.2526" in " ".join(recipe["citations"])
    assert all("doi:10.7554/eLife.95402" in source for source in table["source"])


@pytest.mark.skipif(not (WORM / "vast_export_ID.zip").is_file(),
                    reason="the worm connectome is not downloaded (scripts/import_connectome.py fetch celegans-witvliet2021)")
def test_worm_recipe_imports_dataset_8_and_runs_open_loop(tmp_path, monkeypatch):
    monkeypatch.setattr(connectome, "LOCAL_DIR", tmp_path)
    summary = importer.build(importer.load_recipe("celegans-witvliet2021"), out_dir=tmp_path)
    data = connectome.load_circuit("celegans-witvliet2021")
    # The authors' count: one synapse per listed partner. Muscles, glia and fragments (42 names) are dropped.
    assert summary["neurons"] == 180 and summary["connections"] == 1939 and summary["synapses"] == 7125
    assert summary["report"]["unlisted_neurons"]["count"] == 42 and summary["report"]["self_loops"]["count"] == 5
    assert set(data.transmitter[data.members("AVA")]) == {"acetylcholine"} and len(data.members("AVA")) == 2
    assert set(data.transmitter[data.members("ASH")]) == {"glutamate"} and data.body == "none"
    assert data.sign_rule["signs"]["glutamate"] == 1 and data.sign_rule["signs"]["unknown"] is None
    p = ConnectomeParameters(circuit="celegans-witvliet2021", synapse_threshold=1, global_gain=.01)
    excluded = toolkit.open_loop(p, drive=[("ASH", "both", .5)], measure=["AVA"], ms=200)
    assumed = toolkit.open_loop(p.model_copy(update={"other_transmitters": "excitatory"}), drive=[("ASH", "both", .5)],
                                measure=["AVA"], ms=200)
    assert 0 < excluded["rows"][0]["baseline"] <= assumed["rows"][0]["baseline"]  # glutamatergic ASH reaches AVA
    # With glutamate unsigned, as before this default, the same input reaches nothing.
    unsigned = importer.load_recipe("celegans-witvliet2021")
    unsigned["signs"]["table"]["glutamate"] = None
    importer.build(unsigned, out_dir=tmp_path, name="worm-unsigned")
    off = toolkit.open_loop(p.model_copy(update={"circuit": "worm-unsigned"}), drive=[("ASH", "both", .5)],
                            measure=["AVA"], ms=200)
    assert off["rows"][0]["baseline"] == 0


def test_the_app_lists_imported_circuits_honestly_and_refuses_them_in_the_workbench(mini, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from digitalfly.main import create_app
    monkeypatch.setattr("digitalfly.simulation.experiment.ROOT", tmp_path)
    monkeypatch.setattr("digitalfly.main.ROOT", tmp_path)
    app = create_app(RunConfig(engine="toy"), render=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        assert app.state.worker.ready.wait(10)
        graphs = {g["key"]: g for g in client.get("/api/explore/graphs").json()["graphs"]}
        assert graphs["mini-brain"]["species"] == "Synthetic animal" and graphs["mini-brain"]["body"] == "none"
        assert "species" not in graphs["fafb783-dna02"]
        partners = client.get("/api/explore/partners", params={"graph": "mini-brain", "query": "OutD",
                                                               "threshold": 1}).json()
        assert "the circuit file's rule" in partners["rule"]
        config = {"engine": "toy", "neural_model": "connectome", "connectome_parameters": {"circuit": "mini-brain"}}
        refused = client.post("/api/reset", json=config)
        assert refused.status_code == 422 and "no steering readout and no body" in refused.text


def test_an_imported_circuit_for_the_fly_body_runs_closed_loop_and_exports_its_own_texts(tmp_path, local):
    from digitalfly import provenance
    from digitalfly.simulation.experiment import Experiment
    importer.build(recipe(tmp_path, name="mini-fly-body", defaults={"body": "fly", "readout_types": ["OutD"],
                                                                     "input": {"super_class": "sensory"}}), out_dir=local)
    data = connectome.load_circuit("mini-fly-body")
    assert data.body == "fly" and data.defaults["readout_types"] == ["OutD"]
    config = RunConfig(engine="toy", seed=3, neural_model="connectome",
                       connectome_parameters=ConnectomeParameters(circuit="mini-fly-body", global_gain=.05, synapse_threshold=1))
    exp = Experiment(config, render=False)
    try:
        for _ in range(20):
            exp.advance()
        run = Path(exp.export(tmp_path / "runs")["path"])
    finally:
        exp.close()
    meta = json.loads((run / "metadata.json").read_text())
    neural = meta["neural"]
    assert neural["dataset"].startswith("synthetic test") and neural["species"] == "Synthetic animal"
    assert neural["signs"]["glutamate"] == "+1 (assumed)" and "cell types OutD" not in neural["input_mapping"]
    assert "default input (super class sensory)" in neural["input_mapping"]
    manifest = json.loads((run / provenance.MANIFEST_FILE).read_text())
    text = provenance.methods_paragraph(manifest)
    assert "predicted neurotransmitters" not in text and "the circuit file's rule" in text
    licence = [n for n in manifest["@graph"] if n.get("@id") == "#license-circuit"]
    assert licence and licence[0]["name"] == "CC0 1.0"


def _script(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / f"scripts/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_command_lines_import_a_table_and_run_it_open_loop(tmp_path, local, monkeypatch, capsys):
    (tmp_path / "neurons.csv").write_text(NEURONS.replace(",L,", ",left,").replace(",R,", ",right,"))
    (tmp_path / "edges.csv").write_text(EDGES)
    (tmp_path / "signs.json").write_text(json.dumps(MAMMAL))
    flags = ["table", "--name", "mini-brain", "--neurons", str(tmp_path / "neurons.csv"), "--edges", str(tmp_path / "edges.csv"),
             "--id-column", "id", "--cell-type-column", "type", "--side-column", "side", "--super-class-column", "class",
             "--transmitter-column", "nt", "--signs", str(tmp_path / "signs.json"), "--pre-column", "pre",
             "--post-column", "post", "--weight-column", "syn", "--species", "Synthetic animal", "--dataset", "synthetic",
             "--release", "test", "--coverage", "eight neurons", "--license", "CC0 1.0", "--citation", "A test fixture.",
             "--input-super-class", "sensory", "--out-dir", str(local), "--write-recipe", str(tmp_path / "made.json")]
    _script("import_connectome").main(flags)
    assert "8 neurons, 9 connections, 57 synapses" in capsys.readouterr().out
    data = connectome.load_circuit("mini-brain")
    assert data.provenance["build"]["command"] == ["table", "--name", "mini-brain"]  # no local paths
    assert json.loads((tmp_path / "made.json").read_text())["signs"]["table"]["glutamate"] == 1
    with pytest.raises(SystemExit):
        _script("import_connectome").main([f for f in flags if f not in ("--citation", "A test fixture.")])
    assert "--citation" in capsys.readouterr().err  # argparse refuses an import without a citation
    toolkit_cli = _script("toolkit")
    out = tmp_path / "report"
    monkeypatch.setattr(sys, "argv", ["toolkit.py", "open-loop", "--set", "circuit=mini-brain", "--set", "global_gain=.05",
                                      "--set", "synapse_threshold=1", "--drive", "SensA=0.5", "--silence", "InhC",
                                      "--measure", "OutD", "--out", str(out)])
    toolkit_cli.main()
    printed = capsys.readouterr().out
    assert "| OutD |" in printed and "Synthetic animal" in printed
    saved = json.loads(out.with_suffix(".json").read_text())
    assert saved["rows"][0]["change"] > 0 and saved["provenance"]["circuits"][0]["name"] == "mini-brain"
    monkeypatch.setattr(sys, "argv", ["toolkit.py", "open-loop-scan", "--set", "circuit=mini-brain", "--set", "global_gain=.05",
                                      "--set", "synapse_threshold=1", "--drive", "SensA@left=0.5", "--target", "OutD",
                                      "--out", str(tmp_path / "scan")])
    toolkit_cli.main()
    assert json.loads((tmp_path / "scan.json").read_text())["rows"][0]["cell_type"] in ("SensA", "InterB")
    monkeypatch.setattr(sys, "argv", ["toolkit.py", "bias", "--set", "circuit=mini-brain"])
    with pytest.raises(SystemExit, match="no steering readout and no body"):
        toolkit_cli.main()
