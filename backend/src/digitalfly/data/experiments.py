"""Experiments the app starts as background jobs: open-loop runs, traces over time and scans, shuffled-wiring
comparisons, fits of a
brain's free settings (digitalfly.fit) and imports of committed connectome recipes (POST /api/experiments/...,
POST /api/connectome/import).

Each request is checked in full before it is queued (the circuit exists, every cell type is in it, values are in
range), so a refusal is a sentence a person can act on instead of a failed job. A job runs the same command line a
person would (scripts/toolkit.py or scripts/import_connectome.py) in its own process, one job of each kind at a time.
Toolkit jobs write their report under runs/toolkit/app/ with a stem the server chooses, and the job's `target` is the
report's id (digitalfly.data.reports), known as soon as the job is queued. Nothing a request names reaches a file
outside the circuit folders and that report folder: no paths, no score files, no uploads.

Labels: drive and manipulations are engineered, suggested parameters are engineered starting values, null wirings are
engineered rewirings of data-derived neurons, and results describe the simulation, not the animal.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Annotated, Any, Literal
import uuid
from pydantic import Field, ValidationError, create_model, model_validator
from pydantic.fields import FieldInfo
from digitalfly.api.models import (CellTypeIntervention, CellTypeName, CircuitName, ConnectomeParameters, Interventions,
                                   StrictModel)
from digitalfly.data import jobs as background
from digitalfly.probes import Probe, Uncertainty

ROOT = background.ROOT
MAX_WORKERS = 4  # as the MCP server's run_toolkit
MAX_DRAWS = 1000  # per family
MAX_WIRINGS = 20_000  # draws × families × modes in one comparison
MAX_SCAN_TYPES = 2000
APP_FOLDER = ("runs", "toolkit", "app")
Side = Literal["both", "left", "right"]


class Refused(ValueError):
    """A request that cannot run as it is (422): the message says what to change."""


class Conflict(RuntimeError):
    """A request that cannot run now (409): something else is using what it needs."""


def _settings_model():
    """ConnectomeParameters with every field optional and no circuit: only the fields a request sends override the
    circuit's suggested parameters (when asked for) and the defaults."""
    fields = {}
    for name, field in ConnectomeParameters.model_fields.items():
        if name == "circuit":
            continue
        info = FieldInfo.merge_field_infos(field, default=None)
        info.default_factory = None
        fields[name] = (field.annotation | None, info)
    return create_model("ConnectomeSettings", __base__=StrictModel, __doc__=(
        "Connectome parameters to set, any ConnectomeParameters field except circuit. Only the fields sent are set; "
        "the rest come from the circuit's suggested parameters (with suggested) or the defaults."), **fields)


ConnectomeSettings = _settings_model()


class DriveItem(StrictModel):
    """Sensor-style input (engineered) to one cell type's neurons on one side or both, from 0 to 1."""
    cell_type: CellTypeName
    side: Side = "both"
    value: float = Field(ge=0, le=1)


class CircuitChoice(StrictModel):
    circuit: CircuitName
    suggested: bool = Field(default=False, description="Start from the circuit's suggested parameters (engineered "
                                                       "starting values from its recipe), then apply `parameters`")
    parameters: ConnectomeSettings | None = None  # type: ignore[valid-type]


class OpenLoopTiming(StrictModel):
    ms: int = Field(default=500, ge=1, le=10_000, description="Milliseconds of each run, from rest")
    average_ms: int = Field(default=100, ge=0, le=10_000, description="Mean activity over this final window")
    seed: int = Field(default=0, ge=0, le=2**31 - 1)

    @model_validator(mode="after")
    def window_fits(self):
        if self.average_ms > self.ms:
            raise ValueError("The averaging window (average_ms) cannot be longer than the run (ms).")
        return self


class OpenLoopRequest(CircuitChoice, OpenLoopTiming):
    """POST /api/experiments/open-loop: drive cell types, manipulate others and measure mean activity, with no body."""
    drive: list[DriveItem] = Field(default_factory=list, max_length=32)
    manipulations: list[CellTypeIntervention] = Field(default_factory=list, max_length=32)
    measure: list[CellTypeName] = Field(default_factory=list, max_length=64,
                                        description="Cell types to report; empty for every type")
    fitted: bool = Field(default=False, description="Run a fitted brain as fitted: its fitted gains (then `parameters`) "
                                                    "and its output multipliers in every run (digitalfly.fit)")


