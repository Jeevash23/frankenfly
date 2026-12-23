"""Small generated Chan and Campbell tables. No real data or one-use receipts are involved."""
from dataclasses import replace
from hashlib import sha256
import importlib.util
import io
import json
from pathlib import Path
import runpy
import sys
import tarfile

import numpy as np
import pytest

from digitalfly import campbell as target, odor_archive as source, odor_portable as model
from digitalfly import odor_rank as rank, odor_study, odor_transfer as study

ROOT = Path(__file__).resolve().parents[2]


def tar(files, *, compressed=False):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz" if compressed else "w") as t:
        for key, value in files.items():
            info = tarfile.TarInfo(key)
            info.size = len(value)
            t.addfile(info, io.BytesIO(value))
    return data.getvalue()


def sample(key, seed, *, duplicate=False, missing=False, compressed=False):
    rng = np.random.default_rng(seed)
    n = 2 if key == target.EXCLUDED else 6
    labels = ["empty", *[f"S{i}" for i in range(n - 1)]]
    schedule = labels + [*labels[1:], labels[0]]
    if missing:
        schedule[-1] = schedule[-2]
    folder = f"tseries-{min(2, seed)}"
    header = ",".join(target.FIELDS) + "\n"
    files = {}
    for i, label in enumerate(schedule, 1):
        header += f"{label},8,1,1,0.5,0.26199\n"
        a = rng.normal(0., .03, size=(21, 70))
        b = io.BytesIO()
        np.savetxt(b, a, fmt="%.5f", delimiter=",")
        files[f"{folder}/tseries_data{i}.csv"] = b.getvalue()
    if duplicate:
        files[f"{folder}/tseries_data2.csv"] = files[f"{folder}/tseries_data1.csv"]
    files[f"{folder}/tseries_head.csv"] = header.encode()
    files[f"{folder}/tseries_sigpvals.csv"] = b"unavailable"
    return tar(files, compressed=compressed)


def generate(root, *, duplicate=False):
    parts = {f"fly_learning/fly_{k}.tar.gz": sample(k, i, duplicate=duplicate and i == 0)
             for i, k in enumerate((*target.IDENTITIES, target.EXCLUDED))}
    folder = root / target.CACHE
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for name, buf in [(target.SUPPLEMENT, tar(parts)), (target.PILOT, sample("pilot", 10, compressed=True))]:
        (folder / name).write_bytes(buf)
        files.append(dict(name=name, bytes=len(buf), sha256=sha256(buf).hexdigest()))
    (root / target.MANIFEST).parent.mkdir(exist_ok=True, parents=True)
    (root / target.MANIFEST).write_text(json.dumps(files))


def training(seed):
    rng = np.random.default_rng(seed)
    labels = [*rank.PANEL[:7], "oil"]
    data = {i: {o: rng.uniform(5, 15, (21, 29)) for o in labels} for i in range(2)}
    buf = io.BytesIO()
    np.savez(buf, tracedict=data, tracedict_neuropil=data, before_onset=20, after_onset=9)
    return source.Source(f"2023-01-0{seed % 7 + 1}", 1., [labels, labels], buf.getvalue())


def test_raw_and_normalized_agree_for_same_baseline_and_blank():
    t = np.arange(-20, 9)
    raw = np.full((24, 29), 100.)
    raw[:12, 21:25] = 115.
    a, x = model.measure(raw, t, raw=True)
    b, y = model.measure(raw / 100 - 1, t, raw=False)
    assert a.all() and b.all()
    np.testing.assert_allclose(x["rank"], y["rank"])
    np.testing.assert_allclose(x["detected"], [1] * 12 + [0] * 12)
    with pytest.raises(ValueError, match="tim|time"):
        model.measure(raw, t[::-1], raw=True)
    with pytest.raises(ValueError, match="cover"):
        model.measure(raw, t - 25., raw=True)
    stimuli = {str(k): (a, x) for k in range(6)}
    assert not model.panel(0, stimuli, minimum=5, need_blank=True)
    assert model.panel(0, stimuli, minimum=5, need_blank=False)


def test_earlier_predictions_independent_of_future_and_order_of_other_stimuli():
    first, second = model.source_panels(training(0))
    rows = model.matched(first, second)
    later = replace(second, ranks={k: -v for k, v in second.ranks.items()})
    swapped = replace(first, odors=(*first.odors[:-1][::-1], first.odors[-1]),
                      ranks={k: np.vstack((v[:-1][::-1], v[-1])) for k, v in first.ranks.items()})
    others = model.matched(swapped, later)
    fitted = rank.fit([rows])
    for row in rows:
        changed, = [m for m in others if m.odor == row.odor]
        assert np.allclose(changed.labels, -row.labels)
        original = rank.predictions(row, fitted)
        predicted = rank.predictions(changed, fitted)
        for k in study.MODELS:
            np.testing.assert_allclose(original[k], predicted[k], atol=1.e-12)
    altered = {k: v.copy() for k, v in first.ranks.items()}
    for v in altered.values():
        v[-1] *= -1.
    x = model.design(replace(first, ranks=altered), first.odors[0])
    np.testing.assert_array_equal(x["combined_no_blank"], rows[0].features["combined_no_blank"])
    assert not np.array_equal(x["combined"], rows[0].features["combined"])
    with pytest.raises(ValueError, match="ordered"):
        model.matched(second, first)


