"""Open loop over time (toolkit.open_loop_trace and step_open_loop): the activity of every measured part sampled
through a run, with a timetable of switches. Checked against open_loop itself (the same numbers when nothing is
switched), for chunking and recording intervals that must not change the dynamics, for switches that end and replace
each other without resetting the state, and for every refusal. Circuits: the committed fly circuits, the synthetic
mini brain of test_open_brain (no body, a self-connection) and, when imported here, the worm and the human cortex."""
import json
import math
import subprocess
import sys
from pathlib import Path
import numpy as np
import pytest
from test_open_brain import recipe
from digitalfly import toolkit
from digitalfly.api.models import ConnectomeParameters, Interventions
from digitalfly.data import importer
from digitalfly.neural import connectome

ROOT = Path(__file__).resolve().parents[2]
FLY = ConnectomeParameters(circuit="fafb783-dna02")
FLY_DRIVE = [("LC10a", "both", .5), ("LC10b", "both", .5)]
FLY_MEASURE = ["DNa02", "AOTU019", "AOTU025", "LC10a"]


@pytest.fixture
def mini(tmp_path, monkeypatch):
    folder = tmp_path / "local"
    monkeypatch.setattr(connectome, "LOCAL_DIR", folder)
    importer.build(recipe(tmp_path), out_dir=folder)
    return ConnectomeParameters(circuit="mini-brain", global_gain=.05, synapse_threshold=1)


def last_window_mean(series, t_ms, ms, window):
    """The mean of the samples taken after each of the last `window` steps (record_every_ms=1)."""
    t = np.asarray(t_ms)
    keep = t > ms - window
    assert keep.sum() == window
    return np.asarray(series)[:, keep].mean(axis=1)


# ----------------------------------------------------------------------------------- the same numbers as open_loop

@pytest.mark.parametrize("dynamics, manipulation", [
    ("rate", {"name": "AOTU025", "mode": "silence"}),
    ("rate", {"name": "AOTU019", "side": "left", "mode": "scale", "value": .4}),
    ("spiking", {"name": "AOTU025", "mode": "activate", "value": 80}),
])
def test_without_events_it_gives_open_loops_numbers(dynamics, manipulation):
    p = FLY.model_copy(update={"dynamics": dynamics})
    ms, window = (300, 100) if dynamics == "rate" else (120, 60)
    plain = toolkit.open_loop(p, [manipulation], FLY_DRIVE, FLY_MEASURE, ms, window, seed=4)
    trace = toolkit.open_loop_trace(p, [manipulation], FLY_DRIVE, FLY_MEASURE, ms, window, seed=4, record_every_ms=1)
    # The end-of-run table is open_loop's, number for number.
    assert trace["rows"] == plain["rows"]
    for key in ("circuit", "species", "body", "dynamics", "ms", "average_ms", "seed", "drive", "interventions",
                "counts", "signs", "units"):
        assert trace[key] == plain[key], key
    assert {k: v for k, v in trace["labels"].items() if k != "switches"} == plain["labels"]
    # The mean of the recorded samples over the final window is open_loop's mean, to 1e-12.
    series = trace["trace"]
    order = [p_["cell_type"] for p_ in series["parts"]]
    rows = {r["cell_type"]: r for r in plain["rows"]}
    for label in ("baseline", "manipulated"):
        means = last_window_mean(series[label], series["t_ms"], ms, window)
        expected = np.array([rows[name][label] for name in order])
        assert np.abs(means - expected).max() < 1e-12, label
    assert series["t_ms"][0] == 0 and series["t_ms"][-1] == ms and len(series["t_ms"]) == ms + 1


def test_sides_are_recorded_for_parts_with_both_sides():
    trace = toolkit.open_loop_trace(FLY, [{"name": "AOTU025", "side": "left", "mode": "silence"}], FLY_DRIVE,
                                    FLY_MEASURE, 200, 50, record_every_ms=1)
    plain = toolkit.open_loop(FLY, [{"name": "AOTU025", "side": "left", "mode": "silence"}], FLY_DRIVE, FLY_MEASURE,
                              200, 50)
    series, rows = trace["trace"], {r["cell_type"]: r for r in plain["rows"]}
    for k, part in enumerate(series["parts"]):
        for side in ("left", "right"):
            assert series[f"manipulated_{side}"][k] is not None
            change = last_window_mean([series[f"manipulated_{side}"][k]], series["t_ms"], 200, 50)[0] - \
                last_window_mean([series[f"baseline_{side}"][k]], series["t_ms"], 200, 50)[0]
            assert change == pytest.approx(rows[part["cell_type"]][f"change_{side}"], abs=1e-12)


