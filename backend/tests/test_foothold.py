import csv
import json

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from digitalfly import foothold as f, foothold_study as study, paired_motion, phase


def fake_bank():
    return {name: np.array([.50, .25, .25]) for name in ("mixed", "cut", "neural", "a1", "a2")}


def test_native_frames_and_transforms():
    angles = np.zeros((1, 6, 7))
    assert np.allclose(f.feet(angles, legacy=True)[0, 0], [.345, -.216, -1.912])
    assert np.allclose(f.feet(angles, legacy=False)[0, 0], [.35, .27, -1.912])
    angles[0, 1] = [.24, -.31, .09, -1.9, .22, 1.7, -.46]
    for old in (True, False):
        roll = -np.pi/2-.09 if old else .09
        r = Rotation.from_euler("zyx", [roll, -.31, .24])
        point = np.array([0., -.125 if old else .125, 0.])
        for stage, length in zip(([0., 0., 0.], [.22, -1.9, 0.], [0., 1.7, 0.], [0., -.46, 0.]),
                                 [.182, .783, .668, .695]):
            r = r*Rotation.from_euler("zyx", stage)
            point += r.apply([0., 0., -length])
        np.testing.assert_allclose(f.feet(angles, legacy=old)[0, 1], point)
    angles[0, 0, 0] = np.nan
    with pytest.raises(ValueError):
        f.feet(angles, legacy=False)


@pytest.mark.parametrize("hz", [20, 30, 100])
def test_recover_known_rotation_and_translation(hz):
    t = np.arange(3*hz)/hz
    theta = np.pi*t/6.
    tip = np.zeros((len(t), 6, 3))
    phi = theta[:, None]+np.arange(6)*np.pi/3
    tip[:, :, 0] = np.cos(phi)
    tip[:, :, 1] = np.sin(phi)
    tip[:, :, 2] = -1.
    angular, _, _, _ = f.signals(tip, np.ones_like(phi), hz)
    np.testing.assert_allclose(angular[1:], 30., atol=.002)
    tip[:, :, :2] = tip[0, :, :2]+t[:, None, None]*np.array([.6, .2])
    angular, _, _, _ = f.signals(tip, np.ones_like(phi), hz)
    np.testing.assert_allclose(angular, 0., atol=1.e-9)


@pytest.mark.parametrize("hz", [20, 30, 100])
def test_guard_and_causal_prefix(hz):
    rng = np.random.default_rng(226)
    n = 6*hz
    tip = rng.normal(0., .12, (n, 6, 3))+f.COXA*3
    tip[:, :, 2] = rng.normal(-1.2, .10, (n, 6))
    angle = rng.normal(1.6, .17, (n, 6))
    angle[1::2, 0] += 2.
    pred, flags = f.forecast(tip, angle, hz, fake_bank())
    assert flags[:, 0].mean() > .95
    assert not np.allclose(pred[f.DYNAMIC], pred["No jump guard"])
    assert not np.allclose(pred[f.DYNAMIC], pred[f.STATIC])
    tip[3*hz:] += .5
    angle[3*hz:] = 0.
    changed, _ = f.forecast(tip, angle, hz, fake_bank())
    for label in pred.keys()-{f.SHIFT}:
        np.testing.assert_array_equal(pred[label][:3*hz], changed[label][:3*hz])
    assert not np.allclose(pred[f.SHIFT][:3*hz], changed[f.SHIFT][:3*hz])
    with pytest.raises(ValueError):
        f.signals(tip, angle[:-1], hz)


