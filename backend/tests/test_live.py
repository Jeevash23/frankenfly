"""Live sessions (digitalfly.live): a run of any brain advanced a chunk at a time, with switches at any chunk boundary.
Checked against open_loop_trace run in one go with the resulting timetable, bit for bit, for rate and spiking
dynamics, on the committed fly circuit, the synthetic mini brain (no body, a self-connection), an edited brain and a
fitted brain run as fitted (and on the worm and the human cortex when they are imported here). Then the limits, the
sequence numbers, two threads on one session, expiry, a brain removed or edited mid-run, the session cap, the
endpoints, and saving, whose report must hold the session's own series."""
import json
import random
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from test_app_experiments import client, folders, follow  # noqa: F401  (fixtures)
from test_open_brain import recipe
from digitalfly import live, toolkit
from digitalfly.api.models import ConnectomeParameters
from digitalfly.data import importer, presets
from digitalfly.neural import connectome

ROOT = Path(__file__).resolve().parents[2]
MINI = {"other_transmitters": "excitatory", "synapse_threshold": 1, "global_gain": .05}


@pytest.fixture
def mini(tmp_path, monkeypatch):
    folder = tmp_path / "local"
    monkeypatch.setattr(connectome, "LOCAL_DIR", folder)
    monkeypatch.setattr(presets, "CONFIG_DIR", tmp_path / "configs")
    (tmp_path / "configs").mkdir()
    importer.build(recipe(tmp_path), out_dir=folder)
    return folder


def start(circuit, parameters=None, drive=(), manipulations=(), seed=0, **more) -> live.Session:
    session = live.Session(live.LiveStartRequest.model_validate({
        "circuit": circuit, "parameters": parameters, "seed": seed, "drive": list(drive),
        "manipulations": list(manipulations), **more}), "test")
    session.build()
    return session


def play(session: live.Session, plan) -> dict:
    """Advance a session through (steps, switches) chunks; the float64 samples of every chunk, with the first."""
    first = session.first
    times = [0]
    columns = [[np.atleast_2d(c) for c in run] for run in first]
    for steps, switches in plan:
        answer = session.advance(live.LiveAdvanceRequest(seq=session.seq, steps=steps, switches=switches))
        times += session.raw["t_ms"]
        for run, (mean, left, right) in zip(columns, session.raw["columns"]):
            run[0] = np.vstack([run[0], mean])
            run[1] = np.vstack([run[1], left])
            run[2] = np.vstack([run[2], right])
        # What the page receives is the same numbers in float32.
        sent = live.decode(answer["samples"])
        for r, (mean, left, right) in enumerate(session.raw["columns"]):
            assert np.array_equal(sent[r, 0], np.asarray(mean, dtype=np.float32))
            sided = session.sided
            assert np.array_equal(sent[r, 1][:, sided], np.asarray(left, dtype=np.float32)[:, sided])
            assert np.isnan(sent[r, 1][:, ~sided]).all()
    return {"t_ms": times, "baseline": columns[0], "manipulated": columns[1]}


def trace_of(session: live.Session, measure=None, standing=None):
    """open_loop_trace in one go: the session's parameters, seed, changes and drive from 0 ms, and its switches."""
    return toolkit.open_loop_trace(session.parameters, session.initial, session.initial_drive, measure, session.now,
                                   min(50, session.now), session.request.seed, events=session.events,
                                   record_every_ms=session.every, standing=standing, path=session.path)


def same_series(session: live.Session, got: dict, trace: dict, measure=None):
    names = measure or list(session.data.type_names)
    index = [session.data.type_names.index(n) for n in names]
    assert got["t_ms"] == trace["trace"]["t_ms"]
    sided = [session.part_list()[i]["sided"] for i in index]
    for label in ("baseline", "manipulated"):
        mine = np.asarray(got[label][0])[:, index].T
        theirs = np.array(trace["trace"][label], dtype=float)
        assert np.array_equal(mine, theirs), label  # bit for bit
        for k, side in ((1, "left"), (2, "right")):
            rows = trace["trace"][f"{label}_{side}"]
            for j, (row, two) in enumerate(zip(rows, sided)):
                assert (row is not None) == two
                if two:
                    assert np.array_equal(np.asarray(got[label][k])[:, index[j]], np.array(row, dtype=float))


def random_plan(every, total, rng, dynamics):
    """Chunks of random multiples of `every`, with switches the timetable takes at some boundaries: InterB silenced,
    scaled on its left or let go, InhC activated or let go, and SensA's left drive moved."""
    plan, t = [], 0
    state = {"InterB": None, "InhC": False, "left": .5}
    while t < total:
        steps = min(every * rng.randint(1, 12), total - t)
        switches = []
        if t and rng.random() < .75:
            if state["InterB"] is None:
                state["InterB"] = rng.choice(["silence", "scale"])
                switches.append({"action": "silence", "cell_type": "InterB"} if state["InterB"] == "silence" else
                                {"action": "scale", "cell_type": "InterB", "side": "left", "value": .4})
            else:
                switches.append({"action": "release", "cell_type": "InterB",
                                 "side": "both" if state["InterB"] == "silence" else "left"})
                state["InterB"] = None
            if rng.random() < .5:
                switches.append({"action": "release", "cell_type": "InhC"} if state["InhC"] else
                                {"action": "activate", "cell_type": "InhC",
                                 "value": .3 if dynamics == "rate" else 60.})
                state["InhC"] = not state["InhC"]
            if rng.random() < .4:
                value = rng.choice([v for v in (.1, .3, .7, .9) if v != state["left"]])
                switches.append({"action": "drive", "cell_type": "SensA", "side": "left", "value": value})
                state["left"] = value
        plan.append((steps, switches))
        t += steps
    return plan


