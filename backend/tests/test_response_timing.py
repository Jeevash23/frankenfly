import numpy as np
import pytest

from digitalfly import response_timing as timing


def test_latency_crosses_own_baseline_only_after_onset():
    y = np.ones(101)
    y[40:50] += np.tile([-1., 1.], 5)
    y[50] = 100.
    y[52] = 3.
    y[57] = 4.
    assert timing.crossing(y, "2sd")["ms"] == 70
    assert timing.crossing(y, "1.5sd")["ms"] == 20
    assert timing.crossing(y, "sustained")["ms"] is None
    y[58] = 4.
    assert timing.crossing(y, "sustained")["ms"] == 70
    with pytest.raises(ValueError):
        timing.crossing(y[:-1], "2sd")


def test_partial_censoring_and_ties():
    flat = np.zeros(101)
    response = flat.copy()
    response[55] = 2.
    records = {"a": dict(eligible=True, stance=dict(trace=response), swing=dict(trace=flat)),
               "b": dict(eligible=True, stance=dict(trace=response), swing=dict(trace=response)),
               "c": dict(eligible=False)}
    stats = timing.latency(records, "2sd")
    assert stats["earlier"] == 0 and stats["missing"] == 1
    assert stats["difference"]["mean"] == 0.
    assert stats["capped"]["mean"] == -225.


def test_control_clock_uses_local_eligibility():
    markers = np.zeros(1501)
    markers[600:605] = markers[1200:1205] = 1.
    speed = np.full_like(markers, 8.)
    speed[550:600] = speed[150:200] = 4.
    states = np.zeros_like(markers)
    states[100] = 1
    out = timing.fixed_times(markers, states, speed)
    assert out["times"].tolist() == [100, 200, 300, 400, 500, 700, 800, 900, 1000, 1100]
    assert out["select"].tolist() == [True, False]+[True]*8
    assert out["stance"][0] == 1
    markers[200] = 1
    with pytest.raises(ValueError):
        timing.fixed_times(markers, states, speed)


def test_shared_threshold_equalizes_amplitude_criterion():
    y = np.zeros(101)
    y[52:55] = 3.
    y[56] = 9.
    a, b = y.copy(), y.copy()
    a[40:50] = np.tile([1., -1.], 5)
    b[40:50] = np.tile([3., -3.], 5)
    example = {"file": dict(eligible=True, stance=dict(trace=a), swing=dict(trace=b))}
    assert timing.latency(example, "2sd")["difference"]["mean"] == -40
    assert timing.latency(example, "shared")["difference"]["mean"] == 0
