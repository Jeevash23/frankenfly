"""Live sessions: an open-loop run of any brain from rest, advanced a chunk at a time while a person watches and
switches parts on and off (the **Live brain** page; docs/CONNECTOMES.md, "A brain live").

A session is open loop over time (toolkit.open_loop_trace) cut into chunks that the page asks for. It holds two
models of its own, one with the changes and one without them, under the same drive, drive switches and seed, and
steps both with toolkit.step_open_loop. Each advance brings the switches to apply from the session's time now, in the
trace's vocabulary (silence, scale, activate, release, drive, stop-drive, with sides), and toolkit.open_loop_timetable
checks and resolves the whole timetable so far, so a session and a trace read switches one way. Chunks never change
the numbers: a session advanced in any chunks gives the series open_loop_trace gives in one go for the same
timetable (backend/tests/test_live.py).

Saving starts the existing trace job with the session's seed, drive, parameters, run length and timetable, so the
saved numbers come from the one code path anyone can rerun from the command line. A session's limits are the trace's
(10,000 ms, 64 switches, 32 manipulations at once), so every session can be saved; what a report keeps (its parts
and how often) is chosen to fit the trace's cap of 50,000 numbers, and the page says so before it saves.

Nothing here writes to a circuit, a default or a report except the save, which is an ordinary trace job. Sessions
live in this process only: the page drives the clock, a closed tab stops asking, and an idle session expires.
Labels: structure and signs come from the circuit's labels; dynamics, drive and switches are engineered; results
describe this simulation, not the animal."""
from __future__ import annotations

import base64
import os
import re
import secrets
import threading
import time
from typing import Literal

import numpy as np
from pydantic import Field, model_validator

from digitalfly import toolkit
from digitalfly.api.models import CellTypeIntervention, CellTypeName, Interventions, StrictModel
from digitalfly.data.experiments import (CircuitChoice, DriveItem, OpenLoopTraceRequest, Refused, Side, TraceEvent,
                                         _check_drive, _check_manipulations, _check_spreads, resolve_parameters)
from digitalfly.neural import connectome

# The session's limits. The run length, the switches and the manipulations at once are the trace's, so that a
# session can always be saved as a trace. The rest keep the machine safe.
LIMITS = {
    "ms": 10_000,  # a session's run, as a trace's (OpenLoopTiming.ms)
    "switches": toolkit.TRACE_LIMITS["events"],  # timed switches in one run, as a trace's
    "at_once": 32,  # manipulations in force at once, as a trace's (open_loop_timetable)
    "drive_items": 32,  # drive items at the start, as a request's
    "sessions": 4,  # sessions at once in this app
    "idle_s": 120,  # a session nobody asked about for this long ends
    "chunk_ms": 1000,  # the most milliseconds one advance may step
    "chunk_seconds": 4.,  # and the most it may take, by the brain's measured or estimated speed
    "numbers_per_ms": 2_500,  # what the recording interval keeps to: parts × 6 numbers per simulated ms
    "memory_mb": 1_200,  # every session's models together, by estimate
}
INTERVALS = (1, 2, 5, 10, 20, 25, 50)  # a session's recording interval; each divides LIMITS["ms"]
ENCODING = "float32-le-base64"
PACES = (10, 25, 50, 100, 200)  # simulated ms per second of wall time the page offers


class LiveRefused(Refused):
    """A request that cannot be carried out as it is (422)."""


class LiveConflict(RuntimeError):
    """A request that does not fit the session's state now (409): out of order, or another advance is running."""


class LiveGone(RuntimeError):
    """The session ended (410), with the reason in a sentence."""


class LiveUnknown(KeyError):
    """No session of that id (404): never started here, or the app restarted."""


# ---------------------------------------------------------------------------------------------- request models