# ------------------------------------------------------------------------------------------------- exactness

@pytest.mark.parametrize("dynamics", ["rate", "spiking"])
@pytest.mark.parametrize("seed", [0, 5, 11])
def test_any_chunks_give_the_trace_of_the_same_timetable_on_the_mini_brain(mini, dynamics, seed):
    rng = random.Random(seed)
    session = start("mini-brain", {**MINI, "dynamics": dynamics}, [{"cell_type": "SensA", "value": .5}], seed=seed)
    assert session.every == 1
    got = play(session, random_plan(session.every, 240, rng, dynamics))
    assert len(session.events) >= 4
    same_series(session, got, trace_of(session))


@pytest.mark.parametrize("dynamics", ["rate", "spiking"])
def test_the_fly_circuit_in_odd_chunks_matches_its_trace(dynamics):
    session = start("fafb783-dna02", {"dynamics": dynamics},
                    [{"cell_type": "LC10a", "value": .5}, {"cell_type": "LC10b", "value": .5}])
    e = session.every
    assert e == 5  # 1,257 parts
    plan = [(e, []), (3 * e, [{"action": "silence", "cell_type": "AOTU025"}]), (e, []),
            (7 * e, [{"action": "drive", "cell_type": "LC10b", "side": "left", "value": .9}]),
            (2 * e, [{"action": "activate", "cell_type": "AOTU019", "side": "right", "value": .6 if dynamics == "rate"
                      else 80.}]),
            (4 * e, [{"action": "release", "cell_type": "AOTU025"}, {"action": "stop-drive", "cell_type": "LC10a"}]),
            (e, [])]
    got = play(session, plan)
    measure = ["DNa02", "AOTU019", "AOTU025", "LC10a", "LC10b", "CB0359"]
    same_series(session, got, trace_of(session, measure), measure)


def test_a_restart_keeping_the_switches_is_a_run_with_them_from_the_start(mini):
    session = start("mini-brain", MINI, [{"cell_type": "SensA", "value": .5}])
    play(session, [(20, []), (10, [{"action": "silence", "cell_type": "InterB", "side": "left"}]),
                   (10, [{"action": "drive", "cell_type": "SensA", "side": "right", "value": .2}])])
    session.restart(live.LiveRestartRequest(seq=session.seq, keep=True))
    assert session.now == 0 and session.events == []
    assert [c.name for c in session.initial.cell_types] == ["InterB"]
    got = play(session, [(15, []), (25, [{"action": "release", "cell_type": "InterB", "side": "left"}])])
    same_series(session, got, trace_of(session))
    # Clearing goes back to the starting drive and no changes.
    session.restart(live.LiveRestartRequest(seq=session.seq, keep=False))
    assert session.initial.cell_types == [] and session.initial_drive == [("SensA", "both", .5)]


def test_an_edited_brain_runs_live_and_matches_its_trace(mini):
    from digitalfly import edits
    edits.save("mini-brain", [{"op": "cut", "pre": {"types": ["InhC"]}, "post": {"types": ["OutD"]}}], name="no-inh")
    session = start("edit-no-inh", MINI, [{"cell_type": "SensA", "value": .5}])
    assert session.state()["labels"]["structure"].startswith("edited")
    got = play(session, [(7, []), (13, [{"action": "silence", "cell_type": "InterB"}]), (9, [])])
    same_series(session, got, trace_of(session))


def test_a_fitted_brain_runs_live_as_fitted(tmp_path, monkeypatch):
    from fitbox import fitbox
    from test_fit import FAST, planted, request
    from digitalfly import fit
    folder = tmp_path / "local"
    monkeypatch.setattr(connectome, "LOCAL_DIR", folder)
    monkeypatch.setattr(presets, "CONFIG_DIR", tmp_path / "configs")
    (tmp_path / "configs").mkdir()
    fitbox(folder)
    report = fit.run(request(planted(), holdout="none", free=[{"kind": "global_gain"},
                                                              {"kind": "multiplier", "part": "U1"}]))
    fit.save(report, "planted")
    _, standing = fit.as_fitted("edit-fit-planted")
    assert standing
    session = start("edit-fit-planted", None, [{"cell_type": "IN", "value": .6}], fitted=True)
    state = session.state()
    assert state["standing"] and state["fitted_state"] and state["labels"]["fitted"]
    got = play(session, [(9, []), (11, [{"action": "silence", "cell_type": "K"}]), (20, [])])
    same_series(session, got, trace_of(session, standing=standing))
    # Without its multipliers the numbers differ: the session really ran it as fitted.
    plain = toolkit.open_loop_trace(session.parameters, [], [("IN", "both", .6)], None, session.now, 10,
                                    events=session.events, record_every_ms=1, path=session.path)
    assert plain["trace"]["manipulated"] != trace_of(session, standing=standing)["trace"]["manipulated"]


def _local(name):
    if name not in {c["name"] for c in connectome.list_circuits()}:
        pytest.skip(f"{name} is not imported on this computer")
    return connectome.load_circuit(name)


def test_the_worm_when_present():
    data = _local("celegans-witvliet2021")
    types = list(data.type_names)
    session = start("celegans-witvliet2021", None, [{"cell_type": types[0], "value": .5}], suggested=False)
    got = play(session, [(30, []), (20, [{"action": "silence", "cell_type": types[1]}]), (40, [])])
    same_series(session, got, trace_of(session))


