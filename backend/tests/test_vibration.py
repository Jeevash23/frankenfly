"""Synthetic phase controls and one-use evaluation, independent of the local archive."""
from __future__ import annotations

import hashlib
import importlib.util
from itertools import product
import json
from pathlib import Path
import runpy
import sys

import numpy as np
import pytest
from scipy.io import savemat

from digitalfly import maze, mcp, vibration_archive as archive
from digitalfly import vibration_spectrum as spectrum, vibration_stats as stats, vibration_study as study

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def panel():
    """The second harmonic tracks the drive phase even as that phase changes."""
    rate = archive.RATE
    times = np.arange(4 * rate) / rate
    surroundings = (12 + 18 * 12) * rate
    p = np.zeros(surroundings)
    v = np.zeros(surroundings)
    for i, freq in enumerate(np.repeat(spectrum.CARRIERS, 3)):
        mid = (12 + i * 12) * rate
        a = slice(mid - 2 * rate, mid + 2 * rate)
        phi = (i % 3) * np.pi / 3
        angle = 2 * np.pi * freq * times + phi
        p[a] = .005 * np.cos(angle)
        v[a] = .002 * np.cos(angle + .2)
        if freq == 200:
            p[a] += .00001 * np.cos(2 * angle)
            v[a] += .004 * np.cos(2 * angle + .5)
    return v, p, spectrum.epochs(p)


@pytest.fixture(scope="module")
def measure(panel):
    return spectrum.measure(*panel)


def test_tone_phase_and_peak_not_rms(panel, measure):
    v, p, bouts = panel
    assert len(bouts) == 18 and bouts[0] == (200, 12 * archive.RATE)
    assert measure["amplitude_uv"] == pytest.approx(4)
    assert measure["phase_lock"] == pytest.approx(1)
    assert measure["piece_lock"] == pytest.approx(1)
    assert measure["rank"] == 1 and measure["states"] == 16
    assert measure["seconds_uv"] == pytest.approx([4] * 3)
    assert measure["direct_uv"] == pytest.approx(.02)
    assert measure["margin_uv"] == pytest.approx(3.98)
    two = spectrum.measure(v, p, bouts[1:])
    assert two["amplitude_uv"] == pytest.approx(4)
    assert two["states"] == 4


def test_linear_pickup_can_be_locked_and_still_fail(panel):
    _, p, bouts = panel
    m = spectrum.measure(.5 * p, p, bouts)
    assert m["phase_lock"] == pytest.approx(1)
    assert m["direct_uv"] == pytest.approx(m["amplitude_uv"] * 5)
    assert m["margin_uv"] < 0


def test_spurious_control_windows_and_bad_members(panel):
    v, p, bouts = panel
    bad = p.copy()
    bad[:18 * archive.RATE] = 0
    assert len(spectrum.epochs(bad)) == 17
    bad[:30 * archive.RATE] = 0
    with pytest.raises(spectrum.Unusable):
        spectrum.epochs(bad)
    with pytest.raises(spectrum.Unusable):
        spectrum.evaluate(1, v[:-1], p)
    with pytest.raises(spectrum.Unusable):
        spectrum.spectrum(p, 1, 400)
    assert spectrum.phase_check(np.array([1., -1.])) == (4, 4)
    assert spectrum.phase_check(np.array([1., 0.])) == (4, 4)


def test_matlab_reader_hashes_every_cell_but_decodes_only_early_ids(tmp_path, monkeypatch):
    filename = tmp_path / archive.CACHE
    filename.parent.mkdir(parents=True)
    fields = {}
    info = {str(i): {} for i in range(1, 16)}
    for key in archive.CHANNELS:
        q = np.empty((1, 15), dtype=object)
        for i in range(15):
            data = np.array([float(i), 0., float(key == archive.CHANNELS[0])])
            q[0, i] = data
            info[str(i + 1)][key] = dict(size=[1, 3], sha256=hashlib.sha256(data.tobytes()).hexdigest())
        fields[key] = q
    savemat(filename, fields, do_compression=True)
    monkeypatch.setattr(archive, "catalog", lambda root: info)
    conversions = []
    read = np.frombuffer

    def capture(raw, dtype):
        conversions.append(1)
        return read(raw, dtype)

    monkeypatch.setattr(archive.np, "frombuffer", capture)
    data = list(archive.development(tmp_path))
    assert tuple(r[0] for r in data) == archive.EARLY
    assert len(conversions) == 2 * len(archive.EARLY)
    assert data[-1][1][0] == 4
    info["15"]["VoltageData"]["sha256"] = "bad"
    with pytest.raises(ValueError, match="validation"):
        list(archive.development(tmp_path))


