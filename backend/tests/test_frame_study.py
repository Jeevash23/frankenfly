import numpy as np
import pytest

from digitalfly import frame_study as study
from digitalfly import synchronized as sync


def inputs():
    ratio = np.column_stack([np.ones(8), np.exp(np.arange(8)*.03)])
    observed = np.repeat(np.arange(8), 35)
    signal = np.repeat(np.arange(8)*20., 35)
    motion = np.full((len(signal), 3), 20.)
    kernel = np.ones((1, 6))/12
    return ratio, observed, signal, motion, kernel


def test_change_cancels_channel_scales_and_detects_real_updates():
    ratio, observed, *_ = inputs()
    change, age, future = study.changes(ratio, observed)
    np.testing.assert_allclose(change[35:], 3)
    np.testing.assert_allclose(change, study.changes(ratio*[20, .03], observed)[0], atol=1.e-12)
    assert np.all(future[-70:] == 0) and age[35] == 0 and age[69] == 34
    with pytest.raises(ValueError):
        study.changes(-ratio, observed)
    with pytest.raises(ValueError):
        study.changes(ratio, observed[::-1])


def test_window_and_past_only():
    ratio, observed, signal, motion, kernel = inputs()
    before, _ = study.forecast(ratio, observed, signal, motion, kernel)
    expected = np.tile(np.arange(35) < 10, 7)[:-15]
    np.testing.assert_array_equal(before[study.PRIMARY] != 0, expected)
    np.testing.assert_allclose(before[study.PRIMARY], before[study.STATIC])
    ratio[4:, 0] = 30.
    motion[140:] = 3.
    signal[140:] = 0.
    after, _ = study.forecast(ratio, observed, signal, motion, kernel)
    for key in (study.PRIMARY, study.STATIC, study.NO_CUTOFF, study.NO_GATE):
        # Each first affected output is at grid 140 + 15 - 50.
        np.testing.assert_array_equal(before[key][:105], after[key][:105])
        assert before[key][105] != after[key][105]
    assert not np.array_equal(before[study.FUTURE][:105], after[study.FUTURE][:105])


def test_movement_gate_and_errors():
    ratio, index, signal, motion, kernel = inputs()
    pred, _ = study.forecast(ratio, index, signal, motion*0, kernel)
    assert not pred[study.PRIMARY].any() and pred[study.NO_GATE].any()
    y = np.array([0., -5., 1., 7., 12.])
    p = np.array([1., 3., 4., 2., 0.])
    d = study.errors(y, p)
    assert [d[k] for k in ("still", "opposite", "overshoot", "correct")] == pytest.approx([.2, .6, .4, -.4])
    assert d["below_ten"] + d["larger"] == pytest.approx(np.mean(abs(y-p)-abs(y)))


def test_fly_weights_and_integrity(monkeypatch, tmp_path):
    args = inputs()
    ratio, observed, signal, motion, h = args
    original = {}
    for name in study.SECOND:
        original[tmp_path/(name+".zip")] = study.prepare(
            (0., np.arange(len(signal))*.01, signal, motion, {"source": name}, (ratio, observed)), h)
    t = np.arange(3000)*.001
    monkeypatch.setattr(sync, "ball", lambda path, epoch: (t, np.ones(len(t))))
    report = study.score(original)
    assert report["averages"][study.PRIMARY]["vs_zero"]["wins"] == 4
    assert "Second sessions" in study.markdown(report)
    next(iter(original.values()))[3][study.PRIMARY][0] += 1.
    with pytest.raises(ValueError, match="changed"):
        study.score(original)
    with pytest.raises(ValueError, match="four"):
        study.score({})