def test_the_human_cortex_when_present():
    data = _local("human-shafiei2019-dk68")
    regions = list(data.type_names)
    session = start("human-shafiei2019-dk68", None, [{"cell_type": regions[0], "value": .5}], suggested=True)
    got = play(session, [(10, []), (30, [{"action": "silence", "cell_type": regions[3], "side": "left"}])])
    same_series(session, got, trace_of(session))
    assert session.state()["weights"]


def trace_from_save(session: live.Session):
    """The trace a save starts, rebuilt only from the request it sends, as the command line reads it."""
    from digitalfly.data.experiments import resolve_parameters
    request = session.trace_request(live.LiveSaveRequest(seq=session.seq))
    p, _, _ = resolve_parameters(request)
    standing = None
    if request.fitted:
        from digitalfly import fit
        standing = fit.as_fitted(request.circuit)[1] or None
    return request, toolkit.open_loop_trace(
        p, [m.model_dump() for m in request.manipulations], [(d.cell_type, d.side, d.value) for d in request.drive],
        request.measure or None, request.ms, request.average_ms, request.seed,
        events=[e.model_dump() for e in request.events], record_every_ms=request.record_every_ms, standing=standing)


def same_at_saved_times(session, got, request, trace):
    """The session's series at the saved report's sample times, bit for bit."""
    names = request.measure or list(session.data.type_names)
    index = [session.data.type_names.index(n) for n in names]
    rows = [got["t_ms"].index(t) for t in trace["trace"]["t_ms"]]
    for label in ("baseline", "manipulated"):
        mine = np.asarray(got[label][0])[np.ix_(rows, index)].T
        assert np.array_equal(mine, np.array(trace["trace"][label], dtype=float)), label


def test_what_a_save_sends_reruns_the_session(mini):
    session = start("mini-brain", {**MINI, "dynamics": "spiking"}, [{"cell_type": "SensA", "value": .5}], seed=4,
                    manipulations=[{"name": "InhC", "mode": "scale", "value": .5}])
    got = play(session, [(10, [{"action": "drive", "cell_type": "SensA", "side": "left", "value": .9}]),
                         (12, [{"action": "silence", "cell_type": "InterB"}]), (9, [{"action": "release",
                                                                                      "cell_type": "InhC"}]), (20, [])])
    request, trace = trace_from_save(session)
    # The drive moved at 0 ms went into what holds from the start, and is not a timed switch.
    assert [e.at_ms for e in request.events] == [10, 22]
    assert [(d.cell_type, d.side, d.value) for d in request.drive] == [("SensA", "right", .5), ("SensA", "left", .9)]
    same_at_saved_times(session, got, request, trace)


# ------------------------------------------------------------------------------------------------------ 0 ms

def test_switches_at_0_ms_fold_into_what_holds_from_the_start(mini):
    session = start("mini-brain", MINI, [{"cell_type": "SensA", "value": .5}],
                    manipulations=[{"name": "InterB", "mode": "silence"}])
    answer = session.advance(live.LiveAdvanceRequest(seq=0, steps=6, switches=[
        {"action": "drive", "cell_type": "SensA", "value": .8}, {"action": "release", "cell_type": "InterB"},
        {"action": "silence", "cell_type": "InhC", "side": "left"}]))
    assert [e["start"] for e in answer["events"]] == [True, True, True]
    assert answer["switches_used"] == 0 and session.events == []
    assert [(c.name, c.side, c.mode) for c in session.initial.cell_types] == [("InhC", "left", "silence")]
    assert session.initial_drive == [("SensA", "both", .8)]
    assert "Replaces SensA driven at 0.5." in answer["events"][0]["effect"]
    # The whole run from 0, rebuilt from the save request alone, gives the page's numbers.
    session2 = start("mini-brain", MINI, [{"cell_type": "SensA", "value": .5}],
                     manipulations=[{"name": "InterB", "mode": "silence"}])
    got = play(session2, [(6, [{"action": "drive", "cell_type": "SensA", "value": .8},
                                {"action": "release", "cell_type": "InterB"},
                                {"action": "silence", "cell_type": "InhC", "side": "left"}]),
                          (7, [{"action": "stop-drive", "cell_type": "SensA"}]), (11, [])])
    request, trace = trace_from_save(session2)
    assert len(request.events) == 1 and request.manipulations[0].name == "InhC"
    same_at_saved_times(session2, got, request, trace)


def test_a_switch_at_0_ms_after_a_restart_that_kept_the_switches(mini):
    session = start("mini-brain", MINI, [{"cell_type": "SensA", "value": .5}])
    play(session, [(5, []), (5, [{"action": "silence", "cell_type": "InterB"}])])
    session.restart(live.LiveRestartRequest(seq=session.seq, keep=True))
    session.advance(live.LiveAdvanceRequest(seq=session.seq, steps=4, switches=[
        {"action": "release", "cell_type": "InterB"}, {"action": "stop-drive", "cell_type": "SensA"}]))
    assert session.initial.cell_types == [] and session.initial_drive == [] and session.now == 4