@pytest.mark.parametrize("dynamics", ["rate", "spiking"])
def test_chunks_and_recording_intervals_never_change_the_dynamics(dynamics):
    p = FLY.model_copy(update={"dynamics": dynamics})
    model = toolkit._open_model(p)
    data = model.data
    drive = toolkit._drive_vector(data, FLY_DRIVE)
    switches = toolkit._interventions([{"name": "AOTU025", "mode": "silence"}])
    parts = np.array([data.type_names.index(t) for t in FLY_MEASURE])

    def run(chunks, every):
        model.reset(7)
        t, times, values = 0, [], []
        for steps in chunks:
            step = toolkit.step_open_loop(model, switches, drive, steps, start_ms=t, record_every_ms=every, parts=parts)
            times += step["t_ms"]
            values.append(step["mean"])
            t += steps
        return times, np.concatenate(values), model.activity.copy()
    whole = run([90], 1)
    for chunks in ([1, 1, 88], [13, 40, 37], [45, 45]):
        cut = run(chunks, 1)
        assert cut[0] == whole[0] and np.array_equal(cut[1], whole[1]) and np.array_equal(cut[2], whole[2]), chunks
    every = run([17, 73], 5)
    assert every[0] == list(range(5, 91, 5)) and np.array_equal(every[1], whole[1][4::5])
    assert np.array_equal(every[2], whole[2])  # the final state is the same whatever was recorded


def test_the_recording_interval_never_changes_the_end_table():
    one = toolkit.open_loop_trace(FLY, [{"name": "AOTU025", "mode": "silence"}], FLY_DRIVE, FLY_MEASURE, 250, 80,
                                  record_every_ms=1)
    seven = toolkit.open_loop_trace(FLY, [{"name": "AOTU025", "mode": "silence"}], FLY_DRIVE, FLY_MEASURE, 250, 80,
                                    record_every_ms=7)
    assert one["rows"] == seven["rows"]
    t = seven["trace"]["t_ms"]
    assert t[0] == 0 and t[-1] == 250 and t[1:-1] == list(range(7, 250, 7))  # and the end, off the interval
    index = [one["trace"]["t_ms"].index(x) for x in t]
    assert np.array_equal(np.asarray(seven["trace"]["manipulated"]), np.asarray(one["trace"]["manipulated"])[:, index])


def test_spiking_traces_repeat_with_their_seed():
    p = FLY.model_copy(update={"dynamics": "spiking"})
    events = [{"at_ms": 40, "action": "activate", "cell_type": "AOTU025", "value": 60}]
    a = toolkit.open_loop_trace(p, [], FLY_DRIVE, FLY_MEASURE, 100, 50, seed=3, events=events, record_every_ms=5)
    b = toolkit.open_loop_trace(p, [], FLY_DRIVE, FLY_MEASURE, 100, 50, seed=3, events=events, record_every_ms=5)
    c = toolkit.open_loop_trace(p, [], FLY_DRIVE, FLY_MEASURE, 100, 50, seed=4, events=events, record_every_ms=5)
    assert json.dumps(a) == json.dumps(b)
    assert a["trace"]["manipulated"] != c["trace"]["manipulated"]


def test_the_same_numbers_with_one_thread_or_several(tmp_path):
    code = ("import json, sys; sys.path.insert(0, 'backend/src')\n"
            "from digitalfly import toolkit\nfrom digitalfly.api.models import ConnectomeParameters\n"
            "r = toolkit.open_loop_trace(ConnectomeParameters(circuit='fafb783-steering'), [], [('LC10a', 'both', .5)],"
            " ['DNa02', 'DNp09'], 150, 50, events=[{'at_ms': 60, 'action': 'silence', 'cell_type': 'AOTU025'}],"
            " record_every_ms=3)\nprint(json.dumps(r))")
    outputs = []
    for threads in ("1", "4"):
        env = {"PATH": "/usr/bin:/bin", "OMP_NUM_THREADS": threads, "OPENBLAS_NUM_THREADS": threads,
               "MKL_NUM_THREADS": threads}
        outputs.append(subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True,
                                      check=True).stdout)
    assert outputs[0] == outputs[1]


# ------------------------------------------------------------------------------------------------- the timetable

def test_an_event_at_zero_is_a_manipulation_from_the_start(mini):
    drive = [("SensA", "both", .5)]
    given = toolkit.open_loop_trace(mini, [{"name": "InhC", "mode": "silence"}], drive, None, 200, 50,
                                    record_every_ms=2)
    timed = toolkit.open_loop_trace(mini, [], drive, None, 200, 50, record_every_ms=2,
                                    events=[{"at_ms": 0, "action": "silence", "cell_type": "InhC"}])
    assert given["rows"] == timed["rows"] and given["trace"]["manipulated"] == timed["trace"]["manipulated"]
    assert given["trace"]["baseline"] == timed["trace"]["baseline"]


def test_activity_recovers_after_a_silence_ends(mini):
    drive = [("SensA", "both", .5)]
    r = toolkit.open_loop_trace(mini, [{"name": "InterB", "mode": "silence"}], drive, None, 900, 50,
                                record_every_ms=1, events=[{"at_ms": 200, "action": "release", "cell_type": "InterB"}])
    s = r["trace"]
    k = [p["cell_type"] for p in s["parts"]].index("InterB")
    out = [p["cell_type"] for p in s["parts"]].index("OutD")
    t = s["t_ms"]
    assert s["manipulated"][k][t.index(200)] == 0  # held at rest up to the switch
    assert s["manipulated"][k][t.index(201)] > 0  # and free from it, from where it was
    assert s["manipulated"][out][t.index(200)] < s["baseline"][out][t.index(200)]
    # Rate dynamics are deterministic and settle: once released, the run returns to the baseline.
    assert s["manipulated"][k][-1] == pytest.approx(s["baseline"][k][-1], abs=1e-6)
    assert s["manipulated"][out][-1] == pytest.approx(s["baseline"][out][-1], abs=1e-6)
    assert [e["action"] for e in r["events"]] == ["release"] and r["events"][0]["ends"][0]["mode"] == "silence"


