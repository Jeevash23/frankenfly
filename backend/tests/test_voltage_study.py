import json

import numpy as np
import pytest

from digitalfly import voltage as v, voltage_data as data, voltage_study as study


def trial(group, count=6):
    series = []
    for number in range(count):
        x = np.zeros((1200, 9))
        x[:, data.FLY] = x[:, data.RUN] = number
        x[:, data.TIME] = np.arange(len(x))
        x[:, data.VM] = -40.
        x[5::20, data.VM] += 3.
        x[7::20, data.FORWARD] = 2*v.SIGNS[group]
        x[7::20, data.YAW] = 7.
        x[5::20, data.MIDDLE] = 40.
        series.append(x)
    table = np.vstack(series)
    return group, table, v.prepare(table, group), dict(ids=count)


def test_earlier_member_can_have_larger_rise_and_comparisons_use_correct_endpoint():
    _, table, p, _ = trial("MDN", count=1)
    pairs, x, d = study.ordered(p, "voltage")
    np.testing.assert_array_equal(pairs[0], [5, 15])
    assert (x == 3.).all() and not d.any()
    result = study.contrasts(table, pairs)
    assert result["forward"] == dict(pre=0., future=-2., change=-2.)
    assert result["absolute"]["change"] == 7.
    p["rises"]["voltage"] *= -1
    reverse = study.ordered(p, "voltage")[0]
    assert reverse.tolist() == pairs[:, ::-1].tolist()
    with pytest.raises(ValueError, match="repeated"):
        study.contrasts(table, np.repeat(pairs, 2, axis=0))


def test_motion_contrast_and_prediction_verdicts_are_distinct_and_units_survive():
    r = study.score(trial(g) for g in data.GROUPS)
    assert r["supported"] and not r["lower_all"] and not r["scale_passed"]
    assert r["averages"]["DopaMeander Updated forward"]["units"] == "mm/s"
    assert r["averages"]["MDN Updated yaw"]["units"] == "°/s"
    for g in data.GROUPS:
        m = r["groups"][g]["matched"]
        assert m["voltage"]["forward"]["sign_p"] == pytest.approx(1/64)
        assert m["voltage"]["pairs"] == 360 and m["events6"]["pairs"] == 360
        assert m["voltage"]["stable"]["predicted"] == 6 and not m["events3"]["ids"]
        assert m["voltage"]["forward"]["mean"] == 2*v.SIGNS[g]
    json.dumps(r, allow_nan=False)
    r.update(source="fixture", assumptions="synthetic")
    text = study.markdown(r)
    assert "mm/s" in text and "°/s" in text and "criterion missed" in text
    with pytest.raises(ValueError, match="Both"):
        study.score([trial("MDN", count=1)])


def test_agent_summary_separates_forward_and_turning_units():
    from digitalfly import mcp
    r = study.score(trial(g, count=2) for g in data.GROUPS)
    shown = mcp._motor_summary(r, "voltage-test.json")
    assert "forward_lower" in shown and len(shown["outcomes"]) > 10
    assert "MDN Updated forward RMSE (mm/s)" in shown["outcomes"]
    assert "MDN Updated forward RMSE (°/s)" not in shown["outcomes"]
    assert "DopaMeander Updated yaw MAE (°/s)" in shown["outcomes"]
