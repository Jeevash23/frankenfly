"""The Parts page's answers (digitalfly/parts.py) and named sets of parts (digitalfly/data/partsets.py), checked by
hand on the toy circuit of conftest.py and on a six-region cortex with relative weights."""
import json
import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from digitalfly import parts
from digitalfly.api.models import RunConfig
from digitalfly.data import importer, partsets, presets
from digitalfly.main import create_app
from digitalfly.neural import connectome
from conftest import write_circuit
from test_region_level import region_recipe

# The toy circuit, by type: LCa → DNx 22 synapses, LCa → DNy 16, LCa → Spd 10 (acetylcholine, excitatory); Inh → DNx
# 13 (GABA and glutamate, inhibitory); Spd → Inh 6 and Solo → DNx 5 (excitatory). Classes: central (Inh, Spd, Solo:
# 4 neurons), descending (DNx, DNy: 4) and visual_projection (LCa: 2).


@pytest.fixture
def local(tmp_path, monkeypatch):
    folder = tmp_path / "local"
    monkeypatch.setattr(connectome, "LOCAL_DIR", folder)
    write_circuit(folder)
    importer.build(region_recipe(tmp_path), out_dir=folder)
    return folder


@pytest.fixture
def configs(tmp_path, monkeypatch):
    folder = tmp_path / "configs"
    folder.mkdir()
    monkeypatch.setattr(presets, "CONFIG_DIR", folder)
    return folder


