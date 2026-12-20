import json

import numpy as np
import pytest

from digitalfly import event_control as n


def train():
    markers = np.zeros(1401)
    markers[550:555] = markers[1150:1155] = 1
    state = (np.arange(len(markers)) % 10 < 6).astype(float)
    speed = np.full_like(markers, 8.)
    return markers, state, speed


def test_match_selects_nearest_tie_and_never_uses_future_speed():
    markers, state, speed = train()
    speed[550:560] = 6.
    data = n.match(markers, state, speed, "main")
    assert data["event"].tolist() == [550, 1150]
    assert data["reference"].tolist() == [450, 1050]
    assert data["stance"].tolist() == [1, 1]
    np.testing.assert_allclose(data["exposed"], [[8., 8., 1.]]*2)
    np.testing.assert_allclose(data["exposed"], data["comparison"])
    prior = n.match(markers, state, speed, "previous")
    assert prior["stance"].tolist() == [0, 0]


def test_matching_rejects_different_speeds_and_incomplete_cycles():
    markers, state, speed = train()
    speed[:451] = 6.
    result = n.match(markers, state, speed, "main")
    assert len(result["eligible"]) == 2
    assert result["event"].tolist() == [1150]
    markers[1150:1155] = 1.01
    assert len(n.match(markers, state, speed, "main")["event"]) == 0
    assert n.match(markers, state, speed, "crossing")["event"].tolist() == [1150]
    markers[800:805] = 1
    with pytest.raises(ValueError, match="cycles"):
        n.match(markers, state, speed, "main")
    with pytest.raises(ValueError, match="rule"):
        n.match(*train(), "missing")


def test_matched_lock_rejects_missing_fields_before_extraction(tmp_path):
    meta = json.loads(n.LOCK.read_text())
    assert len(meta["hashes"]) == len(n.RULES)*11
    with pytest.raises(ValueError, match="Refusing"):
        n.targets(tmp_path/"no-file", {}, dict(meta, source="wrong"))
