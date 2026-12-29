"""A report's one-sentence result: what each kind says, with the numbers of its own JSON, and nothing for a report that
is damaged or of another kind."""
import json
import pytest
from digitalfly.data import headline, reports

DRIVE = [{"cell_type": "Odor", "side": "both", "value": .5}]


def row(name, before, after, driven=False, changed=False):
    return {"cell_type": name, "baseline": before, "manipulated": after, "change": after - before, "driven": driven,
            "manipulated_type": changed}


def silence(name, side="both"):
    return {"cell_type": name, "side": side, "mode": "silence", "value": None}


def open_loop(rows, interventions=(), drive=DRIVE):
    return {"command": "open-loop", "drive": list(drive), "interventions": list(interventions), "rows": rows,
            "types_measured": len(rows)}


def test_numbers_are_written_as_the_app_writes_them():
    said = {0.17793: "0.178", -0.1363: "−0.136", 0.0008023: "0.00080", 4.7e-5: "4.7e-5", 0: "0", 12.345: "12.35",
            250.4: "250", 8.9e-12: "8.9e-12", 0.0044: "0.0044", 0.00999: "0.010"}
    assert {v: headline.number(v) for v in said} == said
    with pytest.raises(ValueError):
        headline.number(float("nan"))


def test_an_open_loop_result_names_the_largest_change_that_is_a_finding():
    rows = [row("KC", .8, 0, changed=True), row("Odor", .5, .9, driven=True), row("MBON", .0044, 0)]
    assert headline.result_line(open_loop(rows, [silence("KC")])) == \
        "Silencing KC lowered MBON by 100%, from 0.0044 to 0, with Odor driven at 0.5."
    rows += [row("LN", .1, .101)]
    line = headline.result_line(open_loop(rows, [silence("KC", "left"), silence("X")]))
    assert line.startswith("Silencing KC (left) and X lowered MBON the most, by 100%,")  # a larger change than LN's
    assert headline.result_line(open_loop([row("A", 0, .12)], [{**silence("B"), "mode": "scale", "value": .5}])) == \
        "Scaling B ×0.5 raised A from 0 to 0.120, with Odor driven at 0.5."
    assert headline.result_line(open_loop([row("A", .1, .1), row("C", 0, 0)], [silence("B")], drive=[])) == \
        "Silencing B changed none of 2 measured types, with nothing driven."
    assert headline.result_line(open_loop([row("A", .178, .178)])) == "A averaged 0.178, with Odor driven at 0.5."
    assert headline.result_line(open_loop([row("KC", .8, 0, changed=True)], [silence("KC")])) is None


def test_a_trace_says_its_largest_difference_and_when_the_switches_were():
    part = {"driven": False, "manipulated_type": False}
    trace = {"t_ms": [0, 10, 20], "parts": [{"cell_type": "DNa02", **part}],
             "baseline": [[0, .1, .2]], "manipulated": [[0, .1, .05]]}
    report = {"command": "open-loop-trace", "drive": DRIVE, "interventions": [], "trace": trace,
              "events": [{"at_ms": 5, "action": "silence", "cell_type": "KC", "side": "both", "value": None},
                         {"at_ms": 15, "action": "release", "cell_type": "KC", "side": "both", "value": None}]}
    assert headline.result_line(report) == \
        "Silencing KC from 5 to 15 ms lowered DNa02 by 75%, from 0.200 to 0.050 at 20 ms, with Odor driven at 0.5."
    held = {**report, "events": [], "interventions": [silence("KC")]}
    assert headline.result_line(held).startswith("Silencing KC lowered DNa02 by 75%")
    probe = {**report, "events": [], "probe": {"kind": "cut", "source": "A", "target": "B"}}
    assert headline.result_line(probe).startswith("Cutting the connections from A to B lowered DNa02")
    # The percentage belongs to the moment it names. An earlier one can be larger while the difference is smaller.
    early = {**trace, "baseline": [[0, .01, .2]], "manipulated": [[0, .001, .05]]}
    assert "lowered DNa02 by 75%, from 0.200 to 0.050 at 20 ms" in headline.result_line({**report, "trace": early})
    assert headline.result_line({**report, "events": []}) == "DNa02 peaked at 0.100 at 10 ms, with Odor driven at 0.5."


