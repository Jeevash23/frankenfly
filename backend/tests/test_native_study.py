import json

import numpy as np
import pytest

from digitalfly import native_data as data, native_response as model, native_study as study


def sample(fly, trial, length, level):
    issued = {k: np.zeros(length) for k in model.POINTS}
    issued[model.DYNAMIC] += 12.
    issued.update({k: np.ones(length) for k in model.SPREADS})
    issued.update(history=np.zeros((length, 20)), age=np.full(length, .08))
    recent = np.zeros(length)
    response = recent+level
    return (fly+"-"+trial, dict(fly=fly, trial=trial, windows=length, frames=500), issued,
            dict(future=response, recent=recent, frames=response), None)


def test_paired_counts_and_holm_keep_the_inference_at_fly_level():
    rows = [dict(score={"method": dict(a=0., b=.1), "zero": dict(a=1., b=.2), "other": dict(a=1., b=.2)})
            for _ in range(5)]
    both = study.paired(rows, "score", "method", ("zero", "other"), ("a", "b"), adjust=True)
    assert both["zero"]["a"]["sign_p_holm"] == .125
    assert both["other"]["a"]["leave_one_out"] == [-1., -1.]
    assert both["other"]["wins"] == 5
    rows[2] = dict(score={"method": dict(a=1., b=.1), "zero": dict(a=1., b=.2)})
    tied = study.paired(rows, "score", "method", ("zero",), ("a", "b"))
    assert tied["zero"]["a"]["non_ties"] == 4 and tied["zero"]["wins"] == 4


def test_scoring_averages_without_weighting_long_recordings(monkeypatch):
    monkeypatch.setattr(data, "FLIES", ("f", "g"))
    monkeypatch.setattr(data, "SESSIONS", ("x", "y"))
    stream = [sample("f", "x", 8, 15.), sample("f", "y", 12, 18.),
              sample("g", "x", 9, 24.), sample("g", "y", 100, 27.)]
    report = study.score(stream)
    assert report["records"]["f-x"]["camera_frames"] == 500
    assert model.DYNAMIC in report["records"]["f-x"]["frames"]
    assert report["subjects"] == 2 and report["trials"] == 4 and report["windows"] == 129
    assert report["averages"][model.ZERO]["mae"] == 21.
    assert report["averages"][model.DYNAMIC]["mae"] == 9.
    assert report["flies"]["g"]["point"][model.DYNAMIC]["mae"] == 13.5
    assert report["lower_all"] and not report["spread_lower"]
    assert not report["scale_passed"]
    assert report["bands"]["moving"] == dict(units=0, windows=0, ranges={})
    assert report["bands"]["quiet"]["windows"] == report["windows"]
    assert report["gain_only"]["brier"]["sign_p"] == 1.
    assert json.dumps(report, allow_nan=False)
    assert "Brier" in study.markdown(dict(report, source="test", assumptions="toy"))
    with pytest.raises(ValueError, match="complete grid"):
        study.score(stream[:-1])
    with pytest.raises(ValueError, match="Repeated"):
        study.score(stream[:1]*2)
    stream[0][2][model.DYNAMIC][0] = np.nan
    with pytest.raises(ValueError, match="finite"):
        study.score(stream)
