"""Clock, data and transfer controls for the Brezovec ball recordings."""
import json
import zlib

import numpy as np
import pytest

from digitalfly import ball, steering, synchronized


def test_four_seconds_of_history_and_complete_future_with_finite_coordinates():
    h = np.ones(441)
    p = np.ones((441, 2))
    assert np.array_equal(ball.cutoffs(h, p), np.arange(200, 431, 5))
    p[210, 1] = np.nan
    assert np.array_equal(ball.cutoffs(h, p), np.arange(415, 431, 5))
    h[-1] = np.nan
    assert np.array_equal(ball.cutoffs(h, p), np.arange(415, 430, 5))
    with pytest.raises(ValueError, match="eligible"):
        ball.cutoffs(h[:211], p[:211])
    with pytest.raises(ValueError, match="heading"):
        ball.cutoffs(h, p[1:])


def test_ball_decoding_checks_column_order_last_partial_block_and_digest():
    x = np.arange(14, dtype=float).reshape(7, 2)
    row = dict(decoded_sha256=synchronized.fingerprint(x), block=4, columns=[[], []])
    blob = b"header"
    for i in range(2):
        for chunk in np.pad(x[:, i], (0, 1)).reshape(2, 4):
            b = zlib.compress(chunk.astype("<f8").tobytes())
            row["columns"][i].append([len(blob), len(b)])
            blob += b
    assert np.array_equal(ball.field(blob, row, 7, 2), x)
    with pytest.raises(ValueError, match="Truncated"):
        ball.field(blob[:-1], row, 7, 2)
    with pytest.raises(ValueError, match="layout"):
        ball.field(blob, row, 7, 1)
    with pytest.raises(ValueError, match="differ"):
        ball.field(blob, dict(row, columns=row["columns"][::-1]), 7, 2)
    with pytest.raises(ValueError, match="size"):
        ball.field(blob, dict(row, block=5), 7, 2)
    with pytest.raises(ValueError, match="compression"):
        ball.field(b"x"*len(blob), row, 7, 2)


def test_current_and_past_yaw_cross_the_wrap_in_both_directions():
    time = np.arange(401)/50.
    position = np.column_stack((time*.6, time*.8))
    t = np.array([200, 400])
    for sign in (-1, 1):
        h = (sign*np.deg2rad(90*time)+.001*sign) % (2*np.pi)
        pred = ball.prepare(h, position, t)
        for k in ("recent", "older", "long"):
            assert pred[k].shape == (2, 20)
            np.testing.assert_allclose(pred[k], sign*90.)
        np.testing.assert_allclose(pred[ball.TAPER], sign*90*np.exp(-1.25))
        np.testing.assert_allclose(pred["gain"], 1.)
        one = ball.prepare(h[:201], position[:201], t[:1])
        for k, v in one.items():
            assert np.array_equal(v, pred[k][:1])
    with pytest.raises(ValueError, match="past"):
        ball.prepare(h, position, np.array([199]))


def test_speed_rule_has_fixed_units_and_motion_gates():
    time = np.arange(221)/50.
    t = np.array([200])
    h = time*.2
    for speed, gain, scale in ((0., .3, 0.), (.5, .65, .25), (2., 1.3, 1.), (6., 1.3, .4), (8., 1.3, 0.)):
        p = np.column_stack((time*speed, time*0))
        data = dict(AnimalHeading=h[:, None], Position=p/4.5)
        a = ball.prepare(*ball.channels(data), t)
        np.testing.assert_allclose(a["speed"], speed)
        np.testing.assert_allclose(a["gain"], gain)
        np.testing.assert_allclose(a[ball.TAPER], scale*a[ball.DECAY], atol=1e-13)


