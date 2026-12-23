import json

import numpy as np
import pytest

from digitalfly import social_data as data, social_pose as pose


def simulated(n=2000):
    t = np.arange(n)
    angles = np.column_stack([t*.02, t*-.01])
    axis = np.stack([np.cos(angles), np.sin(angles)], axis=0)
    base = np.zeros_like(axis)
    base[0] = t[:, None]/150.
    front = base+axis
    return dict(thorax=np.stack([front+.03, front-.03, base]), antenna=base[None]+axis[None]*2.,
                tips=np.repeat(base[None], 6, axis=0), frames=t, ids=np.tile([2, 4], (n, 1)))


@pytest.mark.banc
def test_slots_are_separate_and_resets_do_not_span_tracking_gaps():
    v = simulated()
    v["ids"][900:, 0] = 8
    v["tips"][3, :, 1100, 1] = np.nan
    v["frames"][1750:] += 3
    signals = data.prepare(v, pose.kernels())
    assert np.unique(signals["column"]).tolist() == list(range(4))
    starts = np.r_[True, np.diff(signals["column"]) != 0]
    assert signals["index"][starts].tolist() == [602, 1502, 602, 1703]
    assert signals["identity"][starts].tolist() == [2, 8, 4, 4]
    assert len(signals["history"]) == len(signals["time"])+39*4
    y, head = data.target(v, signals)
    np.testing.assert_allclose(y, np.degrees(np.where(signals["slot"] == 0, 3., -1.5)))
    np.testing.assert_allclose(head, y)
    np.testing.assert_allclose(signals["recent"], y)
    assert np.all(signals["speed"] >= 0.)
    with pytest.raises(ValueError):
        data.target(v, dict(signals, index=signals["index"]+len(y)*1000))


@pytest.mark.banc
def test_frame_jump_and_inactive_id_are_never_joined():
    frames = np.arange(1300)
    valid = np.ones(1300, dtype=bool)
    ids = np.zeros(1300, dtype=int)
    frames[650:] += 1
    assert list(data.segments(ids, frames, valid)) == [slice(0, 650), slice(650, 1300)]
    ids[200] = -1
    assert list(data.segments(ids, frames, valid)) == [slice(650, 1300)]
    with pytest.raises(ValueError):
        list(data.segments(ids, frames[:-1], valid))
    v = simulated()
    v["ids"][:] = -1
    with pytest.raises(ValueError, match="no complete"):
        data.prepare(v, pose.kernels())


def test_lock_verification_precedes_response_reading(tmp_path, monkeypatch):
    lock = tmp_path/"lock.json"
    monkeypatch.setattr(data, "LOCK", lock)
    monkeypatch.setattr(data, "check_inputs", lambda folder: {"plan": "abc"})
    monkeypatch.setattr(data, "forecasts", lambda folder: iter([("v", {"hashes": "original"}, {}, {})]))
    calls = []
    monkeypatch.setattr(data, "target", lambda *args: calls.append(1))
    locked = data.freeze(tmp_path)
    assert not calls
    lock.write_text(json.dumps(locked))
    assert len(list(data.verified(tmp_path))) == 1 and len(calls) == 1
    locked["records"]["v"]["hashes"] = "changed"
    lock.write_text(json.dumps(locked))
    with pytest.raises(ValueError, match="forecast"):
        list(data.verified(tmp_path))
    locked["plan"] = "changed"
    lock.write_text(json.dumps(locked))
    with pytest.raises(ValueError, match="protocol"):
        list(data.verified(tmp_path))
    assert len(calls) == 1


def test_unexpected_duplicated_video_or_nonincreasing_frame_fails():
    source = simulated(10)
    source["expdirs"] = ["rig_20200101T010203"]
    source["videoidx"] = np.zeros(10)
    assert next(data.videos(source))[:2] == ("rig_20200101T010203", "20200101")
    source["frames"][-1] = 2
    with pytest.raises(ValueError):
        list(data.videos(source))
    with pytest.raises(ValueError):
        data.audit({"bad": np.array([np.inf])})
