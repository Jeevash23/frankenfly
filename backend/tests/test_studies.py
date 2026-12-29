"""A measurement has a window and a source. Repeated time points are never independent replicates."""
import json
import numpy as np
import pytest
from digitalfly import studies as s, toolkit
from digitalfly.api.models import ConnectomeParameters
from digitalfly.data.experiments import OpenLoopTraceRequest
from digitalfly.probes import Probe, Uncertainty, mix
from digitalfly.neural.connectome import ConnectomeCircuit
from digitalfly.compare import Recording, transfer_turning


def fixture(seed=0):
    return dict(command="open-loop-trace", circuit="mini", seed=seed, dynamics="spiking",
                provenance=dict(circuits=[dict(sha256="abc")]), units="rate", parameters=dict(global_gain=.1),
                trace=dict(t_ms=[0,2,4,5,6,7], parts=[dict(cell_type="X")],
                           baseline=[[0,1,1,1,1,1]], manipulated=[[0,1,0,.5,.96,1]]))


def item(key="a", **kwargs):
    return s.Measurement(report_id=key, cell_type="X", start_ms=2, end_ms=5, **kwargs)


def test_window_short_final_interval_and_recovery():
    r = s.measure(fixture(), item())
    assert r["integral"] == pytest.approx(-2.5)
    assert r["percent"] == pytest.approx(-250/3)
    assert (r["peak_ms"],r["latency_ms"],r["recovery_ms"]) == (4,2,1)
    assert r["t_ms"] == [4,5]
    r = s.measure(fixture(), item().model_copy(update=dict(start_ms=0,end_ms=2)))
    assert r["percent"] == 0 and r["peak_ms"] is r["latency_ms"] is r["recovery_ms"] is None


def test_observations_interpolate_and_refuse_bad_units_and_extrapolation():
    obs = dict(source="example", times=[2,3,4], values=[0,-.5,-1], units="rate")
    assert s.measure(fixture(), item(observation=obs))["validation"]["rmse"] == 0
    for patch in [dict(units="mV"),dict(times=[1,2,3]),dict(times=[2,2,3]),dict(values=[0,1])]:
        with pytest.raises(ValueError):
            s.measure(fixture(), item(observation={**obs, **patch}))


def test_seed_interval_is_for_distinct_matched_spiking_runs_only():
    req = s.Comparison(measurements=[item(k) for k in "abc"])
    data = {k:fixture(i) for i,k in enumerate("abc")}
    assert s.compare(data, req)["seed_mean_95"] is not None
    data["a"]["seed"] = 1
    assert s.compare(data, req)["seed_mean_95"] is None
    data["a"]["seed"] = 3
    data["a"]["parameters"]["global_gain"] = 1
    assert s.compare(data, req)["seed_mean_95"] is None
    data["b"]["circuit"] = "other"
    with pytest.raises(ValueError, match="correspond"):
        s.compare(data, req)
    req.mapping = "same label, synthetic test"
    result = s.compare(data, req)
    assert result["parameters"]["global_gain"] == [1,.1,.1]
    data["a"]["dynamics"] = "rate"
    with pytest.raises(ValueError, match="units"):
        s.compare(data, req)


@pytest.mark.parametrize("case", ["null", "short", "repeated", "off-grid", "side"])
def test_bad_samples_are_never_silently_selected(case):
    report, m = fixture(), item()
    t = report["trace"]
    if case == "null":
        t["baseline"][0][1] = None
    if case == "short":
        t["manipulated"][0].pop()
    if case == "repeated":
        t["t_ms"][2] = 2
    if case == "off-grid":
        m.start_ms = 1
    if case == "side":
        m.side = "right"
    with pytest.raises(ValueError):
        s.measure(report, m)


def test_exported_study_leaves_out_local_paths(tmp_path):
    from digitalfly.simulation.experiment import BACKEND
    directory = tmp_path / "runs/toolkit"
    directory.mkdir(parents=True)
    command = f"{BACKEND.parent}/scripts/toolkit.py open-loop-trace --out=/home/someone/private/a.json"
    (directory / "a.json").write_text(json.dumps(dict(fixture(), provenance={"command": command})))
    saved = s.save_book(tmp_path, s.Notebook(question="Why?", reports=["a"]))
    text = json.dumps(s.export(tmp_path, saved["book"]["id"]))
    assert "someone" not in text and str(BACKEND.parent) not in text
    assert "scripts/toolkit.py open-loop-trace --out=<local>" in text


