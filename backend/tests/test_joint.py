"""Deterministic offline checks. The public recordings and BANC are optional."""
import json

import numpy as np
import pytest

from digitalfly import joint, mcp, studies, vnc
from digitalfly.data.presets import load_config


def test_event_matching_is_ordered_bounded_and_one_to_one():
    assert joint.match([10, 12], [11], 2) == dict(tp=1, fn=1, fp=0)
    assert joint.match([10, 20], [1, 15, 19], 5) == dict(tp=2, fn=0, fp=1)
    assert joint.review_windows({"1": [1]}, np.array([9999, 10010, 14000]))["f1"] == 1
    assert joint.metrics([joint.match([], [])])["recall"] is None
    with pytest.raises(ValueError):
        joint.match([0, 0], [])
    with pytest.raises(ValueError):
        joint.match([], [], -1)


def test_voltage_rule_uses_raw_mv_and_resolves_bursts():
    v = np.full(1000, -40.)
    v[[100, 120, 150, 200]] += [5., 4., 3., 2.9]
    assert list(joint.detect(v, 10000)) == [100, 150]
    with pytest.raises(ValueError):
        joint.detect(v, 1000)
    v[3] = np.nan
    with pytest.raises(ValueError):
        joint.detect(v, 10000)


def test_joint_loss_and_grid_do_not_use_yaw(monkeypatch):
    target = dict(DNa01=dict(mean=17, p99=64), DNa02=dict(mean=23, p99=94))
    assert joint.loss(target, target) == 0
    other = dict(target, DNa01=dict(mean=0, p99=0))
    assert joint.loss(other, target) > 0
    with pytest.raises(ValueError):
        joint.grid([], other)
    monkeypatch.setattr(joint, "replay", lambda s, i, d, seed, w: target if (i, d, w) == (16, 0, .275) else other)
    rows = joint.grid([], target)
    assert len(rows) == 20 and min(rows, key=lambda row: row["loss"])["input_hz"] == 16


def test_trial_history_cannot_cross_boundaries():
    t = np.arange(2000)*.0015
    signals = np.stack([t, t+100])
    x, y, history = joint.external_trials(t, signals, -signals)
    assert x.shape == (500, 51)
    assert np.allclose(x[:, 0], -y)
    assert np.allclose(x[:, 20], -history)
    assert x[250, -1] == 100 and x[:250].max() < 3
    with pytest.raises(ValueError):
        joint.external_trials(t*2, signals, signals)
    with pytest.raises(ValueError):
        joint.external_trials(t, signals[:1], signals)


def test_coarse_rate_agreement_keeps_trials_separate():
    t = np.arange(2000)*.0015
    v = np.zeros((2, len(t)))
    v[1, [20, 800, 1700]] = 5.
    rate = np.zeros_like(v)
    rate[1] = 1
    result = joint.rate_agreement(t, v, rate)
    assert result["seconds"] == 6 and result["mae_hz"] == 0
    assert result["correlation"] == pytest.approx(1.)


def test_direct_and_intrinsic_leg_paths_only():
    leg = vnc.LEGS[0]
    first = [("d", "i", 5, 50), ("d", "m", 10, 200), ("d", "brain", 30, 100)]
    second = [("i", "m", 10, 100), ("brain", "m", 20, 100), ("i", "wing", 8, 40)]
    def result(n):
        return vnc.project({"d": "DNa02_left"}, {"i"}, {"m": leg}, first, second, n)
    x = result(5)
    assert x["matrix"]["DNa02_left"][leg] == pytest.approx(.06)
    assert x["paths"] == dict(direct=1, two_edge=1)
    assert result(6)["paths"] == dict(direct=1)
    assert vnc.weights(x["matrix"]) == {"DNa02": 1}
    with pytest.raises(ValueError):
        vnc.weights({})


def test_presets_and_agent_access():
    assert {"joint-calibration", "vnc-paths", "validate-steering"} <= mcp.TOOLKIT_COMMANDS
    dual, fit, cord = [load_config("steering-"+n).connectome_parameters for n in ("dual", "joint", "vnc")]
    assert fit.spiking == cord.spiking and fit.readout_weights == dual.readout_weights
    assert fit.spiking.input_rate_hz == 16 and fit.spiking.synapse_weight_mv == .275
    assert dual.spiking.input_rate_hz == 24 and cord.readout_weights["DNp09"] > 0


