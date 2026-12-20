"""All offline study names dispatch to the matching scorer, data folder and formatter."""
import importlib
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("cohort,module", [
    ("consistency-test", "consistency_study"), ("native-test", "native_study"),
    ("magnitude-test", "magnitude_study"), ("quiet-test", "quiet_study"),
    ("serotonin-test", "serotonin_study"),
    ("scene-test", "scene_study"), ("ball-test", "ball_study"),
    ("social-test", "social_study"), ("voltage-test", "voltage_study"),
    ("kinetics-test", "kinetics_study"), ("direction-test", "direction_study"), ("taper-test", "taper_study"),
    ("muscle-test", "muscle_study"), ("contact-test", "foothold_study"), ("contact-session", "foothold_study"),
    ("stride-test", "stride_study"), ("correction-test", "correction_study"), ("gait-contact", "gait_contact"),
    ("overground-test", "overground_study"), ("travel-test", "travel_study"), ("persistence-test", "persistence_study"),
])
def test_frozen_cohort_routing(cohort, module, monkeypatch, tmp_path):
    cli = runpy.run_path(str(ROOT/"scripts/toolkit.py"))
    assert cohort in cli["MOTOR_COHORTS"]
    backend = importlib.import_module("digitalfly."+module)
    monkeypatch.setattr(backend, "replay", lambda folder, repeat=False: (folder.name, repeat))
    result, formatter = cli["motor_result"](cohort, tmp_path/"recordings")
    assert result == ("gait" if cohort == "gait-contact" else "recordings", cohort == "contact-session")
    assert formatter is backend.markdown


def test_prediction_and_interval_outcomes_have_distinct_labels(tmp_path):
    import json
    from digitalfly import mcp, studies
    folder = tmp_path/"runs/toolkit"
    folder.mkdir(parents=True)
    result = dict(command="motor-study", cohort="contact-test", subjects=26, source="toy",
                  assumptions="engineered", protocol_sha256="digest", lower_all=False, primary="A",
                  averages={"A": dict(rmse=3., mae=2., magnitude=4., measured=5., p90=6., measured_p90=7.)},
                  current=dict(correlation=.9), ranges=dict(averages={"A": dict(crps=1., coverage80=.75)}))
    (folder/"toy.json").write_text(json.dumps(result))
    comparison = studies.evidence(tmp_path, studies.Evidence(reports=["toy"]))
    assert comparison["outcomes"]["A MAE (°/s)"] == [2.]
    assert comparison["outcomes"]["Exploratory A distribution CRPS (°/s)"] == [1.]
    assert comparison["outcomes"]["Recent yaw reconstruction r"] == [.9]
    small = mcp._motor_summary(dict(result, rows=["large"]*10000), "toy.json")
    assert small["lower_all"] is False and small["subjects"] == 26
    assert small["source"] == "toy" and small["assumptions"] == "engineered"
    assert small["outcomes"]["Measured absolute yaw P90 (°/s)"] == 7.
    assert small["full_report"] == "toy.json" and "rows" not in small
    gait = dict(cohort="gait-contact", averages={"Weight": dict(auc=.97)})
    assert studies.motor_outcomes(gait) == {"Weight contact AUROC": .97}


def test_mixed_clocks_and_controls_do_not_inflate_reported_coverage():
    counts = runpy.run_path(str(ROOT/"scripts/toolkit.py"))["motor_counts"]
    trial = dict(predictor="X", samples=8, horizon_ms=150, auc=None)
    data = dict(primary="X", rows=[trial, dict(trial, auc=.4), dict(trial, horizon_ms=50), dict(trial, predictor="Y")])
    assert counts(dict(data, cohort="stride-test")) == dict(unit="recording", subjects=2, eligible_for_auc=1, windows=16)
    assert counts(dict(data, cohort="travel-test")) == dict(unit="pair", windows=16)
    assert counts(dict(data, cohort="contact-session")) == dict(unit="fly", windows=16)
    assert counts(dict(data, cohort="gait")) == {}
    view = dict(flies=2, available=4, sessions={"a": {}, "b": {}}, windows=90)
    for cohort in ("persistence-test", "direction-test"):
        trial = dict(cohort=cohort, groups={"a": {"main": view}, "b": {"main": view}})
        groups = counts(trial)["counts_by_group"]
        assert groups["b"] == {"flies": 2, "available": 4, "sessions": 2, "windows": 90}
        assert "subjects" not in counts(trial)
    kinetic = dict(cohort="kinetics-test", groups={"a": dict(subjects=3, samples=6)})
    assert counts(kinetic) == {"counts_by_group": {"a": {"flies": 3, "windows": 6}}}


