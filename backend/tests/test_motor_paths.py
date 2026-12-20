import numpy as np
import pytest
from scipy.signal import lfilter

from digitalfly import kinetics_study as study, motor_paths as paths


def network():
    # Two inputs, direct and indirect drive, and a small inhibitory loop.
    return dict(relays={"p": "acetylcholine", "n": "gaba"}, motors={"m": "right_front_leg"},
                sources={"a": "DNa01_right", "b": "DNa02_right"},
                edges=[("a", "p", 5, 50), ("a", "m", 10, 50), ("b", "n", 4, 50),
                       ("b", "m", 8, 50), ("p", "m", 4, 50), ("p", "n", 5, 50),
                       ("n", "p", 2, 50), ("n", "m", 6, 50)])


def test_path_sums_match_direct_and_single_relay_anatomy():
    mixed, info = paths.coefficients(network(), draws=12)
    original = np.array(info["channel_coefficients"])*np.array(info["gains"])[:, None]
    np.testing.assert_allclose(original[:, 0], [.10, .08])
    np.testing.assert_allclose(original[:, 1], [.004, -.0048])
    np.testing.assert_allclose(mixed.sum(1), 1.)
    assert max(info["tail"]) < 1.e-10
    assert len(np.unique(mixed, axis=0)) == 2
    np.testing.assert_array_equal(mixed, paths.coefficients(network(), draws=12)[0])


@pytest.mark.parametrize("hz", [20, 30, 100])
def test_convergence_and_independent_analytic_step_response(hz):
    graph = network()
    mixed, _ = paths.coefficients(graph, draws=4)
    _, _, check = paths.kernels(graph, mixed, hz)
    original, fine, finest = check["l1_to_continuous"].values()
    assert original > fine > finest > 0.
    assert check["reconstruction_max"] < 1.e-12
    # A direct path and activation are two serial first-order filters driven by a unit step.
    neural, muscle = paths.cord.TAU, paths.MUSCLE
    analytic = 1.-(neural*np.exp(-1./(hz*neural))-muscle*np.exp(-1./(hz*muscle)))/(neural-muscle)
    assert paths.basis(hz)[0, 0] == pytest.approx(analytic)
    with pytest.raises(ValueError):
        paths.basis(hz, 101)


def test_projection_and_balance_controls_preserve_unit_gain():
    weights, _ = paths.coefficients(network(), draws=7)
    full = study.augmented(weights)
    simple, balanced = np.split(full[len(weights):], 2)
    np.testing.assert_allclose(full.sum(1), 1.)
    np.testing.assert_array_equal(simple[:, 0], weights[1:, 0])
    assert not np.any(simple[:, 2:])
    np.testing.assert_array_equal(balanced[:, 2:], weights[1:, 2:])
    np.testing.assert_allclose(balanced[:, 0], weights[0, 0])


def test_locked_reconstruction_and_fly_level_errors_span_multiple_trials():
    graph = network()
    mixed, _ = paths.coefficients(graph, draws=6)
    bank, exact, _ = paths.kernels(graph, mixed, 30)
    sta = np.sin(np.arange(200)/4.)
    dyn = lfilter(bank @ mixed[0], [1.], sta)
    pieces = []
    for i in (np.arange(1, 23), np.arange(1, 100)):
        stats = study.trial(sta, dyn, i, np.zeros(len(i)), mixed, bank, exact)
        pieces.append((len(i), *stats))
    values, null, count = study.unit_scores(pieces)
    x = np.r_[dyn[1:23], dyn[1:100]]
    assert count == len(x) and null.shape == (6, 2)
    np.testing.assert_allclose(values[study.METHODS.index(study.DYNAMIC)], [np.sqrt(np.mean(x*x)), abs(x).mean(), 0.])
    with pytest.raises(ValueError, match="changed"):
        study.trial(sta, dyn+.1, i, np.zeros(len(i)), mixed, bank, exact)


def test_sign_unknown_or_vanishing_gains_fail_explicitly():
    g = network()
    g["relays"]["p"] = "unknown"
    with pytest.raises(ValueError, match="modeled sign"):
        paths.coefficients(g)
    g = network()
    g["edges"] = [edge for edge in g["edges"] if edge[0] != "a"]
    with pytest.raises(ValueError, match="normalization"):
        paths.coefficients(g)