def test_a_refused_switch_at_0_ms_names_itself_and_changes_nothing(mini):
    session = start("mini-brain", MINI, [{"cell_type": "SensA", "value": .5}])
    with pytest.raises(live.LiveRefused) as caught:
        session.advance(live.LiveAdvanceRequest(seq=0, steps=4, switches=[
            {"action": "silence", "cell_type": "InhC"}, {"action": "release", "cell_type": "OutD"}]))
    assert caught.value.switch == 1 and "OutD is not changed" in str(caught.value)
    assert "move one to another time" not in str(caught.value)
    assert session.now == 0 and session.initial.cell_types == [] and session.seq == 0
    with pytest.raises(live.LiveRefused) as caught:  # later on, the same: the index of the one refused
        session.advance(live.LiveAdvanceRequest(seq=0, steps=4))
        session.advance(live.LiveAdvanceRequest(seq=1, steps=4, switches=[
            {"action": "silence", "cell_type": "InhC"}, {"action": "activate", "cell_type": "OutD", "value": 3}]))
    assert caught.value.switch == 1
    assert ":" not in str(caught.value) and "Activating OutD" in str(caught.value)


# ------------------------------------------------------------------------------------------------------ limits

def test_steps_must_be_whole_intervals_and_the_run_stops_at_its_limit(mini, monkeypatch):
    session = start("fafb783-dna02", None, [{"cell_type": "LC10a", "value": .5}])
    with pytest.raises(live.LiveRefused, match="whole number of 5 ms"):
        session.advance(live.LiveAdvanceRequest(seq=0, steps=7))
    monkeypatch.setitem(live.LIMITS, "ms", 20)
    session.advance(live.LiveAdvanceRequest(seq=0, steps=15))
    with pytest.raises(live.LiveRefused, match="so 5 ms are left"):
        session.advance(live.LiveAdvanceRequest(seq=1, steps=10))
    session.advance(live.LiveAdvanceRequest(seq=1, steps=5))
    with pytest.raises(live.LiveRefused, match="Save it, or start again"):
        session.advance(live.LiveAdvanceRequest(seq=2, steps=5))


def test_a_session_holds_the_traces_limits_so_it_can_always_be_saved(mini):
    assert live.LIMITS["ms"] == 10_000 and live.LIMITS["switches"] == toolkit.TRACE_LIMITS["events"] == 64
    assert all(live.LIMITS["ms"] % r == 0 for r in live.INTERVALS)
    session = start("mini-brain", MINI, [{"cell_type": "SensA", "value": .5}])
    flips = [{"action": "silence", "cell_type": "InterB"}, {"action": "release", "cell_type": "InterB"}]
    session.advance(live.LiveAdvanceRequest(seq=0, steps=1))  # a switch at 0 ms changes the start instead
    for k in range(64):
        session.advance(live.LiveAdvanceRequest(seq=session.seq, steps=1, switches=[flips[k % 2]]))
    with pytest.raises(live.LiveRefused, match="used 64 of its 64 switches, so 1 more does not fit"):
        session.advance(live.LiveAdvanceRequest(seq=session.seq, steps=1, switches=[flips[0]]))
    request = session.trace_request(live.LiveSaveRequest(seq=session.seq))
    assert len(request.events) == 64 and request.ms == 65


def test_more_than_32_manipulations_at_once_are_refused_in_a_sentence(tmp_path, monkeypatch):
    from test_open_brain import EDGES, NEURONS
    folder = tmp_path / "local"
    monkeypatch.setattr(connectome, "LOCAL_DIR", folder)
    extra = "".join(f"{100 + k},X{k},L,inter,glutamate\n" for k in range(34))
    importer.build(recipe(tmp_path, neurons=NEURONS + extra, edges=EDGES), out_dir=folder)
    session = start("mini-brain", MINI, [{"cell_type": "SensA", "value": .5}])
    switches = [{"action": "silence", "cell_type": f"X{k}"} for k in range(33)]
    with pytest.raises(live.LiveRefused, match="33 changes at once, and a run holds at most 32"):
        session.advance(live.LiveAdvanceRequest(seq=0, steps=1, switches=switches))  # before the start
    assert session.now == 0 and session.seq == 0 and session.initial.cell_types == []  # nothing stepped or kept
    session.advance(live.LiveAdvanceRequest(seq=0, steps=1))
    with pytest.raises(live.LiveRefused, match="33 manipulations at once, and a run holds at most 32"):
        session.advance(live.LiveAdvanceRequest(seq=1, steps=1, switches=switches))  # later
    assert session.now == 1 and session.seq == 1


@pytest.mark.parametrize("switch, words", [
    ({"action": "silence", "cell_type": "Nope"}, "not a cell type in the mini-brain circuit"),
    ({"action": "release", "cell_type": "InterB"}, "is not changed then"),
    ({"action": "silence", "cell_type": "SensA", "side": "left"}, None),
])
def test_malformed_or_impossible_switches_are_refused_and_nothing_steps(mini, switch, words):
    session = start("mini-brain", MINI, [{"cell_type": "SensA", "value": .5}])
    session.advance(live.LiveAdvanceRequest(seq=0, steps=3))
    if words is None:
        session.advance(live.LiveAdvanceRequest(seq=1, steps=3, switches=[switch]))
        with pytest.raises(live.LiveRefused, match="already silenced"):
            session.advance(live.LiveAdvanceRequest(seq=2, steps=3, switches=[switch]))
        assert session.now == 6
        return
    with pytest.raises(live.LiveRefused, match=words):
        session.advance(live.LiveAdvanceRequest(seq=1, steps=3, switches=[switch]))
    assert session.now == 3 and session.seq == 1


