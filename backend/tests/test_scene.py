"""Clock, geometry, pairing and uncertainty checks for the unseen arena split."""
import json
import runpy
from pathlib import Path

import numpy as np
import pytest

from digitalfly import consistency, scene as model, scene_study as study, social_data, social_pose as pose, studies


def test_circular_boundary_has_rotational_and_reflection_symmetry_and_bounded_speed():
    p = np.array([[24., 0.], [22., 1.], [16., 1.], [0., 0.], [24., 0.]])
    direction = np.array([[.8, .6], [1., -1.], [1., 0.], [1., 0.], [-1., 1.]])
    v = np.array([[0., 10.], [40., -3.], [1., -4.], [100., 100.], [3., 3.]])

    def wall(matrix):
        return model.boundary(model.location(p@matrix, direction@matrix, v@matrix))
    x = wall(np.eye(2))
    np.testing.assert_allclose(x, wall(np.array([[0., 1.], [-1., 0.]])))
    np.testing.assert_allclose(-x, wall(np.diag([-1., 1.])))
    assert x[0] == pytest.approx(30.+.5*np.degrees(10./24.)) and x[1] < 0.
    np.testing.assert_array_equal(x[2:], 0.)
    assert np.max(abs(wall(np.eye(2)*1000))) <= 60.
    np.testing.assert_array_equal(model.boundary(model.location(p, direction, v*0.)), 0.)
    for args in [(p, direction*0., v), (p[:-1], direction, v), (p, direction, v*np.nan)]:
        with pytest.raises(ValueError):
            model.location(*args)


@pytest.mark.banc
def test_shared_wall_forecast_preserves_leg_clocks_and_uses_no_future_landmark():
    t = np.arange(950)/150.
    p = np.column_stack((23.+.6*np.cos(t), 4.*np.sin(2.*t)))
    axis = np.column_stack((1.+.04*np.cos(7.*t), .75+.1*np.sin(7.*t)))
    feet = p[:, None, :]+np.random.default_rng(12).normal(size=(len(t), 6, 2))
    signals = (p, axis, 2.*axis, feet)
    bank = pose.kernels()
    new = model.prepare(*signals, bank)
    old = consistency.prepare(*signals, bank)
    for k in ("speed", "time", "history", pose.TAPER, consistency.STATIC, consistency.DYNAMIC):
        np.testing.assert_array_equal(new[k], old[k])
    wall = new[model.WALL]
    assert np.any(wall != 0.)
    for full, base in [(model.STATIC, consistency.STATIC), (model.DYNAMIC, consistency.DYNAMIC)]:
        np.testing.assert_allclose(new[full]-old[base], wall)
    d, s = new[consistency.DYNAMIC], new[consistency.STATIC]
    np.testing.assert_allclose(new[model.SIZE], wall+np.sign(s)*abs(d))
    np.testing.assert_allclose(new[model.SIGN], wall+np.sign(d)*abs(s))
    np.testing.assert_allclose(new[model.REDUCED], wall+.8*s)
    n = 5
    for item in signals:
        item[new["time"][n-1]+1:] += 127.
    later = model.prepare(*signals, bank)
    for k in new:
        stop = n+39 if k == "history" else n
        np.testing.assert_array_equal(new[k][:stop], later[k][:stop])
    assert not np.array_equal(new["radius"][n:], later["radius"][n:])


def test_missing_and_repeated_ledger_entries_are_rejected_before_use(monkeypatch, tmp_path):
    path = tmp_path/"scene.json"
    path.write_text(json.dumps(dict(plan="abc", records={"one": {}})))
    monkeypatch.setattr(model, "LOCK", path)
    monkeypatch.setattr(model, "inputs", lambda _: {"plan": "abc"})
    monkeypatch.setattr(model, "forecasts", lambda _: iter([("one", {"bad": 1}, {}, None)]))
    monkeypatch.setattr(social_data, "target", lambda *_: pytest.fail("response constructed before forecast check"))
    with pytest.raises(ValueError, match="arena prediction"):
        next(model.verified(tmp_path))
    monkeypatch.setattr(model, "forecasts", lambda _: iter([]))
    with pytest.raises(ValueError, match="Incomplete"):
        list(model.verified(tmp_path))
    monkeypatch.setattr(model, "inputs", lambda _: {"plan": "xyz"})
    with pytest.raises(ValueError, match="protocol"):
        list(model.verified(tmp_path))


