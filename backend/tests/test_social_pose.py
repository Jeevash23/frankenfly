"""Geometry, causal support estimates and time boundaries in the 2D group recording test."""
import numpy as np
import pytest

from digitalfly import social_pose as pose, travel

TIPS = np.array([[1., .8], [0., 1.], [-1., .8], [1., -.8], [0., -1.], [-1., -.8]])


def axes(theta):
    return np.column_stack((np.cos(theta), np.sin(theta)))


def scene(n):
    clock = np.arange(n)/150.
    position = np.column_stack((clock, clock**2))
    angle = clock*.82
    direction = axes(angle)
    local = TIPS[None]+np.random.default_rng(42).normal(size=(n, 6, 2))*.02
    normal = np.column_stack((-direction[:, 1], direction[:, 0]))
    world = position[:, None]+local[:, :, :1]*direction[:, None]+local[:, :, 1:]*normal[:, None]
    return position, direction, world, local


def test_rotation_and_translation_of_world_cancel_before_differencing():
    x, d, world, local = scene(900)
    np.testing.assert_allclose(pose.relative(x, d, world), local, atol=1e-13)
    np.testing.assert_allclose(pose.relative(3.-x, -d, 3.-world), local, atol=1e-13)
    with pytest.raises(ValueError):
        pose.relative(x, d*0, world)


def test_pair_solver_recovers_rigid_motion_and_reflecting_flips_yaw():
    # A rigid stance constellation rotating clockwise relative to the body implies positive body yaw.
    theta = .03
    tip = TIPS[:, 0]+1j*TIPS[:, 1]
    cloud = tip[None, :]*np.exp(-1j*np.arange(8)[:, None]*theta)
    data = np.stack((cloud.real, cloud.imag), axis=-1)
    omega, velocity = pose.ground(data)
    np.testing.assert_allclose(omega[1:], np.degrees(2*pose.HZ*np.tan(theta/2)), atol=1e-10)
    np.testing.assert_allclose(velocity, 0., atol=1e-12)
    reverse, _ = pose.ground(data*[1., -1.])
    np.testing.assert_allclose(reverse, -omega)
    shift = np.arange(8)[:, None, None]*np.array([3., -1.])/pose.HZ
    omega, velocity = pose.ground(TIPS[None]-shift)
    np.testing.assert_allclose(omega, 0., atol=1e-12)
    np.testing.assert_allclose(velocity[1:], np.tile([3., -1.], (7, 1)))
    assert np.isfinite(pose.ground(np.zeros((2, 6, 2)))[0]).all()
    with pytest.raises(ValueError):
        pose.ground(data*np.nan)


@pytest.mark.banc
def test_clock_and_no_future_motion_in_any_forecast():
    n = 930
    x, d, feet, _ = scene(n)
    bank = pose.kernels()
    for k in bank.values():
        assert k.sum() == pytest.approx(1.)
    y = pose.prepare(x, d, 2*d, feet, bank)
    assert y["time"].tolist() == list(range(602, n-30, 15))
    assert len(y["history"]) == len(y["time"])+39
    np.testing.assert_allclose(y["recent"], np.degrees(.82))
    np.testing.assert_allclose(y[pose.DYNAMIC], y[pose.OPEN]*travel.taper(y["inferred"]))
    i = 8
    for a in x, d, feet:
        a[y["time"][i]+1:] *= -2.
    new = pose.prepare(x, d, 2*d, feet, bank)
    for k in y:
        limit = i+1+(39 if k == "history" else 0)
        np.testing.assert_array_equal(new[k][:limit], y[k][:limit])
    one = pose.leg_signals(feet[:633], bank)
    assert one[0].tolist() == [602] and len(one[2]) == 40
    with pytest.raises(ValueError):
        pose.leg_signals(feet[:632], bank)


def test_principal_rotation_handles_camera_wrap():
    angles = axes(np.radians(np.array([179., -179.])))
    np.testing.assert_allclose(pose.yaw(angles, angles[::-1]), [20., -20.])
    with pytest.raises(ValueError):
        pose.yaw(angles, np.zeros_like(angles))
