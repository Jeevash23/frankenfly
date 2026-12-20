import json
import numpy as np
import pytest

from digitalfly import social_data, social_pose as pose, social_study as study


def simulated(k, ysign=1):
    n = 600
    v = np.tile([.5, 2., 10.], n//3)
    x = np.tile([-45., 45.], n//2)
    y = np.where(v == 2, x*ysign, np.tile([45., 45., -45., -45.], n//4))
    data = dict(time=np.arange(n)*15, speed=v, inferred=v, recent=x, head=x, column=np.repeat(np.arange(3), 200),
                history=np.full(n+3*39, 20.))
    data.update({p: np.zeros_like(x) for p in pose.POINTS})
    data[pose.DYNAMIC] = np.where(data["speed"] == 2, x*.2, 0.)
    meta = dict(windows=n, day=str(k%3), frames=9000, tracks=3, split="test1")
    return (str(k), meta, data, (y, y))


def test_history_resets_every_track():
    column = np.array([0, 0, 1, 1, 1])
    parts = dict(column=column, history=np.arange(len(column)+2*39))
    seq = study.history(parts)
    assert seq[1].tolist() == list(range(40, 0, -1))
    assert seq[2].tolist() == list(range(80, 40, -1))
    with pytest.raises(ValueError, match="prefix"):
        study.history(dict(parts, history=parts["history"][:-1]))
    with pytest.raises(ValueError):
        study.history(dict(parts, column=column*2))


def test_decisions_use_video_contrasts_and_require_each_split(monkeypatch):
    monkeypatch.setattr(social_data, "SPLITS", {"test1": (6, 1)})
    result = study.score(simulated(k) for k in range(6))
    assert result["supported"] and result["lower_all"]
    assert not result["scale_passed"] and not result["spread_lower"]
    g = result["groups"]["test1"]
    assert g["videos"] == 6 and g["tracks"] == 18 and g["windows"] == 3600
    effect = g["checks"]["main"]
    assert effect["contrasts"]["quiet"]["sign_p"] == pytest.approx(1/64)
    assert effect["day_contrasts"]["quiet"]["sign_p"] == pytest.approx(.125)
    assert g["differences"][pose.ZERO]["wins"] == 6
    result.update(source="synthetic", assumptions="test")
    assert "6 videos" in study.markdown(result) and "missed" in study.markdown(result)
    json.dumps(result, allow_nan=False)
    with pytest.raises(ValueError, match="Incomplete"):
        study.score([simulated(0)])
    with pytest.raises(ValueError, match="duplicate"):
        study.score([simulated(0), simulated(0)])
    monkeypatch.setattr(social_data, "SPLITS", {"test1": (6, 1), "test2": (6, 1)})
    items = [simulated(i) for i in range(6)]
    for i in range(6, 12):
        record = simulated(i, -1)
        record[1]["split"] = "test2"
        items.append(record)
    result = study.score(items)
    assert not result["lower_all"] and not result["supported"]
    assert result["groups"]["test1"]["lower_all"] and result["groups"]["test1"]["supported"]
