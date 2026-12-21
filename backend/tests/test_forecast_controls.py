"""Offline wiring controls must preserve the recorded samples, clock and unit of replication."""
import json
from pathlib import Path
import runpy
import sys

import numpy as np
import pytest
from scipy import sparse
from scipy.signal import lfilter

from digitalfly import afferents, foothold, forecast_controls as controls, forecast_filters as filters
from digitalfly import forecast_sensory, mcp, muscle, nulls, phase, studies, synchronized, transfer
from digitalfly.forecast_bank import Bank
from digitalfly.neural import cord

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def graph(monkeypatch):
    relays = {str(i): "acetylcholine" if i % 2 else "gaba" for i in range(6)}
    motors = dict(zip("abcdef", cord.LEGS))
    edges = [("x", "e", 10, 100), ("x", "0", 5, 100), ("y", "f", 10, 100), ("y", "2", 6, 100)]
    for i, r in enumerate(relays):
        edges += [(r, list(motors)[i], i+2, 100), (r, list(motors)[(i+2) % 6], i+5, 200)]
    data = dict(relays=relays, motors=motors, sources={"x": "DNa01_right", "y": "DNa02_right"}, edges=edges)
    monkeypatch.setattr(cord, "load", lambda: data)
    monkeypatch.setattr(afferents, "load", lambda: None)
    dense = np.random.default_rng(2).uniform(.07, .09, (12, 12))
    monkeypatch.setattr(afferents, "projection", lambda *_: dense)
    return data


def test_preservation_and_prefixes(graph):
    model = cord.Cord(graph)
    signs = [cord.SIGNS[s] for s in graph["relays"].values()]
    matrix = model.matrix.toarray()
    inputs = model.inputs.copy()

    def draw(count, seed=73):
        return {(d.family, d.index): d for d in nulls.forecast_draws(
            model.matrix, model.inputs, signs, draws=count, seed=seed)}

    draws = draw(4)
    assert len(draws) == 18
    assert all(draws[k].sha256 == v.sha256 for k, v in draw(2).items())
    assert draw(2, 72)["weights", 1].sha256 != draws["weights", 1].sha256
    assert np.array_equal(draws["measured", 0].matrix.toarray(), matrix)
    assert draws["own", 0].matrix.nnz == 0
    for (family, j), d in draws.items():
        a = d.matrix.toarray()
        if family == "weights":
            assert np.array_equal(np.sign(a), np.sign(matrix))
            assert np.array_equal(np.sort(abs(a.ravel())), np.sort(abs(matrix.ravel())))
        if family == "degree":
            for axis in (0, 1):
                assert np.array_equal(np.count_nonzero(a, axis), np.count_nonzero(matrix, axis))
            assert np.array_equal(np.sort(a, axis=0), np.sort(matrix, axis=0))
            assert not np.any(np.diag(a))
        if family == "sign":
            assert np.array_equal(abs(a), abs(matrix))
            assert set(np.sign(a.sum(0))) == {0., -1., 1.}
            for row in a.T:
                assert len(np.unique(np.sign(row[row != 0]))) <= 1
        if family == "target":
            assert np.array_equal(np.sort(d.inputs[:6], axis=0), np.sort(inputs[:6], axis=0))
            assert np.array_equal(d.inputs[6:], inputs[6:])
        else:
            assert np.array_equal(d.inputs, inputs)
    assert np.array_equal(model.matrix.toarray(), matrix) and np.array_equal(model.inputs, inputs)
    with pytest.raises(ValueError):
        list(nulls.forecast_draws(sparse.eye(12), inputs, signs))
    with pytest.raises(ValueError):
        list(nulls.forecast_draws(model.matrix, inputs, signs, draws=0))
    for invalid in ([], np.zeros_like(signs), np.negative(signs), [np.nan]*len(signs)):
        with pytest.raises(ValueError):
            list(nulls.forecast_draws(model.matrix, inputs, invalid, draws=1))
    unknown = model.matrix.copy()
    unknown.data[0] = np.inf
    with pytest.raises(ValueError):
        list(nulls.forecast_draws(unknown, inputs, signs, draws=1))


def test_empirical_denominator_ties_and_fail_closed():
    errors = np.ones((10, 2))
    errors[0] = .5
    errors[4, 1] = .5 + 1.e-13
    comparison = nulls.forecast_comparison(errors, 2)
    assert comparison["beats_own"]
    assert comparison["p_joint"] == 2/3
    assert comparison["families"]["degree"]["mae"]["at_least_as_good"] == 1
    comparison = nulls.forecast_comparison(np.delete(errors, 4, axis=0), 2, excluded=[4])
    assert comparison["p_joint"] == .5 and comparison["p_worst"] == 2/3
    assert comparison["families"]["degree"]["missing"] == 1
    with pytest.raises(ValueError):
        nulls.forecast_comparison(errors[2:], 2, excluded=[0, 1])
    with pytest.raises(ValueError, match="No supported"):
        nulls.forecast_comparison(errors[2:], 2, excluded=[2, 3])
    errors[2, 0] = np.nan
    with pytest.raises(ValueError):
        nulls.forecast_comparison(errors, 2)