def test_other_gains_say_whether_the_direction_holds():
    def gains(before, after, changes=(silence("KC"),), driven=False):
        rows = [{"cell_type": "KC", "driven": False, "manipulated_type": True, "baseline": [9, 9, 9], "manipulated": [0, 0, 0]},
                {"cell_type": "MBON", "driven": driven, "manipulated_type": False, "baseline": before, "manipulated": after}]
        return headline.result_line({"command": "open-loop-gains", "drive": DRIVE, "interventions": list(changes),
                                     "gain": .001, "gains": [.0005, .001, .002], "rows": rows})
    end = ", with Odor driven at 0.5."
    assert gains([.1, .2, .3], [0, .1, .2]) == "Silencing KC lowered MBON at all 3 gains from 0.00050 to 0.0020" + end
    assert gains([.1, .2, .3], [0, .1, .4]) == \
        "Silencing KC lowered MBON at 2 of 3 gains from 0.00050 to 0.0020 and raised it at one" + end
    assert gains([0, .2, .3], [0, .1, .2]) == \
        "Silencing KC lowered MBON at 2 of 3 gains from 0.00050 to 0.0020, and moved it by less than 1% at the other" + end
    assert gains([.5, .2, .3], [.499, .1, .2]) == gains([0, .2, .3], [0, .1, .2])  # under 1% has no direction
    assert gains([.1] * 3, [.1] * 3) == \
        "Silencing KC moved MBON by less than 1% at all 3 gains from 0.00050 to 0.0020" + end
    # Without a change the line gives the range of the most active type that is not set by hand.
    assert gains([.1, .2, .3], [.1, .2, .3], changes=()) == \
        "MBON averaged 0.100 to 0.300 over 3 gains from 0.00050 to 0.0020" + end
    assert gains([.1, .2], [.1, .2]) is None and gains([.1] * 3, [0] * 3, driven=True) is None


def test_a_scan_leaves_driven_types_out_and_a_comparison_places_the_wiring():
    rows = [{"cell_type": "Odor", "target_activity": 0, "change": -.2, "error": None, "driven": True},
            {"cell_type": "KC", "target_activity": .05, "change": -.15, "error": None, "driven": False},
            {"cell_type": "Bad", "target_activity": None, "change": None, "error": "no", "driven": False}]
    scan = {"command": "open-loop-scan", "drive": DRIVE, "mode": "silence", "value": None, "target": ["MBON"],
            "baseline_target_activity": .2, "types_scanned": 3, "rows": rows}
    assert headline.result_line(scan) == ("Of 3 types silenced one by one, KC lowered MBON the most, by 75%, from 0.200 "
                                          "to 0.050, with Odor driven at 0.5.")
    score = "open_loop.activity.MBON"

    def family(name, low, high, p, mode="fixed"):
        return {"family": name, "mode": mode,
                "scores": {score: {"real": .2, "n": 20, "min": low, "max": high, "p_two_sided": p}}}
    spec = {"open_loop": {"drive": [], "manipulations": [{"name": "KC", "mode": "silence"}], "measure": ["MBON"]}}
    nulls = {"command": "nulls", "modes": ["fixed", "retuned"], "scores": ["builtin", spec],
             "comparison": {"real": {"scores": {"steering_contrast": 1, score: .2}},
                            "families": [family("weights", 0, .1, .095), family("degree-sign", .1, .3, .7),
                                         family("degree", 0, 1, .5, "retuned")]}}
    assert headline.result_line(nulls) == ("The activity of MBON with KC silenced, 0.200, is above all 20 weights shuffles "
                                           "(p 0.095) and among the 20 degree by-sign shuffles (p 0.700). "
                                           "With 20 draws p cannot be lower than 0.095.")
    nulls["comparison"]["families"] = [family("weights", .1, .3, .7)]  # not beyond the draws, so nothing to add
    assert headline.result_line(nulls).endswith("is among the 20 weights shuffles (p 0.700).")


