"""Independent finite examples for the monotone amplitude inequalities."""
from itertools import combinations_with_replacement, product

import numpy as np
import pytest

from digitalfly import rank_limits as limits


def test_all_three_sample_sign_patterns_and_integer_monotone_curves():
    x = np.array([1., 2., 3.])
    curves = np.array(list(combinations_with_replacement(range(7), 3)))
    for target in product([-3., -1., 0., 1., 3.], repeat=3):
        y = np.array(target)
        w = limits.absolute_weights(y)
        p = limits.squared_envelope(y)
        assert np.all((w >= 0.) & (w <= 1.))
        assert np.all(np.cumsum(w[::-1]) <= .25*np.arange(1, 4))
        assert np.all(np.cumsum((y-p)[::-1]) < 1.e-10)
        assert np.all(curves @ w <= curves.sum(1)/4.)
        assert np.all(curves @ (y-p) < 1.e-10)
        if not np.any(y):
            continue
        record = limits.measure(x, y)
        for fraction in (0., .8, 1.25):
            bound = limits.bounds([record], fraction)
            eligible = curves[curves.mean(1) >= fraction*abs(y).mean()]
            assert np.min(np.abs(eligible-y).mean(1)) >= bound["mae_floor"]-1.e-10
            assert np.min(np.mean((eligible-y)**2, 1)**.5) >= bound["rmse_floor"]-1.e-10


def test_separate_sides_ties_and_states_cannot_break_either_bound():
    rng = np.random.default_rng(149)
    for _ in range(50):
        values, outputs = [], []
        for n in (23, 70, 149):
            x = rng.integers(-5, 6, n)
            y = rng.normal(size=n)
            state = rng.integers(0, 2, n)
            f = np.zeros(n)
            for label in (0, 1):
                for side in (-1., 1.):
                    subset = (state == label) & (x*side > 0.)
                    curve = np.sort(rng.random(6)*3.)
                    f[subset] = side*curve[abs(x[subset])]
            values.append(limits.measure(x, y, state))
            outputs.append([abs(f).mean(), abs(y).mean(), np.mean((f-y)**2)**.5, np.mean(abs(f-y))])
        size, measured, rmse, mae = np.mean(outputs, axis=0)
        bound = limits.bounds(values, size/measured)
        assert bound["mae_floor"] <= mae+1.e-10
        assert bound["rmse_floor"] <= rmse+1.e-10


def test_one_size_constraint_can_be_shared_across_unequal_units():
    a = limits.measure([1., -1.], [0., 0.])
    b = limits.measure([-2.], [-4.])
    out = limits.bounds([a, b], 1.)
    assert out["observed"] == 2.
    assert out["mae_floor"] == out["rmse_floor"] == 0.
    assert not out["rules_out_mae"] and not out["rules_out_rmse"]


def test_bound_distinguishes_missing_direction_from_small_correct_forecasts():
    y = np.array([0., -2., 4., -5., 6.])
    good = limits.bounds([limits.measure(.01*y, y)])
    assert not good["rules_out_rmse"] and not good["rules_out_mae"]
    assert good["mae_floor"] < 1.e-10 and good["rmse_floor"] < 1.e-10
    bad = limits.bounds([limits.measure(-.01*y, y)])
    assert bad["rules_out_mae"] and bad["rules_out_rmse"]
    assert bad["necessary_mae_ratio"] == 0.
    assert bad["mae_floor"] == pytest.approx(1.4*abs(y).mean())


def test_empty_invalid_and_zero_size_inputs():
    for x, y, state in [([], [], None), ([1.], [2., 3.], None), ([np.nan], [1.], None),
                        ([1.], [1.], [0., 1.]), ([1.], [2.], [1.5])]:
        with pytest.raises(ValueError):
            limits.measure(x, y, state)
    for rows, fraction in [([], 1.), ([limits.measure([1.], [0.])], 1.),
                           ([limits.measure([1.], [2.])], -1.)]:
        with pytest.raises(ValueError):
            limits.bounds(rows, fraction)


def test_magnitude_report_keeps_bounds_distinct_from_scores(monkeypatch, tmp_path):
    import json
    from digitalfly import magnitude_study as audit, mcp, studies

    def examples():
        for label, n in zip(audit.TITLES, [26, 5, 15, 21, 27, 33]):
            for i in range(n):
                y = np.arange(-2., 3.)
                yield label, f"Fly{i//3}-{i%3}", -.2*y, y*.2, y, y*5

    monkeypatch.setattr(audit, "datasets", lambda _: examples())
    result = dict(command="motor-study", **audit.replay(tmp_path))
    assert result["averages"]["Chen"]["mae"] == pytest.approx(1.44)
    assert result["averages"]["Chen"]["mae_floor"] == pytest.approx(1.68)
    assert result["groups"][audit.NATIVE]["units"] == 15
    assert result["groups"][audit.NATIVE]["methods"][audit.STATE]["rules_out_static_mae"]
    assert len(result["rows"]) == 254
    assert "Size limit" in audit.markdown(result)
    base = tmp_path/"runs/toolkit"
    base.mkdir(parents=True)
    (base/"size.json").write_text(json.dumps(result, allow_nan=False))
    view = studies.evidence(tmp_path, studies.Evidence(reports=["size"]))
    assert view["outcomes"]["Chen MAE (°/s)"] == pytest.approx([1.44])
    assert view["outcomes"]["Chen By direction MAE floor (°/s)"] == pytest.approx([1.68])
    assert mcp._motor_summary(result, "size.json")["outcomes"] == studies.motor_outcomes(result)
    with pytest.raises(ValueError, match="equal session"):
        audit.shared_native({"A-1": (np.ones(5), np.ones(5)), "A-2": (np.ones(6), np.ones(6))})
    with pytest.raises(ValueError, match="Incomplete"):
        audit.score(list(examples())[:-1])
