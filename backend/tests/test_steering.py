"""Steering calibration and multi-channel decoding do not depend on local raw recordings."""
from pathlib import Path
import json
import numpy as np
import pytest

from digitalfly import compare, steering
from digitalfly.data import presets
from digitalfly.neural.connectome import ConnectomeCircuit
from digitalfly.mcp import TOOLKIT_COMMANDS


def pair(seed, length=1000):
    rng = np.random.default_rng(seed)
    a, b = rng.normal(20, 5, size=(2, length))
    return dict(info={"source": str(seed)}, valid=np.ones(length, dtype=bool),
                yaw=4*np.roll(b, 17) - 2*np.roll(a, 11),
                rates={("DNa02_L", 15.): a, ("DNa01_L", 5.75): b, ("DNa02_R", 15.): a+2*b})


def test_peak_threshold_sweep_matches_existing_detector_and_known_pulses():
    fs = 10000
    rng = np.random.default_rng(4)
    voltage = rng.normal(0, .1, 4*fs)
    pulses = np.arange(650, len(voltage)-650, 1377)
    voltage[pulses] += 4
    for mode in (True, False):
        indices, prominence = steering.candidates(voltage, fs, 7.5, reference=mode)
        chosen = indices[prominence >= 15]
        assert np.array_equal(chosen, pulses)
        if not mode:
            assert np.array_equal(chosen, compare.detect_spikes(voltage, fs))
        assert steering.spike_quality(chosen, fs, 4)["short_intervals"] == 0
    assert steering.spike_quality(np.array([0, 10, 30]), fs, 4)["short_intervals"] == 1
    with pytest.raises(ValueError):
        steering.reference_voltage(voltage[1:], fs)
    with pytest.raises(ValueError):
        steering.candidates(np.array([np.nan]), fs, 7.5)


def test_joint_channels_reduce_error_with_planted_signals_and_no_test_target_leakage():
    group = [pair(i) for i in range(4)]
    group[0]["valid"][130] = False
    def first():
        return {r["predictor"]: r for r in steering.score_pairs(group, True, 15., 5.75) if r["source"] == "0"}
    before = first()
    assert before["both"]["samples"] == 1000-50-51
    assert before["both"]["rmse_deg_s"] < min(before[k]["rmse_deg_s"] for k in ("DNa01", "DNa02"))
    group[0]["yaw"] += 150
    after = first()
    for method in ("DNa01", "DNa02", "both", "training_mean"):
        assert after[method]["bias_deg_s"] == pytest.approx(before[method]["bias_deg_s"]-150)
    with pytest.raises(ValueError, match="distinct"):
        steering.score_pairs([group[0]]*3, True, 15., 5.75)


def test_bilateral_uses_right_minus_left_and_frozen_run_coefficients():
    group = [pair(i) for i in range(3)]
    weights = np.zeros(51)
    weights[10] = 1
    for record in group:
        d = record["rates"]["DNa02_R", 15.] - record["rates"]["DNa02_L", 15.]
        record["yaw"] = np.roll(d, 10) + 3
    model = weights, 3, dict(gain=1, lag_s=.10, offset_deg_s=3)
    scores = steering.score_pairs(group, False, 15., 5.75, {"sim": model})
    for key in ("sim filter", "sim single lag"):
        assert all(r["rmse_deg_s"] < 1e-10 for r in scores if r["predictor"] == key)
    group[0]["valid"][::3] = False
    with pytest.raises(ValueError, match="valid histories"):
        steering.score_pairs(group, False, 15., 5.75)


def test_recording_identity_and_clock_checks(tmp_path):
    mixed = tmp_path/"rayshubskiy2025-a1_a2_d_02.mat"
    mixed.write_bytes(b"broken")
    with pytest.raises(ValueError, match="Same-side"):
        compare.rayshubskiy_recording(mixed)
    with pytest.raises(ValueError, match="manifest"):
        steering.read_pair(mixed, mixed=True)
    with pytest.raises(ValueError, match="matching"):
        steering.read_pair(mixed)
    with pytest.raises(ValueError, match="distinct"):
        steering.paired_steering([mixed]*3)
    t = tmp_path/"telemetry.csv"
    t.write_text("time_s,sensor_l,sensor_r\n" + "0,1,1\n"*601)
    with pytest.raises(ValueError, match="10 ms"):
        steering.sensory_replay(tmp_path)
    assert {"paired-steering", "calibrate-steering", "spike-audit"} <= TOOLKIT_COMMANDS


