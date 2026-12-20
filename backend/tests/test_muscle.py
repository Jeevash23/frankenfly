import json

import numpy as np
import pytest

from digitalfly import afferents, muscle as m, muscle_study as study, phase


def toy():
    x = np.zeros((2, 6, 12))
    for i in range(6):
        x[:, i, i] = [.6, .4]
        x[:, i, i+6] = [.7, .3]
    return (phase.normalized(x),)*3


@pytest.mark.parametrize("hz", [20, 30])
def test_physics_and_guard(hz):
    rng = np.random.default_rng(71)
    a = rng.normal(1.8, .15, (150, 6, 4))
    c = rng.normal(0, 8, 150)
    pred, states = m.forecast(a, c, toy(), hz)
    mirror, _ = m.forecast(np.roll(a, 3, axis=1), -c, toy(), hz)
    assert np.std(pred[m.DYNAMIC]) > 0
    assert not np.allclose(pred[m.DYNAMIC], pred[m.STATIC])
    assert not np.allclose(pred[m.DYNAMIC], pred["Instant muscle"])
    assert not np.allclose(pred[m.DYNAMIC], pred["Held calcium"])
    assert np.allclose(pred[m.DYNAMIC], -mirror[m.DYNAMIC])
    assert not m.forecast(a*0, c, toy(), hz)[0][m.DYNAMIC].any()
    assert not m.forecast(np.tile(a[:, :3], (1, 2, 1)), c, toy(), hz)[0][m.DYNAMIC].any()
    a[100:] += 1.
    c[100-hz//10:] += 50.
    after, _ = m.forecast(a, c, toy(), hz)
    for key in pred.keys()-{m.SHIFT}:
        np.testing.assert_array_equal(pred[key][:100], after[key][:100])
    assert not np.array_equal(pred[m.SHIFT][:100], after[m.SHIFT][:100])
    assert len(states) == 2
    with pytest.raises(ValueError):
        m.forecast(a, c[:-1], toy(), hz)
    c[20] = np.nan
    with pytest.raises(ValueError):
        m.forecast(a, c, toy(), hz)


def test_force_and_lever():
    a = np.ones((1, 6, 2))
    q = np.full((1, 6), np.pi/2)
    f = m.tension(a, q, q*0)
    assert np.allclose(f, m.FORCE_UN)
    assert np.all(m.tension(a, q+.4, q*0) < f)
    move = m.tension(a, q, q*10)
    assert (move[:, :, 1] < f[:, :, 1]).all() and (move[:, :, 0] > f[:, :, 0]).all()
    f[:] = 0
    f[0, 0, 0] = 30.
    np.testing.assert_allclose(m.traction(f, 30), np.degrees([30*.03/.6*1.2/.5]))


def test_projection_and_timing():
    for hz in (20, 30):
        ramp = np.arange(150)/hz
        projected, held, _ = m.calcium(ramp, hz)
        err = study.neural_errors(ramp, (projected, held), hz)
        assert np.allclose(err[1], -.25)
        assert np.all(abs(err[0]) < abs(err[1]))
        assert np.all(m.calcium(ramp*0+1., hz)[0] == 1.)
    with pytest.raises(ValueError):
        m.calcium(ramp, 25)


def test_lock_detects_change_before_file_read(tmp_path, monkeypatch):
    t = {"first": {"synthetic": np.zeros(100)}}
    meta = dict(plan=study.steering.digest(study.PLAN), hashes=phase.hashes(t))
    lock = tmp_path/"manifest.json"
    lock.write_text(json.dumps(meta))
    monkeypatch.setattr(study, "LOCK", lock)
    t["first"]["synthetic"][3] = 2.
    with pytest.raises(ValueError, match="Refusing"):
        study.targets(tmp_path, t, meta)


def test_endpoint_and_magnitude_are_distinct():
    y = np.linspace(-30., 30., 180)
    trials = {"example-1": {m.DYNAMIC: .2*y, m.STATIC: .1*y, m.ZERO: y*0}}
    rows = study.collect({"example-1": y}, trials, {"example": 30}, 0)
    assert not study.magnitude(rows[0])["passed"]
    assert rows[0]["mae_deg_s"] < rows[1]["mae_deg_s"] < rows[2]["mae_deg_s"]
    assert study.magnitude(dict(magnitude=8, measured=10, p90=25, measured_p90=20))["passed"]
    assert not study.magnitude(dict(magnitude=8, measured=10, p90=26, measured_p90=20))["passed"]
    trials["example-1"][m.STATIC] = y[:-1]
    with pytest.raises(ValueError):
        study.collect({"example-1": y}, trials, {"example": 30}, 0)


@pytest.mark.skipif(not afferents.CACHE.exists() or not afferents.cord.CACHE.exists(), reason="Optional BANC data")
def test_signed_projection():
    full, cut, positive = m.kernels(30)
    assert np.min(positive) >= 0
    assert not np.allclose(full, positive)
    assert not np.allclose(full, cut)
