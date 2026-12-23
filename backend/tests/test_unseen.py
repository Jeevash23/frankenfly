"""Regression tests for the locked single-cell test and opt-in joint feedback."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from digitalfly import mcp, studies, unseen
from digitalfly.api.models import ConnectomeParameters, RunConfig
from digitalfly.neural import cord
from digitalfly.simulation.engines import FlyGymBody, LEGS


def test_dead_zone_and_causal_delay():
    assert np.array_equal(unseen.shrink(np.array([-21, -10, 0, 4, 10, 12])), [-11, 0, 0, 0, 0, 2])
    r = np.zeros(160)
    r[60] = 60
    out = unseen.predict(r, [1.])
    assert np.flatnonzero(out[unseen.PRIMARY])[0] == 60+12-50
    assert np.flatnonzero(out["Thresholded static"])[0] == 60+16-50
    r[110:] = 100
    assert np.array_equal(unseen.predict(r, [1.])[unseen.PRIMARY][:60], out[unseen.PRIMARY][:60])
    with pytest.raises(ValueError):
        unseen.predict(np.full(55, np.nan), [1.])


@pytest.mark.parametrize("fs", [4000, 10000])
def test_stimulus_masks_and_epoch_resets(fs):
    times = np.arange(4*fs)/fs
    ball = np.arange(400)/100 + .004875
    raw = dict(t_ephys=np.tile(times, 2), t_ball=np.tile(ball, 2), stim=np.zeros(800),
               ephys_A=np.zeros(8*fs), ephys_SR=fs, ball_SR=100)
    raw["stim"][150] = 1
    raw["ephys_A"][fs:3*fs:fs//20] = 15
    arrays, windows, info = unseen.segments(raw, [1.])
    assert info["epochs"] == 2 and windows[0] == (50, 150) and windows[-1] == (450, 800)
    assert windows[1][0] >= 250 and arrays[unseen.PRIMARY].any()
    assert not arrays[unseen.PRIMARY][-350:].any()
    assert len(arrays["zero"]) == sum(b-a for a, b in windows)
    raw["t_ball"][401] += .001
    with pytest.raises(ValueError, match="acquisition"):
        unseen.segments(raw, [1.])


def test_frozen_before_yaw(tmp_path, monkeypatch):
    folder = tmp_path / "data/recordings"
    folder.mkdir(parents=True)
    paths = [folder/f"rayshubskiy2025-a2_s_{i}.mat" for i in unseen.IDS]
    for path in paths:
        path.write_bytes(b"fixture")
    (folder/"downloads.json").write_text(json.dumps([dict(name=p.name, sha256=unseen.steering.digest(p)) for p in paths]))
    monkeypatch.setattr(unseen.vnc, "ROOT", tmp_path)
    monkeypatch.setattr(cord, "load", lambda: None)
    monkeypatch.setattr(cord, "Cord", lambda _: SimpleNamespace(describe=lambda: {}))
    monkeypatch.setattr(unseen.transfer, "response", lambda _: [1.])
    loaded = []
    def read(path, variable_names, squeeze_me):
        if "yaw" in variable_names:
            assert loaded == paths
            return {"yaw": np.arange(100)}
        loaded.append(path)
        return dict(t_ball=np.arange(100)*.01, t_ephys=np.arange(4000)/4000, stim=np.zeros(100),
                    ephys_SR=4000, ball_SR=100, ephys_A=np.zeros(4000))
    monkeypatch.setattr(unseen, "loadmat", read)
    result = unseen.run(folder)
    assert len(result["files"]) == 7 and not result["both_lower"]
    assert result["averages"][unseen.PRIMARY]["mae_interval"] == [0., 0.]
    assert "single-transfer" in mcp.TOOLKIT_COMMANDS
    reports = tmp_path/"runs/toolkit"
    reports.mkdir(parents=True)
    for name in ("x", "y"):
        (reports/(name+".json")).write_text(json.dumps(dict(command="single-transfer", **result)))
    ev = studies.evidence(tmp_path, studies.Evidence(reports=["x", "y"]))
    assert "Thresholded VNC MAE (°/s)" in ev["outcomes"]


def test_diagnostic_and_equal_weighting():
    rows = []
    for n in (2, 200):
        y = np.tile([0., 40.], n)
        rows += unseen.summarize(str(n), {"zero": np.zeros_like(y), "trial": np.full_like(y, n), "better": y}, y, 1)
    for r in rows:
        assert r["small_wrong_cost"] + r["small_overshoot_cost"] + r["small_help"] == pytest.approx(r["small_cost"])
        assert r["small_cost"] + r["large_cost"] == pytest.approx(r["mae_deg_s"]-20)
    assert unseen.aggregate(rows)["trial"]["mae"] == pytest.approx((20 + 180)/2)
    assert unseen.aggregate(rows)["better"]["both_wins"] == 2
    assert isinstance(unseen.aggregate(rows)["trial"]["both_wins"], int)
    json.dumps(unseen.aggregate(rows))


def test_feedback_is_leg_specific_and_resets():
    graph = dict(relays={}, motors={"a": "right_front_leg"}, sources={"d": "DNa02_right"},
                 edges=[("d", "a", 10, 20)])
    ref, active = cord.Cord(graph), cord.Cord(graph, feedback=True)
    x = np.zeros(6)
    active.sense_joints(x, .01)
    x[3] = .3
    active.sense_joints(x, .01)
    assert .6 < active.gain[3] < 1 and np.count_nonzero(active.gain != 1) == 1
    assert active.integrate([0, 10, 0], .01) < ref.integrate([0, 10, 0], .01)
    active.reset()
    assert np.all(active.gain == 1) and active.previous_angle is None
    with pytest.raises(ValueError):
        active.sense_joints([np.nan]*6, .01)


def test_tibia_mapping_and_guards():
    dofs = [SimpleNamespace(child=SimpleNamespace(name=k+"_tibia")) for k in reversed(LEGS)]
    body = SimpleNamespace(fly=SimpleNamespace(get_jointdofs_order=lambda: dofs))
    assert list(FlyGymBody.tibia_angles(body, {"joint_position_rad": list(range(6))})) == [5,4,3,2,1,0]
    assert "proprioception" not in ConnectomeParameters().model_dump()
    with pytest.raises(ValueError, match="dynamic VNC"):
        ConnectomeParameters(proprioception=True)
    with pytest.raises(ValueError, match="FlyGym"):
        RunConfig(engine="toy", neural_model="connectome", connectome_parameters={"dynamic_vnc": True, "proprioception": True})


@pytest.mark.flygym
def test_flygym_joint_feedback_reruns_from_rest():
    from digitalfly.data.presets import load_config
    from digitalfly.simulation.experiment import Experiment
    if not cord.CACHE.is_file():
        pytest.skip("Needs the optional BANC graph")
    config = load_config("steering-feedback")
    exp = Experiment(config, render=False)
    try:
        def trace():
            assert exp.connectome_snapshot()["cord_gain"] == [1.]*6
            steps = []
            for _ in range(30):
                exp.advance()
                steps.append(exp.connectome_snapshot()["cord_gain"] + list(exp.sample.motor))
            return np.array(steps)
        one = trace()
        assert np.all(one[0, :6] == 1.) and np.all(one[-1, :6] < 1.)
        exp.reset(config)
        assert np.allclose(trace(), one, rtol=0, atol=1e-10)
    finally:
        exp.close()
