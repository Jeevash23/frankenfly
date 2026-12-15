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
    assert "pinned" not in (sign["verdict"], gain["verdict"])
    assert any("trades off" in s["text"] or "do not pin" in s["text"] for s in (sign, gain))
    assert any("fewer distinct fitted observations (2) than free settings (3)" in w for w in report["warnings"])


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


# ------------------------------------------------------------------------------------------------- what it warns of

def test_contradictory_targets_and_one_target_for_many_settings_are_said_in_words(box):
    contradict = [target("OUT", .5, .1), target("OUT", .5, .4)]
    report = fit.run(request(contradict, holdout="none"))
    assert any("No fitted target is met" in w for w in report["warnings"])
    assert [t["fitted"]["a"] for t in report["targets"]] == pytest.approx([.25, .25], abs=1e-6)  # the compromise
    assert any("fewer distinct fitted observations (1) than free settings (3)" in w for w in report["warnings"])
    one = fit.run(request([target("OUT", .5, .2)], holdout="none",
                          free=[{"kind": "global_gain"}, {"kind": "input_gain"}, {"kind": "sign", "part": "U1"},
                                {"kind": "multiplier", "part": "U1"}, {"kind": "multiplier", "part": "IN"}]))
    assert any("fewer distinct fitted observations (1) than free settings (5)" in w for w in one["warnings"])
    assert any(s["verdict"] != "pinned" for s in one["settings"])


def test_a_best_answer_on_a_bound_and_a_sign_near_zero_are_warned_of(box):
    targets = planted()
    report = fit.run(request(targets, holdout="none",
                             free=[{"kind": "global_gain", "low": .001, "high": .01}, {"kind": "sign", "part": "U1"}]))
    gain = by_label(report, "global gain")
    assert gain["on_bound"] and any("sits on its bound" in w for w in report["warnings"])
    # OUT2 reads U2 through OUT: a target asking OUT2 to stay where U2 adds nothing leaves its sign near zero.
    base = fit.plan(request([target("OUT2", .5)], holdout="none", free=[{"kind": "sign", "part": "U2"}]))
    ctx = fit.Context(base["parameters"], Path(base["circuit_path"]), base["settings"], base["targets"], 60, 20, 0)
    value = ctx.observe([0.], [0])[0]["a"]
    near = fit.run(request([target("OUT2", .5, value)], holdout="none", free=[{"kind": "sign", "part": "U2"}],
                           starts=1))
    assert any("sits near zero" in w for w in near["warnings"])


def test_held_out_error_no_better_than_the_defaults_is_warned_of(box):
    targets = planted()
    targets.append({**target("OUT2", .5, .0), "held_out": True})  # U2 is never fitted, OUT2 never matches 0
    report = fit.run(request(targets))
    assert report["holdout"]["mode"] == "chosen" and report["holdout"]["held_out_targets"] == [5]
    assert any("does not help on the held-out targets" in w for w in report["warnings"])
    assert report["targets"][4]["role"] == "held out"


# ------------------------------------------------------------------------------------------------- limits and refusals

@pytest.mark.parametrize("change, words", [
    ({"targets": []}, "at least 1"),
    ({"free": []}, "at least 1"),
    ({"free": [{"kind": "sign"}]}, "names one cell type"),
    ({"free": [{"kind": "global_gain"}] * 13}, "at most 12"),
    ({"starts": 17}, "less than or equal to 16"),
    ({"targets": [{**target("OUT", .5), "value": None}]}, "gives a value"),
    ({"targets": [{**target("OUT", .5), "relation": "above", "value": None, "compare": "unmanipulated"}]},
     "needs a manipulation"),
    ({"targets": [{**target("OUT", .5), "value": float("nan")}]}, "finite"),
    ({"wiring": {"families": ["degree"], "draws": 51}}, "less than or equal to 50"),
    ({"wiring": {"families": ["degree", "weights", "side"], "draws": 40}}, "At most 100 shuffled wirings"),
])
def test_malformed_requests_are_refused_by_the_model(box, change, words):
    body = {**request([target("OUT", .5)]).model_dump(mode="json", exclude_unset=True), **change}
    with pytest.raises(Exception, match=words):
        fit.FitRequest.model_validate(body)