def test_manifest_and_frozen_forecast_lock(tmp_path):
    data = json.loads(ball.MANIFEST.read_text())
    assert tuple(row["subject"] for row in data) == ball.FLIES
    lock = json.loads(ball.LOCK.read_text())
    assert steering.digest(ball.MANIFEST) == lock["manifest"]
    assert steering.digest(ball.PLAN) == lock["plan"]
    for row in data:
        item = lock["records"][row["subject"]]
        assert row["sha256"] == item["input_sha256"]
        assert row["offset"]+row["bytes"] <= row["archive_bytes"]
        assert row["rate_hz"] == 50 and row["date"] == item["date"]
        assert set(row["fields"]) == set(ball.COLUMNS)
        with pytest.raises(ValueError, match="Missing"):
            ball.read(tmp_path, row)
    with pytest.raises(ValueError, match="clock"):
        ball.read(tmp_path, dict(data[0], rate_hz=51))


def test_history_offsets_and_exact_horizon_are_separate(monkeypatch, tmp_path):
    records = json.loads(ball.MANIFEST.read_text())
    h = np.zeros(215)
    h[[3, 5, 98, 100, 195, 198, 200, 205, 210]] = np.arange(1, 10)*.01
    channels = dict(AnimalHeading=h[:, None], Position=np.zeros((len(h), 2)))
    t = ball.cutoffs(h, channels["Position"])
    assert t.tolist() == [200]
    s = ball.prepare(*ball.channels(channels), t)
    assert s["recent"][0, 0] == pytest.approx(np.degrees(.01)*25)
    assert s["long"][0, 0] == pytest.approx(np.degrees(.02)*10)
    np.testing.assert_allclose(s["older"][0, [0, -1]], np.degrees(.01)*25)
    lock = json.loads(ball.LOCK.read_text())
    lock["records"][records[0]["subject"]]["hashes"] = ball.marks(s)
    monkeypatch.setattr(ball, "read", lambda *a: channels)
    monkeypatch.setattr(ball, "forecasts", lambda _: lock)
    path = tmp_path/"lock.json"
    path.write_text(json.dumps(lock))
    monkeypatch.setattr(ball, "LOCK", path)
    _, _, y = next(ball.verified(None))
    assert y[0] == pytest.approx(np.degrees(.01)*10)
    channels["AnimalHeading"][200, 0] += .003
    with pytest.raises(ValueError, match="changed during replay"):
        next(ball.verified(None))


def test_joint_changes_include_ties_date_means_and_agent_labels():
    from digitalfly import ball_study as study, mcp
    n = 10
    s = dict(speed=np.zeros(n), gain=np.full(n, .3))
    for key in ball.POINTS:
        s[key] = np.zeros(n)
    for key in ("recent", "long", "older"):
        s[key] = np.full((n, 20), 50.)
    stream = [(dict(subject=k, date=str(i % 2)), s, np.zeros(n)) for i, k in enumerate(ball.FLIES)]
    r = study.score(stream)
    assert not r["supported"] and r["changes"]["wins"] == 0
    assert r["changes"]["brier"]["change"] == -1.
    assert r["changes"]["crps"]["change"] == pytest.approx(-17.5)
    assert r["changes"]["coverage_error"]["non_ties"] == 0
    assert r["changes"]["coverage_error"]["sign_p_holm"] == 1.
    assert r["bands"]["quiet"]["flies"] == 9 and r["bands"]["upper"]["averages"] == {}
    assert r["daily_changes"]["brier"]["n"] == 2
    assert r["changes"]["brier"]["sign_p_holm"] == pytest.approx(3/512)
    assert r["changes"]["brier"]["leave_one_out"] == [-1., -1.]
    assert len(r["rows"]) == 81 and r["windows"] == 90
    brief = mcp._motor_summary(r, "study.json")
    assert brief["supported"] is False
    assert brief["outcomes"]["Speed width Brier (absolute yaw ≥30°/s)"] == 0.
    assert brief["outcomes"]["Dates lower on all three contrasts"] == 0
    assert "criterion failed" in study.markdown(dict(r, source="test", assumptions="test"))
    with pytest.raises(ValueError, match="Repeated"):
        study.score(stream+stream[:1])
    with pytest.raises(ValueError, match="multiple dates"):
        study.score(stream[1:])
    with pytest.raises(ValueError, match="history"):
        study.one_fly(dict(s, older=s["older"][:1]), np.zeros(n))