@pytest.mark.parametrize("values", [[1.], [1., 2.], [4., 2., -1.], [11., -2., -2., 5., 9.]])
def test_bootstrap_counts_ordered_draws_including_ties(values):
    raw = np.median(list(product(values, repeat=len(values))), axis=1)
    expected = np.quantile(raw, [.025, .975], method="inverted_cdf")
    np.testing.assert_array_equal(stats.median_interval(values), expected)


def test_decision_denominator_and_integrity(measure):
    rows = [dict(measure, fly=i) for i in archive.RESERVED]
    assert stats.summarize(rows)["status"] == "passed"
    assert stats.sign_probability(10, 8) > .05 > stats.sign_probability(10, 9)
    wrong = [dict(row, margin_uv=99.) for row in rows]
    with pytest.raises(ValueError, match="Inconsistent"):
        stats.summarize(wrong)
    missing = [dict(fly=r["fly"], excluded="No monitor") for r in rows]
    assert stats.summarize(rows[:7] + missing[7:])["status"] == "inconclusive"
    assert "0 of 10" in study.markdown(stats.summarize(missing))
    noisy = [dict(row, piece_lock=.2) for row in rows]
    assert stats.summarize(noisy)["status"] == "failed"
    with pytest.raises(ValueError):
        stats.summarize(rows[::-1])


@pytest.fixture
def driver(tmp_path, monkeypatch, measure):
    # Restore the script's path changes before the MCP SDK is imported by other tests.
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("vibration_driver", ROOT / "scripts/confirm_vibration.py")
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    monkeypatch.setattr(run, "ROOT", tmp_path)
    folder = tmp_path / study.RUN
    folder.mkdir(parents=True)
    for p in [study.PLAN, archive.MANIFEST]:
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / p).write_text("{}")
    files = {str(p): maze.digest(tmp_path / p) for p in (study.PLAN, archive.MANIFEST)}
    monkeypatch.setattr(run, "inputs", lambda: {"files": files})
    monkeypatch.setattr(run, "git", lambda *a: "base" if a[0] == "rev-parse" else str(study.LOCK))
    with monkeypatch.context() as m:
        m.setattr(study, "development", lambda root: dict(wins=4, phase_matches=4, timing_matches=4))
        m.setattr(study, "markdown", lambda r: "pilot")
        run.lock(folder, "base")
    calls = []

    def source(root):
        assert (folder / "started.json").is_file()
        for fly in archive.RESERVED:
            calls.append(fly)
            yield fly, None, None

    monkeypatch.setattr(archive, "_reserved", source)
    monkeypatch.setattr(spectrum, "evaluate", lambda fly, v, p: dict(measure, fly=fly))
    return run, folder, calls


def test_one_shot_mutations_and_cli(driver, tmp_path, monkeypatch):
    run, folder, calls = driver
    run.score(folder, "locked")
    with pytest.raises(FileExistsError):
        run.score(folder, "locked")
    verified = study.saved(tmp_path)
    assert verified["status"] == "passed"
    assert "leg-vibration" in mcp.TOOLKIT_COMMANDS
    main = runpy.run_path(str(ROOT / "scripts/toolkit.py"))["main"]
    with monkeypatch.context() as m:
        m.setattr(study, "saved", lambda root: verified)
        m.setattr(study, "development", lambda root: dict(verified, phase="development", status="exploratory"))
        for extra, phase in [([], "confirmation"), (["--development"], "development")]:
            out = tmp_path / phase
            m.setattr(sys, "argv", ["toolkit.py", "leg-vibration", *extra, "--out", str(out)])
            main()
            assert json.loads(out.with_suffix(".json").read_text())["phase"] == phase
            assert len(out.with_suffix(".csv").read_text().splitlines()) == 11
        m.setattr(sys, "argv", ["toolkit.py", "leg-vibration", "--score"])
        with pytest.raises(SystemExit):
            main()
    (folder / "6.json").write_text("{}")
    with pytest.raises(ValueError, match="modified"):
        study.saved(tmp_path)
    assert tuple(calls) == archive.RESERVED


def test_failure_consumes_attempt(driver, monkeypatch):
    run, folder, calls = driver

    def fail(*args):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(spectrum, "evaluate", fail)
    with pytest.raises(RuntimeError):
        run.score(folder, "locked")
    assert (folder / "failed.json").is_file()
    with pytest.raises(FileExistsError):
        run.score(folder, "locked")
    assert calls == [6]