def test_activation_and_scaling_let_go_cleanly(mini):
    drive = [("SensA", "both", .5)]
    events = [{"at_ms": 0, "action": "activate", "cell_type": "InhC", "value": .9},
              {"at_ms": 150, "action": "release", "cell_type": "InhC"},
              {"at_ms": 150, "action": "scale", "cell_type": "InterB", "value": .2},
              {"at_ms": 300, "action": "release", "cell_type": "InterB"}]
    r = toolkit.open_loop_trace(mini, [], drive, None, 900, 50, record_every_ms=1, events=events)
    s = r["trace"]
    names = [p["cell_type"] for p in s["parts"]]
    t = s["t_ms"]
    inh = names.index("InhC")
    assert s["manipulated"][inh][t.index(150)] == pytest.approx(.9)  # clamped up to the release
    assert s["manipulated"][inh][t.index(151)] < .9  # then it relaxes from the clamp, never jumps back to 0
    inter = names.index("InterB")
    # Scaled output shows in the activity while it lasts and stops with the release.
    during = s["manipulated"][inter][t.index(299)]
    assert during < s["baseline"][inter][t.index(299)]
    for k in range(len(names)):
        assert s["manipulated"][k][-1] == pytest.approx(s["baseline"][k][-1], abs=1e-6), names[k]
    assert max(abs(x["change"]) for x in r["rows"]) < 1e-6


def test_the_spiking_network_lets_go_of_activation_and_scaling():
    p = FLY.model_copy(update={"dynamics": "spiking"})
    model = toolkit._open_model(p)
    drive = toolkit._drive_vector(model.data, FLY_DRIVE)
    model.reset(1)
    on = toolkit._interventions([{"name": "AOTU025", "mode": "activate", "value": 90},
                                 {"name": "AOTU019", "mode": "scale", "value": .3}])
    toolkit.step_open_loop(model, on, drive, 20)
    assert model.spiking.scaled_weights is not None
    assert not np.array_equal(model.spiking.refractory, model.spiking.base_refractory)
    toolkit.step_open_loop(model, Interventions(), drive, 1, start_ms=20)
    assert model.spiking.scaled_weights is None and len(model.spiking.activated) == 0
    assert np.array_equal(model.spiking.refractory, model.spiking.base_refractory)


def test_a_later_event_for_the_same_part_replaces_the_earlier_one(mini):
    events = [{"at_ms": 50, "action": "scale", "cell_type": "InterB", "value": .5},
              {"at_ms": 100, "action": "silence", "cell_type": "InterB", "side": "left"},
              {"at_ms": 150, "action": "scale", "cell_type": "InterB", "value": 1.5}]
    r = toolkit.open_loop_trace(mini, [], [("SensA", "both", .5)], ["InterB"], 250, 50, record_every_ms=1,
                                events=events)
    ev = r["events"]
    assert "replaces" not in ev[0]
    # A one-side switch replaces its own side only: the right keeps the scaling, and the report says so.
    assert ev[1]["replaces"] == [{"cell_type": "InterB", "side": "left", "mode": "scale", "value": .5}]
    assert ev[1]["keeps"] == [{"cell_type": "InterB", "side": "right", "mode": "scale", "value": .5}]
    assert ev[1]["effect"] == "Replaces InterB (left) scaled ×0.5. InterB (right) stays scaled ×0.5."
    # A both-sides switch replaces both.
    assert ev[2]["replaces"] == [{"cell_type": "InterB", "side": "right", "mode": "scale", "value": .5},
                                 {"cell_type": "InterB", "side": "left", "mode": "silence", "value": None}]
    s = r["trace"]
    left = s["manipulated_left"][0]
    t = s["t_ms"]
    assert all(left[t.index(x)] == 0 for x in range(101, 151))  # silenced on the left only, from 100
    assert s["manipulated_right"][0][t.index(140)] > 0
    assert left[t.index(200)] > 0  # the scaling replaced it
    assert r["switches"][2]["interventions"] == [{"cell_type": "InterB", "side": "right", "mode": "scale", "value": .5},
                                                 {"cell_type": "InterB", "side": "left", "mode": "silence",
                                                  "value": None}]
    assert r["switches"][-1]["interventions"] == [{"cell_type": "InterB", "side": "both", "mode": "scale",
                                                   "value": 1.5}]