def test_inventory_is_inert_and_rejects_bad_panels(tmp_path, monkeypatch):
    generate(tmp_path)
    monkeypatch.setattr(target, "_numeric", lambda *a: pytest.fail("converted an optical trace"))
    recordings = target.catalog(tmp_path)
    assert tuple(recordings) == target.IDENTITIES and target.EXCLUDED not in recordings
    with pytest.raises(ValueError, match="incomplete"):
        target._recording("fake", sample("fake", 1, missing=True))
    with pytest.raises(ValueError, match="Unexpected optical"):
        target._recording("fake", tar({"../escape": b"no"}))
    generate(tmp_path, duplicate=True)
    with pytest.raises(ValueError, match="Repeated"):
        target.catalog(tmp_path)


def test_processed_time_diagnostic_and_strict_numeric_reader():
    rng = np.random.default_rng(8)
    a = rng.normal(size=(8, 30, 70))
    t = np.arange(70) * .26 - 8.
    x = target.timing(a, t)
    assert x["native"][0] < x["centered_box"][0] and not x["smooth_signature"]
    got = target._numeric(b"1.0,NA\r\n2,3\n", (2, 2))
    assert np.isnan(got[0, 1]) and got[1, 0] == 2.
    with pytest.raises(ValueError):
        target._numeric(b"1.0,inf\n", (1, 2))
    with pytest.raises(ValueError, match="Insufficient"):
        target.timing(a * 0, t)


def test_bootstrap_uses_all_references_in_each_resample(monkeypatch):
    monkeypatch.setattr(odor_study, "BOOTSTRAP", 1000)
    d = np.array([[.8, -.2, .4], [-.8, .2, -.4], [.4, .5, -.1]])
    interval, omit = study.paired(d, ["a", "a", "b"])
    assert interval == pytest.approx([-.1, 0.]) and omit == {"a": -.1, "b": 0.}
    assert study.paired(d[:, ::-1], ["a", "a", "b"])[0] == interval


@pytest.fixture
def setup(tmp_path, monkeypatch):
    generate(tmp_path)
    for path in (source.SPLIT, source.MANIFEST):
        (tmp_path / path).write_text("[]")
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("mock_transfer", ROOT / "scripts/confirm_odor_transfer.py")
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    monkeypatch.setattr(driver, "ROOT", tmp_path)
    monkeypatch.setattr(driver, "FILES", tuple(str(k) for k in (source.SPLIT, source.MANIFEST, target.MANIFEST)))
    monkeypatch.setattr(driver, "git", lambda *a: "base" if a[0] == "rev-parse" else str(study.LOCK))
    monkeypatch.setattr(rank, "DRAWS", 7)
    monkeypatch.setattr(odor_study, "BOOTSTRAP", 100)
    monkeypatch.setattr(source, "early", lambda root: {str(i): training(i) for i in range(11)})
    (tmp_path / "docs").mkdir()
    folder = tmp_path / study.RUN
    folder.mkdir(parents=True, exist_ok=True)
    original, calls = target.observed, []

    def observe(s):
        assert (folder / "started.json").is_file()
        calls.append(s.name)
        return original(s)

    monkeypatch.setattr(target, "observed", observe)
    real = study.develop

    def mock_gate(root):
        fit, report = real(root)
        report["rules"] = dict.fromkeys(report["rules"], True)
        return fit, report

    with monkeypatch.context() as patch:
        patch.setattr(study, "develop", mock_gate)
        driver.lock(folder, "base")
    assert not calls
    return driver, folder, calls


def test_one_run_and_offline_readback(setup, monkeypatch, tmp_path):
    driver, folder, calls = setup
    driver.score(folder, "test")
    assert tuple(calls) == target.IDENTITIES
    with pytest.raises(FileExistsError):
        driver.score(folder, "test")
    monkeypatch.setattr(target, "_read", lambda *a: pytest.fail("reopened validation archive"))
    report = study.saved(tmp_path)
    assert report["status"] == "fail" and len(report["rules"]) == 7
    assert report["comparisons"] == 30 and len(report["rows"]) == 6
    assert "One-sample" in study.markdown(report)
    actual = study.saved
    monkeypatch.setattr(study, "saved", lambda root: actual(tmp_path))
    original_dev = study.development
    monkeypatch.setattr(study, "development", lambda root: original_dev(tmp_path))
    cli = runpy.run_path(str(ROOT / "scripts/toolkit.py"))["main"]
    dest = tmp_path / "summary"
    for extra, stage in [([], "confirmation"), (["--development"], "development")]:
        monkeypatch.setattr(sys, "argv", ["toolkit.py", "odor-rank", "--cross-study", *extra, "--out", str(dest)])
        cli()
        output = json.loads(dest.with_suffix(".json").read_text())
        assert output["phase"] == stage and output["study"] == "cross-study"
        assert dest.with_suffix(".csv").is_file() and dest.with_suffix(".md").is_file()
    file = folder / "09042009.json"
    stored = json.loads(file.read_text())
    stored["nominal"]["scores"]["combined"]["mae"] += .01
    file.write_text(json.dumps(stored))
    with pytest.raises(ValueError, match="modified"):
        study.saved(tmp_path)
    seal = json.loads((tmp_path / study.SEAL).read_text())
    seal["sha256"]["09042009"] = sha256(file.read_bytes()).hexdigest()
    (tmp_path / study.SEAL).write_text(json.dumps(seal))
    with pytest.raises(ValueError, match="Inconsistent"):
        study.saved(tmp_path)
    assert tuple(calls) == target.IDENTITIES


def test_consumed_on_interruption(setup, monkeypatch):
    driver, folder, calls = setup
    monkeypatch.setattr(study, "summarize", lambda *a: (_ for _ in ()).throw(ValueError("interrupted")))
    with pytest.raises(ValueError, match="interrupted"):
        driver.score(folder, "test")
    assert (folder / "failed.json").exists() and tuple(calls) == target.IDENTITIES
    with pytest.raises(FileExistsError):
        driver.score(folder, "test")
    assert len(calls) == 6
