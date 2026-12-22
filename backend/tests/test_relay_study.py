"""One-use anatomical scoring on synthetic arrays. The real MaleCNS edge table is never opened."""
import importlib.util
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from digitalfly import maze, mcp, relay_data as data, relay_model as model, relay_score as score, relay_study as study

ROOT = Path(__file__).resolve().parents[2]


def toy(mirror=False, draws=None):
    names = data.labels(ROOT)[1]
    shape = (len(names), 2 if mirror else 1, 6)
    support = np.full((len(names), 2), 20, dtype=np.int64)
    count = draws or (model.PILOT_DRAWS if mirror else model.DRAWS)
    y = np.zeros(shape)
    y[..., :2] = [.2, -.2]
    target = {"profile": y, "restricted_profile": y.copy(), "support": support}
    bank = {"names": np.array(names), "source_support": support.copy(), "scale": np.array(1.),
            "raw": y.copy(), "measured": y.copy(), "no_glutamate": y.copy()}
    for key in model.REFERENCES:
        bank[key] = np.zeros(shape)
    for key in model.FAMILIES:
        bank[key] = np.zeros((count, *shape))
    return bank, target, names


def test_exact_formula_all_controls_and_ties_count_against_the_model():
    bank, y, names = toy()
    out = score.compare(bank, y, names)
    assert out["status"] == "passed" and out["both"] == 71
    assert out["gain"] == pytest.approx([(.08 / 6)**.5, .4 / 6])
    assert all(f["holm"] == pytest.approx(.016) for f in out["families"].values())
    bank["degree"][:] = y["profile"]
    bank["unsigned"] = y["profile"]
    out = score.compare(bank, y, names)
    assert out["families"]["degree"]["wins"] == [499, 499]
    assert out["status"] == "failed" and not out["checks"]["references"] and not out["checks"]["shuffles"]
    assert out["best"] == ["unsigned", "unsigned"]
    assert len(score.csv_rows(out)) == 71 * 6


def test_different_winners_per_error_and_no_deletion_of_a_weak_type():
    bank, y, names = toy()
    noisy = y["profile"].copy()
    noisy[..., 2:4] = [.075, -.075]
    flat = y["profile"].copy()
    flat[..., ::2] += .04
    flat[..., 1::2] -= .04
    bank.update(binary=noisy, counts=flat)
    y["support"][:12, 0] = 0
    r = score.compare(bank, y, names)
    assert r["supported"] == 59 and len(r["rows"]) == 71 and not r["checks"]["coverage"]
    assert r["best"] == ["counts", "binary"] and r["status"] == "failed"
    assert score._holm({"x": .035, "y": .01, "z": .85}) == pytest.approx({"y": .03, "x": .07, "z": .85})


def test_no_missing_shuffle_or_mislabeled_rows_and_no_positives_on_empty_profiles():
    bank, y, names = toy(mirror=True)
    assert score.compare(bank, y, names, mirror=True)["status"] == "exploratory"
    with pytest.raises(ValueError, match="identity|order"):
        score.compare(bank, y, names[::-1], mirror=True)
    bank["sign"][0, 1, 0, 1] = np.nan
    with pytest.raises(ValueError, match="incomplete"):
        score.compare(bank, y, names, mirror=True)
    bank["sign"][:] = 0
    bank["raw"][:] = 0
    bank["measured"][:] = 0
    y["profile"][:] = 0
    result = score.compare(bank, y, names, mirror=True)
    assert not result["checks"]["margin"] and result["both"] == 0
    assert len(score.csv_rows(result)) == 71 * 6 * 2
    bank["target"] = bank["target"][:-1]
    with pytest.raises(ValueError, match="incomplete"):
        score.compare(bank, y, names, mirror=True)


