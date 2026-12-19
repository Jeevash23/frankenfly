"""Fixed timing, input ordering, open-loop gain replay and paired walking contracts."""
import json

import numpy as np
import pytest

from digitalfly import gait, mcp, motor_study as study, studies, unseen
from digitalfly.neural import cord


def simple(feedback):
    return cord.Cord(dict(relays={}, motors={"a": "right_front_leg"}, sources={"d": "DNa02_right"},
                           edges=[("d", "a", 10, 20)]), feedback=feedback)


def test_stance_uses_contact_and_preserves_common_gain():
    model = simple("stance")
    with pytest.raises(ValueError, match="foot contacts"):
        model.sense_joints(np.zeros(6), .01, [1]*6)
    contact = np.array([True, False, False, False, False, False])
    model.sense_joints(np.zeros(6), .01, contact)
    model.sense_joints(np.ones(6), .01, contact)
    assert model.gain[0] < 1 < model.gain[1] and model.gain.mean() == pytest.approx(1)
    model.reset()
    for x in range(10):
        model.sense_joints(np.arange(6)*x, .01, [False]*6)
    assert np.array_equal(model.gain, np.ones(6))
    old = simple(True)
    old.sense_joints(np.zeros(6), .01)
    old.sense_joints(np.ones(6), .01)
    assert (old.gain < 1).all()


def test_gait_shift_has_common_support():
    t = np.arange(100)
    angles = np.sin(t[:, None]+np.arange(6))
    for s in (-1, 0, 1):
        scores = gait.gains(simple("stance"), angles, angles > 0, s)
        assert scores["mean_gain"] == pytest.approx(1) and scores["frames"] == 97
    with pytest.raises(ValueError):
        gait.gains(simple(True), angles, angles > 0, 2)


def test_timing_controls_are_causal_except_intentional_shift():
    h = np.array([.75, .25])
    bank = {"full": h, "cut": h}
    r = np.zeros(200)
    r[60] = 40
    x = study.predictions(r, bank)
    assert np.flatnonzero(x["Old VNC 120 ms"])[0] == 22
    assert np.flatnonzero(x[study.PRIMARY])[0] == 25
    assert np.flatnonzero(x["Static 160 ms"])[0] == 26
    assert np.array_equal(x["No recurrence"], x[study.PRIMARY])
    assert not np.array_equal(x["Aligned VNC 150 ms"], x[study.PRIMARY])
    r[130:] = 60
    for key, arr in study.predictions(r, bank).items():
        if key != "Shifted":
            np.testing.assert_array_equal(x[key][:80], arr[:80])
    neg = study.predictions(-r, bank, bilateral=True)
    assert np.array_equal(neg["Exploratory VNC"], neg[study.PRIMARY])
    assert np.all(study.predictions(-r, bank)["Exploratory VNC"] >= 0)
    with pytest.raises(ValueError):
        study.predictions(np.full(100, np.nan), bank)


def test_dual_electrodes_subtract_before_threshold(monkeypatch):
    def detect(v, fs, level):
        assert level == 5.75
        return np.flatnonzero(v), None
    monkeypatch.setattr(unseen.steering, "candidates", detect)
    v = np.zeros(8000)
    v[4000:4100:20] = 1
    raw = dict(t_ball=np.arange(200)/100, t_ephys=np.arange(8000)/4000, ball_SR=100, ephys_SR=4000,
               ephys_A=v, ephys_B=v.copy(), stim=np.zeros(200))
    data, _, info = unseen.segments(raw, {"full": np.ones(1), "cut": np.ones(1)}, forecast=study.predictions, a1=True)
    assert info["events"] == info["right_events"] == 5
    assert np.all(data[study.PRIMARY] == 0)
    raw["ephys_B"] = np.zeros(10)
    with pytest.raises(ValueError, match="right electrode"):
        unseen.segments(raw, None, a1=True)


def test_optional_graph_and_stance_preset():
    if not cord.CACHE.is_file():
        pytest.skip("Requires the optional BANC graph")
    for channel in ("DNa01", "DNa02"):
        bank = study.kernels(channel)
        assert bank["full"].sum() == pytest.approx(bank["cut"].sum())
        assert np.linalg.norm(bank["full"] - bank["cut"]) > 0
    from digitalfly.data.presets import load_config
    assert load_config("steering-stance").connectome_parameters.proprioception == "stance"


def test_walk_pairing_and_agents(tmp_path, monkeypatch):
    def row(root, mode, seed):
        return dict(seed=seed, mode=mode, distance=seed+.5*(mode=="stance"), speed=0., bearing=1.)
    monkeypatch.setattr(study, "walk_row", row)
    result = study.walks(tmp_path)
    assert result["averages"]["stance"]["distance_vs_dynamic"]["interval"] == [.5, .5]
    assert "motor-study" in mcp.TOOLKIT_COMMANDS
    folder = tmp_path / "runs/toolkit"
    folder.mkdir(parents=True)
    for key in ("a", "b"):
        (folder/(key+".json")).write_text(json.dumps(dict(command="motor-study", **result)))
    ev = studies.evidence(tmp_path, studies.Evidence(reports=["a", "b"]))
    assert ev["outcomes"]["stance distance (mm)"] == [9., 9.]
    with pytest.raises(ValueError):
        study.paired_delta([np.nan])
