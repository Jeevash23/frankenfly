"""Research toolkit: closed-loop trials, parameter sweeps and open-loop circuit analyses.

Use it from Python or through scripts/toolkit.py:

    from digitalfly import toolkit
    config = toolkit.configure(engine="toy", neural_model="connectome", stimulus=toolkit.target(45, 12))
    toolkit.run_trial(config, duration_s=10)
    toolkit.run_trials(toolkit.grid(config, **{"seed": [1, 2, 3], "connectome_parameters.dynamics": ["rate", "spiking"]}),
                       workers=4)
    toolkit.ablation_scan(toolkit.ConnectomeParameters(), left=.5, right=.5)
    toolkit.open_loop(toolkit.ConnectomeParameters(circuit="larva-winding2023", other_transmitters="excitatory"),
                      drive=[("sensory / olfactory", "both", .5)], measure=["MBON"])

Every run is built from a validated RunConfig, so a result is reproduced by its configuration and
seed. The model's labels still apply: wiring data-derived, signs assumed, dynamics and the sensor
and motor mappings engineered. Results describe this simulation, not flies.

A trial that raises becomes a row with an `error` text instead of ending the sweep, and the trials a dying worker
process takes down run again on their own; `TrialLog` saves rows as they finish and finds the ones a resumed sweep
can skip. Trials keep no per-sample recording, so they have no length limit. `summarize`
adds 95% intervals: Wilson score intervals for fractions, percentile bootstrap intervals for means
(2,000 resamples from a fixed seed, so a report repeats) and paired differences between conditions
over trials with the same seed and target.
"""
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from contextlib import contextmanager
import csv
import hashlib
import inspect
import itertools
import json
import math
import multiprocessing
import os
from pathlib import Path
import platform
from statistics import NormalDist
import subprocess
import sys
import numpy as np
from digitalfly.api.models import CellTypeIntervention, ConnectomeParameters, Interventions, RunConfig, SensorState, Stimulus
from digitalfly.neural.connectome import (CLASSIC_SIGNS, ConnectomeCircuit, SIGN_BASES, describe_signs, fit_state, kept,
                                         edit_summary, load_circuit, relative_weights, require_body, signs_label,
                                         structure_label,
                                         weights_label)
from digitalfly.simulation.engines import CONTROL_DT

ROOT = Path(__file__).resolve().parents[3]
REACH_MM = 2.0
TURN_DEG = 10.0  # a turn counts once the heading has changed this much from the start
THREAD_VARIABLES = ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS")
BOOTSTRAP = {"resamples": 2000, "seed": 0, "level": .95}
PACKAGES = ["flygym", "mujoco", "numpy", "scipy", "numba", "pydantic", "torch", "flyvis"]
ENDINGS = (".csv", ".json", ".jsonl")  # what an output stem may end with; other dots belong to the name


def wrap(angle: float) -> float:
    return math.atan2(math.sin(angle), math.cos(angle))


def target(bearing_deg: float, distance_mm: float, intensity: float = 1.0) -> Stimulus:
    """A target at a bearing from the fly's starting heading (positive = left) and a distance."""
    angle = math.radians(bearing_deg)
    return Stimulus(x=round(distance_mm * math.cos(angle), 6), y=round(distance_mm * math.sin(angle), 6),
                    intensity=intensity)


def configure(base: RunConfig | dict | None = None, **settings) -> RunConfig:
    """A validated RunConfig: `base` plus settings, where dotted names reach nested fields,
    for example configure(engine="toy", **{"connectome_parameters.dynamics": "spiking"})."""
    data = base.model_dump() if isinstance(base, RunConfig) else dict(base or {})
    for key, value in settings.items():
        set_setting(data, key, value.model_dump() if hasattr(value, "model_dump") else value)
    return RunConfig.model_validate(data)


def set_setting(data: dict, key: str, value):
    """Set a dotted name in nested settings; a group that is unset (None, such as readout_weights) starts empty."""
    *parents, last = key.split(".")
    for part in parents:
        if data.get(part) is None:
            data[part] = {}
        data = data[part]
        if not isinstance(data, dict):
            raise ValueError(f"Cannot set {key}: {part} is a single setting, not a group.")
    data[last] = value


def grid(base: RunConfig | dict | None = None, **axes) -> list[RunConfig]:
    """Every combination of the listed values, as configurations (dotted names as in `configure`)."""
    names = list(axes)
    return [configure(base, **dict(zip(names, values))) for values in itertools.product(*(axes[n] for n in names))]


def describe_config(config: RunConfig) -> dict:
    """The settings that usually differ between trials, flattened for tables."""
    p = config.connectome_parameters
    row = {"engine": config.engine, "seed": config.seed, "neural_model": config.neural_model,
           "sensor_model": config.sensor_model, "target_x_mm": config.stimulus.x, "target_y_mm": config.stimulus.y,
           "target_bearing_deg": round(math.degrees(math.atan2(config.stimulus.y, config.stimulus.x)), 6),
           "target_distance_mm": round(math.hypot(config.stimulus.x, config.stimulus.y), 6),
           "target_intensity": config.stimulus.intensity}
    if config.neural_model == "connectome":
        row.update({"circuit": p.circuit, "circuit_sha256": circuit_sha256(p.circuit), "dynamics": p.dynamics,
                    "readout_types": "+".join(p.readout_types or load_circuit(p.circuit).defaults["readout_types"]),
                    "speed_types": "+".join(p.speed_types), "output_gain": p.output_gain, "global_gain": p.global_gain})
    i = config.initial_interventions
    row["silenced"] = "+".join([f"DNa02 {i.silence_dna02}"] * (i.silence_dna02 != "none") + i.silence_types
                               + [c.target if c.mode == "silence" else c.label(p.dynamics) for c in i.cell_types]
                               + [f"{i.silence} units"] * (i.silence != "none")) or "none"
    return row


def circuit_sha256(circuit: str) -> str:
    """SHA-256 of the circuit file the name loads now (read from its header and bytes, without building it)."""
    from digitalfly.neural.connectome import _info, circuit_path
    path = circuit_path(circuit)
    return _info(str(path), path.stat().st_mtime_ns)["sha256"]


def hashable(dumped: dict) -> dict:
    """A dumped RunConfig or ConnectomeParameters as hashes see it: settings added later are left out at their
    default, so trials and variants keep the hashes they had before (--resume still skips them)."""
    connectome = dumped.get("connectome_parameters", dumped)
    kept = {k: v for k, v in connectome.items()
            if not (k == "backend" and v == "cpu") and not (k == "motor_inhibition" and v == 0)}
    if len(kept) == len(connectome):
        return dumped
    return {**dumped, "connectome_parameters": kept} if "connectome_parameters" in dumped else kept


