"""Fit a brain (digitalfly/fit.py): a planted fit whose true settings are known, settings the targets cannot see,
shuffled wiring that fits as well, determinism, every limit and refusal, the brains it runs on, and saving a fitted
brain that open_loop then runs as fitted."""
import json
from pathlib import Path
import numpy as np
import pytest
from digitalfly import edits, fit, toolkit
from digitalfly.api.models import ConnectomeParameters
from digitalfly.data import presets
from digitalfly.neural import connectome
from fitbox import fitbox

FAST = {"ms": 60, "average_ms": 20, "starts": 2, "evaluations": 60}
TRUTH = {"global_gain": .02, "U1": -1.}


@pytest.fixture
def box(tmp_path, monkeypatch):
    """The fit box as a local circuit; sets and presets in a folder of their own."""
    folder = tmp_path / "local"
    monkeypatch.setattr(connectome, "LOCAL_DIR", folder)
    monkeypatch.setattr(presets, "CONFIG_DIR", tmp_path / "configs")
    (tmp_path / "configs").mkdir()
    fitbox(folder)
    return folder


def target(part, level, value=0., **more):
    return {"drive": [{"cell_type": "IN", "value": level}], "measure": {"type": part}, "relation": "equals",
            "value": value, **more}


def request(targets, free=None, **more):
    return fit.FitRequest.model_validate({
        "circuit": "fitbox", "parameters": {"synapse_threshold": 1, "global_gain": .005},
        "free": free or [{"kind": "global_gain", "low": .001, "high": .1}, {"kind": "sign", "part": "U1"},
                         {"kind": "sign", "part": "U2"}],
        "targets": targets, **{**FAST, **more}})


def planted(levels=(.3, .8), parts=("OUT", "U1"), **more):
    """Targets made by the model itself at the true settings (global gain 0.02, U1 inhibitory)."""
    targets = [target(part, level) for level in levels for part in parts]
    plan = fit.plan(request(targets, holdout="none", **more))
    ctx = fit.Context(plan["parameters"], Path(plan["circuit_path"]), plan["settings"], plan["targets"], FAST["ms"],
                      FAST["average_ms"], 0)
    values = [TRUTH["global_gain"], TRUTH["U1"], 0.][:len(plan["settings"])]
    for t, o in zip(targets, ctx.observe(values, range(len(targets)))):
        t["value"] = o["a"]
    return targets


def by_label(report, label):
    return next(s for s in report["settings"] if s["label"] == label)


# ------------------------------------------------------------------------------------------------- the planted fit

def test_a_planted_fit_recovers_the_true_settings_and_says_they_are_pinned(box):
    report = fit.run(request(planted(), holdout="none"))
    gain, sign, unseen = (by_label(report, n) for n in ("global gain", "sign of U1", "sign of U2"))
    assert gain["fitted"] == pytest.approx(TRUTH["global_gain"], rel=1e-4) and gain["verdict"] == "pinned"
    assert sign["sign"] == -1 and sign["continuous"] == pytest.approx(-1, abs=1e-3) and sign["verdict"] == "pinned"
    assert "is pinned" in gain["text"] and "is pinned" in sign["text"]
    assert report["errors"]["fitted"]["fit"] < 1e-8 < report["errors"]["fitted"]["defaults"]
    # U2 reaches only OUT2, which no target reads: no number at all, and it keeps its default.
    assert unseen["verdict"] == "unseen" and unseen["fitted"] is None and "do not see the sign of U2" in unseen["text"]
    assert unseen["starts"]["min"] is None and unseen["starts"]["max"] is None
    assert report["operations"] == [{"op": "sign", "parts": {"types": ["U1"]}, "sign": "inhibitory"}]
    # The editor's copy, run through open_loop's model with the fitted gain, gives the fitted activities exactly.
    assert report["check"]["largest_difference"] == 0
    assert any("No held-out check" in w for w in report["warnings"])
    assert "not measured" in report["labels"]["fitted"] and "not the animal" in report["labels"]["result"]
    assert report["not_fitted"].startswith("Nothing measured was fitted")
    text = fit.markdown(report)
    assert "## Warnings" in text and "not seen" in text and "| sign of U1 |" in text


def test_targets_that_cannot_tell_gain_from_sign_say_the_settings_are_not_pinned(box):
    # Only OUT, which grows linearly with the drive: the gain and U1's sign trade off along a curve.
    targets = planted(parts=("OUT",))
    report = fit.run(request(targets, holdout="none", starts=4))
    sign = by_label(report, "sign of U1")
    gain = by_label(report, "global gain")
    assert "unpinned" in (sign["verdict"], gain["verdict"])
    assert any("do not pin" in s["text"] or "disagree" in s["text"] for s in (sign, gain))
    assert any("fewer fitted targets" in w for w in report["warnings"])


def test_shuffles_that_fit_as_well_make_the_report_say_the_targets_do_not_show_the_wiring_matters(box):
    # IN receives nothing, so its activity is the input gain × the drive on every wiring.
    targets = [{"drive": [{"cell_type": "IN", "value": v}], "measure": {"type": "IN"}, "relation": "equals",
                "value": .8 * v} for v in (.2, .5, .7)]
    report = fit.run(request(targets, free=[{"kind": "input_gain", "low": .1, "high": 5}], holdout="leave-one-out",
                             wiring={"families": ["degree"], "draws": 3}))
    w = report["wiring_test"]
    assert w["verdict"]["shows_wiring"] is False and w["verdict"]["as_well"] == 3
    assert w["verdict"]["text"].startswith("These targets do not show that the wiring matters")
    assert report["warnings"][0] == w["verdict"]["text"]  # where the eye lands first
    assert report["errors"]["fitted"]["fit"] < 1e-8 and by_label(report, "input gain")["verdict"] == "pinned"


def test_a_wiring_test_with_too_few_shuffles_says_it_cannot_tell(box):
    report = fit.run(request(planted(), holdout="leave-one-out", wiring={"families": ["degree"], "draws": 2}))
    verdict = report["wiring_test"]["verdict"]
    assert verdict["shows_wiring"] is None and "cannot show it" in verdict["text"] and "19" in verdict["text"]
