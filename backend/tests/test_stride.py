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


def test_harmonic_and_band_eligibility():
    from digitalfly import stride_phase as sp
    angle = np.tile(sp.CENTERS, 60)
    vm = 2.5+3*np.cos(angle+.3)
    speed = np.repeat(np.tile([8., 10., 15.], 20), 12)
    result = sp.recording(vm, angle, speed)
    assert result["amplitude_mv"] == pytest.approx(3.)
    assert result["phase_rad"] == pytest.approx(2*np.pi-.3)
    assert result["split_agreement"] == pytest.approx(1.)
    assert result["equal_bands_mv"] == pytest.approx(3.)
    assert result["normalized"] == pytest.approx(np.sqrt(2))
    assert result["bands"][sp.BANDS[1]]["n"] == 240
    vm[len(vm)//2:] *= -1
    assert sp.recording(vm, angle, speed)["split_agreement"] == pytest.approx(-1.)
    angle[::12] = -1
    angle[1] = 0.
    angle[2] = 2*np.pi
    speed[3] = 5.
    speed[4] = np.nan
    sparse = sp.recording(vm, angle, speed)
    assert sparse["n"] == 656
    assert sparse["amplitude_mv"] is sparse["equal_bands_mv"] is None
    assert sp.recording(vm*0., angle*0+.2, speed)["phase_rad"] is None
    with pytest.raises(ValueError):
        sp.recording(vm[:-1], angle, speed)


def test_permutation_direction_and_holm():
    from digitalfly import stride_phase as sp
    assert sp.compare([1]*6, [1]*4)["permutation_p"] == 1.
    assert sp.estimate([None]) == dict(n=0, mean=None, interval=None)
    records = {}
    for g, n in sp.GROUPS.items():
        amp = 1 if g in {"LegTNT", "ANKir"} else 2
        for i in range(n):
            records[g+str(i)] = dict(group=g, amplitude_mv=amp, normalized=None, split_agreement=0.,
                                     equal_bands_mv=amp, bands={k: {"amplitude_mv": amp} for k in sp.BANDS})
    result = sp.summarize(records)
    for v in result["contrasts"].values():
        assert v["change_mv"] == -1.
        assert 0 < v["permutation_p"] <= v["permutation_p_holm"] < .05


def test_auc_ties_clips_and_partial_control():
    from digitalfly import stride_study as study
    x = np.repeat([-30., 30.], 10)
    assert study.direction(x, x) == 1.
    assert study.direction(-x, x) == 0.
    assert study.direction(x*0, x) == .5
    assert study.direction(x[1:], x[1:]) is None
    assert study.direction(x, x*.99) is None
    x[9] = 30.
    assert study.direction(x, np.repeat([-30., 30.], 10)) == .95
    additive = np.arange(len(x))
    assert study.partial(additive, x, additive, x) is None
    assert study.partial(x, 3*x+additive, additive, additive*0) == pytest.approx(1.)
    labels = np.array([-40, -50, 70, 60, 50])*np.ones((10, 5))
    assert np.all(study.rotation_scores(labels, labels) == 1.)
    with pytest.raises(ValueError):
        study.direction(x, x[:-1])


def test_testing_unit_is_a_recording_and_exclusion_is_explicit():
    from digitalfly import stride_study as study
    clips = np.repeat([-50., 50.], 8)[:, None]*np.ones((16, 100))
    y = {"a": clips, "b": clips[:4]}
    predictions = {k: {s.HS: v[:, :4]} for k, v in y.items()}
    records = {k: dict(side="Right") for k in y}
    rows, summary, null = study.turning(y, predictions, records)
    assert summary["150"][s.HS]["auc"]["mean"] == 1.
    assert summary["150"][s.HS]["excluded"] == ["b"]
    assert summary["150"][s.HS]["correlation"]["n"] == 1
    assert summary["150"][s.HS]["sides"]["Left"]["mean"] is None
    assert null["p"] == .001
    assert len(rows) == 16