@pytest.mark.parametrize("free, targets, more, words", [
    (None, [target("NOPE", .5)], {}, "has no cell type named 'NOPE'"),
    (None, [target("out", .5)], {}, "Did you mean OUT"),
    ([{"kind": "sign", "part": "K"}], [target("OUT", .5)], {}, "already have a sign"),
    ([{"kind": "sign", "part": "U1", "low": -.5}], [target("OUT", .5)], {}, "bounds cannot be changed"),
    ([{"kind": "multiplier", "part": "U1", "high": 3}], [target("OUT", .5)], {}, "0 ≤ low < high ≤ 2"),
    ([{"kind": "global_gain", "low": 0}], [target("OUT", .5)], {}, "must be above 0"),
    ([{"kind": "global_gain"}, {"kind": "global_gain"}], [target("OUT", .5)], {}, "repeats the global gain"),
    (None, [{**target("OUT", .5), "held_out": True}], {}, "Every target is held out"),
    (None, [target("OUT", .5)], {"holdout": "leave-one-out"}, "at least two targets"),
    (None, [target("OUT", v / 10) for v in range(9)], {"holdout": "leave-one-out"}, "at most 8 targets"),
    (None, [target("OUT", .5)], {"holdout": "chosen"}, "Mark at least one target"),
    (None, [target("OUT", .5)], {"parameters": {"dynamics": "spiking"}}, "needs rate dynamics"),
    (None, [target("OUT", .5)], {"wiring": {"families": ["strength-sa"]}}, "cannot use the strength-sa family"),
    (None, [target("OUT", .5)], {"starts": 16, "evaluations": 1000, "ms": 2000, "average_ms": 100,
                                 "wiring": {"families": ["degree", "weights"], "draws": 50}}, "Use fewer starts"),
])
def test_requests_that_cannot_run_are_refused_before_anything_runs(box, free, targets, more, words):
    with pytest.raises(fit.FitRefused, match=words):
        fit.plan(request(targets, free=free, **more))


def test_a_whole_brain_fit_is_refused(box, monkeypatch):
    monkeypatch.setitem(fit.LIMITS, "neurons", 11)
    with pytest.raises(fit.FitRefused, match="limited to brains of at most 11 neurons"):
        fit.plan(request([target("OUT", .5)]))


def test_parts_may_be_one_side_pooled_types_or_a_saved_set(box, tmp_path):
    from digitalfly.data import partsets
    single = {**target("OUT", .5), "measure": {"type": "OUT", "side": "left"}}
    fit.plan(request([single]))  # fine: OUT has a left neuron
    pooled = {**target("OUT", .5), "measure": {"types": ["OUT", "OUT2"], "name": "Outputs"}}
    plan = fit.plan(request([pooled]))
    assert plan["targets"][0]["measure"] == {"side": "both", "types": ["OUT", "OUT2"], "name": "Outputs"}
    assert "Want Outputs at 0." in plan["targets"][0]["text"]
    saved = partsets.create(partsets.PartSetRequest(circuit="fitbox", name="Both outs", parts=["OUT", "OUT2"]))
    plan = fit.plan(request([{**target("OUT", .5), "measure": {"set": saved["id"]}}]))
    assert plan["targets"][0]["measure"]["set"]["name"] == "Both outs"
    report = fit.run(request([{**target("OUT", .5), "measure": {"set": saved["id"]}}], holdout="none"))
    assert "the set 'Both outs'" in report["targets"][0]["text"]
    with pytest.raises(fit.FitRefused, match="no saved set"):
        fit.plan(request([{**target("OUT", .5), "measure": {"set": "a" * 12}}]))
    with pytest.raises(fit.FitRefused, match="no cell type named 'NOPE'"):
        fit.plan(request([{**target("OUT", .5), "measure": {"types": ["OUT", "NOPE"]}}]))
    with pytest.raises(Exception, match="one cell type"):
        fit.FitPart.model_validate({"type": "OUT", "types": ["OUT"]})


# ------------------------------------------------------------------------------------------------- determinism

def test_the_report_does_not_depend_on_the_number_of_workers(box):
    body = request(planted(), holdout="leave-one-out", wiring={"families": ["degree"], "draws": 2})
    one, two = fit.run(body, workers=1), fit.run(body, workers=2)
    for r in (one, two):
        r.pop("seconds")
    assert json.dumps(one, sort_keys=True, default=str) == json.dumps(two, sort_keys=True, default=str)


def test_the_same_seed_gives_the_same_starts_and_another_seed_others(box):
    a = fit.run(request(planted(), holdout="none", starts=3))
    b = fit.run(request(planted(), holdout="none", starts=3, fit_seed=7))
    assert [s["from"] for s in a["starts"]][0] == [s["from"] for s in b["starts"]][0]  # the defaults first
    assert [s["from"] for s in a["starts"]][1:] != [s["from"] for s in b["starts"]][1:]


# ------------------------------------------------------------------------------------------------- saving and using

