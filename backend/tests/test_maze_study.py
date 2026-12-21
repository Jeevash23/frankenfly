"""Exercise the joint rule and the one-use boundary on synthetic records only."""
import copy
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import runpy
import sys

import numpy as np
import pytest

from digitalfly import maze, maze_archive, maze_study as study, mcp

ROOT = Path(__file__).resolve().parents[2]


def sample(name, delta=.002, n=21):
    rows = [{"row": i, "fingerprint": f"{name}_{i}", "n": 25 + i, "median_seconds_left": 1.,
             "reference_loss": .62, "updated_loss": .62 - delta, "same_arm_loss": .611,
             "position_loss": .64, "donor_loss": .63, "gain": delta,
             "reference_brier": .215, "updated_brier": .214,
             "reference_accuracy": .66, "updated_accuracy": .66} for i in range(n)]
    counts = {"eligible": n, "choices": sum(r["n"] for r in rows)}
    return {"cohort": name, "rows": rows, "counts": counts}


def test_transfer_is_equally_stratified_and_every_gate_binds(monkeypatch):
    monkeypatch.setattr(study, "BOOTSTRAPS", 600)
    out = [sample(k, d, n) for k, d, n in zip(maze.TARGETS, [.004, .002, .003], [20, 50, 21])]
    result = study.decide(out)
    assert result["status"] == "pass" and all(result["rules"].values())
    assert result["gain"] == pytest.approx(.003)
    for key in ("interval", "row_group_interval"):
        assert result[key] == pytest.approx([.003, .003])
    with pytest.raises(ValueError, match="complete"):
        study.decide(out[::-1])
    with pytest.raises(ValueError, match="more than once"):
        study.decide(out, seen={out[0]["rows"][4]["fingerprint"]})
    failed = [*out[:2], sample(maze.TARGETS[-1], -.0001)]
    result = study.decide(failed)
    assert result["status"] == "fail" and not result["rules"]["each_improves"]
    assert "each improves" in study.markdown(result)
    for r in out[1]["rows"]:
        r["donor_loss"] = .59
    result = study.decide(out)
    assert result["status"] == "fail" and not result["rules"]["beats_each_donor"]
    small = [sample(k, .0008) for k in maze.TARGETS]
    assert not study.decide(small)["rules"]["minimum_gain"]
    bad = [sample(k) for k in maze.TARGETS]
    for cohort in bad:
        for row in cohort["rows"]:
            row["reference_loss"] = .716
            row["updated_loss"] = .714
            row["donor_loss"] = .72
    rules = study.decide(bad)["rules"]
    assert not rules["beats_chance"] and not rules["beats_position"]
    uncertain = [sample(k, .003) for k in maze.TARGETS]
    for s in uncertain:
        for i, r in enumerate(s["rows"]):
            r["gain"] = .2 if i < 11 else -.2
            r["updated_loss"] = r["reference_loss"] - r["gain"]
    result = study.decide(uncertain)
    assert result["gain"] > .001 and not result["rules"]["lower_above_zero"]


def test_empty_file_incomplete_pairs_and_label_disagreement():
    out = [sample(k) for k in maze.TARGETS]
    out[-1] = sample(maze.TARGETS[-1], n=0)
    out[0]["counts"]["invalid_label"] = 19
    result = study.decide(out)
    assert len(result["problems"]) == 2 and result["status"] == "inconclusive"
    assert "fewer" in study.markdown(result)
    broken = copy.deepcopy(out)
    broken[0]["counts"]["eligible"] = 34
    with pytest.raises(ValueError, match="counts"):
        study.decide(broken)
    out[0]["rows"][0]["gain"] = .017
    with pytest.raises(ValueError, match="paired"):
        study.decide(out)
    with pytest.raises(ValueError, match="Unknown"):
        study.recording(ROOT, "../../data")