def test_two_switches_of_one_part_in_one_step_are_refused_in_a_live_sentence(mini):
    session = start("mini-brain", MINI, [{"cell_type": "SensA", "value": .5}])
    session.advance(live.LiveAdvanceRequest(seq=session.seq, steps=4))  # at 0 ms they fold into the start, in order
    with pytest.raises(live.LiveRefused, match="Two switches change InterB at once") as caught:
        session.advance(live.LiveAdvanceRequest(seq=session.seq, steps=4, switches=[
            {"action": "silence", "cell_type": "InterB"},
            {"action": "scale", "cell_type": "InterB", "side": "left", "value": .5}]))
    assert caught.value.switch == 1
    # A drive and a change of one part are two things, and go together.
    session.advance(live.LiveAdvanceRequest(seq=session.seq, steps=4, switches=[
        {"action": "silence", "cell_type": "SensA", "side": "left"},
        {"action": "drive", "cell_type": "SensA", "side": "left", "value": .9}]))
    assert len(session.events) == 2
    session.events = session.events * 31  # 62 used
    with pytest.raises(live.LiveRefused, match="so 3 more do not fit"):
        session.advance(live.LiveAdvanceRequest(seq=session.seq, steps=4, switches=[
            {"action": "silence", "cell_type": x} for x in ("InterB", "InhC", "OutD")]))


@pytest.mark.parametrize("body", [
    {"action": "scale", "cell_type": "InterB"}, {"action": "silence", "cell_type": "InterB", "value": 1},
    {"action": "wobble", "cell_type": "InterB"}, {"action": "drive", "cell_type": "SensA", "value": 3},
    {"action": "silence", "cell_type": "InterB", "at_ms": 4}, {"action": "silence", "cell_type": ""},
])
def test_the_switch_model_is_the_traces(body):
    with pytest.raises(ValueError):
        live.LiveSwitch.model_validate(body)


# --------------------------------------------------------------------------------------------- order and safety

def test_a_repeated_advance_answers_again_without_stepping_and_others_are_refused(mini):
    session = start("mini-brain", MINI, [{"cell_type": "SensA", "value": .5}])
    session.advance(live.LiveAdvanceRequest(seq=0, steps=2))
    request = live.LiveAdvanceRequest(seq=1, steps=4, switches=[{"action": "silence", "cell_type": "InterB"}])
    first = session.advance(request)
    again = session.advance(request)
    assert again is first and session.now == 6 and session.seq == 2 and len(session.events) == 1
    with pytest.raises(live.LiveConflict, match="Another tab") as caught:
        session.advance(live.LiveAdvanceRequest(seq=1, steps=8))  # an old seq with another body
    assert "step" not in str(caught.value) and "request 1" in str(caught.value)
    with pytest.raises(live.LiveConflict):
        session.advance(live.LiveAdvanceRequest(seq=7, steps=4))
    assert session.now == 6


def test_two_threads_advancing_one_session_never_interleave(mini):
    sessions = live.Sessions("t")

    def begin():
        return sessions.start(live.LiveStartRequest.model_validate({
            "circuit": "mini-brain", "parameters": MINI, "drive": [{"cell_type": "SensA", "value": .5}]}))

    def race(session, steps_each):
        outcomes = []

        def go(steps):
            try:
                outcomes.append(sessions.run(session.id, lambda x: x.advance(
                    live.LiveAdvanceRequest(seq=0, steps=steps))))
            except live.LiveConflict as exc:
                outcomes.append(exc)
        threads = [threading.Thread(target=go, args=(steps,)) for steps in steps_each]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return outcomes
    # Two different requests at the same step: one steps, the other is refused.
    s = begin()
    outcomes = race(s, (200, 300))
    assert sum(isinstance(o, dict) for o in outcomes) == 1 and sum(isinstance(o, Exception) for o in outcomes) == 1
    assert s.now in (200, 300) and s.seq == 1
    # The same request twice: one steps, the other gets the same answer.
    s = begin()
    outcomes = race(s, (100, 100))
    assert all(isinstance(o, dict) for o in outcomes) and outcomes[0] is outcomes[1]
    assert s.now == 100 and s.seq == 1


def test_an_idle_session_expires_with_a_sentence(mini, monkeypatch):
    sessions = live.Sessions("t")
    s = sessions.start(live.LiveStartRequest.model_validate({"circuit": "mini-brain", "parameters": MINI}))
    assert sessions.circuits() == {"mini-brain"}
    s.touched -= live.LIMITS["idle_s"] + 1
    sessions.sweep()
    with pytest.raises(live.LiveGone, match="nothing asked for it for 2 minutes"):
        sessions.get(s.id)
    assert sessions.circuits() == set()
    with pytest.raises(live.LiveUnknown):
        sessions.get("never")


def test_a_brain_removed_or_rebuilt_mid_run_ends_the_run(mini):
    sessions = live.Sessions("t")
    s = sessions.start(live.LiveStartRequest.model_validate({"circuit": "mini-brain", "parameters": MINI}))
    sessions.run(s.id, lambda x: x.advance(live.LiveAdvanceRequest(seq=0, steps=5)))
    path = s.path
    body = path.read_bytes()
    # Rebuilt with other wiring: the file's bytes change.
    other = mini.parent / "other"
    other.mkdir()
    built = importer.build(recipe(other, edges="pre,post,syn\n11,21,9\n12,22,9\n21,41,4\n"), out_dir=other / "out")
    rebuilt = next((other / "out").glob("mini-brain.*"))
    assert rebuilt.suffix == path.suffix, built
    rebuilt.replace(path)
    assert path.read_bytes() != body
    with pytest.raises(live.LiveGone, match="rebuilt or edited on disk"):
        sessions.run(s.id, lambda x: x.advance(live.LiveAdvanceRequest(seq=1, steps=5)))
    with pytest.raises(live.LiveGone, match="rebuilt or edited"):
        sessions.get(s.id)
    # Deleted.
    s = sessions.start(live.LiveStartRequest.model_validate({"circuit": "mini-brain", "parameters": MINI}))
    s.path.unlink()
    with pytest.raises(live.LiveGone, match="was deleted"):
        sessions.run(s.id, lambda x: x.advance(live.LiveAdvanceRequest(seq=0, steps=5)))


