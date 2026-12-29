"""The MCP server (digitalfly.mcp): its tools against the real app through FastAPI's TestClient (no server needed),
the audit log, the guards on destructive tools, and the MCP protocol itself when the optional SDK is installed."""
import asyncio
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from digitalfly import mcp as server
from digitalfly.api.models import RunConfig
from digitalfly.client import Client, ClientError

TOY = {"engine": "toy", "neural_model": "connectome", "seed": 3, "speed": 2}
READ_ONLY = {"compare_evidence", "plan_experiment", "validate_experiment", "suggest_controls", "get_trace_window",
             "compare_reports", "check_robustness", "list_notebooks", "get_notebook", "status", "list_circuits", "list_jobs", "get_scorecards", "list_runs", "get_run", "comparison_summary",
             "list_presets", "explore_partners", "explore_route", "explore_influence", "neuroglancer_link",
             "list_plugins", "run_metrics", "list_reports", "get_report", "list_recipes", "list_cell_types",
             "preview_edit", "list_edits", "list_fits"}


class AppClient(Client):
    """digitalfly.client.Client with its HTTP requests sent to a TestClient instead of the network."""

    def __init__(self, test_client: TestClient):
        super().__init__("http://127.0.0.1:8000")
        self.test_client = test_client

    def request(self, method, path, body=None, query=None, headers=None):
        response = self.test_client.request(method, path, params=query, json=body if body is not None else None,
                                            headers={**({"Origin": self.origin} if method != "GET" else {}),
                                                     **(headers or {})})
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail")
            except ValueError:
                detail = response.text
            raise ClientError(response.status_code, detail)
        return (response.json() if response.content else None), dict(response.headers)

    def download(self, path, destination):
        response = self.test_client.get(path)
        if response.status_code >= 400:
            raise ClientError(response.status_code, response.json().get("detail"))
        Path(destination).parent.mkdir(parents=True, exist_ok=True)
        Path(destination).write_bytes(response.content)
        return {"path": str(destination), "bytes": len(response.content)}


