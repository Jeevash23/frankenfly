"""All offline study names dispatch to the matching scorer, data folder and formatter."""
import importlib
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("cohort,module", [
    ("muscle-test", "muscle_study"), ("contact-test", "foothold_study"), ("contact-session", "foothold_study"),
    ("stride-test", "stride_study"), ("correction-test", "correction_study"), ("gait-contact", "gait_contact"),
    ("overground-test", "overground_study"), ("travel-test", "travel_study"),
])
def test_frozen_cohort_routing(cohort, module, monkeypatch, tmp_path):
    cli = runpy.run_path(str(ROOT/"scripts/toolkit.py"))
    assert cohort in cli["MOTOR_COHORTS"]
    backend = importlib.import_module("digitalfly."+module)
    monkeypatch.setattr(backend, "replay", lambda folder, repeat=False: (folder.name, repeat))
    result, formatter = cli["motor_result"](cohort, tmp_path/"recordings")
    assert result == ("gait" if cohort == "gait-contact" else "recordings", cohort == "contact-session")
    assert formatter is backend.markdown