@pytest.mark.parametrize("dynamics", ["rate", "spiking"])
def test_one_side_switches_match_a_run_written_side_by_side(dynamics):
    p = FLY.model_copy(update={"dynamics": dynamics})
    drive, measure = FLY_DRIVE, ["DNa02", "AOTU019", "AOTU025"]
    # Scale AOTU019 on both sides, then silence its left at 60 ms, then let its right go at 120 ms.
    mine = toolkit.open_loop_trace(p, [{"name": "AOTU019", "mode": "scale", "value": .3}], drive, measure, 180, 50,
                                   seed=2, record_every_ms=1, events=[
                                       {"at_ms": 60, "action": "silence", "cell_type": "AOTU019", "side": "left"},
                                       {"at_ms": 120, "action": "release", "cell_type": "AOTU019", "side": "right"}])
    # The same, side by side from the start: right scaled, left scaled, then the left silenced, then the right freed.
    ref = toolkit.open_loop_trace(p, [{"name": "AOTU019", "side": "right", "mode": "scale", "value": .3},
                                      {"name": "AOTU019", "side": "left", "mode": "scale", "value": .3}],
                                  drive, measure, 180, 50, seed=2, record_every_ms=1, events=[
                                      {"at_ms": 60, "action": "silence", "cell_type": "AOTU019", "side": "left"},
                                      {"at_ms": 120, "action": "release", "cell_type": "AOTU019", "side": "right"}])
    assert mine["trace"] == ref["trace"] and mine["rows"] == ref["rows"]
    assert mine["switches"][1:] == ref["switches"][1:]
    assert mine["events"][0]["keeps"] == [{"cell_type": "AOTU019", "side": "right", "mode": "scale", "value": .3}]
    assert mine["events"][1]["ends"] == [{"cell_type": "AOTU019", "side": "right", "mode": "scale", "value": .3}]
    assert mine["events"][1]["effect"] == "Ends AOTU019 (right) scaled ×0.3."


def test_releasing_one_side_of_a_both_sides_change_keeps_the_other(mini):
    r = toolkit.open_loop_trace(mini, [{"name": "InterB", "mode": "silence"}], [("SensA", "both", .5)], ["InterB"],
                                300, 50, record_every_ms=1,
                                events=[{"at_ms": 100, "action": "release", "cell_type": "InterB", "side": "left"}])
    e = r["events"][0]
    assert e["ends"] == [{"cell_type": "InterB", "side": "left", "mode": "silence", "value": None}]
    assert e["keeps"] == [{"cell_type": "InterB", "side": "right", "mode": "silence", "value": None}]
    assert e["effect"] == "Ends InterB (left) silenced. InterB (right) stays silenced."
    s, t = r["trace"], r["trace"]["t_ms"]
    assert s["manipulated_left"][0][t.index(150)] > 0 and s["manipulated_right"][0][t.index(299)] == 0
    # Releasing both sides of two one-side changes ends both.
    r = toolkit.open_loop_trace(mini, [{"name": "InterB", "side": "left", "mode": "silence"},
                                       {"name": "InterB", "side": "right", "mode": "scale", "value": .5}],
                                [("SensA", "both", .5)], ["InterB"], 300, 50,
                                events=[{"at_ms": 100, "action": "release", "cell_type": "InterB"}])
    assert len(r["events"][0]["ends"]) == 2 and r["switches"][-1]["interventions"] == []
    # Switching on one side what a both-sides change already does there is refused.
    with pytest.raises(ValueError, match="already silenced"):
        toolkit.open_loop_trace(mini, [{"name": "InterB", "mode": "silence"}], [], None, 300, 50,
                                events=[{"at_ms": 100, "action": "silence", "cell_type": "InterB", "side": "left"}])


def test_drive_switches_treat_sides_as_manipulations_do(mini):
    drive = [("SensA", "both", .5)]
    r = toolkit.open_loop_trace(mini, [], drive, ["SensA", "InterB"], 300, 50, record_every_ms=1,
                                events=[{"at_ms": 50, "action": "stop-drive", "cell_type": "SensA", "side": "left"}])
    e = r["events"][0]
    assert e["ends"] == [{"cell_type": "SensA", "side": "left", "value": .5}]
    assert e["keeps"] == [{"cell_type": "SensA", "side": "right", "value": .5}]
    assert e["effect"] == "Ends SensA (left) driven at 0.5. SensA (right) stays driven at 0.5."
    assert r["switches"][1]["drive"] == [{"cell_type": "SensA", "side": "right", "value": .5}]
    # The same by hand: the two sides driven apart, then the left stopped.
    ref = toolkit.open_loop_trace(mini, [], [("SensA", "right", .5), ("SensA", "left", .5)], ["SensA", "InterB"],
                                  300, 50, record_every_ms=1,
                                  events=[{"at_ms": 50, "action": "stop-drive", "cell_type": "SensA", "side": "left"}])
    assert r["trace"] == ref["trace"]
    # Two drive items for one part are refused, as the app refuses them.
    with pytest.raises(ValueError, match="Drive each side of a cell type once"):
        toolkit.open_loop_trace(mini, [], [("SensA", "both", .5), ("SensA", "left", .2)], None, 100, 20)
    # A one-side drive inside a both-sides drive keeps the other side's value.
    r = toolkit.open_loop_trace(mini, [], drive, None, 300, 50,
                                events=[{"at_ms": 50, "action": "drive", "cell_type": "SensA", "side": "left",
                                         "value": .9}])
    assert r["switches"][1]["drive"] == [{"cell_type": "SensA", "side": "right", "value": .5},
                                         {"cell_type": "SensA", "side": "left", "value": .9}]


@pytest.mark.parametrize("ms", [100, 500, 2000, 10_000])
def test_the_size_refusal_names_the_number_of_parts_that_fits(ms):
    with pytest.raises(ValueError, match="takes at most") as raised:
        toolkit.trace_plan(ms, 50_000)
    most = int(str(raised.value).split("takes at most ")[1].split(" parts")[0].replace(",", ""))
    assert toolkit.trace_plan(ms, most)["samples"] >= min(20, ms + 1)
    with pytest.raises(ValueError, match="Measure fewer parts"):
        toolkit.trace_plan(ms, most + 1)