@pytest.fixture
def toolbox(tmp_path, monkeypatch):
    from digitalfly.main import create_app
    for module in ("digitalfly.simulation.experiment", "digitalfly.main", "digitalfly.data.research"):
        monkeypatch.setattr(f"{module}.ROOT", tmp_path)  # exports and the run library stay in the test folder
    app = create_app(RunConfig(engine="toy"), render=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        assert app.state.worker.ready.wait(10)
        yield server.Toolbox(AppClient(client), server.AuditLog(tmp_path / "audit" / "mcp.jsonl"),
                             downloads=tmp_path / "downloads")


def test_tools_are_annotated_and_nothing_destructive_is_exposed(toolbox):
    specs = {s.name: s for s in toolbox.specs()}
    assert {n for n, s in specs.items() if s.read_only} == READ_ONLY
    assert all(s.description.startswith("[read-only]") for n, s in specs.items() if n in READ_ONLY)
    # The one tool that deletes anything is delete_edit, which deletes only edited brains the editor wrote.
    assert not any(word in name for name in specs if name != "delete_edit"
                   for word in ("delete", "remove", "overwrite", "save_preset"))
    assert specs["delete_edit"].description.startswith("[deletes an edited brain]")
    assert specs["save_edit"].description.startswith("[writes an edited brain (a new circuit)]")
    # Tools that replace the live run are marked destructive and need an explicit discard_current.
    import inspect
    for name in ("reset_run", "start_comparison"):
        assert specs[name].destructive and inspect.signature(specs[name].function).parameters["discard_current"].default is False
    assert {n for n, s in specs.items() if s.destructive} == {"reset_run", "start_comparison", "delete_edit"}


def test_an_agent_drives_a_short_run_and_reads_it_back(toolbox, tmp_path):
    status = toolbox.call("status")
    assert status["app"]["worker_alive"] and status["status"] == "paused"
    assert "history" not in status and "legs" not in (status["sample"]["pose"] or {})
    state = toolbox.call("reset_run", {"config": TOY, "discard_current": True})
    assert state["status"] == "paused" and state["t"] == 0
    assert toolbox.call("step_run", {"count": 3})["step"] == 3
    toolbox.call("set_stimulus", {"x": 0, "y": 12})
    toolbox.call("set_interventions", {"interventions": {"silence_dna02": "left"}})
    assert toolbox.call("status")["interventions"]["silence_dna02"] == "left"
    toolbox.call("set_connectome_parameters", {"parameters": {"output_gain": 2}})
    ran = toolbox.call("run_for", {"seconds": .2, "timeout_s": 60})  # short: stepped
    assert ran["status"] == "paused" and ran["t"] == pytest.approx(.23)
    ran = toolbox.call("run_for", {"seconds": 1, "timeout_s": 60})  # run, paused near the end, then stepped
    assert ran["status"] == "paused" and ran["t"] == pytest.approx(1.23)
    saved = toolbox.call("export_run", {"share_safe": True})
    assert saved["samples"] > 30 and saved["key"] == Path(saved["path"]).name
    listing = toolbox.call("list_runs", {"limit": 5})
    assert listing["total"] == 1 and listing["runs"][0]["key"] == saved["key"]
    detail = toolbox.call("get_run", {"key": saved["key"], "manifest": True})
    assert "trajectory" not in detail and detail["manifest"]["@context"][0].startswith("https://w3id.org/ro/crate")
    assert detail["methods"].startswith("# Methods draft")
    assert toolbox.call("get_run", {"key": saved["key"], "trajectory": True, "methods": False})["trajectory"]
    assert toolbox.call("list_plugins")["api_version"] == 1
    assert toolbox.call("list_circuits")["active"] == "fafb783-dna02"
    assert toolbox.call("explore_partners", {"query": "DNa02", "graph": "fafb783-dna02", "limit": 5})["rows"]
    # Replacing a recorded run needs discard_current; the refusal says how to keep it.
    with pytest.raises(server.ToolFailure, match="export_run first"):
        toolbox.call("reset_run", {})
    assert toolbox.call("reset_run", {"settings": {"seed": 5}, "discard_current": True})["t"] == 0
    # A refused command reaches the agent with the server's reason.
    with pytest.raises(server.ToolFailure, match="refused.*422"):
        toolbox.call("set_stimulus", {"x": 99, "y": 0})


def test_every_call_is_audited_before_and_after(toolbox):
    toolbox.call("status")
    with pytest.raises(server.ToolFailure):
        toolbox.call("get_run", {"key": "missing-run"})
    entries = toolbox.audit.entries()
    assert [(e["event"], e["tool"]) for e in entries] == [("call", "status"), ("result", "status"),
                                                           ("call", "get_run"), ("result", "get_run")]
    assert entries[0]["read_only"] and entries[2]["arguments"] == {"key": "missing-run"}
    assert entries[1]["outcome"] == "ok" and entries[1]["summary"]["status"] == "paused"
    assert entries[3]["outcome"] == "error" and "404" in entries[3]["error"]
    assert len({e["session"] for e in entries}) == 1 and entries[0]["call"] == entries[1]["call"]
    assert (toolbox.audit.path.stat().st_mode & 0o777) == 0o600
    before = toolbox.audit.path.read_text()
    toolbox.call("list_jobs")
    assert toolbox.audit.path.read_text().startswith(before)  # only ever appended


def test_a_call_is_refused_when_it_cannot_be_audited(toolbox, tmp_path):
    (tmp_path / "blocked").write_text("a file where the log's folder should be")
    toolbox.audit = server.AuditLog(tmp_path / "blocked" / "mcp.jsonl")
    ran = []
    toolbox.client.run = lambda: ran.append(True)
    with pytest.raises(server.AuditError, match="refused"):
        toolbox.call("start_run")
    assert not ran


def test_comparisons_and_toolkit_commands_are_bounded(toolbox, monkeypatch):
    protocol = {"name": "short", "duration_steps": 20, "events": []}
    state = toolbox.call("start_comparison", {"config": {**TOY, "protocol": protocol}, "conditions": ["control"],
                                              "seeds": [1]})
    assert state["batch"]["status"] in {"running", "complete"}
    with pytest.raises(server.ToolFailure, match="--out is chosen by the server"):
        toolbox.call("run_toolkit", {"command": "trials", "arguments": ["--out", "/tmp/x"]})
    with pytest.raises(server.ToolFailure, match="not 'jump'"):
        toolbox.call("run_toolkit", {"command": "jump"})
    with pytest.raises(server.ToolFailure, match="1 to 4 workers"):
        toolbox.call("run_toolkit", {"command": "ablation", "arguments": ["--workers=16"]})
    seen = []
    monkeypatch.setattr(toolbox, "_run_process", lambda line, timeout, stem: seen.append((line, stem)) or {})
    toolbox.call("run_trials", {"settings": {"neural_model": "connectome", "connectome_parameters.output_gain": 2},
                                "vary": {"connectome_parameters.dynamics": ["rate", "spiking"]}, "bearings": "-45,45"})
    line, stem = seen[0]
    assert line[2] == "trials" and "--bearings=-45,45" in line and "--set=neural_model=connectome" in line
    assert "--set=connectome_parameters.output_gain=2" in line
    assert "--vary=connectome_parameters.dynamics=rate,spiking" in line
    assert line[-2] == "--out" and Path(line[-1]) == stem and stem.parent.name == "mcp"
    toolbox.call("run_toolkit", {"command": "scorecard", "arguments": ["--model", "engineered"]})
    assert seen[1][0][-1] == "--no-publish"  # toolkit scorecards never replace the app's latest card


def test_agents_reach_open_loop_and_nulls_but_never_a_score_file_or_another_folder(toolbox, monkeypatch):
    """The open-loop experiments and the shuffled-wiring comparison are toolkit commands an agent may run. A nulls
    score file is code, so it is refused, as is --save; abbreviated options are refused like their full names."""
    seen = []
    monkeypatch.setattr(toolbox, "_run_process", lambda line, timeout, stem: seen.append((line, stem)) or {})
    for command in ("open-loop", "open-loop-gains", "open-loop-scan", "nulls"):
        toolbox.call("run_toolkit", {"command": command, "arguments": ["--set", "circuit=fafb783-dna02"]})
        line, stem = seen[-1]
        assert line[2] == command and line[-2] == "--out" and stem.parent.name == "mcp"
    for arguments, message in ((["--score", "x.py:f"], "--score is not available to agents for nulls"),
                               (["--sco=x.py:f"], "--score is not available"), (["--sa"], "--save is not available"),
                               (["--ou", "/tmp/x"], "--out is chosen by the server"),
                               (["--res"], "--resume is chosen by the server"), (["--work", "16"], "1 to 4 workers")):
        with pytest.raises(server.ToolFailure, match=message):
            toolbox.call("run_toolkit", {"command": "nulls", "arguments": arguments})
    assert len(seen) == 4  # none of the refused calls ran
    toolbox.call("run_toolkit", {"command": "open-loop", "arguments": ["--seed", "3", "--set", "circuit=fafb783-dna02"]})
    assert "--seed" in seen[-1][0]  # --seed and --set are not abbreviations of a refused option


def test_agents_run_an_open_loop_trace_with_switches_but_no_events_file(toolbox, monkeypatch, tmp_path):
    """A trace takes its switches inline (--at). Its --events reads a file, so it is refused like --out, and the
    returned report leaves the series in the saved files."""
    seen, real = [], toolbox._run_process
    monkeypatch.setattr(toolbox, "_run_process", lambda line, timeout, stem: seen.append((line, stem)) or {})
    toolbox.call("run_toolkit", {"command": "open-loop-trace",
                                 "arguments": ["--set", "circuit=fafb783-dna02", "--at", "100:silence AOTU025"]})
    line, stem = seen[-1]
    assert line[2] == "open-loop-trace" and "--at" in line and line[-2] == "--out" and stem.parent.name == "mcp"
    for arguments in (["--events", "/etc/passwd"], ["--even=x.json"], ["--out", "/tmp/x"]):
        with pytest.raises(server.ToolFailure, match="is not available to agents|chosen by the server"):
            toolbox.call("run_toolkit", {"command": "open-loop-trace", "arguments": arguments})
    assert len(seen) == 1
    monkeypatch.setattr(toolbox, "_run_process", real)
    monkeypatch.setattr(server, "ROOT", tmp_path)
    result = toolbox.call("run_toolkit", {"command": "open-loop-trace", "timeout_s": 300, "arguments": [
        "--set", "circuit=fafb783-dna02", "--drive", "LC10a=0.5", "--measure", "DNa02", "--ms", "120",
        "--at", "40:silence AOTU025", "--at", "80:release AOTU025"]})
    assert result["returncode"] == 0, result["output"]
    assert result["report"]["trace"] == {"samples": 121, "parts": 1, "series": result["report"]["trace"]["series"]}
    assert [e["text"] for e in result["report"]["events"]] == ["silence AOTU025", "release AOTU025"]


def test_agents_import_committed_recipes_by_name_only(toolbox, monkeypatch):
    seen = []
    monkeypatch.setattr(toolbox, "_run_process", lambda line, timeout, stem: seen.append(line) or {"returncode": 0})
    toolbox.call("import_recipe", {"name": "larva-winding2023", "fetch": True})
    assert seen[0][1].endswith("scripts/import_connectome.py") and seen[0][2:] == ["build", "larva-winding2023", "--fetch"]
    for name in ("no-such-recipe", "../larva-winding2023", "/etc/passwd", "larva-winding2023.json"):
        with pytest.raises(server.ToolFailure):
            toolbox.call("import_recipe", {"name": name})
    assert len(seen) == 1


def test_toolkit_trials_run_in_a_separate_process(toolbox, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "ROOT", tmp_path)  # results go to the test folder
    result = toolbox.call("run_trials", {"seeds": "1", "bearings": "45", "distances": "12", "duration_s": .5,
                                         "timeout_s": 300})
    assert result["returncode"] == 0, result["output"]
    assert result["report"]["command"] == "trials" and len(result["report"]["trials"]) == 1
    assert any(p.endswith(".json") for p in result["saved"])


def test_the_mcp_protocol_lists_and_calls_the_tools(toolbox):
    pytest.importorskip("mcp", reason="the optional MCP SDK (backend/requirements-mcp.lock) is not installed")
    from mcp import Client as MCPClient
    mcp_server = server.build_server(toolbox)

    async def session():
        async with MCPClient(mcp_server) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            status = await client.call_tool("status", {"events": 2})
            refused = await client.call_tool("get_run", {"key": "missing-run"})
            invalid = await client.call_tool("step_run", {"count": 0})
            return tools, status, refused, invalid
    tools, status, refused, invalid = asyncio.run(session())
    assert set(tools) == {s.name for s in toolbox.specs()}
    assert all(tools[n].annotations.read_only_hint for n in READ_ONLY)
    assert tools["reset_run"].annotations.destructive_hint and not tools["reset_run"].annotations.read_only_hint
    assert not tools["start_run"].annotations.read_only_hint and not tools["start_run"].annotations.destructive_hint
    assert "discard_current" in tools["reset_run"].input_schema["properties"]
    assert not status.is_error and json.loads(status.content[0].text)["status"] == "paused"
    assert refused.is_error and "404" in refused.content[0].text
    assert invalid.is_error  # validated against the tool's schema before anything runs
    assert [e["tool"] for e in toolbox.audit.entries() if e["event"] == "call"] == ["status", "get_run"]


def test_get_report_leaves_a_traces_series_in_the_files(toolbox, tmp_path):
    """The page reads a trace's series whole; an agent gets their size and where they are, not megabytes."""
    from digitalfly import toolkit
    from digitalfly.api.models import ConnectomeParameters
    result = toolkit.open_loop_trace(ConnectomeParameters(circuit="fafb783-dna02"), [], [("LC10a", "both", .5)],
                                     None, 300, 50, significant=9,
                                     events=[{"at_ms": 100, "action": "silence", "cell_type": "AOTU025"}])
    folder = tmp_path / "runs" / "toolkit"
    folder.mkdir(parents=True)
    report = {"command": "open-loop-trace", **result}
    (folder / "big-open-loop-trace.json").write_text(json.dumps(report))
    assert len(json.dumps(report)) > 1_000_000
    got = toolbox.call("get_report", {"report_id": "big-open-loop-trace"})
    assert len(json.dumps(got)) < 120_000
    assert got["summary"]["trace"]["samples"] == len(result["trace"]["t_ms"])
    assert got["summary"]["trace"]["parts"] == len(result["trace"]["parts"])
    assert "series" in got["summary"]["trace"] and got["truncated"]["trace"] == -1
    assert got["summary"]["events"][0]["text"] == "silence AOTU025"


def test_agent_study_roundtrip_and_budget(toolbox, tmp_path):
    args = dict(question="What changes?", circuit="fafb783-dna02", drive="LC10a", silence="AOTU025", measure="DNa02")
    plan = toolbox.call("plan_experiment", args)
    experiment = {"experiment":plan["experiment"]}
    assert toolbox.call("validate_experiment", experiment)["neuron_steps"] == 3000000
    assert toolbox.call("suggest_controls", experiment)["variants"]
    with pytest.raises(server.ToolFailure, match="budget"):
        toolbox.call("start_trace", dict(experiment, max_neuron_steps=1))
    from test_studies import fixture
    directory = tmp_path / "runs/toolkit"
    directory.mkdir(exist_ok=True, parents=True)
    for i, key in enumerate("ab"):
        (directory / f"{key}.json").write_text(json.dumps(fixture(i)))
    m = dict(report_id="a", cell_type="X",start_ms=2,end_ms=5)
    assert toolbox.call("get_trace_window", m)["rows"][0]["peak"] == -1
    assert toolbox.call("check_robustness",dict(report_ids=["a","b"],cell_type="X"))["changed"] == ["seed"]
    r = toolbox.call("create_notebook",dict(question="Study",reports=["a"],comparison={"measurements":[m]}))
    book = r["book"]
    assert toolbox.call("list_notebooks")["notebooks"][0]["id"] == book["id"]
    ref = {"notebook_id":book["id"]}
    assert toolbox.call("get_notebook",ref)["book"] == book
    book["conclusion"] = "More data needed"
    assert toolbox.call("revise_notebook",{"book":book})["book"]["revision"] == 2
    saved = toolbox.call("export_study",ref)
    assert json.loads(Path(saved["path"]).read_text())["reports"]["a"] == fixture()
