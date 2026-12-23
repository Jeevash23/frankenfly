"""Synthetic controls, receipt integrity and no path to confirmation through the public command."""
import copy
import importlib.util
from itertools import product
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from digitalfly import maze, mcp, passive_archive as archive, passive_model as model
from digitalfly import passive_stats as stats, passive_steps as steps, passive_study as study

ROOT = Path(__file__).resolve().parents[2]


def panel(fly):
    rng = np.random.default_rng(fly)
    rows = []
    for j in range(22):
        direction = -1 if j < 11 else 1
        a = 160 - 12 * (j + 1) if direction < 0 else 28 + 12 * (j - 10)
        change = direction * (a / 180 + rng.normal(scale=.33))
        row = {"step": j}
        for sweep in ("first", "second"):
            base = -38 + rng.normal(scale=.2) + (a - 12 * direction) / 40.
            d = change + rng.normal(scale=.15)
            row[sweep] = {key + "_angle": a - (12 * direction if key == "before" else 0)
                          for key in steps.WINDOWS}
            for clock in steps.SHIFTS:
                row[sweep][clock] = {"before": base, "peak": base + .4 * d, "early": base + .5 * d,
                    "recent": base + .8 * d, "middle": base + d, "baseline_sd": .23}
        rows.append(row)
    return {"fly": fly, "timing": {"fps": 75 if fly % 2 else 50}, "rows": rows}


@pytest.fixture(scope="module")
def fit():
    return model.fit([panel(i) for i in archive.EARLY])


def test_no_prediction_uses_target_or_in_sample_response(fit):
    with pytest.raises(ValueError, match="its own"):
        model.predict(fit, panel(1), "main")
    p = panel(8)
    baseline = model.predict(fit, p, "main")
    assert set(baseline) == set(model.METHODS)
    for r in p["rows"]:
        del r["second"]["main"]["middle"]
    changed = model.predict(fit, p, "main")
    for k in baseline:
        np.testing.assert_array_equal(baseline[k], changed[k])
    for r in p["rows"]:
        for key in ["peak", "early", "recent"]:
            r["second"]["main"][key] += 4.
    later = model.predict(fit, p, "main")
    for k in (*model.REFERENCES, *model.MATCHED):
        np.testing.assert_array_equal(baseline[k], later[k])
    assert not np.allclose(baseline["onset"], later["onset"])


def test_unmatched_inputs_omit_exact_first_response(fit):
    p = panel(12)
    baseline = model.predict(fit, p, "main")
    for j in [0, 10, 11, 21]:
        edited = copy.deepcopy(p)
        edited["rows"][j]["first"]["main"]["middle"] += .5
        changed = model.predict(fit, edited, "main")
        for k in model.REFERENCES:
            assert baseline[k][j] == changed[k][j]
        assert baseline["matched"][j] != changed["matched"][j]


def test_bootstrap_reselects_best_and_counts_ordered_draws():
    z = np.array([[1., 4.], [7., 3.], [2., 5.], [3., 6.]])
    result = stats._resampling(z)
    full = np.array([z[list(ids)].mean(0).min() for ids in product(range(4), repeat=4)])
    np.testing.assert_allclose(result["interval"], np.quantile(full, [.025, .975], method="inverted_cdf"))
    assert result["worst_tail"] == 1 / 16


def test_zero_differences_tie_every_assignment(fit):
    rows = [stats.evaluate(panel(k), fit) for k in archive.RESERVED]
    for row in rows:
        s = row["swap"]
        s["coefficient"] = 0.
        for key in steps.SHIFTS:
            data = row[key]
            data["errors"]["matched"] = data["errors"]["unchanged"]
    summary = stats.summarize(rows)
    assert summary["swap"]["assignments"] == 144
    assert summary["swap"]["fraction"] == 1.
    assert summary["status"] == "fail" and not summary["rules"]["simple"]
    assert summary["worst_tail"] == 1.
    rows[1]["main"]["errors"]["matched"][0] = float("nan")
    with pytest.raises(ValueError, match="voltage"):
        stats.summarize(rows)


def test_coverage_and_counts(fit):
    rows = [stats.evaluate(panel(i), fit) for i in archive.RESERVED]
    result = stats.summarize(rows)
    assert result["pairs"] == 154 and len(result["rows"]) == 7
    assert set(result["rules"]) == set(stats.RULES)
    assert result["worst_tail"] >= 1 / 128
    assert result["swap"]["identity"] == pytest.approx(result["means"]["matched"]["rmse"])
    assert "paired movements" in study.markdown(result)
    rows[0] = {"fly": 8, "excluded": "timing"}
    assert stats.summarize(rows)["n"] == 6
    rows[1] = {"fly": 9, "excluded": "steps"}
    short = stats.summarize(rows)
    assert short["status"] == "inconclusive" and short["pairs"] == 110
    assert "No joint decision" in study.markdown(short)
    with pytest.raises(ValueError, match="seven distinct"):
        stats.summarize(rows[:-1])