def test_huge_and_odd_numbers_are_refused_in_a_sentence(mini):
    for event, words in (({"at_ms": 10**300, "action": "silence", "cell_type": "InhC"}, "a time far outside"),
                         ({"at_ms": 10, "action": "scale", "cell_type": "InhC", "value": 10**400}, "needs a value"),
                         ({"at_ms": 1e300, "action": "silence", "cell_type": "InhC"}, "outside the 100 ms run")):
        with pytest.raises(ValueError, match=words):
            toolkit.open_loop_trace(mini, [], [], None, 100, 20, events=[event])
    with pytest.raises(ValueError, match="List each measured part once"):
        toolkit.open_loop_trace(mini, [], [], ["InhC", "InhC"], 100, 20)


def test_series_keep_nine_significant_digits_however_small():
    data, p = _local("human-shafiei2019-dk68")
    regions = list(data.type_names)
    exact = toolkit.open_loop_trace(p, [], [(regions[0], "both", .5)], regions[:5], 50, 10, record_every_ms=1)
    rounded = toolkit.open_loop_trace(p, [], [(regions[0], "both", .5)], regions[:5], 50, 10, record_every_ms=1,
                                      significant=9)
    small = [(a, b) for ra, rb in zip(exact["trace"]["baseline"], rounded["trace"]["baseline"])
             for a, b in zip(ra, rb) if a and abs(a) < 1e-6]
    assert small  # early samples are tiny
    assert all(b == float(f"{a:.9g}") and abs(b - a) <= abs(a) * 1e-8 for a, b in small)


def test_drive_events_belong_to_the_baseline_too(mini):
    events = [{"at_ms": 100, "action": "drive", "cell_type": "SensA", "value": .9},
              {"at_ms": 200, "action": "stop-drive", "cell_type": "SensA"}]
    r = toolkit.open_loop_trace(mini, [], [("SensA", "both", .2)], None, 300, 50, record_every_ms=1, events=events)
    s = r["trace"]
    assert s["baseline"] == s["manipulated"]  # nothing manipulated: no change anywhere, whatever the drive did
    sens = [p["cell_type"] for p in s["parts"]].index("InterB")
    t = s["t_ms"]
    assert s["baseline"][sens][t.index(199)] > s["baseline"][sens][t.index(99)] > s["baseline"][sens][t.index(300)]
    assert "run without the changes keeps every drive and every drive switch" in r["note"]
    # A drive item set by an event replaces the earlier value of the same part and side.
    assert r["events"][0]["replaces"] == [{"cell_type": "SensA", "side": "both", "value": .2}]


def test_standing_multipliers_hold_in_both_runs(mini):
    standing = [{"name": "InterB", "mode": "scale", "value": .5}]
    events = [{"at_ms": 100, "action": "silence", "cell_type": "InhC"}]
    r = toolkit.open_loop_trace(mini, [], [("SensA", "both", .5)], None, 200, 50, record_every_ms=2, events=events,
                                standing=standing)
    plain = toolkit.open_loop_trace(mini, [], [("SensA", "both", .5)], None, 200, 50, record_every_ms=2,
                                    events=events)
    assert r["standing"][0]["cell_type"] == "InterB" and r["trace"]["baseline"] != plain["trace"]["baseline"]
    k = [p["cell_type"] for p in r["trace"]["parts"]].index("InterB")
    assert r["trace"]["baseline"][k][-1] == pytest.approx(plain["trace"]["baseline"][k][-1] * .5, rel=1e-9)


