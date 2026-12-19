import numpy as np
import pytest

from digitalfly import joint_motion as jm, population as pop


@pytest.mark.parametrize("rate", [-250., 0., 120., 360.])
def test_angular_units_and_translation(rate):
    points = np.array([[1., 1.], [0., 1.], [-1., 1.], [1., -1.], [0., -1.], [-1., -1.]])
    a = np.deg2rad(rate)/100
    other = points @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]]) + [.1, -.04]
    v = (other-points)*100
    w, _ = jm.rotation((other+points)[None]/2, v[None], np.arange(6.)[None])
    assert w[0] == pytest.approx(rate, abs=.15)


def test_clock_alignment_and_sign():
    raw = np.column_stack((np.arange(pop.N), np.zeros(pop.N)))
    raw[205, 1] = -np.pi/180
    raw[206, 1] = np.pi/180
    y = pop.target(raw)
    assert len(y) == pop.N-205
    assert y[0] == pytest.approx(10)
    assert y[1] == pytest.approx(0)
    raw[500, 0] += 1
    with pytest.raises(ValueError):
        pop.target(raw)


def test_equivalent_steady_and_timing(monkeypatch):
    rng = np.random.default_rng(11)
    p = rng.normal(size=(350, 6, 3))*.1
    p[:, :, 2] -= 1.2
    a = rng.normal(size=(350, 6))
    n = rng.normal(size=350)
    impulse = np.array([[.25]*6, [.75]*6])/6
    monkeypatch.setattr(jm, "responses", lambda *args, **kwargs: impulse)
    before = jm.forecasts(p, a, n)
    assert np.allclose(before["No recurrence"], before[jm.DYNAMIC])
    assert np.allclose(before["Dynamic 60 ms"][:-9], before[jm.DYNAMIC][9:])
    assert np.any(abs(before[jm.DYNAMIC]) > 0)
    for x in [p, a, n]:
        x[200:] *= -1
    after = jm.forecasts(p, a, n)
    for name in before:
        if name == "Shifted joints":
            continue
        end = 206 if "60 ms" in name else 215
        assert np.allclose(after[name][:end], before[name][:end])
    a[5, 0] = np.nan
    with pytest.raises(ValueError):
        jm.forecasts(p, a, n)


def test_still_legs():
    w, a, s = jm.legs(np.full((200, 6, 3), -1.), np.ones((200, 6)))
    assert np.all(w == 0.) and np.all(a == 0.) and (s >= 0).all()


def test_paired_differences():
    rows = []
    for i, fly in enumerate(pop.FLIES):
        rows.extend(pop.evaluate(fly, {jm.ZERO: np.zeros(210), jm.DYNAMIC: np.full(210, i)}, np.ones(5)))
    d = pop.paired(rows, jm.ZERO)
    assert d["wins"] == 1 and not d["lower_both"]
    assert d["leave_out"]["Fly5"]["mae"] == pytest.approx(0.)
    with pytest.raises(ValueError):
        pop.score(None, {})


def test_refuse_invalid_cache(tmp_path):
    with pytest.raises(ValueError):
        pop.checked(tmp_path, "Fly1", "post_processed.pkl")