class LiveStartRequest(CircuitChoice):
    """POST /api/live: start a live run of a brain from rest. The parameters are chosen as for an open-loop
    experiment (the circuit's suggested ones, or a fitted brain as fitted, then `parameters`)."""
    fitted: bool = Field(default=False, description="Run a fitted brain as fitted: its fitted gains (then "
                                                    "`parameters`) and its output multipliers in both runs")
    seed: int = Field(default=0, ge=0, le=2**31 - 1)
    drive: list[DriveItem] = Field(default_factory=list, max_length=32,
                                   description="Drive from 0 ms (engineered sensor-style input, 0 to 1)")
    manipulations: list[CellTypeIntervention] = Field(default_factory=list, max_length=32,
                                                      description="Changes from 0 ms, in the run with the changes")


class LiveSwitch(StrictModel):
    """A switch to apply from the session's time now: a trace's switch (TraceEvent) without its time."""
    action: Literal["silence", "scale", "activate", "release", "drive", "stop-drive"]
    cell_type: CellTypeName
    side: Side = "both"
    value: float | None = Field(default=None, ge=0, le=500, description="scale: factor 0-2; activate: clamped rate "
                                                                       "up to 1 (rate) or Hz (spiking); drive: 0-1")

    @model_validator(mode="after")
    def as_a_trace_switch(self):
        TraceEvent(at_ms=0, **self.model_dump())  # the trace's own checks of a value against its action
        return self


class LiveAdvanceRequest(StrictModel):
    """POST /api/live/{id}/advance: apply the switches from now, then step `steps` milliseconds."""
    seq: int = Field(ge=0, description="The session's sequence number this request follows (from its last answer)")
    steps: int = Field(ge=1, le=LIMITS["chunk_ms"], description="Milliseconds to step, a whole number of the "
                                                                "session's recording interval")
    switches: list[LiveSwitch] = Field(default_factory=list, max_length=LIMITS["switches"])


class LiveRestartRequest(StrictModel):
    """POST /api/live/{id}/restart: back to rest at 0 ms, the switches in force now kept from the start or cleared."""
    seq: int = Field(ge=0)
    keep: bool = Field(default=True, description="Keep what is in force now (changes and drive) from 0 ms; else "
                                                 "go back to the drive the session started with and no changes")


class LiveSaveRequest(StrictModel):
    """POST /api/live/{id}/save: save the run so far as an ordinary open-loop-trace report, through the trace job."""
    seq: int = Field(ge=0)
    measure: list[CellTypeName] = Field(default_factory=list, max_length=64,
                                        description="Parts the report keeps; empty for every part, when they fit")


class LiveKeep(StrictModel):
    """POST /api/live/{id}/keep: keep a paused session from expiring."""


# --------------------------------------------------------------------------------------------- response models

class LivePart(StrictModel):
    cell_type: str
    super_class: str
    cell_class: str
    neurons: int
    left: int
    right: int
    sided: bool = Field(description="Neurons on both sides, so its left and right are recorded")


class LiveSamples(StrictModel):
    """Every part's mean activity (and its left and right means where it has both sides) at each sample time, in
    both runs: one float32 array, little-endian, base64, of shape [2 runs (without, with the changes), 3 (mean,
    left, right), samples, parts], NaN where a part has no side. The session itself keeps float64; a saved report
    keeps nine significant digits."""
    t_ms: list[int]
    encoding: Literal["float32-le-base64"]
    shape: list[int]
    data: str


class LiveItem(StrictModel):
    cell_type: str
    side: str
    mode: str | None = Field(description="silence, scale or activate; null for a drive item")
    value: float | None


class LiveInForce(StrictModel):
    interventions: list[LiveItem]
    drive: list[LiveItem]


class LiveEvent(StrictModel):
    """A switch as the timetable resolved it (toolkit.open_loop_timetable)."""
    event: int
    at_ms: int
    action: str
    cell_type: str
    side: str
    value: float | None
    text: str
    neurons: int
    effect: str
    replaces: list[dict] | None = None
    ends: list[dict] | None = None
    keeps: list[dict] | None = None


class LiveSpeed(StrictModel):
    ms_per_step: float = Field(description="Wall milliseconds per simulated millisecond, both runs, measured on the "
                                           "last advance (an estimate before the first)")
    measured: bool
    pace_max: float = Field(description="The most simulated ms per wall second this brain can keep here")


