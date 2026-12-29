"""The app starts experiments as background jobs and reads their reports: open-loop runs and scans, shuffled-wiring
comparisons with the declarative open-loop score, recipe imports, the report list and its path safety. Every folder
is patched to the test's own, in the job processes too, so nothing touches the circuits, recipes or runs on disk."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from conftest import write_circuit
from test_open_brain import EDGES, MAMMAL, NEURONS
from digitalfly import nulls, toolkit
from digitalfly.api.models import ConnectomeParameters, RunConfig
from digitalfly.data import experiments, importer, reports
from digitalfly.main import create_app
from digitalfly.neural import connectome

ROOT = Path(__file__).resolve().parents[2]
FINISHED = ("done", "failed", "cancelled")
# Runs a script with the test's folders, read from DF_TEST_FOLDERS, and waits for DF_TEST_GATE (a file) when set.
RUNNER = """import json, os, runpy, sys, time
from pathlib import Path
sys.path.insert(0, {src!r})
folders = json.loads(os.environ["DF_TEST_FOLDERS"])
gate = os.environ.get("DF_TEST_GATE")
deadline = time.monotonic() + 60
while gate and not Path(gate).exists() and time.monotonic() < deadline:
    time.sleep(.02)
from digitalfly.neural import connectome
from digitalfly.data import importer
connectome.LOCAL_DIR = importer.OUT_DIR = Path(folders["local"])
importer.RECIPES, importer.CACHE = Path(folders["recipes"]), Path(folders["cache"])
importer.DOWNLOADS = Path(folders["downloads"])
script = sys.argv[1]
sys.argv = sys.argv[1:]
runpy.run_path(script, run_name="__main__")
"""
SUGGESTED = {"other_transmitters": "excitatory", "synapse_threshold": 1, "global_gain": .05}


def mini_recipe(name="mini-brain", **changes):
    """The synthetic two-sided brain of test_open_brain (no body, a self-connection), with tables in the cache."""
    return {"format": importer.RECIPE_FORMAT, "version": 1, "name": name, "title": "Synthetic mini brain",
            "species": "Synthetic animal", "specimen": "none: a test fixture", "dataset": "synthetic", "release": "test",
            "coverage": "eight neurons", "license": "CC0 1.0", "citations": ["A test fixture, not biological data."],
            "neurons": {"file": "mini/neurons.csv", "id": "id", "cell_type": "type", "side": "side",
                        "side_values": {"L": "left", "R": "right"}, "super_class": "class", "transmitter": "nt"},
            "edges": {"file": "mini/edges.csv", "pre": "pre", "post": "post", "weight": "syn"},
            "signs": MAMMAL, "defaults": {"body": "none", "input": {"super_class": "sensory"},
                                          "suggested_parameters": SUGGESTED}, **changes}


@pytest.fixture
def folders(tmp_path, monkeypatch):
    places = {"local": tmp_path / "local", "recipes": tmp_path / "recipes", "cache": tmp_path / "cache",
              "downloads": tmp_path / "downloads.json"}
    monkeypatch.setattr(connectome, "LOCAL_DIR", places["local"])
    monkeypatch.setattr(importer, "OUT_DIR", places["local"])
    monkeypatch.setattr(importer, "RECIPES", places["recipes"])
    monkeypatch.setattr(importer, "CACHE", places["cache"])
    monkeypatch.setattr(importer, "DOWNLOADS", places["downloads"])
    (places["cache"] / "mini").mkdir(parents=True)
    (places["cache"] / "mini/neurons.csv").write_text(NEURONS)
    (places["cache"] / "mini/edges.csv").write_text(EDGES)
    places["recipes"].mkdir()
    (places["recipes"] / "mini-brain.json").write_text(json.dumps(mini_recipe()))
    importer.build(importer.load_recipe("mini-brain"), out_dir=places["local"])
    write_circuit(places["local"])  # toy-brain: a format-2 circuit with a body (readout DNx)
    monkeypatch.setenv("DF_TEST_FOLDERS", json.dumps({k: str(v) for k, v in places.items()}))
    runner = tmp_path / "runner.py"
    runner.write_text(RUNNER.format(src=str(ROOT / "backend/src")))
    monkeypatch.setattr(experiments, "script_command",
                        lambda script, arguments: [sys.executable, str(runner), str(ROOT / "scripts" / script), *arguments])
    return places


@pytest.fixture
def client(tmp_path, folders, monkeypatch):
    for module in ("digitalfly.simulation.experiment", "digitalfly.main", "digitalfly.data.research"):
        monkeypatch.setattr(f"{module}.ROOT", tmp_path)
    app = create_app(RunConfig(engine="toy"), render=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        assert app.state.worker.ready.wait(10)
        yield client


def follow(client, job, timeout=240):
    deadline = time.monotonic() + timeout
    while job["status"] not in FINISHED and time.monotonic() < deadline:
        time.sleep(.1)
        job = next(j for j in client.get("/api/jobs").json()["jobs"] if j["id"] == job["id"])
    assert job["status"] in FINISHED, job
    return job


def start(client, path, body, status=202):
    response = client.post(path, json=body)
    assert response.status_code == status, response.text
    return response.json()


def refused(client, path, body, status=422):
    response = client.post(path, json=body)
    assert response.status_code == status, (body, response.text)
    detail = response.json()["detail"]
    return detail if isinstance(detail, str) else "; ".join(d["message"] for d in detail)


def mini(**settings):
    return ConnectomeParameters(circuit="mini-brain", **{**SUGGESTED, **settings})


# ------------------------------------------------------------------------------------- the declarative score

def test_the_open_loop_score_is_the_open_loop_experiments_numbers(folders):
    spec = nulls.open_loop_score(["OutD", "InhC"], [("SensA", "both", .5)], [{"name": "InhC", "mode": "silence"}])
    p = mini()
    scores = nulls.open_loop_scores(p, None, spec)
    direct = {r["cell_type"]: r for r in toolkit.open_loop(p, [{"name": "InhC", "mode": "silence"}],
                                                          [("SensA", "both", .5)], ["OutD", "InhC"])["rows"]}
    assert scores["open_loop.activity.OutD"] == pytest.approx(direct["OutD"]["manipulated"], abs=1e-15)
    assert scores["open_loop.change.OutD"] == pytest.approx(direct["OutD"]["change"], abs=1e-15)
    assert scores["open_loop.activity.InhC"] == pytest.approx(direct["InhC"]["manipulated"], abs=1e-15)
    assert scores["open_loop.change.OutD"] > 0  # its inhibition removed
    plain = nulls.open_loop_scores(p, None, nulls.open_loop_score(["OutD"], [("SensA", "both", .5)]))
    assert plain == {"open_loop.activity.OutD": pytest.approx(direct["OutD"]["baseline"], abs=1e-15)}
    # One canonical form, whatever the input looks like, so the task hash depends only on what is scored.
    assert nulls.open_loop_score(["OutD"], [{"cell_type": "SensA", "value": .5}]) == \
        nulls.open_loop_score(["OutD"], [("SensA", "both", .5)])
    for bad, message in ((dict(measure=[]), "at least one"), (dict(measure=["OutD", "OutD"]), "once"),
                         (dict(measure=["OutD"], drive=[("SensA", "both", 1.5)]), "0 to 1"),
                         (dict(measure=["OutD"], ms=0), "1-10,000 ms"),
                         (dict(measure=["OutD"], ms=100, average_ms=200), "averaging window"),
                         (dict(measure=["OutD"], manipulations=[{"name": "InhC", "mode": "silence"},
                                                                {"name": "InhC", "side": "left", "mode": "scale",
                                                                 "value": 2}]), "one intervention per side")):
        with pytest.raises(ValueError, match=message):
            nulls.open_loop_score(**bad)


def test_the_open_loop_score_is_part_of_the_task_hash(folders):
    p, sha = mini(), connectome.load_circuit("mini-brain").sha256
    one = nulls.open_loop_score(["OutD"], [("SensA", "both", .5)])

    def identity(*specs):
        return nulls.task_hash(p, sha, "degree", 0, list(specs), "repair", 0)
    assert identity(one) == identity(nulls.open_loop_score(["OutD"], [{"cell_type": "SensA", "value": .5}]))
    for other in (nulls.open_loop_score(["InhC"], [("SensA", "both", .5)]),
                  nulls.open_loop_score(["OutD"], [("SensA", "left", .5)]),
                  nulls.open_loop_score(["OutD"], [("SensA", "both", .5)], ms=400),
                  nulls.open_loop_score(["OutD"], [("SensA", "both", .5)], [{"name": "InhC", "mode": "silence"}])):
        assert identity(other) != identity(one)
    assert identity("builtin") != identity("builtin", one)
    # The built-in scores' identity is what it was, so earlier comparisons still resume.
    assert nulls.score_identity(["builtin"]) == ["builtin"]


@pytest.mark.parametrize("circuit", ["mini-brain", "toy-brain"])
def test_the_open_loop_score_runs_with_and_without_a_body_and_with_one_or_two_workers(folders, circuit):
    """Without a body (mini-brain, which has a measured self-connection) the score stands alone; with one (toy-brain)
    it runs next to the built-in turn scores. Worker processes load the measured file the planner resolved, so a
    circuit in a folder of the test's own scores the same with one worker and two."""
    if circuit == "mini-brain":
        p, spec = mini(), nulls.open_loop_score(["OutD"], [("SensA", "both", .5)])
        scores = (spec,)
        with pytest.raises(ValueError, match="no steering readout and no body"):
            nulls.plan(p, ["degree"], 2, scores=("builtin", spec))
    else:
        p = ConnectomeParameters(circuit="toy-brain", global_gain=.05)
        spec = nulls.open_loop_score(["DNx", "Inh"], [("LCa", "left", .8)], [{"name": "Inh", "mode": "silence"}])
        scores = ("builtin", spec)
    one = nulls.run(p, ["weights", "degree"], draws=2, scores=scores, workers=1)
    two = nulls.run(p, ["weights", "degree"], draws=2, scores=scores, workers=2)
    assert [r["error"] for r in one] == [None] * 5
    assert json.dumps(one, sort_keys=True, default=str) == json.dumps(two, sort_keys=True, default=str)
    names = set(one[0]["scores"])
    if circuit == "mini-brain":
        assert names == {"open_loop.activity.OutD"} and one[0]["scores"]["open_loop.activity.OutD"] > 0
        assert len({r["scores"]["open_loop.activity.OutD"] for r in one}) > 1  # rewiring moves it
    else:
        assert {"equal_input_turn", "open_loop.activity.DNx", "open_loop.change.Inh"} <= names
    comparison = nulls.compare(one)
    assert comparison["families"][0]["scores"]["open_loop.activity." + ("OutD" if circuit == "mini-brain" else "DNx")]["n"] == 2


