import csv

import numpy as np
import pytest

from digitalfly import phase, afferents


def toy():
    x = np.zeros((3, 6, 12))
    for i in range(6):
        x[:, i, i] = [.6, .3, .1]
        x[:, i, i+6] = [.8, .4, .1]
    return phase.normalized(x)


def test_projection_counts_and_steady():
    g = {"relays": {"x": "gaba"}, "motors": {"y": "left_front_leg"}}
    aff = {"sources": {"a": (0, 3), "b": (1, 2)}, "edges": [("a", "y", 5, 100), ("b", "x", 10, 50)]}
    p = afferents.projection(g, aff)
    assert p.shape == (2, 12) and p[1, 3] == .05 and p[0, 8] == .2
    assert np.count_nonzero(p) == 2
    h = toy()
    x = np.ones((90, 12))
    assert np.allclose(phase.propagate(x, h)[3:], 1.)
    assert np.allclose(x @ h.sum(0).T, 1.)
    with pytest.raises(ValueError):
        phase.normalized(np.zeros_like(h))


def test_phase_direction_and_memory():
    rng = np.random.default_rng(3)
    move = rng.normal(size=(125, 6, 4))*.15
    neural = rng.normal(size=len(move))*10
    h = toy()
    before = phase.forecast(move, neural, h, h)
    mirror = phase.forecast(np.roll(move, 3, axis=1), -neural, h, h)
    assert np.allclose(before[phase.DYNAMIC], -mirror[phase.DYNAMIC])
    assert np.array_equal(before["No recurrence"], before[phase.DYNAMIC])
    for control in ["No phase", "No motor memory", "No sensory projection", phase.STATIC]:
        assert not np.allclose(before[phase.DYNAMIC], before[control])
    assert np.all(abs(before[phase.DYNAMIC]) <= 25)
    move[80:] += 1
    neural[77:] += 30
    after = phase.forecast(move, neural, h, h)
    for k in before:
        if k != "Shifted calcium":
            np.testing.assert_allclose(before[k][:80], after[k][:80])
    assert not phase.forecast(move*0, neural, h, h)[phase.DYNAMIC].any()
    move[80] = np.nan
    with pytest.raises(ValueError):
        phase.forecast(move, neural, h, h)


def test_target_intervals():
    yaw = np.zeros(100)
    yaw[63:66] = [30., 60., 90.]
    i, y, quiet = phase.windows(yaw)
    assert i[0] == 60 and i[-1] == 94
    assert y[0] == 60 and y[1] == 50 and quiet[0] and not quiet[4]
    assert phase.windows(yaw, -1)[1][0] == 30
    assert phase.windows(yaw, 1)[1][0] == 50
    with pytest.raises(ValueError):
        phase.windows(yaw, 3)


def test_unread_labels_and_trial_reset(tmp_path):
    p = tmp_path/"trial.csv"
    names = [f"Angle {leg}_leg {angle}" for leg in phase.LEGS for angle in phase.ANGLES]
    with p.open("w") as f:
        writer = csv.writer(f)
        writer.writerow(["Date", "Fly", "Trial", "ROI", "Frame_times", "Yaw", "dFF", *names])
        for trial in [1, 2]:
            for roi in [0, 1]:
                for i in range(95):
                    writer.writerow([20190101, 3, trial, roi, i/30, "WITHHELD", roi, *([1.]*24)])
    trials = phase.table(p, "SS34574")
    assert len(trials) == 2
    for pose, neural in trials.values():
        assert pose.shape == (95, 6, 4) and (neural == 1).all()
    with pytest.raises(ValueError):
        phase.table(p, "SS34574", True)
    with pytest.raises(ValueError):
        phase.path_for(tmp_path, "SS34574")


def test_direction_agreement():
    x = np.array([4., 5., -1., -3., 2.])
    v = {phase.DYNAMIC: x, phase.STATIC: -x, "Neural only": np.array([1., -1., -2., 2., 0.]),
         "No calcium": x, phase.ZERO: x*0}
    gated = phase.agreement(v)
    assert gated[phase.DYNAMIC].tolist() == [4., 0., -1., 0., 0.]
    assert gated[phase.STATIC].tolist() == [0., -5., 0., 3., 0.]
    assert np.array_equal(gated["Ungated "+phase.DYNAMIC], x)


def test_twenty_hz_physical_horizon():
    rate = phase.camera_hz("SS36118")
    assert rate == 20
    # A linear time ramp in seconds, sampled at interval centers.
    for hz in (rate, 30):
        ramp = (np.arange(140)+.5)/hz
        i, y, _ = phase.windows(ramp, hz=hz)
        np.testing.assert_allclose(y-i/hz, .15)
        assert i[0] == hz*2