class OpenLoopGainsRequest(OpenLoopRequest):
    """POST /api/experiments/open-loop-gains: the same open-loop experiment at other global gains, everything else held,
    to see whether what it found depends on that engineered setting. Rate dynamics only, and not a brain run as fitted."""
    gains: list[Annotated[float, Field(gt=0, le=1)]] | None = Field(default=None, min_length=1, max_length=24,
                                                                    description="Global gains to run besides the "
        "experiment's own. None for nine, from a quarter of its own to four times it")


class TraceEvent(StrictModel):
    """One switch of a trace's timetable, from `at_ms` on (engineered): silence, scale or activate a cell type (with
    its value), release one (ending its manipulation), drive one at a value or stop driving it."""
    at_ms: int = Field(ge=0, le=9_999, description="The switch applies from the step that starts at this time")
    action: Literal["silence", "scale", "activate", "release", "drive", "stop-drive"]
    cell_type: CellTypeName
    side: Side = "both"
    value: float | None = Field(default=None, ge=0, le=500, description="scale: factor 0-2; activate: clamped rate up "
                                                                       "to 1 (rate) or Hz (spiking); drive: 0-1")

    @model_validator(mode="after")
    def value_fits_action(self):
        if (self.value is None) == (self.action in ("scale", "activate", "drive")):
            raise ValueError("Scale, activate and drive need a value. Silence, release and stop-drive take none.")
        if self.action == "drive" and self.value > 1:
            raise ValueError("A drive value is a sensor-style input from 0 to 1.")
        if self.action in ("scale", "activate"):
            CellTypeIntervention(name=self.cell_type, side=self.side, mode=self.action, value=self.value)
        return self


class OpenLoopTraceRequest(OpenLoopRequest):
    """POST /api/experiments/open-loop-trace: open loop over time. Each measured part's mean activity through the run,
    with and without the manipulations, and switches at chosen times."""
    probe: Probe | None = None
    uncertainty: Uncertainty | None = None
    events: list[TraceEvent] = Field(default_factory=list, max_length=64)
    record_every_ms: int | None = Field(default=None, ge=1, le=10_000, description="Record every this many ms; none "
                                                                                   "for about 250 samples a run")


class OpenLoopScanRequest(CircuitChoice, OpenLoopTiming):
    """POST /api/experiments/open-loop-scan: manipulate each cell type in turn and rank them by the change in the
    target types' pooled mean activity."""
    target: list[CellTypeName] = Field(min_length=1, max_length=32)
    drive: list[DriveItem] = Field(default_factory=list, max_length=32)
    mode: Literal["silence", "scale", "activate"] = "silence"
    value: float | None = Field(default=None, ge=0, le=500, description="Scale factor (0-2) or activation; none to "
                                                                       "silence")
    side: Side = "both"
    types: list[CellTypeName] = Field(default_factory=list, max_length=MAX_SCAN_TYPES,
                                      description="Only scan these cell types; empty for every type but the targets")
    workers: int = Field(default=1, ge=1, le=MAX_WORKERS)
    fitted: bool = Field(default=False, description="Run a fitted brain as fitted (its fitted gains and output "
                                                    "multipliers), as in open-loop")

    @model_validator(mode="after")
    def value_fits_mode(self):
        if (self.value is None) != (self.mode == "silence"):
            raise ValueError("Scaling and activation need a value; silencing takes none.")
        if self.mode != "silence":
            CellTypeIntervention(name="probe", side=self.side, mode=self.mode, value=self.value)
        return self


class OpenLoopScore(OpenLoopTiming):
    """The declarative score of a shuffled-wiring comparison (no code): drive, optional manipulations, and the mean
    activity of the measured types as the scores (and their change, with manipulations)."""
    drive: list[DriveItem] = Field(default_factory=list, max_length=32)
    manipulations: list[CellTypeIntervention] = Field(default_factory=list, max_length=32)
    measure: list[CellTypeName] = Field(min_length=1, max_length=32)
    seed: int = Field(default=0, ge=0, le=2**31 - 1, description="The score seed (spiking dynamics)")


NULL_FAMILIES = Literal["weights", "weights-sign", "degree", "degree-sign", "strength", "strength-sign", "side",
                        "side-sign", "super-class", "super-class-sign", "cell-type", "cell-type-sign", "boundary",
                        "boundary-sign", "erdos-renyi", "erdos-renyi-sign", "strength-sa", "geometry"]