def test_the_lowest_p_of_many_draws_is_not_rounded_to_zero():
    assert headline._floor(20) == "0.095" and headline._floor(1) == "1.000"
    assert headline._floor(9999) == "0.00020"


def test_a_comparison_that_changed_something_opens_on_the_change():
    families = [{"family": "degree", "mode": "fixed", "scores": {
        "open_loop.activity.M": {"real": .1, "n": 9, "min": 0, "max": 1, "p_two_sided": 1},
        "open_loop.change.M": {"real": -.2, "n": 9, "min": -.1, "max": 0, "p_two_sided": .2}}}]
    real = {k: s["real"] for k, s in families[0]["scores"].items()}
    spec = {"open_loop": {"manipulations": [{"name": "KC", "side": "left", "mode": "scale"}]}}
    report = {"command": "nulls", "modes": ["fixed"], "scores": [spec],
              "comparison": {"real": {"scores": real}, "families": families}}
    assert headline.result_line(report) == \
        "The change in M with KC (left) changed, −0.200, is below all 9 degree shuffles (p 0.200). " \
        "With 9 draws p cannot be lower than 0.200."


def test_a_fit_and_a_scorecard_say_what_does_not_count_as_evidence():
    fit = {"command": "fit", "settings": [{"label": "global gain"}], "targets": [{}, {}],
           "errors": {"fitted": {"defaults": .034, "fit": .001}, "held_out": None}}
    assert headline.result_line(fit) == \
        "Fitting global gain took the error on 2 targets from 0.034 to 0.0010. No target was held out."
    fit["errors"]["held_out"] = {"fitted": .5, "defaults": .034}
    assert headline.result_line(fit).endswith("On targets held out it was 0.500.")
    card = {"format": "digitalfly-scorecard", "summary": {"pass": 1, "partial": 0, "fail": 1, "scored": 2},
            "tests": [{"status": "pass", "by_construction": "x"}, {"status": "fail"}, {"status": "blocked"}]}
    assert headline.result_line(card) == \
        "1 of 2 scored tests passed, 1 of them by construction. 1 could not be scored."


def test_a_damaged_or_other_report_has_no_line():
    good = open_loop([row("A", .1, .2)], [silence("B")])
    for key in ("drive", "interventions", "rows"):
        for wrong in (None, 7, [None], "x"):
            assert headline.result_line({**good, key: wrong}) is None, (key, wrong)
        assert headline.result_line({k: v for k, v in good.items() if k != key}) is None
    assert headline.result_line(open_loop([row("A", float("nan"), .2)], [silence("B")])) is None
    for other in ({}, {"command": "jump"}, {"command": ["open-loop"]}, {"command": None}):
        assert headline.result_line(other) is None and not headline.has_line(other)


def test_the_list_reads_on_for_the_line_of_a_long_report_and_no_further(tmp_path, monkeypatch):
    folder = tmp_path / "runs/toolkit"
    folder.mkdir(parents=True)
    rows = [{"cell_type": f"T{i}", "target_activity": .1, "change": -.1 - i / 1e5, "error": None, "driven": False}
            for i in range(1500)]
    scan = {"command": "open-loop-scan", "drive": DRIVE, "mode": "silence", "value": None, "target": ["MBON"],
            "baseline_target_activity": .2, "types_scanned": len(rows), "rows": rows, "provenance": {}}
    path = folder / "scan.json"
    path.write_text(json.dumps(scan, indent=1))
    assert path.stat().st_size > reports.HEAD_BYTES
    line = reports.list_reports(tmp_path)[0][0]["result"]
    assert line.startswith("Of 1,500 types silenced one by one, T1499 lowered MBON the most")
    monkeypatch.setattr(reports, "RESULT_BYTES", reports.HEAD_BYTES + 1)
    reports._header.cache_clear()
    assert reports.list_reports(tmp_path)[0][0]["result"] is None  # out of reach: no line, and no guess
    assert reports.report_detail(tmp_path, "scan")["result"] == line  # opening it reads the whole file