@pytest.mark.parametrize("hz", [20, 30, 100])
def test_target_duration_clock_and_warmup(hz):
    # Values at the midpoint of intervals expressed in milliseconds.
    t = (np.arange(5*hz)+(.5 if hz < 100 else -.5))*1000/hz
    for shift in (-1, 0, 1, hz//10):
        i, y, recent, _ = study.windows(t, hz, shift)
        assert i[0] == 2*hz
        np.testing.assert_allclose(y, i*1000/hz+150+shift*1000/hz)
        np.testing.assert_allclose(recent, i*1000/hz-50)
        assert i[-1]+max(0, shift)+hz//5 == len(t)-int(hz == 100)
    if hz != 100:
        for a, b in zip(study.windows(t, hz)[:2], phase.windows(t, hz=hz)[:2]):
            np.testing.assert_allclose(a, b)


def test_copies_and_forecast_lock(tmp_path, monkeypatch):
    table = tmp_path/"test.csv"
    names = [f"Angle {leg}_leg {a}" for leg in phase.LEGS for a in f.ANGLES]
    def write(error=None):
        with table.open("w") as handle:
            writer = csv.writer(handle)
            writer.writerow(["Date", "Fly", "Trial", "ROI", "Frame_times", "Yaw", *names])
            for r in range(2):
                for j in range(130):
                    writer.writerow([20190522, 1, 5, r, j/30+(.01 if error == "gap" and j == 17 else 0),
                                     "SEALED", *([r if error == "copy" else 1.]*42)])
    write()
    hz, a = study.read_chen(table, "example")["example-20190522-1-5"]
    assert a.shape == (130, 6, 7) and hz == 30
    with pytest.raises(ValueError):
        study.read_chen(table, "example", target=True)
    for reason in ("gap", "copy"):
        write(reason)
        with pytest.raises(ValueError):
            study.read_chen(table, "example")
    path = tmp_path/"lock.json"
    monkeypatch.setattr(study, "lock_path", lambda _: path)
    series = {"trial": {"ref": np.zeros(130)}}
    meta = dict(plan=study.steering.digest(study.PLAN), graph=f.cord.SHA, hashes=phase.hashes(series))
    path.write_text(json.dumps(meta))
    series["trial"]["ref"][2] += 1
    with pytest.raises(ValueError, match="Refusing"):
        study.targets(tmp_path, series, meta)


def test_paired_tests_and_equal_weight():
    rows = []
    for j in range(6):
        y = np.ones(90+j*12)
        model = .9*y if j else y
        rows.extend(paired_motion.measures(str(j), y, {"model": model, "zero": y*0, "tie": model}, y == 0))
    c = paired_motion.comparisons(rows, "model", ("zero", "tie"))
    assert not c["lower_all"]
    assert c["pairs"]["zero"]["mae"]["sign_p_holm"] == .0625
    assert c["pairs"]["tie"]["mae"]["sign_p_holm"] == 1.
    assert c["pairs"]["tie"]["mae"]["non_ties"] == 0
    v = paired_motion.summaries(rows, "model")["model"]
    assert np.isclose(v["mae"], .1*5/6) and v["onset_direction"] is None


@pytest.mark.skipif(not f.cord.CACHE.exists(), reason="Optional BANC cache")
def test_dc_and_circuit_controls():
    bank = f.kernels(30)
    for h in bank.values():
        assert np.isclose(h.sum(), 1.) and np.isfinite(h).all()
    assert not np.allclose(bank["mixed"], bank["cut"])
    assert not np.allclose(bank["mixed"], bank["neural"])
    np.testing.assert_allclose(bank["mixed"], (2*bank["a2"]+bank["a1"])/3)


def test_convexity_rules_out_only_gains_in_the_scale_range():
    from digitalfly import contact_checks as checks
    x = np.array([-1., 1., -1., 1.])
    for n in (1, 4):
        results = checks.scale_test([(x, -x*4)]*n)
        assert results["lower"] == pytest.approx(3.2)
        assert results["upper"] == pytest.approx(5.)
        assert all(results["cannot_beat_zero"].values())
        assert results["subgradient"]["mae"] == 1.
        good = checks.scale_test([(x, x*4)]*n)
        assert not any(good["cannot_beat_zero"].values())
    assert not checks.scale_test([(x*0, x)])["feasible"]


def test_held_filter_matches_long_hand_and_each_phase_is_causal():
    from digitalfly import contact_checks as checks
    h = np.array([.3, .4, .2, .15, -.05])
    command = np.random.default_rng(10).normal(size=80)
    for stride in (1, 2, 3, 5):
        out = checks.held(command, h, stride)
        for t in range(len(command)):
            known = command[t::-stride][::-1].repeat(stride)
            assert out[t] == pytest.approx(np.convolve(known, h)[len(known)-1])
    with pytest.raises(ValueError):
        checks.aggregate_kernel(h, 0)


def test_common_intervals_match_original_clocks_and_half_frames():
    from digitalfly import contact_checks as checks
    y = np.arange(1000.)
    for hz in (20, 30, 100):
        i, future, recent, _ = study.windows(y, hz)
        np.testing.assert_allclose(checks.interval(y, i, hz, 100), future)
        np.testing.assert_allclose(checks.interval(y, i, hz, -100), recent)
    assert checks.interval(y, np.array([5]), 30, 50)[0] == pytest.approx(7.5)
    with pytest.raises(ValueError):
        checks.interval(y, np.array([0]), 100, -50)


def test_retrospective_checks_are_printed_once(monkeypatch):
    monkeypatch.setattr(paired_motion, "markdown", lambda *_: "Forecast\n")
    monkeypatch.setattr(study.contact_checks, "markdown", lambda *_: "Diagnostic table\n")
    result = {"current": {"magnitude": 2., "measured": 3.}}
    assert "Diagnostic table" not in study.markdown(result)
    assert study.markdown(dict(result, retrospective={})).count("Diagnostic table") == 1
