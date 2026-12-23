"""Synthetic leg paths and control invariants. No real target records in this suite."""
from __future__ import annotations

import numpy as np
import pytest

from digitalfly import relay_data as data, relay_model as model


def example():
    # Two excitatory and two glutamatergic interneurons, with mirrored outputs.
    first = np.array([[0, 0, 6, 12], [0, 1, 8, 16], [1, 2, 5, 10], [1, 3, 7, 14],
                      [0, 6, 5, 16], [1, 9, 5, 16]])
    second = np.array([[0, 4, 10, 20], [1, 5, 8, 16], [2, 7, 11, 22], [3, 8, 6, 12]])
    return data.Paths(("DNa02",), first, second, np.array([1, -2, 1, -2]), np.arange(6),
                      np.array(list("LLRR")), np.array(list("1212")), np.array(list("ABAB")))


def test_mirror_contact_fraction_and_ignoring_direct_routes():
    paths = example()
    p = model._profile(model.network(paths))
    expected = np.array([.5, -.5, 0, 0, 0, 0])
    for arm in (0, 1):
        np.testing.assert_allclose(p.signed[0, arm], expected)
        np.testing.assert_allclose(p.unsigned[0, arm], abs(expected))
        np.testing.assert_allclose(p.contrast[0, arm], expected)
        np.testing.assert_allclose(p.direct[0, arm], [0, 0, 1, 0, 0, 0])
    assert not model._profile(model.network(paths, glutamate=False)).contrast.any()
    np.testing.assert_array_equal(data.relay_counts(paths), [[2, 2]])
    assert model.targets(paths, mirror=False)["profile"].shape == (1, 1, 6)
    assert model.targets(paths, mirror=True)["profile"].shape == (1, 2, 6)


def test_remove_common_sign_and_handle_silent_column():
    paths = example()
    paths.transmitter[:] = 1
    graph = model.network(paths)
    graph.inputs[:, 0] = 0
    p = model._profile(graph)
    assert not p.contrast.any() and not p.unsigned[:, 0].any() and p.unsigned[:, 1].sum() == 1
    with pytest.raises(ValueError, match="weighting"):
        model.network(paths, mode="malformed")
    with pytest.raises(ValueError, match="Misaligned"):
        model.pattern(graph.outputs, graph.inputs[:, :1], graph.pool)
    paths.pool[0] = 1
    with pytest.raises(ValueError, match="six"):
        model.network(paths)


def test_cross_fit_excludes_whole_type_and_zero_norm_is_safe():
    rng = np.random.default_rng(5)
    x = rng.normal(size=(4, 2, 6))
    y = .5 * x
    a, _, _ = model._calibrate(x, y)
    np.testing.assert_allclose(a, y)
    y[1] *= -40
    b, _, _ = model._calibrate(x, y)
    np.testing.assert_allclose(a[1], b[1])
    assert not np.allclose(a[2], b[2])
    x[:, 1] = -x[:, 0]
    assert model._calibrate(x, y)[2] == 0
    x[:, 1] = x[:, 0]
    np.testing.assert_allclose(model._calibrate(x, x)[1], x[:, :1])


def test_nulls_keep_roles_and_degrees_and_use_independent_repeatable_streams():
    graph = model.network(example())
    records = list(model._draws(graph, 3))
    assert len(records) == 2 + 3 * (len(model.FAMILIES) - 1)
    assert {r.family for r in records} == set(model.FAMILIES) - {"identity"} | {"measured", "own"}
    before = {r.family: r.sha256 for r in records if r.index == 0}
    for x in model._draws(graph, 1):
        assert x.sha256 == before[x.family]
    for draw in records:
        a = draw.matrix
        if draw.family == "own":
            assert not a.nnz
            continue
        assert not a[:4].nnz and not a[:, 4:].nnz
        assert not a.diagonal().any()
        np.testing.assert_array_equal(np.diff(a.indptr), np.diff(graph.outputs.indptr))
        np.testing.assert_array_equal(np.bincount(a.indices), np.bincount(graph.outputs.indices))


def test_duplicate_and_bad_contact_fraction():
    names, d, m, r = ("test",), {"a": 0}, {"b": 0}, {"c": (1, "L", "T1", "A")}
    with pytest.raises(ValueError, match="duplicated"):
        data._build(names, d, m, r, [("a", "c", 5)] * 2, [("c", "b", 5)], {"b": 6, "c": 6})
    with pytest.raises(ValueError, match="contact fraction"):
        data._build(names, d, m, r, [("a", "c", 7)], [("c", "b", 5)], {"b": 6, "c": 6})


def test_streaming_weights_include_fragments_and_merge_pairs_across_batches(tmp_path):
    pa = pytest.importorskip("pyarrow")
    ft = pytest.importorskip("pyarrow.feather")
    path = tmp_path / "weights.feather"
    # A repeated 3 + 2 edge must reach threshold. The weak and untracked inputs count toward totals.
    tab = pa.table({"body_pre": [1, 2, 1, 2, 90, 1, 0, 5, 2, 1],
                    "body_post": [2, 3, 4, 5, 2, 2, 3, 2, 1, 3],
                    "weight": [3, 10, 500, 2, 7, 2, 20, 1, 14, 5]})
    ft.write_feather(tab, path, chunksize=2)
    first, second, totals = data._male_contacts(path, {1: 0}, {3: 0}, {2: 1})
    assert sorted(first) == [(1, 2, 5), (1, 3, 5)] and second == [(2, 3, 10)]
    assert totals == {2: 13, 3: 35}
    bad = pa.table({"body_pre": [1], "body_post": [3], "weight": [-1]})
    ft.write_feather(bad, path)
    with pytest.raises(ValueError, match="Negative"):
        data._male_contacts(path, {1: 0}, {3: 0}, {2: 1})


def test_use_individual_labels_only_and_reject_duplicates(tmp_path):
    pa = pytest.importorskip("pyarrow")
    ft = pytest.importorskip("pyarrow.feather")
    path = tmp_path / "labels.feather"
    t = pa.table({"body": [10, 11, 12, 13, 99], "predicted_nt": ["GABA", "acetylcholine", "glutamate", None, "other"],
                  "consensus_nt": ["acetylcholine", "GABA", "GABA", "GABA", "GABA"]})
    ft.write_feather(t, path)
    cells, counts = data._body_labels(path, {10, 11, 12, 13})
    assert {k: v[0] for k, v in cells.items()} == {10: -1, 11: 1, 12: -2}
    assert sum(counts.values()) == 4
    with pytest.raises(ValueError, match="70%"):
        data._body_labels(path, {10, 11, 12, 13, 15})
    ft.write_feather(pa.concat_tables([t, t]), path)
    with pytest.raises(ValueError, match="Duplicate"):
        data._body_labels(path, {10, 11, 12})