def test_the_nulls_command_scores_a_bodiless_circuit_with_the_open_loop_score_and_resumes(folders, tmp_path):
    out = tmp_path / "runs/toolkit/n"
    env = {**os.environ}
    runner = [sys.executable, str(tmp_path / "runner.py"), str(ROOT / "scripts/toolkit.py")]
    command = runner + ["nulls", "--set=circuit=mini-brain", "--suggested", "--families=weights,degree", "--draws=2",
                        "--open-drive=SensA=0.5", "--open-measure=OutD", "--open-silence=InhC@both", f"--out={out}"]
    done = subprocess.run(command, capture_output=True, text=True, cwd=ROOT, timeout=600, env=env)
    assert done.returncode == 0, done.stderr + done.stdout
    assert "has no body, so the built-in turn scores are left out" in done.stdout
    assert "**open_loop.activity.OutD**" in done.stdout and "**open_loop.change.OutD**" in done.stdout
    assert "Positive turn" not in done.stdout and "Open-loop score (engineered drive, no body)" in done.stdout
    report = json.loads(out.with_suffix(".json").read_text())
    assert report["scores"][0]["open_loop"]["measure"] == ["OutD"] and report["errors"] == 0
    assert report["parameters"]["other_transmitters"] == "excitatory"  # --suggested
    again = subprocess.run(command + ["--resume"], capture_output=True, text=True, cwd=ROOT, timeout=600, env=env)
    assert again.returncode == 0 and "Scoring 0 of 5" in again.stdout
    changed = [c if c != "--open-measure=OutD" else "--open-measure=InhC" for c in command] + ["--resume"]
    again = subprocess.run(changed, capture_output=True, text=True, cwd=ROOT, timeout=600, env=env)
    assert again.returncode == 0 and "Scoring 5 of 5" in again.stdout  # another score is another task
    lonely = subprocess.run(runner + ["nulls", "--set=circuit=mini-brain", "--open-drive=SensA=0.5", "--draws=1"],
                            capture_output=True, text=True, cwd=ROOT, timeout=600, env=env)
    assert lonely.returncode != 0 and "add --open-measure" in lonely.stderr