def test_one_use_receipt_and_verification_without_raw_access(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("driver", ROOT / "scripts/confirm_maze.py")
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    monkeypatch.setattr(driver, "ROOT", tmp_path)
    monkeypatch.setattr(study, "BOOTSTRAPS", 600)
    monkeypatch.setattr(driver, "inputs", lambda: {"test": True})
    (tmp_path / "docs").mkdir()
    folder = tmp_path / study.RUN
    folder.mkdir(parents=True)
    rng = np.random.default_rng(4)
    template = maze.Record(0, "r", rng.normal(size=(30, 6)), np.tile([-1, 1], 15),
                           np.ones(30), np.zeros(30, int), np.arange(30) + 100, np.zeros((140, 3), int))
    calls = []

    def fake_measure(root, name, **kwargs):
        calls.append(name)
        if name != maze.SOURCE:
            assert (folder / "started.json").exists()
        rows = [replace(template, row=i, fingerprint=f"{name}_{i}") for i in range(21)]
        return rows, {"eligible": len(rows), "choices": len(rows) * 30}

    monkeypatch.setattr(study, "measure", fake_measure)
    monkeypatch.setattr(driver, "git", lambda *args: "before" if args[0] == "rev-parse" else str(study.LOCK))
    driver.lock(folder, "before")
    assert calls == [maze.SOURCE]
    with pytest.raises(FileExistsError):
        driver.new(folder / "fit.json", {})
    with monkeypatch.context() as ctx:
        ctx.setattr(driver, "inputs", lambda: {"different": True})
        with pytest.raises(ValueError, match="changed"):
            driver.score(folder, "test")
        assert not (folder / "started.json").exists()
    driver.score(folder, "test")
    assert calls == [maze.SOURCE, *maze.TARGETS]
    with pytest.raises(FileExistsError):
        driver.score(folder, "test")
    assert study.saved(tmp_path)["phase"] == "confirmation"
    assert calls == [maze.SOURCE, *maze.TARGETS]
    monkeypatch.setattr(sys, "argv", ["confirm_maze.py", "score"])
    with pytest.raises(ValueError, match="consumed"):
        driver.main()
    (folder / "decision.json").write_text("{}")
    with pytest.raises(ValueError, match="modified"):
        study.saved(tmp_path)


def test_cli_and_agent_never_invoke_scoring(tmp_path, monkeypatch):
    assert "maze-study" in mcp.TOOLKIT_COMMANDS
    monkeypatch.setattr(study, "BOOTSTRAPS", 160)
    main = runpy.run_path(str(ROOT / "scripts/toolkit.py"))["main"]
    out = str(tmp_path / "fixture")
    monkeypatch.setattr(sys, "argv", ["toolkit.py", "maze-study", "--out", out])
    checked = study.decide([sample(k) for k in maze.TARGETS])
    monkeypatch.setattr(maze_archive, "saved", lambda root: checked)
    monkeypatch.setattr(study, "measure", lambda *args, **kwargs: pytest.fail("recording access"))
    main()
    assert json.loads((tmp_path / "fixture.json").read_text())["phase"] == "confirmation"
    assert "reference_loss" in (tmp_path / "fixture.csv").read_text()
    assert "Frozen transfer" in (tmp_path / "fixture.md").read_text()
    monkeypatch.setattr(study, "development", lambda root: dict(checked, phase="development", status="exploratory"))
    monkeypatch.setattr(sys, "argv", ["toolkit.py", "maze-study", "--development", "--out", out])
    main()
    assert "Development only" in (tmp_path / "fixture.md").read_text()
    with pytest.raises(SystemExit):
        monkeypatch.setattr(sys, "argv", ["toolkit.py", "maze-study", "--score"])
        main()


def test_interruption_keeps_partial_results_descriptive_and_never_resumes(tmp_path, monkeypatch):
    folder = tmp_path / study.RUN
    folder.mkdir(parents=True)
    (tmp_path / "docs").mkdir()
    first, second, third = maze.TARGETS

    def write(path, value):
        path.write_text(json.dumps(value))
        return maze.digest(path)

    fit = write(folder / "fit.json", {"source_fingerprints": ["source"]})
    lock = write(tmp_path / study.LOCK, {"fit_sha256": fit, "order": list(maze.TARGETS)})
    start = dict(score_commit="test", started_utc="start", lock_sha256=lock)
    hashes = {"fit": fit, "started": write(folder / "started.json", start),
              first: write(folder / (first + ".json"), sample(first)),
              "failed": write(folder / "failed.json", {
                  "at": "stop", "error": f"Unexpected trajectory layout in Turndata_{second}.mat"})}
    write(tmp_path / maze_archive.STOP, dict(start, sha256=hashes, completed=[first], failed_at=second,
                                            unreached=[third], stopped_utc="stop", status="inconclusive"))
    for key in ("measure", "decide"):
        monkeypatch.setattr(study, key, lambda *a, **kw: pytest.fail("no new scores"))
    result = maze_archive.saved(tmp_path)
    assert result["status"] == "inconclusive" and result["completed"] == [first]
    assert "gain" not in result and "interval" not in result and "rules" not in result
    assert "descriptive only" in maze_archive.markdown(result)
    with monkeypatch.context() as ctx:
        ctx.setattr(maze_archive, "STOP", Path("docs/no-stop"))
        with pytest.raises(ValueError, match="No sealed"):
            maze_archive.saved(tmp_path)
    (folder / "failed.json").write_text("{}")
    with pytest.raises(ValueError, match="Modified"):
        maze_archive.saved(tmp_path)
    (folder / (second + ".json")).write_text("{}")
    with pytest.raises(ValueError, match="inconsistent"):
        maze_archive.saved(tmp_path)
    (tmp_path / study.SEAL).write_text("{}")
    with pytest.raises(ValueError, match="Conflicting"):
        maze_archive.saved(tmp_path)