@pytest.mark.parametrize("change, message", [
    (dict(events=[{"at_ms": 300, "action": "silence", "cell_type": "InhC"}]), "300 ms, outside the 300 ms run"),
    (dict(events=[{"at_ms": -1, "action": "silence", "cell_type": "InhC"}]), "outside the 300 ms run"),
    (dict(events=[{"at_ms": 10, "action": "silence", "cell_type": "Nope"}]), "not a cell type in the mini-brain circuit. Check"),
    (dict(events=[{"at_ms": 10, "action": "release", "cell_type": "InhC"}]), "InhC is not changed then"),
    (dict(events=[{"at_ms": 10, "action": "silence", "cell_type": "InhC"},
                  {"at_ms": 10, "action": "scale", "cell_type": "InhC", "value": .5}]), "so does another switch"),
    (dict(events=[{"at_ms": 10, "action": "silence", "cell_type": "InhC"},
                  {"at_ms": 20, "action": "silence", "cell_type": "InhC"}]), "already silenced"),
    (dict(manipulations=[{"name": "InhC", "mode": "silence"}],
          events=[{"at_ms": 0, "action": "scale", "cell_type": "InhC", "value": .5}]), "so does a change given from the start"),
    (dict(events=[{"at_ms": 10, "action": "silence", "cell_type": "InhC", "side": "left"},
                  {"at_ms": 20, "action": "release", "cell_type": "InhC", "side": "right"}]), "at that time only InhC (left) is silenced"),
    (dict(events=[{"at_ms": 10, "action": "stop-drive", "cell_type": "InhC"}]), "InhC is not driven then"),
    (dict(events=[{"at_ms": 10, "action": "drive", "cell_type": "SensA", "value": 1.5}]), "from 0 to 1"),
    (dict(events=[{"at_ms": 10, "action": "drive", "cell_type": "SensA", "value": .5}]), "already driven at 0.5"),
    (dict(events=[{"at_ms": 10, "action": "activate", "cell_type": "InhC", "value": 5}]), "With rate dynamics"),
    (dict(events=[{"at_ms": 10, "action": "activate", "cell_type": "InhC"}]), "needs a value"),
    (dict(events=[{"at_ms": 10, "action": "scale", "cell_type": "InhC", "value": 3}]), "from 0 to 2"),
    (dict(events=[{"at_ms": 10, "action": "silence", "cell_type": "InhC", "value": 1}]), "takes no value"),
    (dict(events=[{"at_ms": 10, "action": "explode", "cell_type": "InhC"}]), "silence, scale, activate, release"),
    (dict(events=[{"at_ms": 10, "action": "silence", "cell_type": "InhC", "side": "middle"}]), "both, left or right"),
    (dict(events=[{"at_ms": 1.5, "action": "silence", "cell_type": "InhC"}]), "whole number of milliseconds"),
    (dict(events=[{"at_ms": 10, "action": "silence"}]), "names no cell type"),
    (dict(events=["silence InhC"]), "is not a switch"),
    (dict(events="silence InhC"), "Give the switches as a list"),
    (dict(events=[{"at_ms": 10, "action": "silence", "cell_type": "InhC", "colour": "red"}]), "colour"),
    (dict(record_every_ms=0), "record_every_ms"), (dict(record_every_ms=301), "record_every_ms"),
    (dict(events=[{"at_ms": k, "action": "drive" if k % 2 else "stop-drive", "cell_type": "SensA", "value": .5}
                  if k % 2 else {"at_ms": k, "action": "stop-drive", "cell_type": "SensA"} for k in range(1, 67)]),
     "At most 64 switches"),
])
def test_refusals_say_what_to_change(mini, change, message):
    arguments = {"manipulations": [], "drive": [("SensA", "both", .5)], "measure": None, "ms": 300,
                 "average_ms": 50, **change}
    with pytest.raises(ValueError, match=None) as raised:
        toolkit.open_loop_trace(mini, **arguments)
    assert message in str(raised.value), str(raised.value)


def test_the_size_cap_is_stated_and_refused_above(mini):
    plan = toolkit.trace_plan(5000, 4)
    assert plan["record_every_ms"] == 20 and plan["samples"] == 251
    assert toolkit.trace_plan(300, 4)["record_every_ms"] == 2  # a few hundred samples at most, by default
    assert toolkit.trace_plan(10, 4)["record_every_ms"] == 1
    big = toolkit.trace_plan(10_000, 1000)  # coarser sampling to stay under the cap
    assert big["samples"] * 1000 <= toolkit.TRACE_LIMITS["cells"] and big["samples"] >= toolkit.TRACE_LIMITS["min_samples"]
    with pytest.raises(ValueError, match="Measure fewer parts"):
        toolkit.trace_plan(10_000, 8827)
    with pytest.raises(ValueError, match="at most 50,000"):
        toolkit.trace_plan(2000, 100, record_every_ms=1)
    with pytest.raises(ValueError, match="1,000 samples"):
        toolkit.trace_plan(5000, 2, record_every_ms=1)


def test_the_report_is_plain_json_and_labelled(mini):
    r = toolkit.open_loop_trace(mini, [{"name": "InhC", "mode": "silence"}], [("SensA", "left", .5)], None, 120, 40,
                                events=[{"at_ms": 60, "action": "release", "cell_type": "InhC"}], significant=9)
    text = json.dumps(r, allow_nan=False)  # no NaN: a part without a side has null side series
    assert r["labels"]["result"] == "describes this simulation, not the animal"
    assert r["labels"]["switches"].startswith("engineered")
    assert r["trace"]["rounded_significant"] == 9 and r["record_every_ms"] == 1
    assert {p["cell_type"]: p["super_class"] for p in r["trace"]["parts"]}["SensA"] == "sensory"
    assert all(v == float(f"{v:.9g}") for row in r["trace"]["manipulated"] for v in row)
    assert r["limits"]["cells"] == toolkit.TRACE_LIMITS["cells"]
    assert len(text) < 200_000


def test_the_whole_mini_brain_with_its_self_connection_and_no_signs_rule(tmp_path, monkeypatch):
    folder = tmp_path / "local"
    monkeypatch.setattr(connectome, "LOCAL_DIR", folder)
    importer.build(recipe(tmp_path, signs={"basis": "none", "text": "No signs."},
                          neuron_spec={"transmitter": None}), out_dir=folder)
    p = ConnectomeParameters(circuit="mini-brain", global_gain=.05, synapse_threshold=1)
    with pytest.raises(ValueError, match="nothing would spread"):
        toolkit.open_loop_trace(p, [], [("SensA", "both", .5)], None, 100, 20)
    p = p.model_copy(update={"other_transmitters": "excitatory"})
    r = toolkit.open_loop_trace(p, [], [("SensA", "both", .5)], None, 100, 20,
                                events=[{"at_ms": 99, "action": "silence", "cell_type": "OutD"}])
    k = [x["cell_type"] for x in r["trace"]["parts"]].index("OutD")
    assert r["trace"]["manipulated"][k][-1] == 0 and r["trace"]["baseline"][k][-1] > 0  # an event at the last step