@pytest.fixture
def driver(tmp_path, monkeypatch, fit):
    # Restore the script's path changes before the MCP SDK is imported by other tests.
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("synthetic_driver", ROOT / "scripts/confirm_passive.py")
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    monkeypatch.setattr(driver, "ROOT", tmp_path)
    folder = tmp_path / study.RUN
    folder.mkdir(parents=True)
    for f in (study.PLAN, archive.MANIFEST):
        (tmp_path / f).parent.mkdir(parents=True)
        (tmp_path / f).write_text("{}")
    files = {str(f): maze.digest(tmp_path / f) for f in (study.PLAN, archive.MANIFEST)}
    monkeypatch.setattr(driver, "inputs", lambda: {"files": files})
    monkeypatch.setattr(driver, "git", lambda *a: "base" if a[0] == "rev-parse" else str(study.LOCK))
    params = {"rules": {k: True for k in stats.RULES}}
    monkeypatch.setattr(study, "develop", lambda root: (fit, params))
    report = study.markdown
    monkeypatch.setattr(study, "markdown", lambda r: "development")
    driver.lock(folder, "base")
    monkeypatch.setattr(study, "markdown", report)
    calls = []

    def reserved(root):
        assert (folder / "started.json").is_file()
        for fly in archive.RESERVED:
            calls.append(fly)
            yield SimpleNamespace(fly=fly)

    monkeypatch.setattr(archive, "_reserved", reserved)
    monkeypatch.setattr(steps, "pairs", lambda r: panel(r.fly))
    return driver, folder, calls


def test_one_shot_and_saved_table_verification(tmp_path, driver):
    runner, folder, calls = driver
    runner.score(folder, "locked")
    assert tuple(calls) == archive.RESERVED
    report = study.saved(tmp_path)
    assert report["phase"] == "confirmation"
    with pytest.raises(FileExistsError):
        runner.score(folder, "another")
    assert tuple(calls) == archive.RESERVED
    decision = folder / "decision.json"
    altered = json.loads(decision.read_text())
    altered["gain"] = 44.
    decision.write_text(json.dumps(altered))
    with pytest.raises(ValueError, match="modified"):
        study.saved(tmp_path)
    seal = json.loads((tmp_path / study.SEAL).read_text())
    seal["sha256"]["decision"] = maze.digest(decision)
    (tmp_path / study.SEAL).write_text(json.dumps(seal))
    with pytest.raises(ValueError, match="cannot be reproduced"):
        study.saved(tmp_path)


def test_changed_fit_blocks_before_reading(driver):
    runner, folder, calls = driver
    (folder / "fit.json").write_text("[]")
    with pytest.raises(ValueError, match="inputs changed"):
        runner.score(folder, "locked")
    assert calls == [] and not (folder / "started.json").exists()


def test_unexpected_failure_consumes_attempt(driver, monkeypatch):
    runner, folder, calls = driver

    def fail(rec):
        raise OSError("broken timestamp")

    monkeypatch.setattr(steps, "pairs", fail)
    with pytest.raises(OSError, match="timestamp"):
        runner.score(folder, "locked")
    assert (folder / "failed.json").is_file()
    with pytest.raises(FileExistsError):
        runner.score(folder, "again")
    assert calls == [8]


def test_public_command_cannot_rescore(driver, tmp_path, monkeypatch):
    runner, folder, calls = driver
    runner.score(folder, "locked")
    assert "leg-voltage" in mcp.TOOLKIT_COMMANDS
    verified = study.saved(tmp_path)
    monkeypatch.setattr(study, "saved", lambda root: verified)
    monkeypatch.setattr(study, "development", lambda root: dict(verified, phase="development", status="exploratory"))
    main = runpy.run_path(str(ROOT / "scripts/toolkit.py"))["main"]
    for extra, phase in [([], "confirmation"), (["--development"], "development")]:
        out = tmp_path / phase
        monkeypatch.setattr(sys, "argv", ["toolkit.py", "leg-voltage", *extra, "--out", str(out)])
        main()
        assert json.loads(out.with_suffix(".json").read_text())["phase"] == phase
        assert len(out.with_suffix(".csv").read_text().splitlines()) == 8
    monkeypatch.setattr(sys, "argv", ["toolkit.py", "leg-voltage", "--score"])
    with pytest.raises(SystemExit):
        main()
    assert tuple(calls) == archive.RESERVED