class NullsRequest(CircuitChoice):
    """POST /api/experiments/nulls: score the measured circuit against null (rewired) versions of its wiring."""
    families: list[NULL_FAMILIES] = Field(default_factory=lambda: ["weights", "degree", "strength", "side", "super-class",
                                                                   "cell-type", "boundary", "erdos-renyi"],
                                          min_length=1, max_length=18)
    draws: int = Field(default=100, ge=1, le=MAX_DRAWS)
    seed: int = Field(default=0, ge=0, le=2**31 - 1, description="Seed of the first draw; draw k uses seed + k")
    modes: list[Literal["fixed", "retuned"]] = Field(default_factory=lambda: ["fixed"], min_length=1, max_length=2)
    multi_edges: Literal["repair", "keep"] = "repair"
    builtin: bool | None = Field(default=None, description="The built-in turn scores: true, false, or none for "
                                                           "automatic (on for a circuit with a body, off without one)")
    open_loop: OpenLoopScore | None = None
    workers: int = Field(default=1, ge=1, le=MAX_WORKERS)

    @model_validator(mode="after")
    def bounded(self):
        if len(set(self.families)) != len(self.families) or len(set(self.modes)) != len(self.modes):
            raise ValueError("List each family and each mode once.")
        if self.draws * len(self.families) * len(self.modes) > MAX_WIRINGS:
            raise ValueError(f"At most {MAX_WIRINGS:,} wirings in one comparison (draws × families × modes).")
        return self


class ImportRequest(StrictModel):
    """POST /api/connectome/import: import a committed recipe of data/connectomes/recipes/ by name."""
    recipe: CircuitName
    fetch: bool = Field(default=False, description="Download the recipe's sources first when they are not verified "
                                                   "on this computer (each checked by size and SHA-256)")


class JobInfo(StrictModel):
    """A background job, as GET /api/jobs lists it."""
    id: str
    kind: Literal["build", "replay", "scorecard", "open-loop", "open-loop-scan", "nulls", "import", "fit",
                  "open-loop-trace", "open-loop-gains"]
    status: Literal["queued", "running", "done", "failed", "cancelled"]
    label: str
    target: str | None
    created: str
    started: str | None
    finished: str | None
    progress: float | None
    log_tail: list[str]
    result: Any
    error: str | None


class JobAccepted(StrictModel):
    """The queued job. For toolkit jobs, `report` is the id its report will have (GET /api/reports/{id})."""
    job: JobInfo
    report: str | None


# --------------------------------------------------------------------------------------------------------- checks

def _message(exc: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, e['loc']))}: " * bool(e["loc"]) + e["msg"].removeprefix("Value error, ")
                     for e in exc.errors())


def circuit_data(name: str):
    from digitalfly.neural.connectome import load_circuit
    try:
        return load_circuit(name)
    except FileNotFoundError as exc:
        raise Refused(f"There is no circuit named {name}. Choose one from the circuit list, or import or build it "
                      "first.") from exc
    except (OSError, ValueError) as exc:
        raise Refused(f"The {name} circuit cannot be read: {exc}") from exc


def resolve_parameters(request: CircuitChoice) -> tuple[ConnectomeParameters, object, dict]:
    """(parameters, circuit data, the settings the request chose) as the command line will build them: the circuit's
    suggested parameters when asked for (or a fitted brain's fitted ones, with fitted), then the request's settings."""
    data = circuit_data(request.circuit)
    chosen = request.parameters.model_dump(mode="json", exclude_unset=True) if request.parameters is not None else {}
    suggested = {}
    if getattr(request, "fitted", False):
        fit = data.provenance.get("fit")
        if not isinstance(fit, dict):
            raise Refused(f"The {request.circuit} circuit is not a fitted brain, so it cannot run as fitted. Turn "
                          "fitted off.")
        suggested = dict(fit.get("parameters") or {})
    elif request.suggested:
        fit = data.provenance.get("fit")
        if isinstance(fit, dict) and fit.get("standing"):  # never a silent half-fitted brain
            raise Refused(f"The {request.circuit} brain is fitted and has fitted output multipliers, which the "
                          "suggested parameters do not carry, so a run from them would be only half fitted. Run it as "
                          "fitted (fitted), or turn suggested off and set the parameters yourself to run it with its "
                          "fitted signs only.")
        suggested = data.defaults.get("suggested_parameters") or {}
        if not suggested:
            raise Refused(f"The {request.circuit} circuit suggests no starting parameters. Turn suggested off and set "
                          "the parameters yourself.")
    try:
        parameters = ConnectomeParameters.model_validate({**suggested, **chosen, "circuit": request.circuit})
    except ValidationError as exc:
        raise Refused(f"Invalid parameters: {_message(exc)}") from exc
    if parameters.backend == "torch":
        from digitalfly.neural.gpu import device
        try:
            device()
        except ValueError as exc:
            raise Refused(str(exc)) from exc
    _check_populations(parameters, data)
    from digitalfly.neural.connectome import check_weights
    try:  # relative weights (format 4): rate dynamics only, and no synapse threshold but 1
        check_weights(data, parameters.dynamics, parameters.synapse_threshold)
    except ValueError as exc:
        raise Refused(f"{exc}" + (" The circuit's suggested parameters (suggested) set both."
                                  if data.defaults.get("suggested_parameters") and not request.suggested else "")) from exc
    return parameters, data, chosen


