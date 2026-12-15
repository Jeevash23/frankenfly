"""Fitting from the command line, the app and agents: the fit command and its report, determinism across worker
processes and threads, the background job with progress and cancel, two fits at once, refusals before anything is
queued, saving and listing fitted brains, open loop run as fitted, and the MCP tools. Every folder is the test's."""
import json
import os
import subprocess
from pathlib import Path
import pytest
from fitbox import fitbox
from test_app_experiments import client, folders, follow, refused, start  # noqa: F401 (fixtures)
from test_mcp import AppClient
from digitalfly import fit, mcp as server
from digitalfly.data import experiments
from digitalfly.neural import connectome

FAST = {"ms": 60, "average_ms": 20, "starts": 2, "evaluations": 40}
PARAMETERS = {"synapse_threshold": 1, "global_gain": .005}
FREE = [{"kind": "global_gain", "low": .001, "high": .1}, {"kind": "sign", "part": "U1"}]


def targets():
    return [{"drive": [{"cell_type": "IN", "value": lv}], "measure": {"type": part}, "relation": "equals",
             "value": value, "source": "planted for the test"}
            for lv, part, value in ((.3, "OUT", .05), (.3, "U1", .04), (.8, "OUT", .13), (.8, "U1", .11))]


def body(**more):
    return {"circuit": "fitbox", "parameters": PARAMETERS, "free": FREE, "targets": targets(), **FAST, **more}


@pytest.fixture
def box(folders):
    fitbox(folders["local"])
    return folders


def run_cli(arguments, tmp_path, threads=None):
    env = {**os.environ, **({"OMP_NUM_THREADS": str(threads), "OPENBLAS_NUM_THREADS": str(threads),
                             "MKL_NUM_THREADS": str(threads)} if threads else {})}
    done = subprocess.run(experiments.script_command("toolkit.py", ["fit", *arguments]), capture_output=True,
                          text=True, env=env, timeout=600)
    return done


def report_of(stem: Path) -> dict:
    report = json.loads(stem.with_name(stem.name + ".json").read_text())
    report.pop("provenance")
    report.pop("seconds")
    return report


# ------------------------------------------------------------------------------------------------- the command line

