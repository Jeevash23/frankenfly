"""Clock-alignment and negative cases, without downloading any recording."""
import json
import pickle

import numpy as np
import pytest

from digitalfly import native_data as data


def test_reconstruction_detects_small_clock_and_value_mismatches():
    camera = np.arange(data.N)*.009994
    times = np.arange(8800)*.06155
    first = np.sin(times)
    trace = np.interp(camera, times, first)
    assert data.validate_clock(camera, times, trace, first) == 0.
    with pytest.raises(ValueError, match="disagree"):
        data.validate_clock(np.arange(data.N)/100., times, trace, first)
    trace[15] += .000005
    with pytest.raises(ValueError, match="disagree"):
        data.validate_clock(camera, times, trace, first)
    times[6] = times[5]
    with pytest.raises(ValueError, match="timing"):
        data.validate_clock(camera, times, trace, first)


def test_signed_accumulation_uses_real_time_and_never_wraps():
    t = np.arange(500, 52000, 10)
    a = np.arange(data.N)
    hz = 100.059
    camera = a/hz
    # These are unwrapped increments. The cumulative angle exceeds a full circle.
    datafile = np.column_stack([a, np.full(len(a), -np.radians(160.)/hz)])
    y = data.measured(datafile, camera, t)
    np.testing.assert_allclose(y["future"], 160.)
    np.testing.assert_allclose(y["recent"], 160.)
    np.testing.assert_allclose(y["frames"], 16000./hz)
    with pytest.raises(ValueError):
        data.measured(datafile, camera, np.array([5]))
    with pytest.raises(ValueError):
        data.measured(datafile, camera, t[::-1])
    datafile[303, 0] += 1
    with pytest.raises(ValueError, match="FicTrac"):
        data.measured(datafile, camera, t)


def test_data_layout_rejects_an_unrelated_pickle_without_loading_it(tmp_path):
    f = tmp_path/"input.pkl"
    f.write_bytes(pickle.dumps(dict(roi=np.arange(800))))
    with pytest.raises(ValueError, match="layout"):
        data.warped(f, 1)


def test_wrong_manifest_and_modified_bytes_fail(tmp_path, monkeypatch):
    manifest = tmp_path/"entries"
    monkeypatch.setattr(data, "MANIFEST", manifest)
    monkeypatch.setattr(data, "FLIES", ("Fly1",))
    monkeypatch.setattr(data, "SESSIONS", ("003",))
    rows = []
    for suffix in data.INPUTS:
        path = tmp_path/("aymanns003-Fly1-"+suffix)
        path.write_bytes(b"set")
        rows.append(dict(name=path.name, sha256=data.steering.digest(path), bytes=3))
    manifest.write_text(json.dumps(rows))
    assert set(data.paths(tmp_path)) == {("Fly1", "003")}
    path.write_bytes(b"bad")
    with pytest.raises(ValueError, match="changed"):
        data.paths(tmp_path)
    manifest.write_text(json.dumps(rows[:-1]+rows[:1]))
    with pytest.raises(ValueError, match="duplicate"):
        data.paths(tmp_path)
