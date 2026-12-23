import json

import numpy as np
import pytest

from digitalfly import native_response as model, foothold


def signals():
    camera = np.arange(3000)*.009994
    times = np.arange(510)*.06155
    x = np.array([120, 400, 360])
    values = np.array([5., 9., 8.])[:, None]*np.sin(4.*times)
    return camera, times, values, x


def test_current_scan_is_not_complete_and_cannot_affect_the_forecast():
    camera, scans, values, x = signals()
    cutoff = np.arange(500, 1201, 10)
    out = model.signals(camera, scans, values, x, cutoff)
    done = out["scan"][-1]
    assert scans[done+1] <= camera[cutoff[-1]] < scans[done+2]
    values[:, done+1:] += 70.
    new = model.signals(camera, scans, values, x, cutoff)
    for key in out:
        np.testing.assert_array_equal(new[key], out[key])
    # Changing the last completed scan, however, changes only the most recent signal.
    values[:, done] += 10.
    changed = model.signals(camera, scans, values, x, cutoff)
    assert changed["population"][-1] != out["population"][-1]
    np.testing.assert_array_equal(changed["late"], out["late"])
    for wrong in (x*0., x[:1]):
        with pytest.raises(ValueError):
            model.signals(camera, scans, values, wrong, cutoff)
    with pytest.raises(ValueError):
        model.signals(camera, scans, values, x, np.array([100]))


def test_independent_regional_rescaling_cancels_in_log_changes():
    camera, scans, values, x = signals()
    cutoff = np.arange(500, 1201, 10)
    original = model.signals(camera, scans, values, x, cutoff)
    rescaled = (values+100.)*np.array([3., 1., .6])[:, None]-100.
    changed = model.signals(camera, scans, rescaled, x, cutoff)
    np.testing.assert_allclose(changed["population"], original["population"], atol=1.e-12)
    np.testing.assert_allclose(changed["side"], original["side"], atol=1.e-12)
    values[:, 60] = -100.
    assert np.isfinite(model.signals(camera, scans, values, x, cutoff)["population"]).all()


def test_motion_ratio_obeys_floor_and_uses_newest_values_first():
    neural = dict(population=np.log([1., 2., 3.]), late=np.zeros(3), older=np.zeros(3))
    z = np.zeros((3, 20))
    z[0, :5] = -130
    z[1, 5:] = 130
    out = model.gains(z, neural)
    np.testing.assert_allclose(out[model.MOTION], [1.5, .6, 1.])
    np.testing.assert_allclose(out[model.PRODUCT], [1.5, 1.2, 3.])
    np.testing.assert_allclose(out[model.OLDER], out[model.MOTION])
    np.testing.assert_allclose(out[model.INVERSE], [1.5, .3, 1./3.])
    with pytest.raises(ValueError):
        model.gains(z[:, :19], neural)


@pytest.mark.banc
def test_previous_inputs_remain_bitwise_equal_and_no_later_poses_can_leak():
    rng = np.random.default_rng(68)
    claw = rng.normal(0., .1, (2900, 6, 3))
    claw[:, :, 2] -= 1.
    claw[:, :, 0] += np.tile([1., 0., -1.], 2)
    knee = rng.normal(0., .1, (2900, 6))
    bank = model.kernels()
    t = np.arange(500, 1500, 10)
    trial = model.legs(claw, knee, bank, t)
    older, _ = foothold.forecast(claw, knee, 100, bank)
    for name, key in ((model.PREVIOUS, foothold.DYNAMIC), (model.STEADY, foothold.STATIC)):
        np.testing.assert_array_equal(trial[name], older[key][t])
    claw[t[-1]+1:] += 17.
    knee[t[-1]+1:] *= 2.
    new = model.legs(claw, knee, bank, t)
    for name, a in trial.items():
        if len(a) == len(t):
            np.testing.assert_array_equal(a, new[name])
    expected = trial["support"][t[:, None]-np.arange(10)].mean(1)
    np.testing.assert_allclose(trial["history"][:, 0], expected, atol=1.e-12)


def test_last_mismatch_prevents_all_fictrac_access(tmp_path, monkeypatch):
    lock = tmp_path/"lock"
    monkeypatch.setattr(model, "LOCK", lock)
    monkeypatch.setattr(model, "metadata", lambda: {"plan": "x"})
    monkeypatch.setattr(model, "prepared", lambda _: iter([("first", 1, {}), ("last", 2, {})]))
    lock.write_text(json.dumps(dict(plan="x", records={"first": 1, "last": 3})))
    monkeypatch.setattr(model.data, "paths", lambda *args, **kwargs: pytest.fail("read outcomes before checks"))
    with pytest.raises(ValueError, match="last"):
        list(model.verified(tmp_path))