def test_the_fit_command_reads_targets_from_a_file_and_saves_a_report_and_a_fitted_brain(box, tmp_path):
    file = tmp_path / "targets.json"
    file.write_text(json.dumps({"targets": [{**t, "measure": t["measure"]["type"], "drive": ["IN=" + str(
        t["drive"][0]["value"])]} for t in targets()]}))
    stem = tmp_path / "out" / "fit"
    done = run_cli(["--set=circuit=fitbox", "--set=synapse_threshold=1", "--set=global_gain=0.005",
                    "--free=global_gain=0.001:0.1", "--free=sign:U1", f"--targets={file}", "--ms=60",
                    "--average-ms=20", "--starts=2", "--evaluations=40", "--holdout=none", f"--out={stem}",
                    "--save=cli"], tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "## Settings" in done.stdout and "Saved the fitted brain edit-fit-cli" in done.stdout
    report = report_of(stem)
    assert report["command"] == "fit" and report["targets"][0]["source"] == "planted for the test"
    assert stem.with_name("fit.md").is_file() and stem.with_name("fit.csv").is_file()
    assert connectome.load_circuit("edit-fit-cli").provenance["fit"]["errors"] == report["errors"]
    again = run_cli(["--from-report=nope", "--save=x"], tmp_path)
    assert again.returncode and "no readable report" in again.stderr
    bad = run_cli(["--set=circuit=fitbox", "--free=sign:K", f"--targets={file}"], tmp_path)
    assert bad.returncode and "already have a sign" in bad.stderr


def test_a_fit_gives_the_same_report_with_any_number_of_workers_and_threads(box, tmp_path):
    request = json.dumps(body(holdout="leave-one-out", wiring={"families": ["degree"], "draws": 2}))
    reports = []
    for k, (workers, threads) in enumerate(((1, 1), (2, 3))):
        stem = tmp_path / f"run{k}" / "fit"
        done = run_cli([f"--request={json.dumps({**json.loads(request), 'workers': workers})}", f"--out={stem}"],
                       tmp_path, threads=threads)
        assert done.returncode == 0, done.stdout + done.stderr
        report = report_of(stem)
        report["request"].pop("workers")
        reports.append(json.dumps(report, sort_keys=True))
    assert reports[0] == reports[1]


# ------------------------------------------------------------------------------------------------- the app

def test_the_app_runs_a_fit_as_a_job_and_saves_and_runs_the_fitted_brain(client, box):
    accepted = start(client, "/api/experiments/fit", body(holdout="none", note="An app fit."))
    assert accepted["job"]["kind"] == "fit" and accepted["report"].startswith("app:")
    job = follow(client, accepted["job"])
    assert job["status"] == "done" and job["progress"] == 1, job
    detail = client.get(f"/api/reports/{job['result']['report']}").json()
    assert detail["command"] == "fit" and detail["circuit"] == "fitbox"
    assert "## Settings" in detail["markdown"] and detail["summary"]["settings"][1]["label"] == "sign of U1"
    saved = start(client, "/api/fits", {"report": job["result"]["report"], "name": "app"}, status=201)
    assert saved["name"] == "edit-fit-app" and saved["title"].startswith("FITTED, not measured")
    assert refused(client, "/api/fits", {"report": job["result"]["report"], "name": "app"}, 409)
    assert refused(client, "/api/fits", {"report": "app:nothing-here", "name": "x"}, 404)
    fits = client.get("/api/fits").json()["fits"]
    assert [f["name"] for f in fits] == ["edit-fit-app"] and fits[0]["fit"]["report"] == job["result"]["report"]
    listed = next(c for c in client.get("/api/connectome/circuits").json()["circuits"] if c["name"] == "edit-fit-app")
    assert listed["fitted"]["parameters"]["global_gain"] > 0
    run = follow(client, start(client, "/api/experiments/open-loop", {
        "circuit": "edit-fit-app", "fitted": True, "drive": [{"cell_type": "IN", "value": .3}], "measure": ["OUT"],
        "ms": 60, "average_ms": 20})["job"])
    assert run["status"] == "done", run
    rows = client.get(f"/api/reports/{run['result']['report']}").json()["summary"]["rows"]
    fitted_out = detail["summary"]["targets"][0]["fitted"]["a"]
    assert abs(rows[0]["baseline"] - fitted_out) <= 1e-12
    assert "not a fitted brain" in refused(client, "/api/experiments/open-loop",
                                           {"circuit": "fitbox", "fitted": True, "measure": ["OUT"]})
    assert client.delete("/api/edits/edit-fit-app", headers={"Origin": "http://127.0.0.1:8000"}).status_code == 200


@pytest.mark.parametrize("change, words", [
    ({"free": [{"kind": "sign", "part": "K"}]}, "already have a sign"),
    ({"targets": [{**targets()[0], "measure": {"type": "NOPE"}}]}, "no cell type named"),
    ({"parameters": {"dynamics": "spiking"}}, "needs rate dynamics"),
    ({"wiring": {"families": ["geometry"]}}, "cannot use the geometry family"),
    ({"starts": 16, "evaluations": 1000, "ms": 2000, "average_ms": 10,
      "wiring": {"families": ["degree", "weights"], "draws": 50}}, "Use fewer starts"),
    ({"targets": []}, "at least 1"),
    ({"workers": 5}, "less than or equal to 4"),
])
def test_the_app_refuses_a_fit_that_cannot_run_before_it_is_queued(client, box, change, words):
    assert words in refused(client, "/api/experiments/fit", body(**change))
    assert client.get("/api/jobs").json()["jobs"] == []


def test_two_fits_queue_one_after_the_other_and_cancelling_one_leaves_no_report(client, box):
    slow = body(starts=8, evaluations=400, wiring={"families": ["degree"], "draws": 15}, holdout="none")
    first = start(client, "/api/experiments/fit", slow)
    second = start(client, "/api/experiments/fit", body(holdout="none"))
    assert second["job"]["status"] == "queued"
    assert refused(client, "/api/fits", {"report": first["report"], "name": "early"}, 404)  # nothing to save yet
    cancelled = follow(client, client.post(f"/api/jobs/{first['job']['id']}/cancel", json={}).json()["job"])
    assert cancelled["status"] == "cancelled"
    assert follow(client, second["job"])["status"] == "done"
    assert client.get(f"/api/reports/{first['report']}").status_code == 404


# ------------------------------------------------------------------------------------------------- agents

def test_agents_fit_with_targets_inline_save_and_list_fitted_brains(client, box, tmp_path):
    toolbox = server.Toolbox(AppClient(client), server.AuditLog(tmp_path / "audit" / "mcp.jsonl"))
    specs = {s.name: s for s in toolbox.specs()}
    assert specs["list_fits"].read_only and not specs["start_fit"].destructive and not specs["save_fit"].destructive
    assert specs["save_fit"].description.startswith("[writes a fitted brain (a new circuit)]")
    started = toolbox.call("start_fit", {"circuit": "fitbox", "free": FREE, "targets": targets(),
                                         "options": {**FAST, "parameters": PARAMETERS, "holdout": "none"}})
    job = follow(client, started["job"])
    assert job["status"] == "done", job
    report = toolbox.call("get_report", {"report_id": started["report"]})
    assert report["command"] == "fit"
    saved = toolbox.call("save_fit", {"report": started["report"], "name": "agent"})
    assert saved["name"] == "edit-fit-agent" and "report" not in saved
    assert [f["name"] for f in toolbox.call("list_fits")["fits"]] == ["edit-fit-agent"]
    with pytest.raises(Exception, match="pattern"):
        toolbox.call("save_fit", {"report": started["report"], "name": "../x"})
    # The command line's fit, with its targets file, is not among the toolkit commands agents may run.
    with pytest.raises(Exception, match="run_toolkit runs"):
        toolbox.call("run_toolkit", {"command": "fit", "arguments": ["--targets", "/etc/passwd"]})
    entries = [json.loads(line) for line in (tmp_path / "audit" / "mcp.jsonl").read_text().splitlines()]
    assert {"start_fit", "save_fit", "list_fits"} <= {e.get("tool") for e in entries}
