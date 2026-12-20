import numpy as np
import pytest

from digitalfly import foothold_study as st, turn_range as tr


@pytest.mark.parametrize("hz", [20, 30, 100])
def test_support_history_uses_only_complete_nonoverlapping_past_intervals(hz):
    x = np.arange(3*hz, dtype=float)
    i = np.array([2*hz])
    expected = x[1:2*hz+1].reshape(20, -1).mean(1)[::-1]
    x[2*hz+1:] = -1e6
    x[0] = 1e10
    np.testing.assert_allclose(tr.history(x, hz, i)[0], expected)
    with pytest.raises(ValueError):
        tr.history(x, hz, i-1)


def test_symmetric_samples_preserve_center_and_crps_equals_pairwise_definition():
    rng = np.random.default_rng(44)
    center, y = rng.normal(size=(2, 39))
    x = tr.offsets(rng.normal(size=(39, 20)))+center[:, None]
    np.testing.assert_allclose(x.mean(1), center)
    np.testing.assert_allclose(np.median(x, axis=1), center)
    expected = abs(x-y[:, None]).mean()-.5*abs(x[:, None, :]-x[:, :, None]).mean()
    r = tr.measures(x, y)
    assert r["crps"] == pytest.approx(expected)
    assert r["coverage50"] <= r["coverage80"] <= r["coverage90"]
    assert r["width50"] <= r["width80"] <= r["width90"]
    with pytest.raises(ValueError):
        tr.measures(x[:, ::-1], y)


def test_zero_spread_gives_mae_and_known_threshold_probability():
    p = np.array([0., 10., -30., 30.])
    y = np.array([1., 30., 20., -35.])
    result = tr.measures(np.repeat(p[:, None], 40, axis=1), y)
    assert result["brier"] == .5
    assert result["crps"] == pytest.approx(abs(p-y).mean())
    assert result["width80"] == 0
    two_points = tr.measures(tr.offsets(np.full((1, 20), 10.)), np.zeros(1))
    assert two_points["crps"] == 5.


def test_replay_restarts_for_each_trial_and_weights_flies_equally():
    info = {k: dict(hz=30, fly=k[0]) for k in ("A1", "A2", "B1")}
    yaw = {k: np.zeros(95) for k in info}
    data = {k: {name: np.zeros(95) for name in (tr.ZERO, tr.STATIC, tr.DYNAMIC, tr.SUPPORT)} for k in info}
    for m in ("A1", "B1"):
        data[m][tr.SUPPORT][:] = 20.
    report = tr.evaluate(yaw, data, info, st.windows)
    assert report["averages"][tr.ZERO]["magnitude"] == pytest.approx(15.)
    assert report["averages"][tr.ZERO]["mean_ratio"] is None
    assert report["units"]["A"]["methods"][tr.ZERO]["magnitude"] == 10.
    assert report["dynamic_minus"][tr.STATIC]["mean"] == 0.
    assert report["samples"] == 40
    assert "CRPS" in tr.markdown(report)
    data["B1"][tr.STATIC] = np.zeros(94)
    with pytest.raises(ValueError, match="unequal"):
        tr.evaluate(yaw, data, info, st.windows)
    with pytest.raises(ValueError):
        tr.evaluate(yaw, {}, info, st.windows)


def test_width_timing_preserves_all_centers_and_resets_within_trial():
    legs = np.repeat(np.arange(1., 21.)[:, None], 20, axis=1)
    center = np.arange(20.)**2
    diagnostic = tr.timing(legs, legs[::-1], np.roll(legs, 10, axis=0), center, center+legs[:, 0])
    a, b = diagnostic["methods"]["recent"], diagnostic["methods"]["older"]
    assert a["coverage80"] == 1. and a["width80"] == b["width80"]
    assert a["crps"] < b["crps"]
    assert [v["mae"] for v in diagnostic["quartiles"]] == [3., 8., 13., 18.]
    series = {key: {tr.SUPPORT: np.full(160, 2.*v), tr.DYNAMIC: np.zeros(160)}
              for v, key in enumerate(("short", "long"))}
    info = {k: dict(hz=30, fly="A") for k in series}
    yaw = {"short": np.zeros(100), "long": np.zeros(160)}
    r = tr.timing_check(yaw, series, info, st.windows)
    assert r["windows"] == 35
    assert r["differences"]["circular"]["crps"]["mean"] == 0.
    assert r["differences"]["older"]["width80"]["mean"] == 0.