def test_a_saved_fitted_brain_runs_in_open_loop_as_fitted_and_gives_the_fitted_numbers(box):
    targets = planted()
    targets[0]["source"] = "A planted target (test)."
    report = fit.run(request(targets, holdout="none", note="Can the fit find the planted settings?"))
    parent_bytes = (box / "fitbox.json").read_bytes()
    saved = fit.save(report, "planted")
    assert saved["name"] == "edit-fit-planted" and saved["title"].startswith("FITTED, not measured: Fit box")
    assert (box / "fitbox.json").read_bytes() == parent_bytes  # the parent never changes
    data = connectome.load_circuit("edit-fit-planted")
    block = data.provenance["fit"]
    assert block["targets"][0]["source"] == "A planted target (test)." and block["errors"] == report["errors"]
    assert block["optimiser"] == report["optimiser"] and "not measured" in block["label"]
    assert data.defaults["suggested_parameters"]["global_gain"] == pytest.approx(.02, rel=1e-4)
    assert data.defaults["suggested_label"].startswith("fitted:")
    assert connectome.structure_label(data).startswith("fitted: a what-if copy of fitbox")
    assert connectome.signs_label(data).startswith("fitted:") and "set by a fit" in connectome.signs_label(data)
    assert "unknown (set inhibitory by a fit)" in data.sign_rule["signs"]
    assert data.edit["note"] == "Can the fit find the planted settings?"
    listed = next(c for c in connectome.list_circuits() if c["name"] == "edit-fit-planted")
    assert listed["fitted"]["parameters"]["global_gain"] == pytest.approx(.02, rel=1e-4) and "edited" in listed
    assert [f["name"] for f in fit.list_fits()] == ["edit-fit-planted"]
    parameters, standing = fit.as_fitted("edit-fit-planted")
    p = ConnectomeParameters.model_validate({**parameters, "circuit": "edit-fit-planted"})
    for t, row in zip(report["targets"], targets):
        got = toolkit.open_loop(p, drive=row["drive"], measure=[row["measure"]["type"]], ms=FAST["ms"],
                                average_ms=FAST["average_ms"], standing=standing)
        assert got["rows"][0]["baseline"] == pytest.approx(t["fitted"]["a"], abs=1e-12)
    with pytest.raises(edits.EditConflict, match="exists already"):
        fit.save(report, "planted")
    assert fit.save(report, "planted", replace=True)["replaced"]
    with pytest.raises(edits.EditConflict, match="in use"):
        fit.save(report, "planted", replace=True, in_use={"edit-fit-planted"})
    with pytest.raises(ValueError, match="not a fitted brain"):
        fit.as_fitted("fitbox")


def test_multipliers_are_saved_as_standing_output_scaling_that_open_loop_applies_in_both_runs(box):
    free = [{"kind": "multiplier", "part": "U1", "low": .2, "high": 2}]
    ctx_plan = fit.plan(request([target("OUT", .5)], free=free, holdout="none"))
    ctx = fit.Context(ctx_plan["parameters"], Path(ctx_plan["circuit_path"]), ctx_plan["settings"],
                      ctx_plan["targets"], 60, 20, 0)
    targets = [{**target("OUT", lv), "value": ctx.observe([1.6], [0])[0]["a"]} for lv in (.5,)]
    targets[0]["value"] = ctx.observe([1.6], [0])[0]["a"]
    manip = {**target("U1", .5), "manipulations": [{"name": "K", "mode": "silence"}], "relation": "above",
             "value": None, "compare": "unmanipulated"}
    report = fit.run(request(targets + [manip], free=free, holdout="none", parameters={
        "synapse_threshold": 1, "global_gain": .005, "other_transmitters": "excitatory"}))
    assert report["standing"] and report["standing"][0]["name"] == "U1" and report["operations"] == []
    saved = fit.save(report, "multiplied")
    assert saved["title"].startswith("FITTED, not measured")
    parameters, standing = fit.as_fitted("edit-fit-multiplied")
    assert standing == report["standing"] and parameters["other_transmitters"] == "excitatory"
    p = ConnectomeParameters.model_validate({**parameters, "circuit": "edit-fit-multiplied"})
    got = toolkit.open_loop(p, drive=targets[0]["drive"], measure=["OUT"], ms=60, average_ms=20, standing=standing)
    assert got["rows"][0]["baseline"] == pytest.approx(report["targets"][0]["fitted"]["a"], abs=1e-12)
    assert got["standing"][0]["cell_type"] == "U1" and got["interventions"] == []
    plain = toolkit.open_loop(p, drive=targets[0]["drive"], measure=["OUT"], ms=60, average_ms=20)
    assert "standing" not in plain and plain["rows"][0]["baseline"] != got["rows"][0]["baseline"]
    scan = toolkit.open_loop_scan(p, ["OUT"], targets[0]["drive"], cell_types=["K"], ms=60, average_ms=20,
                                  standing=standing)
    assert scan["baseline_target_activity"] == pytest.approx(got["rows"][0]["baseline"], abs=1e-12)
    with pytest.raises(ValueError, match="output multipliers only"):
        toolkit.open_loop(p, drive=targets[0]["drive"], standing=[{"name": "K", "mode": "silence"}])


