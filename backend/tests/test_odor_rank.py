"""These checks use invented paired optical signals. No archived observations."""
from dataclasses import replace
from io import BytesIO

import numpy as np
import pytest

from digitalfly import _odor_arrays as arrays, odor_archive as archive, odor_rank as rank
from digitalfly import odor_study as study


def signals(seed=1):
    rng = np.random.default_rng(seed)
    panels = {k: {} for k in range(2)}
    rings = {k: {} for k in range(2)}
    for i in panels:
        for o in rank.PANEL[:8]:
            panels[i][o] = rng.uniform(10., 20., size=(25, 29))
            rings[i][o] = rng.uniform(5., 20., size=(25, 29))
    return panels, rings


def source(*, frames=9, seed=1):
    soma, annulus = signals(seed)
    buf = BytesIO()
    np.savez(buf, tracedict=soma, tracedict_neuropil=annulus, before_onset=20, after_onset=frames)
    return archive.Source("2023-09-03", .98, [list(row) for row in soma.values()], buf.getvalue())


def test_exact_archive_and_schema(monkeypatch):
    item = source()
    header = item.header()
    assert header["cells"] == 25 and header["sessions"] == 2 and header["presentations"] == 16
    a, b = arrays.decode(item.blob, item.panels)
    assert np.array_equal(a[1, "EA"], signals()[0][1]["EA"])
    assert np.array_equal(b[0, "MP"], signals()[1][0]["MP"])
    with pytest.raises(ValueError, match="Odor order"):
        arrays.decode(item.blob, [list(reversed(row)) for row in item.panels])
    with pytest.raises(ValueError, match="onset"):
        source(frames=8).header()
    with pytest.raises(ValueError, match="Unexpected file size"):
        arrays.decode(b"", [])
    raw = BytesIO()
    np.save(raw, {0: {"EA": np.ones((4, 29))}, 1: {"EA": np.ones((4, 29))}})
    invalid = raw.getvalue().replace(b"_reconstruct", b"_not_an_item")
    with pytest.raises(ValueError, match="Unexpected"):
        arrays._blocks(invalid, [["EA"], ["EA"]], 29)
    with pytest.raises(ValueError, match="Trailing"):
        arrays._blocks(raw.getvalue() + b"junk", [["EA"], ["EA"]], 29)
    monkeypatch.setattr(np, "frombuffer", lambda *a, **k: pytest.fail("decoded numeric trace"))
    assert arrays._blocks(raw.getvalue(), [["EA"], ["EA"]], 29, schema=True)[1, "EA"] == (4, 29)


def test_pre_and_post_guard_and_ties():
    a = np.full((3, 29), 50.)
    b = np.full_like(a, 20.)
    a[:, 16:21] = b[:, 16:21] = 10000
    a[:, 21:26] = 75.
    b[:, 21:26] = 24.
    a[1, 21:24] = np.nan
    b[2, :10] = np.nan
    ok, x = rank._measure(a, b, rate=1)
    assert ok.tolist() == [True, False, False]
    assert x["cell"][0] == pytest.approx(.5)
    assert x["contrast"][0] == pytest.approx(.36)
    assert x["baseline"][0] == 50.
    # The separate paper-like comparator includes onset in the baseline and response.
    onset = 10000 / a[0, :21].mean() - 1 - .7 * (10000 / b[0, :21].mean() - 1)
    assert x["rectified"][0] == pytest.approx(onset / 5)
    np.testing.assert_allclose(rank.fractional_ranks([[1, 1, 3, 4]]), [[-.25, -.25, .125, .375]])
    with pytest.raises(ValueError):
        rank.fractional_ranks([[np.nan]])


def test_presentation_filters_and_fingerprints():
    item = source()
    item.stimuli[0].append("EA")
    rec, pairs = archive.measure("all0", item)
    assert rec["excluded"] is None and len(pairs["cell"]) == 7
    assert "EA" not in [r.odor for r in pairs["cell"]]
    seen = set()
    archive.check_unique(rec, seen)
    with pytest.raises(ValueError, match="Repeated pair"):
        archive.check_unique(rec, seen)
    item.stimuli[0].append("PA")
    rec, pairs = archive.measure("all0", item)
    assert rec["excluded"] and not pairs
    a, b = arrays.decode(item.blob, item.panels)
    with pytest.raises(ValueError, match="Unpaired"):
        rank.blocks(a, {}, rate=1.)
    with pytest.raises(ValueError, match="rate"):
        rank.blocks(a, b, rate=8.)


