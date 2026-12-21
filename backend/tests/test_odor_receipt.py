"""One-use driver and public toolkit against a synthetic, split-by-year release."""
import importlib.util
import io
import json
from pathlib import Path
import runpy
import sys
import tarfile

import numpy as np
import pytest

from digitalfly import maze, mcp, odor_archive as archive, odor_rank as rank
from digitalfly import odor_receipt as report, odor_study as study

ROOT = Path(__file__).resolve().parents[2]


def pack(path, data):
    with tarfile.open(path, "w:xz", preset=0) as t:
        for name, buf in data.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(buf)
            t.addfile(entry, io.BytesIO(buf))
    return {"name": path.name, "bytes": path.stat().st_size, "sha256": maze.digest(path)}


def synthetic_release(root):
    (root / archive.SPLIT).parent.mkdir(parents=True)
    (root / archive.SPLIT).write_bytes((ROOT / archive.SPLIT).read_bytes())
    cache = root / archive.CACHE
    cache.mkdir(parents=True)
    meta = {"odors": {"index": list(range(12)), "acronym": rank.PANEL,
                      "food": [0, 1, 2, 3], "mating": [4, 5, 6, 7], "danger": [8, 9, 10, 11]}}
    traces = {}
    rng = np.random.default_rng(17)
    for phase, keys in archive.partition(root).items():
        for j, key in enumerate(keys):
            day = (230101 if phase == "development" else 250101) + j % 7
            item = {"frame_rate": [1.], "trials": []}
            soma, ring = {}, {}
            for i in range(2):
                tag = f"{day}_{key}_{i}"
                item["trials"].append({"signal_fname": tag, "structure_fname": tag + "a",
                                       "odors": list(range(7)), "odor_start_frames": list(range(7))})
                for panel in (soma, ring):
                    panel[i] = {o: rng.uniform(20., 30., (20, 29)) for o in rank.PANEL[:7]}
            meta[key] = item
            b = io.BytesIO()
            np.savez(b, tracedict=soma, tracedict_neuropil=ring, before_onset=20, after_onset=9)
            traces[f"traces/{key}/traces.npz"] = b.getvalue()
    manifest = [pack(cache / "code.tar.xz", {"code/metadata.json": json.dumps(meta).encode()}),
                pack(cache / "traces.tar.xz", traces)]
    (root / archive.MANIFEST).write_text(json.dumps(manifest))


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("odor_driver", ROOT / "scripts/confirm_odor.py")
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    monkeypatch.setattr(driver, "ROOT", tmp_path)
    monkeypatch.setattr(driver, "FILES", (str(archive.MANIFEST), str(archive.SPLIT)))
    monkeypatch.setattr(driver, "git", lambda *a: "source" if a[0] == "rev-parse" else str(report.LOCK))
    monkeypatch.setattr(rank, "DRAWS", 5)
    monkeypatch.setattr(study, "BOOTSTRAP", 40)
    synthetic_release(tmp_path)
    (tmp_path / "docs").mkdir()
    folder = tmp_path / report.RUN
    folder.mkdir(parents=True)
    calls = []
    original = archive.measure
    parts = archive.partition(tmp_path)

    def tracked(key, source):
        if key in parts["reserved"]:
            assert (folder / "started.json").is_file()
        calls.append(key)
        return original(key, source)

    monkeypatch.setattr(archive, "measure", tracked)
    # Inventory and model fits are real. Simulated data have no lead, so allow only
    # the synthetic pilot gate to pass to exercise all subsequent failure paths.
    with monkeypatch.context() as patch:
        patch.setattr(study, "decision", lambda *a: dict.fromkeys(report.RULES, True))
        driver.lock(folder, "source")
    assert calls == parts["development"]
    return driver, folder, calls, parts


def test_driver_access_and_independent_verification(fixture, tmp_path, monkeypatch):
    driver, folder, calls, parts = fixture
    driver.score(folder, "score")
    assert calls == parts["development"] + parts["reserved"]
    with pytest.raises(FileExistsError):
        driver.score(folder, "score")
    assert len(calls) == 20
    monkeypatch.setattr(archive, "_sources", lambda *_: pytest.fail("reopened optical archive"))
    result = report.saved(tmp_path)
    assert result["status"] == "fail" and result["flies"] == 9 and result["dates"] == 7
    assert "Other odors" in report.markdown(result)
    path = folder / "all3.json"
    record = json.loads(path.read_text())
    record["channels"]["cell"]["scores"]["combined"]["mae"] += .01
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="modified"):
        report.saved(tmp_path)
    seal = json.loads((tmp_path / report.SEAL).read_text())
    seal["sha256"]["all3"] = maze.digest(path)
    (tmp_path / report.SEAL).write_text(json.dumps(seal))
    with pytest.raises(ValueError, match="disagree"):
        report.saved(tmp_path)


def test_repeated_data_consumes_attempt(fixture, tmp_path, monkeypatch):
    driver, folder, calls, parts = fixture
    initial = archive.measure
    fingerprint = json.loads((tmp_path / report.LOCK).read_text())["excluded"][0]

    def duplicate(key, source):
        row, pairs = initial(key, source)
        row["fingerprints"][0] = fingerprint
        return row, pairs

    monkeypatch.setattr(archive, "measure", duplicate)
    with pytest.raises(ValueError, match="Repeated pair"):
        driver.score(folder, "score")
    assert calls == parts["development"] + parts["reserved"][:1]
    assert (folder / "failed.json").exists() and not (tmp_path / report.SEAL).exists()
    with pytest.raises(FileExistsError):
        driver.score(folder, "score")
    with pytest.raises(ValueError, match="unavailable"):
        report.saved(tmp_path)


def test_changed_split_digests_and_fit_prevent_access(fixture, tmp_path):
    driver, folder, calls, parts = fixture
    fit = folder / "fit.json"
    fit.write_text("[]")
    with pytest.raises(ValueError, match="Locked inputs"):
        driver.score(folder, "score")
    path = tmp_path / archive.CACHE / "code.tar.xz"
    path.write_bytes(b"fake")
    with pytest.raises(ValueError, match="size"):
        driver.score(folder, "score")
    assert calls == parts["development"] and not (folder / "started.json").exists()
    parts["reserved"][0] = parts["development"][0]
    (tmp_path / archive.SPLIT).write_text(json.dumps(parts))
    with pytest.raises(ValueError, match="overlapping"):
        archive.partition(tmp_path)


def test_cli_has_no_score_mode(fixture, tmp_path, monkeypatch):
    assert "odor-rank" in mcp.TOOLKIT_COMMANDS
    driver, folder, calls, parts = fixture
    driver.score(folder, "score")
    saved, development = report.saved, report.development
    monkeypatch.setattr(report, "saved", lambda _: saved(tmp_path))
    monkeypatch.setattr(report, "development", lambda _: development(tmp_path))
    main = runpy.run_path(str(ROOT / "scripts/toolkit.py"))["main"]
    out = tmp_path / "example"
    for args, phase in [([], "confirmation"), (["--development"], "development")]:
        monkeypatch.setattr(sys, "argv", ["toolkit.py", "odor-rank", *args, "--out", str(out)])
        main()
        result = json.loads(out.with_suffix(".json").read_text())
        assert result["phase"] == phase and result["rows"]
        assert "Repeat responses" in out.with_suffix(".md").read_text()
        assert "region_pairs" in out.with_suffix(".csv").read_text()
    assert calls == parts["development"] + parts["reserved"] + parts["development"]
    monkeypatch.setattr(sys, "argv", ["toolkit.py", "odor-rank", "--score"])
    with pytest.raises(SystemExit):
        main()
