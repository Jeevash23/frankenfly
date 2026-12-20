import numpy as np
import pytest

from digitalfly import overground as run, travel, travel_replay as tr


def test_travel_gate_saturates_identically_for_both_routes():
    v = np.array([-4., 0., 5., 10., 20.])
    np.testing.assert_allclose(travel.fraction(v), [1, 1, .5, 0, 0])
    gated = travel.gate(v+1, v+1, v, v)
    np.testing.assert_array_equal(gated[travel.GATED], gated[travel.STEADY])
    with pytest.raises(ValueError):
        travel.gate(v, v, v, v[:-1])


def test_translation_compensates_for_rotation():
    q = np.zeros((30, 6, 3))
    q[:, :, 2] = -1.
    q[:, :, 1] = .4
    q[:, :, 0] = -np.arange(len(q))[:, None]*.05
    rotation = np.full(len(q), np.degrees(2.))
    speed = travel.forward(q, np.zeros(q.shape[:2]), rotation, 100)
    np.testing.assert_allclose(speed[10:], 5.-.4*2.)
    with pytest.raises(ValueError):
        travel.forward(q, np.zeros(q.shape[:2]), rotation[:-1], 100)


def test_upright_screen_uses_no_later_frame():
    pts = np.zeros((300, 50, 3))
    pts[:, 3, 0] = .15
    pts[:, 1, 1] = .05
    pts[:, 2, 1] = -.05
    pts[:, tr.LIMBS[:, 3], 2] = -.1
    pts[88, tr.LIMBS[:, 3], 2] = 0.
    keep, strict = tr.upright(pts, np.array([87, 88, 175, 176]))
    assert list(keep) == [True, False, False, True] and not strict


def test_speed_strata_require_multibout_coverage():
    v = np.arange(300.)
    m = np.sin(v)
    y = m*np.where(v < 150, 1, -1)
    assert not travel.strata(v, v*0, m, y, m, m)["eligible"]
    entry = travel.strata(v, v%5, m, y, m, m)
    result = travel.summarize({"one": entry})
    assert result["effects"]["persistence"]["fast_minus_slow"]["mean"] == pytest.approx(-2.)
    assert result["eligible"] == 1


def test_trimmed_raw_clock_still_gives_exact_smoothed_endpoints():
    n = 402
    t = np.arange(n)/800
    points = np.zeros((n, 4, 2))
    angle = t*t
    points[:, 3] = np.stack((np.cos(angle), np.sin(angle)), axis=1)
    points[:, 2, 1] = -1.
    stamp = np.arange(93, n-160, 8)
    y = run.responses(points, stamp)
    def average(end):
        return np.angle(np.mean(np.exp(1j*angle[end-7:end+1])))
    expected = np.degrees([average(j+160)-average(j+80) for j in stamp])*10
    np.testing.assert_allclose(y["smoothed"], expected, atol=1e-9)


def test_pair_scores_count_pairs_and_exclude_the_single_stair_case():
    import json
    from digitalfly import travel_study as study
    meta = json.loads(tr.LOCK.read_text())
    series, outcomes = {}, {}
    for key in meta["sizes"]:
        n = meta["sizes"][key]
        t = np.arange(n)
        speed = t/n*20.
        g = travel.fraction(speed)
        clock = np.zeros((n, 6), dtype=int)
        clock[:, tr.BOUT] = t%11
        clock[:, tr.SEX] = t%2
        clock[:, tr.BOTH] = 1
        x = {k: g for k in study.METHODS}
        x[tr.ZERO] = np.zeros_like(t)
        x[travel.STEADY] = 2*g
        x.update({travel.CLOCK: clock, travel.TRANSLATION: speed, run.CURRENT: t})
        series[key] = x
        target = g if key != "Stairs" else t*50
        outcomes[key] = dict(primary=target, wing=target, smoothed=target, late=target, early=target,
                             speed=speed, current=t, quiet=t < 1, complete=t%2 == 1)
    result = study.score(series, outcomes, meta)
    assert result["subjects"] == 13
    assert result["averages"][travel.GATED]["mae"] == 0.
    assert result["stairs"]["primary"]["subjects"] == 1
    assert result["stairs"]["primary"]["averages"][travel.GATED]["mae"] > 0.
    assert result["sensitivity"]["strict"]["subjects"] == 0
    assert result["sensitivity"]["active"]["samples"] < sum(meta["sizes"].values())
    assert "single stair fly" in study.markdown(result)


def test_trial_lock_rejects_change_before_reading(tmp_path):
    import json
    with pytest.raises(ValueError, match="Refusing"):
        tr.targets(tmp_path, {}, json.loads(tr.LOCK.read_text()))
