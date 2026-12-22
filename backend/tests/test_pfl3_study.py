"""Exact comparisons and failure handling on synthetic stored sums. Never open test recordings."""
import copy
import importlib.util
from itertools import product
import json
from pathlib import Path
import runpy
import sys

import numpy as np
import pytest

from digitalfly import maze, mcp, pfl3_archive as archive, pfl3_model as model, pfl3_features as features
from digitalfly import pfl3_context as context, pfl3_stats as stats, pfl3_study as study

ROOT = Path(__file__).resolve().parents[2]


def receipt(name, fly):
    n = 10
    p = [40., 20.]
    control = [90., 30.]
    target = {k: p if k == stats.PRIMARY else control for k in context.METHODS}
    pieces = {"n": n, "abs_y_sum": 10, "abs_p_sum": 11, "totals": {
        k: target[k] for k in (stats.PRIMARY, stats.MATCH, stats.SHORT)}}
    return {"session": name, "fly": fly, "n": n, "sums": target,
            "parts": {"first": pieces, "second": pieces, "steady": pieces}}


def test_fly_not_session_weight_and_incomplete_date():
    rows = [receipt(s, i) for s, i in archive.SESSIONS.items() if i in archive.RESERVED]
    rows[0]["sums"]["zero"] = [250., 50.]
    scores = stats.summarize(rows)
    assert scores["status"] == "passed" and scores["n"] == 5
    assert scores["means"]["zero"] == pytest.approx([3.2, 3.2])
    assert scores["matched_gain"] == [1., 1.]
    assert scores["sign_p"] == [1 / 32, 1 / 32]
    assert scores["controls"] == 1404
    short = rows[:-1] + [dict(session=rows[-1]["session"], fly=10, excluded="timing")]
    assert stats.summarize(short)["status"] == "inconclusive"
    assert "No joint decision" in study.markdown(stats.summarize(short))
    with pytest.raises(ValueError, match="sessions"):
        stats.summarize(rows[::-1])
    with pytest.raises(ValueError, match="squared"):
        stats.errors([1., 40.], 10)


def test_controls_can_win_different_errors_and_are_reselected():
    rng = np.random.default_rng(205)
    y = rng.uniform(1, 4, (5, 7, 2))
    y[:, 2, 0] -= 1.
    y[:, 6, 1] -= 1.
    y[:, 6, 0] += 1
    y[:, 2, 1] += 1
    metrics = stats.compare(y, 0, 1, list(range(2, 7)))
    means = np.mean(y, 0)
    expected = np.min(means[2:], 0) - means[0]
    np.testing.assert_allclose(metrics["gain"], expected)
    assert len(set(metrics["best_indices"])) == 2
    draws = np.asarray(list(product(range(5), repeat=5)))
    bootstrap = y[draws].mean(1)
    diff = bootstrap[:, 2:].min(1) - bootstrap[:, 0]
    np.testing.assert_allclose(metrics["gain_interval"], np.quantile(diff, [.025, .975], axis=0).T)
    np.testing.assert_allclose(metrics["joint_interval"], np.quantile(diff.min(1), [.025, .975]))
    assert all(len(set(np.argmin(bootstrap[:, 2:, j], 1))) > 1 for j in (0, 1))


def test_one_better_control_defeats_a_matched_win():
    rows = [receipt(s, i) for s, i in archive.SESSIONS.items() if i in archive.RESERVED]
    for row in rows:
        row["sums"]["goal_right_2750_w07"] = [30., 15.]
    report = stats.summarize(rows)
    assert report["status"] == "failed" and report["checks"]["matched"]
    assert not report["checks"]["strongest"]
    assert report["best"] == ["goal_right_2750_w07"] * 2
    assert "Right" in study.markdown(report)
    with pytest.raises(ValueError, match="overlapping"):
        stats.evaluate({"name": "2022_07_03_0001", "fly": 6, "y": np.array([1.])},
                       {"source": ["2022_07_03_0001"]}, {})