def _local(name):
    names = {c["name"] for c in connectome.list_circuits()}
    if name not in names:
        pytest.skip(f"{name} is not imported on this computer")
    data = connectome.load_circuit(name)
    return data, ConnectomeParameters.model_validate({**(data.defaults.get("suggested_parameters") or {}),
                                                       "circuit": name})


def test_the_region_level_human_cortex():
    data, p = _local("human-shafiei2019-dk68")
    regions = list(data.type_names)
    drive = [(regions[0], "both", .5)]
    manip = [{"name": regions[1], "mode": "silence"}]
    plain = toolkit.open_loop(p, manip, drive, None, 200, 50)
    r = toolkit.open_loop_trace(p, manip, drive, None, 200, 50, record_every_ms=1)
    assert r["rows"] == plain["rows"] and r["weights"] == plain["weights"]
    # Each region has a left and a right node, so both sides are recorded.
    assert all(r["trace"]["manipulated_left"][k] is not None for k in range(len(regions)))
    with pytest.raises(ValueError, match="spiking"):
        toolkit.open_loop_trace(p.model_copy(update={"dynamics": "spiking"}), [], drive, None, 100, 20)


def test_the_worm():
    data, p = _local("celegans-witvliet2021")
    types = list(data.type_names)
    r = toolkit.open_loop_trace(p, [], [(types[0], "both", .5)], None, 300, 50,
                                events=[{"at_ms": 100, "action": "silence", "cell_type": types[1]},
                                        {"at_ms": 200, "action": "release", "cell_type": types[1]}])
    assert len(r["trace"]["parts"]) == len(types) and r["record_every_ms"] == 2


# ---------------------------------------------------------------------------------------------- the command line

def toolkit_command(*arguments):
    return subprocess.run([sys.executable, str(ROOT / "scripts/toolkit.py"), *arguments], cwd=ROOT,
                          capture_output=True, text=True)


def test_the_command_writes_markdown_json_and_csv(tmp_path):
    events = tmp_path / "events.json"
    events.write_text(json.dumps([{"at_ms": 50, "action": "scale", "cell_type": "AOTU019", "value": .5}]))
    out = tmp_path / "trace"
    done = toolkit_command("open-loop-trace", "--set", "circuit=fafb783-dna02", "--drive", "LC10a=0.5",
                           "--drive", "LC10b@left=0.3", "--measure", "DNa02", "--measure", "AOTU019",
                           "--events", str(events), "--at", "100:silence AOTU025", "--at", "150:release AOTU025",
                           "--at", "120:drive LC10b@left=0.6", "--ms", "200", "--average-ms", "50", "--out", str(out))
    assert done.returncode == 0, done.stdout + done.stderr
    report = json.loads((tmp_path / "trace.json").read_text())
    assert report["command"] == "open-loop-trace" and report["provenance"]["circuits"]
    assert [e["text"] for e in report["events"]] == ["scale AOTU019 ×0.5", "silence AOTU025",
                                                      "drive LC10b (left) at 0.6", "release AOTU025"]
    assert report["record_every_ms"] == 1 and report["trace"]["rounded_significant"] == 9
    direct = toolkit.open_loop_trace(FLY, [], [("LC10a", "both", .5), ("LC10b", "left", .3)], ["DNa02", "AOTU019"],
                                     200, 50, events=[*json.loads(events.read_text()),
                                                      {"at_ms": 100, "action": "silence", "cell_type": "AOTU025"},
                                                      {"at_ms": 150, "action": "release", "cell_type": "AOTU025"},
                                                      {"at_ms": 120, "action": "drive", "cell_type": "LC10b",
                                                       "side": "left", "value": .6}])
    assert report["rows"] == json.loads(json.dumps(direct["rows"]))
    lines = (tmp_path / "trace.csv").read_text().splitlines()
    assert lines[0] == "t_ms,cell_type,side,baseline,manipulated,change" and len(lines) == 1 + 201 * 2 * 3
    markdown = (tmp_path / "trace.md").read_text()
    assert "| 100 ms | silence AOTU025 |" in markdown and "| 150 ms | release AOTU025 |" in markdown
    done = toolkit_command("open-loop-trace", "--set", "circuit=fafb783-dna02", "--drive", "LC10a=0.5",
                           "--measure", "DNa02", "--ms", "100", "--csv", "wide", "--record-every", "10",
                           "--out", str(tmp_path / "wide"))
    assert done.returncode == 0, done.stderr
    lines = (tmp_path / "wide.csv").read_text().splitlines()
    assert lines[0] == "t_ms,DNa02 baseline,DNa02 manipulated" and len(lines) == 12


@pytest.mark.parametrize("at, message", [("silence AOTU025", "TIME:ACTION TYPE"), ("x:silence AOTU025", "whole number"),
                                         ("100:scale AOTU025", "TYPE=VALUE"), ("100:silence", "TIME:ACTION TYPE"),
                                         ("900:silence AOTU025", "outside the 200 ms run"),
                                         ("100:wobble AOTU025", "release, drive or stop-drive")])
