import json

import numpy as np
import pytest

from digitalfly import stride as s


def clips():
    borders = (np.arange(500) % 100 == 0).astype(float)
    vm = np.arange(500, dtype=float)
    position = np.zeros(500)
    position[25:35] = 50*np.arange(1, 11)
    return vm, position, borders


def test_contrasts_units_side_and_guard():
    vm, x, borders = clips()
    left = s.signals(vm, x, borders, "Left")
    right = s.signals(vm, x, borders, "Right")
    np.testing.assert_allclose(left[s.HS], 10.)
    np.testing.assert_allclose(left[s.HS], -right[s.HS])
    np.testing.assert_allclose(left[s.LEG], right[s.LEG])
    assert left[s.LEG][0, 0] == -5.
    assert left[s.BOTH][0, 0] == 9.
    vm[35:] = -10000
    x[35:] = -10000
    changed = s.signals(vm, x, borders, "Left")
    for k in set(left)-{s.SHIFT}:
        assert changed[k][0, 0] == left[k][0, 0]
        assert np.all(changed[k][1:] == 0)
    vm[34] += 5
    assert s.signals(vm, x, borders, "Left")[s.HS][0, 0] == 11.


def test_no_differences_between_clips_or_silent_clock_errors():
    vm, x, b = clips()
    step = np.repeat(np.arange(5), 100)
    assert all(np.all(v == 0) for v in s.signals(step, step, b, "Right").values())
    for args in ((vm[:-1], x, b), (vm, x, np.roll(b, 1)), (vm, x, b*2), (vm, x*np.nan, b)):
        with pytest.raises(ValueError):
            s.signals(*args, "Left")
    with pytest.raises(ValueError):
        s.signals(vm, x, b, "invalid")
    with pytest.raises(ValueError):
        s.contrast(vm.reshape(-1, 100), [28], 10, 20)


def test_behavior_horizons_are_within_clip_trapezoids():
    y = np.arange(200.).reshape(-1, 100)
    for h in (-50, 50, 150, 250):
        keep, outcome, past, older = s.outcomes(y, h)
        assert keep.sum() == (3 if h == 250 else 4)
        np.testing.assert_allclose(outcome, y[:, np.asarray(s.TIMES)[keep] + h//10])
        np.testing.assert_allclose(past[:, 0], [29.5, 129.5])
        np.testing.assert_allclose(older[:, 0], [19.5, 119.5])
    y[:] = 0.
    y[0, [50, 60]] = [10., 20.]
    assert s.outcomes(y, 150)[1][0, 0] == 1.5
    with pytest.raises(ValueError):
        s.outcomes(y, 500)


def test_lock_checks_timing_shape_and_values_before_parsing(monkeypatch, tmp_path):
    a = s.signals(*clips(), "Left")
    scores = {"cell": a}
    meta = dict(times=list(s.TIMES), plan=s.steering.digest(s.PLAN),
                records={"cell": {"clips": 5}}, hashes=s.phase.hashes(scores))
    s.validate(scores, meta, meta)
    path = tmp_path/"lock.json"
    path.write_text(json.dumps(meta))
    monkeypatch.setattr(s, "LOCK", path)
    for changed in (a[s.HS].ravel(), -a[s.HS]):
        with pytest.raises(ValueError, match="Refusing"):
            s.targets(tmp_path/"absent.zip", {"cell": {**a, s.HS: changed}}, meta)
    with pytest.raises(ValueError, match="Refusing"):
        s.targets(tmp_path/"absent.zip", scores, {**meta, "times": [40]})


def test_stride_archive_has_labelled_license_and_bounds():
    row, = json.loads(s.MANIFEST.read_text())
    assert row["license"] == "CC BY 4.0"
    assert len(row["sha256"]) == 64
    assert sum(s.SIDES.values()) == 30
