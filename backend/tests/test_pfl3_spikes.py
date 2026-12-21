"""Known impulses, report latency, prefix invariance and malformed data."""
import json
from pathlib import Path
import runpy
import sys

import numpy as np
import pytest

from digitalfly import mcp, pfl3_spikes as spikes

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("delay", spikes.DELAYS)
def test_known_impulses_are_reported_only_when_ready(delay):
    x = np.full(12000, -42.0)
    x[[2500, 5000, 5059, 9000]] += 3.
    reports = spikes.available(x, 115, .4, delay)
    np.testing.assert_array_equal(reports, np.array([2500, 5000, 5059, 9000]) + delay * 10)
    for n in (2500, reports[0], reports[0] + 1, reports[2] - 1, 10000):
        np.testing.assert_array_equal(spikes.available(x[:n], 115, .4, delay), reports[reports < n])
    np.testing.assert_array_equal(reports, spikes.available(x + 27., 115, .4, delay))
    assert abs(spikes.kernel(115, delay).sum()) < 1e-12


def test_competing_spikes_and_flat_voltage():
    x = np.zeros(6000)
    x[[2000, 2030, 4200]] = [2., 4., 1.]
    np.testing.assert_array_equal(spikes.available(x, 110, .3), [2280, 4450])
    assert spikes.available(x[:100], 110, .3).size == 0
    assert spikes.available(np.full_like(x, -50.), 110, .3).size == 0
    for args in [(x, 140, .4), (x, 115, -1), (x, 115, .4, 2), (x[:, None], 115, .3),
                 (np.array([0., np.nan]), 115, .3)]:
        with pytest.raises(ValueError):
            spikes.available(*args)


def test_counts_include_edges_and_one_millisecond_ties():
    known = np.array([100, 200, 300, 500])
    calls = np.array([90, 200, 311, 430, 510])
    d = spikes.agreement(known, calls)
    assert (d["hits"], d["exact"], d["f1"]) == (3, 1, 6 / 9)
    empty = np.array([], dtype=int)
    assert spikes.agreement(empty, empty)["f1"] is None
    assert spikes.agreement(empty, calls)["precision"] == 0
    assert spikes.agreement(known, empty)["recall"] == 0
    for invalid in (np.array([100, 120]), known[::-1], np.array([-1]), known.astype(float)):
        with pytest.raises(ValueError):
            spikes.agreement(known, invalid)


def test_rate_bins_are_left_closed_and_use_the_actual_length_of_the_last_bin():
    t = np.array([.001, .021, .041])
    marks = np.zeros(510)
    marks[[10, 209, 410]] = 1
    rates = np.array([100., 0., 100.])
    assert spikes.align_frames(t, rates, marks)["matched_bins"] == 3
    assert spikes.align_frames(t, rates[::-1] + 1, marks)["matched_bins"] == 0
    for times in [t[::-1], t + 10, np.array([.001, .001, .041]), t - 1]:
        with pytest.raises(ValueError):
            spikes.align_frames(times, rates, marks)


def test_sealed_timing_audit_and_cli_without_hdf5(tmp_path, monkeypatch):
    info = json.loads((ROOT / spikes.MANIFEST).read_text())
    assert all(e[k]["phase"] == "development" for e in info["records"] for k in ("raw", "frames"))
    assert "spike-latency" in mcp.TOOLKIT_COMMANDS
    report = {"command": "spike-latency", "phase": "development", "status": "exploratory", "tolerance_ms": 1,
              "checks": [{"recording": k, "offline": {"exact": 3, "reference": 3}, "bins": 1, "matched_bins": 1}
                         for k in spikes.RAW],
              "rows": [{"recording": k, "latency_ms": d, "prefix_checks": 4,
                        **spikes.agreement(np.array([200, 400, 600]), np.array([200, 400]))}
                       for k in spikes.RAW for d in spikes.DELAYS]}
    receipt = tmp_path / spikes.RECEIPT
    receipt.parent.mkdir(parents=True)
    receipt.write_text(json.dumps(report))
    manifest = tmp_path / spikes.MANIFEST
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"audit_sha256": spikes.digest(receipt)}))
    assert spikes.saved(tmp_path) == report
    receipt.write_text("{}")
    with pytest.raises(ValueError, match="changed"):
        spikes.saved(tmp_path)
    calls = []
    monkeypatch.setattr(spikes, "saved", lambda root: calls.append("saved") or report)
    monkeypatch.setattr(spikes, "development", lambda root: calls.append("raw") or report)
    main = runpy.run_path(str(ROOT / "scripts/toolkit.py"))["main"]
    for flags in [[], ["--development"]]:
        stem = tmp_path / "spike"
        monkeypatch.setattr(sys, "argv", ["toolkit.py", "spike-latency", *flags, "--out", str(stem)])
        main()
        assert json.loads(stem.with_suffix(".json").read_text())["rows"] == report["rows"]
    assert calls == ["saved", "raw"]