def test_calibration_matches_only_neural_moments_and_presets_keep_controls():
    a = steering.rate_features(np.ones((101, 2)))
    b = steering.rate_features(np.full((101, 2), 10.))
    assert steering.mismatch(a, a) == 0 < steering.mismatch(b, a)
    with pytest.raises(ValueError):
        steering.rate_features(np.full((101, 2), np.nan))
    for preset in ("single", "dual", "triple"):
        p = presets.load_config("steering-"+preset).connectome_parameters
        assert p.readout_weights == dict(DNa02=1., DNa01=0 if preset=="single" else .5, DNp09=.05 if preset=="triple" else 0)
        assert len(ConnectomeCircuit(p).readouts) == 3
    assert presets.load_config("spiking-dna02").connectome_parameters.motor_delay_ms == 0
    assert presets.load_config("steering-calibrated").connectome_parameters.spiking.input_rate_hz == 8


def test_verified_reference_on_development_recording():
    path = Path(__file__).resolve().parents[2]/".cache/recordings/rayshubskiy2025-a2_d_13.mat"
    if not path.exists():
        pytest.skip("optional recording")
    report = steering.spike_audit([path])
    left = report["records"][0]["channels"]["DNa02_L"]
    assert left["15.0"]["count"] == 571
    assert left["reference_15"]["count"] == 856
    assert "Intervals below 2 ms" in steering.markdown("spike-audit", report)
    json.dumps(report, allow_nan=False)


def test_threshold_selection_excludes_outer_fly_and_matches_direct_scores():
    data = [pair(i) for i in range(4)]
    for i, p in enumerate(data):
        p["rates"]["DNa02_L", 10.] = np.random.default_rng(i+100).normal(size=1000)

    def results():
        folds = []
        for a2 in (15., 10.):
            moments = []
            rows = steering.score_pairs(data, True, a2, 5.75, collect=moments)
            direct = steering.score_pairs(data[1:], True, a2, 5.75)
            assert steering._inner_error(moments, 0, slice(None)) == pytest.approx(
                np.mean([r["rmse_deg_s"] for r in direct if r["predictor"] == "both"]))
            folds.append((moments, rows))
        return next(row for row in steering.nested_scores(folds, True)
                    if row["source"] == "0" and row["predictor"] == "nested both")

    original = results()
    assert original["a2_prominence"] == 15.
    data[0]["yaw"] = data[0]["rates"]["DNa02_L", 10.] * 500
    changed = results()
    assert changed["a2_prominence"] == original["a2_prominence"]
    assert changed["inner_rmse_deg_s"] == original["inner_rmse_deg_s"]
    assert changed["rmse_deg_s"] != original["rmse_deg_s"]


def test_jump_uses_the_selected_preset_and_explicit_overrides(tmp_path):
    import subprocess
    import sys
    root = Path(__file__).resolve().parents[2]
    output = tmp_path / "preset"
    command = [sys.executable, "scripts/toolkit.py", "jump", "--preset", "steering-dual",
               "--duration", ".2", "--engine", "toy", "--set", "seed=9",
               "--export-dir", str(tmp_path), "--out", str(output)]
    subprocess.run(command, cwd=root, check=True, timeout=60)
    data = json.loads(output.with_suffix(".json").read_text())
    assert data["config"]["seed"] == 9
    assert data["config"]["engine"] == "toy"
    assert data["config"]["connectome_parameters"]["readout_weights"] == {"DNa02": 1., "DNa01": .5, "DNp09": 0.}


def test_two_epochs_are_one_fly_with_no_boundary_leakage():
    t, e = np.tile(np.arange(300)/100, 2), np.tile(np.arange(3000)/1000, 2)
    raw = dict(t_ball=t, t_ephys=e, ephys_A=e, ephys_B=-e, stim=e*0, yaw=t, ephys_SR=1000, ball_SR=100)
    blocks = steering.split_epochs(raw)
    assert len(blocks) == 2 and all(len(b["t_ephys"]) == 3000 for b in blocks)
    broken = e.copy()
    broken[3000] = 3.
    with pytest.raises(ValueError, match="resets"):
        steering.split_epochs(dict(raw, t_ephys=broken))
    epochs = [pair(i, 300) for i in (1, 2)]
    for epoch in epochs:
        epoch["info"].update(duration_s=3., channels={"DNa02_L": {"15.0": dict(count=3, short_intervals=1)}})
    result = steering.combine_epochs(epochs)
    assert result["info"]["duration_s"] == 6.
    level = result["info"]["channels"]["DNa02_L"]["15.0"]
    assert level["count"] == 6 and level["fraction_under_2ms"] == .5
    _, keep = steering._history([result["yaw"]], result["valid"])
    assert keep.sum() == 499 and not keep[250:301].any()