def _check_populations(p: ConnectomeParameters, data):
    try:
        for name in [*(p.input_types or []), *p.speed_types, *(p.readout_types or [])]:
            data.members(name)
    except ValueError as exc:
        raise Refused(str(exc)) from exc
    for name in p.readout_types or []:
        if not (len(data.members(name, "left")) and len(data.members(name, "right"))):
            raise Refused(f"{name} needs neurons on both sides to be a readout.")
    readout = p.readout_types if p.readout_types is not None else data.defaults["readout_types"]
    unweighted = sorted(set(p.readout_weights or {}) - set(readout))
    if unweighted:
        raise Refused(f"Readout weights name cell types that are not read out: {', '.join(unweighted)}.")


def _check_spreads(p: ConnectomeParameters, data):
    """The open-loop model's own refusal (toolkit._open_model), before anything is queued."""
    from digitalfly.neural.connectome import SIGN_BASES, kept, transmitter_signs
    signs = transmitter_signs(data, p.other_transmitters)
    if not (kept(data, p.synapse_threshold) & (signs[data.pre] != 0)).any():
        basis = SIGN_BASES[data.sign_rule["basis"]] if data.sign_rule else "the fly transmitter rule"
        raise Refused(f"Every connection of the {data.key} circuit is excluded by its sign rule ({basis}) or the "
                      "synapse threshold, so nothing would spread. Set other_transmitters to excitatory to count the "
                      "unsigned connections as excitatory (an assumption), use the suggested parameters, or lower "
                      "synapse_threshold.")


def _check_types(data, names, what: str):
    unknown = [n for n in dict.fromkeys(names) if n not in data.type_members]
    if unknown:
        raise Refused(f"Not a cell type in the {data.key} circuit ({what}): {', '.join(unknown)}.")
    if len(set(names)) != len(names):
        raise Refused(f"List each cell type once ({what}).")


def _check_plain(names, what: str):
    """Names the command line reads back as TYPE@side=VALUE: no surrounding spaces, which it would strip."""
    for name in names:
        if name != name.strip():
            raise Refused(f"{name!r} ({what}) starts or ends with a space, which no cell type name may.")


def _check_drive(data, drive: list[DriveItem]):
    _check_plain([d.cell_type for d in drive], "drive")
    _check_types(data, list(dict.fromkeys(d.cell_type for d in drive)), "drive")
    for k, item in enumerate(drive):  # each side of a type once: left and right may differ, "both" covers both
        if any(o.cell_type == item.cell_type and (o.side == item.side or "both" in (o.side, item.side))
               for o in drive[:k]):
            raise Refused(f"Drive each side of a cell type once: {item.cell_type} ({item.side}) is driven twice "
                          "(“both” covers left and right).")
    for item in drive:
        if not len(data.members(item.cell_type, None if item.side == "both" else item.side)):
            raise Refused(f"{item.cell_type} has no {item.side} neurons in the {data.key} circuit (drive).")


def _check_manipulations(p: ConnectomeParameters, data, manipulations: list[CellTypeIntervention]):
    _check_plain([m.name for m in manipulations], "manipulations")
    from digitalfly.api.models import check_interventions
    try:
        check_interventions(Interventions(cell_types=manipulations), data, p.dynamics)
    except (ValueError, ValidationError) as exc:
        raise Refused(_message(exc) if isinstance(exc, ValidationError) else str(exc)) from exc


# ------------------------------------------------------------------------------------------------- command lines

def script_command(script: str, arguments: list[str]) -> list[str]:
    """The job's argument list (never a shell). Tests replace this to run the script with patched folders."""
    return [sys.executable, str(ROOT / "scripts" / script), *arguments]


def _number(value) -> str:
    return repr(float(value))  # the shortest text that reads back as the same float


def _sided(name: str, side: str) -> str:
    """TYPE@side, which the command line splits at its last @, so names that contain @ survive."""
    return f"{name}@{side}"