def test_the_command_refuses_a_malformed_switch(tmp_path, at, message):
    done = toolkit_command("open-loop-trace", "--set", "circuit=fafb783-dna02", "--measure", "DNa02", "--ms", "200",
                           "--at", at, "--out", str(tmp_path / "x"))
    assert done.returncode != 0 and message in done.stderr, done.stderr
    assert not (tmp_path / "x.json").exists()


# ------------------------------------------------------------------------------------- edited and fitted brains

def test_an_edited_brain_runs_over_time_and_says_it_is_edited(mini, tmp_path, monkeypatch):
    from digitalfly import edits
    from digitalfly.data import presets
    monkeypatch.setattr(presets, "CONFIG_DIR", tmp_path / "configs")
    (tmp_path / "configs").mkdir()
    edits.save("mini-brain", [{"op": "cut", "pre": {"types": ["InhC"]}, "post": {"types": ["OutD"]}}], name="no-inh")
    p = mini.model_copy(update={"circuit": "edit-no-inh"})
    events = [{"at_ms": 50, "action": "silence", "cell_type": "InterB"}]
    r = toolkit.open_loop_trace(p, [], [("SensA", "both", .5)], None, 120, 30, events=events)
    assert r["circuit"] == "edit-no-inh" and r["labels"]["structure"].startswith("edited")
    assert r["rows"] == toolkit.open_loop_trace(p, [], [("SensA", "both", .5)], None, 120, 30, events=events,
                                                record_every_ms=7)["rows"]


def test_a_fitted_brain_runs_over_time_as_fitted(tmp_path, monkeypatch):
    from fitbox import fitbox
    from test_fit import FAST, planted, request
    from digitalfly import fit
    from digitalfly.data import presets
    folder = tmp_path / "local"
    monkeypatch.setattr(connectome, "LOCAL_DIR", folder)
    monkeypatch.setattr(presets, "CONFIG_DIR", tmp_path / "configs")
    (tmp_path / "configs").mkdir()
    fitbox(folder)
    targets = planted()
    report = fit.run(request(targets, holdout="none", free=[{"kind": "global_gain"},
                                                            {"kind": "multiplier", "part": "U1"}]))
    fit.save(report, "planted")
    parameters, standing = fit.as_fitted("edit-fit-planted")
    assert standing  # an output multiplier was fitted
    p = ConnectomeParameters.model_validate({**parameters, "circuit": "edit-fit-planted"})
    drive = targets[0]["drive"]
    plain = toolkit.open_loop(p, [], drive, None, FAST["ms"], FAST["average_ms"], standing=standing)
    trace = toolkit.open_loop_trace(p, [], drive, None, FAST["ms"], FAST["average_ms"], standing=standing,
                                    record_every_ms=1)
    assert trace["rows"] == plain["rows"] and trace["standing"] == plain["standing"]
    assert trace["fitted_state"] == plain["fitted_state"] and trace["labels"]["fitted"] == plain["labels"]["fitted"]


def test_a_one_side_switch_never_splits_a_change_of_a_part_with_middle_neurons(tmp_path, monkeypatch):
    from test_open_brain import NEURONS
    folder = tmp_path / "local"
    monkeypatch.setattr(connectome, "LOCAL_DIR", folder)
    importer.build(recipe(tmp_path, neurons=NEURONS + "23,InterB,M,inter,glutamate\n",
                          neuron_spec={"side_values": {"L": "left", "R": "right", "M": "center"}}), out_dir=folder)
    p = ConnectomeParameters(circuit="mini-brain", global_gain=.05, synapse_threshold=1)
    with pytest.raises(ValueError, match="1 neuron on neither side"):
        toolkit.open_loop_trace(p, [{"name": "InterB", "mode": "silence"}], [("SensA", "both", .5)], None, 100, 20,
                                events=[{"at_ms": 50, "action": "release", "cell_type": "InterB", "side": "left"}])
    # Both sides at once is fine.
    toolkit.open_loop_trace(p, [{"name": "InterB", "mode": "silence"}], [("SensA", "both", .5)], None, 100, 20,
                            events=[{"at_ms": 50, "action": "release", "cell_type": "InterB"}])


def test_the_command_refuses_odd_input_in_a_sentence_and_never_a_traceback(tmp_path):
    huge = tmp_path / "huge.json"
    huge.write_text('[{"at_ms": 1' + "0" * 300 + ', "action": "silence", "cell_type": "AOTU025"}]')
    base = ["open-loop-trace", "--set", "circuit=fafb783-dna02", "--drive", "LC10a=0.5", "--ms", "100"]
    for extra, words in ((["--events", str(huge), "--measure", "DNa02"], "a time far outside the 100 ms run"),
                         (["--at", "٢٠:silence AOTU025", "--measure", "DNa02"], "is not a whole number"),
                         (["--measure", "DNa02", "--measure", "DNa02"], "List each measured part once"),
                         (["--drive", "LC10a@left=0.2", "--measure", "DNa02"], "Drive each side of a cell type once")):
        done = toolkit_command(*base, *extra, "--out", str(tmp_path / "x"))
        assert done.returncode != 0 and words in done.stderr and "Traceback" not in done.stderr, done.stderr
    assert not (tmp_path / "x.json").exists()