def test_path_response_and_bout_boundaries(graph):
    b = Bank(draws=2)
    assert np.allclose(b.descending[0, :, :, 0], synchronized.leg_kernel(), atol=1.e-12, rtol=0.)
    assert np.allclose(b.scalar[0, :, 1], transfer.response(cord.Cord(graph)), atol=1.e-12, rtol=0.)
    kernel = foothold.kernels(30)["mixed"]
    assert np.allclose(b.mixed(30)[0], kernel, atol=1.e-12, rtol=0.)
    with controls.study("contact-test", draws=2) as panel:
        x = np.arange(60.)
        for command in (x, x*0):
            panel.segment(command, np.arange(60), 30, gain=.7)
        y = np.concatenate([.7*lfilter(kernel, [1.], x), x*0])+2
        panel.consume("test", "one", y, y, offset=2)
        assert panel.finish()["groups"]["test"]["measured"]["rmse"] == 0.
        with controls.study("contact-test", draws=2) as bad:
            bad.segment(x, np.arange(60), 30)
            with pytest.raises(ValueError, match="reconstruction"):
                bad.consume("test", "one", x, x)
        assert controls.current() is panel
    assert controls.current() is None


def test_equal_block_and_unit_weighting(graph):
    with controls.study("native-test", draws=1) as panel:
        for animal, session, n, y in (("a", "001", 2, 4.), ("a", "002", 198, 2.), ("b", "001", 4, 1.)):
            panel.record("g", animal, np.full(n, y), np.zeros(n), np.zeros((n, 6)), block=session)
        result = panel.finish()["groups"]["g"]
        assert result["measured"] == {"rmse": 2., "mae": 2.}
        assert result["units"] == 2 and result["windows"] == 204
        assert result["p_joint"] == 1. and not result["beats_own"]


@pytest.mark.parametrize("hz", [20, 30])
@pytest.mark.parametrize("kind", controls.SENSORY)
def test_every_sensory_draw_against_full_original(graph, hz, kind):
    h = Bank(sensory=True, draws=1).afferent(hz)
    assert not (h[1]*np.tile(1-np.eye(6), (1, 2))).any()
    rng = np.random.default_rng(721)
    pose, trace = rng.normal(size=(125, 6, 4)), rng.normal(size=125)
    data = {}
    expected = []
    for kernel in h:
        if kind == "muscle-test":
            pred, _ = muscle.forecast(pose, trace, (kernel,)*3, hz, capture=data)
            expected.append([pred[muscle.DYNAMIC], pred[muscle.STATIC]])
        else:
            pred = phase.forecast(pose, trace, kernel, kernel, hz, capture=data)
            if kind == "phase-agreement":
                pred = phase.agreement(pred)
            expected.append([pred[phase.DYNAMIC], pred[phase.STATIC]])
    outputs = forecast_sensory.replay(data, h, kind == "phase-agreement")
    np.testing.assert_allclose(outputs, np.moveaxis(expected, 0, -1), atol=1.e-10, rtol=0.)


def test_phase_lock_before_outcomes(monkeypatch, tmp_path):
    monkeypatch.setattr(phase, "table", lambda *_: pytest.fail("opened target before checking lock"))
    with pytest.raises(ValueError, match="Refusing"):
        phase.score(tmp_path, {})


def test_crossfit_never_uses_test_outcomes():
    rng = np.random.default_rng(8123)
    data = {k: (np.column_stack((np.ones(100), rng.normal(size=(100, 4)))), rng.normal(size=100))
            for k in ("a", "b", "c", "d")}
    before = filters.crossfit(data)["per_unit"]["b"]
    data["b"][1][:] = 1.e4
    after = filters.crossfit(data)["per_unit"]["b"]
    assert before["penalty"] == after["penalty"] and before["coefficients"] == after["coefficients"]
    assert after["mae"] > 9900


def test_guard_excludes_future_voltage_and_centered_history():
    clock = np.arange(10_000)/10_000
    grid = np.arange(100)*.01
    signal = np.zeros_like(clock)
    signal[4897] = 5.
    before = filters.local_counts(signal, clock, grid)
    signal[5000:] = np.random.default_rng(11).normal(size=5000)*10
    after = filters.local_counts(signal, clock, grid)
    assert before[49] > 0 and np.array_equal(before[:50], after[:50])
    test = filters.Filters(collie=True)
    raw = np.arange(100.)
    test.add("trial", np.zeros(1), np.array([50]), raw, raw, raw, raw)
    x, _ = test.design(["local", "yaw"])["trial"]
    assert x[0, 1] == 49 and x[0, 36] == 27 and x[0, -1] == 15
    with pytest.raises(ValueError):
        test.add("gap", np.zeros(1), np.array([34]), raw, raw, raw, raw)