def test_the_cap_drops_the_oldest_idle_session_and_memory_is_refused(mini, monkeypatch):
    sessions = live.Sessions("t")
    made = []
    for k in range(live.LIMITS["sessions"]):
        made.append(sessions.start(live.LiveStartRequest.model_validate({"circuit": "mini-brain", "parameters": MINI})))
    # Runs touched a moment ago are not ended for a newer one: a burst of starts is refused at the cap.
    with pytest.raises(live.LiveConflict, match="the most at once"):
        sessions.start(live.LiveStartRequest.model_validate({"circuit": "mini-brain", "parameters": MINI}))
    assert len(sessions.live) == live.LIMITS["sessions"] and not sessions.gone
    for k, s in enumerate(made):
        s.touched -= 100 - k
    newer = sessions.start(live.LiveStartRequest.model_validate({"circuit": "mini-brain", "parameters": MINI}))
    assert len(sessions.live) == live.LIMITS["sessions"] and newer.id in sessions.live
    with pytest.raises(live.LiveGone, match="make room for a newer one"):
        sessions.get(made[0].id)
    monkeypatch.setitem(live.LIMITS, "memory_mb", 1)
    with pytest.raises(live.LiveRefused, match="needs about"):
        sessions.start(live.LiveStartRequest.model_validate({"circuit": "mini-brain", "parameters": MINI}))


def test_a_start_refused_for_memory_never_ends_another_run(mini, monkeypatch):
    sessions = live.Sessions("t")
    made = [sessions.start(live.LiveStartRequest.model_validate({"circuit": "mini-brain", "parameters": MINI}))
            for _ in range(live.LIMITS["sessions"])]
    for s in made:
        s.touched -= 100
    monkeypatch.setattr(live, "_available_mb", lambda: 1.)
    with pytest.raises(live.LiveRefused, match="needs about"):
        sessions.start(live.LiveStartRequest.model_validate({"circuit": "mini-brain", "parameters": MINI}))
    assert len(sessions.live) == live.LIMITS["sessions"] and not sessions.gone


