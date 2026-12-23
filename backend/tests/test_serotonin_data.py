import hashlib
import json
import zlib

import numpy as np
import pytest

from digitalfly import serotonin_data as data, serotonin_response as model


def test_arc_member_size_hash_and_clean_end_are_required(tmp_path):
    vector = b"12345"
    raw = zlib.compress(vector, wbits=-15)
    path = tmp_path/"trial.deflate"
    path.write_bytes(raw)
    item = dict(name=path.name, dataset_doi=data.STUDY, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                uncompressed_bytes=len(vector), uncompressed_sha256=hashlib.sha256(vector).hexdigest(),
                crc32=f"{zlib.crc32(vector):08x}")
    assert data.payload(tmp_path, item) == vector
    for change in (dict(name="../trial.deflate"), dict(crc32="0"), dict(sha256="a"), dict(uncompressed_bytes=1)):
        with pytest.raises(ValueError):
            data.payload(tmp_path, {**item, **change})
    path.write_bytes(raw+b"x")
    with pytest.raises(ValueError):
        data.payload(tmp_path, dict(item, bytes=len(raw)+1, sha256=data.steering.digest(path)))


def test_numeric_parser_reads_a_typed_byte_field_without_executing_the_dictionary():
    x = np.array([.5, 1., -2., 7000.], dtype="<f8")
    block = b"(dp0\nS'GC'\np36\ng2\n(g3\n(I0\ntp37\ng5\ntp38\nRp39\n(I1\n(I4\ntp40\ng12\nI00\nS"
    raw = block+repr(x.tobytes())[1:].encode("ascii")+b"\np41\ntp42\nbs."
    np.testing.assert_array_equal(data.numeric(raw, "GC"), x)
    for name in ("velForw", "velSide"):
        travel = raw.replace(b"S'GC'", b"asS'"+name.encode()+b"'")
        np.testing.assert_array_equal(data.numeric(travel, name), x)
    for bad in (raw+raw, raw.replace(b"g12", b"g14"), raw.replace(b"I4\n", b"I5\n"), raw[:-16]):
        with pytest.raises(ValueError):
            data.numeric(bad, "GC")
    with pytest.raises(ValueError):
        data.numeric(raw, "unrecognized")


def test_invalid_optical_windows_are_not_bridged():
    clock = np.arange(15001)/1500.
    v = np.ones(len(clock))
    candidates, meta = data.clock(clock, (v, v, v))
    np.testing.assert_allclose(candidates, np.arange(30, 96)*.1)
    assert meta["halfwidth_ms"] == 100.
    v[7500] = np.nan
    valid, info = data.clock(clock, (v,))
    assert info["invalid_samples"] == 1
    assert np.all((valid < 4.5) | (valid > 8.))
    for t in (clock*1.2, clock[::-1]):
        with pytest.raises(ValueError):
            data.clock(t, (v,))


def test_fractional_endpoints_are_integrated_and_gaps_rejected():
    clock = np.arange(6001)/1500.
    v = 3.*clock-2.
    t = np.array([.10014, .74568, 2.32675, 4.])
    np.testing.assert_allclose(model.integral(clock, v)(t), 3.*(t-.05)-2., atol=1.e-12)
    v[1050] = np.nan
    avg = model.integral(clock, v)
    np.testing.assert_allclose(avg(t[[0, 2, 3]]), 3.*(t[[0, 2, 3]]-.05)-2., atol=1.e-12)
    for bad in (np.array([.09]), np.array([4.1]), t):
        with pytest.raises(ValueError):
            avg(bad)


def test_changing_the_guarded_future_does_not_change_predictions():
    clock = np.arange(12001)/1500.
    yaw = 20.*np.sin(clock*6.)
    red = 4.*np.sin(clock)
    green = 3.*np.cos(clock)
    t = np.array([3., 4.])
    bank = np.ones(250)/250.
    def issued():
        return model.predict(clock, green, red, model.integral(clock, yaw), t, bank, 0.)
    base = issued()
    yaw[clock > 3.881] += 1000.
    green[clock > 3.751] += 1000.
    red[clock > 3.751] += 1000.
    for key, value in issued().items():
        np.testing.assert_array_equal(value, base[key])
    yaw[clock > 3.876] += 100.
    green[clock > 3.746] += 100.
    updated = issued()
    assert updated[model.STATIC][-1] != base[model.STATIC][-1]
    assert updated["green"][-1] != base["green"][-1]
    np.testing.assert_array_equal(base["old"], updated["old"])


def test_every_prediction_is_checked_before_scoring(monkeypatch, tmp_path):
    path = tmp_path/"lock.json"
    path.write_text(json.dumps(dict(plan="a", records={"one": {}, "two": {"ok": 1}})))
    monkeypatch.setattr(data, "LOCK", path)
    monkeypatch.setattr(model, "metadata", lambda: dict(plan="a"))
    monkeypatch.setattr(model, "prepared", lambda _: iter([("one", {}, {}, None), ("two", {}, {}, None)]))
    monkeypatch.setattr(model, "integral", lambda *_: pytest.fail("premature outcome calculation"))
    with pytest.raises(ValueError, match="two"):
        list(model.verified(tmp_path))