@pytest.fixture
def driver(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("pfl_driver", ROOT / "scripts/confirm_pfl3.py")
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    monkeypatch.setattr(run, "ROOT", tmp_path)
    folder = tmp_path / study.RUN
    folder.mkdir(parents=True)
    for p in [study.PLAN, archive.MANIFEST]:
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / p).write_text("{}")
    files = {str(p): maze.digest(tmp_path / p) for p in (study.PLAN, archive.MANIFEST)}
    monkeypatch.setattr(run, "inputs", lambda: {"files": files, "threads": ["1", "1"]})
    monkeypatch.setattr(run, "git", lambda *a: {"rev-parse": "base", "status": ""}.get(a[0], str(study.LOCK)))
    source = [k for k, v in archive.SESSIONS.items() if v in archive.EARLY]
    calls = []
    with monkeypatch.context() as m:
        m.setattr(study, "development", lambda root: {"controls": 1404, "windows": 136266,
                                                      "excluded": {}, "means": {stats.PRIMARY: [84.6078, 56.9429]},
                                                      "both": 4, "joint": .01})
        m.setattr(study, "markdown", lambda r: "pilot")
        for mod in (context, model):
            m.setattr(mod, "prepare", lambda root: "July 1")
            m.setattr(mod, "fit", lambda data: {"source": source, "flies": list(archive.EARLY)})
        run.lock(folder, "base")

    def source_data(root):
        assert (folder / "started.json").is_file()
        for name, fly in archive.SESSIONS.items():
            if fly in archive.RESERVED:
                calls.append(name)
                yield name, fly, None, None

    def forbidden(*args):
        raise AssertionError("Fitting is forbidden once the lock exists.")

    for mod in (context, model):
        monkeypatch.setattr(mod, "fit", forbidden)
    monkeypatch.setattr(archive, "_reserved", source_data)
    monkeypatch.setattr(context, "expanded", lambda r: r[:2])
    monkeypatch.setattr(stats, "evaluate", lambda r, base, ext: receipt(*r))
    return run, folder, calls


def test_tampered_fit_rejected_before_samples(driver):
    run, folder, calls = driver
    (folder / "fit.json").write_text("{}")
    with pytest.raises(ValueError, match="receipt"):
        run.score(folder, "lock")
    assert calls == [] and not (folder / "started.json").exists()


def test_one_use_and_no_raw_access_from_cli(driver, tmp_path, monkeypatch):
    run, folder, calls = driver
    run.score(folder, "lock")
    assert len(calls) == 9
    with pytest.raises(FileExistsError):
        run.score(folder, "lock")
    verified = study.saved(tmp_path)
    assert "pfl3-steering" in mcp.TOOLKIT_COMMANDS
    with monkeypatch.context() as m:
        m.setattr(study, "development", lambda root: dict(copy.deepcopy(verified), phase="development"))
        main = runpy.run_path(str(ROOT / "scripts/toolkit.py"))["main"]
        # Both the decision and the optional control view must use only the fixture receipts.
        m.setitem(main.__globals__, "ROOT", tmp_path)
        for extra, phase in [([], "confirmation"), (["--development"], "development")]:
            out = tmp_path / phase
            m.setattr(sys, "argv", ["toolkit.py", "pfl3-steering", *extra, "--out", str(out)])
            main()
            report = json.loads(out.with_suffix(".json").read_text())
            assert report["phase"] == phase
            assert ("tradeoff" in report) == (phase == "confirmation")
            if phase == "confirmation":
                assert report["tradeoff"]["total"] == 1404 and report["tradeoff"]["lower_both"] == 0
            assert len(out.with_suffix(".csv").read_text().splitlines()) == len(verified["rows"]) + 1
        m.setattr(sys, "argv", ["toolkit.py", "pfl3-steering", "--score"])
        with pytest.raises(SystemExit):
            main()
    assert len(calls) == 9
    (folder / f"{calls[0]}.json").write_text("{}")
    with pytest.raises(ValueError, match="receipt"):
        study.saved(tmp_path)


def test_timing_exclusion_is_inconclusive(driver, tmp_path, monkeypatch):
    run, folder, _ = driver

    def unusable(r):
        raise features.Unusable("clock")

    monkeypatch.setattr(context, "expanded", unusable)
    run.score(folder, "lock")
    assert study.saved(tmp_path)["status"] == "inconclusive"


def test_unexpected_error_consumes_attempt(driver, monkeypatch):
    run, folder, calls = driver

    def failure(*args):
        raise RuntimeError("interruption")

    monkeypatch.setattr(context, "expanded", failure)
    with pytest.raises(RuntimeError):
        run.score(folder, "lock")
    with pytest.raises(FileExistsError):
        run.score(folder, "lock")
    assert (folder / "failed.json").is_file()
    assert len(calls) == 1