def _parameter_arguments(request: CircuitChoice, chosen: dict) -> list[str]:
    # One --set per chosen field, as JSON (the command line reads values as JSON first), and "--x=v" throughout, so a
    # value can never be read as an option.
    arguments = [f"--set=circuit={request.circuit}"]
    arguments += [f"--set={key}={json.dumps(value)}" for key, value in chosen.items()]
    if getattr(request, "fitted", False):
        return arguments + ["--fitted"]
    return arguments + (["--suggested"] if request.suggested else [])


def _drive_arguments(drive: list[DriveItem], flag: str = "--drive") -> list[str]:
    return [f"{flag}={_sided(d.cell_type, d.side)}={_number(d.value)}" for d in drive]


def _manipulation_arguments(manipulations: list[CellTypeIntervention], prefix: str = "--") -> list[str]:
    out = []
    for m in manipulations:
        if m.mode == "silence":
            out.append(f"{prefix}silence={_sided(m.name, m.side)}")
        else:
            out.append(f"{prefix}{m.mode}={_sided(m.name, m.side)}={_number(m.value)}")
    return out


def _timing(request: OpenLoopTiming, prefix: str = "--", seed: bool = True) -> list[str]:
    return [f"{prefix}ms={request.ms}", f"{prefix}average-ms={request.average_ms}"] + \
        ([f"--seed={request.seed}"] if seed else [])