def test_starts_at_once_are_held_to_the_memory_limit(mini, monkeypatch):
    sessions = live.Sessions("t")
    one = live.Session(live.LiveStartRequest.model_validate({"circuit": "mini-brain", "parameters": MINI}), "t")
    monkeypatch.setitem(live.LIMITS, "memory_mb", one.memory_mb * 2.5)  # room for two
    monkeypatch.setitem(live.LIMITS, "sessions", 10)
    built = []
    real = live.Session.build

    def slow(self):  # building takes a while, so the starts overlap
        built.append(self)
        time.sleep(.05)
        return real(self)
    monkeypatch.setattr(live.Session, "build", slow)
    outcomes = []

    def go():
        try:
            outcomes.append(sessions.start(live.LiveStartRequest.model_validate({"circuit": "mini-brain",
                                                                                 "parameters": MINI})))
        except live.LiveRefused as exc:
            outcomes.append(exc)
    threads = [threading.Thread(target=go) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(sessions.live) == 2 and len(built) == 2
    assert sum(isinstance(o, live.LiveRefused) for o in outcomes) == 6 and sessions.reserved == 0


def test_a_failed_build_gives_its_memory_back(mini, monkeypatch):
    sessions = live.Sessions("t")

    def broken(self):
        raise live.LiveRefused("broken on purpose")
    monkeypatch.setattr(live.Session, "build", broken)
    with pytest.raises(live.LiveRefused, match="on purpose"):
        sessions.start(live.LiveStartRequest.model_validate({"circuit": "mini-brain", "parameters": MINI}))
    assert sessions.reserved == 0 and not sessions.live


@pytest.mark.parametrize("garbage", [b'{"format": "digitalfly-circuit", "trunc', b"PK\x03\x04garbage"])
def test_a_brain_file_that_cannot_be_read_ends_the_run(mini, garbage):
    sessions = live.Sessions("t")
    s = sessions.start(live.LiveStartRequest.model_validate({"circuit": "mini-brain", "parameters": MINI}))
    s.path.write_bytes(garbage)
    with pytest.raises(live.LiveGone, match="can no longer be read, so this run ended"):
        sessions.run(s.id, lambda x: x.advance(live.LiveAdvanceRequest(seq=0, steps=5)))
    assert s.id in sessions.gone


@pytest.mark.parametrize("model, body", [
    (live.LiveAdvanceRequest, {"seq": 0, "steps": "10"}), (live.LiveAdvanceRequest, {"seq": "0", "steps": 10}),
    (live.LiveRestartRequest, {"seq": 0, "keep": "yes"}), (live.LiveStartRequest, {"circuit": "mini-brain", "seed": "3"}),
    (live.LiveStartRequest, {"circuit": "mini-brain", "fitted": 1}), (live.LiveSaveRequest, {"seq": True}),
])
def test_requests_take_numbers_and_booleans_as_themselves(model, body):
    with pytest.raises(ValueError):
        model.model_validate(body)


def test_sessions_leave_the_per_process_model_cache_alone(mini):
    p = ConnectomeParameters(circuit="mini-brain", **MINI)
    cached = toolkit._open_model(p)
    before = dict(toolkit._open_models)
    session = start("mini-brain", MINI, [{"cell_type": "SensA", "value": .5}])
    play(session, [(10, [{"action": "silence", "cell_type": "InterB"}])])
    assert toolkit._open_models == before and toolkit._open_model(p) is cached
    assert all(m is not cached for m in session.models)


def test_a_too_long_chunk_for_a_slow_brain_is_refused(mini):
    session = start("mini-brain", MINI)
    session.measured_ms = 50.  # as if each simulated ms took 50 ms here
    assert session.max_chunk == 80
    with pytest.raises(live.LiveRefused, match="at most 80 ms at a time"):
        session.advance(live.LiveAdvanceRequest(seq=0, steps=100))


def test_the_recording_interval_follows_the_brains_size():
    assert [live.record_interval(n) for n in (34, 80, 303, 1056, 1650, 8827)] == [1, 1, 1, 5, 5, 25]
    assert live.save_interval(10_000, 25, 64) == 25  # 401 samples × 64 parts within 50,000 numbers and 1,000 samples
    assert live.save_interval(10_000, 1, 64) == 20  # 501 samples: the finest that keeps both caps
    assert live.save_interval(240, 1, 80) == 1
    assert live.save_interval(10_000, 5, 1650) == 500  # 21 samples of every part: still at least 20
    with pytest.raises(ValueError, match="at most 64 parts"):
        live.save_interval(10_000, 5, 8827)


# --------------------------------------------------------------------------------------------- the endpoints

def _start(client, **more):
    body = {"circuit": "mini-brain", "suggested": True, "drive": [{"cell_type": "SensA", "value": .5}], **more}
    response = client.post("/api/live", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_the_endpoints_run_switch_restart_and_end_a_session(client):
    state = _start(client)
    sid = state["id"]
    assert state["now_ms"] == 0 and state["samples"]["shape"] == [2, 3, 1, len(state["parts"])]
    assert state["labels"]["result"] == "describes this simulation, not the animal"
    answer = client.post(f"/api/live/{sid}/advance", json={"seq": 0, "steps": 20, "switches": [
        {"action": "silence", "cell_type": "InterB"}]}).json()
    assert answer["now_ms"] == 20 and answer["events"][0]["text"] == "silence InterB"
    assert answer["in_force"]["interventions"] == [{"cell_type": "InterB", "side": "both", "mode": "silence",
                                                    "value": None}]
    data = live.decode(answer["samples"])
    assert data.shape == (2, 3, 20, len(state["parts"])) and answer["samples"]["t_ms"] == list(range(1, 21))
    # The same request again: the same answer, nothing stepped.
    again = client.post(f"/api/live/{sid}/advance", json={"seq": 0, "steps": 20, "switches": [
        {"action": "silence", "cell_type": "InterB"}]})
    assert again.status_code == 200 and again.json()["now_ms"] == 20
    bad = client.post(f"/api/live/{sid}/advance", json={"seq": 0, "steps": 5})
    assert bad.status_code == 409 and "Another tab" in bad.json()["detail"]
    refused = client.post(f"/api/live/{sid}/advance", json={"seq": 1, "steps": 5, "switches": [
        {"action": "silence", "cell_type": "InterB"}]})
    assert refused.status_code == 422 and "already silenced" in refused.json()["detail"]
    malformed = client.post(f"/api/live/{sid}/advance", json={"seq": 1, "steps": 5, "switches": [
        {"action": "scale", "cell_type": "InterB"}]})
    assert malformed.status_code == 422
    assert client.post(f"/api/live/{sid}/keep", json={}).status_code == 200
    state = client.post(f"/api/live/{sid}/restart", json={"seq": 1, "keep": True}).json()
    assert state["now_ms"] == 0 and state["seq"] == 2 and state["events"] == []
    assert state["in_force"]["interventions"][0]["cell_type"] == "InterB"
    assert client.get(f"/api/live/{sid}").json()["seq"] == 2
    assert [s["id"] for s in client.get("/api/live").json()["sessions"]] == [sid]
    assert client.delete(f"/api/live/{sid}").json()["ended"]
    gone = client.post(f"/api/live/{sid}/advance", json={"seq": 2, "steps": 5})
    assert gone.status_code == 410 and "ended on a Live brain page" in gone.json()["detail"]
    assert client.get("/api/live/0123456789abcdef").status_code == 404


def test_a_start_is_refused_in_a_sentence(client):
    for body, words in (({"circuit": "no-such-brain"}, "no circuit named"),
                        ({"circuit": "mini-brain", "drive": [{"cell_type": "Nope", "value": .5}]}, "Nope"),
                        ({"circuit": "mini-brain", "parameters": {"synapse_threshold": 50}}, "nothing would spread")):
        response = client.post("/api/live", json=body)
        assert response.status_code == 422 and words in response.json()["detail"], response.text
    assert client.post("/api/live", json={"circuit": "mini-brain", "seed": -1}).status_code == 422
    # A value the models refuse names its place in the request and its own range.
    for body, words in (({"drive": [{"cell_type": "InterB", "value": .5}, {"cell_type": "InterB", "value": 5}]},
                         "Drive 2 has a value that is not a number from 0 to 1."),
                        ({"drive": [{"cell_type": "", "value": .5}]}, "Drive 1 names no part."),
                        ({"drive": [{"cell_type": "InterB", "value": .5, "side": "up"}]},
                         "Drive 1 is for a side that does not exist. The side is both, left or right."),
                        ({"manipulations": [{"name": "", "mode": "silence"}]}, "Change 1 names no part."),
                        ({"manipulations": [{"name": "InterB", "mode": "activate", "value": 501}]},
                         "Change 1 has a value that is not a number from 0 to 500.")):
        response = client.post("/api/live", json={"circuit": "mini-brain", **body})
        assert response.status_code == 422 and response.json()["detail"] == words, response.text


def test_an_edited_brain_in_a_live_run_cannot_be_deleted_until_the_run_ends(client):
    from digitalfly import edits
    edits.save("mini-brain", [{"op": "cut", "pre": {"types": ["InhC"]}, "post": {"types": ["OutD"]}}], name="busy")
    state = _start(client, circuit="edit-busy")
    assert "edit-busy" in client.get("/api/edits/busy").json()["busy"]
    refused = client.delete("/api/edits/edit-busy")
    assert refused.status_code == 409 and "Live brain page" in refused.json()["detail"]
    assert "Let it finish" not in refused.json()["detail"]
    client.delete(f"/api/live/{state['id']}")
    assert client.delete("/api/edits/edit-busy").status_code == 200


def test_saving_runs_the_trace_job_and_its_report_holds_the_sessions_series(client):
    state = _start(client, seed=3)
    sid, seq = state["id"], 0
    plan = [(12, []), (9, [{"action": "silence", "cell_type": "InterB", "side": "left"}]),
            (20, [{"action": "drive", "cell_type": "SensA", "value": .8}]),
            (7, [{"action": "release", "cell_type": "InterB", "side": "left"}])]
    t, columns = [0], [live.decode(state["samples"])]
    session = client.app.state.live.live[sid]
    raw = [[np.atleast_2d(c) for c in run] for run in session.first]
    for steps, switches in plan:
        answer = client.post(f"/api/live/{sid}/advance", json={"seq": seq, "steps": steps,
                                                               "switches": switches}).json()
        seq = answer["seq"]
        t += answer["samples"]["t_ms"]
        for run, (mean, left, right) in zip(raw, session.raw["columns"]):
            run[0] = np.vstack([run[0], mean])
    accepted = client.post(f"/api/live/{sid}/save", json={"seq": seq})
    assert accepted.status_code == 202, accepted.text
    job = follow(client, accepted.json()["job"])
    assert job["status"] == "done", job
    detail = client.get(f"/api/reports/{accepted.json()['report']}").json()
    report = detail["summary"]
    assert report["command"] == "open-loop-trace" and report["ms"] == 48 and report["seed"] == 3
    assert [e["text"] for e in report["events"]] == ["silence InterB (left)", "drive SensA at 0.8",
                                                     "release InterB (left)"]
    every = report["record_every_ms"]
    assert every == 1 and report["trace"]["t_ms"] == t
    # Nine significant digits of the session's own float64 numbers.
    for label, run in (("baseline", raw[0]), ("manipulated", raw[1])):
        expected = [[None if not np.isfinite(v) else float(f"{v:.9g}") for v in row] for row in run[0].T.tolist()]
        assert report["trace"][label] == expected
    # A run of nothing cannot be saved, and an out-of-date seq is refused.
    assert client.post(f"/api/live/{sid}/save", json={"seq": 0}).status_code == 409


def test_refused_live_requests_answer_in_sentences(client):
    state = _start(client)
    sid = state["id"]
    for body, words in (({"seq": 0, "steps": 0}, "Step 1 to 1,000 ms"),
                        ({"seq": 0, "steps": "10"}, "Step 1 to 1,000 ms"),
                        ({"seq": -1, "steps": 5}, "sequence number"),
                        ({"seq": 0, "steps": 5, "switches": [{"action": "explode", "cell_type": "InterB"}]},
                         "silence, scale, activate, release, drive or stop-drive"),
                        ({"seq": 0, "steps": 5, "switches": [{"action": "scale", "cell_type": "InterB"}]},
                         "need a value")):
        response = client.post(f"/api/live/{sid}/advance", json=body)
        detail = response.json()["detail"]
        assert response.status_code == 422 and isinstance(detail, str) and words in detail, (body, detail)
        assert ":" not in detail and ";" not in detail
    refused = client.post(f"/api/live/{sid}/advance", json={"seq": 0, "steps": 5, "switches": [
        {"action": "silence", "cell_type": "InhC"}, {"action": "release", "cell_type": "OutD"}]})
    assert refused.status_code == 422 and refused.json()["switch"] == 1
    assert client.post(f"/api/live/{sid}/save", json={"seq": 0, "measure": ["Nope"]}).status_code == 422
    words = client.post(f"/api/live/{sid}/save", json={"seq": 0, "measure": ["Nope"]}).json()["detail"]
    assert ":" not in words


def test_a_brain_in_a_live_run_is_not_imported_over(client):
    state = _start(client)
    refused = client.post("/api/connectome/import", json={"recipe": "mini-brain"})
    assert refused.status_code == 409 and "Live brain page" in refused.json()["detail"]
    client.delete(f"/api/live/{state['id']}")