def test_verified_inputs(tmp_path):
    manifest = tmp_path / "test.json"
    manifest.write_text(json.dumps([dict(name="data", bytes=1, sha256="bad")]))
    (tmp_path / "data").write_bytes(b"x")
    with pytest.raises(ValueError, match="mismatched"):
        vnc.verified(tmp_path, manifest)


def test_joint_evidence(tmp_path):
    folder = tmp_path / "runs/toolkit"
    folder.mkdir(parents=True)
    for name, result in [
        ("vnc-paths", dict(thresholds=[dict(minimum=5, relays=3, motors=4)])),
        ("joint-calibration", dict(source="test", best=dict(input_hz=1, synapse_mv=.2, dna01_drive_hz=0, loss=1))),
        ("validate-steering", dict(groups=dict(external=dict(averages=dict(zero=dict(rmse=4)))))),
    ]:
        (folder / (name+".json")).write_text(json.dumps(dict(command=name, **result)))
    table = studies.evidence(tmp_path, studies.Evidence(reports=["joint-calibration", "validate-steering", "vnc-paths"]))
    assert table["outcomes"]["external zero RMSE (°/s)"] == [None, 4, None]
    assert table["outcomes"]["Leg motor cells"] == [None, None, 4]


def test_optional_banc_reproduces_preset():
    pytest.importorskip("pyarrow")
    folder = vnc.ROOT / ".cache/banc"
    if not (folder / "banc_888_edgelist_simple_v3.feather").exists():
        pytest.skip("BANC v888 archive absent")
    result = vnc.build(folder)
    assert len(result["sources"]) == 6
    assert result["thresholds"][0]["weights"] == pytest.approx(
        load_config("steering-vnc").connectome_parameters.readout_weights)


def test_leg_trace_uses_side_and_refuses_other_circuits(tmp_path, monkeypatch):
    from digitalfly import compare
    (tmp_path / "metadata.json").write_text(json.dumps(dict(neural=dict(circuit_sha256="abc"))))
    (tmp_path / "telemetry.csv").write_text("test")
    def recording(folder, cell):
        return compare.Recording([0, .01, .02], [0, 2, 4], [1, 1, 1], [0, 0, 0])
    monkeypatch.setattr(compare, "model_recording", recording)
    matrix = {"DNa02_left": dict.fromkeys(vnc.LEGS, .5), "DNa01_right": dict.fromkeys(vnc.LEGS, 1)}
    result = dict(circuit_sha256="abc", thresholds=[dict(matrix=matrix)], note="test")
    trace = vnc.trace(result, tmp_path)
    assert trace["mean_support"]["left_front_leg"] == 2
    assert trace["rows"][2]["right_hind_leg"] == 3
    with pytest.raises(ValueError):
        vnc.trace(dict(result, circuit_sha256="other"), tmp_path)


def test_voltage_threshold_is_selected_without_held_fly():
    files = [dict(thresholds={"3.0": dict(mae_hz=a), "2.5": dict(mae_hz=b)}) for a, b in [(0, 9), (4, 2), (5, 2)]]
    assert joint.select_rate_rule(files, 0) == "2.5"
    files[0]["thresholds"]["3.0"]["mae_hz"] = 1000
    assert joint.select_rate_rule(files, 0) == "2.5"
    with pytest.raises(ValueError):
        joint.select_rate_rule(files[:1], 0)


def test_population_summary_separates_calibration_animal():
    rng = np.random.default_rng(31)
    pairs = []
    for number in range(1, 5):
        review = {key: joint.metrics([joint.match([1], [1])])
                  for key in ("ephys_A 3mV", "ephys_A original", "ephys_B original")}
        pair = dict(info=dict(source=f"fly_0{number}.mat", review=review), valid=np.ones(400, dtype=bool),
                    rates={("DNa02_L", level): rng.random(400) for level in ("3mV", 15.)},
                    yaw=rng.normal(size=400))
        pair["rates"]["DNa01_L", 5.75] = rng.random(400)
        pairs.append(pair)
    result = joint.validate(pairs)
    scores = result["groups"]["3mV"]
    assert scores["averages"]["zero"]["flies"] == 4
    assert scores["excluding_calibration"]["zero"]["flies"] == 3
    assert "Excluding calibration" in joint.markdown("validate-steering", result)