def report_stem(root: Path, command: str) -> tuple[Path, str]:
    """(stem, report id) of a new app report: runs/toolkit/app/<UTC time>-<6 hex>-<command>."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    name = f"{stamp}-{uuid.uuid4().hex[:6]}-{command}"
    return root.joinpath(*APP_FOLDER, name), f"app:{name}"


def report_finish(stem: Path, report_id: str):
    """A toolkit job is done when its report was saved, even when some rows failed (the command then exits with an
    error and says how many); otherwise it failed, and its last output line says why."""
    def finish(job, code):
        if Path(f"{stem}.json").is_file():
            result = {"report": report_id, "complete": code == 0}
            if code:
                result["message"] = background._last_output(job, code)
            return "done", result, None
        return "failed", None, background._last_output(job, code)
    return finish


def _in_use(jobs: background.JobManager, circuit: str) -> bool:
    return any(getattr(job, "circuit", None) == circuit
               for kind in ("open-loop", "open-loop-gains", "open-loop-scan", "open-loop-trace", "nulls", "fit")
               for job in jobs.active(kind))


def _refuse_importing(jobs: background.JobManager, circuit: str):
    if any(job.target == circuit for job in jobs.active("import")):
        raise Conflict(f"The {circuit} circuit is being imported. Wait for the import to finish, then start the "
                       "experiment.")


def _submit(jobs, root: Path, kind: str, label: str, arguments: list[str], circuit: str):
    stem, report_id = report_stem(root, kind)
    command = script_command("toolkit.py", [kind, *arguments, f"--out={stem}"])
    try:
        job = jobs.submit(kind, label, command, target=report_id, finish=report_finish(stem, report_id))
    except ValueError as exc:  # the queue of this kind is full
        raise Conflict(str(exc)) from exc
    job.circuit = circuit  # an import of this circuit waits until the job is over
    return job, report_id


# ----------------------------------------------------------------------------------------------------- submitting

def _open_loop_arguments(jobs, request: OpenLoopRequest) -> tuple[ConnectomeParameters, list[str]]:
    p, data, chosen = resolve_parameters(request)
    _check_drive(data, request.drive)
    _check_manipulations(p, data, request.manipulations)
    _check_types(data, request.measure, "measure")
    _check_spreads(p, data)
    _refuse_importing(jobs, request.circuit)
    arguments = _parameter_arguments(request, chosen) + _drive_arguments(request.drive) \
        + _manipulation_arguments(request.manipulations) + [f"--measure={m}" for m in request.measure] \
        + _timing(request) + ["--top=40"]
    return p, arguments


def submit_open_loop(jobs, root: Path, request: OpenLoopRequest):
    _, arguments = _open_loop_arguments(jobs, request)
    return _submit(jobs, root, "open-loop", f"Open loop: {request.circuit}", arguments, request.circuit)


def submit_open_loop_gains(jobs, root: Path, request: OpenLoopGainsRequest):
    from digitalfly import toolkit
    if request.fitted:
        raise Refused("A fitted brain's gain was chosen by its fit, so other gains are not that brain. Turn fitted off "
                      "to try them with its fitted signs only.")
    p, arguments = _open_loop_arguments(jobs, request)
    try:
        values = toolkit.gain_values(p, request.gains)
    except ValueError as exc:
        raise Refused(str(exc)) from exc
    arguments += [f"--gains={','.join(_number(g) for g in values)}", "--progress"]
    return _submit(jobs, root, "open-loop-gains", f"Open loop at {len(values)} gains: {request.circuit}", arguments,
                   request.circuit)


def _event_argument(e: TraceEvent) -> str:
    """--at=TIME:ACTION TYPE@side[=VALUE], which the command line splits at the first colon and space and the last @
    and =, so names with spaces, @ or = survive."""
    value = f"={_number(e.value)}" if e.value is not None else ""
    return f"--at={e.at_ms}:{e.action} {_sided(e.cell_type, e.side)}{value}"


def validate_trace(request: OpenLoopTraceRequest):
    from digitalfly import toolkit
    p, data, chosen = resolve_parameters(request)
    _check_drive(data, request.drive)
    _check_manipulations(p, data, request.manipulations)
    _check_types(data, request.measure, "measure")
    _check_plain([e.cell_type for e in request.events], "events")
    _check_spreads(p, data)
    try:  # the timetable and the size cap, as the command will check them
        if len(set(request.measure)) != len(request.measure):
            raise ValueError("Measure each part once.")
        if request.uncertainty:
            request.uncertainty.check(p, data, request.probe is not None)
        if request.probe:
            request.probe.check(p, data, bool(request.events or request.manipulations or request.fitted))
        plan = toolkit.trace_plan(request.ms, len(request.measure) or len(data.type_names), request.record_every_ms)
        toolkit.open_loop_timetable(p, data, Interventions(cell_types=request.manipulations),
                                    [(d.cell_type, d.side, d.value) for d in request.drive],
                                    [e.model_dump() for e in request.events], request.ms)
    except ValueError as exc:
        raise Refused(str(exc)) from exc
    return p, data, chosen, plan


def submit_open_loop_trace(jobs, root: Path, request: OpenLoopTraceRequest):
    _, _, chosen, _ = validate_trace(request)
    _refuse_importing(jobs, request.circuit)
    arguments = _parameter_arguments(request, chosen) + _drive_arguments(request.drive) \
        + _manipulation_arguments(request.manipulations) + [f"--measure={m}" for m in request.measure] \
        + [_event_argument(e) for e in request.events] + _timing(request) + ["--top=40", "--progress"] \
        + ([f"--record-every={request.record_every_ms}"] if request.record_every_ms is not None else [])
    if request.probe:
        arguments.append("--probe=" + request.probe.model_dump_json())
    if request.uncertainty:
        arguments.append("--uncertainty=" + request.uncertainty.model_dump_json())
    switches = len(request.events)
    label = f"Open loop over time: {request.circuit}" + (
        f" ({switches} {'switch' if switches == 1 else 'switches'})" if switches else "")
    return _submit(jobs, root, "open-loop-trace", label, arguments, request.circuit)


def submit_open_loop_scan(jobs, root: Path, request: OpenLoopScanRequest):
    p, data, chosen = resolve_parameters(request)
    _check_drive(data, request.drive)
    _check_types(data, request.target, "target")
    _check_types(data, request.types, "types")
    if request.mode == "activate":
        try:
            Interventions(cell_types=[CellTypeIntervention(name="probe", mode="activate", value=request.value)]) \
                .for_dynamics(p.dynamics)
        except ValueError as exc:
            raise Refused(str(exc)) from exc
    scanned = [n for n in (request.types or data.type_names) if n not in request.target]
    if request.side != "both":
        scanned = [n for n in scanned if len(data.members(n, request.side))]
    if not scanned:
        raise Refused("Nothing is left to scan: every chosen cell type is a target or has no neurons on that side.")
    _check_spreads(p, data)
    _refuse_importing(jobs, request.circuit)
    arguments = _parameter_arguments(request, chosen) + _drive_arguments(request.drive) \
        + [f"--target={t}" for t in request.target] + [f"--type={t}" for t in request.types] \
        + [f"--mode={request.mode}", f"--side={request.side}", f"--workers={request.workers}", "--progress", "--top=40"] \
        + ([f"--value={_number(request.value)}"] if request.value is not None else []) + _timing(request)
    return _submit(jobs, root, "open-loop-scan", f"Open-loop scan: {request.circuit} ({len(scanned)} cell types)",
                   arguments, request.circuit)


def submit_nulls(jobs, root: Path, request: NullsRequest):
    from digitalfly import nulls
    p, data, chosen = resolve_parameters(request)
    body = getattr(data, "body", "fly") == "fly"
    builtin = request.builtin if request.builtin is not None else (body or request.open_loop is None)
    if not body and builtin:
        raise Refused(f"The {data.key} circuit has no body, so it has no turn command for the built-in scores. Give "
                      "an open-loop score (open_loop: drive and measured cell types) and leave builtin unset or false.")
    if not body and "retuned" in request.modes:
        raise Refused(f"Re-tuning matches the readout's operating point, and the {data.key} circuit has no body or "
                      "readout. Use fixed mode.")
    if "retuned" in request.modes and p.dynamics != "rate":
        raise Refused("Re-tuning sets the global gain of rate dynamics. Use fixed mode with spiking dynamics.")
    if "retuned" in request.modes and not p.global_gain > 0:
        raise Refused("Re-tuning starts from the global gain, so it needs a global gain above 0.")
    if builtin:
        try:
            p.check_against_circuit(data)
        except ValueError as exc:
            raise Refused(f"The built-in turn scores cannot run: {exc}") from exc
    score = request.open_loop
    if score is not None:
        _check_drive(data, score.drive)
        _check_manipulations(p, data, score.manipulations)
        _check_plain(score.measure, "open_loop.measure")
        _check_types(data, score.measure, "open_loop.measure")
        _check_spreads(p, data)
    for family in request.families:
        try:  # strength-sa needs relative weights, geometry node positions; undirected circuits have no keep policy
            nulls.check_family(data, family, request.multi_edges)
        except ValueError as exc:
            raise Refused(str(exc)) from exc
        if family.startswith("boundary"):
            left, right, readouts = nulls.populations(data, p)
            if not len(left) and not len(right) and not readouts:
                raise Refused(f"The boundary null needs an input or a readout population, and the {data.key} circuit "
                              "has neither. Name input cell types (input_types) or leave boundary out.")
    _refuse_importing(jobs, request.circuit)
    arguments = _parameter_arguments(request, chosen) + [
        f"--families={','.join(request.families)}", f"--draws={request.draws}", f"--seed={request.seed}",
        f"--modes={','.join(request.modes)}", f"--multi-edges={request.multi_edges}", f"--workers={request.workers}",
        "--progress"]
    if not builtin:
        arguments.append("--no-builtin")
    if score is not None:
        arguments += [f"--open-measure={m}" for m in score.measure] + _drive_arguments(score.drive, "--open-drive") \
            + _manipulation_arguments(score.manipulations, "--open-") + _timing(score, "--open-", seed=False) \
            + [f"--score-seed={score.seed}"]
    label = (f"Shuffled wiring: {request.circuit} ({', '.join(request.families)}; {request.draws} draws"
             + (", re-tuned too" if "retuned" in request.modes else "") + ")")
    return _submit(jobs, root, "nulls", label, arguments, request.circuit)


def submit_fit(jobs, root: Path, request):
    """A fit (digitalfly.fit.FitRequest), checked in full and planned before it is queued: every refusal is a
    sentence, and a fit that could run for longer than its limit is refused before it starts."""
    from digitalfly import fit
    plan = fit.plan(request)  # FitRefused, a Refused, says what to change
    _refuse_importing(jobs, request.circuit)
    arguments = [f"--request={request.model_dump_json(exclude_unset=True)}", "--progress"]
    wiring = request.wiring
    label = (f"Fit: {request.circuit} ({len(request.free)} settings, {len(request.targets)} targets"
             + (f"; wiring test {', '.join(wiring.families)} × {wiring.draws}" if wiring else "") + ")")
    job, report = _submit(jobs, root, "fit", label, arguments, request.circuit)
    job.planned = plan["runs_planned"]
    return job, report


def recipe_names() -> list[str]:
    from digitalfly.data import importer
    folder = importer.RECIPES
    if not folder.is_dir() or folder.is_symlink():
        return []
    return sorted(p.stem for p in folder.glob("*.json") if p.is_file() and not p.is_symlink()
                  and importer.NAME.fullmatch(p.stem))


def submit_import(jobs, request: ImportRequest, in_use: set[str] = frozenset(), building: str | None = None,
                  live: set[str] = frozenset()):
    from digitalfly.data import importer
    names = recipe_names()
    if request.recipe not in names:
        raise Refused(f"There is no committed recipe named {request.recipe}. The recipes are "
                      f"{', '.join(names) or 'none'}.")
    try:
        recipe = importer.check_recipe(importer.load_recipe(request.recipe))
    except (importer.RecipeError, OSError, ValueError) as exc:
        raise Refused(f"The {request.recipe} recipe is invalid: {exc}") from exc
    name = recipe["name"]
    try:
        importer.check_target(name, importer.OUT_DIR)
    except importer.RecipeError as exc:
        raise Conflict(str(exc)) from exc
    if name in live:
        raise Conflict(f"A live run on the Live brain page uses the {name} brain, so it cannot be imported over now. "
                       "End that run there first (Start again with another brain, or close its page and wait two "
                       "minutes).")
    if name in in_use:
        raise Conflict(f"The running experiment uses the {name} circuit, so it cannot be replaced now. Reset onto "
                       "another circuit or model first.")
    if building == name:
        raise Conflict(f"The {name} circuit is being built. Wait for the build to finish.")
    if _in_use(jobs, name):
        raise Conflict(f"An experiment on the {name} circuit is waiting or running. Let it finish, or cancel it, "
                       "before importing that circuit again.")
    if request.fetch and not recipe.get("sources"):
        raise Refused(f"The {request.recipe} recipe lists no downloads, so there is nothing to fetch. Its tables must "
                      "already be on this computer; import it with fetch off.")
    if not request.fetch:
        missing = [s["file"] for s in source_status(recipe) if not s["verified"]]
        if missing:
            raise Refused(f"The {request.recipe} recipe's sources are not downloaded and verified on this computer "
                          f"({', '.join(missing)}). Import it with fetch on to download them first.")
    command = script_command("import_connectome.py", ["build", request.recipe, "--json"]
                             + (["--fetch"] if request.fetch else []))
    try:
        return jobs.submit("import", f"Import {request.recipe}" + (" (download first)" if request.fetch else ""),
                           command, target=name, duplicate=f"The {request.recipe} recipe is already being imported.")
    except ValueError as exc:
        raise Conflict(str(exc)) from exc


def source_status(recipe: dict) -> list[dict]:
    """Every file a recipe reads: its download record when it has one, whether it is on this computer, and whether
    it matches the record's size and SHA-256 (a file without a record is verified once present)."""
    from digitalfly.data import importer
    records = importer.downloads()
    out, seen = [], set()
    for name in recipe.get("sources") or []:
        record = records.get(name)
        if record is None:
            out.append({"source": name, "file": name, "present": False, "verified": False,
                        "problem": "no download record of this name"})
            continue
        folder = importer.CACHE / record.get("folder", "")
        for item in record.get("members") or [record]:
            file = item.get("save_as", name)
            path = folder / file
            seen.add(path)
            out.append({"source": name, "file": f"{record.get('folder', '')}/{file}".lstrip("/"),
                        "bytes": item.get("bytes"), **_verified(path, item)})
    for spec in (recipe.get("neurons") or {}, recipe.get("edges") or {}):
        file = spec.get("file")
        if not isinstance(file, str) or Path(file).is_absolute():
            continue
        path = importer.table_path(recipe, file)
        if path not in seen:
            seen.add(path)
            out.append({"source": None, "file": file, "present": path.is_file(), "verified": path.is_file()})
    return out