def example(day, k):
    y = np.array([2., 5., 8., 25., 30., 80.])*k
    n = len(y)
    data = {label: y*.4 for label in model.POINTS}
    data.update({model.DYNAMIC: .7*y, model.STATIC: .5*y, model.WALL: np.where(y >= 25., y*.2, 0.),
                 pose.ZERO: y*0., consistency.DYNAMIC: .3*y, consistency.STATIC: .25*y})
    v = np.array([0., .5, 1., 2., 3., 15.])
    data.update(column=np.zeros(n, int), history=np.full(39+n, 20.), speed=v, gain=(.3+.7*v).clip(.3, 1.3))
    meta = dict(day=day, split="usertrain", windows=n, frames=n+600, tracks=1)
    return day+"-"+str(k), meta, data, (y, -y)


def test_joint_result_is_separate_from_scale_and_equal_date_aggregation(monkeypatch):
    stream = [example("a", 1.), example("a", 2.), example("b", 6.)]
    monkeypatch.setattr(model, "SPLITS", {"usertrain": (3, 1)})
    r = study.score(iter(stream))
    assert r["joint"] == 3 and r["daily"]["joint"] == 2 and r["lower_all"] and not r["scale_passed"]
    assert not r["alternate_lower"] and r["leg_joint"] == 3
    assert r["pairs"][pose.ZERO]["mae"]["sign_p_holm"] == .5
    assert r["daily"]["point"][model.DYNAMIC]["mae"] > r["averages"][model.DYNAMIC]["mae"]
    assert sum(v["windows"] for v in r["strata"].values()) == r["windows"]
    for row in (r, r["daily"]):
        for metric in ("rmse", "mae"):
            effects = row["attribution"][metric]
            actual = effects["direction"]["change"]+effects["size"]["change"]
            assert actual == pytest.approx(row["pairs"][model.STATIC][metric]["change"])
    assert r["strata"]["inactive"]["windows"] > 0
    assert [r["bands"][b]["windows"] for b in ("quiet", "middle", "upper")] == [6, 6, 6]
    assert r["bands"]["upper"]["averages"][study.SCALED]["width80"] == pytest.approx(52.)
    assert r["bands"]["quiet"]["averages"][study.SCALED]["width80"] == pytest.approx(19.)
    assert studies.motor_outcomes(r)["Dates lower on all four comparisons"] == 2
    text = study.markdown(dict(r, source="Source", assumptions="Assumptions"))
    assert model.STATIC in text and "3/3" in text
    cli = runpy.run_path(str(Path(__file__).resolve().parents[2]/"scripts/toolkit.py"))
    counts = cli["motor_counts"](r)["counts_by_group"]["usertrain"]
    assert counts == dict(unit="video", videos=3, tracks=3, windows=18, dates=2)
    with pytest.raises(ValueError, match="Incomplete"):
        study.score(iter(stream[:2]))
    with pytest.raises(ValueError, match="repeated"):
        study.score(iter([stream[0], stream[0]]))


def test_unrepresented_bands_do_not_imply_zero_error(monkeypatch):
    items = [example("a", 1.), example("b", 4.)]
    monkeypatch.setattr(model, "SPLITS", {"usertrain": (2, 1)})
    for _, _, s, _ in items:
        s["speed"][:] = 0.
        s["gain"][:] = .3
    result = study.score(iter(items))
    assert result["bands"]["upper"] == dict(windows=0, videos=0, averages={})
    samples = result["bands"]["quiet"]["averages"][study.SCALED]
    assert result["coverage_error"][study.SCALED] == pytest.approx(abs(samples["coverage80"]-.8))
    assert "—" in study.markdown(dict(result, source="source", assumptions="scope"))
    samples = items[0][2]
    samples["gain"][0] = -1.
    with pytest.raises(ValueError, match="positive"):
        study.score(iter(items))