@pytest.fixture
def client(tmp_path, local, configs, monkeypatch):
    for module in ("digitalfly.simulation.experiment", "digitalfly.main", "digitalfly.data.research"):
        monkeypatch.setattr(f"{module}.ROOT", tmp_path)
    app = create_app(RunConfig(engine="toy"), render=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        assert app.state.worker.ready.wait(10)
        yield client


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def refused(response, status, words):
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    text = detail if isinstance(detail, str) else json.dumps(detail)
    assert words in text, text


# --------------------------------------------------------------------------------------------------------- parts

def test_a_brain_is_listed_by_its_classes_with_counts_that_add_up(client):
    brain = ok(client.get("/api/parts", params={"circuit": "toy-brain"}))
    assert [c["name"] for c in brain["classes"]] == ["central", "descending", "visual_projection"]
    central, descending, visual = brain["classes"]
    assert (central["cell_types"], central["neurons"], central["left"], central["right"], central["other"]) == \
        (3, 4, 2, 1, 1)
    assert (descending["neurons"], visual["neurons"]) == (4, 2)
    assert visual["weight_out"] == 48 and descending["weight_in"] == 56 and central["weight_in"] == 16
    assert brain["signs"] == {"excitatory": 59, "inhibitory": 13, "unsigned": 0}
    assert brain["sides"] == {"left": 5, "right": 4, "other": 1}
    assert brain["words"] == {"group": "super class", "part": "cell type", "member": "neuron", "amount": "synapses"}
    assert brain["build_threshold"] == 5 and brain["relative"] is False and brain["total_weight"] == 72
    assert brain["labels"]["signs"].startswith("assumed") and brain["labels"]["structure"].startswith("data-derived")


def test_cell_types_page_by_class_strongest_first_and_by_search(client):
    page = ok(client.get("/api/parts/types", params={"circuit": "toy-brain", "super_class": "central"}))
    assert [t["cell_type"] for t in page["cell_types"]] == ["Inh", "Spd", "Solo"] and page["total"] == 3
    inh = page["cell_types"][0]
    assert (inh["sign"], inh["weight_in"], inh["weight_out"], inh["left"], inh["right"]) == ("inhibitory", 6, 13, 1, 1)
    named = ok(client.get("/api/parts/types", params={"circuit": "toy-brain", "order": "name", "limit": 2,
                                                       "offset": 1}))
    assert named["total"] == 6 and [t["cell_type"] for t in named["cell_types"]] == ["DNy", "Inh"]
    found = ok(client.get("/api/parts/types", params={"circuit": "toy-brain", "q": "dn"}))
    assert [t["cell_type"] for t in found["cell_types"]] == ["DNx", "DNy"]


def test_the_class_matrix_sums_synapses_and_splits_them_by_sign(client):
    m = ok(client.get("/api/parts/matrix", params={"circuit": "toy-brain"}))
    assert [r["key"] for r in m["rows"]] == ["central", "descending", "visual_projection"]
    cells = {(m["rows"][i]["key"], m["columns"][j]["key"]): rest for i, j, *rest in m["cells"]}
    assert cells[("visual_projection", "descending")] == [38, 38, 0, 0]
    assert cells[("central", "descending")] == [18, 5, 13, 0]
    assert cells[("central", "central")] == [6, 6, 0, 0] and len(cells) == 4
    assert m["block_amount"] == m["shown_amount"] == 72 and m["left_out"] == {"rows": 0, "columns": 0, "amount": 0}
    assert (m["largest"], m["smallest"]) == (38, 6)


def test_the_type_matrix_keeps_the_strongest_and_says_what_it_left_out(client):
    params = {"circuit": "toy-brain", "level": "cell_type", "rows": ["visual_projection"],
              "columns": ["descending", "central"], "limit": 2}
    m = ok(client.get("/api/parts/matrix", params=params))
    assert [r["key"] for r in m["rows"]] == ["LCa"]
    assert [c["key"] for c in m["columns"]] == ["DNx", "DNy"]
    assert m["left_out"] == {"rows": 0, "columns": 3, "amount": 10} and m["block_amount"] == 48
    # A focused type is always shown, grouped with its class (central before descending).
    focused = ok(client.get("/api/parts/matrix", params={**params, "focus": "Spd"}))
    assert [c["key"] for c in focused["columns"]] == ["Spd", "DNx"]
    assert [c["group"] for c in focused["columns"]] == ["central", "descending"]


def test_one_part_close_up_has_its_sides_transmitters_and_strongest_partners(client):
    dnx = ok(client.get("/api/parts/type", params={"circuit": "toy-brain", "cell_type": "DNx"}))
    assert (dnx["neurons"], dnx["left"], dnx["right"], dnx["sign"], dnx["weight_in"]) == (2, 1, 1, "excitatory", 40)
    assert [(p["cell_type"], p["amount"], p["inhibitory"]) for p in dnx["inputs"]] == \
        [("LCa", 22, 0), ("Inh", 13, 13), ("Solo", 5, 0)]
    assert dnx["inputs"][0]["share"] == pytest.approx(0.55) and dnx["outputs"] == [] and dnx["input_types"] == 3
    inh = ok(client.get("/api/parts/type", params={"circuit": "toy-brain", "cell_type": "inh", "limit": 1}))
    assert inh["cell_type"] == "Inh"  # a unique case-insensitive match
    assert {t["name"]: t["sign"] for t in inh["transmitters"]} == {"gaba": "inhibitory", "glutamate": "inhibitory"}
    assert [p["cell_type"] for p in inh["outputs"]] == ["DNx"] and inh["self_amount"] == 0


def test_members_page_by_side_strongest_first(client):
    lca = ok(client.get("/api/parts/members", params={"circuit": "toy-brain", "cell_type": "LCa"}))
    assert [(m["id"], m["side"], m["amount_out"]) for m in lca["members"]] == [("4", "right", 25), ("3", "left", 23)]
    left = ok(client.get("/api/parts/members", params={"circuit": "toy-brain", "cell_type": "LCa", "side": "left"}))
    assert left["total"] == 1 and left["members"][0]["id"] == "3"
    paged = ok(client.get("/api/parts/members", params={"circuit": "toy-brain", "cell_type": "LCa", "offset": 1,
                                                         "limit": 1}))
    assert paged["total"] == 2 and [m["id"] for m in paged["members"]] == ["3"]


@pytest.mark.parametrize("path, params, status, words", [
    ("/api/parts", {"circuit": "no-such-brain"}, 404, "There is no circuit named no-such-brain."),
    ("/api/parts", {"circuit": "../configs"}, 422, "pattern"),
    ("/api/parts", {"circuit": "Toy-Brain"}, 422, "pattern"),
    ("/api/parts/types", {"circuit": "toy-brain", "super_class": "nowhere"}, 422, "no super class named 'nowhere'"),
    ("/api/parts/types", {"circuit": "toy-brain", "limit": 501}, 422, "less than or equal to 500"),
    ("/api/parts/type", {"circuit": "toy-brain", "cell_type": "DNz"}, 422, "no cell type named 'DNz'"),
    ("/api/parts/type", {"circuit": "toy-brain"}, 422, "cell_type"),
    ("/api/parts/type", {"circuit": "toy-brain", "cell_type": "x" * 121}, 422, "at most 120"),
    ("/api/parts/members", {"circuit": "toy-brain", "cell_type": "LCa", "side": "up"}, 422, "side"),
    ("/api/parts/matrix", {"circuit": "toy-brain", "level": "neuron"}, 422, "level"),
    ("/api/parts/matrix", {"circuit": "toy-brain", "limit": 1}, 422, "greater than or equal to 2"),
    ("/api/parts/matrix", {"circuit": "toy-brain", "limit": 151}, 422, "less than or equal to 150"),
    ("/api/parts/matrix", {"circuit": "toy-brain", "rows": ["nowhere"]}, 422, "no super class named 'nowhere'"),
    ("/api/parts/matrix", {"circuit": "toy-brain", "focus": "DNx"}, 422, "needs the cell-type level"),
    ("/api/parts/matrix", {"circuit": "toy-brain", "level": "cell_type", "focus": "DNz"}, 422, "no cell type named"),
    ("/api/parts/matrix", {"circuit": "toy-brain", "rows": ["central"] * 61}, 422, "at most 60 groups"),
])
def test_every_refusal_is_a_sentence(client, path, params, status, words):
    refused(client.get(path, params=params), status, words)


def test_region_level_brains_speak_of_regions_and_weights_never_synapses(client):
    brain = ok(client.get("/api/parts", params={"circuit": "toy-cortex"}))
    assert brain["relative"] is True and brain["build_threshold"] is None
    assert brain["words"] == {"group": "group", "part": "region", "member": "node", "amount": "weight"}
    assert brain["signs"]["excitatory"] == brain["signs"]["inhibitory"] == 0
    assert brain["signs"]["unsigned"] == pytest.approx(brain["total_weight"])
    assert "relative weights" in brain["labels"]["weights"] and brain["labels"]["signs"].startswith("assumed")
    v = ok(client.get("/api/parts/type", params={"circuit": "toy-cortex", "cell_type": "V"}))
    # Each region has a node in each hemisphere; weights stay real numbers (2e-8 is kept, never rounded).
    assert (v["neurons"], v["left"], v["right"], v["sign"]) == (2, 1, 1, "unsigned")
    assert v["self_amount"] == pytest.approx(0.1)  # V lh ↔ V rh, both directions
    m = ok(client.get("/api/parts", params={"circuit": "toy-cortex"}))
    assert sum(c["weight_out"] for c in m["classes"]) == pytest.approx(m["total_weight"])
    tiny = ok(client.get("/api/parts/matrix", params={"circuit": "toy-cortex", "level": "cell_type"}))
    assert tiny["smallest"] == pytest.approx(4e-8)  # M → M: 2e-8 each way between the hemispheres


def test_existing_answers_do_not_change(client):
    page = ok(client.get("/api/connectome/cell-types", params={"circuit": "toy-brain"}))
    assert set(page) == {"circuit", "total", "cell_types", "super_classes"}
    assert set(page["cell_types"][0]) == {"cell_type", "neurons", "left", "right", "super_class"}


# ------------------------------------------------------------------------------------------------------- the sets

def make(client, **changes):
    return client.post("/api/sets", json={"circuit": "toy-brain", "name": "Steering inputs",
                                          "parts": ["LCa", "Inh"], **changes})


def test_a_set_is_saved_listed_renamed_edited_and_deleted(client, configs):
    created = ok(make(client, parts=["LCa", " Inh", "LCa"]), 201)
    assert created["parts"] == ["LCa", "Inh"] and created["status"] == {"circuit_exists": True, "changed": False,
                                                                        "missing": []}
    sha = connectome.load_circuit("toy-brain").sha256
    assert created["circuit_sha256"] == sha and len(created["id"]) == 12
    listed = ok(client.get("/api/sets", params={"circuit": "toy-brain"}))
    assert [s["name"] for s in listed["sets"]] == ["Steering inputs"] and listed["writable"] is True
    assert ok(client.get("/api/sets", params={"circuit": "toy-cortex"}))["sets"] == []
    renamed = ok(client.put(f"/api/sets/{created['id']}", json={"name": "  LC  inputs "}))
    assert renamed["name"] == "LC inputs" and renamed["parts"] == ["LCa", "Inh"]
    edited = ok(client.put(f"/api/sets/{created['id']}", json={"parts": ["DNx"]}))
    assert edited["name"] == "LC inputs" and edited["parts"] == ["DNx"]
    # One file under configs/local/, written whole, with no partial file left.
    assert sorted(p.name for p in (configs / "local").iterdir()) == ["part-sets.json"]
    saved = json.loads((configs / "local/part-sets.json").read_text())
    assert saved["format"] == "digitalfly-part-sets" and saved["sets"][0]["parts"] == ["DNx"]
    assert ok(client.delete(f"/api/sets/{created['id']}")) == {"deleted": created["id"]}
    assert ok(client.get("/api/sets"))["sets"] == []
    refused(client.delete(f"/api/sets/{created['id']}"), 404, "no saved set")


@pytest.mark.parametrize("changes, status, words", [
    ({"parts": ["LCa", "Nope"]}, 422, "has no part named Nope"),
    ({"parts": [f"T{i}" for i in range(8)]}, 422, "T0, T1, T2, T3, T4 and 3 more"),
    ({"circuit": "no-such-brain"}, 404, "There is no circuit named no-such-brain."),
    ({"circuit": "../configs"}, 422, "pattern"),
    ({"name": "../../evil"}, 422, "without slashes"),
    ({"name": "a<b>"}, 422, "angle brackets"),
    ({"name": "   "}, 422, "name"),
    ({"name": "x" * 61}, 422, "at most 60"),
    ({"parts": []}, 422, "at least 1"),
    ({"parts": ["LCa"] * 501}, 422, "at most 500"),
    ({"parts": ["x" * 121]}, 422, "at most 120"),
    ({"extra": 1}, 422, "Extra inputs"),
])
def test_every_set_refusal_is_a_sentence(client, configs, changes, status, words):
    refused(make(client, **changes), status, words)
    assert not (configs / "local/part-sets.json").exists()


def test_names_are_unique_per_circuit_and_the_count_is_limited(client, monkeypatch):
    ok(make(client), 201)
    refused(make(client, name="steering INPUTS"), 409, "already has a set named steering INPUTS")
    ok(make(client, circuit="toy-cortex", parts=["V"]), 201)  # the same name in another brain
    other = ok(make(client, name="Other"), 201)
    refused(client.put(f"/api/sets/{other['id']}", json={"name": "Steering inputs"}), 409, "already has a set")
    monkeypatch.setattr(partsets, "SET_LIMIT", 3)
    refused(make(client, name="Fourth"), 409, "3 sets are saved already")


def test_set_ids_never_reach_a_path(client, configs, tmp_path):
    ok(make(client), 201)
    outside = tmp_path / "outside.json"
    outside.write_text("keep")
    for bad in ["abc", "..", "ABCDEF123456", "0123456789abc", "..%2Foutside.json", "%2e%2e"]:
        assert client.put(f"/api/sets/{bad}", json={"name": "x"}).status_code in (404, 405)
        assert client.delete(f"/api/sets/{bad}").status_code in (404, 405)
    assert outside.read_text() == "keep" and len(ok(client.get("/api/sets"))["sets"]) == 1


def test_a_large_body_is_refused_before_it_is_read(client):
    huge = {"circuit": "toy-brain", "name": "big", "parts": ["x" * 120] * 600}
    refused(client.post("/api/sets", json=huge), 413, "too large")
    refused(client.put("/api/sets/0123456789ab", json=huge), 413, "too large")


def test_a_changed_circuit_names_the_parts_it_lost_instead_of_failing(client, local):
    created = ok(make(client, parts=["Solo", "LCa"]), 201)
    path = local / "toy-brain.json"
    data = json.loads(path.read_text())
    data["lookups"]["cell_type"] = ["Lone" if t == "Solo" else t for t in data["lookups"]["cell_type"]]
    path.write_text(json.dumps(data))
    os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 10**9))
    listed = ok(client.get("/api/sets"))["sets"][0]
    assert listed["status"] == {"circuit_exists": True, "changed": True, "missing": ["Solo"]}
    assert listed["parts"] == ["Solo", "LCa"]  # kept as saved
    refused(client.put(f"/api/sets/{created['id']}", json={"parts": ["Solo"]}), 422, "no part named Solo")
    edited = ok(client.put(f"/api/sets/{created['id']}", json={"parts": ["LCa", "Lone"]}))
    assert edited["status"]["changed"] is False and edited["circuit_sha256"] == connectome.load_circuit("toy-brain").sha256
    path.unlink()
    gone = ok(client.get("/api/sets"))["sets"][0]["status"]
    assert gone == {"circuit_exists": False, "changed": True, "missing": ["LCa", "Lone"]}


def test_a_damaged_or_linked_file_is_reported_and_never_overwritten(client, configs, tmp_path):
    folder = configs / "local"
    folder.mkdir()
    store = folder / "part-sets.json"
    store.write_text("{not json")
    refused(client.get("/api/sets"), 503, "cannot be read")
    refused(make(client), 503, "cannot be read")
    assert store.read_text() == "{not json"
    store.unlink()
    target = tmp_path / "elsewhere.json"
    target.write_text(json.dumps({"sets": []}))
    store.symlink_to(target)
    refused(client.get("/api/sets"), 503, "is a link")
    refused(make(client), 503, "is a link")
    assert json.loads(target.read_text()) == {"sets": []}


def test_an_unwritable_folder_says_so(client, configs, monkeypatch):
    def fail(*args, **kwargs):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(partsets.tempfile, "mkstemp", fail)
    refused(make(client), 503, "Sets cannot be saved in")
    assert not (configs / "local/part-sets.json").exists()


def test_the_file_size_is_limited(client, monkeypatch):
    monkeypatch.setattr(partsets, "SIZE_LIMIT", 300)
    refused(make(client), 409, "would pass")
