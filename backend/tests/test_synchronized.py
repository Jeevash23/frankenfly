import numpy as np
import pytest

from digitalfly import motor_study
from digitalfly import synchronized as sync
from digitalfly.neural import cord


def test_camera_step_and_triplets():
    counter = np.repeat(np.arange(10), 2)
    step = np.zeros(20)
    step[6:17] = 10
    assert sync.microscope_times(counter, step, np.array([1., 2.])) == pytest.approx([0., .6, 1.2])
    with pytest.raises(ValueError):
        sync.microscope_times(counter, step*0, np.array([1., 2.]))
    with pytest.raises(ValueError):
        sync.microscope_times(counter[::-1], step, np.array([1., 2.]))


def test_ratios_and_video_masks():
    red = np.ones((20, 2))*2
    g = red.copy()
    g[13:, 0] *= 1.5
    assert sync.fluorescence(g, red, .25)[-1].tolist() == pytest.approx([50, 0])
    with pytest.raises(ValueError):
        sync.fluorescence(g, red*0, .25)
    a = np.array([True, False])
    blank = np.zeros_like(a)
    assert sync.leg_motion([a, a, blank], [~a, a, blank], .04).tolist() == [25., 0., 0.]
    with pytest.raises(ValueError):
        sync.leg_motion([a]*3, [a]*3, 0)


def test_past_only_motion_and_neural_timing():
    x = np.zeros(300)
    x[90] = 60
    motion = np.zeros((300, 3))
    h = np.full((1, 6), 1/6)
    a = sync.predict(x, sync.motion_gains(motion), h)
    assert np.flatnonzero(a[sync.PRIMARY])[0] == 55
    assert np.flatnonzero(a[sync.STATIC])[0] == 56
    assert np.array_equal(a[sync.DYNAMIC], a[sync.PRIMARY])
    motion[90:] = 30
    b = sync.predict(x, sync.motion_gains(motion), h)
    assert 0 < b[sync.PRIMARY][55] < a[sync.PRIMARY][55]
    motion[100:] = 0
    x[100:] = -50
    c = sync.predict(x, sync.motion_gains(motion), h)
    for method in [sync.PRIMARY, sync.STATIC, sync.VIDEO, sync.DYNAMIC]:
        assert np.array_equal(b[method][:65], c[method][:65])
    with pytest.raises(ValueError):
        sync.motion_gains(-motion)


@pytest.mark.skipif(not cord.CACHE.exists(), reason="requires cached BANC leg subnetwork")
def test_six_leg_decomposition_matches_previous_and_direct_model():
    rng = np.random.default_rng(5)
    signal = rng.normal(size=400)*30
    speed = rng.uniform(0, 30, size=(400, 3))
    speed[0] = 0
    h = sync.leg_kernel()
    gains = sync.motion_gains(speed)
    new = sync.predict(signal, gains, h)
    old = motor_study.predictions(signal, motor_study.kernels("DNa01"), bilateral=True)
    np.testing.assert_allclose(new[sync.STATIC], old["Static 160 ms"], atol=1.e-11)
    np.testing.assert_allclose(new[sync.DYNAMIC], old[motor_study.PRIMARY], atol=1.e-11)
    model = cord.Cord(cord.load(), feedback=True)
    drive = sync.unseen.shrink(sync.transfer.adapted(signal[None, :]))[0]
    direct = []
    for i, angle in enumerate(np.cumsum(speed*.01, axis=0)):
        model.sense_joints(np.tile(angle, 2), .01)
        np.testing.assert_allclose(model.gain, gains[i], atol=1.e-11)
        direct.append(model.integrate(np.array([drive[i], 0., 0.]), .01))
    np.testing.assert_allclose(new[sync.PRIMARY], 25*np.tanh(np.array(direct[35:-15])/25), atol=1.e-11)


def test_identical_support_and_tampering(monkeypatch, tmp_path):
    t = np.arange(2000)*.001
    grid = np.arange(150)*.01+.5
    keep, y = sync.target(t, np.ones(len(t)), grid, .05)
    assert np.all(y == 1) and not keep[-1]
    with pytest.raises(ValueError):
        sync.target(t[::-1], t, grid, .05)
    monkeypatch.setattr(sync, "ball", lambda *_: (t, np.ones(len(t))))
    preds = {sync.PRIMARY: np.ones(len(grid)), sync.STATIC: np.zeros(len(grid))}
    bank = {k: preds for k in ("1.0", "0.5", "2.0")}
    meta = dict(predictions_sha256={k: {m: sync.fingerprint(v) for m, v in preds.items()} for k in bank})
    trial = {tmp_path/"animal.zip": (meta, 0., grid, bank)}
    result = sync.score(trial)
    assert result["averages"][sync.STATIC]["primary_lower_on_both"]
    assert not result["sensitivity"]["reverse sign"][sync.STATIC]["primary_lower_on_both"]
    assert "1/1" in sync.markdown(result)
    preds[sync.PRIMARY][0] += 1
    with pytest.raises(ValueError, match="changed"):
        sync.score(trial)


def test_batched_host_clock_preserves_order_and_endpoints():
    raw = np.array([3., 3.000004, 3.000008, 3.8, 3.800004])
    uniform = sync.sample_clock(raw)
    assert uniform[[0, -1]].tolist() == raw[[0, -1]].tolist()
    np.testing.assert_allclose(np.diff(uniform), .200001)
    with pytest.raises(ValueError):
        sync.sample_clock(np.array([3., 2.9]))