# ------------------------------------------------------------------------------------------------- the API

def test_an_open_loop_job_saves_a_report_the_app_lists_and_reads(client):
    body = {"circuit": "mini-brain", "suggested": True, "drive": [{"cell_type": "SensA", "value": .5}],
            "manipulations": [{"name": "InhC", "mode": "silence"}], "measure": ["OutD", "InhC"], "ms": 300}
    accepted = start(client, "/api/experiments/open-loop", body)
    job, report_id = accepted["job"], accepted["report"]
    assert job["kind"] == "open-loop" and job["target"] == report_id and report_id.startswith("app:")
    assert report_id.endswith("-open-loop") and job["label"] == "Open loop: mini-brain"
    job = follow(client, job)
    assert job["status"] == "done" and job["result"] == {"report": report_id, "complete": True}, job
    listed = client.get("/api/reports").json()
    item = listed["reports"][0]
    assert item["id"] == report_id and item["command"] == "open-loop" and item["circuit"] == "mini-brain"
    assert item["source"] == "app" and set(item["files"]) == {"json", "csv", "md"} and listed["total"] == 1
    assert item["result"].startswith("Silencing InhC raised OutD ")  # one line, the same in the list and the detail
    assert item["result"].endswith(", with SensA driven at 0.5.")
    assert client.get(f"/api/reports/{report_id}").json()["result"] == item["result"]
    detail = client.get(f"/api/reports/{report_id}").json()
    rows = {r["cell_type"]: r for r in detail["summary"]["rows"]}
    direct = toolkit.open_loop(mini(), [{"name": "InhC", "mode": "silence"}], [("SensA", "both", .5)],
                               ["OutD", "InhC"], ms=300)
    expected = {r["cell_type"]: r["change"] for r in direct["rows"]}["OutD"]
    assert rows["OutD"]["change"] == pytest.approx(expected, abs=1e-12) and expected > 0
    assert "| OutD |" in detail["markdown"] and detail["error"] is None and detail["truncated"] == {}
    assert detail["summary"]["parameters"]["global_gain"] == .05  # the suggested parameters were used
    for kind, media in (("json", "application/json"), ("csv", "text/csv"), ("md", "text/markdown")):
        response = client.get(detail["downloads"][kind])
        assert response.status_code == 200 and response.headers["content-type"].startswith(media)
        assert "attachment" in response.headers["content-disposition"]
    assert json.loads(client.get(detail["downloads"]["json"]).content)["rows"] == \
        json.loads(json.dumps(detail["summary"]["rows"]))
    assert client.get(f"/api/reports/{report_id}/files/statistics").status_code == 404
    assert client.get(f"/api/reports/{report_id}/files/exe").status_code == 422
    # Overrides on top of the suggested parameters, sent to the command line as JSON values, and a different drive
    # on each side of one type.
    body = {**body, "parameters": {"synapse_threshold": 2, "spiking": {"synapse_weight_mv": .5}}, "measure": ["OutD"],
            "drive": [{"cell_type": "SensA", "side": "left", "value": .2}, {"cell_type": "SensA", "side": "right",
                                                                            "value": .9}]}
    job = follow(client, start(client, "/api/experiments/open-loop", body)["job"])
    saved = client.get(f"/api/reports/{job['result']['report']}").json()["summary"]["parameters"]
    assert saved["synapse_threshold"] == 2 and saved["global_gain"] == .05 and saved["spiking"]["synapse_weight_mv"] == .5
    drive = client.get(f"/api/reports/{job['result']['report']}").json()["summary"]["drive"]
    assert drive == [{"cell_type": "SensA", "side": "left", "value": .2}, {"cell_type": "SensA", "side": "right", "value": .9}]


def test_an_open_loop_trace_job_saves_its_series_and_the_page_reads_them_whole(client):
    body = {"circuit": "mini-brain", "suggested": True, "drive": [{"cell_type": "SensA", "value": .5}],
            "manipulations": [{"name": "InhC", "mode": "silence"}], "ms": 300, "average_ms": 50,
            "events": [{"at_ms": 100, "action": "release", "cell_type": "InhC"},
                       {"at_ms": 150, "action": "scale", "cell_type": "InterB", "side": "left", "value": .5},
                       {"at_ms": 200, "action": "drive", "cell_type": "SensA", "value": .9}]}
    accepted = start(client, "/api/experiments/open-loop-trace", body)
    job, report_id = accepted["job"], accepted["report"]
    assert job["kind"] == "open-loop-trace" and report_id.endswith("-open-loop-trace")
    assert job["label"] == "Open loop over time: mini-brain (3 switches)"
    job = follow(client, job)
    assert job["status"] == "done" and job["result"] == {"report": report_id, "complete": True}, job
    assert job["progress"] == 1  # the command says how far its two runs are
    detail = client.get(f"/api/reports/{report_id}").json()
    assert detail["command"] == "open-loop-trace" and set(detail["files"]) == {"json", "csv", "md"}
    summary = detail["summary"]
    direct = toolkit.open_loop_trace(mini(), [{"name": "InhC", "mode": "silence"}], [("SensA", "both", .5)], None,
                                     300, 50, events=body["events"], significant=9)
    assert summary["trace"] == json.loads(json.dumps(direct["trace"])) and detail["truncated"] == {}
    assert summary["rows"] == json.loads(json.dumps(direct["rows"]))
    assert [e["text"] for e in summary["events"]] == ["release InhC", "scale InterB (left) ×0.5", "drive SensA at 0.9"]
    assert "| 100 ms | release InhC |" in detail["markdown"]


