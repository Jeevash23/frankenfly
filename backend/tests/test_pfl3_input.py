"""Known clocks and causality checks. These tests do not use the optional imaging files."""
import json
from pathlib import Path

import numpy as np
import pytest

from digitalfly import pfl3_archive as archive, pfl3_features as features, pfl3_model as model
from digitalfly import pfl3_context as context
from digitalfly.maze import digest

ROOT = Path(__file__).resolve().parents[2]


def traces():
    rng = np.random.default_rng(315)
    t = np.arange(4001) * .02
    u = np.arange(.04, t[-1], .11)
    a = {k: features.wrap(rng.normal(0, 2., len(t)).cumsum()) for k in archive.BALL[1:5]}
    a.update(t=t, stimid=(t > 12).astype(float), temp=np.full_like(t, 27))
    b = {key: rng.normal(50, 3, len(u)) for key in archive.VOLUMES[1:]}
    b["t"] = u
    return a, b


def test_simultaneous_timing_and_wrap():
    a, b = traces()
    timing = features.timing(a, b)
    assert len(timing["increments_vs_centered"]) == 12
    assert timing["volume_dt"][1] == pytest.approx(.11)
    np.testing.assert_allclose(features.wrap(np.diff([179, -179, 178, 168])), [2, -3, -10])
    bad = dict(a, heading=np.convolve(a["heading"], np.ones(5) / 5, mode="same"))
    with pytest.raises(features.Unusable):
        features.timing(bad, b)
    for change in [dict(b, t=b["t"][::-1]), dict(b, ps_c1_roi_1_F=np.zeros_like(b["t"])),
                   dict(b, ps_c2_roi_2_F=b["ps_c2_roi_2_F"][:-1])]:
        with pytest.raises(features.Unusable):
            features.timing(a, change)


def test_latest_position_and_completed_volume_only():
    a, b = traces()
    i = np.array([2121])
    before, k = features.features(a, b, i)
    long = context.histories(a, b, i)
    assert k[0] == np.flatnonzero(b["t"] <= a["t"][i[0]])[-2]
    # Replace all future values, the two newest advanced ball positions and the volume in progress.
    for name in archive.BALL[1:4]:
        a[name][i[0] - 1:] += 72.
    for name in ("xstim", "stimid"):
        a[name][i[0] + 1:] += 53.
    for name in archive.VOLUMES[1:]:
        b[name][k[0] + 1:] *= 8.
    after, _ = features.features(a, b, i)
    after_long = context.histories(a, b, i)
    for key in before:
        np.testing.assert_array_equal(before[key], after[key])
    for key in long:
        np.testing.assert_array_equal(long[key], after_long[key])
    a["heading"][i[0] - 2] += 12
    b["ps_c1_roi_2_F"][k[0]] += 1
    fresh, _ = features.features(a, b, i)
    assert not np.array_equal(fresh["yaw"], before["yaw"])
    assert not np.array_equal(fresh["green"], before["green"])
    with pytest.raises(ValueError, match="history"):
        features.features(a, b, np.array([900]))


def test_history_includes_all_earlier_and_no_newest_reference():
    x = np.arange(1., 901.)
    k = np.array([400, 415])
    np.testing.assert_allclose(context.running(x, k, 0), [201., 208.5])
    np.testing.assert_allclose(context.running(x, k, 0, 100), [251., 258.5])
    np.testing.assert_allclose(context.running(x, k, 3), [400., 415.])
    x[:400] = 100.
    x[400] = 150.
    assert context._fraction(x, k, 0)[0, 0] == pytest.approx(.5)
    with pytest.raises(ValueError):
        context.running(x, k, 0, 700)


def test_portable_tree_equality_ties_and_cycles():
    m = {"constant": 1., "trees": [[[0, 1., 1, 2], [-1.], [1.]], [[.25]]]}
    x = np.array([[1.], [1. + 1e-10], [1.1]])
    np.testing.assert_array_equal(model.tree_forecast(x, m), [.25, .25, 2.25])
    for bad in ([[0, 1., 0, 2], [-1.], [2.]], [[2, 1., 1, 2], [0.], [2.]], [[0.], [1.]]):
        with pytest.raises(ValueError):
            model.tree_forecast(x, dict(m, trees=[bad]))
    with pytest.raises(ValueError):
        model.tree_forecast(np.array([[np.nan]]), m)


def test_cannot_fit_on_reserve_or_validate_unrelated_manifest(tmp_path):
    entries = archive.inventory(ROOT)
    assert len(entries) == 36
    with pytest.raises(ValueError, match="July 1"):
        context.fit([{"fly": 6}])
    bad = json.loads((ROOT / archive.MANIFEST).read_text())
    bad["records"][0]["phase"] = "reserved"
    path = tmp_path / archive.MANIFEST
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(bad))
    with pytest.raises(ValueError, match="split"):
        archive.inventory(tmp_path)


def test_only_early_sessions_are_returned_by_development(monkeypatch):
    reads = []

    def read(path, row, fields, **kwargs):
        if not kwargs.get("schema_only"):
            reads.append(row["fly"])

    monkeypatch.setattr(archive, "checked_table", read)
    assert len(archive.catalog(ROOT)) == 36 and not reads
    assert len(list(archive.development(ROOT))) == 9
    assert set(reads) == set(archive.EARLY) and len(reads) == 18


def test_hdf5_channel_labels_and_links(tmp_path):
    h5py = pytest.importorskip("h5py", reason="HDF5 reader is optional")
    test = tmp_path / "frame.h5"
    with h5py.File(test, "w") as f:
        g = f.create_group("df")
        g["axis0"] = g["block0_items"] = np.array([b"t", b"yaw"], dtype="S3")
        g["axis1"] = np.arange(3)
        g["block0_values"] = np.arange(6, dtype="<f8").reshape(3, 2)

    def info():
        return {"sha256": digest(test), "rows": 3, "size": test.stat().st_size}

    np.testing.assert_array_equal(archive.checked_table(test, info(), ("t", "yaw"))["yaw"], [1., 3., 5.])
    with pytest.raises(ValueError, match="order"):
        archive.checked_table(test, info(), ("yaw", "t"))
    with h5py.File(test, "r+") as f:
        del f["df/axis1"]
        f["df/axis1"] = h5py.ExternalLink("missing.h5", "/values")
    with pytest.raises(ValueError, match="link"):
        archive.checked_table(test, info(), ("t", "yaw"))
