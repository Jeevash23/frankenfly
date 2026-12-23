"""Contract tests for the opt-in dynamic cord and the training-free external benchmark."""
import json

import numpy as np
import pytest

from digitalfly import mcp, studies, transfer
from digitalfly.api.models import ConnectomeParameters, RunConfig
from digitalfly.data import presets
from digitalfly.neural import cord
from digitalfly.neural.connectome import circuit_summary
from digitalfly.simulation.experiment import Experiment


def graph():
    return dict(relays={"r": "acetylcholine", "s": "gaba"}, motors={"m": "right_front_leg"},
                sources={"d": "DNa02_right"},
                edges=[("d", "r", 10, 50), ("r", "s", 5, 20), ("s", "r", 5, 30), ("r", "m", 5, 20)])


def test_feedback_and_state():
    model = cord.Cord(graph())
    assert model.matrix[0, 1] < 0
    assert model.recurrent_edges == 2
    model.advance([0., 10., 0.], .01)
    assert not model.legs.any()
    model.advance([0., 30., 0.], .01)
    assert model.state[0] > 0 and not model.legs.any()
    model.advance([0., 30., 0.], .01)
    assert model.legs[3] > 0 and model.turn_hz > 0
    model.reset()
    assert model.baseline is None and not model.legs.any() and model.turn_hz == 0
    ablated = cord.Cord(graph(), recurrent=False)
    assert not ablated.recurrent_edges and not np.allclose(transfer.response(model), transfer.response(ablated))
    with pytest.raises(ValueError):
        model.advance([0., np.nan, 0.], .01)
    with pytest.raises(ValueError):
        model.advance([1., 0., 0.], 0)
    with pytest.raises(ValueError, match="contractive"):
        cord.Cord(dict(graph(), edges=graph()["edges"]+[("r", "r", 10, 10)]))


@pytest.mark.parametrize("real", [False, True])
def test_frozen_predictions_reproduce_streaming_updates(real):
    if real and not cord.CACHE.is_file():
        pytest.skip("Optional BANC cache absent")
    model = cord.Cord(cord.load() if real else graph())
    rates = np.random.default_rng(9).uniform(0, 100, (3, 510))
    kernels = {transfer.DYNAMIC: transfer.response(model)}
    actual = transfer.predict(rates, kernels, {})[transfer.DYNAMIC]
    expected = []
    for trial in rates:
        model.reset()
        raw = [model.advance([0., value, 0.], .01) for value in trial]
        expected.extend(raw[38:-12])
    assert np.allclose(actual, expected, rtol=0, atol=1.e-10)
    assert np.max(abs(actual)) <= cord.LIMIT


def test_no_future_or_other_trial_changes_an_earlier_prediction():
    kernels = {transfer.DYNAMIC: transfer.response(cord.Cord(graph()))}
    rates = np.full((2, 200), 7.)
    rates[0, 100:] = 70
    result = transfer.predict(rates, kernels, {})
    first, second = result[transfer.DYNAMIC].reshape(2, -1)
    assert not first[:62].any() and first[63] > 0 and not second.any()
    assert np.array_equal(result["Wrong trial"].reshape(2, -1)[1], first)
    assert not result["Static contrast"][:66].any()
    assert np.allclose(result[transfer.DYNAMIC], transfer.predict(rates+13, kernels, {})[transfer.DYNAMIC])
    with pytest.raises(ValueError):
        transfer.predict(-rates, kernels, {})
    with pytest.raises(ValueError):
        transfer.resample(np.arange(1000)*.01, np.ones((2, 1000)))


def test_yaw_only_changes_scores():
    y = np.arange(160.).reshape(2, -1)
    predictions = {transfer.DYNAMIC: np.ones(60)}
    rows = transfer.score("x", predictions, y)
    assert rows[1]["rmse_deg_s"] == 20
    assert rows[-1]["samples"] == 60
    assert rows[-1]["rmse_deg_s"] != transfer.score("x", predictions, -y)[-1]["rmse_deg_s"]
    assert np.array_equal(predictions[transfer.DYNAMIC], np.ones(60))
    with pytest.raises(ValueError):
        transfer.score("x", predictions, y[:, :-1])


def test_cache_errors_and_legacy_serialization(tmp_path, monkeypatch):
    assert "dynamic_vnc" not in ConnectomeParameters().model_dump()
    target = tmp_path/"absent"
    monkeypatch.setattr(cord, "CACHE", target)
    with pytest.raises(presets.PresetUnavailable, match="BANC"):
        presets.load("steering-dynamic")
    target.write_text("{}")
    with pytest.raises(ValueError, match="pinned"):
        cord.load()


def test_live_state_and_model_guards():
    if not cord.CACHE.is_file():
        pytest.skip("Optional BANC cache absent")
    config = presets.load_config("steering-dynamic")
    p = config.connectome_parameters
    assert {r["cell_type"] for r in circuit_summary(p)["readouts"]} == {"DNa01", "DNa02", "DNp09"}
    assert p.dynamic_vnc and p.dynamics == "spiking"
    for change in [dict(dynamics="rate"), dict(readout_types=["DNa02"]), dict(circuit="fafb783-dna02")]:
        with pytest.raises(ValueError, match="Dynamic VNC"):
            p.model_copy(update=change).check_against_circuit()
    exp = Experiment(RunConfig(**{**config.model_dump(), "engine": "toy"}), render=False)
    try:
        for _ in range(10):
            exp.advance()
        active = exp.circuit.cord
        assert len(exp.connectome_snapshot()["cord_legs"]) == 6
        previous = active.state.copy()
        exp.set_connectome_parameters(p.model_copy(update={"output_gain": 2}))
        assert exp.circuit.cord is active and np.array_equal(previous, active.state)
        exp.set_connectome_parameters(p.model_copy(update={"dynamic_vnc": False}))
        assert exp.circuit.cord is None and "cord_legs" not in exp.connectome_snapshot()
        exp.set_connectome_parameters(p)
        assert exp.circuit.cord is not active and not exp.circuit.cord.state.any()
    finally:
        exp.close()


def test_frozen_notebook_and_mcp(tmp_path):
    assert "cord-transfer" in mcp.TOOLKIT_COMMANDS
    folder = tmp_path/"runs/toolkit"
    folder.mkdir(parents=True)
    for name in ("first", "second"):
        (folder/(name+".json")).write_text(json.dumps(dict(command="cord-transfer",
            protocol_sha256="p", averages={"test": dict(rmse=1.)})))
    table = studies.evidence(tmp_path, studies.Evidence(reports=["first", "second"]))
    assert table["outcomes"]["Frozen test RMSE (°/s)"] == [1., 1.]


def test_paired_masks_reset_state_and_preserve_channel_identity(monkeypatch):
    monkeypatch.setattr(cord, "load", graph)
    valid = np.ones(500, dtype=bool)
    valid[200:250] = False
    x = np.r_[np.ones(250)*30, np.zeros(250)]
    pair = dict(info=dict(source="test", sha256="verified"), valid=valid, yaw=np.zeros(500),
                rates={("DNa02_L", "3mV"): x, ("DNa01_L", 5.75): x})
    result = transfer.paired_check([pair])
    assert all(r["rmse_deg_s"] == 0 and r["samples"] == 350 and r["segments"] == 2 for r in result["rows"])
    assert "Paired development" in transfer.markdown(result)