def test_trace_requests_are_checked_before_anything_is_queued(client):
    good = {"circuit": "mini-brain", "suggested": True, "drive": [{"cell_type": "SensA", "value": .5}], "ms": 300}
    path = "/api/experiments/open-loop-trace"
    event = {"at_ms": 100, "action": "silence", "cell_type": "InhC"}
    cases = [({"events": [{**event, "at_ms": 300}]}, "outside the 300 ms run"),
             ({"events": [{**event, "at_ms": -1}]}, "greater than or equal to 0"),
             ({"events": [{**event, "cell_type": "Nope"}]}, "Nope, which is not a cell type in the mini-brain circuit"),
             ({"events": [{**event, "action": "release"}]}, "InhC is not changed then"),
             ({"events": [{**event, "value": 1}]}, "take none"),
             ({"events": [{**event, "action": "scale"}]}, "need a value"),
             ({"events": [{**event, "action": "scale", "value": 3}]}, "from 0 to 2"),
             ({"events": [{**event, "action": "activate", "value": 5}]}, "With rate dynamics"),
             ({"events": [{**event, "action": "drive", "value": 2}]}, "from 0 to 1"),
             ({"events": [{**event, "action": "jump"}]}, "'silence', 'scale'"),
             ({"events": [{**event, "cell_type": " InhC"}]}, "starts or ends with a space"),
             ({"events": [event, {**event, "action": "scale", "value": .5}]}, "so does another switch"),
             ({"events": [event] * 65}, "at most 64 items"),
             ({"record_every_ms": 0}, "greater than or equal to 1"),
             ({"record_every_ms": 301}, "record_every_ms"),
             ({"ms": 5000, "record_every_ms": 1}, "at most 1,000 samples"),
             ({"events": [{**event, "colour": "red"}]}, "Extra inputs")]
    for change, message in cases:
        assert message in refused(client, path, {**good, **change}), change
    assert client.get("/api/jobs").json()["jobs"] == []


