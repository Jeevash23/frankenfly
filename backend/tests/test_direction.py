import itertools

import numpy as np
import pytest

from digitalfly import direction as d, direction_study as study, persistence as wind


def test_expected_direction_matches_every_within_stratum_permutation():
    x = np.array([-1., 1., 2., 1., 0.])
    y = np.array([2., 0., 3., -4., -1.])
    strata = np.array([2, 2, 2, 5, 5])
    s = d.agreement(x, y, strata)
    null = [np.mean(x*np.array(a+b) > 0) for a in itertools.permutations(y[:3])
            for b in itertools.permutations(y[3:])]
    assert s["observed"] == pytest.approx(.2)
    assert s["expected"] == pytest.approx(np.mean(null))
    assert s["excess"] == pytest.approx(.2-np.mean(null))
    with pytest.raises(ValueError):
        d.agreement(x, y[1:], strata)


def test_trial_handedness_and_stillness_do_not_count_as_excess_agreement():
    trial = np.repeat(np.arange(3), 12)
    x = np.repeat(np.array([-1., 0., 1.]), 12)
    assert d.agreement(x, x, trial)["excess"] == 0.
    assert d.agreement(x, x, np.zeros_like(trial))["excess"] > 0


def sequence():
    t = np.arange(1201, dtype=float)[:, None]/50.
    x = np.column_stack((t, t*2, t**2))
    y = np.sin(x)
    clock = np.broadcast_to(t, x.shape)
    a = np.cos(x)*50.
    idx = wind.sample_index(x, y, clock, a)
    idx["prefix"] = wind.initial_speeds(x, y, np.unique(idx["column"]))
    return x, y, clock, a, idx


def test_historical_speed_uses_the_same_endpoints_as_each_past_angle():
    x, y, _, _, idx = sequence()
    v = d.speed_history(idx)
    for row in (0, 1, 130, 199, 200, len(v)-1):
        j = idx["column"][row]
        end = idx["time"][row]-np.arange(40)*5
        expected = np.hypot(x[end, j]-x[end-5, j], y[end, j]-y[end-5, j])*10.
        np.testing.assert_allclose(v[row], expected)
    np.testing.assert_array_equal(v[:, 0], idx["speed"])
    with pytest.raises(ValueError, match="contiguous"):
        d.speed_history(dict(idx, time=idx["time"]+1))
    with pytest.raises(ValueError, match="Incomplete"):
        d.speed_history(dict(idx, prefix=idx["prefix"][:, 1:]))


def test_latest_cutoff_and_matched_spread_cannot_see_future_heading_or_position():
    x, y, clock, a, idx = sequence()
    def forecasts(z):
        s = wind.components(a, clock, z)
        p, r = d.predictions(s["history"], d.speed_history(z))
        return s["target"], {**p, **r}
    original, base = forecasts(idx)
    a[201:, :] *= -1.
    x[201:, :] += 5.
    changed, new = forecasts(dict(wind.sample_index(x, y, clock, a), prefix=idx["prefix"]))
    assert changed[0] != original[0]
    for method in new:
        np.testing.assert_array_equal(base[method][0], new[method][0])


def test_gain_and_matching_use_physical_speed_and_prefer_recent_ties():
    v = np.repeat(np.array([0., .5, 1., 3., 5.5, 8., 11.])[:, None], 40, axis=1)
    yaw = np.ones_like(v)*10.
    yaw[:, 20:] = 99.
    v[2, 1:20] = 3.
    p, r = d.predictions(yaw, v)
    np.testing.assert_allclose(p[d.TAPER], 10*np.exp(-1.25)*np.array([0., .25, 1., 1., .5, 0., 0.]))
    np.testing.assert_allclose(r[d.MATCH].mean(1), p[d.TAPER], atol=1.e-12)
    np.testing.assert_array_equal(r[d.MATCH][1], r[d.LATEST][1])
    # Bin zero is always a perfect speed match. All other bins in this row use older yaw.
    assert np.sum(r[d.MATCH][2] > 50.) == 19
    assert np.sum(r[d.MATCH][2] < -50.) == 19
    with pytest.raises(ValueError):
        d.predictions(yaw, -v)


def case():
    trial = np.repeat(np.arange(3), 90)
    v = np.tile(np.repeat([.99, 1., 3.], 30), 3)
    t = np.tile(np.arange(200, 650, 5), 3)
    x = np.tile([40., -40.], 135)
    y = np.where(v == 1., x, -x)
    return dict(speed=v, column=trial, time=t, prefix=np.ones((3, 39))), np.tile(x[:, None], 40), y


def test_eligibility_is_shared_across_all_three_absolute_speed_bands():
    idx, history, target = case()
    result = d.animal(idx, dict(history=history, target=target))
    assert result["main"]["eligible"] and result["large"]["eligible"]
    assert not result["rapid"]["eligible"]
    assert result["main"]["bands"]["middle"]["excess"] == .5
    assert result["main"]["bands"]["upper"]["excess"] == -.5
    assert not d.compare(dict(idx, column=idx["column"] % 2), history[:, 0], target, "main")["eligible"]
    with pytest.raises(ValueError):
        d.compare(idx, history[:, 0], target, "missing")


def test_session_and_day_tests_are_distinct_and_empty_bands_do_not_pass():
    idx, history, target = case()
    checks = d.animal(idx, dict(history=history, target=target))
    flies = [dict(session=f"date-E{i}", checks=checks) for i in range(6)]
    m = study.summarize(flies+[flies[0]], "main")
    assert m["flies"] == 7 and m["windows"] == 7*len(target)
    assert m["contrasts"]["quiet"]["sign_p"] == pytest.approx(1./64.)
    assert m["day_contrasts"]["upper"]["sign_p"] == .5
    assert m["supported"] and not m["scale"]
    assert not study.summarize(flies, "rapid")["supported"]


def test_gta_control_lock_is_separate_from_the_earlier_groups():
    import json
    first = json.loads(wind.LOCK.read_text())
    meta = json.loads(d.LOCK.read_text())
    original = {u["session"] for u in first["records"].values()}
    sessions = {u["session"] for u in meta["records"].values()}
    assert sessions.isdisjoint(original)
    assert d.GROUPS == tuple(row["group"] for row in json.loads(d.MANIFEST.read_text()))
    assert meta["plan"] == wind.steering.digest(d.PLAN)
    assert meta["manifest"] == wind.steering.digest(d.MANIFEST)
    assert all("prefix" in row for row in meta["hashes"].values())
    assert sum(u["complete"] for u in meta["records"].values()) == 1812
    assert len(sessions) == 18