def _verified(path: Path, record: dict) -> dict:
    if not path.is_file():
        return {"present": False, "verified": False}
    try:
        stat = path.stat()
        problems = _verify(str(path), stat.st_mtime_ns, stat.st_size, record.get("bytes"), record.get("sha256"))
    except OSError as exc:
        return {"present": True, "verified": False, "problem": exc.strerror or str(exc)}
    return {"present": True, "verified": not problems, **({"problem": "; ".join(problems)} if problems else {})}


_verify_cache: dict = {}


def _verify(path: str, mtime_ns: int, size: int, expected_bytes, sha256) -> list[str]:
    key = (path, mtime_ns, size, expected_bytes, sha256)
    if key not in _verify_cache:
        from digitalfly.data import importer
        if len(_verify_cache) > 64:
            _verify_cache.clear()
        _verify_cache[key] = importer.verify_file(Path(path), {"bytes": expected_bytes, "sha256": sha256}) \
            if (expected_bytes is not None or sha256) else []
    return _verify_cache[key]


__all__ = ["OpenLoopRequest", "OpenLoopGainsRequest", "submit_open_loop_gains", "OpenLoopTraceRequest", "OpenLoopScanRequest", "NullsRequest", "ImportRequest",
           "submit_open_loop", "submit_open_loop_trace", "submit_open_loop_scan", "submit_nulls", "submit_fit", "submit_import", "source_status", "Refused",
           "Conflict"]
