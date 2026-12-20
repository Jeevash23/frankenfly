import numpy as np
import pytest

from digitalfly import correction as c


def test_right_hs_sign_timing_in_each_bout():
    vm = np.r_[np.arange(301.), np.arange(351.)]
    x = c.walk(vm, vm, np.array([1, 302]), np.array([301, 652]))
    np.testing.assert_array_equal(x["times"], [200, 501, 551])
    np.testing.assert_allclose(x["rise"], -50.)
    np.testing.assert_allclose(x["level"], [-158, -158, -208])
    y = c.outcomes(vm, x, c.BOUTS)
    np.testing.assert_allclose(y["target"], [275, 275, 325])
    assert y["past"][0] == 145.5
    assert y["older"][0] == 95.5
    np.testing.assert_allclose(y["history"].mean(1), (y["past"]+y["older"])/2)
    vm[171:] = 1e5
    altered = c.walk(vm, vm, np.array([1, 302]), np.array([301, 652]))
    for k in set(x)-{"rotated"}:
        np.testing.assert_array_equal(x[k][0], altered[k][0])
    with pytest.raises(ValueError):
        c.walk(vm, vm, np.array([1, 301]), np.array([301, 652]))
    with pytest.raises(ValueError):
        c.walk(vm, vm, np.array([1, 301.5]), np.array([300.5, 652]))


def test_rightward_response_and_preceding_speed():
    flags = np.zeros(220)
    flags[50:55] = flags[160:165] = 1
    speed = np.ones_like(flags)*5
    speed[50:55] = 10.
    speed[110:160] = 6
    x = c.pulses(flags, flags, speed)
    assert list(x["select"]) == [False, True]
    assert list(x["stance"]) == [1, 1]
    y = c.outcomes(-flags, x, c.PULSES)["right"]
    assert y.shape == (2, 101)
    assert np.all(y[:, 50:55] == 1.)
    with pytest.raises(ValueError):
        c.pulses(flags, flags+2, speed)


def test_event_indices_and_speed_groups():
    t = np.array([0., 2., 2.001, 8., 10.])
    speed = np.zeros(5000)
    speed[500:1000] = 1.
    speed[3499:3999] = .25
    x = c.events(t, speed)
    np.testing.assert_array_equal(x["times"], [1000, 3999])
    np.testing.assert_array_equal(x["fast"], [True, False])
    np.testing.assert_array_equal(x["slow"], [False, True])
    v = np.zeros(5000)
    v[1000] = 9e8
    v[1001:2001] = 15.
    y = c.outcomes(v, x, c.AFFECTED)
    assert list(y["change"]) == [15., 0.]
    assert list(y["short"]) == [15., 0.]
    with pytest.raises(ValueError):
        c.events(t[::-1], speed)
    with pytest.raises(ValueError):
        c.bins(v, np.array([1]), 10, 3)


def test_marker_sensitivity_retains_both_definitions():
    series = np.zeros(250)
    series[55:60] = 1.01
    series[155:160] = 1.
    out = c.pulses(series, np.ones(250), np.full(250, 6.))
    assert list(out["times"]) == [55, 155]
    assert list(out["select"]) == [False, True]
    assert list(out["crossing"]) == [True, True]
