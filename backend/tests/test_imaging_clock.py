"""Synthetic acquisition clocks, future changes, rejected HDF5 objects and the optional f1 check."""
import importlib.util
import json
from pathlib import Path
import runpy
import sys

import numpy as np
import pytest

from digitalfly import imaging_clock as timing, mcp, plume_clock as plume

ROOT = Path(__file__).resolve().parents[2]


def example():
    # Each volume has two planes 100 ms apart, centered at 50, 250, 450, ... ms.
    t = np.arange(15) / 10
    x = np.arange(5, 126, 4) / 100
    seq = timing.stack_support(t, 1 + np.arange(15) % 2, x)
    values = np.array([1, 7, 3, 11, -9, 2, 10.])
    y = np.interp(x, seq.centers, values)
    return seq, np.column_stack([y, 3 * y - 2]), values


def test_exact_center_does_not_require_an_additional_stack_and_incomplete_tail_is_ignored():
    seq, _, _ = example()
    assert len(seq.end) == 7
    assert seq.parent[:7].tolist() == [0, 1, 1, 1, 1, 1, 2]
    assert seq.delays(.03)[[0, 1]] == pytest.approx(np.array([[.05, .15, .18], [.21, .31, .34]]))
    assert seq.available([.1, seq.end[0] + .03, .35, 1.5], guard=.03).tolist() == [-1, 0, 0, 6]
    usable = np.array([False, True, False, False, True, True, True])
    assert seq.available([.3, .9, 1.1], guard=0, usable=usable).tolist() == [-1, 1, 4]
    assert seq.available([2], guard=.1, usable=~np.ones(7, bool))[0] == -1


def test_earlier_segment_is_invariant_to_all_later_stacks():
    seq, obs, knots = example()
    past, n, err = timing.reconstruct(seq, obs)
    assert n == 5 and err < 1e-12 and np.isnan(past[0]).all()
    assert np.allclose(past[1:, 0], knots[1:])
    # At every native cutoff replace all later stack values and regenerate the 10 Hz-like display.
    for cutoff in range(1, len(knots) - 1):
        changed = knots.copy()
        changed[cutoff + 1:] = -12345
        z = np.interp(seq.samples, seq.centers, changed)
        now, _, _ = timing.reconstruct(seq, np.column_stack([z, 3 * z - 2]))
        np.testing.assert_allclose(now[:cutoff + 1], past[:cutoff + 1], atol=1e-9)
    obs[1, 0] = np.nan
    with pytest.raises(ValueError, match="finite"):
        timing.reconstruct(seq, obs)


def test_an_off_center_discontinuity_invalidates_the_reconstruction():
    seq, obs, _ = example()
    obs[6] += 3
    with pytest.raises(ValueError, match="disagree"):
        timing.reconstruct(seq, obs)
    sparse = timing.stack_support(np.arange(15) / 10, 1 + np.arange(15) % 2, [.1, .6, .8])
    with pytest.raises(ValueError, match="No volume"):
        timing.reconstruct(sparse, np.ones((3, 1)))


@pytest.mark.parametrize("t,i,s", [
    ([0., 1., 1., 3.], [1, 2, 1, 2], [.5, .9]),
    ([0., np.nan, 2., 3.], [1, 2, 1, 2], [.5, .9]),
    ([0., 1., 2., 4.], [1, 2, 1, 2], [.5, .9]),
    ([0., 1., 2., 3.], [1, 2, 2, 1], [.5, .9]),
    ([0., 1., 2., 3.], [1, 2, 1, 2], [.2, 2.5]),
    ([0., 1., 2., 3.], [1, 2, 1, 2], [.5, 2.6]),
    ([0., 1., 2., 3.], [1, 2, 1, 2], [.6, .5]),
    ([0., 1., 2., 3.], [0, 1, 0, 1], [.5, .6]),
])
def test_rejects_broken_clocks(t, i, s):
    with pytest.raises(ValueError):
        timing.stack_support(t, i, s)