def test_no_guard_claim_when_local_detector_is_missing():
    f = filters.Filters(channel="DNa01")
    sample = np.arange(50, dtype=float)
    for unit in ("one", "two", "three"):
        f.add(unit, np.arange(5, dtype=float), np.arange(35, 40), sample, sample, None, sample)
    result = f.score()
    assert result["event_guard_ms"] is None and "No guarded detector" in result["note"]
    assert "Guarded DN" not in result["methods"]


def test_cohort_registry():
    cli = runpy.run_path(str(ROOT/"scripts/toolkit.py"))
    other = {"walks", "gait", "gait-contact", "stride-test", "correction-test", "persistence-test",
             "direction-test", "voltage-test", "ball-test"}
    assert set(cli["MOTOR_COHORTS"])-set(controls.COHORTS) == other


def test_default_cli_agent_and_notebook(graph, tmp_path, monkeypatch):
    cli = runpy.run_path(str(ROOT/"scripts/toolkit.py"))
    stem = tmp_path/"runs/toolkit/test"
    def synthetic(name, folder):
        panel = controls.current()
        for unit in ("a", "b"):
            panel.record("Chen", unit, np.ones(5), np.zeros(5), np.zeros((5, len(panel.bank.paths))))
        return dict(primary="P", cohort=name, protocol_sha256="plan", rows=[], averages={}), lambda r: "# Report\n"
    monkeypatch.setitem(cli["joint_result"].__globals__, "motor_result", synthetic)
    monkeypatch.setattr(sys, "argv", ["toolkit", "motor-study", "--cohort", "contact-test", "--out", str(stem)])
    cli["main"]()
    doc = stem.with_suffix(".md").read_text()
    report = json.loads(stem.with_suffix(".json").read_text())
    assert all(f"| Chen | {name} |" in doc for name in ("measured", "own", *nulls.FORECAST_FAMILIES))
    assert report["wiring"]["draws_per_family"] == 99
    small = mcp._motor_summary(report, "test.json")
    assert len(report["wiring"]["groups"]["Chen"]["draws"]) == 396
    assert "draws" not in small["wiring"]["groups"]["Chen"]
    assert small["wiring"]["groups"]["Chen"]["p_joint"] == 1.
    assert studies.motor_outcomes(report)["Wiring · Chen · beats own on both"] == 0
    assert controls.current() is None


def test_benchmark_adjusts_all_rows_and_refuses_changed_ranks():
    cli = runpy.run_path(str(ROOT/"scripts/forecast_benchmark.py"))
    assert cli["holm"]({"a": .02, "b": .025, "c": .40}) == {"a": .06, "b": .06, "c": .4}
    assert sum(1 if isinstance(k, str) else len(k) for k in cli["PRIMARY"].values()) == 22
    group = nulls.forecast_comparison(np.arange(20).reshape(10, 2), 2)
    group.update(units=2, windows=30, zero={"rmse": 2., "mae": 1.})
    config = dict(draws_per_family=2, excluded=[])
    assert cli["verify"](group, config)["p_joint"] == 1/3
    actual = group["families"]["weights"]["mae"]["mean"]
    group["families"]["weights"]["mae"]["mean"] = 0.
    with pytest.raises(ValueError, match="mismatch"):
        cli["verify"](group, config)
    group["families"]["weights"]["mae"]["mean"] = actual
    group["draws"][0][0] = 0.
    with pytest.raises(ValueError, match="mismatch"):
        cli["verify"](group, config)


def test_app_keeps_matched_summaries_in_large_reports(graph, tmp_path, monkeypatch):
    from digitalfly.data import reports
    with controls.study("contact-test", draws=2) as panel:
        panel.record("group", "animal", np.ones(5), np.zeros(5), np.zeros((5, 10)))
        data = panel.finish()
    directory = tmp_path/"runs/toolkit"
    directory.mkdir(parents=True)
    raw = dict(command="motor-study", wiring=data, rows=[{"text": "a"*10000}])
    (directory/"control.json").write_text(json.dumps(raw))
    monkeypatch.setattr(reports, "FULL_LIMIT", 2048)
    detail = reports.report_detail(tmp_path, "control")
    short = detail["summary"]["wiring"]["groups"]["group"]
    assert "draws" not in short and short["families"]["target"]["mae"]["n"] == 2
    assert "rows" in detail["truncated"]
    assert len(data["groups"]["group"]["draws"]) == 8
    assert "wiring" not in reports.summarize(dict(command="motor-study", wiring="bad"))[0]
