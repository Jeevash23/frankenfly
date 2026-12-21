"""A synthetic staircase and a MAT archive with sentinel cells. No animal data required."""
import hashlib

import numpy as np
import pytest
from scipy.io import savemat

from digitalfly import passive_archive as archive, passive_steps as steps


def test_mat_selection_converts_only_permitted_cells(tmp_path, monkeypatch):
    path = tmp_path / archive.CACHE
    path.parent.mkdir(parents=True)
    variables = {}
    for field in archive.FIELDS:
        data = np.empty((1, 15), dtype=object)
        for index in range(15):
            data[0, index] = np.arange(8, dtype=float)[None, :] + index + 1.
        variables[field] = data
    savemat(path, variables, do_compression=True)
    rows = {}
    for key, fly, cls, dims, kind, payload in archive._cells(path):
        rows.setdefault(str(fly), {"fps": 50., "sr": 20000})[key] = {
            "shape": list(dims), "clas": cls, "type": kind,
            "sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload)}
    monkeypatch.setattr(archive, "catalog", lambda root: rows)
    original = np.frombuffer
    calls = []

    def convert(*args, **kwargs):
        arr = original(*args, **kwargs)
        calls.append(int(arr[0]))
        return arr

    monkeypatch.setattr(archive.np, "frombuffer", convert)
    assert tuple(row.fly for row in archive.development(tmp_path)) == archive.EARLY
    assert calls == list(archive.EARLY) * 3
    calls.clear()
    assert tuple(row.fly for row in archive._reserved(tmp_path)) == archive.RESERVED
    assert calls == list(archive.RESERVED) * 3
    rows["1"]["VoltageData"]["sha256"] = "invalid"
    with pytest.raises(ValueError, match="payload"):
        list(archive.development(tmp_path))


def test_bad_clock_and_invalid_mat_do_not_fall_back_to_a_generic_loader(tmp_path):
    bad = tmp_path / "test.mat"
    bad.write_bytes(b"not a MAT file")
    with pytest.raises(ValueError, match="MAT file"):
        list(archive._cells(bad))
    with pytest.raises(ValueError, match="element"):
        archive._item(memoryview(b""), 0)
    with pytest.raises(steps.Unusable, match="clock"):
        steps.clocks(archive.Recording(1, 50, 1000, np.ones(50), np.zeros(50), np.zeros(1000)))


def staircase():
    period, fps, rate = 205, 50, 1000
    t = np.arange(period * fps) / fps
    m = np.arange(period * rate) / rate
    rng = np.random.default_rng(44)
    a = 157. + .01 * rng.normal(size=len(t))
    y = -36. + .15 * rng.normal(size=len(m))
    for direction, start in zip((-1., 1., -1., 1.), (20., 58.65, 112.25, 150.90)):
        for i in range(11):
            onset = start + 3.06 * i
            a[t >= onset] += direction * 11
            y[m >= onset] += direction * .35
    return archive.Recording(1, fps, rate, t, a, y)


def test_alignment_by_kinematics_alone():
    rec = staircase()
    first = steps.pairs(rec)
    assert [r["step"] for r in first["rows"]] == list(range(22))
    assert first["timing"]["angle"]["native"]["change"] < -.4
    assert first["timing"]["angle"]["box"]["change"] > -.1
    target = first["rows"][0]["second"]
    assert target["main"]["middle"] - target["main"]["before"] == pytest.approx(-.35, abs=.04)
    rec.potential[:] = np.random.default_rng(7).normal(size=len(rec.potential))
    other = steps.pairs(rec)
    assert [r["second"]["time"] for r in first["rows"]] == [r["second"]["time"] for r in other["rows"]]
    rec.angle[:] = 45
    with pytest.raises(steps.Unusable, match="peaks"):
        steps.pairs(rec)


def test_gaps_do_not_count_as_events():
    rec = staircase()
    x = rec.clock.copy()
    x[x >= 118] += 3.
    assert not np.isfinite(steps.events(x, rec.angle, rec.fps)).all()
    with pytest.raises(steps.Unusable):
        steps.pairs(archive.Recording(1, 50, 1000, rec.clock[:-70], rec.angle, rec.potential))
