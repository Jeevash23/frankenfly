"""Edited brains, second round: what an independent review found, each as a test that failed before its fix. Names held
across processes and suffixes, undirected brains edited by unordered pairs, chains through shuffled-wiring draws,
reports on an edited brain, bounds on the work of one edit, weights too small to load, fly copies that keep their
format-2 wording, the "in use" protection, and labels."""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
from digitalfly import edits, nulls
from digitalfly.api.models import ConnectomeParameters
from digitalfly.neural import connectome
from digitalfly.neural.connectome import ConnectomeCircuit, describe_signs
from test_edits import client, cut, local, saved, toolkit_script, write_loops  # noqa: F401 (fixtures)

ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------------------------- 1. one name, one file

HOLD = """
import sys, time
sys.path.insert(0, {src!r})
from pathlib import Path
from digitalfly import edits
with edits.name_lock(Path({folder!r}), {name!r}):
    print("held", flush=True)
    time.sleep(30)
"""


def test_a_name_being_saved_by_another_process_is_refused(local):
    holder = subprocess.Popen([sys.executable, "-c", HOLD.format(src=str(ROOT / "backend/src"), folder=str(local),
                                                                  name="edit-held")],
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        with pytest.raises(edits.EditConflict, match="being saved or deleted by another process"):
            edits.save("toy-brain", [cut("LCa", "DNx")], name="held")
        with pytest.raises(edits.EditConflict, match="being saved or deleted by another process"):
            edits.delete("edit-held")
        assert not list(local.glob("edit-held*"))
    finally:
        holder.kill()
        holder.wait()
    edits.save("toy-brain", [cut("LCa", "DNx")], name="held")  # free again once the other process is gone
    assert [p.name for p in local.glob("edit-held*")] == ["edit-held.json"]
    assert not [p.name for p in local.iterdir() if p.name.startswith(".") and "held" in p.name]


RACE = """
import sys, time
sys.path.insert(0, {src!r})
from pathlib import Path
from digitalfly.neural import connectome
connectome.LOCAL_DIR = Path({folder!r})
from digitalfly import edits
start = float(sys.argv[1])
ok = 0
for i in range({n}):
    while time.time() < start + i * 0.05:
        pass
    try:
        edits.save({parent!r}, [{{"op": "remove", "parts": {{"types": ["Solo"]}}}}], name=f"race{{i}}")
        ok += 1
    except edits.EditConflict:
        pass
print(ok)
"""


def test_two_processes_saving_the_same_names_from_json_and_numpy_parents_leave_one_file_each(local):
    from conftest import write_circuit
    write_circuit(local, "toy-npz", fmt="npz")
    n = 30
    import time
    start = time.time() + 2.5
    runs = [subprocess.Popen([sys.executable, "-c", RACE.format(src=str(ROOT / "backend/src"), folder=str(local), n=n,
                                                                parent=parent), str(start)],
                             stdout=subprocess.PIPE, text=True) for parent in ("toy-brain", "toy-npz")]
    saves = sum(int(r.communicate(timeout=120)[0].strip()) for r in runs)
    files = sorted(p.name for p in local.glob("edit-race*"))
    stems = [Path(f).stem for f in files]
    assert len(stems) == len(set(stems)) == n == saves
    assert len(edits.list_edits()) == n


# ---------------------------------------------------------------------------------------------- 2. undirected brains

def symmetric(data) -> bool:
    w = {(int(a), int(b)): float(s) for a, b, s in zip(data.pre, data.post, data.synapses)}
    return all(w.get((b, a)) == s for (a, b), s in w.items())


def test_an_undirected_brain_is_edited_by_unordered_pairs_and_stays_valid_for_every_null(local):
    parent = connectome.load_circuit("toy-cortex")
    assert nulls.undirected(parent) and symmetric(parent)
    r = edits.save("toy-cortex", [
        {"op": "cut", "pre": {"types": ["V"]}, "post": {"types": ["M"]}},
        {"op": "scale", "pre": {"types": ["F"]}, "post": {"types": ["M"]}, "factor": .25},
        {"op": "add", "pre": {"types": ["V"]}, "post": {"types": ["F"]}, "pairs": "crossing", "amount": .01}],
        name="ud")
    copy = saved("edit-ud")
    assert copy.weight_info["direction"] == "undirected" and symmetric(copy)
    first = r["report"]["operations"][0]
    # V-M is connected on each side (0.2 each way): two pairs, four connections.
    assert first["changes"]["pairs_removed"] == 2 and first["changes"]["connections_removed"] == 4
    assert first["text"].startswith("Cut V onto M (both directions, as the brain is undirected). 2 pairs")
    assert r["report"]["operations"][2]["changes"]["pairs_added"] == 2  # V-F across the midline: two new pairs
    assert r["report"]["operations"][2]["changes"]["connections_added"] == 4
    p = ConnectomeParameters(circuit="edit-ud", synapse_threshold=1, other_transmitters="excitatory", input_types=["V"])
    for family in nulls.FAMILIES + nulls.REGION:
        try:
            d = nulls.draw(copy, family, 0, parameters=p)
        except ValueError as exc:
            assert "positions" in str(exc) or "geometry" in str(exc), (family, exc)
            continue
        assert len(d.pre)


# ---------------------------------------------------------------------------------------------- 3. chains through draws

def test_every_step_of_a_chain_through_a_shuffled_draw_is_recorded_truthfully(local):
    write_loops(local)
    edits.save("loops", [cut("A", "B", pairs="same-side")], name="x")
    data = connectome.load_circuit("edit-x")
    d = nulls.draw(data, "weights", seed=1, parameters=ConnectomeParameters(circuit="edit-x", synapse_threshold=1))
    path = nulls.save_draw(data, d)
    draw = connectome.load_circuit(path.stem)
    label = connectome.structure_label(draw)
    assert "rewired" in label and "edit" in label and "not measured wiring" in label
    r = edits.save(path.stem, [{"op": "sign", "parts": {"types": ["A"]}, "sign": "inhibitory"}], name="y")
    y = saved("edit-y")
    steps = [(c["name"], c["kind"]) for c in y.edit["chain"]]
    assert steps == [("loops", "measured"), ("edit-x", "edited"), (path.stem, "null draw")]
    assert [c["kind"] for c in r["report"]["chain"]] == ["measured", "edited", "null draw"]
    assert "null_draw" not in y.provenance
    label = connectome.structure_label(y)
    assert "rewired" in label and "changed by 2 edits" in label
    listed = {c["name"]: c for c in connectome.list_circuits()}
    assert "null_draw" not in listed["edit-y"] and listed["edit-y"]["edited"]["root"] == "loops"
    assert listed[path.stem]["null_draw"]["parent"] == "edit-x"


# ---------------------------------------------------------------------------------------------- 4. reports on an edit

def test_a_shuffled_wiring_report_on_an_edited_brain_never_calls_it_measured(local, tmp_path, monkeypatch, capsys):
    write_loops(local)
    edits.save("loops", [cut("A", "B", pairs="same-side")], name="nl")
    module = toolkit_script()
    monkeypatch.setattr("sys.argv", ["toolkit.py", "nulls", "--set", "circuit=edit-nl", "--set", "synapse_threshold=1",
                                     "--families", "weights", "--draws", "2", "--open-measure", "B",
                                     "--open-drive", "A=0.5", "--out", str(tmp_path / "n")])
    module.main()
    text = (tmp_path / "n.md").read_text()
    assert text.startswith("Edited: a what-if copy of loops")
    text = text.replace("not measured wiring", "")  # the label's own words
    assert "measured wiring" not in text and "Measured" not in text and "the measured one" not in capsys.readouterr().out
    assert "the edited brain" in text
    report = json.loads((tmp_path / "n.json").read_text())
    assert report["edited"]["parent"] == "loops" and "measured" not in report["comparison"]["scope"]
    assert report["labels"]["structure"].startswith("edited:")


# ---------------------------------------------------------------------------------------------- 5. bounded work

def test_the_total_work_of_one_edit_is_bounded(local, monkeypatch):
    monkeypatch.setattr(edits, "ADD_TOTAL_LIMIT", 3)
    add = {"op": "add", "pre": {"types": ["DNy"]}, "post": {"types": ["DNx"]}, "pairs": "same-side", "amount": 6}
    add2 = {"op": "add", "pre": {"types": ["Solo"]}, "post": {"types": ["DNy", "LCa"]}, "amount": 6}
    with pytest.raises(edits.EditRefused, match="at most 3 connections in all"):
        edits.preview("toy-brain", [add, add2])
    monkeypatch.setattr(edits, "WORK_LIMIT", 25)  # connections × operations
    with pytest.raises(edits.EditRefused, match="too large to work out at once"):
        edits.preview("toy-brain", [cut("LCa", "DNx"), cut("Inh", "DNx"), cut("Solo", "DNx")])


# ---------------------------------------------------------------------------------------------- 6. always loadable

@pytest.mark.parametrize("factor", [5e-324, 1e-320, 1e-310])
def test_a_factor_that_would_leave_a_weight_unloadable_is_refused(local, factor):
    with pytest.raises(edits.EditRefused, match="too small"):
        edits.preview("toy-cortex", [{"op": "scale", "pre": {"types": ["V"]}, "post": {"types": ["M"]}, "factor": factor}])
    with pytest.raises(edits.EditRefused, match="too small"):
        edits.preview("toy-cortex", [{"op": "add", "pre": {"types": ["V"]}, "post": {"types": ["F"]},
                                      "pairs": "same-side", "amount": factor}])


def test_a_copy_that_does_not_load_is_never_declared_saved(local, monkeypatch):
    monkeypatch.setattr(edits, "content", lambda edit, report=None: (b'{"format": "digitalfly-circuit"}', ".json"))
    with pytest.raises(edits.EditRefused, match="could not be loaded"):
        edits.save("toy-brain", [cut("LCa", "DNx")], name="broken")
    assert not list(local.glob("edit-broken*")) and not [p for p in local.iterdir() if p.name.startswith(".")]


# ---------------------------------------------------------------------------------------------- 7. format-2 wording

def test_a_sign_edit_of_a_format_2_fly_keeps_its_readout_keys_columns_and_input_wording(local):
    edits.save("full-brain", [{"op": "sign", "parts": {"types": ["Inh"]}, "sign": "excitatory"}], name="fly2")
    a = ConnectomeCircuit(ConnectomeParameters(circuit="full-brain"))
    b = ConnectomeCircuit(ConnectomeParameters(circuit="edit-fly2"))
    assert b.unit_names == a.unit_names and "Visual input L" in b.unit_names
    assert b.description()["input_mapping"] == a.description()["input_mapping"]
    before, after = describe_signs(a.data, "excluded"), describe_signs(b.data, "excluded")
    assert {k: after[k] for k in before} == before
    assert after["gaba (set excitatory by an edit)"].startswith("+1")
    assert (local / "full-brain.json").read_text().startswith('{"format": "digitalfly-circuit", "version": 2')


# ---------------------------------------------------------------------------------------------- 8. in use

def test_every_job_kind_and_the_running_app_count_as_in_use(client, local, monkeypatch):
    client.post("/api/edits", json={"parent": "toy-brain", "operations": [cut("LCa", "DNx")], "name": "busy"})
    jobs = client.app.state.jobs
    real = jobs.active
    monkeypatch.setattr(jobs, "active", lambda kind, target=None: (
        [SimpleNamespace(circuit="edit-busy", target="connectome-edit-busy")] if kind == "scorecard"
        else real(kind, target)))
    assert "in use" in client.delete("/api/edits/edit-busy").json()["detail"]
    assert client.get("/api/edits/busy").json() == {"busy": ["edit-busy"]}
    monkeypatch.setattr(jobs, "active", real)
    assert client.delete("/api/edits/edit-busy").status_code == 200


def test_the_command_line_asks_the_running_app_before_it_replaces_or_deletes(local, tmp_path, monkeypatch, capsys):
    module = toolkit_script()
    edits.save("toy-brain", [cut("LCa", "DNx")], name="cli")
    apps = tmp_path / "apps"
    monkeypatch.setattr(edits, "APPS_DIR", apps)
    apps.mkdir()
    # An app whose process is alive (this one) but where nothing listens any more: it stopped without saying, so its
    # note is dropped.
    import socket
    closed = socket.socket()
    closed.bind(("127.0.0.1", 0))
    port = closed.getsockname()[1]
    closed.close()
    (apps / "gone.json").write_text(json.dumps({"pid": os.getpid(), "url": f"http://127.0.0.1:{port}"}))
    assert edits.apps_busy(apps) == (set(), []) and not (apps / "gone.json").exists()
    # An app that is running and listening but does not answer: the command line cannot tell, so it refuses.
    mute = socket.socket()
    mute.bind(("127.0.0.1", 0))
    mute.listen(1)
    (apps / "x.json").write_text(json.dumps({"pid": os.getpid(), "url": f"http://127.0.0.1:{mute.getsockname()[1]}"}))
    monkeypatch.setattr("sys.argv", ["toolkit.py", "edit", "--delete", "edit-cli"])
    with pytest.raises(SystemExit, match="cannot tell whether"):
        module.main()
    mute.close()
    # An app that answers and uses the edit.
    monkeypatch.setattr(edits, "_ask_app", lambda url: {"edit-cli"})
    with pytest.raises(SystemExit, match="in use"):
        module.main()
    monkeypatch.setattr(edits, "_ask_app", lambda url: set())
    module.main()
    assert not (local / "edit-cli.json").exists()


# ---------------------------------------------------------------------------------------------- 9. labels

def test_a_sign_set_back_in_a_child_edit_leaves_no_edited_mark(local):
    edits.save("full-brain", [{"op": "sign", "parts": {"types": ["Inh"]}, "sign": "excitatory"}], name="s1")
    edits.save("edit-s1", [{"op": "sign", "parts": {"types": ["Inh"]}, "sign": "inhibitory"}], name="s2")
    s2 = saved("edit-s2")
    assert "edited" not in s2.sign_rule
    assert not connectome.signs_label(s2).startswith("edited:")


def test_a_scorecard_on_an_edit_carries_the_edit_and_its_hash(local):
    from digitalfly import scorecard
    edits.save("toy-brain", [cut("Inh", "DNx")], name="sc")
    card = scorecard.run(scorecard.Target("connectome", circuit="edit-sc"), engine="toy", seeds=[1], tests=[])
    assert card["model"]["edited"]["parent"] == "toy-brain"
    assert card["model"]["circuit_sha256"] == saved("edit-sc").sha256
    plain = scorecard.run(scorecard.Target("connectome", circuit="toy-brain"), engine="toy", seeds=[1], tests=[])
    assert "edited" not in plain["model"] and "circuit_sha256" not in plain["model"]
