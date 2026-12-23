import numpy as np
import pytest

from digitalfly import gait_contact as g


def test_sparse_labels_and_equal_recording_weights():
    rng = np.random.default_rng(4)
    y = rng.choice([False, True], size=(600, 6))
    first = g.compare("a", {g.SUPPORT: y.astype(float)}, y)
    y[:, 1:] = True
    second = g.compare("b", {g.SUPPORT: ~y}, y)
    average = g.summarize(first+second, g.SUPPORT)
    assert average["auc"] == .5 and average["eligible"] == 7
    assert len(average["excluded"]) == 5
    assert g.summarize(first, g.SUPPORT, 1)["auc"] < 1.
    with pytest.raises(ValueError):
        g.compare("b", {g.SUPPORT: y[:-1]}, y)


def test_clock_and_joint_layout(monkeypatch):
    labels = np.ones((6, 599))
    names = [f"{g.gait.LEGS[i]}_leg" for i in g.ORDER]
    names[1:1] = ["ThC_yaw", "f8", "<", "ThC_pitch", "ThC_roll", "CTr_pitch",
                  "FTi_pitch", "CTr_roll", "TiTa_pitch"]
    arrays = np.arange(42*12000).reshape(42, -1)
    monkeypatch.setattr(g.gait, "numeric_lists",
                        lambda _, angles: (names, arrays) if angles else (g.gait.LEGS, labels))
    a, y = g.joints(None, None)
    assert a.shape == (599, 6, 7) and y.shape == (599, 6)
    np.testing.assert_array_equal(a[:, 0, 5], arrays[25, :599*20:20])
    labels[0, 10] = -1
    with pytest.raises(ValueError):
        g.joints(None, None)
