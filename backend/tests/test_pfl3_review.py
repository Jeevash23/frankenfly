"""Interpret a locked decision using aggregate errors only."""
import copy
import pytest

from digitalfly import pfl3_archive as archive, pfl3_context as context
from digitalfly import pfl3_review as review, pfl3_stats as stats


def samples():
    rows = []
    for name, fly in archive.SESSIONS.items():
        if fly in archive.RESERVED:
            sums = dict.fromkeys(context.METHODS, [160., 30.])
            sums.update(bilateral=[90., 20.], motion_10=[62.5, 22.5], motion_20=[122.5, 15.],
                        motion_18=[62.5, 23.], both_long=[10., 7.])
            rows.append({"fly": fly, "n": 10, "session": name, "parts": {}, "sums": sums})
    return rows


def test_different_settings_can_defeat_a_candidate_without_one_beating_both():
    rows = samples()
    locked = stats.summarize(rows)
    original = copy.deepcopy(locked)
    view = review.tradeoff(rows, locked)
    assert locked == original
    assert locked["status"] == "failed" and not locked["checks"]["strongest"]
    assert view["lower_both"] == 0
    assert (view["lower_rmse"], view["lower_mae"]) == (2, 1)
    assert [x["method"] for x in view["frontier"]] == ["motion_10", "motion_20"]
    assert view["frontier"][0]["rmse"] == 2.5
    assert "0 achieved both" in review.markdown(dict(locked, tradeoff=view))
    assert "traded off" not in review.markdown(locked)
    rows[0]["sums"]["motion_10"] = [160., 30.]
    with pytest.raises(ValueError, match="disagree"):
        review.tradeoff(rows, locked)


def test_ties_have_one_representative_and_diagnostics_stay_outside_the_controls():
    rows = samples()
    for r in rows:
        r["sums"]["motion_18"] = r["sums"]["motion_10"] = [40., 15.]
    locked = stats.summarize(rows)
    view = review.tradeoff(rows, locked)
    assert view["lower_both"] == 2
    assert len(view["frontier"]) == 1
    assert view["frontier"][0]["method"] == "motion_10"
    assert all(r["sums"]["both_long"][0] < r["sums"]["motion_10"][0] for r in rows)


def test_missing_session_never_displays_a_frontier(tmp_path, monkeypatch):
    locked = {"excluded": {"one": "clock"}, "status": "inconclusive"}
    monkeypatch.setattr(review.study, "saved", lambda root: locked)
    assert review.saved(tmp_path) == locked
