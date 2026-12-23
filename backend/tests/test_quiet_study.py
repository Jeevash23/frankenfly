import json

import numpy as np
import pytest

from digitalfly import quiet_data as data, quiet_study as study, turn_range


def test_input_regions_and_clock_are_checked_together(tmp_path):
    path = tmp_path/"demo.csv"
    lines = ["Date,Fly,Trial,ROI,Frame_times,dFF,dFF_processing"]
    for roi in [2, 8]:
        lines += [f"2018,1,4,{roi},{j/30},{roi},raw" for j in range(100)]
    path.write_text("\n".join(lines))
    signal, check = data.population(path, "R")["R-2018-1-4"]
    assert check["regions"] == 2 and check["frames"] == 100
    np.testing.assert_allclose(signal, .5*(np.log(1.02)+np.log(1.08)))
    for last in ("2018,1,4,8,3.31,8,raw", "2018,1,4,8,3.3,8,normalized", "2018,1,4,8,3.3,nan,raw"):
        path.write_text("\n".join(lines[:-1]+[last]))
        with pytest.raises(ValueError):
            data.population(path, "R")


def test_guard_and_delay_have_separate_availability_boundaries():
    t = np.arange(60, 101)
    signal = np.sin(np.arange(110)/30.)
    a = data.chen(signal, signal, signal, t, 3)
    np.testing.assert_equal(a["valid"], t >= 68)
    expected = np.mean(signal[92:98])-np.mean(signal[62:92])
    assert np.isclose(a["gain"][-1], np.exp(expected))
    altered = signal.copy()
    altered[98:] += 10.
    b = data.chen(signal, signal, altered, t, 3)
    np.testing.assert_equal(b["gain"], a["gain"])
    altered[97] += 1.
    b = data.chen(signal, signal, altered, t, 3)
    assert a["gain"][-1] != b["gain"][-1]
    np.testing.assert_equal(a["old"], b["old"])
    np.testing.assert_allclose(a["old"][a["valid"]], np.exp(data.change(signal, t[8:]-30, 3)))


def test_score_on_the_same_windows_matches_the_standalone_distribution():
    rng = np.random.default_rng(341)
    history = rng.normal(size=(120, 20))*30.
    y = rng.normal(size=120)*45.
    c = rng.normal(size=120)*12.
    gain = 1.+rng.uniform(-.1, .1, len(y))
    old = np.roll(gain, 5)
    a = data.series(c, history, gain, old, np.arange(len(y)) >= 8)
    raw = study.score_trial(a, y)
    scored = study.combine([raw], pool=True)
    assert scored["common"]["windows"] == len(y)-8
    assert scored["all"]["windows"] == len(y)
    assert scored["moving"]["scores"][study.BASE] == scored["moving"]["scores"][study.GATE]
    assert scored["quiet"]["scores"][study.ALWAYS] == scored["quiet"]["scores"][study.GATE]
    gated = np.where(abs(history[:, 0]) < 10., gain, 1.)
    manual = turn_range.measures(c[:, None]+turn_range.offsets(history)*(gated*a["motion"])[:, None], y)
    for key in study.METRICS[:4]:
        assert scored["all"]["scores"][study.GATE][key] == pytest.approx(manual[key])
    levels = study.results({"A": scored, "B": scored})
    assert levels["interaction"]["sign_p_holm"] >= levels["interaction"]["sign_p"]
    assert levels["averages"]["quiet"]["windows"] == 2*scored["quiet"]["windows"]
    assert json.dumps(levels, allow_nan=False)


def test_pooling_chen_and_averaging_sessions_are_different_operations():
    def part(n, size):
        return {k: dict(windows=n, scores={"r": np.ones(6)*n*size}) for k in study.LEVELS}
    four, nine = part(4, 1.), part(9, 14.)
    assert study.combine([four, nine], pool=True)["all"]["scores"]["r"]["crps"] == 10.
    assert study.combine([four, nine], pool=False)["all"]["scores"]["r"]["crps"] == 7.5
    with pytest.raises(ValueError, match="empty condition"):
        study.combine([four, part(0, 2.)], pool=False)


def test_changed_input_fails_before_replaying(monkeypatch, tmp_path):
    bad = tmp_path/"check.json"
    bad.write_text('{"records": {}}')
    monkeypatch.setattr(data, "LOCK", bad)
    monkeypatch.setattr(data, "datasets", lambda _: pytest.fail("unlocked replay"))
    with pytest.raises(ValueError, match="Changed"):
        study.replay(tmp_path)
