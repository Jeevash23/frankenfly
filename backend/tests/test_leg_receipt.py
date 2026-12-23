"""Exercise the real one-use driver against generated identities and mock movement only."""
import importlib.util
import json
from pathlib import Path
import runpy
import sys

import numpy as np
import pytest

from digitalfly import leg_projection as graph, leg_receipt as report, leg_study, maze, mcp

ROOT = Path(__file__).resolve().parents[2]


def test_selection_and_control_inventory_without_recordings(tmp_path):
    assert len(list(report.archives(ROOT, development=True))) == 4
    targets = list(report.archives(ROOT, development=False))
    assert len(targets) == 29 and sum(len(r["sessions"]["headless-ball"]) for r, *_ in targets) == 31
    assert [sum(r["line"] == line for r, *_ in targets) for line in graph.LINES] == [5, 5, 7, 7, 5]
    dest = tmp_path / report.SELECTION
    dest.parent.mkdir(parents=True)
    selected = report.selection(ROOT)
    selected[0]["file_id"] = next(iter(report.PILOTS))
    dest.write_text(json.dumps(selected))
    with pytest.raises(ValueError, match="overlaps"):
        report.selection(tmp_path)
    with pytest.raises(ValueError, match="not installed"):
        report.saved(tmp_path)


@pytest.fixture
def pilot_study(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("leg_driver", ROOT / "scripts/confirm_legs.py")
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    monkeypatch.setattr(driver, "ROOT", tmp_path)
    files = {}
    for path in (report.MANIFEST, report.SELECTION):
        dest = tmp_path / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((ROOT / path).read_bytes())
        files[str(path)] = maze.digest(dest)
    (tmp_path / "docs").mkdir()
    folder = tmp_path / report.RUN
    folder.mkdir(parents=True)
    monkeypatch.setattr(driver, "inputs", lambda: {"files": files})
    monkeypatch.setattr(driver, "git", lambda *a: "source" if a[0] == "rev-parse" else str(report.LOCK))
    monkeypatch.setattr(leg_study, "BOOTSTRAPS", 80)
    monkeypatch.setattr(graph, "DRAWS", 3)
    n = 2 + graph.DRAWS * len(graph.FAMILIES)
    bank = {"methods": ["signed", "unsigned"], "lines": list(graph.LINES), "pools": list(graph.POOLS),
            "families": list(graph.FAMILIES), "seed": graph.SEED, "draws": graph.DRAWS,
            "prediction": np.random.default_rng(1).dirichlet([1., 2., 3.], size=(n, 2, 5)).tolist(),
            "digests": [str(i) for i in range(n)]}
    monkeypatch.setattr(graph, "compile_graph", lambda _: object())
    monkeypatch.setattr(graph, "bank", lambda _: bank)
    calls = []

    def measured(r, path, sha):
        if r["file_id"] not in report.PILOTS:
            assert (folder / "started.json").exists()
        calls.append(r["file_id"])
        sessions = {}
        for key in r["sessions"]["headless-ball"]:
            x = 1 + r["file_id"] % 5
            sessions[key] = {"previous": [[1., 2., 3.]], "before": [[1., 1., 1.]], "during": [[2., x, 3.]],
                             "camera_before": [[1., 1., 1.]], "camera_during": [[1., 2., 3.]],
                             "trace_sha256": str(r["file_id"]) + key, "used": 5}
        return dict(file_id=r["file_id"], line=r["line"], sessions=sessions, exclusions={})

    monkeypatch.setattr(report, "measure", measured)
    driver.lock(folder, "source")
    assert set(calls) == set(report.PILOTS)
    return driver, folder, calls


def test_score_once_and_verify_from_aggregate_records(pilot_study, tmp_path, monkeypatch):
    driver, folder, calls = pilot_study
    with monkeypatch.context() as ctx:
        ctx.setattr(driver, "inputs", lambda: {})
        with pytest.raises(ValueError, match="changed"):
            driver.score(folder, "score")
        assert not (folder / "started.json").exists()
    driver.score(folder, "score")
    assert len(calls) == len(set(calls)) == 33
    with pytest.raises(FileExistsError):
        driver.score(folder, "score")
    monkeypatch.setattr(sys, "argv", ["confirm_legs.py", "score"])
    with pytest.raises(ValueError, match="consumed"):
        driver.main()
    summary = report.saved(tmp_path)
    assert len(calls) == 33 and summary["sessions"] == 31
    assert sum(r["pulses"] for r in summary["rows"]) == 155
    assert "Weight permutation" in report.markdown(summary)
    path = folder / "decision.json"
    path.write_text("{}")
    with pytest.raises(ValueError, match="modified"):
        report.saved(tmp_path)


def test_same_trace_as_pilot_stops_without_retry(pilot_study, tmp_path, monkeypatch):
    driver, folder, calls = pilot_study
    original = report.measure
    first = json.loads((tmp_path / report.LOCK).read_text())["excluded"][0]

    def duplicate(*args):
        r = original(*args)
        next(iter(r["sessions"].values()))["trace_sha256"] = first
        return r

    monkeypatch.setattr(report, "measure", duplicate)
    with pytest.raises(ValueError, match="previously"):
        driver.score(folder, "score")
    assert len(calls) == 5 and (folder / "failed.json").exists()
    assert not (tmp_path / report.SEAL).exists()
    with pytest.raises(FileExistsError):
        driver.score(folder, "score")
    assert len(calls) == 5


def test_cli_modes_cannot_rescore(pilot_study, tmp_path, monkeypatch):
    assert "leg-response" in mcp.TOOLKIT_COMMANDS
    driver, folder, calls = pilot_study
    driver.score(folder, "score")
    saved, development = report.saved, report.development
    monkeypatch.setattr(report, "saved", lambda _: saved(tmp_path))
    monkeypatch.setattr(report, "development", lambda _: development(tmp_path))
    main = runpy.run_path(str(ROOT / "scripts/toolkit.py"))["main"]
    out = tmp_path / "test"
    for args, phase in [([], "confirmation"), (["--development"], "development")]:
        monkeypatch.setattr(sys, "argv", ["toolkit.py", "leg-response", *args, "--out", str(out)])
        main()
        assert json.loads(out.with_suffix(".json").read_text())["phase"] == phase
        assert "predicted_top" in out.with_suffix(".csv").read_text()
        assert "Sign shuffle" in out.with_suffix(".md").read_text()
        assert len(calls) == (33 if not args else 37)
    assert set(calls[33:]) == set(report.PILOTS)
    monkeypatch.setattr(sys, "argv", ["toolkit.py", "leg-response", "--score"])
    with pytest.raises(SystemExit):
        main()