def test_wind_tunnel_outcomes_preserve_the_verdict_and_cluster_unit(tmp_path):
    import json
    from digitalfly import mcp, studies
    result = dict(cohort="persistence-test", unit="session", supported=False,
                  averages={"group": dict(delta_r=-.4, sign_p=.125)})
    small = mcp._motor_summary(result, "trial.json")
    assert small["supported"] is False and small["unit"] == "session"
    assert small["outcomes"] == {"group fast minus slow r": -.4, "group one-sided sign p": .125}
    report = dict(result, command="motor-study", protocol_sha256="sha", counts_by_group={"a": dict(flies=3)})
    folder = tmp_path/"runs/toolkit"
    folder.mkdir(parents=True)
    (folder/"sample.json").write_text(json.dumps(report))
    other = dict(report, supported=True, counts_by_group={"b": dict(flies=4)})
    (folder/"other.json").write_text(json.dumps(other))
    note = studies.evidence(tmp_path, studies.Evidence(reports=["sample", "other"]))
    assert note["changed"]["counts_by_group"] == [report["counts_by_group"], other["counts_by_group"]]
    assert note["changed"]["supported"] == [False, True]


def test_agent_summarizes_grouped_replays_even_below_the_serialized_size_limit(tmp_path, monkeypatch):
    import json
    import sys
    from digitalfly import mcp
    monkeypatch.setattr(mcp, "ROOT", tmp_path)
    stem = tmp_path/"experiment"
    report = dict(command="motor-study", cohort="direction-test", unit="session", supported=True, spread_lower=False,
                  counts_by_group={"a": dict(flies=3, sessions=2)}, averages={"a": dict(crps=12.)},
                  groups={"a": {"raw": list(range(100))}})
    stem.with_suffix(".json").write_text(json.dumps(report))
    result = mcp.Toolbox._run_process(None, [sys.executable, "-c", "pass"], 30, stem)
    small = result["report"]
    assert small["outcomes"] == {"a CRPS (°/s)": 12.}
    assert small["counts_by_group"] == report["counts_by_group"] and not small["spread_lower"]
    assert "groups" not in small
    assert json.loads((tmp_path/small["full_report"]).read_text()) == report


def test_social_units_and_unequal_acquisition_days_are_explicit():
    from digitalfly import studies, mcp
    group = dict(videos=7, dates=["D1", "D2"], tracks=66, windows=1500, checks={"main": {"videos": 6}},
                 scale={"ratios": dict(magnitude=.2, p90=.25)},
                 diagnostic=dict(reconstructed={"mean": .7}, future={"mean": .15}))
    report = dict(cohort="social-test", primary="Dynamic legs", groups={"test2": group}, averages={},
                  supported=True, lower_all=True, scale_passed=False, spread_lower=True)
    counts = runpy.run_path(str(ROOT/"scripts/toolkit.py"))["motor_counts"](report)
    assert counts["counts_by_group"]["test2"] == dict(unit="video", videos=7, dates=2, tracks=66,
                                                      direction_videos=6, windows=1500)
    report.update(counts)
    assert studies.motor_outcomes(report)["test2 mean magnitude ratio"] == .2
    small = mcp._motor_summary(report, "result.json")
    assert small["counts_by_group"]["test2"]["unit"] == "video"
    assert small["supported"] and small["spread_lower"] and not small["scale_passed"]


def test_population_and_motion_are_labeled_separately_in_agent_reports():
    from digitalfly import mcp
    result = dict(cohort="native-test", primary="dynamic", primary_distribution="joint", subjects=5, trials=15,
                  unit="fly", averages={"dynamic": dict(rmse=42.)}, ranges={"joint": dict(crps=33., brier=.15,
                                                                                        coverage80=.78)},
                  sessions={"003": dict(windows=20), "004": dict(windows=30)}, clock=dict(mean_age_ms=90.),
                  lower_all=True, spread_lower=False)
    result.update(runpy.run_path(str(ROOT/"scripts/toolkit.py"))["motor_counts"](result))
    small = mcp._motor_summary(result, "result.json")
    assert small["primary_distribution"] == "joint" and small["primary"] == "dynamic"
    assert small["lower_all"] and not small["spread_lower"]
    assert small["counts_by_group"]["003"] == dict(unit="fly", flies=5, windows=20)
    assert small["outcomes"]["joint Brier (absolute yaw ≥30°/s)"] == .15