def test_later_measurements_and_missing_regions_cannot_change_earlier_ranks_or_predictions():
    item = source()
    a, b = arrays.decode(item.blob, item.panels)
    first, later = rank.blocks(a, b, rate=1.)[0]
    initial = rank.examples(first, later, "cell")
    perturbed = {tag: v.copy() for tag, v in a.items()}
    for (index, _), value in perturbed.items():
        if index == 1:
            value[1] = np.nan
            value[3:, 21:26] = value[3:, 21:26][::-1]
    changed = rank.blocks(perturbed, b, rate=1.)[0]
    rows = rank.examples(*changed, "cell")
    model = rank.fit([initial])
    assert len(rows[0].labels) == 24 and 1 not in rows[0].observed
    assert not np.allclose(initial[0].labels[rows[0].observed], rows[0].labels)
    for left, right in zip(initial, rows, strict=True):
        p, q = rank.predictions(left, model), rank.predictions(right, model)
        for name in study.MODELS:
            np.testing.assert_array_equal(p[name], q[name])
    with pytest.raises(ValueError, match="order"):
        rank.examples(later, first, "cell")
    with pytest.raises(ValueError, match="response"):
        rank.examples(first, later, "other")
    with pytest.raises(ValueError):
        rank.fit([rows[:1]])


def test_feature_boundaries_and_controls():
    item = source()
    a, b = arrays.decode(item.blob, item.panels)
    first, later = rank.blocks(a, b, rate=1.)[0]
    original = rank._design(first, "EA", "cell")
    for sl, retained, affected in ((slice(1, None), "specific", "general"), (0, "general", "specific")):
        changed = {k: v.copy() for k, v in first.ranks.items()}
        for key in ("cell", "peak", "tail", "rectified", "f21", "f22", "f23", "f24", "f25"):
            changed[key][sl] *= -1
        x = rank._design(replace(first, ranks=changed), "EA", "cell")
        np.testing.assert_array_equal(x[retained], original[retained])
        assert not np.array_equal(x[affected], original[affected])
    values = np.arange(25)
    draws = rank._permute(values, values, np.random.default_rng(3), 11)
    for shuffled in draws:
        np.testing.assert_array_equal(np.sort(shuffled), values)
        np.testing.assert_array_equal(shuffled // 5, values // 5)
    rows = rank.examples(first, later, "cell")
    model = rank.fit([rows])
    result = rank.evaluate(rows, model, index=0, draws=7)
    assert rank.evaluate(rows, model, index=0, draws=7) == result
    assert len(result["control_rmse"]["break_same"]) == 7
    assert result["scores"]["zero"]["mae"] == pytest.approx(
        np.mean([np.abs(row.labels).mean() for row in rows]))
    assert result["scores"]["zero"]["spearman"] == 0.


def test_cluster_bootstrap_reselects_stronger_comparator_and_keeps_tied_dates():
    deltas = np.array([[.01, -.01], [-.01, .01], [.04, .02]])
    interval, omit, signs = study._paired(deltas, ["A", "A", "B"])
    np.testing.assert_allclose(interval, [0., .02])
    assert omit == {"A": .02, "B": 0.} and signs == {"specific": .5, "general": .5}
    assert study._paired(deltas[:, ::-1], ["A", "A", "B"])[0] == interval
    assert study._paired(deltas[:2], ["A", "B"])[0] == [-.01, 0.]


def test_all_seven_checks_and_inconclusive_coverage():
    raw = {"models": {k: {"rmse": .28, "mae": .23} for k in study.MODELS},
           "gain": .001, "interval": [.0001, .003], "wins": {"specific": 6, "general": 8},
           "controls": {k: {"rank_p": .05} for k in study.CONTROLS}}
    raw["models"]["combined"] = {"rmse": .27, "mae": .22}
    assert list(study.decision(raw, {"gain": .0001}, 9).values()) == [True] * 7
    raw.update(gain=.0009999, interval=[0., .002])
    raw["wins"]["specific"] = 5
    raw["models"]["general"]["mae"] = .22
    raw["models"]["repeat"]["rmse"] = .27
    raw["controls"]["break_other"]["rank_p"] = .051
    assert list(study.decision(raw, {"gain": 0.}, 9).values()) == [False] * 7
    records = [{"fly": str(i), "notes": [], "excluded": "test"} for i in range(9)]
    assert study.summarize(records)["status"] == "inconclusive"
    with pytest.raises(ValueError):
        study.summarize(records[1:])