def test_counts_exact_boundaries_and_rejects_impossible_guards():
    seq, _, _ = example()
    d = np.array([[.05, .15, .2], [.15, .17, .23]])
    assert timing.count_late(d, [150, 230]) == [
        dict(horizon_ms=150, last_plane=0, end=1, guarded=2),
        dict(horizon_ms=230, last_plane=0, end=0, guarded=0),
    ]
    with pytest.raises(ValueError):
        timing.count_late(d[:, ::-1], [100])
    with pytest.raises(ValueError):
        timing.count_late(d, [True])
    for x in (-.1, np.inf, np.nan):
        with pytest.raises(ValueError):
            seq.delays(x)
        with pytest.raises(ValueError):
            seq.available([1.], guard=x)
    with pytest.raises(ValueError):
        seq.available([1.], guard=0., usable=[True])
    with pytest.raises(ValueError):
        seq.available([np.inf], guard=.1)


def test_only_pinned_f1_paths_are_allowed_and_no_source_is_read_for_a_bad_request(tmp_path):
    for args in (dict(horizon_ms=0), dict(horizon_ms=5001), dict(guard_ms=-1),
                 dict(guard_ms=1001), dict(guard_ms=False), dict(horizon_ms=1.5)):
        with pytest.raises(ValueError, match="milliseconds"):
            plume.report(tmp_path, **args)
    src = tmp_path / plume.MANIFEST
    src.parent.mkdir(parents=True)
    src.write_text('{"files": [{"file": "../never.h5"}]}')
    with pytest.raises(ValueError, match="manifest"):
        plume.source(tmp_path)
    src.write_bytes((ROOT / plume.MANIFEST).read_bytes())
    with pytest.raises(ValueError, match="f1-preprocessing.h5"):
        plume.source(tmp_path)


def test_hdf_reader_rejects_links_and_object_arrays(tmp_path):
    h5py = pytest.importorskip("h5py")
    f = tmp_path / "tiny.h5"
    with h5py.File(f, "w") as h:
        base = h.create_group("source")
        base["block0_items"] = np.array([b"plane"])
        base["block0_values"] = np.arange(4).reshape(-1, 1)
        h["linked"] = h5py.ExternalLink("absent.h5", "/")
        extra = h.create_group("other")
        extra["block0_items"] = np.array([b"hidden"])
        extra["block0_values"] = [["untrusted"]] * 4
    assert plume._tables(f, {"source": (4, 1)})["source"]["plane"].tolist() == list(range(4))
    with pytest.raises(ValueError, match="external link"):
        plume._tables(f, {"linked": (4, 1)})
    with pytest.raises(ValueError, match="fixed-width"):
        plume._tables(f, {"other": (4, 1)})


def test_cli_does_not_accept_any_other_dataset(monkeypatch):
    assert "imaging-clock" in mcp.WRITES_OUT
    main = runpy.run_path(str(ROOT / "scripts/toolkit.py"))["main"]
    monkeypatch.setattr(sys, "argv", ["toolkit.py", "imaging-clock", "--fly", "f2"])
    with pytest.raises(SystemExit):
        main()


@pytest.mark.skipif(not (ROOT / plume.CACHE / "f1-postprocessing.h5").is_file()
                    or not (ROOT / plume.CACHE / "f1-preprocessing.h5").is_file()
                    or not importlib.util.find_spec("h5py"), reason="optional plume imaging f1 files and h5py")
def test_full_pilot_time_check_and_cli_only(tmp_path, monkeypatch):
    args = ["toolkit.py", "imaging-clock", "--out", str(tmp_path / "checked")]
    monkeypatch.setattr(sys, "argv", args)
    runpy.run_path(str(ROOT / "scripts/toolkit.py"))["main"]()
    out = json.loads((tmp_path / "checked.json").read_text())
    assert out["phase"] == "development" and out["samples"] == 18066
    assert out["checked"] == 6976 and out["max_difference"] < 2e-10
    assert out["camera"]["gaps"] == 137 and out["camera"]["centered_matches"] == 17386
    assert out["rows"][6] == dict(horizon_ms=150, last_plane=14357, end=18066, guarded=18066)
    assert len((tmp_path / "checked.csv").read_text().splitlines()) == len(out["rows"]) + 1
    assert "14,357" in (tmp_path / "checked.md").read_text()
    custom = plume.report(ROOT, horizon_ms=173, guard_ms=0)
    assert all(row["guarded"] == row["end"] for row in custom["rows"])
    assert "At +173 ms" in plume.markdown(custom)