def test_versioned_notebook_checks_attached_bytes(tmp_path):
    directory = tmp_path / "runs/toolkit"
    directory.mkdir(parents=True)
    report = directory / "a.json"
    report.write_text(json.dumps(fixture()))
    book = s.Notebook(question="Why?",reports=["a"],comparison=s.Comparison(measurements=[item()]))
    first = s.save_book(tmp_path,book)
    draft = s.Notebook(**first["book"])
    draft.hypothesis = "candidate"
    second = s.save_book(tmp_path,draft)
    assert s.get_book(tmp_path,draft.id,1) == first
    assert s.list_books(tmp_path)[0]["revision"] == 2
    assert s.export(tmp_path,draft.id)["reports"]["a"] == fixture()
    with pytest.raises(RuntimeError):
        s.save_book(tmp_path,draft)
    report.write_text(json.dumps(fixture(2)))
    with pytest.raises(ValueError,match="changed"):
        s.export(tmp_path,draft.id)
    with pytest.raises(ValueError,match="changed"):
        s.save_book(tmp_path,s.Notebook(**second["book"]))
    for bad in ["../secret","mcp:../a","bad/key","missing"]:
        with pytest.raises(ValueError):
            s.read_report(tmp_path,bad)


def test_symmetric_exchange_conserves_activity_and_cannot_overshoot():
    rates = np.array([0.,1.,1.,.5])
    mix(rates,np.array([0]),np.array([1,2]),1)
    np.testing.assert_allclose(rates,[2/3,2/3,2/3,.5])


P = ConnectomeParameters(circuit="fafb783-dna02")
def run(p=P, value=.5, **kwargs):
    return toolkit.open_loop_trace(p, drive=[("LC10a","both",value)], measure=["AOTU025","DNa02"],
                                   ms=40, average_ms=10, **kwargs)


@pytest.mark.parametrize("kind", ["gap","patch","cut"])
def test_probes_change_only_second_arm_and_never_the_cached_circuit(kind):
    before = run()
    r = run(probe=Probe(kind=kind,source="LC10a",target="AOTU025"))
    assert r["trace"]["baseline"] == before["trace"]["baseline"]
    assert r["trace"]["manipulated"] != before["trace"]["baseline"]
    assert "Engineered" in r["labels"]["probe"]
    assert run() == before
    if kind == "patch":
        assert r["trace"]["manipulated"][0] == run(value=.1)["trace"]["baseline"][0]


def test_uncertainty_repeats_and_every_arm_uses_the_same_sample():
    before = run()
    first = run(uncertainty=Uncertainty(seed=3))
    assert first == run(uncertainty=Uncertainty(seed=3))
    assert first["trace"]["baseline"] == first["trace"]["manipulated"]
    assert first["trace"] != run(uncertainty=Uncertainty(seed=4))["trace"]
    assert run() == before
    flip = Uncertainty(seed=5,spread=0,unknown_excitatory_probability=1)
    with pytest.raises(ValueError,match="unknown"):
        run(uncertainty=flip)
    p = P.model_copy(update=dict(other_transmitters="excitatory"))
    assert run(p,uncertainty=flip)["trace"] == run(p)["trace"]


def test_refuse_unsuitable_probes_and_invalid_input_before_running():
    for patch in [dict(parameters=dict(dynamics="spiking")),dict(manipulations=[dict(mode="silence",name="LC10a")]),
                  dict(events=[dict(action="silence",at_ms=1,cell_type="LC10a")])]:
        with pytest.raises(ValueError):
            s.plan(OpenLoopTraceRequest(circuit=P.circuit,probe=dict(kind="gap",source="LC10a",target="AOTU025"),
                                        **patch))
    with pytest.raises(ValueError,match="disjoint"):
        run(probe=Probe(kind="gap",source="LC10a",target="LC10a"))
    with pytest.raises(ValueError,match="matching neuron"):
        run(probe=Probe(kind="gap",source="LC10a",target="DNa02",source_id="no-such-id"))


def test_motor_pool_is_opt_in_and_bounded():
    model = ConnectomeCircuit(P)
    base = model.command()
    assert "motor_inhibition" not in model.description()["parameters"]
    model.configure(P.model_copy(update=dict(motor_inhibition=.3)))
    assert model.description()["parameters"]["motor_inhibition"] == .3
    np.testing.assert_allclose(model.command(),base-.3*np.maximum(base[::-1],0))
    with pytest.raises(ValueError):
        ConnectomeParameters(motor_inhibition=1.1)


