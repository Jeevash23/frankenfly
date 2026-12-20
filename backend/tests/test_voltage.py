import numpy as np
import pytest

from digitalfly import voltage as study, voltage_data as v


def record(n=100):
    a = np.zeros((n, 9))
    a[:, v.TIME] = np.arange(n)
    a[:, v.VM] = -45
    return a


def test_preparation_matches_disjoint_seconds_in_the_same_minute_only():
    a = record(1250)
    p = study.prepare(a, "MDN")
    left, right = p["pairs"].T
    assert len(left) == 62
    assert len(set(p["pairs"].ravel())) == 124
    assert np.all(left//600 == right//600) and np.all(right == left+10)
    assert left[0] == 5 and right[0] == 15 and left[-1] == 1225
    assert p["index"][0] == 9 and p["index"][-1] == len(a)-3
    # No movement endpoint of any matched second influences assignment or orientation.
    a[7::10, v.FORWARD:v.YAW+1] = 1.e6
    other = study.prepare(a, "MDN")
    np.testing.assert_array_equal(p["pairs"], other["pairs"])
    np.testing.assert_array_equal(p["distances"], other["distances"])
    np.testing.assert_array_equal(p["rises"]["voltage"], other["rises"]["voltage"])
    a[:, v.VM] = np.arange(len(a))**2
    np.testing.assert_array_equal(p["pairs"], study.prepare(a, "MDN")["pairs"])


def test_limits_resets_ties_and_unmatched():
    features = np.zeros((4, 4))
    features[:2, 0] = [10., 13.]
    assert list(study.pair_indices(features)) == [(2, 3, 0.)]
    features[0, 0] = 11.
    assert list(study.pair_indices(features)) == [(2, 3, 0.), (0, 1, 2.)]
    a = np.vstack([record(15), record(21)])
    a[15:, v.RUN] = 1
    p = study.prepare(a, "MDN")
    assert p["pairs"].tolist() == [[20, 30]]
    assert p["index"].tolist() == [9, 10, 11, 12]+list(range(24, 34))
    a[16, v.TIME] = 2
    with pytest.raises(ValueError):
        study.prepare(a, "MDN")
    with pytest.raises(ValueError):
        list(study.pair_indices(np.zeros((61, 4))))


def test_forward_signs_and_yaw_magnitude_have_no_future_dependence():
    a = record()
    a[:, v.YAW] = -45.
    a[30, v.VM] += 3.
    k = np.array([30])
    x, y = study.FORWARD_NAMES[2], study.YAW_NAMES[2]
    d = study.predictions(a, k, "DopaMeander")
    m = study.predictions(a, k, "MDN")
    assert d[x][0] == pytest.approx(np.tanh(1.)) and d[x][0] == -m[x][0]
    assert m[y][0] == d[y][0] < d[study.YAW_NAMES[1]][0] < 0
    a[31:] = 100.
    for name, forecast in study.predictions(a, k, "MDN").items():
        np.testing.assert_array_equal(m[name], forecast)
