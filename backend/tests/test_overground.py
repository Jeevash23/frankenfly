import numpy as np
import pytest

from digitalfly import foothold, overground as run


def landmarks(n=408):
    rng = np.random.default_rng(8)
    pts = rng.normal(size=(n, 50, 3))*.05
    pts[:, 0] = [-.07, 0, 0]
    pts[:, 1] = [0, .04, 0]
    pts[:, 2] = [0, -.04, 0]
    pts[:, 3] = [.08, 0., 0.]
    legs = np.arange(4, 28).reshape(6, 4)
    pts[:, legs[:, 3], :] = np.array([[.12, .06, -.15], [0., .1, -.15], [-.11, .1, -.15],
                                     [.12, -.06, -.15], [0., -.1, -.15], [-.11, -.1, -.15]])
    return pts, legs


def move(pts, yaw):
    rot = np.stack([np.cos(yaw), np.sin(yaw), -np.sin(yaw), np.cos(yaw)], axis=1).reshape(-1, 2, 2)
    out = pts.copy()
    out[:, :, :2] = pts[:, :, :2] @ rot
    return out + np.random.default_rng(3).normal(size=(len(pts), 1, 3))


def test_pose_is_independent_of_global_motion():
    pts, legs = landmarks()
    expected = run.body_inputs(pts, legs)
    rotated = move(pts, np.random.default_rng(6).normal(size=len(pts)))
    calculated = run.body_inputs(rotated, legs)
    np.testing.assert_allclose(calculated[0], expected[0], atol=1.e-12)
    np.testing.assert_allclose(calculated[1], expected[1], atol=1.e-12)
    np.testing.assert_allclose(calculated[0][0, 0], [1.2, -.6, -1.5])
    pts[1, 3] = pts[1, 0]
    with pytest.raises(ValueError, match="anterior"):
        run.body_inputs(pts, legs)


def test_heading_estimate_across_branch_cut_and_complete_intervals():
    pts, _ = landmarks()
    t = np.arange(len(pts))/800
    for velocity in (0., 360., -180.):
        raw = move(pts, np.deg2rad(179.+t*velocity))
        stamp = np.arange(87, len(pts)-160, 8)
        y = run.responses(raw[:, :4, :2], stamp)
        for name in ("primary", "wing", "smoothed", "current", "early"):
            np.testing.assert_allclose(y[name], velocity, atol=1.e-10)
        assert y["complete"].sum() == 11
        np.testing.assert_allclose(y["late"][y["complete"]], velocity, atol=1.e-10)
        assert y["quiet"].all() == (velocity == 0.)
        with pytest.raises(ValueError):
            run.responses(raw[:, :4, :2], np.array([len(pts)-160]))


def test_short_bouts_are_opt_in_and_ignore_future_frames():
    pts, legs = landmarks()
    pts[:, legs[:, 3], :2] += np.random.default_rng(8).normal(size=(len(pts), 6, 2))*.02
    bank = {name: np.array([.55, .25, .2]) for name in ("mixed", "cut", "neural", "a1", "a2")}
    limited = run.body_inputs(pts[:88], legs)
    with pytest.raises(ValueError):
        foothold.signals(*limited, 100)
    t, first = run.predictions(*limited, bank)
    assert list(t) == [10]
    _, full = run.predictions(*run.body_inputs(pts, legs), bank)
    for k in set(full)-{foothold.SHIFT}:
        assert first[k][0] == pytest.approx(full[k][0])
    with pytest.raises(ValueError):
        run.body_inputs(pts[:87], legs)


def test_global_axis_scale_wrap_and_malformed_input(tmp_path):
    with pytest.raises(ValueError):
        run.open_data(tmp_path/"missing")
    with pytest.raises(ValueError):
        run.angles(np.zeros((100, 2)))
    with pytest.raises(ValueError):
        run.angles(np.array([[1, np.nan]]))


def test_all_followup_masks_never_score_missing_late_values():
    from digitalfly import overground_study as study
    t = np.arange(87, 207, 8)
    x = {run.CLOCK: np.column_stack((np.ones(len(t)), t, t > 150, 366-t))}
    pts, _ = landmarks(367)
    y = run.responses(pts[:, :4, :2], t)
    for k, n in (("early", 15), ("late", 5), ("long", 5), ("dense", 0), ("clean", 7)):
        assert len(study.select(x, y, k)[1]) == n
    y["complete"][:] = True
    with pytest.raises(ValueError):
        study.select(x, y, "late")


def test_sha_and_shape_lock_before_heading(tmp_path):
    import json
    meta = json.loads(run.LOCK.read_text())
    assert len(meta["counts"]) == run.N_FLY and sum(meta["windows"].values()) == 20779
    with pytest.raises(ValueError, match="Refusing"):
        run.targets(tmp_path/"absent", {}, meta)


def test_speed_comparison_separates_same_window_reconstruction_from_forecasting():
    from digitalfly import overground_study as study, travel
    t = np.arange(180)
    slow = t % 3 == 0
    current = (t//3 % 10-5.).astype(float)
    future = np.where(slow, current, -current)
    stamp = np.column_stack((t//30, t))
    series = {"A": {run.CLOCK: stamp, run.CURRENT: current, foothold.STATIC: current,
                    foothold.DYNAMIC: .5*current, foothold.ZERO: np.zeros_like(current)}}
    targets = {"A": dict(current=current, primary=future, quiet=slow)}
    speed = {"A": dict(measured=10.*(t % 3), estimate=10.*(t % 3), clock=stamp.copy())}
    result = study.speed_check(series, targets, speed)
    assert result["speed"]["eligible"] == 1
    effects = result["speed"]["effects"]
    assert effects["persistence"]["fast_minus_slow"]["mean"] == pytest.approx(-2.)
    assert effects["reconstructed"]["fast_minus_slow"]["mean"] == pytest.approx(0.)
    assert result["validation"]["fraction_zero"]["mean"] == pytest.approx(2/3)
    assert result["averages"][travel.GATED]["mae"] < result["averages"][foothold.ZERO]["mae"]
    speed["A"]["clock"][0, 1] += 1
    with pytest.raises(ValueError, match="clocks"):
        study.speed_check(series, targets, speed)