def test_saving_refuses_a_brain_that_changed_since_the_fit(box):
    report = fit.run(request(planted(), holdout="none"))
    report["circuit_sha256"] = "0" * 64
    with pytest.raises(edits.EditRefused, match="changed since the fit"):
        fit.save(report, "stale")
    with pytest.raises(edits.EditRefused, match="not a fit report"):
        fit.save({"command": "open-loop"}, "x")


# ------------------------------------------------------------------------------------------------- other brains

def test_a_fly_brain_with_a_body_and_no_unknown_signs_fits_its_gains_and_saves_as_format_3(box):
    from conftest import toy_circuit, write_circuit
    write_circuit(box)
    header, neurons, edges = toy_circuit("full-brain")
    header["provenance"].update(citations=["A test fixture."], sources=[{"name": "none", "sha256": "0" * 64}])
    (box / "full-brain.json").write_text(json.dumps({**header, "neurons": neurons, "edges": edges}))
    body = fit.FitRequest.model_validate({
        "circuit": "full-brain", "free": [{"kind": "global_gain", "low": 1e-3, "high": .2}],
        "targets": [{"drive": [{"cell_type": "LCa", "value": .5}], "measure": {"type": "DNx"}, "relation": "above",
                     "compare": {"type": "Inh"}, "margin": .01}], "holdout": "none", **FAST})
    with pytest.raises(fit.FitRefused, match="already have a sign"):
        fit.plan(fit.FitRequest.model_validate({**body.model_dump(exclude_unset=True),
                                                "free": [{"kind": "sign", "part": "DNx"}]}))
    report = fit.run(body)
    assert report["errors"]["fitted"]["fit"] == 0
    with pytest.raises(edits.EditRefused, match="lacks citations"):  # format 2 without the provenance format 3 needs
        fit.save({**report, "circuit": "toy-brain", "circuit_sha256": connectome.load_circuit("toy-brain").sha256},
                 "toy")
    saved = fit.save(report, "toy")
    copy = connectome.load_circuit("edit-fit-toy")
    assert copy.version == 3 and copy.classic_fly and copy.body == "fly" and saved["report"]["operations"] == []
    assert copy.defaults["suggested_parameters"]["global_gain"] == report["fitted_parameters"]["global_gain"]


def test_relative_weights_fit_a_region_sign_and_the_saved_copy_agrees(tmp_path, monkeypatch):
    from digitalfly.data import importer
    from test_region_level import region_recipe
    folder = tmp_path / "local"
    monkeypatch.setattr(connectome, "LOCAL_DIR", folder)
    importer.build(region_recipe(tmp_path), out_dir=folder)
    body = fit.FitRequest.model_validate({
        "circuit": "toy-cortex", "suggested": True,
        "free": [{"kind": "global_gain", "low": .2, "high": .95}, {"kind": "sign", "part": "M"}],
        "targets": [{"drive": [{"cell_type": "V", "value": .5}], "measure": {"type": "F"}, "relation": "below",
                     "compare": {"type": "M"}, "margin": .001},
                    {"drive": [{"cell_type": "V", "value": .5}], "measure": {"type": "M"}, "relation": "equals",
                     "value": .05}], "holdout": "none", **FAST})
    report = fit.run(body)
    assert report["check"]["largest_difference"] == 0
    assert "relative weights" in report["labels"]["weights"]


def test_an_edited_parent_can_be_fitted_and_its_chain_is_kept(box):
    edits.save("fitbox", [{"op": "cut", "pre": {"types": ["K"]}, "post": {"types": ["OUT"]}}], name="no-k")
    body = fit.FitRequest.model_validate({**request(planted(), holdout="none").model_dump(exclude_unset=True),
                                          "circuit": "edit-no-k"})
    report = fit.run(body)
    assert report["labels"]["structure"].startswith("edited:")
    fit.save(report, "on-edit")
    chain = connectome.load_circuit("edit-fit-on-edit").edit["chain"]
    assert [c["kind"] for c in chain] == ["measured", "edited"]