def config_hash(config: RunConfig | dict, **kwargs) -> str:
    """A short identity for one trial: its validated configuration, run_trial's settings (defaults filled in)
    and, for the connectome model, the circuit file's hash. `--resume` skips trials whose hash is saved."""
    config = config if isinstance(config, RunConfig) else RunConfig.model_validate(config)
    unknown = set(kwargs) - set(TRIAL_SETTINGS)
    if unknown:
        raise TypeError(f"run_trial has no setting {', '.join(sorted(unknown))}.")
    # duration_s=10 and duration_s=10.0 are the same trial.
    settings = {k: float(v) if isinstance(TRIAL_SETTINGS[k], float) else v for k, v in {**TRIAL_SETTINGS, **kwargs}.items()}
    circuit = circuit_sha256(config.connectome_parameters.circuit) if config.neural_model == "connectome" else None
    text = json.dumps({"config": hashable(config.model_dump(mode="json")), "settings": settings,
                       "circuit_sha256": circuit}, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _git(*args):
    try:
        done = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def code_version() -> dict:
    """digitalfly's version, the git commit and whether the tracked files had changes (None outside git)."""
    from digitalfly import __version__
    commit, status = _git("rev-parse", "HEAD"), _git("status", "--porcelain", "--untracked-files=no")
    return {"digitalfly": __version__, "git_commit": commit, "git_dirty": None if status is None else bool(status)}


def provenance(circuits=(), command: list[str] | None = None) -> dict:
    """What produced a report: the code's git commit (and whether the tree had changes), the command line,
    each circuit's name and SHA-256, and the versions of the packages that shape the numbers."""
    from importlib.metadata import PackageNotFoundError, version
    from digitalfly import __version__
    packages = {"digitalfly": __version__}
    for name in PACKAGES:
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            pass
    code = code_version()
    named = []
    for name in dict.fromkeys(circuits):
        try:
            entry = {"name": name, "sha256": circuit_sha256(name)}
            edit = load_circuit(name).edit  # an edited copy says so, with its parent and operations
            named.append({**entry, "edited": edit_summary(edit)} if edit else entry)
        except (OSError, ValueError) as exc:
            named.append({"name": name, "sha256": None, "error": str(exc)})
    return {"git_commit": code["git_commit"], "git_dirty": code["git_dirty"],
            "command": list(sys.argv if command is None else command), "circuits": named,
            "python": platform.python_version(), "platform": platform.platform(), "packages": packages}


def recorded_steps(duration_s: float) -> int:
    """Control steps in `duration_s` for an experiment that records every sample, checked against the recording
    limit before anything runs (the reset's sample counts too, so the longest run is 299.99 s)."""
    from digitalfly.simulation.experiment import RECORD_LIMIT
    steps = round(duration_s / CONTROL_DT)
    if steps > RECORD_LIMIT - 1:
        raise ValueError(f"{duration_s:g} simulated s does not fit the recording limit of {RECORD_LIMIT:,} samples: a "
                         f"recorded run lasts at most {(RECORD_LIMIT - 1) * CONTROL_DT:g} s.")
    return steps


def run_trial(config: RunConfig | dict, duration_s: float = 10.0, reach_mm: float = REACH_MM, turn_deg: float = TURN_DEG,
              trajectory_every: int = 0, experiment=None) -> dict:
    """One closed-loop trial from a reset: the configuration, behavior metrics (with `motor_clipped_fraction` for
    the connectome model) and, if asked, a trajectory sampled every `trajectory_every` control steps (10 ms each).
    Its own experiment keeps no per-sample recording (record=False), so a trial has no length limit; a recording
    `experiment` passed in is checked against its limit first. Recording never changes the results."""
    from digitalfly.simulation.experiment import Experiment
    config = config if isinstance(config, RunConfig) else RunConfig.model_validate(config)
    if experiment is not None and experiment.recording:
        recorded_steps(duration_s)
    exp = experiment or Experiment(config, render=False, record=False)
    try:
        if experiment is not None:
            exp.reset(config)
        if exp.status != "paused":
            raise RuntimeError(exp.error or "The experiment did not start.")
        goal = config.stimulus
        start = previous = exp.sample.pose.yaw
        net, reach_time, first_turn, yaw_rates, trajectory = 0., None, None, [], []
        for step in range(round(duration_s / CONTROL_DT)):
            exp.advance()
            pose = exp.sample.pose
            change = wrap(pose.yaw - previous)
            previous = pose.yaw
            net += change
            if exp.t <= 2 + 1e-9:
                yaw_rates.append(change / CONTROL_DT)
            if reach_time is None and math.hypot(goal.x - pose.x, goal.y - pose.y) <= reach_mm:
                reach_time = exp.t
            heading = wrap(pose.yaw - start)
            if first_turn is None and abs(math.degrees(heading)) >= turn_deg:
                first_turn = "left" if heading > 0 else "right"
            if trajectory_every and step % trajectory_every == 0:
                trajectory.append([round(exp.t, 4), round(pose.x, 4), round(pose.y, 4), round(pose.yaw, 5)])
        pose = exp.sample.pose
        bearing = describe_config(config)["target_bearing_deg"]
        lateral = abs(bearing) > 1e-6 and abs(abs(bearing) - 180) > 1e-6
        result = {**describe_config(config), "duration_s": duration_s, "reached": reach_time is not None,
                  "reach_time_s": reach_time, "first_turn": first_turn,
                  "first_turn_toward": (first_turn == "left") == (bearing > 0) if lateral and first_turn else None,
                  "final_distance_mm": math.hypot(goal.x - pose.x, goal.y - pose.y),
                  # Where the target sits relative to the final heading: about -90° while circling it clockwise.
                  "final_target_bearing_deg": math.degrees(wrap(math.atan2(goal.y - pose.y, goal.x - pose.x) - pose.yaw)),
                  "net_turn_deg": math.degrees(net),
                  "mean_yaw_rate_first_2s_deg_s": math.degrees(float(np.mean(yaw_rates))) if yaw_rates else 0.,
                  "mean_speed_mm_s": exp.metrics["mean_speed_mm_s"]}
        if exp.circuit.kind == "connectome":  # engineered diagnostic: control intervals with a clipped motor command
            result["motor_clipped_fraction"] = exp.circuit.motor_clipped_fraction
        if trajectory_every:
            result["trajectory"] = trajectory
        return result
    finally:
        if experiment is None:
            exp.close()


# run_trial's settings and their defaults, which a trial's config_hash includes.
TRIAL_SETTINGS = {name: p.default for name, p in inspect.signature(run_trial).parameters.items()
                  if name not in ("config", "experiment")}


def jumping_target_run(config: RunConfig | dict, duration_s: float = 60.0, every_s: float = 2.0, distance_mm: float = 10.0,
                       max_bearing_deg: float = 120.0, seed: int = 0, export_dir=None) -> dict:
    """A run whose target jumps to a new random bearing (±max_bearing_deg from the current heading) every
    `every_s` seconds, so turning varies in both directions; exported like an app run (for `compare`). The export
    needs the full recording, so `duration_s` must fit the recording limit (checked before the run starts)."""
    from digitalfly.simulation.experiment import Experiment
    config = config if isinstance(config, RunConfig) else RunConfig.model_validate(config)
    steps = recorded_steps(duration_s)
    rng = np.random.default_rng(seed)
    exp = Experiment(config, render=False)
    try:
        if exp.status != "paused":
            raise RuntimeError(exp.error or "The experiment did not start.")
        steps_per_jump = max(1, round(every_s / CONTROL_DT))
        for step in range(steps):
            if step % steps_per_jump == 0:
                pose = exp.sample.pose
                angle = pose.yaw + math.radians(rng.uniform(-max_bearing_deg, max_bearing_deg))
                x, y = pose.x + distance_mm * math.cos(angle), pose.y + distance_mm * math.sin(angle)
                exp.set_stimulus(Stimulus(x=round(min(40, max(-40, x)), 3), y=round(min(40, max(-40, y)), 3),
                                          intensity=config.stimulus.intensity))
            exp.advance()
        return exp.export(export_dir)
    finally:
        exp.close()


_experiments = {}


def _error_row(data: dict, kwargs: dict, error: str) -> dict:
    """The trial's settings, its whole configuration and the error. Describing it can fail for the same reason
    the trial did (a circuit that no longer loads), so that falls back to the raw configuration."""
    try:
        row = describe_config(RunConfig.model_validate(data))
    except Exception:
        stimulus = data.get("stimulus") or {}
        row = {"engine": data.get("engine"), "seed": data.get("seed"), "neural_model": data.get("neural_model"),
               "target_x_mm": stimulus.get("x"), "target_y_mm": stimulus.get("y")}
    try:
        row["config_hash"] = config_hash(data, **kwargs)
    except Exception:
        row["config_hash"] = None
    return {**row, "duration_s": kwargs.get("duration_s", 10.0), "error": error, "config": data}


def _run_in_worker(task):
    index, data, kwargs = task
    engine = data.get("engine")
    try:
        config = RunConfig.model_validate(data)
        exp = _experiments.get(engine)
        if exp is None:
            from digitalfly.simulation.experiment import Experiment
            exp = _experiments[engine] = Experiment(config, render=False, record=False)
        return index, {**run_trial(config, experiment=exp, **kwargs), "error": None,
                       "config_hash": config_hash(config, **kwargs)}
    except Exception as exc:
        broken = _experiments.pop(engine, None)  # the next trial starts from a fresh experiment
        if broken is not None:
            try:
                broken.close()
            except Exception:
                pass
        return index, _error_row(data, kwargs, f"{type(exc).__name__}: {exc}")


@contextmanager
def thread_limit(workers: int):
    """Cap OpenMP, MKL and OpenBLAS threads for worker processes started inside this block: the variables are
    set in this process before the workers spawn, so they inherit them before NumPy (or PyTorch) loads."""
    threads = str(max(1, (os.cpu_count() or 1) // max(workers, 1)))
    saved = {name: os.environ.get(name) for name in THREAD_VARIABLES}
    os.environ.update({name: threads for name in THREAD_VARIABLES})
    try:
        yield int(threads)
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _pool(workers: int) -> ProcessPoolExecutor:
    return ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn"))


def _log(message):
    print(message, file=sys.stderr, flush=True)


WORKER_DIED = ("BrokenProcessPool: its worker process died while running it, and again when it ran on its own "
               "(killed, or out of memory?)")


def _parallel(function, tasks, workers: int, finished, failed):
    """Run function(task) -> (index, result) for every task (index first) in `workers` spawned processes, calling
    finished(index, result) as each ends. A process holds one task at a time, so when one dies (killed, out of
    memory) and takes the pool down, the tasks that were running are known: each runs again on its own in a fresh
    process, the rest go on in a new pool, and only a task whose process dies again ends as failed(task, error
    text). A task whose process raises anything else ends as failed(task, error text) at once."""
    waiting, retry = deque(tasks), deque()
    while waiting or retry:
        alone = bool(retry)
        queue, size = (retry, 1) if alone else (waiting, workers)
        pool, running, broken = _pool(size), {}, False
        try:
            while running or (queue and not broken):
                while queue and not broken and len(running) < size:
                    task = queue.popleft()
                    try:
                        running[pool.submit(function, task)] = task
                    except BrokenProcessPool:
                        queue.appendleft(task)
                        broken = True
                done, _ = wait(running, return_when=FIRST_COMPLETED)
                for future in done:
                    task = running.pop(future)
                    try:
                        result = future.result()
                    except BrokenProcessPool:
                        broken = True
                        if not alone:
                            retry.append(task)
                            continue
                        result = task[0], failed(task, WORKER_DIED)
                    except Exception as exc:
                        result = task[0], failed(task, f"{type(exc).__name__}: {exc}")
                    finished(*result)
            if broken and not alone:
                _log("A worker process died (killed, or out of memory?); " + (
                    f"rerunning the {len(retry)} task{'s' * (len(retry) > 1)} it took down, one at a time." if retry
                    else "carrying on in a new pool."))
        finally:
            pool.shutdown(wait=True, cancel_futures=True)


def run_trials(configs: list[RunConfig | dict], workers: int = 1, on_result=None, **kwargs) -> list[dict]:
    """Many trials; the list follows the order of `configs`. With workers > 1 they run in separate processes;
    every trial starts from its own reset, so the results do not depend on the number of workers.

    A trial that raises gives a row with its settings, `config` and an `error` text (None on success) and
    the rest still run. A worker process that dies (killed, out of memory) costs no trials: the ones it took down
    run again, each on its own, and only a trial whose process dies again becomes an error row. `on_result(index,
    row)` is called as each trial finishes, in completion order, so callers can save results while a sweep runs.
    Every row carries `config_hash` (see `config_hash`)."""
    tasks = [(k, (c if isinstance(c, RunConfig) else RunConfig.model_validate(c)).model_dump(mode="json"), kwargs)
             for k, c in enumerate(configs)]
    rows = [None] * len(tasks)

    def finished(index, row):
        rows[index] = row
        if on_result is not None:
            on_result(index, row)
    if workers <= 1:
        try:
            for task in tasks:
                finished(*_run_in_worker(task))
        finally:
            for exp in _experiments.values():
                exp.close()
            _experiments.clear()
        return rows
    with thread_limit(workers):
        _parallel(_run_in_worker, tasks, workers, finished, lambda task, error: _error_row(task[1], kwargs, error))
    return rows


def write_csv(path, rows) -> list[str]:
    """Rows as CSV, leaving out list and dict values; returns the columns."""
    flat = [{k: v for k, v in r.items() if not isinstance(v, (list, dict))} for r in rows]
    fields = list(dict.fromkeys(k for r in flat for k in r))
    with Path(path).open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(flat)
    return fields


def with_ending(stem, ending: str) -> Path:
    """`stem` + `ending`, replacing only a .csv, .json or .jsonl ending: other dots belong to the name, so gain-1.5
    gives gain-1.5.json (Path.with_suffix would give gain-1.json)."""
    stem = Path(stem)
    stem = stem.with_suffix("") if stem.suffix in ENDINGS else stem
    return stem.with_name(stem.name + ending)


def _describe_code(code: dict | None) -> str:
    if not code:
        return "not recorded"
    return (f"digitalfly {code.get('digitalfly')}" + (f" at commit {code['git_commit'][:8]}" if code.get("git_commit") else "")
            + (" with uncommitted changes" if code.get("git_dirty") else ""))


class TrialLog:
    """Trial rows appended to <stem>.jsonl and <stem>.csv as they finish (pass `add` to run_trials' on_result), so
    a failing or interrupted sweep keeps every finished trial. The folder is made if needed; a .csv, .json or .jsonl
    ending of `stem` is dropped. With resume, rows already in the JSONL without an error are kept in `saved` by
    config hash, for the caller to skip; without it both files start empty. A line cut short by an interrupted write
    is skipped. Each JSONL line also records the code that computed it (`code`: digitalfly's version, the git commit
    and whether the tracked files had changes), and resuming reports, through `log`, saved rows from other code: the
    config hash covers the settings and the circuit, not the code, so those rows are reused all the same."""

    def __init__(self, stem, resume=False, log=_log):
        self.jsonl, self.csv = with_ending(stem, ".jsonl"), with_ending(stem, ".csv")
        self.jsonl.parent.mkdir(parents=True, exist_ok=True)
        self.code = code_version()
        self.saved, self.rows, self.fields = {}, [], []
        if resume and self.jsonl.is_file():
            text, torn, codes = self.jsonl.read_text(), 0, {}
            for line in filter(str.strip, text.splitlines()):
                try:
                    row = json.loads(line)
                except ValueError:
                    torn += 1
                    continue
                code = row.pop("code", None)
                if row.get("config_hash") and not row.get("error"):
                    self.saved[row["config_hash"]] = row
                    codes[row["config_hash"]] = code
            if text and not text.endswith("\n"):  # rows added from now on start on a line of their own
                with self.jsonl.open("a") as handle:
                    handle.write("\n")
            other = [code for code in codes.values() if code != self.code]
            if torn and log:
                log(f"Skipped {torn} unreadable line{'s' * (torn > 1)} in {self.jsonl} (an interrupted write?).")
            if other and log:
                log(f"{len(other)} of {len(codes)} saved rows were computed by other code "
                    f"({'; '.join(dict.fromkeys(map(_describe_code, other)))}) and are reused because their settings "
                    f"match; this is {_describe_code(self.code)}. Run without --resume (resume=False) to compute them again.")
        elif not resume:
            self.jsonl.unlink(missing_ok=True)
        self.rows = list(self.saved.values())
        if self.rows:
            self.fields = write_csv(self.csv, self.rows)
        else:
            self.csv.unlink(missing_ok=True)

    def add(self, row):
        with self.jsonl.open("a") as handle:
            handle.write(json.dumps({**row, "code": self.code}, default=str) + "\n")
        self.rows.append(row)
        flat = {k: v for k, v in row.items() if not isinstance(v, (list, dict))}
        if not self.fields or set(flat) - set(self.fields):  # a new column: rewrite with the wider header
            self.fields = write_csv(self.csv, self.rows)
            return
        with self.csv.open("a", newline="") as handle:
            csv.DictWriter(handle, fieldnames=self.fields).writerow(flat)

    def rows_for(self, hashes) -> list[dict]:
        """The latest row, saved or added, for each config hash in `hashes`, in their order (hashes without a row are
        left out): the rows of one sweep, when the log also holds other seeds, durations or settings."""
        latest = {row.get("config_hash"): row for row in self.rows}
        return [latest[h] for h in hashes if h in latest]


def hold(parameters: ConnectomeParameters, left: float, right: float, ms: int = 500,
         interventions: Interventions | None = None, seed: int = 0, average_ms: int = 0, path: Path | None = None) -> dict:
    """Open loop: clamp the two sensor values for `ms` milliseconds and report the circuit's output,
    averaged over the last `average_ms` (useful for spiking dynamics). `path` runs that circuit file instead of the
    one `parameters.circuit` names (a null draw, digitalfly.nulls)."""
    require_body(load_circuit(path if path is not None else parameters.circuit),
                 "a turn analysis (hold, bias, ablation, robustness or readouts)")
    model = ConnectomeCircuit(parameters, path=path)
    model.reset(seed)
    sensors, interventions = SensorState(left=left, right=right), interventions or Interventions()
    turns, readouts = [], []
    for step in range(ms):
        model.advance(sensors, interventions)
        if step >= ms - max(average_ms, 1):
            turns.append(model.turn())
            readouts.append(model.readout())
    return {"left": left, "right": right, "turn": float(np.mean(turns)), "forward": model.forward(),
            "readout": dict(zip(model.unit_names, np.mean(readouts, axis=0).round(6).tolist()))}


def bias_curve(parameters: ConnectomeParameters, levels=(.25, .5, .75, 1.), differences=(-.4, -.2, 0., .2, .4),
               ms: int = 500, average_ms: int = 0, seed: int = 0, path: Path | None = None) -> dict:
    """Turn commands over a grid of sensor inputs, and the mirror test: a left-right symmetric circuit gives
    turn(a, b) = −turn(b, a), so turn(x, x) = 0. Positive turns are rightward. `path` as for `hold`."""
    rows = []
    for level, difference in itertools.product(levels, differences):
        left, right = level - difference / 2, level + difference / 2
        if 0 <= left <= 1 and 0 <= right <= 1:
            rows.append({"level": level, "right_minus_left": difference,
                         **hold(parameters, left, right, ms, seed=seed, average_ms=average_ms, path=path)})
    turn = {(r["level"], r["right_minus_left"]): r["turn"] for r in rows}
    mirror = [abs(turn[(lv, d)] + turn[(lv, -d)]) for lv, d in turn if d > 0 and (lv, -d) in turn]
    span = max(abs(t) for t in turn.values()) or 1.
    return {"rows": rows,
            "equal_input_turn": {lv: turn[(lv, 0.)] for lv, d in turn if d == 0},
            "mirror_asymmetry": float(np.mean(mirror) / span) if mirror else None,
            "note": "Positive turn = rightward. equal_input_turn ≠ 0 or mirror_asymmetry > 0 means a side bias."}


def _ablate(task):
    """(cell type, turn, error): one type's manipulation under clamped input, or none for the intact circuit. An
    exception becomes the error text, so one failing type never ends a scan."""
    parameters, cell_type, left, right, ms, average_ms, seed, mode, side, value = task
    try:
        parameters = ConnectomeParameters.model_validate(parameters)
        if cell_type is None:
            interventions = Interventions()
        elif mode == "silence" and side == "both":  # the v0.5 scan, unchanged
            interventions = Interventions.model_construct(**{**Interventions().model_dump(), "silence_types": [cell_type]})
        else:
            interventions = Interventions(cell_types=[CellTypeIntervention(name=cell_type, side=side, mode=mode, value=value)])
        return cell_type, hold(parameters, left, right, ms, interventions, seed, average_ms)["turn"], None
    except Exception as exc:
        return cell_type, None, f"{type(exc).__name__}: {exc}"


def ablation_scan(parameters: ConnectomeParameters, left: float = .5, right: float = .5, ms: int = 400,
                  cell_types: list[str] | None = None, workers: int = 1, average_ms: int = 0, seed: int = 0,
                  mode: str = "silence", value: float = 0., side: str = "both") -> dict:
    """Manipulate each cell type in turn under fixed sensor input, and rank the types by how much the turn
    command changes. The default silences all of a type's neurons (both sides); `mode` "scale" multiplies their
    output by `value` (0–2) and "activate" drives them at `value`, which must be above 0 (Hz in spiking dynamics,
    a clamped rate up to 1 in rate dynamics); `side` "left" or "right" manipulates one side only, and skips types
    with no neurons there.
    With equal input on both sides, silencing finds the types that create a side bias: a positive change means
    the type was pushing the fly to the left. A type whose run fails gets a row with an `error` text. The readout
    types are never scanned, and naming one in `cell_types` is refused."""
    if mode not in ("silence", "scale", "activate") or side not in ("both", "left", "right"):
        raise ValueError("Choose mode silence, scale or activate and side both, left or right.")
    if mode == "activate" and not value > 0:
        raise ValueError("Activation needs a value above 0: Hz in spiking dynamics, a clamped rate in rate dynamics.")
    # A value the mode or dynamics cannot take fails before the scan, naming the types it would manipulate.
    check = CellTypeIntervention(name="probe", side=side, mode=mode, value=value)
    named = [check.model_copy(update={"name": n}) for n in cell_types or ["every cell type"]]
    Interventions.model_construct(cell_types=named).for_dynamics(parameters.dynamics)
    data = load_circuit(parameters.circuit)
    require_body(data, "an ablation scan of the turn command")
    unknown = [n for n in cell_types or [] if n not in data.type_members]
    if unknown:
        raise ValueError(f"Not a cell type in the {data.key} circuit: {', '.join(unknown)}.")
    readout = set(parameters.readout_types or data.defaults["readout_types"])
    if readout & set(cell_types or []):
        raise ValueError("Readout types are not scanned, since the turn is read from them: "
                         f"{', '.join(n for n in cell_types if n in readout)}.")
    absent = [n for n in cell_types or [] if side != "both" and not len(data.members(n, side))]
    if absent:
        raise ValueError(f"No {side} neurons in the {data.key} circuit: {', '.join(absent)}.")
    names = [n for n in (cell_types or data.type_names) if n not in readout]
    skipped = [n for n in names if side != "both" and not len(data.members(n, side))]
    names = [n for n in names if n not in skipped]
    tasks = [(parameters.model_dump(), name, left, right, ms, average_ms, seed, mode, side, value) for name in [None] + names]
    if workers > 1:
        with thread_limit(workers), _pool(workers) as pool:
            results = list(pool.map(_ablate, tasks, chunksize=16))
    else:
        results = [_ablate(task) for task in tasks]
    intact, error = results[0][1:]
    if error:
        raise RuntimeError(f"The intact circuit could not run: {error}")
    rows = []
    for name, turn, error in results[1:]:
        members = data.members(name)
        rows.append({"cell_type": name, "neurons": int(len(members)), "left": int((data.side[members] == "left").sum()),
                     "right": int((data.side[members] == "right").sum()), "turn": turn,
                     "change": None if error else turn - intact, "error": error})
    rows.sort(key=lambda r: (r["error"] is not None, -abs(r["change"] or 0)))
    done = {"silence": "silenced", "scale": f"output scaled ×{value:g}",
            "activate": f"activated at {value:g} Hz" if parameters.dynamics == "spiking" else f"clamped at rate {value:g}"}[mode]
    note = ("change = turn with the type silenced − intact turn; positive = the type pushed the fly to the left."
            if mode == "silence" and side == "both" else
            f"change = turn with the type {done}{'' if side == 'both' else f' on the {side}'} − intact turn; "
            "positive = a rightward shift.")
    return {"circuit": data.key, "dynamics": parameters.dynamics, "left": left, "right": right, "mode": mode,
            "side": side, "value": None if mode == "silence" else value, "intact_turn": intact,
            "types_scanned": len(rows), "errors": sum(r["error"] is not None for r in rows), "skipped": skipped,
            "rows": rows, "note": note}


# ------------------------------------------------------------------------------------------- open-loop experiments
# The body-free form of "perturb X, measure Y", for any circuit, including imported ones of other animals that have no
# body or steering readout (docs/CONNECTOMES.md).

DRIVE_MAX = 1.  # drive values are sensor-style inputs, 0 to 1 like the fly's sensor values

_open_models = {}  # per worker process: the last open-loop model, rebuilt when the parameters change


def _drive_items(drive) -> list[tuple[str, str, float]]:
    """Drive as (cell type, side, value) items, from tuples or {"cell_type", "side", "value"} dicts."""
    items = []
    for item in drive or []:
        name, side, value = (item["cell_type"], item.get("side", "both"), item["value"]) if isinstance(item, dict) else item
        if side not in ("both", "left", "right"):
            raise ValueError(f"A drive's side is both, left or right, not {side!r}.")
        if not (isinstance(value, (int, float)) and 0 <= float(value) <= DRIVE_MAX):
            raise ValueError(f"A drive value is a sensor-style input from 0 to {DRIVE_MAX:g}, not {value!r} ({name}).")
        items.append((str(name), side, float(value)))
    return items


def _drive_vector(data, items) -> np.ndarray | None:
    if not items:
        return None
    vector = np.zeros(len(data.ids))
    for name, side, value in items:
        members = data.members(name, None if side == "both" else side)
        if not len(members):
            raise ValueError(f"{name} has no {side} neurons in the {data.key} circuit.")
        vector[members] = value  # a later item for the same neurons replaces an earlier one
    return vector


def _interventions(manipulations) -> Interventions:
    if isinstance(manipulations, Interventions):
        return manipulations
    return Interventions(cell_types=[m if isinstance(m, CellTypeIntervention) else CellTypeIntervention.model_validate(m)
                                     for m in manipulations or []])


def open_model(parameters: ConnectomeParameters, path: Path | None = None) -> ConnectomeCircuit:
    """A new open-loop model of these parameters, of its own, outside the per-process cache (a live session holds
    two, digitalfly.live). Refuses a circuit whose every connection its sign rule or threshold excludes."""
    data = load_circuit(path or parameters.circuit)
    model = ConnectomeCircuit(parameters, path=data.path, open_loop=True)
    if model.counts["connections_active"] == 0:
        data = model.data
        basis = SIGN_BASES[data.sign_rule["basis"]] if data.sign_rule else "the fly transmitter rule"
        raise ValueError(f"Every connection of the {data.key} circuit is excluded by its sign rule ({basis}) or the "
                         f"synapse threshold, so nothing would spread. Set other_transmitters=excitatory to count "
                         "the unsigned connections as excitatory (an assumption), or lower synapse_threshold.")
    return model


def _open_model(parameters: ConnectomeParameters, path: Path | None = None) -> ConnectomeCircuit:
    """The open-loop model of these parameters; `path` pins the circuit file (worker processes get the file the
    calling process resolved, so they never load another circuit of the same name)."""
    data = load_circuit(path or parameters.circuit)
    key = (json.dumps(parameters.model_dump(mode="json"), sort_keys=True), str(data.path), data.sha256)
    model = _open_models.get(key)
    if model is None:
        model = open_model(parameters, data.path)  # refused before it is kept, so a second call refuses too
        _open_models.clear()
        _open_models[key] = model
    return model


def _window_activity(model: ConnectomeCircuit, interventions: Interventions, drive, ms: int, average_ms: int,
                     seed: int) -> np.ndarray:
    """Mean activity of every neuron over the last `average_ms` of `ms` open-loop steps from a reset."""
    model.reset(seed)
    model.set_drive(drive)
    sensors, total, window = SensorState(), np.zeros(len(model.data.ids)), max(1, min(average_ms, ms))
    for step in range(ms):
        model.advance(sensors, interventions)
        if step >= ms - window:
            total += model.activity
    return total / window


def _type_means(data, activity: np.ndarray, side: str | None = None) -> np.ndarray:
    weights = np.ones(len(data.ids)) if side is None else (data.side == side).astype(np.float64)
    sums = np.bincount(data.type_index, weights=activity * weights, minlength=len(data.type_names))
    counts = np.bincount(data.type_index, weights=weights, minlength=len(data.type_names))
    return np.divide(sums, counts, out=np.full(len(sums), np.nan), where=counts > 0)


def _check_open_loop(parameters, ms, average_ms):
    if not 1 <= ms <= 10_000 or not 0 <= average_ms <= ms:
        raise ValueError("Choose 1-10,000 ms and an averaging window no longer than the run.")
    if parameters.dynamics == "spiking" and average_ms < 50:
        _log("Spiking activity is noisy: average over 50 ms or more (average_ms) for stable means.")


def _fit_fields(data, parameters, standing, labels: dict) -> dict:
    """A run on a fitted brain says which of its states it was in, as a field and in its labels; nothing for others."""
    state = fit_state(data, parameters, standing.cell_types if standing is not None else ())
    if state is None:
        return {}
    labels["fitted"] = state["label"]
    return {"fitted_state": state}


def _open_labels(data, dynamics: str) -> dict:
    labels = {"structure": structure_label(data), "signs": signs_label(data),
              "dynamics": "published model (Shiu et al. 2024 parameters)" if dynamics == "spiking" else "engineered",
              "drive": "engineered: sensor-style input to chosen cell types",
              "manipulations": "engineered: silence, scale or activate (an uncalibrated stand-in for optogenetics)",
              "result": "describes this simulation, not the animal"}
    if relative_weights(data):  # format 4 only, so other circuits' labels are unchanged
        labels.update(weights=weights_label(data),
                      dynamics="engineered: the rate unit on relative weights divided by their spectral radius, so the "
                               "global gain is the coupling's spectral radius; not a neural-mass model")
    return labels


def _open_weights(model: ConnectomeCircuit) -> dict:
    """Format 4 only: what the weights are and what the rate dynamics divided them by (an empty dict otherwise)."""
    if model.weight_scale is None:
        return {}
    gain = model.parameters.global_gain
    return {"weights": {**model.data.weight_info, "scale": model.weight_scale, "label": weights_label(model.data),
                        "coupling_spectral_radius": gain if model.weight_scale["rule"] == "spectral radius" else None,
                        "note": "W = sign × weight ÷ scale × global gain (engineered). With the spectral-radius rule the "
                                "global gain is the spectral radius of |W|: below 1 the linear part is stable, at 1 or "
                                "above activity grows until the rate ceiling of 1 holds it."}}


def _with_standing(standing: Interventions | None, interventions: Interventions) -> Interventions:
    """The standing scale items first, then the interventions' own (fitted output multipliers, digitalfly.fit)."""
    if standing is None:
        return interventions
    return interventions.model_copy(update={"cell_types": [*standing.cell_types, *interventions.cell_types]})


def check_standing(parameters: ConnectomeParameters, standing, path: Path | None = None) -> Interventions | None:
    """Standing output multipliers (a fitted brain's, digitalfly.fit.as_fitted): scale items only, checked against the
    circuit. None or an empty list is no standing scaling at all."""
    if not standing:
        return None
    items = _interventions(standing)
    if any(c.mode != "scale" for c in items.cell_types) or items.silence_types or items.silence_dna02 != "none":
        raise ValueError("Standing manipulations are output multipliers only (mode scale).")
    return check_open_interventions(parameters, items, path)


def open_loop(parameters: ConnectomeParameters, manipulations=None, drive=None, measure: list[str] | None = None,
              ms: int = 500, average_ms: int = 100, seed: int = 0, limit: int | None = None,
              path: Path | None = None, standing=None) -> dict:
    """Open loop, no body: drive chosen cell types with sensor-style input, manipulate cell types (silence, scale or
    activate, as Interventions or CellTypeIntervention items) for `ms` milliseconds, and report the mean activity of
    the measured cell types (default: every type) over the last `average_ms`, against the same run without the
    manipulations (same drive, same seed). Works for every circuit, with or without a body or steering readout.

    `drive` is a list of (cell type, side, value) or {"cell_type", "side", "value"} items, value 0 to 1: rate
    dynamics add input gain × value to the neurons' input; spiking dynamics give them Poisson input at input gain ×
    value × input_rate_hz. Activity is the rate (rate dynamics) or firing rate ÷ rate scale (spiking); a scaled type
    shows its scaled output, as in the closed-loop model. Rows are sorted by the size of the change. `path` runs that
    circuit file instead of the one `parameters.circuit` names (a null draw, digitalfly.nulls). `standing` output
    multipliers (scale items: a fitted brain run as fitted, digitalfly.fit) apply in both runs, before the
    manipulations; the report lists them apart and every change is measured with them in place."""
    _check_open_loop(parameters, ms, average_ms)
    interventions = check_open_interventions(parameters, _interventions(manipulations), path)
    standing = check_standing(parameters, standing, path)
    model = _open_model(parameters, path)
    data = model.data
    items = _drive_items(drive)
    vector = _drive_vector(data, items)
    names = list(measure) if measure else list(data.type_names)
    for name in names:
        data.members(name)  # a ValueError naming a type the circuit lacks
    base = _window_activity(model, standing or Interventions(), vector, ms, average_ms, seed)
    manipulated = _window_activity(model, _with_standing(standing, interventions), vector, ms, average_ms, seed)
    applied = model._applied.items if model._applied is not None else []
    if standing is not None:  # the report's manipulations are the asked ones; the multipliers are listed apart
        applied = model.manipulation(interventions).items
    columns = {}
    for label, activity in (("baseline", base), ("manipulated", manipulated)):
        columns[label] = _type_means(data, activity)
        for side in ("left", "right"):
            columns[f"{label}_{side}"] = _type_means(data, activity, side)
    index = [data.type_names.index(n) for n in names]
    rows = []
    for name, t in zip(names, index):
        members = data.type_members[name]
        b, m = float(columns["baseline"][t]), float(columns["manipulated"][t])
        row = {"cell_type": name, "neurons": int(len(members)), "left": int((data.side[members] == "left").sum()),
               "right": int((data.side[members] == "right").sum()), "baseline": b, "manipulated": m, "change": m - b}
        for side in ("left", "right"):
            bs, ms_ = columns[f"baseline_{side}"][t], columns[f"manipulated_{side}"][t]
            row[f"change_{side}"] = None if np.isnan(bs) else float(ms_ - bs)
        row["driven"] = any(name == d[0] for d in items)
        row["manipulated_type"] = any(name == i["cell_type"] for i in applied)
        rows.append(row)
    # By the size of the change; with no manipulation every change is 0, so by activity instead.
    rows.sort(key=(lambda r: -abs(r["change"])) if applied else (lambda r: -r["baseline"]))
    p = parameters
    labels = _open_labels(data, p.dynamics)
    fitted = _fit_fields(data, p, standing, labels)
    return {"circuit": data.key, "species": data.species, "body": data.body, "dynamics": p.dynamics, "ms": ms,
            "average_ms": max(1, min(average_ms, ms)), "seed": seed,
            "drive": [{"cell_type": n, "side": s, "value": v} for n, s, v in items], "interventions": applied,
            "types_measured": len(rows), "rows": rows if limit is None else rows[:limit],
            "counts": model.counts, **_open_weights(model), "signs": describe_signs(data, p.other_transmitters),
            "units": "firing rate (spikes/s) ÷ rate scale" if p.dynamics == "spiking" else "dimensionless rate",
            **({"standing": [{**i, "label": "fitted: an output multiplier chosen by a fit, applied in both runs"}
                             for i in model.manipulation(standing).items]} if standing is not None else {}),
            **fitted, "labels": labels,
            "note": "change = mean activity with the manipulations − without them (same drive, same seed); rows sorted "
                    "by |change| (by activity when nothing is manipulated). Driven and manipulated types are flagged: "
                    "their change is set by the manipulation "
                    "itself. Results describe this simulation, not the animal."}


# ---------------------------------------------------------------------------------------- open loop over time
# The same experiment watched as it runs: each measured part's mean activity sampled through the run, with a timetable
# of switches (a manipulation on or off, a drive set or stopped) applied between steps. step_open_loop advances a
# running model a chunk at a time with the switches given at each call (a live view calls it); open_loop_trace builds
# the timetable's chunks on it and runs them twice, with and without the manipulations.

TRACE_LIMITS = {
    "cells": 50_000,  # samples × measured parts in one trace, so the report stays a few MB
    "samples": 1_000,  # samples a trace may record when the interval is chosen by hand
    "default_samples": 250,  # the automatic interval keeps a run to about this many
    "min_samples": 20,  # the automatic interval refuses rather than draw fewer than this
    "events": 64,
}
TRACE_INTERVALS = (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10_000)
TRACE_ACTIONS = ("silence", "scale", "activate", "release", "drive", "stop-drive")
TRACE_VALUED = ("scale", "activate", "drive")
_EVENT_KEYS = {"at_ms", "action", "cell_type", "side", "value"}


def _trace_samples(ms: int, every: int) -> int:
    """Samples a run of `ms` steps records every `every` ms: time 0, each whole multiple, and the end."""
    return 1 + ms // every + (ms % every != 0)


def trace_plan(ms: int, parts: int, record_every_ms: int | None = None) -> dict:
    """How often a trace of `ms` milliseconds and `parts` measured parts records, and how many numbers it keeps:
    {"record_every_ms", "samples", "cells"}. Without an interval the finest of TRACE_INTERVALS that keeps about
    TRACE_LIMITS["default_samples"] samples and the cap. ValueError says what to change when it cannot."""
    cap = TRACE_LIMITS["cells"]
    if record_every_ms is None:
        usable = [r for r in TRACE_INTERVALS if r <= max(ms, 1) and ms // r <= TRACE_LIMITS["default_samples"]]
        every = next((r for r in usable if _trace_samples(ms, r) * parts <= cap), None)
        least = min(TRACE_LIMITS["min_samples"], ms + 1)
        if every is None or _trace_samples(ms, every) < least:
            # The most parts that still get `least` samples: the sample at 0 ms and the one at the end count too.
            most = max((cap // _trace_samples(ms, r) for r in usable if _trace_samples(ms, r) >= least), default=0)
            raise ValueError(f"Measure fewer parts. {parts:,} parts cannot each be recorded {least} times or more "
                             f"within the trace's cap of {cap:,} numbers (samples × parts). A {ms} ms run takes at "
                             f"most {most:,} parts.")
    else:
        every = record_every_ms
        if isinstance(every, bool) or not isinstance(every, int) or not 1 <= every <= ms:
            raise ValueError(f"Record every 1 to {ms} ms (record_every_ms), a whole number within the run.")
    samples = _trace_samples(ms, every)
    if samples * parts > cap:
        raise ValueError(f"A trace keeps at most {cap:,} numbers (samples × parts), and {samples:,} samples of "
                         f"{parts:,} parts is {samples * parts:,}. Record less often (record_every_ms) or measure "
                         "fewer parts.")
    if samples > TRACE_LIMITS["samples"]:
        raise ValueError(f"A trace records at most {TRACE_LIMITS['samples']:,} samples, and every {every} ms over "
                         f"{ms} ms is {samples:,}. Record less often (record_every_ms).")
    return {"record_every_ms": every, "samples": samples, "cells": samples * parts}


def _trace_sample(model: ConnectomeCircuit, parts: np.ndarray | None) -> tuple[np.ndarray, ...]:
    """Each part's mean activity now, and its left and right means (NaN where it has no neuron on that side)."""
    data, activity = model.data, model.activity
    columns = [_type_means(data, activity), _type_means(data, activity, "left"), _type_means(data, activity, "right")]
    return tuple(c if parts is None else c[parts] for c in columns)


def step_open_loop(model: ConnectomeCircuit, interventions: Interventions, drive: np.ndarray | None, steps: int,
                   start_ms: int = 0, record_every_ms: int = 1, parts: np.ndarray | None = None,
                   window_from_ms: int | None = None, window_total: np.ndarray | None = None) -> dict:
    """Advance a running open-loop model `steps` milliseconds from `start_ms` under one set of switches: the
    interventions (standing multipliers included) and the drive vector (one value per neuron, or None for no drive).
    The model keeps its whole state between calls, so a run cut into chunks anywhere computes the same numbers as one
    call, and changing the switches between calls never resets anything. Reset the model (model.reset(seed)) before
    the first call of a run.

    Records each part's mean activity (`parts`: type indices, default every type) after every step that ends on a
    whole multiple of `record_every_ms`: {"t_ms": [times], "mean", "left", "right": arrays of samples × parts}. With
    `window_total`, adds the activity of every neuron after each step that ends after `window_from_ms` into it, in
    the order open_loop's averaging window does."""
    model.set_drive(drive)
    sensors = SensorState()
    times, mean, left, right = [], [], [], []
    for k in range(steps):
        model.advance(sensors, interventions)
        t = start_ms + k + 1
        if window_total is not None and t > window_from_ms:
            window_total += model.activity
        if t % record_every_ms == 0:
            m, lt, rt = _trace_sample(model, parts)
            times.append(t)
            mean.append(m)
            left.append(lt)
            right.append(rt)
    size = len(model.data.type_names) if parts is None else len(parts)

    def stack(values):
        return np.array(values) if values else np.zeros((0, size))
    return {"t_ms": times, "mean": stack(mean), "left": stack(left), "right": stack(right)}


def _target(name: str, side: str) -> str:
    return name if side == "both" else f"{name} ({side})"


def _event_text(e: dict, dynamics: str) -> str:
    target = _target(e["cell_type"], e["side"])
    action, value = e["action"], e.get("value")
    if action == "scale":
        return f"scale {target} ×{value:g}"
    if action == "activate":
        return f"activate {target} at {value:g}" + (" Hz" if dynamics == "spiking" else "")
    if action == "drive":
        return f"drive {target} at {value:g}"
    return {"silence": f"silence {target}", "release": f"release {target}",
            "stop-drive": f"stop driving {target}"}[action]


def _state_words(item: dict, dynamics: str) -> str:
    """What one manipulation or drive item does, as a past participle: "silenced", "scaled ×0.5", "driven at 0.3"."""
    mode, value = item.get("mode", "drive"), item.get("value")
    if mode == "silence":
        return "silenced"
    if mode == "scale":
        return f"scaled ×{value:g}"
    if mode == "activate":
        return f"activated at {value:g}" + (" Hz" if dynamics == "spiking" else "")
    return f"driven at {value:g}"


def _number(value) -> float | None:
    """A finite float from a JSON number, or None (booleans, text, NaN, infinities and integers too large for a
    float are not numbers here)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        value = float(value)
    except OverflowError:
        return None
    return value if math.isfinite(value) else None


def _check_event(k: int, item, ms: int, data, dynamics: str) -> dict:
    """One switch of the timetable, checked on its own: a dict with at_ms, action, cell_type, side and value."""
    where = f"Switch {k}"
    if not isinstance(item, dict):
        raise ValueError(f"{where} is not a switch. Give at_ms, action, cell_type and, for some actions, side and "
                         f"value, not {item!r:.80}.")
    extra = sorted(set(item) - _EVENT_KEYS)
    if extra:
        raise ValueError(f"{where} has fields a switch does not take ({', '.join(map(str, extra))}). A switch has "
                         "at_ms, action, cell_type, side and value.")
    at, action = item.get("at_ms"), item.get("action")
    whole = isinstance(at, int) and not isinstance(at, bool)
    if not whole and not (isinstance(at, float) and math.isfinite(at) and at.is_integer()):
        raise ValueError(f"{where} needs its time (at_ms) as a whole number of milliseconds, not {at!r:.40}.")
    at = int(at)
    if not 0 <= at < ms:
        shown = f"{at} ms," if abs(at) < 10**12 else "a time far"
        raise ValueError(f"{where} is at {shown} outside the {ms} ms run. A switch happens from 0 to {ms - 1} ms, "
                         "before that step.")
    if action not in TRACE_ACTIONS:
        raise ValueError(f"{where} does {action!r:.40}. A switch can silence, scale, activate, release, drive or "
                         "stop-drive.")
    name, side = item.get("cell_type"), item.get("side", "both")
    if not isinstance(name, str) or not name:
        raise ValueError(f"{where} names no cell type (cell_type) to {action}.")
    if side not in ("both", "left", "right"):
        raise ValueError(f"{where}: the side is both, left or right, not {side!r:.40}.")
    if name not in data.type_members:
        raise ValueError(f"{where} names {name[:120]}, which is not a cell type in the {data.key} circuit. Check "
                         "the name against the circuit's list of cell types.")
    if side != "both" and not len(data.members(name, side)):
        raise ValueError(f"{where} is for the {side} side of {name}, which has no {side} neurons in the {data.key} "
                         "circuit. Choose both sides or the other one.")
    value = item.get("value")
    if action in TRACE_VALUED:
        number = _number(value)
        if number is None:
            raise ValueError(f"{where}: {action} needs a value" + {
                "scale": ", the output factor from 0 to 2.",
                "activate": ", a clamped rate up to 1 (rate dynamics) or Hz up to 500 (spiking).",
                "drive": ", a sensor-style input from 0 to 1."}[action])
        value = number
        if action == "drive" and not 0 <= value <= DRIVE_MAX:
            raise ValueError(f"{where}: a drive value is a sensor-style input from 0 to {DRIVE_MAX:g}, not {value:g}.")
        if action in ("scale", "activate"):
            try:
                CellTypeIntervention(name=name, side=side, mode=action, value=value)
                Interventions(cell_types=[CellTypeIntervention(name=name, side=side, mode=action, value=value)]) \
                    .for_dynamics(dynamics)
            except ValueError as exc:  # pydantic's ValidationError is a ValueError: its first message, plainly
                errors = getattr(exc, "errors", None)
                text = errors()[0]["msg"].removeprefix("Value error, ") if callable(errors) else str(exc)
                raise ValueError(f"{where}: {text}") from None
    elif value is not None:
        raise ValueError(f"{where}: {action} takes no value.")
    return {"at_ms": at, "action": action, "cell_type": name, "side": side,
            "value": value if action in TRACE_VALUED else None}


def _overlaps(a_name, a_side, b_name, b_side) -> bool:
    return a_name == b_name and (a_side == b_side or "both" in (a_side, b_side))


_OTHER = {"left": "right", "right": "left"}


def _switch_part(items: list, name: str, side: str, data) -> tuple[list, list]:
    """Take one side (or both) of a cell type out of the items in force, in place: an item for that side, or for
    both sides when `side` is both, goes; an item for both sides when `side` is one side keeps the other side, in
    the same place in the list. Returns (what was taken, each with the side it was taken from; what was kept)."""
    taken, kept = [], []
    for m in [m for m in items if _overlaps(m["cell_type"], m["side"], name, side)]:
        if side == "both" or m["side"] == side:
            items.remove(m)
            taken.append(dict(m))
            continue
        other = _OTHER[side]  # m covers both sides and the switch only one: the other side stays as it was
        middle = int(np.isin(data.side[data.type_members[name]], ("left", "right"), invert=True).sum())
        if middle:
            raise ValueError(f"{name} has {middle} {'neuron' if middle == 1 else 'neurons'} on neither side, so a "
                             f"switch for its {side} side cannot leave the rest of its both-sides change as it was. "
                             "Switch both sides, or give the change side by side from the start.")
        taken.append({**m, "side": side})
        if len(data.members(name, other)):
            rest = {**m, "side": other}
            items[items.index(m)] = rest
            kept.append(dict(rest))
        else:
            items.remove(m)
    return taken, kept


def _in_force(items: list, name: str, side: str) -> list:
    """The items that act on this side of a cell type (or on either side, for both)."""
    return [m for m in items if _overlaps(m["cell_type"], m["side"], name, side)]


def _compact(items, keys):
    return [{k: i[k] for k in keys} for i in items]


def _apply_switch(e: dict, n: int, out: dict, items: list, keys: tuple, data, dynamics: str):
    """One checked switch applied to the items in force (manipulations or drive items, in place): what it ends,
    replaces and keeps, and its effect in words, into `out`. ValueError when it releases what is not on, or switches
    on what already is. open_loop_timetable applies every switch through it, and a live run its switches made before
    its first step (digitalfly.live), which change what holds from 0 ms."""
    name, side, at, action = e["cell_type"], e["side"], e["at_ms"], e["action"]
    drives = action in ("drive", "stop-drive")
    on = _in_force(items, name, side)

    def said(item):
        return f"{_target(item['cell_type'], item['side'])} {_state_words(item, dynamics)}"
    effect = []
    if action in ("release", "stop-drive"):
        if not on:
            elsewhere = [m for m in items if m["cell_type"] == name]
            verb = "stops driving" if drives else "releases"
            what = "driven" if drives else "changed"
            if elsewhere:
                now = " and ".join(f"{_target(m['cell_type'], m['side'])} is {_state_words(m, dynamics)}"
                                   for m in elsewhere)
                raise ValueError(f"Switch {n} {verb} {_target(name, side)} at {at} ms, but at that time only "
                                 f"{now}. Choose that side, or remove the switch.")
            raise ValueError(f"Switch {n} {verb} {name} at {at} ms, but {name} is not {what} then. Remove the "
                             "switch, or switch it on first.")
        taken, kept = _switch_part(items, name, side, data)
        out["ends"] = _compact(taken, keys)
        out["keeps"] = _compact(kept, keys)
        effect += [f"Ends {said(m)}." for m in taken] + \
            [f"{_target(m['cell_type'], m['side'])} stays {_state_words(m, dynamics)}." for m in kept]
    else:
        new = {"cell_type": name, "side": side, "since": at,
               **({"value": e["value"]} if drives else
                  {"mode": action, "value": None if action == "silence" else e["value"]})}
        same = [m for m in on if m.get("mode") == new.get("mode") and m["value"] == new["value"]]
        covered = {s for m in same for s in (("left", "right") if m["side"] == "both" else (m["side"],))}
        needed = {"left", "right"} if side == "both" else {side}
        needed = {s for s in needed if len(data.members(name, s))} or needed
        if same and needed <= covered and len(same) == len(on):
            raise ValueError(f"Switch {n} {out['text'].split(' ', 1)[0]}s {_target(name, side)} from {at} ms, and "
                             f"it is already {_state_words(new, dynamics)} then. Remove the switch.")
        taken, kept = _switch_part(items, name, side, data)
        items.append(new)
        if taken:
            out["replaces"] = _compact(taken, keys)
        out["keeps"] = _compact(kept, keys)
        effect += [f"Replaces {said(m)}." for m in taken] + \
            [f"{_target(m['cell_type'], m['side'])} stays {_state_words(m, dynamics)}." for m in kept]
    out["effect"] = " ".join(effect)


def open_loop_timetable(parameters: ConnectomeParameters, data, manipulations, drive_items, events, ms: int) -> dict:
    """The run's switches, checked in full before anything runs: the switches in time order (as given for equal
    times), each resolved (what it replaces, ends and leaves in force), and the segments between switch times, each
    with the manipulations and drive items in force. Manipulations and drive items given without a time hold from
    0 ms.

    Sides. A switch for one side acts on that side only. When the part was changed (or driven) on both sides, the
    other side stays as it was, as its own item in the earlier item's place. A switch for both sides replaces
    whatever acts on either side. A release (or stop-drive) for one side of a both-sides item ends that side and
    keeps the other. The resolved switch lists what it replaced or ended and what it kept, side by side."""
    if events is not None and not isinstance(events, (list, tuple)):
        raise ValueError(f"Give the switches as a list, not {type(events).__name__}.")
    events = list(events or [])
    if len(events) > TRACE_LIMITS["events"]:
        raise ValueError(f"At most {TRACE_LIMITS['events']} switches in one run, not {len(events)}.")
    checked = [_check_event(k, e, ms, data, parameters.dynamics) for k, e in enumerate(events, start=1)]
    order = sorted(range(len(checked)), key=lambda k: checked[k]["at_ms"])
    for k, (name, side, _) in enumerate(drive_items):  # each side of a type driven once, as the app asks
        if any(_overlaps(n, s, name, side) for n, s, _ in drive_items[:k]):
            raise ValueError(f"Drive each side of a cell type once. {_target(name, side)} is driven twice (both "
                             "covers left and right).")
    manip = [{"cell_type": c.name, "side": c.side, "mode": c.mode, "value": None if c.mode == "silence" else c.value,
              "since": 0} for c in manipulations.cell_types]
    drive = [{"cell_type": n, "side": s, "value": v, "since": 0} for n, s, v in drive_items]
    resolved, segments, start = [], [], 0
    dynamics = parameters.dynamics

    def compact(items, keys):
        return [{k: i[k] for k in keys} for i in items]
    m_keys, d_keys = ("cell_type", "side", "mode", "value"), ("cell_type", "side", "value")

    def close(until):
        if until > start:
            segments.append({"from_ms": start, "to_ms": until, "interventions": compact(manip, m_keys),
                             "drive": compact(drive, d_keys)})
    for k in order:
        e = checked[k]
        n, name, side, at, action = k + 1, e["cell_type"], e["side"], e["at_ms"], e["action"]
        if at > start:
            close(at)
            start = at
        out = {**e, "event": n, "text": _event_text(e, dynamics)}
        drives = action in ("drive", "stop-drive")
        items, keys = (drive, d_keys) if drives else (manip, m_keys)
        on = _in_force(items, name, side)
        if any(m["since"] == at for m in on):
            other = "a drive given from the start" if drives and at == 0 else \
                "a change given from the start" if at == 0 else "another switch"
            raise ValueError(f"Switch {n} changes {_target(name, side)} at {at} ms, and so does {other}. Keep one, "
                             "or move one to another time.")
        _apply_switch(e, n, out, items, keys, data, dynamics)
        if action not in ("release", "stop-drive") and not drives and len(manip) > 32:
            raise ValueError(f"Switch {n} makes {len(manip)} manipulations at once, and a run holds at most 32.")
        out["neurons"] = int(len(data.members(name, None if side == "both" else side)))
        resolved.append(out)
    close(ms)
    return {"events": resolved, "segments": segments}


def _segment_switches(segment: dict, standing: Interventions | None, manipulated: bool) -> Interventions:
    items = [CellTypeIntervention(name=m["cell_type"], side=m["side"], mode=m["mode"], value=m["value"] or 0.)
             for m in segment["interventions"]] if manipulated else []
    return _with_standing(standing, Interventions(cell_types=items))


def _trace_run(model, segments, standing, manipulated, seed, ms, window, every, parts, progress=None):
    """One run of a timetable from a reset: the samples (time 0, every `every` ms and the end) and the activity
    summed over the final window. `progress(steps)` is called after each chunk of a segment (chunks never change
    the numbers)."""
    data = model.data
    model.reset(seed)
    times, columns = [0], [list(_trace_sample(model, parts))]
    total = np.zeros(len(data.ids))
    chunk = max(1, ms // 25)
    for segment in segments:
        drive = _drive_vector(data, [(d["cell_type"], d["side"], d["value"]) for d in segment["drive"]])
        switches = _segment_switches(segment, standing, manipulated)
        t = segment["from_ms"]
        while t < segment["to_ms"]:
            steps = min(chunk, segment["to_ms"] - t)
            step = step_open_loop(model, switches, drive, steps, t, every, parts, ms - window, total)
            times += step["t_ms"]
            columns += [list(row) for row in zip(step["mean"], step["left"], step["right"])]
            t += steps
            if progress is not None:
                progress(steps)
    if times[-1] != ms:  # the end, off the interval
        times.append(ms)
        columns.append(list(_trace_sample(model, parts)))
    stacked = [np.array([c[i] for c in columns]).T for i in range(3)]  # parts × samples
    return times, stacked, total / window


def _significant(value: float, digits: int | None) -> float:
    return value if digits is None else float(f"{value:.{digits}g}")


def open_loop_trace(parameters: ConnectomeParameters, manipulations=None, drive=None, measure: list[str] | None = None,
                    ms: int = 500, average_ms: int = 100, seed: int = 0, events=None,
                    record_every_ms: int | None = None, path: Path | None = None, standing=None,
                    significant: int | None = None, on_progress=None, probe=None, uncertainty=None) -> dict:
    """Open loop over time: open_loop's experiment, with each measured part's mean activity (and its left and right
    means where it has both sides) recorded through the run, and a timetable of switches (`events`) part-way.

    A switch is {"at_ms", "action", "cell_type", "side", "value"}: silence, scale or activate (with its value) switch
    a manipulation on from that step, release ends one, drive sets a drive item to a value and stop-drive removes it
    (open_loop_timetable says how sides are handled). Manipulations and drive given without a time hold from 0 ms, as
    in open_loop. The run without the manipulations keeps every drive item and drive switch and drops only the
    manipulations, so the change is what the manipulations did. `record_every_ms` (default: trace_plan's choice) never
    changes the dynamics, and the end-of-run table (`rows`) is open_loop's, number for number, when there are no
    switches. `significant` rounds the recorded series to that many significant digits (the report's size), never
    the table. `on_progress(done, total)` is called as the two runs advance, in steps."""
    _check_open_loop(parameters, ms, average_ms)
    interventions = check_open_interventions(parameters, _interventions(manipulations), path)
    if interventions.silence_types or interventions.silence_dna02 != "none":
        raise ValueError("A trace takes its manipulations as cell-type items (name, side, mode, value), so that each "
                         "can be released by a switch.")
    standing = check_standing(parameters, standing, path)
    model = open_model(parameters, path) if uncertainty else _open_model(parameters, path)
    data = model.data
    if uncertainty:
        uncertainty.check(parameters, data, probe is not None)
        draw_label = uncertainty.apply(model)
    items = _drive_items(drive)
    _drive_vector(data, items)
    names = list(measure) if measure else list(data.type_names)
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise ValueError(f"List each measured part once ({', '.join(twice)}).")
    for name in names:
        data.members(name)
    plan = trace_plan(ms, len(names), record_every_ms)
    every = plan["record_every_ms"]
    table = open_loop_timetable(parameters, data, interventions, items, events, ms)
    segments, resolved = table["segments"], table["events"]
    window = max(1, min(average_ms, ms))
    parts = np.array([data.type_names.index(n) for n in names], dtype=np.int64)
    done = [0]

    def progress(steps):
        done[0] += steps
        if on_progress is not None:
            on_progress(done[0], 2 * ms)
    times, base, base_total = _trace_run(model, segments, standing, False, seed, ms, window, every, parts, progress)
    if probe is not None:
        from digitalfly.probes import ProbedCircuit
        probe.check(parameters, data, bool(interventions.cell_types or events or standing))
        model = ProbedCircuit(parameters, path=data.path, open_loop=True)
        explanation = model.configure_probe(probe, seed)
    _, manipulated, manipulated_total = _trace_run(model, segments, standing, True, seed, ms, window, every, parts,
                                                   progress)
    initial = model.manipulation(interventions).items if interventions.cell_types else []
    # The end-of-run table, built as open_loop builds it (from the same window sums), so it matches number for number.
    columns = {}
    for label, activity in (("baseline", base_total), ("manipulated", manipulated_total)):
        columns[label] = _type_means(data, activity)
        for side in ("left", "right"):
            columns[f"{label}_{side}"] = _type_means(data, activity, side)
    driven = {n for n, _, _ in items} | {e["cell_type"] for e in resolved if e["action"] == "drive"}
    changed = {i["cell_type"] for i in initial} | {e["cell_type"] for e in resolved
                                                   if e["action"] in ("silence", "scale", "activate")}
    rows = []
    for name, t in zip(names, parts):
        members = data.type_members[name]
        b, m = float(columns["baseline"][t]), float(columns["manipulated"][t])
        row = {"cell_type": name, "neurons": int(len(members)), "left": int((data.side[members] == "left").sum()),
               "right": int((data.side[members] == "right").sum()), "baseline": b, "manipulated": m, "change": m - b}
        for side in ("left", "right"):
            bs, ms_ = columns[f"baseline_{side}"][t], columns[f"manipulated_{side}"][t]
            row[f"change_{side}"] = None if np.isnan(bs) else float(ms_ - bs)
        row["driven"] = name in driven
        row["manipulated_type"] = name in changed
        rows.append(row)
    rows.sort(key=(lambda r: -abs(r["change"])) if changed else (lambda r: -r["baseline"]))

    def series(array):
        return [[None if not math.isfinite(v) else _significant(float(v), significant) for v in row]
                for row in array.tolist()]
    super_class = np.asarray(data.super_class, dtype=str)
    cell_class = np.asarray(data.cell_class, dtype=str)

    def most(values):
        if not len(values):
            return ""
        found, counts = np.unique(values, return_counts=True)
        return str(found[int(np.argmax(counts))])
    if probe is not None:
        changed.add(probe.target)
        if probe.kind == "gap":
            changed.add(probe.source)
        for row in rows:
            row["manipulated_type"] = row["cell_type"] in changed
    described, sided = [], []
    for name in names:
        members = data.type_members[name]
        left, right = int((data.side[members] == "left").sum()), int((data.side[members] == "right").sum())
        sided.append(left > 0 and right > 0)
        described.append({"cell_type": name, "super_class": most(super_class[members]),
                          "cell_class": most(cell_class[members]), "neurons": int(len(members)), "left": left,
                          "right": right, "driven": name in driven, "manipulated_type": name in changed})
    trace = {"t_ms": times, "parts": described, "baseline": series(base[0]), "manipulated": series(manipulated[0])}
    for label, values in (("baseline", base), ("manipulated", manipulated)):
        for i, side in ((1, "left"), (2, "right")):
            rows_ = series(values[i])
            trace[f"{label}_{side}"] = [r if both else None for r, both in zip(rows_, sided)]
    trace["rounded_significant"] = significant
    p = parameters
    labels = {**_open_labels(data, p.dynamics),
              "switches": "engineered: switches at chosen times, applied between steps without resetting the state"}
    fitted = _fit_fields(data, p, standing, labels)
    if probe is not None:
        labels["probe"] = "Engineered probe on the second run only. " + explanation
    if uncertainty:
        labels["uncertainty"] = draw_label
        if uncertainty.unknown_excitatory_probability is not None:
            labels["signs"] = "Assumed from transmitters, unknowns sampled. " + draw_label
    return {**({"probe": probe.model_dump()} if probe is not None else {}),
            **({"uncertainty": uncertainty.model_dump()} if uncertainty else {}),
            "circuit": data.key, "species": data.species, "body": data.body, "dynamics": p.dynamics, "ms": ms,
            "average_ms": window, "seed": seed, "record_every_ms": every,
            "measured": "named" if measure else "every",
            "drive": [{"cell_type": n, "side": s, "value": v} for n, s, v in items], "interventions": initial,
            "events": resolved, "switches": [{k: s[k] for k in ("from_ms", "to_ms", "interventions", "drive")}
                                             for s in segments],
            "types_measured": len(rows), "samples": len(times), "trace": trace, "rows": rows,
            "counts": model.counts, **_open_weights(model), "signs": describe_signs(data, p.other_transmitters),
            "units": "firing rate (spikes/s) ÷ rate scale" if p.dynamics == "spiking" else "dimensionless rate",
            **({"standing": [{**i, "label": "fitted: an output multiplier chosen by a fit, applied in both runs"}
                             for i in model.manipulation(standing).items]} if standing is not None else {}),
            **fitted, "labels": labels,
            "limits": {**TRACE_LIMITS, "intervals_ms": list(TRACE_INTERVALS)},
            "note": "Each measured part's mean activity is sampled at 0 ms, every record_every_ms and at the end, in "
                    "the run with the changes and switches and in the run without the changes. The run without the "
                    "changes keeps every drive and every drive switch and leaves out only the manipulations and "
                    "their switches. The difference between the two runs is therefore what the manipulations did, "
                    "under the same drive and seed. A switch at t ms applies from the step that starts at t and "
                    "never resets the state, so a released part goes on from where it was. The end-of-run table "
                    "gives the mean over the last average_ms, as an ordinary open-loop run does. Spiking runs share "
                    "their noise until a manipulation changes which random numbers are drawn. Results describe this "
                    "simulation, not the animal."}


def trace_csv_rows(result: dict, form: str = "long") -> list[dict]:
    """A trace's series as CSV rows. Long: one row per time, part and side (both, then left and right for parts with
    both sides), with the run without the changes ("baseline"), the run with them ("manipulated") and their
    difference. Wide: one row per time, two columns per part."""
    trace = result["trace"]
    parts, times = trace["parts"], trace["t_ms"]
    digits = trace.get("rounded_significant")

    def change(a, b):
        if a is None or b is None:
            return None
        return _significant(b - a, digits)
    if form == "wide":
        rows = []
        for k, t in enumerate(times):
            row = {"t_ms": t}
            for i, part in enumerate(parts):
                row[f"{part['cell_type']} baseline"] = trace["baseline"][i][k]
                row[f"{part['cell_type']} manipulated"] = trace["manipulated"][i][k]
            rows.append(row)
        return rows
    if form != "long":
        raise ValueError("The CSV form is long or wide.")
    rows = []
    for k, t in enumerate(times):
        for i, part in enumerate(parts):
            for side, suffix in (("both", ""), ("left", "_left"), ("right", "_right")):
                base, manipulated = trace[f"baseline{suffix}"][i], trace[f"manipulated{suffix}"][i]
                if base is None:
                    continue
                rows.append({"t_ms": t, "cell_type": part["cell_type"], "side": side, "baseline": base[k],
                             "manipulated": manipulated[k], "change": change(base[k], manipulated[k])})
    return rows


def check_open_interventions(parameters: ConnectomeParameters, interventions: Interventions,
                             path: Path | None = None) -> Interventions:
    interventions.for_dynamics(parameters.dynamics)
    data = load_circuit(path if path is not None else parameters.circuit)
    from digitalfly.api.models import check_interventions
    return check_interventions(interventions, data)


# How the default gains sit around the one an experiment ran with: a quarter of it to four times it, in steps of √2.
GAIN_FACTORS = tuple(2 ** (k / 2) for k in range(-4, 5))
GAINS_MAX = 25
GAIN_LIMIT = 1.  # ConnectomeParameters.global_gain's own


def gain_values(parameters: ConnectomeParameters, gains=None) -> list[float]:
    """The gains to run, rising, always with the parameters' own among them, exactly. The default nine stop at the
    largest gain the model takes."""
    own = parameters.global_gain
    if parameters.dynamics != "rate":
        raise ValueError("Spiking dynamics have no global gain (their synapse weight is the published one). Use rate "
                         "dynamics to try other gains.")
    if not own > 0:
        raise ValueError("Trying other gains starts from the global gain, so it needs a global gain above 0.")
    asked = [own * f for f in GAIN_FACTORS if own * f <= GAIN_LIMIT] if gains is None else [float(g) for g in gains]
    if any(not 0 < g <= GAIN_LIMIT for g in asked):
        raise ValueError(f"A global gain is a number above 0 and at most {GAIN_LIMIT:g}.")
    values = sorted({own, *asked})
    if not 2 <= len(values) <= GAINS_MAX:
        raise ValueError(f"Choose from 1 to {GAINS_MAX - 1} gains other than the experiment's own.")
    return values


def open_loop_gains(parameters: ConnectomeParameters, manipulations=None, drive=None, measure: list[str] | None = None,
                    gains=None, ms: int = 500, average_ms: int = 100, seed: int = 0, on_progress=None) -> dict:
    """open_loop's experiment again at other global gains, with everything else held: does what it found depend on a
    gain nobody has measured? Each row holds one type's mean activity without and with the manipulations at each gain,
    number for number what open_loop gives there. Rows come in open_loop's order at the experiment's own gain.
    `on_progress(done, total)` is called as gains finish."""
    values, own, runs = gain_values(parameters, gains), parameters.global_gain, []
    for gain in values:
        runs.append(open_loop(parameters.model_copy(update={"global_gain": gain}), manipulations, drive, measure, ms,
                              average_ms, seed))
        if on_progress is not None:
            on_progress(len(runs), len(values))
    here = runs[values.index(own)]
    by_type = [{r["cell_type"]: r for r in run["rows"]} for run in runs]
    rows = [{**{k: r[k] for k in ("cell_type", "neurons", "left", "right", "driven", "manipulated_type")},
             **{k: [rows[r["cell_type"]][k] for rows in by_type] for k in ("baseline", "manipulated")}}
            for r in here["rows"]]
    return {**{k: v for k, v in here.items() if k not in ("rows", "note")}, "gain": own, "gains": values, "rows": rows,
            "note": "The same experiment at each global gain, an engineered setting that no measurement fixes. Drive, "
                    "manipulations, seed and every other setting are held. Results describe this simulation, not the "
                    "animal."}


def _scan_one(task):
    """(cell type, mean target activity per target, error) with one type manipulated, or none for the baseline."""
    parameters, path, name, targets, items, ms, average_ms, seed, mode, side, value, *rest = task
    try:
        parameters = ConnectomeParameters.model_validate(parameters)
        model = _open_model(parameters, Path(path))
        data = model.data
        interventions = Interventions() if name is None else \
            Interventions(cell_types=[CellTypeIntervention(name=name, side=side, mode=mode, value=value)])
        if rest and rest[0]:  # standing output multipliers (a fitted brain as fitted), in every run
            interventions = _with_standing(Interventions.model_validate(rest[0]), interventions)
        activity = _window_activity(model, interventions, _drive_vector(data, items), ms, average_ms, seed)
        return name, [float(activity[data.type_members[t]].mean()) for t in targets], None
    except Exception as exc:
        return name, None, f"{type(exc).__name__}: {exc}"


def open_loop_scan(parameters: ConnectomeParameters, target: list[str], drive=None, mode: str = "silence",
                   value: float = 0., side: str = "both", cell_types: list[str] | None = None, workers: int = 1,
                   ms: int = 500, average_ms: int = 100, seed: int = 0, on_progress=None, standing=None) -> dict:
    """Manipulate each cell type in turn (silence, scale or activate, on one side or both) under the same drive, and
    rank the types by how much the mean activity of the `target` types changes: the body-free ablation scan, for any
    circuit. The target types themselves are not scanned. A type whose run fails gets a row with an `error`.
    `on_progress(done, total)` is called as runs finish (the unmanipulated run counts as one). `standing` output
    multipliers (a fitted brain run as fitted) apply in every run, as in open_loop."""
    if mode not in ("silence", "scale", "activate") or side not in ("both", "left", "right"):
        raise ValueError("Choose mode silence, scale or activate and side both, left or right.")
    if mode == "activate" and not value > 0:
        raise ValueError("Activation needs a value above 0: Hz in spiking dynamics, a clamped rate in rate dynamics.")
    if not target:
        raise ValueError("Name at least one target cell type to measure.")
    _check_open_loop(parameters, ms, average_ms)
    check = CellTypeIntervention(name="probe", side=side, mode=mode, value=value)
    Interventions.model_construct(cell_types=[check]).for_dynamics(parameters.dynamics)
    standing = check_standing(parameters, standing)
    model = _open_model(parameters)
    data = model.data
    items = _drive_items(drive)
    _drive_vector(data, items)
    for name in list(target) + list(cell_types or []):
        data.members(name)
    names = [n for n in (cell_types or data.type_names) if n not in target]
    skipped = [n for n in names if side != "both" and not len(data.members(n, side))]
    names = [n for n in names if n not in skipped]
    tasks = [(parameters.model_dump(), str(data.path), name, list(target), items, ms, average_ms, seed, mode, side, value)
             + ((standing.model_dump(mode="json"),) if standing is not None else ()) for name in [None] + names]
    results = []

    def collect(found):  # in task order either way
        for result in found:
            results.append(result)
            if on_progress is not None:
                on_progress(len(results), len(tasks))
    if workers > 1:
        with thread_limit(workers), _pool(workers) as pool:
            collect(pool.map(_scan_one, tasks, chunksize=16))
    else:
        collect(_scan_one(task) for task in tasks)
    _, base, error = results[0]
    if error:
        raise RuntimeError(f"The unmanipulated circuit could not run: {error}")
    weights = np.array([len(data.type_members[t]) for t in target], dtype=np.float64)

    def pooled(values):  # mean over every target neuron, so larger types weigh more
        return float(np.dot(values, weights) / weights.sum())
    rows = []
    for name, values, error in results[1:]:
        members = data.type_members[name]
        row = {"cell_type": name, "neurons": int(len(members)), "left": int((data.side[members] == "left").sum()),
               "right": int((data.side[members] == "right").sum()), "target_activity": None, "change": None,
               "error": error}
        if error is None:
            row["target_activity"] = pooled(values)
            row["change"] = row["target_activity"] - pooled(base)
            row.update({f"change {t}": v - b for t, v, b in zip(target, values, base)} if len(target) > 1 else {})
        row["driven"] = any(name == d[0] for d in items)
        rows.append(row)
    rows.sort(key=lambda r: (r["error"] is not None, -abs(r["change"] or 0)))
    done = {"silence": "silenced", "scale": f"output scaled ×{value:g}",
            "activate": f"activated at {value:g} Hz" if parameters.dynamics == "spiking" else f"clamped at rate {value:g}"}[mode]
    labels = _open_labels(data, parameters.dynamics)
    fitted = _fit_fields(data, parameters, standing, labels)
    return {"circuit": data.key, "species": data.species, "body": data.body, "dynamics": parameters.dynamics,
            "target": list(target), "baseline_target_activity": pooled(base),
            "baseline_by_target": dict(zip(target, base)), "drive": [{"cell_type": n, "side": s, "value": v} for n, s, v in items],
            "mode": mode, "side": side, "value": None if mode == "silence" else value, "ms": ms,
            "average_ms": max(1, min(average_ms, ms)), "seed": seed, "types_scanned": len(rows),
            "errors": sum(r["error"] is not None for r in rows), "skipped": skipped, "rows": rows,
            "counts": model.counts, **_open_weights(model), "signs": describe_signs(data, parameters.other_transmitters),
            **({"standing": [{**c.model_dump(), "label": "fitted: an output multiplier chosen by a fit, applied in "
                                                         "every run"} for c in standing.cell_types]}
               if standing is not None else {}),
            **fitted, "labels": labels,
            "note": f"change = mean target activity with the type {done}{'' if side == 'both' else f' on the {side}'} − "
                    "without it (same drive, same seed), pooled over every target neuron. Results describe this "
                    "simulation, not the animal."}


def sign_coverage(circuit: str, synapse_threshold: int = 1) -> dict:
    """How much of a circuit has a sign under its own rule: neurons, and the connections and synapses they send (at
    least `synapse_threshold` synapses), by the presynaptic neuron's super class. A sign of null ("other") counts as
    unsigned; 0 counts as signed but excluded. Formats 1 and 2 use the fly rule. Reads the file only; runs nothing."""
    data = load_circuit(circuit)
    rule = data.sign_rule["signs"] if data.sign_rule else {nt: CLASSIC_SIGNS.get(nt) for nt in set(data.transmitter)}
    sign = np.array([np.nan if rule[nt] is None else rule[nt] for nt in data.transmitter], dtype=np.float64)
    keep = kept(data, synapse_threshold)  # every connection of a circuit with relative weights (threshold 1 only)
    pre, synapses = data.pre[keep], data.synapses[keep]
    if relative_weights(data):
        return _weight_coverage(data, rule, sign, pre, synapses)
    classes = np.where(data.super_class == "", "(none)", data.super_class).astype(str)
    rows = []
    for name in sorted(set(classes.tolist())) + ["all"]:
        members = np.ones(len(classes), dtype=bool) if name == "all" else classes == name
        sent = members[pre]
        s = sign[pre[sent]]
        row = {"super_class": name, "neurons": int(members.sum()), "neurons_signed": int(np.isfinite(sign[members]).sum()),
               "connections": int(sent.sum()), "connections_signed": int(np.isfinite(s).sum()),
               "synapses": int(synapses[sent].sum()), "synapses_signed": int(synapses[sent][np.isfinite(s)].sum()),
               "synapses_excitatory": int(synapses[sent][s == 1].sum()),
               "synapses_inhibitory": int(synapses[sent][s == -1].sum())}
        for part in ("neurons", "connections", "synapses"):
            row[f"{part}_fraction"] = row[f"{part}_signed"] / row[part] if row[part] else None
        rows.append(row)
    transmitters = {nt: {"neurons": int((data.transmitter == nt).sum()), "sign": rule[nt]} for nt in sorted(rule)}
    return {"circuit": data.key, "species": data.species, "synapse_threshold": synapse_threshold,
            "sign_rule": describe_signs(data, "excluded"), "transmitters": transmitters, "rows": rows,
            "note": "Signed means the presynaptic neuron's transmitter has a sign (+1, -1 or 0) in the file's rule; "
                    "null (\"other\") is unsigned. Connections and synapses are grouped by the presynaptic super class."}


def _weight_coverage(data, rule, sign, pre, weights) -> dict:
    """sign_coverage for a circuit with relative weights: summed weight in place of synapses, never rounded."""
    classes = np.where(data.super_class == "", "(none)", data.super_class).astype(str)
    rows = []
    for name in sorted(set(classes.tolist())) + ["all"]:
        members = np.ones(len(classes), dtype=bool) if name == "all" else classes == name
        sent = members[pre]
        s = sign[pre[sent]]
        row = {"super_class": name, "neurons": int(members.sum()), "neurons_signed": int(np.isfinite(sign[members]).sum()),
               "connections": int(sent.sum()), "connections_signed": int(np.isfinite(s).sum()),
               "weight": float(weights[sent].sum()), "weight_signed": float(weights[sent][np.isfinite(s)].sum()),
               "weight_excitatory": float(weights[sent][s == 1].sum()),
               "weight_inhibitory": float(weights[sent][s == -1].sum())}
        for part in ("neurons", "connections", "weight"):
            row[f"{part}_fraction"] = row[f"{part}_signed"] / row[part] if row[part] else None
        rows.append(row)
    transmitters = {nt: {"neurons": int((data.transmitter == nt).sum()), "sign": rule[nt]} for nt in sorted(rule)}
    return {"circuit": data.key, "species": data.species, "synapse_threshold": None, "weights": data.weight_info,
            "sign_rule": describe_signs(data, "excluded"), "transmitters": transmitters, "rows": rows,
            "note": "Signed means the presynaptic node's transmitter has a sign (+1, -1 or 0) in the file's rule; "
                    "null (\"other\") is unsigned. The circuit's weights are relative, so weight columns sum them "
                    "(in the source's unit) where other circuits count synapses. Every connection is counted."}


def wilson_interval(successes: int, n: int, level: float = .95) -> tuple[float, float] | None:
    """Wilson score interval for a fraction successes/n; better than the normal approximation for small n
    and fractions near 0 or 1."""
    if n <= 0:
        return None
    z = NormalDist().inv_cdf(.5 + level / 2)
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return 0. if successes == 0 else max(0., centre - half), 1. if successes == n else min(1., centre + half)


def bootstrap_interval(values, resamples: int = BOOTSTRAP["resamples"], level: float = BOOTSTRAP["level"],
                       seed: int = BOOTSTRAP["seed"]) -> tuple[float, float] | None:
    """Percentile bootstrap interval for the mean: `resamples` resamples with replacement from a generator
    seeded with `seed`, so the same values always give the same interval. None for fewer than 2 values."""
    values = np.asarray([v for v in values if v is not None], dtype=np.float64)
    if len(values) < 2:
        return None
    rng = np.random.default_rng(seed)
    means = values[rng.integers(0, len(values), size=(resamples, len(values)))].mean(axis=1)
    low, high = np.quantile(means, [(1 - level) / 2, (1 + level) / 2])
    return float(low), float(high)


def summarize(rows: list[dict], by: list[str], match=("seed", "target_bearing_deg", "target_distance_mm"),
              metrics=("final_distance_mm", "mean_speed_mm_s", "net_turn_deg")) -> dict:
    """Per condition (the values of the `by` columns): trial and error counts, reaching and first turns
    toward lateral targets with Wilson intervals, and metric means with bootstrap intervals. Then, for every
    condition after the first, paired differences from the first over trials that share the `match` columns
    (matched seeds and targets): reaching (as 0/1) and each metric, with bootstrap intervals. Rows with an
    error are counted but left out of every statistic."""
    def key(row):
        return tuple(row.get(k) for k in by)

    match = [k for k in match if k not in by]
    groups = {}
    for row in rows:
        groups.setdefault(key(row), []).append(row)
    conditions = []
    for condition, group in groups.items():
        ok = [r for r in group if not r.get("error")]
        lateral = [r for r in ok if abs(r["target_bearing_deg"]) > 1e-6 and abs(abs(r["target_bearing_deg"]) - 180) > 1e-6]
        reached = sum(bool(r["reached"]) for r in ok)
        toward = sum(r["first_turn_toward"] is True for r in lateral)
        item = {"condition": dict(zip(by, condition)), "trials": len(group), "errors": len(group) - len(ok),
                "reached": reached, "reached_fraction": reached / len(ok) if ok else None,
                "reached_ci95": wilson_interval(reached, len(ok)),
                "first_turn_toward": toward, "lateral_trials": len(lateral),
                "first_turn_toward_ci95": wilson_interval(toward, len(lateral))}
        for metric in metrics:
            values = [r[metric] for r in ok if r.get(metric) is not None]
            item[metric] = {"mean": float(np.mean(values)) if values else None,
                            "median": float(np.median(values)) if values else None,
                            "ci95": bootstrap_interval(values)}
        conditions.append(item)
    paired = []
    if len(groups) > 1:
        names = list(groups)
        base = {tuple(r.get(k) for k in match): r for r in groups[names[0]] if not r.get("error")}
        for condition in names[1:]:
            pairs = [(base[m], r) for r in groups[condition] if not r.get("error")
                     if (m := tuple(r.get(k) for k in match)) in base]
            item = {"condition": dict(zip(by, condition)), "baseline": dict(zip(by, names[0])), "pairs": len(pairs)}
            for metric in ("reached",) + tuple(metrics):
                diffs = [float(b[metric]) - float(a[metric]) for a, b in pairs
                         if a.get(metric) is not None and b.get(metric) is not None]
                item[metric] = {"mean_difference": float(np.mean(diffs)) if diffs else None,
                                "ci95": bootstrap_interval(diffs)}
            paired.append(item)
    return {"by": list(by), "matched_on": list(match), "conditions": conditions, "paired_differences": paired,
            "methods": {"fractions": "Wilson score interval, 95%",
                        "means": f"percentile bootstrap, {BOOTSTRAP['resamples']} resamples, numpy default_rng seed "
                                 f"{BOOTSTRAP['seed']}, 95%",
                        "paired": "condition − first condition over trials with the same "
                                  f"{', '.join(match)}; reached counts as 1 or 0",
                        "errors": "rows with an error are excluded from every statistic"}}