def test_transfer_uses_frozen_gain_and_rejects_incompatible_units():
    t = np.arange(100)*.01
    x = np.sin(t*9)
    model = Recording(t, x*0, x, 2*x+3)
    fly = Recording(t, x*0, x, 2*x+8)
    assert transfer_turning(model,fly,0)["rmse_deg_s"] == pytest.approx(5)
    fly.units = "dimensionless"
    with pytest.raises(ValueError):
        transfer_turning(model,fly)


def test_runs_and_reports_share_a_descriptive_evidence_table(tmp_path):
    key = "20261218T112233-7d797abc-c05678"
    run = tmp_path / "runs" / key
    run.mkdir(parents=True)
    (run / "metadata.json").write_text(json.dumps(dict(run_id="test",metrics={"speed":1})))
    report = tmp_path / "runs/toolkit"
    report.mkdir()
    (report / "report.json").write_text(json.dumps(dict(command="compare",transfer=[dict(r2=-.2)])))
    ids = ["run:"+key, "report"]
    table = s.evidence(tmp_path,s.Evidence(reports=ids))
    assert table["outcomes"]["speed"] == [1,None]
    assert table["outcomes"]["transfer 1 r2"] == [None,-.2]
    result = s.save_book(tmp_path,s.Notebook(question="Did it carry over?",reports=ids))
    assert s.export(tmp_path,result["book"]["id"])["reports"][ids[0]]["run_id"] == "test"
    with pytest.raises(ValueError):
        s.read_report(tmp_path,"run:../example")


def test_an_experiment_and_its_shuffled_wiring_share_their_settings_in_the_evidence_table(tmp_path):
    folder = tmp_path / "runs/toolkit"
    folder.mkdir(parents=True)
    drive = [{"cell_type": "Odor", "side": "both", "value": .5}]
    row = dict(cell_type="MBON", baseline=.2, manipulated=.1, change=-.1, driven=False, manipulated_type=False)
    silenced = dict(cell_type="KC", side="both", mode="silence", value=None, neurons=3, effect="no output")
    (folder / "one.json").write_text(json.dumps(dict(command="open-loop", circuit="c", dynamics="rate", drive=drive, ms=500,
                                                     average_ms=100, interventions=[silenced], rows=[row])))
    score = "open_loop.activity.MBON"
    stats = dict(real=.1, n=20, min=.2, max=.3, percentile=0, p_two_sided=.095)
    spec = dict(drive=drive, manipulations=[dict(name="KC", mode="silence", value=0.)], measure=["MBON"], ms=500,
                average_ms=100)
    (folder / "two.json").write_text(json.dumps(dict(
        command="nulls", parameters=dict(circuit="c", dynamics="rate"), families=["degree"], modes=["fixed"],
        scores=[dict(open_loop=spec)], comparison=dict(
            real=dict(scores={score: .1}), families=[dict(family="degree", mode="fixed", scores={score: stats})]))))
    table = s.evidence(tmp_path, s.Evidence(reports=["one", "two"]))
    # What the two share is not listed as a difference.
    assert not {"circuit", "dynamics", "drive", "interventions", "ms", "average_ms"} & set(table["changed"])
    assert table["outcomes"]["activity of MBON, percentile among degree shuffles"] == [None, 0]
    assert table["results"][0].startswith("Silencing KC lowered MBON by 50%")
    assert table["results"][1] == ("The activity of MBON with KC silenced, 0.100, is below all 20 degree shuffles "
                                   "(p 0.095). With 20 draws p cannot be lower than 0.095.")


def test_a_damaged_notebook_database_is_reported_not_a_crash(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from digitalfly import main
    from digitalfly.api.models import RunConfig
    (tmp_path / "runs/notebooks").mkdir(parents=True)
    (tmp_path / "runs/notebooks/studies.sqlite3").write_bytes(b"not a database" * 100)
    monkeypatch.setattr(main, "ROOT", tmp_path)
    monkeypatch.setattr("digitalfly.simulation.experiment.ROOT", tmp_path)
    with TestClient(main.create_app(RunConfig(engine="toy"), render=False), base_url="http://127.0.0.1:8000") as client:
        answer = client.get("/api/notebooks")
    assert answer.status_code == 503 and "Notebook storage" in answer.json()["detail"]