def test_experiment_requests_are_checked_before_anything_is_queued(client):
    good = {"circuit": "mini-brain", "suggested": True, "drive": [{"cell_type": "SensA", "value": .5}],
            "measure": ["OutD"]}
    path = "/api/experiments/open-loop"
    cases = [({"circuit": "no-such-circuit"}, "There is no circuit named no-such-circuit"),
             ({"circuit": "../etc"}, "pattern"),
             ({"drive": [{"cell_type": "Nope", "value": .5}]}, "Not a cell type in the mini-brain circuit (drive): Nope"),
             ({"drive": [{"cell_type": "SensA", "value": 1.5}]}, "less than or equal to 1"),
             ({"drive": [{"cell_type": "SensA", "side": "middle", "value": .5}]}, "'both', 'left' or 'right'"),
             ({"drive": [{"cell_type": " SensA", "value": .5}]}, "starts or ends with a space"),
             ({"drive": [{"cell_type": "SensA", "value": .5}, {"cell_type": "SensA", "side": "left", "value": .2}]},
              "SensA (left) is driven twice"),
             ({"measure": ["Nope"]}, "(measure): Nope"),
             ({"measure": ["OutD", "OutD"]}, "List each cell type once"),
             ({"manipulations": [{"name": "Nope", "mode": "silence"}]}, "Not a cell type in the mini-brain circuit: Nope"),
             ({"manipulations": [{"name": "InhC", "mode": "activate", "value": 5}]}, "With rate dynamics"),
             ({"manipulations": [{"name": "InhC", "mode": "silence"}, {"name": "InhC", "mode": "silence"}]},
              "addressed twice"),
             ({"ms": 100, "average_ms": 200}, "averaging window"), ({"ms": 0}, "greater than or equal to 1"),
             ({"parameters": {"global_gain": 5}}, "less than or equal to 1"),
             ({"parameters": {"circuit": "toy-brain"}}, "Extra inputs"),
             ({"parameters": {"input_types": ["Nope"]}}, "Nope is not a cell type"),
             ({"parameters": {"readout_types": ["InhC"], "readout_weights": {"OutD": 2}}}, "not read out"),
             ({"parameters": {"synapse_threshold": 1000}}, "nothing would spread"),
             ({"extra": 1}, "Extra inputs")]
    for change, message in cases:
        assert message in refused(client, path, {**good, **change}), change
    assert "suggests no starting parameters" in refused(client, path, {"circuit": "toy-brain", "suggested": True})
    assert client.get("/api/jobs").json()["jobs"] == []  # nothing was queued
    # The app's own origin checks apply: another site, a form post and an oversized body are refused.
    assert client.post(path, json=good, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.post(path, content="circuit=mini-brain",
                       headers={"Content-Type": "application/x-www-form-urlencoded"}).status_code == 415
    huge = {**good, "measure": ["x" * 120] * 600}
    assert client.post(path, json=huge).status_code == 413
    assert client.post("/api/connectome/import", json={"recipe": "mini-brain"},
                       headers={"Origin": "http://localhost:9999"}).status_code == 403
    assert client.get("/api/jobs").json()["jobs"] == []


def test_a_scan_job_ranks_types_and_scan_requests_are_checked(client):
    path = "/api/experiments/open-loop-scan"
    good = {"circuit": "mini-brain", "suggested": True, "drive": [{"cell_type": "SensA", "value": .5}],
            "target": ["OutD"], "ms": 200}
    for change, message in (({"mode": "scale"}, "need a value"), ({"value": 1}, "silencing takes none"),
                            ({"mode": "scale", "value": 3}, "from 0 to 2"),
                            ({"mode": "activate", "value": 3}, "With rate dynamics"),
                            ({"target": []}, "at least 1 item"), ({"target": ["Nope"]}, "(target): Nope"),
                            ({"types": ["OutD"]}, "Nothing is left to scan"), ({"workers": 5}, "less than or equal to 4"),
                            ({"types": ["Nope"]}, "(types): Nope")):
        assert message in refused(client, path, {**good, **change}), change
    accepted = start(client, path, {**good, "workers": 2})
    job = follow(client, accepted["job"])
    assert job["status"] == "done" and job["progress"] == 1, job
    detail = client.get(f"/api/reports/{accepted['report']}").json()
    rows = detail["summary"]["rows"]
    assert {r["cell_type"] for r in rows} == {"SensA", "InterB", "InhC"} and rows[0]["cell_type"] in ("SensA", "InterB")
    assert detail["summary"]["target"] == ["OutD"] and "| InhC |" in detail["markdown"]


def test_other_gains_give_the_open_loop_numbers_at_each_gain(folders):
    p, silence = mini(), [{"name": "InhC", "mode": "silence"}]
    drive, measure = [("SensA", "both", .5)], ["OutD", "InterB"]
    found = toolkit.open_loop_gains(p, silence, drive, measure, ms=200)
    assert found["gain"] == .05 and found["gains"][4] == .05 and len(found["gains"]) == 9
    assert found["gains"][0] == pytest.approx(.0125) and found["gains"][-1] == pytest.approx(.2)
    for k, gain in enumerate(found["gains"]):
        alone = {r["cell_type"]: r for r in toolkit.open_loop(mini(global_gain=gain), silence, drive, measure, ms=200)["rows"]}
        for row in found["rows"]:
            assert (row["baseline"][k], row["manipulated"][k]) == \
                (alone[row["cell_type"]]["baseline"], alone[row["cell_type"]]["manipulated"]), (gain, row["cell_type"])
    here = toolkit.open_loop(p, silence, drive, measure, ms=200)["rows"]
    assert [r["cell_type"] for r in found["rows"]] == [r["cell_type"] for r in here]
    # The model takes a gain up to 1, so the nine stop there. Gains asked for keep the experiment's own among them.
    assert toolkit.gain_values(mini(global_gain=.6))[-1] <= 1 and len(toolkit.gain_values(mini(global_gain=.6))) == 6
    assert toolkit.gain_values(p, [.1, .01, .1]) == [.01, .05, .1]
    for bad, message in ((dict(gains=[.05]), "other than the experiment's own"), (dict(gains=[2]), "at most 1"),
                         (dict(gains=[0]), "above 0")):
        with pytest.raises(ValueError, match=message):
            toolkit.gain_values(p, **bad)
    with pytest.raises(ValueError, match="no global gain"):
        toolkit.gain_values(mini(dynamics="spiking"))
    with pytest.raises(ValueError, match="gain above 0"):
        toolkit.gain_values(mini(global_gain=0))


def test_a_gains_job_saves_one_report_and_refuses_what_has_no_gain_to_change(client):
    path = "/api/experiments/open-loop-gains"
    good = {"circuit": "mini-brain", "suggested": True, "drive": [{"cell_type": "SensA", "value": .5}],
            "manipulations": [{"name": "InhC", "mode": "silence"}], "measure": ["OutD"], "ms": 200}
    for change, message in (({"fitted": True}, "chosen by its fit"), ({"measure": ["Nope"]}, "(measure): Nope"),
                            ({"parameters": {"dynamics": "spiking"}}, "no global gain"),
                            ({"gains": [0]}, "greater than 0"), ({"gains": []}, "at least 1 item"),
                            ({"gains": [.05]}, "other than the experiment's own")):
        assert message in refused(client, path, {**good, **change}), change
    accepted = start(client, path, good)
    assert accepted["job"]["kind"] == "open-loop-gains" and accepted["job"]["label"] == "Open loop at 9 gains: mini-brain"
    job = follow(client, accepted["job"])
    assert job["status"] == "done" and job["progress"] == 1, job
    detail = client.get(f"/api/reports/{accepted['report']}").json()
    direct = toolkit.open_loop_gains(mini(), good["manipulations"], [("SensA", "both", .5)], ["OutD"], ms=200)
    assert detail["summary"]["gains"] == direct["gains"] and detail["summary"]["rows"] == json.loads(json.dumps(direct["rows"]))
    assert detail["result"].startswith("Silencing InhC raised OutD at all 9 gains from 0.013 to 0.200")
    csv = client.get(detail["downloads"]["csv"]).text.splitlines()
    assert csv[0].startswith("cell_type,driven,manipulated_type,gain,baseline") and len(csv) == 10
    assert "0.05 (own)" in detail["markdown"]


def test_a_nulls_job_with_the_open_loop_score_and_its_report(client):
    path = "/api/experiments/nulls"
    score = {"drive": [{"cell_type": "SensA", "value": .5}], "measure": ["OutD"]}
    good = {"circuit": "mini-brain", "suggested": True, "families": ["weights", "degree"], "draws": 3, "open_loop": score}
    for change, message in (({"open_loop": None}, "has no body"), ({"builtin": True}, "has no body"),
                            ({"modes": ["fixed", "retuned"]}, "Use fixed mode"), ({"draws": 1001}, "less than or equal to 1000"),
                            ({"families": ["degree", "degree"]}, "once"), ({"families": ["nope"]}, "'weights'"),
                            ({"families": [], "draws": 3}, "at least 1 item"),
                            ({"workers": 5}, "less than or equal to 4"),
                            ({"open_loop": {**score, "measure": ["Nope"]}}, "open_loop.measure"),
                            ({"open_loop": {**score, "measure": []}}, "at least 1 item"),
                            ({"open_loop": {**score, "score": "x.py:f"}}, "Extra inputs"),
                            ({"save": True}, "Extra inputs"), ({"score": ["x.py:f"]}, "Extra inputs")):
        assert message in refused(client, path, {**good, **change}), change
    big = {**good, "families": list(nulls.FAMILIES), "draws": 1000, "modes": ["fixed", "retuned"]}
    assert "At most 20,000 wirings" in refused(client, path, big)
    toy = {"circuit": "toy-brain", "families": ["degree"], "draws": 1, "modes": ["retuned"],
           "parameters": {"dynamics": "spiking"}}
    assert "rate dynamics" in refused(client, path, toy)
    accepted = start(client, path, {**good, "workers": 2})
    job = follow(client, accepted["job"])
    assert job["status"] == "done" and job["result"]["complete"] and job["progress"] == 1, job
    detail = client.get(f"/api/reports/{accepted['report']}").json()
    summary = detail["summary"]
    assert "rows" not in summary and detail["truncated"] == {"rows": 7}
    families = {f["family"]: f for f in summary["comparison"]["families"]}
    stats = families["degree"]["scores"]["open_loop.activity.OutD"]
    assert stats["n"] == 3 and stats["real"] > 0 and stats["p_two_sided"] is not None
    assert set(summary["first_draw_preservation"]["degree"]) >= {"ok", "claims", "violations"}
    assert summary["first_draw_preservation"]["degree"]["ok"]
    assert "**open_loop.activity.OutD**" in detail["markdown"] and set(detail["files"]) == {"json", "csv", "md",
                                                                                            "statistics", "jsonl"}
    assert client.get(detail["downloads"]["statistics"]).status_code == 200
    # A circuit with a body: the built-in scores and the open-loop score together.
    body = {"circuit": "toy-brain", "families": ["weights"], "draws": 2, "parameters": {"global_gain": .05},
            "open_loop": {"drive": [{"cell_type": "LCa", "side": "left", "value": .8}], "measure": ["DNx"]}}
    job = follow(client, start(client, path, body)["job"])
    assert job["status"] == "done", job
    real = client.get(f"/api/reports/{job['result']['report']}").json()["summary"]["comparison"]["real"]["scores"]
    assert {"equal_input_turn", "open_loop.activity.DNx"} <= set(real)


def test_jobs_queue_one_of_a_kind_and_a_cancelled_job_leaves_no_report(client):
    path = "/api/experiments/nulls"
    slow = {"circuit": "mini-brain", "suggested": True, "families": list(nulls.FAMILIES), "draws": 400,
            "open_loop": {"drive": [{"cell_type": "SensA", "value": .5}], "measure": ["OutD"]}}
    first = start(client, path, slow)
    second = start(client, path, {**slow, "draws": 1})
    assert second["job"]["status"] == "queued" and first["report"] != second["report"]
    assert follow(client, client.post(f"/api/jobs/{first['job']['id']}/cancel", json={}).json()["job"])["status"] \
        == "cancelled"
    assert follow(client, second["job"])["status"] == "done"  # the next one starts once the first is over
    listed = [r["id"] for r in client.get("/api/reports").json()["reports"]]
    assert listed == [second["report"]]  # the cancelled comparison saved no report
    assert client.get(f"/api/reports/{first['report']}").status_code == 404


def test_a_circuit_that_disappears_before_its_job_runs_fails_the_job_with_a_reason(client, folders, tmp_path,
                                                                                   monkeypatch):
    monkeypatch.setenv("DF_TEST_GATE", str(tmp_path / "gate"))
    body = {"circuit": "mini-brain", "suggested": True, "measure": ["OutD"]}
    accepted = start(client, "/api/experiments/open-loop", body)
    (folders["local"] / "mini-brain.json").unlink()
    (tmp_path / "gate").write_text("")
    job = follow(client, accepted["job"])
    assert job["status"] == "failed" and "There is no circuit named mini-brain" in job["error"]
    assert client.get(f"/api/reports/{accepted['report']}").status_code == 404


def test_recipes_are_listed_and_imported_by_name_only(client, folders, tmp_path, monkeypatch):
    recipes = client.get("/api/connectome/recipes").json()["recipes"]
    assert [r["name"] for r in recipes] == ["mini-brain"]
    recipe = recipes[0]
    assert recipe["species"] == "Synthetic animal" and recipe["license"] == "CC0 1.0" and recipe["imported"]
    assert recipe["sources_ready"] and {s["file"] for s in recipe["sources"]} == {"mini/neurons.csv", "mini/edges.csv"}
    assert recipe["defaults"]["suggested_parameters"] == SUGGESTED and recipe["import_blocked"] is None
    # A second recipe of a new circuit, whose import writes it.
    (folders["recipes"] / "other-brain.json").write_text(json.dumps(mini_recipe("other-brain")))
    accepted = start(client, "/api/connectome/import", {"recipe": "other-brain"})
    assert accepted["job"]["kind"] == "import" and accepted["job"]["target"] == "other-brain" and accepted["report"] is None
    job = follow(client, accepted["job"])
    assert job["status"] == "done" and job["result"]["name"] == "other-brain" and job["result"]["neurons"] == 8, job
    assert "path" not in job["result"] and str(tmp_path) not in json.dumps(job["result"])
    listed = {c["name"]: c for c in client.get("/api/connectome/circuits").json()["circuits"]}
    other = listed["other-brain"]
    assert other["body"] == "none" and other["default_input"] == {"super_class": "sensory"}
    assert other["suggested_parameters"] == SUGGESTED and other["suggested_label"].startswith("engineered")
    assert not {"default_input", "suggested_parameters", "suggested_label"} & set(listed["toy-brain"])
    assert not {"default_input", "suggested_parameters", "suggested_label"} & set(listed["fafb783-dna02"])
    assert {r["name"]: r for r in client.get("/api/connectome/recipes").json()["recipes"]}["other-brain"]["imported"]
    # Names only: no paths, no unknown recipes, and a recipe file that is a link is not a recipe.
    for name, message in (("no-such", "no committed recipe named no-such"), ("../mini-brain", "pattern"),
                          ("/etc/passwd", "pattern"), ("mini-brain.json", "no committed recipe")):
        assert message in refused(client, "/api/connectome/import", {"recipe": name})
    (folders["recipes"] / "linked.json").symlink_to(folders["recipes"] / "mini-brain.json")
    assert "no committed recipe named linked" in refused(client, "/api/connectome/import", {"recipe": "linked"})
    # Missing sources need fetch; a circuit another tool wrote is never replaced.
    (folders["recipes"] / "gone-brain.json").write_text(json.dumps(mini_recipe(
        "gone-brain", neurons={**mini_recipe()["neurons"], "file": "gone/neurons.csv"})))
    gone = {r["name"]: r for r in client.get("/api/connectome/recipes").json()["recipes"]}["gone-brain"]
    assert not gone["sources_ready"] and not gone["imported"]
    assert "Import it with fetch on" in refused(client, "/api/connectome/import", {"recipe": "gone-brain"})
    assert "nothing to fetch" in refused(client, "/api/connectome/import", {"recipe": "gone-brain", "fetch": True})
    (folders["recipes"] / "toy-brain.json").write_text(json.dumps(mini_recipe("toy-brain")))
    blocked = {r["name"]: r for r in client.get("/api/connectome/recipes").json()["recipes"]}["toy-brain"]
    assert "was not written by the importer" in blocked["import_blocked"]
    assert "not written by the importer" in refused(client, "/api/connectome/import", {"recipe": "toy-brain"}, 409)
    # While an experiment on a circuit waits or runs, that circuit is not imported again, and the other way round.
    monkeypatch.setenv("DF_TEST_GATE", str(tmp_path / "gate"))
    held = start(client, "/api/experiments/open-loop", {"circuit": "mini-brain", "suggested": True, "measure": ["OutD"]})
    assert "An experiment on the mini-brain circuit" in refused(client, "/api/connectome/import", {"recipe": "mini-brain"},
                                                                409)
    importing = start(client, "/api/connectome/import", {"recipe": "other-brain"})
    assert "already being imported" in refused(client, "/api/connectome/import", {"recipe": "other-brain"}, 409)
    assert "is being imported" in refused(client, "/api/experiments/open-loop",
                                          {"circuit": "other-brain", "suggested": True, "measure": ["OutD"]}, 409)
    (tmp_path / "gate").write_text("")
    assert follow(client, held["job"])["status"] == "done" and follow(client, importing["job"])["status"] == "done"


def test_a_table_committed_next_to_the_recipes_is_found(client, folders):
    """The worm's recipe reads one download and one table in the repository. Only the download can be missing."""
    tables = folders["recipes"] / "tables"
    tables.mkdir()
    (tables / "neurons.csv").write_text(NEURONS)
    (folders["recipes"] / "worm-brain.json").write_text(json.dumps(mini_recipe(
        "worm-brain", sources=["mini-download"], neurons={**mini_recipe()["neurons"], "file": "tables/neurons.csv"})))
    folders["downloads"].write_text(json.dumps([{"name": "mini-download", "folder": "mini", "save_as": "edges.csv",
                                                 "bytes": len(EDGES.encode()), "url": "https://example.org/edges.csv"}]))

    def listed():
        return {r["name"]: r for r in client.get("/api/connectome/recipes").json()["recipes"]}["worm-brain"]
    assert listed()["sources_ready"], listed()["sources"]
    job = follow(client, start(client, "/api/connectome/import", {"recipe": "worm-brain"})["job"])
    assert job["status"] == "done" and job["result"]["neurons"] == 8, job
    (folders["cache"] / "mini/edges.csv").unlink()
    assert not listed()["sources_ready"]
    assert {s["file"] for s in listed()["sources"] if not s["verified"]} == {"mini/edges.csv"}


def test_report_ids_cannot_leave_the_report_folders(client, tmp_path):
    toolkit_dir = tmp_path / "runs/toolkit"
    (toolkit_dir / "mcp").mkdir(parents=True)
    (toolkit_dir / "app").mkdir()
    (toolkit_dir / "mcp/20261201T000000-abcdef-open-loop.json").write_text(json.dumps(
        {"command": "open-loop", "parameters": {"circuit": "mini-brain"}, "rows": [{"value": float("nan")}]}))
    (toolkit_dir / "plain.json").write_text(json.dumps({"command": "bias", "parameters": {"circuit": "fafb783-dna02"},
                                                        "rows": list(range(1200))}))
    (toolkit_dir / "plain.csv").write_text("a\n1\n")
    (toolkit_dir / "broken.json").write_text("this is not JSON")
    (toolkit_dir / "half.json").write_text('{"command": "nulls", "parameters": {"circuit": "mini-brain"}, "rows": [1, 2')
    secret = tmp_path / "secret.json"
    secret.write_text(json.dumps({"command": "secret"}))
    (toolkit_dir / "linked.json").symlink_to(secret)
    (toolkit_dir / "app/linked-csv.json").write_text(json.dumps({"command": "x"}))
    (toolkit_dir / "app/linked-csv.csv").symlink_to(secret)
    (toolkit_dir / "deeper").mkdir()
    (toolkit_dir / "deeper/hidden.json").write_text(json.dumps({"command": "hidden"}))
    page = client.get("/api/reports").json()
    ids = {r["id"]: r for r in page["reports"]}
    assert set(ids) == {"mcp:20261201T000000-abcdef-open-loop", "plain", "half", "app:linked-csv"}
    assert page["unreadable"] == 1 and page["total"] == 4
    assert ids["mcp:20261201T000000-abcdef-open-loop"]["source"] == "agent" and ids["plain"]["source"] == "command line"
    assert ids["half"]["command"] == "nulls" and ids["half"]["circuit"] == "mini-brain"  # read from the start only
    assert ids["app:linked-csv"]["files"] == ["json"]  # a linked file is not one of its files
    assert client.get("/api/reports", params={"source": "agent"}).json()["total"] == 1
    assert client.get("/api/reports", params={"circuit": "mini-brain"}).json()["total"] == 2
    paged = client.get("/api/reports", params={"limit": 1, "offset": 1})
    assert len(paged.json()["reports"]) == 1 and paged.headers["x-total-count"] == "4"
    detail = client.get("/api/reports/mcp:20261201T000000-abcdef-open-loop").json()
    assert detail["summary"]["rows"] == [{"value": None}]  # NaN is sent as null
    plain = client.get("/api/reports/plain").json()
    assert len(plain["summary"]["rows"]) == reports.ROWS_SHOWN and plain["truncated"] == {"rows": 1200}
    assert plain["markdown"] is None and set(plain["downloads"]) == {"json", "csv"}
    half = client.get("/api/reports/half").json()
    assert half["summary"] is None and "damaged or still being written" in half["error"]
    for bad in ("broken", "linked", "app:linked", "deeper:hidden", "secret", "..", "app:..", "app%3A..%2Fsecret",
                "..%2Fsecret", "%2E%2E", "x:plain", "app:", ":plain", "app:linked-csv/files/../../secret"):
        assert client.get(f"/api/reports/{bad}").status_code == 404, bad
    assert client.get("/api/reports/app:linked-csv/files/csv").status_code == 404
    assert client.get("/api/reports/linked/files/json").status_code == 404
    assert client.get("/api/reports/deeper/hidden").status_code == 404
    # A report folder that is a link is not read at all.
    (toolkit_dir / "mcp").rename(tmp_path / "elsewhere")
    (toolkit_dir / "mcp").symlink_to(tmp_path / "elsewhere")
    assert "mcp:20261201T000000-abcdef-open-loop" not in {r["id"] for r in client.get("/api/reports").json()["reports"]}
    assert client.get("/api/reports/mcp:20261201T000000-abcdef-open-loop").status_code == 404


def test_cell_types_for_pickers(client):
    page = client.get("/api/connectome/cell-types", params={"circuit": "mini-brain"}).json()
    assert page["circuit"] == "mini-brain" and page["total"] == 4
    assert [t["cell_type"] for t in page["cell_types"]] == ["InhC", "InterB", "OutD", "SensA"]
    assert page["cell_types"][3] == {"cell_type": "SensA", "neurons": 2, "left": 1, "right": 1, "super_class": "sensory"}
    assert page["super_classes"] == ["inter", "output", "sensory"]
    found = client.get("/api/connectome/cell-types", params={"circuit": "mini-brain", "q": "in"}).json()
    assert [t["cell_type"] for t in found["cell_types"]] == ["InhC", "InterB"]
    assert client.get("/api/connectome/cell-types", params={"circuit": "mini-brain", "super_class": "inter"}).json()[
        "total"] == 2
    assert client.get("/api/connectome/cell-types", params={"circuit": "mini-brain", "limit": 1, "offset": 1}).json()[
        "cell_types"][0]["cell_type"] == "InterB"
    assert client.get("/api/connectome/cell-types", params={"circuit": "no-such"}).status_code == 404
    assert client.get("/api/connectome/cell-types", params={"circuit": "../x"}).status_code == 422
    assert client.get("/api/connectome/cell-types", params={"circuit": "mini-brain", "limit": 5000}).status_code == 422


def test_the_client_and_the_mcp_tools_reach_the_new_endpoints(client, tmp_path):
    from test_mcp import AppClient
    from digitalfly import mcp as server
    fly = AppClient(client)
    accepted = fly.open_loop("mini-brain", suggested=True, drive=[{"cell_type": "SensA", "value": .5}], measure=["OutD"])
    job = follow(client, accepted["job"])
    assert job["result"]["report"] == accepted["report"]
    assert fly.reports(command="open-loop")["reports"][0]["id"] == accepted["report"]
    assert fly.report(accepted["report"])["summary"]["rows"][0]["cell_type"] == "OutD"
    assert fly.download_report(accepted["report"], "csv", tmp_path / "x.csv")["bytes"] > 0
    assert fly.cell_types("mini-brain", q="Sens")["cell_types"][0]["cell_type"] == "SensA"
    assert fly.recipes()["recipes"][0]["name"] == "mini-brain"
    toolbox = server.Toolbox(fly, server.AuditLog(tmp_path / "audit.jsonl"))
    assert toolbox.call("list_reports", {"source": "app"})["total"] == 1
    read = toolbox.call("get_report", {"report_id": accepted["report"], "rows": 0})
    assert read["summary"]["rows"] == [] and read["truncated"]["rows"] == 1
    assert toolbox.call("list_recipes")["recipes"][0]["sources_ready"]
    assert toolbox.call("list_cell_types", {"circuit": "mini-brain"})["total"] == 4
    seen = []
    toolbox._run_process = lambda line, timeout, stem: seen.append(line) or {}
    toolbox.call("run_toolkit", {"command": "nulls", "arguments": ["--set=circuit=mini-brain", "--open-measure=OutD",
                                                                     "--open-drive=SensA=0.5", "--open-silence=InhC"]})
    assert "--open-measure=OutD" in seen[0]  # the declarative score is not code: agents may use it
    with pytest.raises(server.ToolFailure, match="--score is not available"):
        toolbox.call("run_toolkit", {"command": "nulls", "arguments": ["--score=x.py:f", "--open-measure=OutD"]})


def test_a_large_report_is_summarised_from_the_fields_before_its_rows(client, tmp_path, monkeypatch):
    """A big nulls report writes its comparison before its per-draw rows: the summary reads up to the rows and never
    parses them, and says how many it left out. A damaged one says it cannot be read."""
    folder = tmp_path / "runs/toolkit/app"
    folder.mkdir(parents=True)
    comparison = {"families": [{"family": "degree", "mode": "fixed", "scores": {"s": {"n": 3, "mean": .5}}}]}
    report = {"command": "nulls", "parameters": {"circuit": "mini-brain"}, "families": ["degree"], "draws": 3,
              "modes": ["fixed"], "comparison": comparison, "first_draw_preservation": {}, "rows": [{"x": 1}] * 4000,
              "provenance": {"git_commit": "abc"}}
    (folder / "big-nulls.json").write_text(json.dumps(report, indent=1))
    (folder / "bad-nulls.json").write_text(json.dumps(report, indent=1)[:150] + "]]]]")  # cut before its rows
    monkeypatch.setattr(reports, "FULL_LIMIT", 1000)
    detail = client.get("/api/reports/app:big-nulls").json()
    assert detail["summary"]["comparison"] == comparison and "rows" not in detail["summary"]
    assert detail["truncated"] == {"rows": 4} and detail["error"] is None and "provenance" not in detail["summary"]
    bad = client.get("/api/reports/app:bad-nulls").json()
    assert bad["summary"] is None and "cannot be read" in bad["error"]  # small enough to parse whole, and damaged
    monkeypatch.setattr(reports, "PARTIAL_LIMIT", 100)  # never reads further than this
    assert client.get("/api/reports/app:big-nulls").json()["error"].startswith("Only the first fields")
