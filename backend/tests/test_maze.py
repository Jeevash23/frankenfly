"""Forecast timing and matching checks. These tests never load confirmation recordings."""
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from scipy.io import savemat

from digitalfly import maze


def paths(n=160, seed=0):
    """Synthetic data in the published cell layout. Geometry is known."""
    arms = np.array([[-.5, -.866025], [1., 0.], [-.5, .866025]])
    rng = np.random.default_rng(seed)
    a = np.empty((n, 4), object)
    now, i = 17, 0
    for j in range(n):
        label = rng.integers(2)
        dest = (i + 1 - 2 * label) % 3
        along = np.concatenate([np.linspace(1., 1.6, 14), np.linspace(1.6, 0, 24)])
        p = arms[i]
        xy = along[:, None] * p + rng.normal(0, .025, (len(along), 1)) * [-p[1], p[0]]
        xy = np.vstack((xy, np.linspace(0., 1., 16)[:, None] * arms[dest]))
        a[j] = [xy[:, :1], xy[:, 1:], np.array([[now]]), np.array([[label]])]
        now += len(xy)
        i = dest
    return a


@pytest.fixture(scope="module")
def records():
    return maze.extract(np.stack([paths(seed=i) for i in range(9)]))[0]


def test_prefix_and_predictions_ignore_changed_destination_and_future(records):
    row = paths()
    j = 122
    h = maze._history(row, Counter())
    stop, prefix = h.features(j, *row[j, :2])
    assert 15 < stop < len(row[j, 0]) - 1
    model = maze.train(records[1:])
    # Replace all remaining coordinates with an unrelated exit, reverse its supplied
    # label and corrupt the next track. The *current* input and prediction must agree.
    i = h.starts[j]
    alt = (i + h.turns[j]) % 3
    xy = np.column_stack((row[j, 0], row[j, 1]))
    xy[stop + 1:] = h.geometry.origin + h.geometry.arms[alt]
    row[j, 0], row[j, 1], row[j, 3] = xy[:, 0], xy[:, 1], 1 - row[j, 3]
    row[j + 1, 0][:] = np.nan
    changed = maze._history(row, Counter())
    assert changed.turns[j] == -h.turns[j]
    end, new = changed.features(j, *row[j, :2])
    assert end == stop
    np.testing.assert_array_equal(prefix, new)
    pred = maze.predict(np.array([prefix, new]), "updated", model)
    assert np.isfinite(pred).all() and pred[0] == pred[1]


def test_count_has_ten_choice_gap_and_matches_direct_tally():
    row = paths()
    h = maze._history(row, Counter())
    j = 151
    _, x = h.features(j, *row[j, :2])
    i = h.starts[j]
    previous = h.destinations[:j - 10]
    diff = sum(previous == (i - 1) % 3) - sum(previous == (i + 1) % 3)
    assert x[-2] == pytest.approx(diff / (j - 10 + 36))
    h.counts[j - 9:, :] = 0
    _, next_x = h.features(j, *row[j, :2])
    assert next_x[-2] == x[-2]


def test_layout_short_discontinuity_geometry_and_duplicate_guards():
    with pytest.raises(ValueError, match="cell"):
        maze.extract(np.zeros((3, 4)))
    assert maze.locate(np.zeros((80, 2))) is None
    partial = paths()
    partial[100, 0] = np.empty(0)
    repeated = paths(seed=1)
    bad = paths(seed=2)
    bad[150, 2] = bad[145, 2]
    a = np.stack([partial, repeated, repeated, bad])
    rs, counts = maze.extract(a)
    assert len(rs) == 1
    assert counts["short_or_incomplete"] == counts["duplicate"] == counts["bad_frames"] == 1
    assert "label_disagreement" not in counts
    assert not maze.extract(a, seen={rs[0].fingerprint})[0]
    altered = paths()
    altered[125, 2] = altered[125, 2] + 1
    h = maze._history(altered, Counter())
    assert h.features(125, *altered[125, :2]) is None
    assert h.features(137, *altered[137, :2]) is not None


def test_nan_before_crossing_removed_but_bad_labels_are_counted():
    a = paths()
    a[123, 0][7] = np.nan
    a[124, 3] = 1 - a[124, 3]
    a[125, 3] = np.array([[8]])
    rs, counts = maze.extract(a[None])
    assert counts["no_valid_prefix"] == counts["label_disagreement"] == counts["invalid_label"] == 1
    assert len(rs[0].labels) == 58
    assert rs[0].features.shape[0] == 58 and (rs[0].remaining > 0).all()


def test_mat_digest_and_distinct_layouts(tmp_path: Path):
    path = tmp_path / "source.mat"
    savemat(path, {"Turncell_L": paths()[None]})
    with pytest.raises(ValueError, match="integrity"):
        maze.load(path, "bad")
    assert len(maze.load(path, maze.digest(path))[0]) == 1
    savemat(path, {"Turncell": np.zeros((3, 3, 4))})
    with pytest.raises(ValueError, match="layout"):
        maze.load(path, maze.digest(path))


def test_matched_scores_and_nonoverlapping_feature_sets(records):
    assert len(records) == 9
    with pytest.raises(ValueError, match="few"):
        maze.train(records[:1])
    fit = maze.train(records[:6])
    x = records[-1].features
    altered = x.copy()
    altered[:, -2] += 1
    for model in ("reference", "position", "same_arm"):
        assert np.array_equal(maze.predict(x, model, fit), maze.predict(altered, model, fit))
    assert not np.array_equal(maze.predict(x, "updated", fit), maze.predict(altered, "updated", fit))
    row = maze.evaluate(records[7], fit)
    all_rows = maze.evaluate_all(records[7:], fit)
    assert all_rows[0].pop("donor_loss") > 0 and row == all_rows[0]
    assert row["gain"] == row["reference_loss"] - row["updated_loss"]
    assert np.isfinite(row["gain"])
    assert maze.metrics(np.array([-1, 1]), np.zeros(2)) == pytest.approx((np.log(2), .25, .5))
    assert [r["row"] for r in maze.cross_validate(records)] == list(range(9))