@pytest.fixture
def driver(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("relay_driver", ROOT / "scripts/confirm_relay.py")
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    monkeypatch.setattr(run, "ROOT", tmp_path)
    folder = tmp_path / study.RUN
    folder.mkdir(parents=True)
    files = {}
    for path in (study.PLAN, data.MALE, data.BANC, data.PANEL):
        f = tmp_path / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes((ROOT / path).read_bytes() if path == data.PANEL else b"{}")
        files[str(path)] = maze.digest(f)
    monkeypatch.setattr(run, "inputs", lambda: {"files": files})
    monkeypatch.setattr(run, "git", lambda *a: {"rev-parse": "base", "status": ""}.get(a[0], str(study.LOCK)))
    bank, target, names = toy()
    early, mirror, _ = toy(True, model.DRAWS)
    paths = SimpleNamespace(names=names, pool=np.arange(6), transmitter=np.ones(4), first=np.empty((0, 4)),
                            second=np.empty((0, 4)))
    calls = []

    def once(root):
        assert root == tmp_path and (folder / "started.json").is_file()
        calls.append("reserved")
        return paths, {}

    monkeypatch.setattr(data, "_reserved", once)
    monkeypatch.setattr(model, "targets", lambda p, **kwargs: mirror if kwargs["mirror"] else target)
    with monkeypatch.context() as patches:
        patches.setattr(data, "development", lambda root: paths)
        patches.setattr(data, "_paths", lambda *args: {})
        patches.setattr(model, "prepare", lambda *args, **kwargs: (early, bank))
        run.lock(folder, "base")
    assert not calls

    def forbidden(*args, **kwargs):
        raise AssertionError("No refitting or reading a raw graph from the saved report.")

    monkeypatch.setattr(model, "prepare", forbidden)
    monkeypatch.setattr(data, "development", forbidden)
    return run, folder, calls


def test_one_use_and_public_interfaces_are_read_only(driver, tmp_path, monkeypatch):
    run, folder, calls = driver
    run.score(folder, "base")
    with pytest.raises(FileExistsError):
        run.score(folder, "base")
    assert calls == ["reserved"]
    assert study.saved(tmp_path)["status"] == "passed"
    assert "relay-map" in mcp.WRITES_OUT
    with monkeypatch.context() as patch:
        main = runpy.run_path(str(ROOT / "scripts/toolkit.py"))["main"]
        patch.setitem(main.__globals__, "ROOT", tmp_path)
        patch.setattr(sys, "argv", ["toolkit.py", "relay-map", "--out", str(tmp_path / "demo")])
        main()
        assert len((tmp_path / "demo.csv").read_text().splitlines()) == 427
        assert json.loads((tmp_path / "demo.json").read_text())["status"] == "passed"
        patch.setattr(sys, "argv", ["toolkit.py", "relay-map", "--score"])
        with pytest.raises(SystemExit):
            main()
    assert calls == ["reserved"]
    (folder / "decision.json").write_text("{}")
    with pytest.raises(ValueError, match="changed"):
        study.saved(tmp_path)


def test_malformed_bank_cannot_expose_the_other_graph(driver):
    run, folder, calls = driver
    with (folder / "bank.npz").open("ab") as f:
        f.write(b"x")
    with pytest.raises(ValueError, match="changed"):
        run.score(folder, "base")
    assert calls == [] and not (folder / "started.json").exists()


def test_a_read_failure_consumes_the_graph(driver, tmp_path, monkeypatch):
    run, folder, calls = driver

    def unreadable(root):
        calls.append("broken")
        raise ValueError("test broken")

    monkeypatch.setattr(data, "_reserved", unreadable)
    with pytest.raises(ValueError, match="test broken"):
        run.score(folder, "base")
    assert (folder / "started.json").exists() and (folder / "failed.json").exists()
    with pytest.raises(FileExistsError):
        run.score(folder, "base")
    assert calls == ["broken"] and not (tmp_path / study.SEAL).exists()
    with pytest.raises(ValueError, match="No sealed"):
        study.saved(tmp_path)

def test_influence_against_counts_is_descriptive_and_checks_its_inputs():
    from digitalfly import relay_review as review

    bank, y, names = toy()
    bank["counts"] = y["profile"] * .6
    bank["counts"][0] = -y["profile"][0]
    report = score.compare(bank, y, names)
    captured = json.dumps(report)
    extra = review.details(report, bank, y["profile"])
    assert extra["scope"] == "post_decision" and extra["wins"] == [71, 71] and extra["both"] == 71
    assert extra["drop"]["5"] == pytest.approx([(.08 / 6)**.5 * .4, .4 / 6 * .4])
    assert json.dumps(report) == captured
    assert "after the decision" in review.markdown({**report, "review": extra})
    assert review.details(dict(report, phase="development"), bank, y["profile"]) is None
    bank["counts"][3] = y["profile"][3]
    with pytest.raises(ValueError, match="errors"):
        review.details(report, bank, y["profile"])
