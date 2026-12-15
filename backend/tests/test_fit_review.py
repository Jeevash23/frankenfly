"""The independent review of fitting (review 5): a setting pinned only after the others are refitted and trade-offs
named, an edit or shuffle of a fitted brain that is not a fitted brain, the three run states of a fitted brain, duplicate
targets, a fit stopped by its budget, replace that keeps fits and edits apart, cancel that leaves no files behind, and a
time guard that measures and stops. Each test failed on the code the review attacked."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import numpy as np
import pytest
from pydantic import ValidationError
from digitalfly import edits, fit, nulls, toolkit
from digitalfly.api.models import ConnectomeParameters
from digitalfly.data import experiments
from digitalfly.neural import connectome
from test_fit import FAST, box, request, target  # noqa: F401 (fixtures)

PARAMETERS = {"synapse_threshold": 1, "global_gain": .005, "other_transmitters": "excitatory"}
RIDGE = [{"kind": "global_gain", "low": .001, "high": .1}, {"kind": "multiplier", "part": "IN", "low": .2, "high": 2.}]


def ridge_targets():
    """Two equals targets made at global gain 0.02 and IN multiplier 1: the gain and the multiplier trade off."""
    targets = [target("OUT", v) for v in (.3, .8)]
    plan = fit.plan(request(targets, free=RIDGE, holdout="none", parameters=PARAMETERS))
    ctx = fit.Context(plan["parameters"], Path(plan["circuit_path"]), plan["settings"], plan["targets"], 60, 20, 0)
    for t, o in zip(targets, ctx.observe([.02, 1.], [0, 1])):
        t["value"] = o["a"]
    return targets


def fitted_brain(name="probe", free=None, parameters=None):
    targets = [target("OUT", .3, .15), target("OUT", .8, .35), target("OUT2", .5, .1)]
    free = free or [{"kind": "global_gain", "low": .001, "high": .1},
                    {"kind": "multiplier", "part": "OUT", "low": .2, "high": 2.}, {"kind": "sign", "part": "U1"}]
    report = fit.run(request(targets, free=free, holdout="none", parameters=parameters or
                             {"synapse_threshold": 1, "global_gain": .005}))
    return report, fit.save(report, name)


# ------------------------------------------------------------------------------------------------- 1. ridges

@pytest.mark.parametrize("starts", [1, 4])
def test_settings_that_trade_off_are_named_and_neither_is_called_pinned(box, starts):
    report = fit.run(request(ridge_targets(), free=RIDGE, holdout="none", parameters=PARAMETERS, starts=starts,
                             evaluations=200))
    assert all(s["verdict"] != "pinned" for s in report["settings"]), [s["text"] for s in report["settings"]]
    words = " ".join(report["warnings"])
    assert "the global gain and the output multiplier of IN trade off" in words
    assert "pin only their combination" in words
    assert all("the starts agree" not in s["text"] for s in report["settings"])
    if starts == 1:
        assert any("agreement between starts was not checked" in w for w in report["warnings"])


def test_a_pinned_planted_setting_stays_pinned_with_the_others_refitted(box):
    from test_fit import planted
    report = fit.run(request(planted(), holdout="none", starts=3))
    assert [s["verdict"] for s in report["settings"]] == ["pinned", "pinned", "unseen"]
    assert report["settings"][0]["profile"]["refitted"] == ["sign of U1"]


# ------------------------------------------------------------------------------------------------- 2. edits of fits

def test_an_edit_of_a_fitted_brain_is_not_a_fitted_brain(box):
    report, saved = fitted_brain()
    copy = edits.save(saved["name"], [{"op": "scale", "pre": {"types": ["IN"]}, "post": {"types": ["OUT"]},
                                       "factor": .1}], "of-fit")
    data = connectome.load_circuit(copy["name"])
    assert "fit" not in data.provenance and "fitted" not in next(
        c for c in connectome.list_circuits() if c["name"] == copy["name"])
    assert [f["name"] for f in fit.list_fits()] == [saved["name"]]
    with pytest.raises(ValueError, match="not a fitted brain"):
        fit.as_fitted(copy["name"])
    with pytest.raises(experiments.Refused, match="not a fitted brain"):
        experiments.resolve_parameters(experiments.OpenLoopRequest(circuit=copy["name"], fitted=True))
    step = next(c for c in data.edit["chain"] if c["name"] == saved["name"])
    assert step["kind"] == "fitted" and step["sha256"] == connectome.load_circuit(saved["name"]).sha256
    assert data.edit["fitted_parent"]["name"] == saved["name"]
    assert "gains and output multipliers were not carried over" in data.edit["fitted_parent"]["text"]
    suggested = data.defaults.get("suggested_parameters") or {}
    assert suggested.get("global_gain") != report["fitted_parameters"]["global_gain"]
    assert "set by a fit" in connectome.signs_label(data) and not connectome.signs_label(data).startswith("fitted")


def test_a_shuffle_of_a_fitted_brain_is_not_a_fitted_brain(box):
    _, saved = fitted_brain()
    data = connectome.load_circuit(saved["name"])
    path = nulls.save_draw(data, nulls.draw(data, "degree", 3, ConnectomeParameters(circuit=saved["name"])))
    drawn = connectome.load_circuit(path.stem)
    assert "fit" not in drawn.provenance and drawn.provenance["null_draw"]["fitted_parent"]["name"] == saved["name"]
    assert [f["name"] for f in fit.list_fits()] == [saved["name"]]
    with pytest.raises(ValueError, match="not a fitted brain"):
        fit.as_fitted(path.stem)


# ------------------------------------------------------------------------------------------------- 3. half-fitted runs

def test_every_run_on_a_fitted_brain_says_which_of_its_states_it_was(box):
    report, saved = fitted_brain("half")
    name = saved["name"]
    parameters, standing = fit.as_fitted(name)
    assert standing
    p = ConnectomeParameters.model_validate({**parameters, "circuit": name})
    drive = [("IN", "both", .3)]
    whole = toolkit.open_loop(p, drive=drive, measure=["OUT"], ms=60, average_ms=20, standing=standing)
    assert whole["fitted_state"]["state"] == "as fitted"
    gains = toolkit.open_loop(p, drive=drive, measure=["OUT"], ms=60, average_ms=20)
    assert gains["fitted_state"]["state"] == "fitted gains without the fitted multipliers"
    assert "multipliers" not in gains["labels"]["fitted"] or "not applied" in gains["labels"]["fitted"]
    signs = toolkit.open_loop(ConnectomeParameters(circuit=name, synapse_threshold=1), drive=drive, measure=["OUT"],
                              ms=60, average_ms=20)
    assert signs["fitted_state"]["state"] == "fitted signs only"
    assert "fitted signs only" in signs["fitted_state"]["text"]
    plain = toolkit.open_loop(ConnectomeParameters(circuit="fitbox", synapse_threshold=1), drive=drive, ms=60,
                              average_ms=20)
    assert "fitted_state" not in plain and "fitted" not in plain["labels"]
    for model in (experiments.OpenLoopRequest, experiments.NullsRequest):
        body = {"circuit": name, "suggested": True}
        if model is experiments.NullsRequest:
            body["open_loop"] = {"drive": [{"cell_type": "IN", "value": .3}], "measure": ["OUT"]}
        with pytest.raises(experiments.Refused, match="fitted output multipliers"):
            experiments.resolve_parameters(model.model_validate(body))
    with pytest.raises(fit.FitRefused, match="fitted output multipliers"):
        fit.plan(fit.FitRequest.model_validate({**request([target("OUT", .3)]).model_dump(exclude_unset=True),
                                                "circuit": name, "suggested": True, "parameters": None}))


# ------------------------------------------------------------------------------------------------- 4. duplicates

def test_duplicate_targets_are_refused_in_the_request(box):
    one = target("OUT", .5, .3)
    with pytest.raises(ValidationError, match="Targets 1 and 3 are the same"):
        request([one, target("OUT", .3, .1), {**one, "label": "again", "source": "x"}])
    pooled = {**one, "measure": {"types": ["OUT"]}}
    with pytest.raises(ValidationError, match="Targets 1 and 2 are the same"):
        request([one, pooled])
    request([one, {**one, "value": .4}])  # the same observation with another value is a contradiction, not a copy


def test_the_warning_counts_distinct_observations(box):
    report = fit.run(request([target("OUT", .5, .3), target("OUT", .5, .35)], holdout="none",
                             free=[{"kind": "global_gain"}, {"kind": "input_gain"}, {"kind": "sign", "part": "U1"}]))
    assert any("fewer distinct fitted observations (1) than free settings (3)" in w for w in report["warnings"])


# ------------------------------------------------------------------------------------------------- 5. budget stops

def test_a_fit_stopped_by_its_budget_says_so_and_is_never_pinned(box):
    targets = [target("OUT", .3, .21018383832058488), target("OUT", .8, .5604902355215599)]
    report = fit.run(request(targets, holdout="none", parameters=PARAMETERS, starts=1, evaluations=10,
                             free=[{"kind": "global_gain", "low": .0001, "high": 1.},
                                   {"kind": "multiplier", "part": "OUT", "low": 0., "high": 2.}]))
    assert any("stopped at its budget before it settled" in w for w in report["warnings"])
    assert all(s["verdict"] == "unsettled" for s in report["settings"])
    assert any("fit better than the fitted one" in s["text"] for s in report["settings"])
    assert all("about as well" not in s["text"] for s in report["settings"])


# ------------------------------------------------------------------------------------------------- 6. replace

def test_fits_and_edits_never_replace_each_other(box):
    report, saved = fitted_brain("probe")
    with pytest.raises(edits.EditRefused, match="kept for fitted brains"):
        edits.save("fitbox", [{"op": "scale", "pre": {"types": ["IN"]}, "post": {"types": ["OUT"]}, "factor": .5}],
                   "fit-probe", replace=True)
    assert "fit" in connectome.load_circuit("edit-fit-probe").provenance
    plain = edits.save("fitbox", [{"op": "scale", "pre": {"types": ["IN"]}, "post": {"types": ["OUT"]},
                                  "factor": .5}], "legacy")
    os.replace(connectome.LOCAL_DIR / "edit-legacy.json", connectome.LOCAL_DIR / "edit-fit-legacy.json")
    with pytest.raises(edits.EditConflict, match="not a fitted brain"):
        fit.save(report, "legacy", replace=True)
    assert "fit" not in connectome.load_circuit("edit-fit-legacy").provenance and plain
    assert edits.default_name("edit-fit-probe", []).startswith("of-")


def test_agents_cannot_save_an_edit_under_a_fitted_brain_name(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from test_mcp import AppClient
    from digitalfly import mcp as server
    from digitalfly.api.models import RunConfig
    from digitalfly.main import create_app
    from fitbox import fitbox
    monkeypatch.setattr(connectome, "LOCAL_DIR", tmp_path / "local")
    fitbox(tmp_path / "local")
    for module in ("digitalfly.simulation.experiment", "digitalfly.main", "digitalfly.data.research"):
        monkeypatch.setattr(f"{module}.ROOT", tmp_path)
    app = create_app(RunConfig(engine="toy"), render=False)
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        toolbox = server.Toolbox(AppClient(client), server.AuditLog(tmp_path / "mcp.jsonl"))
        with pytest.raises(Exception, match="kept for fitted brains"):
            toolbox.call("save_edit", {"parent": "fitbox", "name": "fit-x", "operations": [
                {"op": "scale", "pre": {"types": ["IN"]}, "post": {"types": ["OUT"]}, "factor": .5}]})


# ------------------------------------------------------------------------------------------------- 7. cancel

def test_cancelling_a_fit_leaves_no_temporary_files_and_old_ones_are_swept(tmp_path):
    from fitbox import fitbox
    local, temp = tmp_path / "local", tmp_path / "tmp"
    temp.mkdir()
    fitbox(local)
    stale = temp / "digitalfly-fit-run-stale"
    stale.mkdir()
    (stale / "pid").write_text("999999999")
    (stale / "draw.json").write_text("{}")
    legacy = temp / "digitalfly-fit-abc123"  # a draw folder an earlier version left behind
    legacy.mkdir()
    (legacy / "null-fitbox-degree-s1.json").write_text("{}")
    old = time.time() - 7200
    os.utime(stale, (old, old))
    os.utime(legacy, (old, old))
    targets = tmp_path / "targets.json"
    targets.write_text(json.dumps([{"drive": ["IN=0.5"], "measure": "OUT", "relation": "equals", "value": .2},
                                   {"drive": ["IN=0.8"], "measure": "U1", "relation": "equals", "value": .3}]))
    root = Path(__file__).resolve().parents[2]
    runner = (f"import sys; sys.path.insert(0, {str(root / 'backend/src')!r}); from pathlib import Path; "
              f"from digitalfly.neural import connectome; connectome.LOCAL_DIR = Path({str(local)!r}); "
              f"import runpy; sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')")
    command = [sys.executable, "-c", runner, str(root / "scripts/toolkit.py"), "fit", "--set=circuit=fitbox",
               "--set=synapse_threshold=1", "--free=global_gain", "--free=sign:U1", f"--targets={targets}",
               "--holdout=none", "--wiring=degree", "--draws=40", "--workers=2", "--ms=1500", "--average-ms=20",
               "--starts=6", f"--out={tmp_path / 'out' / 'fit'}"]
    process = subprocess.Popen(command, env={**os.environ, "TMPDIR": str(temp)}, start_new_session=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        runs = [p for p in temp.glob("digitalfly-fit-run-*") if p != stale]
        if runs and any(any(p.iterdir()) for p in runs if p.is_dir()) and len(list(runs[0].rglob("*.json"))):
            break
        time.sleep(.2)
    assert not stale.exists() and not legacy.exists()  # swept when the fit started: old, and their process is gone
    assert any(temp.glob("digitalfly-fit-run-*"))
    os.killpg(process.pid, signal.SIGTERM)
    process.wait(30)
    time.sleep(1)
    assert sorted(p.name for p in temp.iterdir()) == []


# ------------------------------------------------------------------------------------------------- 8. time

def synthetic(folder: Path, n=12_000, edges=600_000, name="widebox"):
    rng = np.random.default_rng(0)
    types = [f"T{i:03d}" for i in range(60)]
    pairs = np.unique(rng.integers(0, n, (edges, 2)), axis=0)
    pairs = pairs[pairs[:, 0] != pairs[:, 1]]
    header = {"format": "digitalfly-circuit", "version": 3, "name": "Wide box", "species": "Synthetic animal",
              "kind": "Synthetic fixture",
              "provenance": {"dataset": "synthetic", "release": "test", "specimen": "none", "coverage": "test",
                             "license": "CC0", "citations": ["x"], "sources": [{"name": "x", "sha256": "1"}],
                             "counts": {"neurons": n, "connections": len(pairs), "cell_types": len(types)},
                             "build": {"synapse_threshold": 1}},
              "sign_rule": {"basis": "transmitter", "signs": {"acetylcholine": 1, "gaba": -1}},
              "defaults": {"body": "none", "readout_types": [], "input": {"cell_types": ["T000"]}},
              "lookups": {"cell_type": types, "super_class": ["s"], "cell_class": [""],
                          "transmitter": ["acetylcholine", "gaba"], "side": ["left", "right"]}}
    neurons = {"id": [f"n{i}" for i in range(n)], "cell_type": rng.integers(0, len(types), n).tolist(),
               "super_class": [0] * n, "cell_class": [0] * n, "transmitter": (rng.random(n) < .2).astype(int).tolist(),
               "side": rng.integers(0, 2, n).tolist(), "hop": [0] * n}
    body = {"pre": pairs[:, 0].tolist(), "post": pairs[:, 1].tolist(), "synapses": rng.integers(1, 20, len(pairs)).tolist()}
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps({**header, "neurons": neurons, "edges": body}))
    return name


@pytest.mark.parametrize("circuit, ms", [("widebox", 1), ("widebox", 20), ("fitbox", 60)])
def test_the_time_estimate_is_within_a_factor_of_two_of_a_measured_run(box, circuit, ms):
    if circuit == "widebox":
        synthetic(box)
    targets = [{"drive": [{"cell_type": "T000" if circuit == "widebox" else "IN", "value": .5}],
                "measure": {"type": "T010" if circuit == "widebox" else "OUT"}, "relation": "equals", "value": .1}]
    body = fit.FitRequest.model_validate({"circuit": circuit, "free": [{"kind": "global_gain"},
                                                                       {"kind": "input_gain"}],
                                          "parameters": {"synapse_threshold": 1}, "targets": targets, "ms": ms,
                                          "average_ms": 1, "holdout": "none", "starts": 1, "evaluations": 10})
    plan = fit.plan(body)
    ctx = fit.Context(plan["parameters"], Path(plan["circuit_path"]), plan["settings"], plan["targets"], ms, 1, 0)
    ctx.observe([s["default"] for s in plan["settings"]], [0])
    started, runs = time.perf_counter(), ctx.runs
    for k in range(4):
        ctx.observe([plan["settings"][0]["default"] * (1 + .1 * k), 1.], [0])
    measured = (time.perf_counter() - started) / (ctx.runs - runs)
    assert .5 <= plan["seconds_per_run"] / measured <= 2, (plan["seconds_per_run"], measured)


def test_a_fit_that_passes_its_time_limit_ends_as_an_error(box, monkeypatch):
    from test_fit import planted
    monkeypatch.setitem(fit.LIMITS, "wall_seconds", 0.)
    with pytest.raises(fit.FitRefused, match="passed its time limit"):
        fit.run(request(planted(), holdout="none"))