class LiveState(StrictModel):
    """A session: what it runs, its parts, its limits, the time now, what is in force and every switch so far."""
    id: str
    instance_id: str
    seq: int
    circuit: str
    title: str
    species: str | None
    dynamics: str
    seed: int
    fitted: bool
    record_every_ms: int
    now_ms: int
    limit_ms: int
    max_chunk_ms: int
    switches_used: int
    limits: dict
    paces: list[int]
    parts: list[LivePart]
    in_force: LiveInForce
    initial: LiveInForce = Field(description="What holds from 0 ms: the changes and drive the run started with (or, "
                                             "after a restart that kept them, what was in force then)")
    events: list[LiveEvent]
    samples: LiveSamples = Field(description="The sample at the time now (after a start or a restart, at 0 ms)")
    speed: LiveSpeed
    memory_mb: float
    labels: dict[str, str]
    units: str
    counts: dict
    signs: dict
    weights: dict | None = None
    standing: list[dict] | None = None
    fitted_state: dict | None = None
    note: str


class LiveAdvance(StrictModel):
    """One chunk: its samples (every recording time after the time before it, up to the time now), the switches it
    applied as resolved, what is in force now, and how long it took."""
    seq: int
    now_ms: int
    remaining_ms: int
    switches_used: int
    samples: LiveSamples
    events: list[LiveEvent]
    in_force: LiveInForce
    compute_ms: float
    speed: LiveSpeed


class LiveEnded(StrictModel):
    ended: bool
    reason: str


class LiveList(StrictModel):
    limits: dict
    paces: list[int]
    sessions: list[dict]


# ------------------------------------------------------------------------------------------------------ helpers

def record_interval(parts: int) -> int:
    """The finest interval of INTERVALS whose numbers per simulated ms (parts × 2 runs × 3) stay within the limit."""
    for every in INTERVALS:
        if parts * 6 / every <= LIMITS["numbers_per_ms"]:
            return every
    return INTERVALS[-1]


def estimate_ms_per_step(neurons: int, connections: int, dynamics: str, every: int) -> float:
    """Wall ms per simulated ms for both runs, from measurements on the reference laptop (December 2026): a cost per
    active connection, and the recording's cost per neuron spread over the interval. Generous on purpose."""
    step = (.02 + 1.1e-6 * connections) if dynamics == "rate" else (.15 + 2.3e-6 * connections)
    record = 3e-5 * neurons / every
    return 2 * (step + record) * 1.25


def estimate_memory_mb(neurons: int, connections: int, dynamics: str) -> float:
    """Both models of a session, by estimate: the weights (24 bytes a connection, with room for a scaled copy) and
    some forty vectors per neuron (rates, spiking state, the spike queue of 19 slots, drives, samples)."""
    per_model = connections * 24 + neurons * 8 * (40 if dynamics == "spiking" else 12)
    return 2 * per_model / 2**20 + 2.


def _available_mb() -> float | None:
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        return None
    return None


def encode(arrays: list[np.ndarray]) -> str:
    """Arrays of equal shape, stacked in order, as float32 little-endian base64."""
    stacked = np.stack([np.asarray(a, dtype="<f4") for a in arrays])
    return base64.b64encode(np.ascontiguousarray(stacked).tobytes()).decode("ascii")


def decode(samples: dict) -> np.ndarray:
    """A LiveSamples answer back to its float32 array (tests and clients)."""
    raw = base64.b64decode(samples["data"])
    return np.frombuffer(raw, dtype="<f4").reshape(samples["shape"])


def _items(items: list[dict], drive: bool) -> list[dict]:
    return [{"cell_type": i["cell_type"], "side": i["side"], "mode": None if drive else i["mode"],
             "value": i.get("value")} for i in items]


def _clean_event(e: dict) -> dict:
    out = {k: e.get(k) for k in ("event", "at_ms", "action", "cell_type", "side", "value", "text", "neurons")}
    out["effect"] = e.get("effect") or ""
    for key in ("replaces", "ends", "keeps"):
        if key in e:
            out[key] = e[key] if isinstance(e[key], list) else [e[key]]
    return out


