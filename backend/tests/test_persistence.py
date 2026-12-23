import numpy as np
import pytest

from digitalfly import persistence as wind, persistence_study as study


def fixture(n=501, trials=3):
    t = np.arange(n, dtype=float)[:, None]/50
    x = t*np.arange(1, trials+1)[None, :]*3.
    y = np.zeros_like(x)
    clock = np.broadcast_to(t, x.shape)
    heading = (179.+t*np.arange(1, trials+1)[None, :]*90.+180.) % 360.-180.
    return x, y, clock, heading


def test_trial_order_50_hz_frames_branch_cut_and_endpoint():
    x, y, clock, heading = fixture()
    indices = wind.sample_index(x, y, np.vstack([clock, clock[-1]+.02]), heading)
    data = wind.components(heading, clock, indices)
    assert indices["time"][0] == 200 and indices["time"][-1] == 490
    assert data["clean"].all() and data["history"].shape == (177, 40)
    for i in range(3):
        j = indices["column"] == i
        np.testing.assert_allclose(indices["speed"][j], (i+1)*3.)
        np.testing.assert_allclose(data["timed_speed"][j], (i+1)*3.)
        for v in ("history", "target", "timed_previous", "timed_target", "smooth_previous", "smooth_target"):
            np.testing.assert_allclose(data[v][j], (i+1)*90., rtol=1e-9)


def test_turn_history_and_speed_are_independent_of_values_after_cutoff():
    x, y, clock, a = fixture(222, 1)
    first = wind.sample_index(x, y, clock, a)
    old = wind.components(a, clock, first)
    a[206:, 0] += 125.
    x[201:, 0] += 50.
    second = wind.sample_index(x, y, clock, a)
    changed = wind.components(a, clock, second)
    np.testing.assert_array_equal(old["history"][0], changed["history"][0])
    assert old["target"][0] != changed["target"][0]
    assert first["speed"][0] == second["speed"][0] and not changed["clean"][0]
    with pytest.raises(ValueError, match="Incomplete"):
        wind.components(a, clock, dict(first, time=first["time"]-1))


def test_missing_and_nonmonotone_clocks_are_not_bridged():
    x, y, clock, a = fixture()
    a[40, 1] = np.nan
    row = wind.sample_index(x, y, clock, a)
    assert set(row["column"]) == {0, 2}
    bad = clock.copy()
    bad[200] = bad[190]
    with pytest.raises(ValueError, match="clock"):
        wind.sample_index(x, y, bad, a)
    with pytest.raises(ValueError):
        wind.sample_index(x, y, clock[1:], a)
    with pytest.raises(ValueError):
        wind.sample_index(x, y, clock, np.full_like(a, np.nan))


def test_split_requires_three_trials_and_nonconstant_both_tails():
    speed = np.tile([1., 4., 9.], 60)
    x = np.repeat(np.arange(60.), 3)
    y = np.where(speed == 9., -x, x)
    trials = np.repeat(np.arange(6), 30)
    parts = study.split(speed, trials, x, y, 1.)
    assert parts["eligible"] and parts["difference"] == pytest.approx(-2.)
    assert not study.split(speed, trials*0, x, y, 1.)["eligible"]
    assert not study.split(speed, trials, x, y*0, 1.)["eligible"]
    assert not study.split(speed, trials, x, y, 10.)["eligible"]
    with pytest.raises(ValueError):
        study.split(speed, trials[1:], x, y, 1.)


def test_cluster_means_give_same_weight_to_sessions_of_different_sizes():
    def sample(session, fast):
        d = dict(speed=5., magnitude=3., r=0.)
        entry = dict(eligible=True, difference=fast, slow=d, fast=dict(d, r=fast), windows=100)
        return dict(session=session, checks={"fast": entry})
    records = {"a": sample("a", 1.), **{str(i): sample("b", -1.) for i in range(3)}}
    result = study.summarize(records, "fast")
    assert result["fly_mean"] == -.5
    assert result["contrast"]["mean"] == 0.
    assert result["averages"]["fast"]["r"] == 0.
    assert result["omitted"] == {"a": -1., "b": 1.}
    assert result["windows"] == 400 and not result["supported"]
    assert study.summarize({}, "main")["contrast"]["n"] == 0


def test_forecasts_are_anchored_to_the_latest_measured_movement():
    history = np.zeros((10, 40))
    history[:, 0] = 30.
    speed = np.array([0., 5.]+[10.]*8)
    result = study.forecasts(history, np.ones(10), speed)
    assert result["gain_zero"] == .8
    assert result["point"][study.LIMIT]["magnitude"] == pytest.approx(.15*30.*np.exp(-1.25))
    assert result["ranges"][study.OLD]["crps"] == pytest.approx(result["point"][study.CENTER]["mae"])
    with pytest.raises(ValueError):
        study.forecasts(history[:, :39], np.ones(10), speed)


def test_unchanged_heading_does_not_create_artificial_evidence():
    x, y, clock, a = fixture()
    a.fill(1.)
    idx = wind.sample_index(x, y, clock, a)
    result = study.animal(idx, wind.components(a, clock, idx))
    assert set(result) == set(study.CHECKS)
    assert all(not v["eligible"] for v in result.values())


def test_lock_and_sources_and_the_clock_are_checked_before_scoring(monkeypatch, tmp_path):
    import json
    meta = json.loads(wind.LOCK.read_text())
    assert wind.steering.digest(wind.PLAN) == meta["plan"]
    assert wind.steering.digest(wind.MANIFEST) == meta["manifest"]
    assert {r["group"]: r["sha256"] for r in json.loads(wind.MANIFEST.read_text())} == meta["inputs"]
    assert meta["records"].keys() == meta["hashes"].keys()
    assert sum(r["trials"] for r in meta["records"].values()) == 2011
    monkeypatch.setattr(wind, "files", lambda path: pytest.fail("opened sources before verifying clocks"))
    with pytest.raises(ValueError, match="Refusing"):
        list(wind.verified(tmp_path, {}, meta))
    example = {"fly": dict(time=np.array([11]), column=np.array([0]), speed=np.array([1.]))}
    test = dict(meta, hashes=wind.phase.hashes(example), records={"fly": {"windows": 1}})
    local = tmp_path/"lock.json"
    local.write_text(json.dumps(test))
    monkeypatch.setattr(wind, "LOCK", local)
    example["fly"]["speed"] += .1
    with pytest.raises(ValueError, match="Refusing"):
        list(wind.verified(tmp_path, example, test))
