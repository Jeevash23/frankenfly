import json

import numpy as np
import pytest

from digitalfly import consistency as model, social_data, social_pose as pose


def test_consistency_requires_unchanged_velocity_and_ignores_axes():
    series = np.tile([3., -4.], (15, 1))
    speed, weight = model.movement(series)
    np.testing.assert_allclose(speed[4:], 5.)
    np.testing.assert_allclose(weight[4:], 1.)
    series[5:10] = 0.
    series[10:] = [[1., 0.], [-1., 0.], [1., 0.], [-1., 0.], [0., 0.]]
    speed, weight = model.movement(series)
    assert weight[9] == weight[-1] == 0.
    assert weight[5] == pytest.approx(.8)
    np.testing.assert_allclose(model.movement(series[:, ::-1]), (speed, weight))
    for bad in (series[:0], series[:, :1], series*np.nan):
        with pytest.raises(ValueError):
            model.movement(bad)


def trajectory():
    t = np.arange(945)/150.
    pos = np.column_stack([t, np.cos(t)])
    axis = np.column_stack([np.cos(t*4.), np.sin(t*4.)])
    rng = np.random.default_rng(133)
    tips = rng.normal(size=(1, 6, 2))+np.sin(t[:, None, None]*np.arange(1, 7)[None, :, None])
    return pos, axis, axis*2., pos[:, None]+tips


@pytest.mark.banc
def test_new_clock_keeps_old_predictions_and_freezes_future():
    inputs = trajectory()
    bank = pose.kernels()
    old = pose.prepare(*inputs, bank)
    new = model.prepare(*inputs, bank)
    assert set(model.POINTS).issubset(new)
    for left, right in [(model.OLD_STATIC, pose.STATIC), (model.OLD_DYNAMIC, pose.DYNAMIC), ("long", "history"),
                        ("time", "time"), ("inferred", "inferred"), (pose.TAPER, pose.TAPER)]:
        np.testing.assert_array_equal(new[left], old[right])
    for raw, clean in [(model.RAW, model.DYNAMIC), (model.RAW_STATIC, model.STATIC)]:
        assert np.max(abs(new[raw])) > 0.
        np.testing.assert_allclose(new[raw]*new["consistency"], new[clean], atol=1.e-12)
    cutoff = new["time"][3]
    for a in inputs:
        a[cutoff+1:] += 7.
    changed = model.prepare(*inputs, bank)
    for k in new:
        end = 43 if k in ("history", "long") else 4
        np.testing.assert_array_equal(new[k][:end], changed[k][:end])
    assert np.max(abs(changed[model.DYNAMIC][4:]-new[model.DYNAMIC][4:])) > 0.
    with pytest.raises(ValueError):
        model.leg_signals(inputs[-1][:pose.MINIMUM-1], bank)


@pytest.mark.banc
def test_prior_split_overlap_stops_before_prediction(monkeypatch):
    monkeypatch.setattr(social_data, "arrays", lambda *args, **kwargs: {})
    monkeypatch.setattr(social_data, "videos", lambda a: [("seen", "day", {})])
    with pytest.raises(ValueError, match="Repeated"):
        next(social_data.forecasts("folder", previous={"seen"}))


def test_untouched_video_hashes_checked_before_scoring(monkeypatch, tmp_path):
    path = tmp_path/"lock.json"
    monkeypatch.setattr(model, "LOCK", path)
    monkeypatch.setattr(model, "inputs", lambda folder: {"previous": "history"})
    monkeypatch.setattr(model, "forecasts", lambda folder: iter([("v", {"a": 0}, {}, {})]))
    path.write_text(json.dumps(model.freeze(tmp_path)))
    seen = []
    monkeypatch.setattr(social_data, "target", lambda *args: [seen.append(True)])
    assert len(list(model.verified(tmp_path))) == len(seen) == 1
    path.write_text(json.dumps(dict(previous="history", records={"v": {"a": 1}})))
    with pytest.raises(ValueError, match="forecasts"):
        list(model.verified(tmp_path))
    path.write_text(json.dumps(dict(previous="other", records={})))
    with pytest.raises(ValueError, match="development"):
        list(model.verified(tmp_path))
    assert seen == [True]


def test_equal_video_weights_date_effects_and_diagnostic_partition(monkeypatch):
    from digitalfly import consistency_study as study, studies
    monkeypatch.setattr(model, "SPLITS", {"testtrain": (3, 1500)})

    def video(k, length, observed):
        y = np.full(length, float(observed))
        s = {key: np.zeros(length) for key in model.POINTS}
        s.update(time=np.arange(length), speed=np.arange(length)*.75, column=np.zeros(length, dtype=int),
                 history=np.ones(length+39), long=np.ones(length+39), consistency=np.full(length, .5))
        s[model.DYNAMIC] += 1.
        s[model.RAW] += 2.
        meta = dict(split="testtrain", windows=length, tracks=1, day="D1" if k < 2 else "D2")
        return str(k), meta, s, y

    stream = [video(0, 8, 3), video(1, 10, 2), video(2, 2, -1)]
    report = study.score(stream)
    assert report["dates"] == {"D1": 2, "D2": 1}
    assert report["subjects"] == 3 and report["windows"] == 20
    assert report["averages"][pose.ZERO]["mae"] == 2.
    assert report["pairs"][pose.ZERO]["mae"]["change"] == pytest.approx(-1./3.)
    assert report["differences"][pose.ZERO]["days"]["mae"]["mean"] == pytest.approx(0.)
    assert report["differences"][pose.ZERO]["mae"]["leave_one_out"] == [-1., 0.]
    assert report["pairs"][pose.ZERO]["mae"]["sign_p_holm"] == 1.
    assert report["bands"]["upper"]["videos"] == 2
    assert sum(v["change_total"] for v in report["bands"].values()) == pytest.approx(1./3.)
    assert "Recent 40 ms distribution CRPS (°/s)" in studies.motor_outcomes(report)
    assert "Each video" in study.markdown(dict(report, assumptions="simulated", source="toy"))
    assert json.dumps(report, allow_nan=False)
    with pytest.raises(ValueError, match="Incomplete"):
        study.score(stream[:2])
    with pytest.raises(ValueError, match="duplicate"):
        study.score([stream[0], stream[0]])
    with pytest.raises(ValueError, match="finite"):
        study.one_video(stream[0][2], np.full(8, np.nan))