def save_interval(now_ms: int, every: int, parts: int) -> int:
    """How often a saved report of `now_ms` ms and `parts` parts records: the finest of the trace's intervals that is
    a whole number of the session's own (so the report's samples are samples the page drew) and fits the trace's caps.
    ValueError says what to change when none does."""
    least = min(toolkit.TRACE_LIMITS["min_samples"], now_ms // every + 1)
    for r in toolkit.TRACE_INTERVALS:
        if r % every or r > now_ms:
            continue
        try:
            plan = toolkit.trace_plan(now_ms, parts, r)
        except ValueError:
            continue
        if plan["samples"] >= least:
            return r
    raise ValueError(f"A report of {now_ms:,} ms cannot keep {parts:,} parts within the trace's cap of "
                     f"{toolkit.TRACE_LIMITS['cells']:,} numbers. Choose at most 64 parts to keep.")


# ----------------------------------------------------------------------------------------------------- sessions

class Session:
    """One live run: two models (without and with the changes), its timetable so far and its time now."""

    def __init__(self, request: LiveStartRequest, instance_id: str):
        self.request = request
        self.instance_id = instance_id
        self.id = secrets.token_hex(8)
        p, data, chosen = resolve_parameters(request)
        _check_drive(data, request.drive)
        _check_manipulations(p, data, request.manipulations)
        _check_spreads(p, data)
        self.parameters, self.data = p, data
        self.path, self.sha256 = data.path, data.sha256
        self.stat = self._stat()
        self.standing = None
        if request.fitted:
            from digitalfly import fit
            self.standing = toolkit.check_standing(p, fit.as_fitted(request.circuit)[1] or None, data.path)
        self.parts_n = len(data.type_names)
        self.every = record_interval(self.parts_n)
        self.lock = threading.Lock()
        self.touched = time.monotonic()
        self.started = time.time()
        self.seq = 0
        self.last: tuple[int, str, dict] | None = None  # (seq it answered, request key, answer), for a retry
        self.ended: str | None = None
        self.measured_ms: float | None = None
        connections = int(len(data.synapses))
        self.memory_mb = estimate_memory_mb(len(data.ids), connections, p.dynamics)
        self.estimate = estimate_ms_per_step(len(data.ids), connections, p.dynamics, self.every)
        try:
            self.models = [toolkit.open_model(p, data.path), toolkit.open_model(p, data.path)]
        except ValueError as exc:
            raise LiveRefused(str(exc)) from exc
        self.initial = Interventions(cell_types=list(request.manipulations))
        self.initial_drive = [(d.cell_type, d.side, d.value) for d in request.drive]
        self._reset(self.initial, self.initial_drive)

    # The run from rest under these initial changes and drive.
    def _reset(self, interventions: Interventions, drive_items: list[tuple]):
        try:
            checked = toolkit.check_open_interventions(self.parameters, interventions, self.path)
            table = toolkit.open_loop_timetable(self.parameters, self.data, checked, drive_items, [], self.every)
            toolkit._drive_vector(self.data, drive_items)
        except ValueError as exc:
            raise LiveRefused(str(exc)) from exc
        self.initial, self.initial_drive = checked, list(drive_items)
        self.events: list[dict] = []
        self.resolved: list[dict] = []
        self.now = 0
        self.segment = table["segments"][-1]
        for model in self.models:
            model.reset(self.request.seed)
        self.first = [toolkit._trace_sample(m, None) for m in self.models]

    def _stat(self):
        try:
            s = os.stat(self.path)
        except OSError:
            return None
        return (s.st_mtime_ns, s.st_size)

    def check_brain(self):
        """End the session, in a sentence, when its brain's file is gone or no longer the one it loaded."""
        name = self.data.key
        try:
            current = connectome.circuit_path(name)
        except (FileNotFoundError, ValueError):
            current = None
        if current is None or not current.exists():
            raise LiveGone(f"The {name} brain was deleted, so this run ended. Choose another brain to start again.")
        stat = self._stat()
        if current != self.path or stat != self.stat:
            changed = connectome.load_circuit(current).sha256 != self.sha256 if current.exists() else True
            if changed:
                raise LiveGone(f"The {name} brain was rebuilt or edited on disk since this run started, so this run "
                               "ended. Start again to run the brain as it is now.")
            self.stat = stat

    @property
    def max_chunk(self) -> int:
        per = self.measured_ms if self.measured_ms is not None else self.estimate
        most = int(LIMITS["chunk_seconds"] * 1000 / max(per, 1e-6))
        most = min(LIMITS["chunk_ms"], most) // self.every * self.every
        return max(self.every, most)

    def speed(self) -> dict:
        per = self.measured_ms if self.measured_ms is not None else self.estimate
        return {"ms_per_step": round(per, 4), "measured": self.measured_ms is not None,
                "pace_max": round(1000 / max(per, 1e-6), 1)}

    def in_force(self) -> dict:
        return {"interventions": _items(self.segment["interventions"], False),
                "drive": _items(self.segment["drive"], True)}

    def _samples(self, times: list[int], columns: list[tuple]) -> dict:
        """`columns`: per run, (mean, left, right) arrays of samples × parts. Parts without both sides are NaN on
        each side, as a trace leaves them out."""
        arrays = []
        for mean, left, right in columns:
            left, right = np.array(left, dtype=float), np.array(right, dtype=float)
            left[:, ~self.sided] = np.nan
            right[:, ~self.sided] = np.nan
            arrays += [mean, left, right]
        n = len(times)
        stacked = [np.asarray(a, dtype=float).reshape(n, self.parts_n) for a in arrays]
        return {"t_ms": times, "encoding": ENCODING, "shape": [2, 3, n, self.parts_n],
                "data": encode(stacked)}

    @property
    def sided(self) -> np.ndarray:
        if not hasattr(self, "_sided"):
            self._sided = np.array([p["sided"] for p in self.part_list()], dtype=bool)
        return self._sided

    def part_list(self) -> list[dict]:
        if hasattr(self, "_parts"):
            return self._parts
        data = self.data
        super_class = np.asarray(data.super_class, dtype=str)
        cell_class = np.asarray(data.cell_class, dtype=str)
        out = []
        for name in data.type_names:
            members = data.type_members[name]
            left = int((data.side[members] == "left").sum())
            right = int((data.side[members] == "right").sum())

            def most(values):
                if not len(values):
                    return ""
                found, counts = np.unique(values, return_counts=True)
                return str(found[int(np.argmax(counts))])
            out.append({"cell_type": name, "super_class": most(super_class[members]),
                        "cell_class": most(cell_class[members]), "neurons": int(len(members)), "left": left,
                        "right": right, "sided": left > 0 and right > 0})
        self._parts = out
        return out

    def state(self) -> dict:
        data, p, m = self.data, self.parameters, self.models[1]
        labels = {**toolkit._open_labels(data, p.dynamics),
                  "switches": "engineered: switches at chosen times, applied between steps without resetting the "
                              "state",
                  "pace": "engineered: the page slows the run to a pace a person can follow, and the numbers do "
                          "not depend on it"}
        fitted = toolkit._fit_fields(data, p, self.standing, labels)
        columns = [tuple(np.atleast_2d(c) for c in toolkit._trace_sample(model, None)) for model in self.models]
        return {
            "id": self.id, "instance_id": self.instance_id, "seq": self.seq, "circuit": data.key,
            "title": str(data.info.get("title") or data.key),
            "species": data.species, "dynamics": p.dynamics, "seed": self.request.seed,
            "fitted": self.request.fitted, "record_every_ms": self.every, "now_ms": self.now,
            "limit_ms": LIMITS["ms"], "max_chunk_ms": self.max_chunk, "switches_used": len(self.events),
            "limits": LIMITS, "paces": list(PACES), "parts": self.part_list(), "in_force": self.in_force(),
            "initial": {"interventions": [{"cell_type": c.name, "side": c.side, "mode": c.mode,
                                           "value": None if c.mode == "silence" else c.value}
                                          for c in self.initial.cell_types],
                        "drive": [{"cell_type": n, "side": s_, "mode": None, "value": v}
                                  for n, s_, v in self.initial_drive]},
            "events": [_clean_event(e) for e in self.resolved],
            "samples": self._samples([self.now], columns),
            "speed": self.speed(), "memory_mb": round(self.memory_mb, 1), "labels": labels,
            "units": "firing rate (spikes/s) ÷ rate scale" if p.dynamics == "spiking" else "dimensionless rate",
            "counts": m.counts, "signs": connectome.describe_signs(data, p.other_transmitters),
            "weights": toolkit._open_weights(m).get("weights"),
            "standing": [{**i, "label": "fitted: an output multiplier chosen by a fit, applied in both runs"}
                         for i in m.manipulation(self.standing).items] if self.standing is not None else None,
            "fitted_state": fitted.get("fitted_state"),
            "note": "Two runs from rest under the same drive, drive switches and seed: one with the changes and "
                    "switches, one without them. Switches apply from the step that starts at the time they are "
                    "made and never reset the state. The pace only slows the page down. Results describe this "
                    "simulation, not the animal."}

    # ---- advancing

    def advance(self, request: LiveAdvanceRequest) -> dict:
        key = request.model_dump_json()
        if request.seq != self.seq:
            if self.last is not None and request.seq == self.last[0] and key == self.last[1]:
                return self.last[2]  # the same request again (a retry after a lost answer): its answer, not a step
            raise LiveConflict(f"This run is at step {self.seq} and the request follows step {request.seq}. Another "
                               "tab may be playing it. Reload it here, or start a new run.")
        if request.steps % self.every:
            raise LiveRefused(f"Step a whole number of {self.every} ms (this run records every {self.every} ms), "
                              f"not {request.steps}.")
        if self.now + request.steps > LIMITS["ms"]:
            left = LIMITS["ms"] - self.now
            raise LiveRefused(f"This run is at {self.now:,} ms, and a run goes to {LIMITS['ms']:,} ms at most"
                              + (f", so {left:,} ms are left." if left else ". Save it, or start again from rest."))
        if request.steps > self.max_chunk:
            raise LiveRefused(f"This brain steps at most {self.max_chunk:,} ms at a time here, not {request.steps:,}.")
        used, new = len(self.events), len(request.switches)
        if used + new > LIMITS["switches"]:
            raise LiveRefused(f"This run has used {used} of its {LIMITS['switches']} switches, so {new} more "
                              f"{'does' if new == 1 else 'do'} not fit. Save it, or start again from rest with the "
                              "switches kept.")
        for k, s in enumerate(request.switches):  # one step, one switch of a part: say so of this request
            drives = s.action in ("drive", "stop-drive")
            for o in request.switches[:k]:
                if o.cell_type == s.cell_type and (o.action in ("drive", "stop-drive")) == drives and \
                        (o.side == s.side or "both" in (o.side, s.side)):
                    raise LiveRefused(f"Two switches change {s.cell_type} at once. Send "
                                      "one, and the other with a later step.")
        events = self.events + [{"at_ms": self.now, **s.model_dump()} for s in request.switches]
        end = self.now + request.steps
        try:
            table = toolkit.open_loop_timetable(self.parameters, self.data, self.initial, self.initial_drive, events,
                                                end)
        except ValueError as exc:
            raise LiveRefused(_live_words(str(exc), used)) from exc
        segment = table["segments"][-1]
        if len(segment["drive"]) > LIMITS["drive_items"]:
            raise LiveRefused(f"At most {LIMITS['drive_items']} parts (or sides of parts) are driven at once, so a "
                              "saved run can be rerun. Stop driving one first.")
        drive = toolkit._drive_vector(self.data, [(d["cell_type"], d["side"], d["value"]) for d in segment["drive"]])
        start = time.perf_counter()
        columns = []
        try:
            for model, manipulated in zip(self.models, (False, True)):
                switches = toolkit._segment_switches(segment, self.standing, manipulated)
                step = toolkit.step_open_loop(model, switches, drive, request.steps, self.now, self.every, None)
                columns.append((step["mean"], step["left"], step["right"]))
        except (FloatingPointError, ValueError) as exc:  # the models are part-way through: the run cannot go on
            self.ended = f"The run stopped at {self.now:,} ms because the model failed ({exc}). Start again."
            raise LiveGone(self.ended) from exc
        compute = (time.perf_counter() - start) * 1000
        per = compute / request.steps
        self.measured_ms = per if self.measured_ms is None else .5 * self.measured_ms + .5 * per
        times = step["t_ms"]
        self.raw = {"t_ms": times, "columns": columns}  # the chunk's samples in float64, as computed (tests)
        self.events, self.now, self.segment = events, end, segment
        fresh = [e for e in table["events"] if e["event"] > used]
        self.resolved += fresh
        self.seq += 1
        answer = {"seq": self.seq, "now_ms": self.now, "remaining_ms": LIMITS["ms"] - self.now,
                  "switches_used": len(self.events), "samples": self._samples(times, columns),
                  "events": [_clean_event(e) for e in fresh], "in_force": self.in_force(),
                  "compute_ms": round(compute, 2), "speed": self.speed()}
        self.last = (request.seq, key, answer)
        return answer

    def restart(self, request: LiveRestartRequest) -> dict:
        if request.seq != self.seq:
            raise LiveConflict(f"This run is at step {self.seq} and the request follows step {request.seq}. Another "
                               "tab may be playing it. Reload it here, or start a new run.")
        if request.keep:
            items = [CellTypeIntervention(name=i["cell_type"], side=i["side"], mode=i["mode"],
                                          **({} if i["mode"] == "silence" else {"value": i["value"]}))
                     for i in self.segment["interventions"]]
            drive = [(d["cell_type"], d["side"], d["value"]) for d in self.segment["drive"]]
            self._reset(Interventions(cell_types=items), drive)
        else:
            self._reset(Interventions(cell_types=list(self.request.manipulations)),
                        [(d.cell_type, d.side, d.value) for d in self.request.drive])
        self.seq += 1
        self.last = None
        return self.state()

    def trace_request(self, request: LiveSaveRequest) -> OpenLoopTraceRequest:
        """The open-loop-trace request that reruns this session from rest: its seed, parameters, drive and changes
        from 0 ms, its switches at their times, its run so far, and an interval its samples share."""
        if request.seq != self.seq:
            raise LiveConflict("This run moved on while it was being saved. Save it again.")
        if self.now == 0:
            raise LiveRefused("Run it for a moment before saving: nothing has happened yet.")
        names = list(dict.fromkeys(request.measure))
        unknown = [n for n in names if n not in self.data.type_members]
        if unknown:
            raise LiveRefused(f"Not a part of the {self.data.key} brain: {', '.join(unknown[:5])}.")
        try:
            every = save_interval(self.now, self.every, len(names) or self.parts_n)
        except ValueError as exc:
            raise LiveRefused(str(exc)) from exc
        manipulations = [{"name": c.name, "side": c.side, "mode": c.mode,
                          **({} if c.mode == "silence" else {"value": c.value})} for c in self.initial.cell_types]
        r = self.request
        return OpenLoopTraceRequest.model_validate({
            "circuit": r.circuit, "suggested": r.suggested, "fitted": r.fitted,
            "parameters": r.parameters.model_dump(exclude_unset=True) if r.parameters is not None else None,
            "seed": r.seed, "ms": self.now, "average_ms": min(100, self.now),
            "drive": [{"cell_type": n, "side": s, "value": v} for n, s, v in self.initial_drive],
            "manipulations": manipulations, "measure": names, "record_every_ms": every,
            "events": [{k: e[k] for k in ("at_ms", "action", "cell_type", "side")}
                       | ({"value": e["value"]} if e.get("value") is not None else {}) for e in self.events]})


def _live_words(message: str, used: int) -> str:
    """A timetable refusal, said of the switch being made now rather than by its number in the run."""
    return re.sub(r"Switch (\d+)", lambda m: "This switch" if int(m.group(1)) > used else f"Switch {m.group(1)}",
                  message, count=1)


class Sessions:
    """The live sessions of this app: at most LIMITS["sessions"], each ended when idle for LIMITS["idle_s"]."""

    def __init__(self, instance_id: str = ""):
        self.instance_id = instance_id
        self.lock = threading.Lock()
        self.live: dict[str, Session] = {}
        self.gone: dict[str, str] = {}  # ended sessions' reasons, the last 200

    def _end(self, session: Session, reason: str):
        session.ended = reason
        self.live.pop(session.id, None)
        self.gone[session.id] = reason
        while len(self.gone) > 200:
            self.gone.pop(next(iter(self.gone)))

    def sweep(self):
        now = time.monotonic()
        with self.lock:
            for s in list(self.live.values()):
                if not s.lock.locked() and now - s.touched > LIMITS["idle_s"]:
                    self._end(s, f"This run ended because nothing asked for it for {LIMITS['idle_s'] // 60} "
                                 "minutes. Start again.")

    def circuits(self) -> set[str]:
        """The brains live sessions use, which no edit may replace or delete meanwhile."""
        self.sweep()
        with self.lock:
            return {s.data.key for s in self.live.values()}

    def start(self, request: LiveStartRequest) -> Session:
        self.sweep()
        session = Session(request, self.instance_id)  # every check of the request, the brain and the models
        with self.lock:
            if len(self.live) >= LIMITS["sessions"]:
                idle = [s for s in self.live.values() if not s.lock.locked()]
                if not idle:
                    raise LiveConflict(f"{LIMITS['sessions']} live runs are going in this app, the most at once. End "
                                       "one, or wait for one to finish.")
                oldest = min(idle, key=lambda s: s.touched)
                self._end(oldest, "This run ended to make room for a newer one. At most "
                                  f"{LIMITS['sessions']} live runs go at once.")
            total = sum(s.memory_mb for s in self.live.values()) + session.memory_mb
            available = _available_mb()
            if total > LIMITS["memory_mb"] or (available is not None and session.memory_mb > available / 2):
                raise LiveRefused(f"A live run of the {session.data.key} brain needs about "
                                  f"{session.memory_mb:,.0f} MB, and the live runs here would then hold "
                                  f"{total:,.0f} MB" + (f" with {available:,.0f} MB free" if available else "")
                                  + f". End another live run first, or choose a smaller brain.")
            self.live[session.id] = session
        return session

    def get(self, session_id: str) -> Session:
        self.sweep()
        with self.lock:
            session = self.live.get(session_id)
            if session is None:
                if session_id in self.gone:
                    raise LiveGone(self.gone[session_id])
                raise LiveUnknown(session_id)
            session.touched = time.monotonic()
            return session

    def run(self, session_id: str, work):
        """`work(session)` under the session's lock, ending the session when its brain changed or the work says so."""
        session = self.get(session_id)
        if not session.lock.acquire(timeout=30):
            raise LiveConflict("This run is still stepping from an earlier request. Try again in a moment.")
        try:
            if session.ended:
                raise LiveGone(session.ended)
            try:
                session.check_brain()
                return work(session)
            except LiveGone as exc:
                with self.lock:
                    self._end(session, str(exc))
                raise
        finally:
            session.touched = time.monotonic()
            session.lock.release()

    def end(self, session_id: str, reason: str = "This run was ended from its page.") -> None:
        with self.lock:
            session = self.live.get(session_id)
            if session is None:
                if session_id in self.gone:
                    return
                raise LiveUnknown(session_id)
            self._end(session, reason)

    def listing(self) -> list[dict]:
        self.sweep()
        now = time.monotonic()
        with self.lock:
            return [{"id": s.id, "circuit": s.data.key, "dynamics": s.parameters.dynamics, "now_ms": s.now,
                     "idle_s": round(now - s.touched, 1), "memory_mb": round(s.memory_mb, 1)}
                    for s in self.live.values()]

    def close(self):
        with self.lock:
            for s in list(self.live.values()):
                self._end(s, "The app stopped, so this run ended.")


__all__ = ["LIMITS", "PACES", "Sessions", "Session", "LiveStartRequest", "LiveAdvanceRequest", "LiveRestartRequest",
           "LiveSaveRequest", "LiveState", "LiveAdvance", "LiveRefused", "LiveConflict", "LiveGone", "LiveUnknown",
           "save_interval", "record_interval", "decode"]
