"""Connectarium research toolkit from the command line: trials, sweeps, bias curves, ablation scans, paths, the
validation scorecard and the connectivity explorer (partners, route, influence, neuroglancer).

    backend/.venv/bin/python scripts/toolkit.py trials --set neural_model=connectome --vary connectome_parameters.dynamics=rate,spiking
    backend/.venv/bin/python scripts/toolkit.py bias --set circuit=fafb783-steering
    backend/.venv/bin/python scripts/toolkit.py ablation --top 20 --workers 8
    backend/.venv/bin/python scripts/toolkit.py paths --source LC10a --target DNa02
    backend/.venv/bin/python scripts/toolkit.py jump --set neural_model=connectome --set seed=3 --duration 60 --jump-seed 11
    backend/.venv/bin/python scripts/toolkit.py compare --recording fly.csv --run runs/<run folder>
    backend/.venv/bin/python scripts/toolkit.py compare --recording fly1.mat --recording fly2.mat --run runs/<a> --run runs/<b>
    backend/.venv/bin/python scripts/toolkit.py circuits
    backend/.venv/bin/python scripts/toolkit.py sign-coverage larva-winding2023-signed
    backend/.venv/bin/python scripts/toolkit.py open-loop-trace --set circuit=fafb783-dna02 --drive LC10a=0.5 \
        --measure DNa02 --at "200:silence AOTU025" --at "350:release AOTU025"
    backend/.venv/bin/python scripts/toolkit.py edit fafb783-dna02 --cut "PS049>DNa02" --sign DNa02=inhibitory --dry-run
    backend/.venv/bin/python scripts/toolkit.py fit --set circuit=larva-winding2023-signed --free global_gain \
        --free "sign:MBON / MBON-d3" --targets targets.json --wiring degree --draws 19 --workers 2
    backend/.venv/bin/python scripts/toolkit.py scorecard --all
    backend/.venv/bin/python scripts/toolkit.py partners --query DNa02 --direction upstream
    backend/.venv/bin/python scripts/toolkit.py route --source LC10a --target DNa02 --mode strongest --level neuron
    backend/.venv/bin/python scripts/toolkit.py influence --query LC10a --graph fafb783-steering
    backend/.venv/bin/python scripts/toolkit.py neuroglancer --cell-type DNa02 --cell-type LC10a
    backend/.venv/bin/python scripts/toolkit.py nwb runs/<run folder> [--out run.nwb]
    backend/.venv/bin/python scripts/toolkit.py manifest runs/<run folder>
    backend/.venv/bin/python scripts/toolkit.py methods runs/<a> [runs/<b> ...]
    backend/.venv/bin/python scripts/toolkit.py plugins
    backend/.venv/bin/python scripts/toolkit.py metrics runs/<run folder> [--metric plugin:name]

--set and --vary take dotted RunConfig names (for bias, ablation and paths: ConnectomeParameters names,
with or without the "connectome_parameters." prefix). Values are read as JSON when they parse
(numbers, true/false, ["lists"]) and as text otherwise; --vary splits its values at commas, unless they
are one JSON list of lists, objects or null (stimulus=[{"x":5,"y":5},{"x":5,"y":-5}]). Dotted names
also fill an unset group (connectome_parameters.readout_weights.DNa02=2). Results are printed as
Markdown and saved as JSON (plus CSV for tables) under runs/toolkit/ (ignored by git) unless --out
names a file (dots in its name are kept: --out gain-1.5 writes gain-1.5.json); every
report records its provenance (git commit, command line, circuits and their SHA-256, package
versions). `circuits` only prints the list. `trials` also appends each finished trial to a .jsonl
and the .csv while it runs; a trial that fails becomes a row with an error, and --resume skips the
trials already saved. `nwb` writes a saved run as NWB (needs backend/requirements-nwb.lock) and validates it;
`manifest` prints a run's RO-Crate provenance manifest; `methods` drafts a methods paragraph for one run, or for
several (a comparison). Every result describes this simulation, not fly behavior.
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from pydantic import ValidationError

# Many small causal filters. Avoid launching a new BLAS thread team for each bout.
if __name__ == "__main__" and sys.argv[1:2] and sys.argv[1] in (
        "motor-study", "single-transfer", "cord-transfer", "validate-steering", "paired-steering",
        "maze-study", "leg-response", "odor-rank", "leg-voltage", "leg-vibration", "spike-latency", "pfl3-steering",
        "relay-map"):
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("OMP_NUM_THREADS", "1")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
from digitalfly import toolkit  # noqa: E402
from digitalfly.api.models import ConnectomeParameters  # noqa: E402
from digitalfly.neural.connectome import list_circuits, trace_paths  # noqa: E402
from digitalfly import explore  # noqa: E402

PREFIX = "connectome_parameters."
# Settings that `trials` also builds from --seeds, --bearings and --distances.
POSITION_KEYS = {"stimulus", "stimulus.x", "stimulus.y"}
DEFAULTS = {"bearings": "0,45,-45,90,-90,180", "distances": "12,30", "seeds": "1-5"}


def value(text):
    try:
        return json.loads(text)
    except ValueError:
        return text


def settings(pairs):
    result = {}
    for pair in pairs:
        key, sep, raw = pair.partition("=")
        if not sep or not key:
            sys.exit(f"Use KEY=VALUE, not {pair!r}.")
        result[key.strip()] = value(raw)
    return result


def axes(pairs):
    result = {}
    for pair in pairs:
        key, sep, raw = pair.partition("=")
        if not sep:
            sys.exit(f"Use KEY=V1,V2 for --vary, not {pair!r}.")
        if not raw.startswith(("[[", "[{", "[null")):
            result[key.strip()] = [value(v) for v in raw.split(",")]
            continue
        try:  # one JSON list whose items (lists, objects or null) are the values: commas inside them do not split
            result[key.strip()] = json.loads(raw)
        except ValueError as exc:
            sys.exit(f"--vary {key.strip()}: {raw!r} is not a JSON list ({exc}).")
    return result


def numbers(text, kind=float):
    out = []
    for part in text.split(","):
        if "-" in part[1:] and kind is int:
            start, end = part.split("-")
            out += list(range(int(start), int(end) + 1))
        else:
            out.append(kind(part))
    return out


def parameters(pairs) -> ConnectomeParameters:
    return ConnectomeParameters.model_validate({k.removeprefix(PREFIX): v for k, v in settings(pairs).items()})


def output_stem(name, out):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    base = Path(out) if out else ROOT / "runs/toolkit" / f"{stamp}-{name}"
    base.parent.mkdir(parents=True, exist_ok=True)
    return toolkit.with_ending(base, "")  # drops a .csv, .json or .jsonl ending; other dots stay (gain-1.5)


def shown(path):
    return path.relative_to(ROOT) if path.is_relative_to(ROOT) else path


# Rows as CSV; trial rows appended to .jsonl and .csv as they finish (resumable). Both live in digitalfly.toolkit.
write_csv, TrialLog = toolkit.write_csv, toolkit.TrialLog


def write_text(path, text):
    """Write a whole file at once: a reader (the app's report list) never sees half of it."""
    part = path.with_name(f".{path.name}.{os.getpid()}.part")
    try:
        part.write_text(text)
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)


def save(stem, rows, report, circuits=()):
    # Large reports are streamed up to the first rows field. Keep comparisons in that prefix.
    first = {k: report[k] for k in ("command", "cohort", "primary", "wiring", "linear_filters") if k in report}
    report = {**first, **report, "provenance": toolkit.provenance(circuits)}
    write_text(toolkit.with_ending(stem, ".json"), json.dumps(report, indent=1, default=str))
    if rows:
        write_csv(toolkit.with_ending(stem, ".csv"), rows)
    print(f"\nSaved {shown(stem)}.json" + (f" and {shown(stem)}.csv" if rows else ""))


def interval(ci, fmt="{:.1f}", scale=1, unit=""):
    return "n/a" if ci is None else f"{fmt.format(ci[0] * scale)} to {fmt.format(ci[1] * scale)}{unit}"


def percent(ci):
    return interval(ci, "{:.0f}", 100, "%")


def trials(args):
    fixed, varied = settings(args.set), axes(args.vary)
    named = set(fixed) | set(varied)
    own_seed, own_position = "seed" in named, bool(named & POSITION_KEYS)
    if own_seed and args.seeds is not None:
        sys.exit("--set/--vary already set seed; leave out --seeds, or the seed setting.")
    if own_position and (args.bearings is not None or args.distances is not None):
        sys.exit("--set/--vary already set the target position; leave out --bearings/--distances, or that setting.")
    if args.resume and not args.out:
        sys.exit("--resume needs --out naming the earlier output.")
    base = toolkit.configure({"engine": args.engine}, **fixed)
    seeds = [None] if own_seed else numbers(args.seeds or DEFAULTS["seeds"], int)
    positions = [None] if own_position else [(b, d) for b in numbers(args.bearings or DEFAULTS["bearings"])
                                             for d in numbers(args.distances or DEFAULTS["distances"])]
    configs, keys = [], list(varied)
    for config in toolkit.grid(base, **varied) if varied else [base]:
        for position in positions:
            for seed in seeds:
                extra = {} if seed is None else {"seed": seed}
                if position is not None:  # keeps the configured intensity
                    extra["stimulus"] = toolkit.target(*position, intensity=config.stimulus.intensity)
                configs.append(toolkit.configure(config, **extra))
    run = {"duration_s": args.duration}
    stem = output_stem("trials", args.out)
    log = TrialLog(stem, args.resume)
    hashes = [toolkit.config_hash(c, **run) for c in configs]
    todo = [k for k, h in enumerate(hashes) if h not in log.saved]
    print(f"Running {len(todo)} trials of {args.duration:g} simulated s on {args.workers} worker(s)"
          + (f"; {len(configs) - len(todo)} already saved in {shown(log.jsonl)}" if len(todo) < len(configs) else "")
          + f"; finished trials go to {shown(log.jsonl)} …", flush=True)

    def finished(index, row):
        log.add({"trial": todo[index], **row})
        if row["error"]:
            print(f"Trial {todo[index]} failed: {row['error']}", file=sys.stderr, flush=True)
    new = dict(zip(todo, toolkit.run_trials([configs[k] for k in todo], workers=args.workers, on_result=finished, **run)))
    rows = [{"trial": k, **{x: y for x, y in (new[k] if k in new else log.saved[h]).items() if x != "trial"}}
            for k, h in enumerate(hashes)]
    # Seeds are replicates: statistics pool them and pair conditions on them.
    group_keys = [k.split(".")[-1] for k in keys if k != "seed"] or ["neural_model"]
    for row, config in zip(rows, configs):
        for key in keys:
            node = config.model_dump()
            for part in key.split("."):
                node = node[part]
            row[key.split(".")[-1]] = json.dumps(node) if isinstance(node, (list, dict)) else node
    summary = toolkit.summarize(rows, group_keys)
    print("\n| " + " | ".join(group_keys) + " | Reached ≤2 mm (95% CI) | First turn toward (lateral targets, 95% CI) | "
          "Final distance: median; mean (95% CI) | Mean speed |")
    print("|" + " --- |" * (len(group_keys) + 4))
    for c in summary["conditions"]:
        ok = c["trials"] - c["errors"]
        final, speed = c["final_distance_mm"], c["mean_speed_mm_s"]
        print("| " + " | ".join(str(v) for v in c["condition"].values())
              + f" | {c['reached']}/{ok} ({percent(c['reached_ci95'])})"
              + (f", {c['errors']} failed" if c["errors"] else "")
              + f" | {c['first_turn_toward']}/{c['lateral_trials']} ({percent(c['first_turn_toward_ci95'])})"
              + (f" | {final['median']:.1f}; {final['mean']:.1f} ({interval(final['ci95'], unit=' mm')})"
                 f" | {speed['mean']:.1f} mm/s |" if ok else " | — | — |"))
    if summary["paired_differences"]:
        base_name = ", ".join(map(str, summary["paired_differences"][0]["baseline"].values()))
        print(f"\nPaired with {base_name} (same seeds and targets): condition − baseline.\n")
        print("| " + " | ".join(group_keys) + " | Pairs | Δ reached (95% CI) | Δ final distance, mm (95% CI) |")
        print("|" + " --- |" * (len(group_keys) + 3))
        for p in summary["paired_differences"]:
            reached, final = p["reached"], p["final_distance_mm"]
            print("| " + " | ".join(str(v) for v in p["condition"].values()) + f" | {p['pairs']} | "
                  + (f"{reached['mean_difference']:+.2f} ({interval(reached['ci95'], '{:+.2f}')}) | "
                     f"{final['mean_difference']:+.1f} ({interval(final['ci95'], '{:+.1f}')}) |" if p["pairs"] else "— | — |"))
    clipped = [r["motor_clipped_fraction"] for r in rows if r.get("motor_clipped_fraction") is not None]
    if clipped:
        print(f"\nConnectome trials: the motor command left [0, 1] and was clipped in {sum(clipped) / len(clipped):.0%} "
              f"of control intervals on average (at most {max(clipped):.0%}; column motor_clipped_fraction).")
    errors = sum(bool(r["error"]) for r in rows)
    circuits = [c.connectome_parameters.circuit for c in configs if c.neural_model == "connectome"]
    save(stem, rows, {"command": "trials", "base": base.model_dump(), "vary": varied, "duration_s": args.duration,
                      "seeds": seeds if not own_seed else "from --set/--vary", "errors": errors, "statistics": summary,
                      "scope": "Simulated behavior; no biological validation.", "trials": rows}, circuits)
    if errors:
        sys.exit(f"{errors} of {len(rows)} trials failed (see the error column); they are left out of the statistics. "
                 "Rerun with --resume and the same --out to retry only those.")


def bias(args):
    p = parameters(args.set)
    curve = toolkit.bias_curve(p, levels=numbers(args.levels), differences=numbers(args.differences), ms=args.ms,
                               average_ms=args.average_ms, seed=args.seed)
    print(f"Circuit {p.circuit}, {p.dynamics} dynamics. Positive turn = rightward.\n")
    print("| Mean input | Right − left input | Turn command |\n| --- | --- | --- |")
    for row in curve["rows"]:
        print(f"| {row['level']:g} | {row['right_minus_left']:+g} | {row['turn']:+.4f} |")
    if curve["mirror_asymmetry"] is not None:
        print(f"\nMirror asymmetry {curve['mirror_asymmetry']:.3f} (0 for a left-right symmetric circuit).")
    save(output_stem("bias", args.out), curve["rows"], {"command": "bias", "parameters": p.model_dump(), **curve}, [p.circuit])


def ablation(args):
    p = parameters(args.set)
    if (args.value is None) != (args.mode == "silence"):
        sys.exit("--mode scale and --mode activate need --value; silencing takes none.")
    types = [t for t in args.types.split(",") if t] if args.types else []
    types += args.type  # repeatable, for names that contain commas
    value = args.value or 0.
    scan = toolkit.ablation_scan(p, left=args.left, right=args.right, ms=args.ms, cell_types=types or None,
                                 workers=args.workers, average_ms=args.average_ms, seed=args.seed, mode=args.mode,
                                 value=value, side=args.side)
    done = {"silence": "silenced", "scale": f"scaled ×{value:g}",
            "activate": f"activated at {value:g} Hz" if p.dynamics == "spiking" else f"clamped at rate {value:g}"}[args.mode]
    done += "" if args.side == "both" else f" on the {args.side}"
    print(f"Circuit {scan['circuit']}, {scan['dynamics']} dynamics, sensors {args.left:g}/{args.right:g}: "
          f"intact turn {scan['intact_turn']:+.4f} ({scan['types_scanned']} types {done} one at a time"
          + (f"; {len(scan['skipped'])} without {args.side} neurons skipped" if scan["skipped"] else "") + ").\n")
    heading = "Silenced cell type" if args.mode == "silence" and args.side == "both" else f"Cell type, {done}"
    print(f"| {heading} | Neurons (left/right) | Turn | Change |\n| --- | --- | --- | --- |")
    for row in scan["rows"][:args.top]:
        result = (f"{row['turn']:+.4f} | {row['change']:+.4f}" if row["error"] is None else f"failed: {row['error']} | —")
        print(f"| {row['cell_type']} | {row['neurons']} ({row['left']}/{row['right']}) | {result} |")
    print("\nPositive change: the type was pushing the fly to the left." if args.mode == "silence" and args.side == "both"
          else f"\n{scan['note']}")
    save(output_stem("ablation", args.out), scan["rows"], {"command": "ablation", "parameters": p.model_dump(), **scan},
         [p.circuit])
    if scan["errors"]:
        sys.exit(f"{scan['errors']} of {scan['types_scanned']} cell types failed (see the error column); the others are saved.")


def paths(args):
    p = parameters(args.set)
    result = trace_paths(p, args.source, args.target, args.hops, args.limit)
    print(f"Strongest paths from {args.source} to {args.target} in {result['circuit']} (≤{args.hops} steps):\n")
    print("| Path | Strength | Net sign |\n| --- | --- | --- |")
    for path in result["paths"]:
        print(f"| {' → '.join(path['cell_types'])} | {path['strength']:.4g} | {'+' if path['net_sign'] > 0 else '−'} |")
    print(f"\n{result['rule']}")
    rows = [{"path": " → ".join(path["cell_types"]), "steps": len(path["cell_types"]) - 1, "strength": path["strength"],
             "net_sign": path["net_sign"]} for path in result["paths"]]
    save(output_stem("paths", args.out), rows, {"command": "paths", "parameters": p.model_dump(), **result}, [p.circuit])


def jump(args):
    from digitalfly.data.presets import load_config
    base = load_config(args.preset) if args.preset else {"engine": "toy"}
    changes = settings(args.set)
    if args.engine:
        changes.setdefault("engine", args.engine)
    config = toolkit.configure(base, **changes)
    if args.preset and config.protocol is not None:
        raise ValueError("Pick a preset without a protocol. The jumping target supplies the stimulus schedule.")
    print(f"Recording {args.duration:g} simulated s with the target jumping every {args.every:g} s …", flush=True)
    result = toolkit.jumping_target_run(config, duration_s=args.duration, every_s=args.every, distance_mm=args.distance,
                                        max_bearing_deg=args.max_bearing, seed=args.jump_seed,
                                        export_dir=Path(args.export_dir) if args.export_dir else None)
    run = Path(result["path"])
    print(f"Exported {result['samples']} samples to {shown(run)}. Fit it with: scripts/toolkit.py compare --run {shown(run)}")
    circuits = [config.connectome_parameters.circuit] if config.neural_model == "connectome" else []
    save(output_stem("jump", args.out), [], {"command": "jump", "config": config.model_dump(), "duration_s": args.duration,
                                             "every_s": args.every, "distance_mm": args.distance,
                                             "max_bearing_deg": args.max_bearing, "jump_seed": args.jump_seed,
                                             "run": {**result, "path": str(shown(run))}}, circuits)


def mean_sd(stats, fmt="{:.3f}", scale=1, unit="", with_range=False):
    if stats is None:
        return "n/a"
    text = f"{fmt.format(stats['mean'] * scale)} ± {fmt.format(stats['sd'] * scale)}{unit}"
    return text + (f" ({fmt.format(stats['min'] * scale)}–{fmt.format(stats['max'] * scale)}{unit})" if with_range else "")


MOTOR_REPLAYS = ("muscle-test", "contact-test", "contact-session", "stride-test", "correction-test",
                 "gait-contact", "overground-test", "travel-test", "persistence-test", "direction-test", "kinetics-test",
                 "taper-test", "social-test", "voltage-test", "consistency-test", "native-test", "magnitude-test", "quiet-test",
                 "serotonin-test", "scene-test", "ball-test")
MOTOR_COHORTS = ("a1", "a2", "collie", "walks", "gait", "synchronized", "frame-development", "frame-test",
                 "joint-test", "phase-test", "phase-identified", "phase-agreement", *MOTOR_REPLAYS)


def motor_counts(result):
    """Distinguish overlapping samples from units of replication in machine-readable reports."""
    name = result.get("cohort")
    if name not in MOTOR_REPLAYS or name == "muscle-test":
        return {}
    if name == "ball-test":
        counts = dict(unit="fly", flies=result["subjects"], dates=len(result["dates"]), windows=result["windows"])
        return dict(counts_by_group={"Brezovec": counts})
    if name == "serotonin-test":
        counts = dict(unit="date and fly", flies=result["subjects"], dates=result["dates"],
                      available=result["available"], trials=result["trials"], windows=result["windows"],
                      quiet_windows=result["quiet_windows"])
        return dict(counts_by_group={"Howard": counts})
    if name == "quiet-test":
        counts = {}
        for k, guard in result["primary_guards"].items():
            g = result["groups"][k][guard]
            windows = g["averages"]
            counts[k] = dict(unit="fly", flies=len(g["flies"]),
                             input_timing="completed scan" if guard == "completed" else f"{guard} frames at 30 Hz",
                             windows=windows["all"]["windows"], quiet_windows=windows["quiet"]["windows"],
                             control_windows=windows["common"]["windows"])
        return dict(counts_by_group=counts)
    if name == "magnitude-test":
        return dict(counts_by_group={k: dict(unit=g["unit"], units=g["units"], windows=g["windows"])
                                     for k, g in result["groups"].items()})
    if name == "native-test":
        return dict(counts_by_group={k: dict(unit="fly", flies=result["subjects"], windows=v["windows"])
                                     for k, v in result["sessions"].items()})
    if name in ("consistency-test", "scene-test"):
        counts = dict(unit="video", videos=result["subjects"], dates=len(result["dates"]),
                      tracks=result["tracks"], windows=result["windows"])
        split = "testtrain" if name == "consistency-test" else "usertrain"
        return dict(counts_by_group={split: counts})
    if name == "voltage-test":
        return dict(counts_by_group={k: dict(unit="FlyID", available=g["stats"]["ids"],
                                            ids=g["matched"]["voltage"]["ids"],
                                            pairs=g["matched"]["voltage"]["pairs"], windows=g["yaw"]["windows"])
                                     for k, g in result["groups"].items()})
    if name == "social-test":
        return dict(counts_by_group={k: dict(unit="video", videos=g["videos"], dates=len(g["dates"]),
                                            tracks=g["tracks"], windows=g["windows"],
                                            direction_videos=g["checks"]["main"]["videos"])
                                     for k, g in result["groups"].items()})
    if name == "taper-test":
        return dict(counts_by_group={k: dict(unit=u["unit"], subjects=u["subjects"], windows=u["samples"])
                                     for k, u in result["groups"].items()})
    if name == "kinetics-test":
        return dict(counts_by_group={k: dict(flies=u["subjects"], windows=u["samples"])
                                     for k, u in result["groups"].items()})
    if name in ("persistence-test", "direction-test"):
        groups = {k: v["main"] for k, v in result["groups"].items()}
        return dict(counts_by_group={k: dict(flies=u["flies"], available=u["available"], windows=u["windows"],
                                            sessions=len(u["sessions"])) for k, u in groups.items()})
    if name == "correction-test":
        return dict(unit="spontaneous recording", subjects=len(result["rows"]))
    if name == "gait-contact":
        return dict(unit="gait recording", subjects=len(result["averages"][result["primary"]]["recordings"]))
    rows = [r for r in result["rows"] if r["predictor"] == result["primary"] and r.get("horizon_ms", 150) == 150]
    if name == "stride-test":
        return dict(unit="recording", subjects=len(rows), eligible_for_auc=sum(r["auc"] is not None for r in rows),
                    windows=sum(row["samples"] for row in rows))
    return dict(unit="pair" if name == "travel-test" else "fly", windows=sum(row["samples"] for row in rows))


def motor_result(cohort, recordings):
    """Keep the scorer and renderer paired, importing optional analyses only when requested."""
    from digitalfly import motor_study
    if cohort in MOTOR_REPLAYS:
        folder = recordings
        options = {}
        if cohort == "ball-test":
            from digitalfly import ball_study as study
        elif cohort == "scene-test":
            from digitalfly import scene_study as study
        elif cohort == "serotonin-test":
            from digitalfly import serotonin_study as study
        elif cohort == "quiet-test":
            from digitalfly import quiet_study as study
        elif cohort == "magnitude-test":
            from digitalfly import magnitude_study as study
        elif cohort == "native-test":
            from digitalfly import native_study as study
        elif cohort == "consistency-test":
            from digitalfly import consistency_study as study
        elif cohort == "voltage-test":
            from digitalfly import voltage_study as study
        elif cohort == "social-test":
            from digitalfly import social_study as study
        elif cohort == "taper-test":
            from digitalfly import taper_study as study
        elif cohort == "kinetics-test":
            from digitalfly import kinetics_study as study
        elif cohort == "direction-test":
            from digitalfly import direction_study as study
        elif cohort == "persistence-test":
            from digitalfly import persistence_study as study
        elif cohort == "travel-test":
            from digitalfly import travel_study as study
        elif cohort == "overground-test":
            from digitalfly import overground_study as study
        elif cohort == "gait-contact":
            from digitalfly import gait_contact as study
            folder = recordings.with_name("gait")
        elif cohort == "correction-test":
            from digitalfly import correction_study as study
        elif cohort == "stride-test":
            from digitalfly import stride_study as study
        elif cohort in ("contact-test", "contact-session"):
            from digitalfly import foothold_study as study
            options["repeat"] = cohort == "contact-session"
        else:
            from digitalfly import muscle_study as study
        return study.replay(folder, **options), study.markdown
    if cohort in ("phase-test", "phase-identified", "phase-agreement"):
        from digitalfly import phase
        follow = cohort == "phase-agreement"
        result = (phase.identified(recordings) if cohort == "phase-identified"
                  else phase.score(recordings, phase.freeze(recordings, follow), follow))
        return result, phase.markdown
    if cohort == "joint-test":
        from digitalfly import population
        from digitalfly import forecast_controls as controls
        trials = population.freeze(recordings)
        if panel := controls.current():
            from digitalfly.forecast_descending import joint
            joint(panel, recordings, trials)
        return population.score(recordings, trials), population.markdown
    if cohort in ("frame-test", "frame-development"):
        from digitalfly import frame_study
        dev = cohort == "frame-development"
        return frame_study.score(frame_study.freeze(recordings, dev), dev), frame_study.markdown
    if cohort == "synchronized":
        from digitalfly import synchronized
        return synchronized.score(synchronized.freeze(recordings)), synchronized.markdown
    if cohort == "walks":
        return motor_study.walks(ROOT), motor_study.walk_report
    if cohort == "gait":
        from digitalfly import gait
        return gait.replay(recordings.with_name("gait")), gait.markdown
    return motor_study.timing(recordings, cohort), motor_study.timing_report


def joint_result(args):
    from digitalfly import joint, vnc
    recordings = ROOT / ".cache/recordings"
    if args.analysis == "motor-study":
        result, render = motor_result(args.cohort, recordings)
        result.update(motor_counts(result))
    elif args.analysis == "single-transfer":
        from digitalfly import unseen
        result = unseen.run(recordings, args.development)
    elif args.analysis == "cord-transfer":
        from digitalfly import transfer
        if args.paired and args.run:
            raise ValueError("Simulation controls are only available for the external cohort.")
        result = (transfer.paired_check(joint.read(recordings, i) for i in ("01", "02", "03", "04"))
                  if args.paired else transfer.benchmark(recordings, args.run))
    elif args.analysis == "vnc-paths":
        result = vnc.build(ROOT / ".cache/banc")
        if args.run:
            result.update(vnc.trace(result, args.run))
    elif args.analysis == "joint-calibration":
        result = joint.calibrate(joint.read(recordings, "03"), args.run)
    else:
        pairs = [joint.read(recordings, number) for number in ("01", "02", "03", "04")]
        result = joint.validate(pairs, args.run, recordings if args.external else None)
    if args.analysis == "motor-study":
        return result, render(result)
    if args.analysis == "single-transfer":
        return result, unseen.markdown(result)
    if args.analysis == "cord-transfer":
        return result, transfer.markdown(result)
    return result, joint.markdown(args.analysis, result)


def telemetry_note(args, result):
    if not getattr(args, "run", None) or getattr(args, "command", None) not in (
            "paired-steering", "cord-transfer", "validate-steering", "compare"):
        return ""
    result["telemetry_scope"] = ("Saved simulation readouts are empirical controls. The exported trajectory "
                                 "contains no alternate wiring trials and cannot test a wiring advantage.")
    return "\n"+result["telemetry_scope"]+"\n"


def joint_study(args):
    from digitalfly import forecast_controls as controls
    name = args.analysis
    if name == "motor-study":
        name = args.cohort
    elif name == "single-transfer" and args.development:
        name = "single-development"
    elif name == "cord-transfer" and args.paired:
        name = "cord-paired"
    if name in controls.COHORTS:
        with controls.study(name, draws=args.wiring_draws, seed=args.wiring_seed) as panel:
            result, report = joint_result(args)
            result["wiring"] = panel.finish()
        title, _, original = report.partition("\n")
        report = title+"\n"+controls.markdown(result["wiring"])+"\n## Historical replay\n\n"+original.lstrip()
    elif name in controls.FILTERS_ONLY:
        with controls.study(name) as panel:
            result, report = joint_result(args)
            result["linear_filters"] = panel.linear_comparisons()
        report += controls.filter_markdown(result["linear_filters"])
    elif args.analysis == "motor-study" and name not in controls.NO_WIRING:
        raise ValueError(f"Classify the inputs of {name} before reporting a forecast.")
    else:
        result, report = joint_result(args)
    report += telemetry_note(args, result)
    stem = output_stem(args.analysis, args.out)
    save(stem, result.get("rows", []), {"command": args.analysis, **result})
    write_text(toolkit.with_ending(stem, ".md"), report)
    print(report)


def steering_study(args):
    from digitalfly import steering
    if args.analysis == "calibrate-steering":
        result = steering.calibrate(args.run, args.recording, args.circuit)
        print("Selected", result["best"])
    elif args.analysis == "spike-audit":
        result = steering.spike_audit(args.recording)
    else:
        from digitalfly import forecast_controls as controls
        with controls.study("paired-steering") as panel:
            result = steering.paired_steering(args.recording, args.bilateral, args.run)
            result["linear_filters"] = panel.linear_comparisons()
    scope = telemetry_note(args, result)
    print(result["note"]+scope)
    stem = output_stem(args.analysis, args.out)
    save(stem, result.get("rows", []), {"command": args.analysis, **result})
    text = steering.markdown(args.analysis, result)+scope
    if "linear_filters" in result:
        baseline = controls.filter_markdown(result["linear_filters"])
        print(baseline)
        text += baseline
    write_text(toolkit.with_ending(stem, ".md"), text)


def turning_test(args):
    """Do not fit descriptive models on held-out files on this path."""
    import hashlib
    from digitalfly import compare as cmp
    if len(args.run) != 1 or not args.recording or args.transfer or args.save_recording or args.include_stimulus:
        sys.exit("--calibrate-lag needs one --run and separate --recording test files. "
                 "Omit --transfer, --save-recording and --include-stimulus.")
    readout = args.readout or "DNa02"
    model = cmp.model_recording(args.run[0], readout)
    alternate = cmp.model_recording(args.alternate_run, readout) if args.alternate_run else None
    files = {}

    def load(path):
        with Path(path).open("rb") as handle:
            sha = hashlib.file_digest(handle, "sha256").hexdigest()
        if any(row["sha256"] == sha for row in files.values()) or Path(path).name in files:
            sys.exit("Use distinct recordings with unique names for calibration and testing.")
        if path.endswith(".mat"):
            rec, summary = cmp.rayshubskiy_recording(path, readout, positive_yaw=args.positive_yaw)
        else:
            rec, summary = cmp.load_recording(path, readout), None
        files[rec.source] = {"sha256": sha, "conversion": summary}
        return rec

    development = load(args.calibrate_lag)
    tests = [load(path) for path in args.recording]
    result = cmp.turning_benchmark(model, development, tests, alternate, args.max_lag)
    print(f"Calibrated lag {1000*result['calibrated_lag_s']:.0f} ms on {development.source}. "
          "RMSE in degrees/s, matched target times. Lower is better.")
    print("| Held-out recording | Zero | Offset only | Original | Lag only | No offset at new lag | Symmetric filter | Rayshubskiy-style rate | Alternate run |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    rows = []
    for record in result["tests"]:
        scores = record["scores"]
        cells = [f"{scores[name]['rmse_deg_s']:.3f}" if name in scores else "—"
                 for name in ("zero", "offset_only", "original", "lag_only", "lag_no_offset", "symmetric_filter",
                              "rayshubskiy_filter", "alternate_run")]
        print("| " + " | ".join([record["source"], *cells]) + " |")
        for name, score in scores.items():
            rows.append(dict(recording=record["source"], samples=record["samples"], predictor=name, **score))
    print(result["note"]+telemetry_note(args, result))
    save(output_stem("compare", args.out), rows, {"command": "compare", "turning_test": result,
         "recordings": files, "rotation": "rightward positive, deg/s"})


def compare(args):
    if args.calibrate_lag:
        return turning_test(args)
    if args.alternate_run:
        sys.exit("--alternate-run requires --calibrate-lag.")
    from digitalfly import compare as cmp
    if args.save_recording and len(args.recording) > 1:
        sys.exit("--save-recording converts one recording; give a single --recording with it.")
    models = [cmp.model_recording(run, args.readout) for run in args.run]
    flies, conversions = [], []
    for path in args.recording:
        conversion = None
        if path.endswith(".mat"):
            fly, conversion = cmp.rayshubskiy_recording(path, args.readout or "DNa02", positive_yaw=args.positive_yaw,
                                                        exclude_stimulus=not args.include_stimulus)
            stim = conversion["stimulus"]
            print(f"Converted {conversion['source']}: {conversion['duration_s']:.0f} s, spikes left {conversion['spikes']['left']:,} "
                  f"({conversion['mean_rate_hz']['left']:.1f}/s), right {conversion['spikes']['right']:,} "
                  f"({conversion['mean_rate_hz']['right']:.1f}/s); the file's positive yaw taken as {args.positive_yaw}ward. "
                  f"Stimulus on {conversion['stimulus_fraction']:.1%} of the time; "
                  + (f"{stim['excluded_fraction']:.1%} of the samples left out of the fits (stimulus on, or within "
                     f"{stim['margin_s']:g} s after)." if stim["excluded"] else "stimulus epochs included (--include-stimulus).")
                  + "\n")
            if args.save_recording:
                cmp.save_recording(fly, args.save_recording)
        else:
            fly = cmp.load_recording(path, args.readout or "DNa02")
        flies.append(fly)
        conversions.append(conversion)
    if not models and not flies:
        sys.exit("Give --recording (a fly recording: CSV, NPZ or a Rayshubskiy .mat) and/or --run (an exported run folder).")
    # One fly or run keeps the plain label ("fly", "model"); several are numbered ("fly 1", "fly 2", ...).
    labels = {group: [group] if len(items) <= 1 else [f"{group} {k}" for k in range(1, len(items) + 1)]
              for group, items in (("fly", flies), ("model", models))}
    sources = {}
    for group, items in (("fly", flies), ("model", models)):
        sources.update(zip(labels[group], items or [None]))
    fits = {k: cmp.fit_turning(r, args.max_lag) if r else None for k, r in sources.items()}
    def filter_fit(recording):
        try:
            return cmp.fit_filter(recording, args.max_lag)
        except ValueError:  # too short for a cross-validated filter
            return None
    filters = {k: filter_fit(r) if r else None for k, r in sources.items()}
    rates = {k: cmp.rate_summary(r) if r else None for k, r in sources.items()}
    print("| Source | Readout | Best single lag | Gain at that lag | r² | Linear filter: held-out r² |")
    print("| --- | --- | --- | --- | --- | --- |")
    for label in sources:
        fit, filt = fits[label], filters[label]
        if fit:
            held_out = f"{filt['heldout_r2']:.3f}" if filt else "too short"
            print(f"| {label}: {fit['source']} | {fit['readout']} | {fit['lag_s'] * 1000:.0f} ms | "
                  f"{fit['gain']:.4g} {fit['gain_units']} | {fit['r2']:.3f} | {held_out} |")
    across = {group: cmp.summarize_fits([fits[k] for k in names], [filters[k] for k in names])
              for group, names in labels.items() if len(names) > 1}
    if across:
        print("\n| Across | Recordings | Best single lag: mean ± SD (range) | Gain: mean ± SD | r²: mean ± SD | "
              "Held-out r²: mean ± SD (recordings) |\n| --- | --- | --- | --- | --- | --- |")
        for group, s in across.items():
            gain = f"{mean_sd(s['gain'], '{:.4g}')} {s['gain_units']}" if s["gain"] else s["gain_units"]
            held_out = f"{mean_sd(s['heldout_r2'])} ({s['heldout_r2']['n']})" if s["heldout_r2"] else "too short"
            print(f"| {group} | {s['recordings']} | {mean_sd(s['lag_s'], '{:.0f}', 1000, ' ms', True)} | {gain} | "
                  f"{mean_sd(s['r2'])} | {held_out} |")
    print("\n| Source | Units | Left: mean, median, 99th percentile | Right: mean, median, 99th percentile |\n| --- | --- | --- | --- |")
    for label, summary in rates.items():
        if summary:
            sides = [f"{s['mean']:.3g}, {s['median']:.3g}, {s['p99']:.3g}" if s else "n/a"
                     for s in (summary["left"], summary["right"])]
            print(f"| {label} | {summary['units']} | {sides[0]} | {sides[1]} |")
    result = {"fits": fits, "filters": filters, "rates": rates}
    if args.transfer:
        if len(models) != 1 or not flies:
            raise ValueError("Transfer takes one simulated run and at least one independent recording.")
        result["transfer"] = [cmp.transfer_turning(models[0], fly, args.max_lag) for fly in flies]
        for row in result["transfer"]:
            print(f"Frozen turning fit on {row['test']}: RMSE {row['rmse_deg_s']:.3f} deg/s, "
                  f"zero-turn RMSE {row['zero_turn_rmse_deg_s']:.3f} deg/s. {row['note']}")
            if matched := row.get("matched_filter"):
                print(f"On {matched['samples']} matched windows the single-lag and Rayshubskiy-style rate "
                      f"RMSEs are {matched['single']['rmse_deg_s']:.3f} and "
                      f"{matched['linear']['rmse_deg_s']:.3f} deg/s. {matched['filter']['timing']}")
    if len(flies) > 1:
        result["conversions"] = dict(zip(labels["fly"], conversions))
    else:
        result["conversion"] = conversions[0] if conversions else None
    runs = {}
    for label, run in zip(labels["model"], args.run):
        neural = json.loads((Path(run) / "metadata.json").read_text())["neural"]
        runs[label] = {"path": run, "circuit": neural.get("circuit"), "circuit_sha256": neural.get("circuit_sha256")}
    if len(runs) == 1:
        result["run"] = runs["model"]
    elif runs:
        result["runs"] = runs
    if across:
        result["across"] = across
    if len(flies) == 1 and len(models) == 1:
        result["comparison"] = cmp.compare(flies[0], models[0], args.max_lag)
        c = result["comparison"]
        print(f"\nSame sign: {c['same_sign']}. Model lag − fly lag: {c['lag_difference_s'] * 1000:+.0f} ms. {c['note']}")
    elif flies and models:
        result["comparison"] = cmp.compare_groups([fits[k] for k in labels["fly"]], [fits[k] for k in labels["model"]])
        c = result["comparison"]
        print(f"\nSame sign in every fit: {c['same_sign']}. Mean model lag − mean fly lag: "
              f"{c['lag_difference_s'] * 1000:+.0f} ms. {c['note']}")
    save(output_stem("compare", args.out), [], {"command": "compare", "rotation": "rightward positive, deg/s", **result})


def circuits(args):
    print("| Circuit | Where | Neurons | Connections | Cell types | Seeds | Readout |\n| --- | --- | --- | --- | --- | --- | --- |")
    for c in list_circuits():
        if "error" in c:
            print(f"| {c['name']} | unreadable: {c['error']} | | | | | |")
            continue
        print(f"| {c['name']} | {'committed' if c['committed'] else 'local'} | {c['neurons']:,} | {c['connections']:,} | "
              f"{c['cell_types']:,} | {', '.join(c['seeds'])} | {', '.join(c['readout_types']) or '—'} |")


def _run_folder(text) -> Path:
    path = Path(text)
    if not (path / "metadata.json").is_file():
        raise FileNotFoundError(f"{text} is not a saved run folder (it has no metadata.json).")
    return path


def nwb(args):
    from digitalfly import nwb as nwb_export
    run = _run_folder(args.run)
    path = nwb_export.export_run(run, Path(args.out) if args.out else None)
    problems = nwb_export.validate(path)
    print(f"Wrote {shown(path)} ({path.stat().st_size / 1e6:.2f} MB).")
    if problems:
        sys.exit("pynwb's validator reported:\n" + "\n".join(problems))
    print("pynwb's validator found no problems.")


def manifest(args):
    from digitalfly import provenance
    print(json.dumps(provenance.run_manifest(_run_folder(args.run)), indent=2))


def methods(args):
    from digitalfly import provenance
    runs = [_run_folder(r) for r in args.runs]
    if len(runs) == 1:
        print(provenance.run_methods(runs[0]))
        return
    manifests = [provenance.run_manifest(r, hash_files=False) for r in runs]
    conditions = {}
    for run in runs:
        meta = json.loads((run / "metadata.json").read_text())
        if (meta.get("trial") or {}).get("condition") is not None:
            conditions[meta["run_id"]] = str(meta["trial"]["condition"])
    print(provenance.comparison_paragraph(manifests, conditions or None))


# ---------------------------------------------------------------------------------------------------------------------
# The connectivity explorer (digitalfly.explore): the whole brain ("brain", the prepared archive) or any circuit.

def explored(name, args, result, rows, graph):
    report = {"command": name, **result, "graph_provenance": graph.provenance}
    save(output_stem(name, args.out), rows, report, [] if graph.key == explore.BRAIN else [graph.key])


def sign(value):
    return {1: "+", -1: "−"}.get(int(value), "0")


def partners(args):
    graph = explore.load_graph(args.graph)
    result = explore.partners(graph, args.query, args.direction, args.group, args.side, args.threshold, args.limit,
                              args.other_transmitters)
    q = result["query_neurons"]
    relative = graph.relative  # relative weights (format 4): summed weight in place of synapses
    amount = (lambda r: f"{r['weight']:.4g}") if relative else (lambda r: f"{r['synapses']:,}")
    column = "Weight" if relative else "Synapses"
    total = (f"weight {result['total_weight']:.4g}" if relative else f"{result['total_synapses']:,} synapses")
    kept = "every connection (relative weights)" if relative else f"connections ≥ {args.threshold} synapses"
    print(f"{args.direction.capitalize()} partners of {', '.join(result['query'])} ({q['count']} "
          f"{'nodes' if relative else 'neurons'}, "
          f"{q['left']} left / {q['right']} right) in {graph.title}, {kept}: "
          f"{total} from {result['groups']:,} {args.group.replace('_', ' ')}s.\n")
    if args.group == "cell_type":
        print(f"| Cell type | Super class | Transmitter | Partners (L/R) | {column} | Fraction | Sign |\n| --- | --- | --- | --- | --- | --- | --- |")
        for r in result["rows"]:
            print(f"| {r['cell_type']} | {r['super_class']} | {r['transmitter']} | {r['partners']} ({r['left']}/{r['right']}) | "
                  f"{amount(r)} | {r['fraction']:.3f} | {sign(r['sign'])} |")
    else:
        print(f"| Neuron | Cell type | Side | Transmitter | {column} | Fraction | Sign |\n| --- | --- | --- | --- | --- | --- | --- |")
        for r in result["rows"]:
            print(f"| {r['id']} | {r['cell_type']} | {r['side']} | {r['transmitter']} | {amount(r)} | "
                  f"{r['fraction']:.3f} | {sign(r['sign'])} |")
    print(f"\n{result['rule']}")
    explored("partners", args, result, [{k: v for k, v in r.items() if k != "in_running_circuit"} for r in result["rows"]],
             graph)


def route(args):
    graph = explore.load_graph(args.graph)
    result = explore.paths(graph, args.source, args.target, args.mode, args.level, args.threshold, args.limit,
                           args.hops, args.source_side, args.target_side, args.other_transmitters)
    print(f"{args.mode.capitalize()} {args.level.replace('_', '-')} paths from {', '.join(result['source'])} to "
          f"{', '.join(result['target'])} in {graph.title} ("
          + ("every connection, relative weights" if graph.relative else f"connections ≥ {args.threshold} synapses") + "):\n")
    if not result["paths"]:
        print(f"No path within {args.hops} steps.")
    print("| Path | Steps | Strength | Net sign |\n| --- | --- | --- | --- |")
    rows = []
    for p in result["paths"]:
        text = " → ".join(f"{n['cell_type']} {n['id']} ({n['side']})" for n in p["neurons"]) if args.level == "neuron" \
            else " → ".join(p["cell_types"])
        print(f"| {text} | {p['steps']} | {p['strength']:.4g} | {sign(p['net_sign'])} |")
        rows.append({"path": text, "steps": p["steps"], "strength": p["strength"], "net_sign": p["net_sign"],
                     **({"weights": " ".join(f"{e['weight']:.6g}" for e in p["edges"])} if graph.relative else
                        {"synapses": " ".join(str(e["synapses"]) for e in p["edges"])})})
    print(f"\n{result['rule']}")
    explored("route", args, result, rows, graph)


def influence(args):
    graph = explore.load_graph(args.graph)
    result = explore.influence(graph, args.query, args.direction, args.group, args.side, args.threshold, args.limit,
                               not args.unsigned, args.other_transmitters)
    m = result["model"]
    what = "of stimulating" if args.direction == "from" else "on"
    print(f"Steady-state influence {what} {', '.join(result['query'])} ({result['query_neurons']} neurons) in "
          f"{graph.title}: λ = {m['lambda']:.4g} ({m['scale_rule']}), {m['solver']}, relative residual "
          f"{m['relative_residual']:.1e}; {result['neurons_reached']:,} neurons with nonzero influence.\n")
    if args.group == "cell_type":
        print("| Cell type | Super class | Influence | log10 | Left | Right | Neurons reached |\n| --- | --- | --- | --- | --- | --- | --- |")
        for r in result["rows"]:
            print(f"| {r['cell_type']} | {r['super_class']} | {r['influence']:+.4g} | {r['log10']:.2f} | {r['left']:+.3g} | "
                  f"{r['right']:+.3g} | {r['reached']}/{r['neurons']} |")
    else:
        print("| Neuron | Cell type | Side | Influence | log10 |\n| --- | --- | --- | --- | --- |")
        for r in result["rows"]:
            print(f"| {r['id']} | {r['cell_type']} | {r['side']} | {r['influence']:+.4g} | {r['log10']:.2f} |")
    print(f"\n{result['rule']}")
    explored("influence", args, result, [{k: v for k, v in r.items() if k != "in_running_circuit"} for r in result["rows"]],
             graph)


def neuroglancer(args):
    groups = [{"label": t, "cell_type": t} for t in args.cell_type]
    if args.ids:
        groups.append({"label": "neurons", "ids": [i.strip() for i in args.ids.split(",") if i.strip()]})
    if not groups and not args.circuit:
        sys.exit("Give --cell-type, --ids or --circuit.")
    request = explore.NeuroglancerRequest(graph=args.graph, groups=groups, circuit=args.circuit, limit=args.limit,
                                          title=args.title)
    result = explore.neuroglancer_request(request)
    for g in result["groups"]:
        print(f"{g['label']}: {g['neurons']} neurons ({g['color']})")
    if result["truncated"]:
        print(f"Only the first {args.limit} neurons are in the link (--limit).")
    print(f"\n{result['url']}\n\n{result['note']}")
    if args.out:
        stem = output_stem("neuroglancer", args.out)
        toolkit.with_ending(stem, ".json").write_text(json.dumps(result["state"], indent=1))
        print(f"\nSaved the Neuroglancer state to {shown(stem)}.json (paste it into Neuroglancer's JSON state editor).")


def add_explore_commands(commands):
    p = commands.add_parser("partners", help="Upstream or downstream partners of cell types or neurons")
    p.add_argument("--query", required=True, help="Cell types and/or FlyWire root IDs, comma-separated")
    p.add_argument("--direction", choices=["upstream", "downstream"], default="upstream")
    p.add_argument("--group", choices=["cell_type", "neuron"], default="cell_type")
    p.add_argument("--side", choices=["both", "left", "right"], default="both", help="Only the query's neurons on this side")
    p.add_argument("--limit", type=int, default=30)
    p.set_defaults(handler=partners)
    r = commands.add_parser("route", help="Strongest or shortest paths between cell types or neurons (exact, Dijkstra)")
    r.add_argument("--source", required=True)
    r.add_argument("--target", required=True)
    r.add_argument("--mode", choices=["strongest", "shortest"], default="strongest")
    r.add_argument("--level", choices=["cell_type", "neuron"], default="cell_type")
    r.add_argument("--hops", type=int, default=10, help="Longest path, in steps (default 10)")
    r.add_argument("--limit", type=int, default=10)
    r.add_argument("--source-side", choices=["both", "left", "right"], default="both")
    r.add_argument("--target-side", choices=["both", "left", "right"], default="both")
    r.set_defaults(handler=route)
    i = commands.add_parser("influence", help="Steady-state influence (BANC-style linear model) from or onto a query")
    i.add_argument("--query", required=True, help="Cell types and/or FlyWire root IDs, comma-separated")
    i.add_argument("--direction", choices=["from", "onto"], default="from",
                   help="from: what stimulating the query reaches; onto: what reaches the query")
    i.add_argument("--group", choices=["cell_type", "neuron"], default="cell_type")
    i.add_argument("--side", choices=["both", "left", "right"], default="both")
    i.add_argument("--unsigned", action="store_true", help="Count every connection as excitatory")
    i.add_argument("--limit", type=int, default=30)
    i.set_defaults(handler=influence)
    n = commands.add_parser("neuroglancer", help="A Neuroglancer link for cell types, neurons or a whole circuit")
    n.add_argument("--cell-type", action="append", default=[], help="A cell type to show (repeatable; one colour each)")
    n.add_argument("--ids", help="FlyWire root IDs, comma-separated")
    n.add_argument("--circuit", help="Show every neuron of this circuit (its seeds in their own colour)")
    n.add_argument("--title", default="Connectarium selection")
    n.add_argument("--limit", type=int, default=5000, help="At most this many neurons in the link (default 5000)")
    n.add_argument("--out", help="Also save the Neuroglancer state as JSON")
    n.set_defaults(handler=neuroglancer)
    for sub in (p, r, i, n):
        sub.add_argument("--graph", default=explore.BRAIN,
                         help='"brain" (default: the whole FlyWire v783 brain, from the prepared archive) or a circuit name')
    for sub in (p, r, i):
        sub.add_argument("--threshold", type=int, default=5, help="Keep connections of at least this many synapses (default 5)")
        sub.add_argument("--other-transmitters", choices=["excluded", "excitatory"], default="excluded",
                         help="Sign of dopamine, serotonin, octopamine and unknown transmitters (default: excluded, 0)")
        sub.add_argument("--out", help="Output file stem (.csv and .json are written)")


# ---------------------------------------------------------------------------------------------------------------------
# Assumption sensitivity (`robustness`) and the readout table (`readouts`), from digitalfly.robustness:
#   scripts/toolkit.py readouts                                   # "What the circuits compute": DNa02 R − L at 0.6 s
#   scripts/toolkit.py robustness --set circuit=fafb783-steering  # bias conclusions over sign rule, threshold, dynamics
#   scripts/toolkit.py robustness --vary circuit=fafb783-dna02,fafb783-dna02-balanced --vary seed=1,2,3 --analyses bias,reach

def assumption_axes(pairs):
    """--vary for robustness: as for trials (a JSON list of objects or null is one axis: readout_weights=[null,{…}]);
    names are ConnectomeParameters fields with or without the prefix, or seed."""
    return {key.removeprefix(PREFIX): found if isinstance(found, list) else [found] for key, found in axes(pairs).items()}


def cell(value):
    return "—" if value is None else f"{value:+.3f}" if isinstance(value, float) else str(value)


def robustness(args):
    from digitalfly import robustness as rb
    base, grid = parameters(args.set), assumption_axes(args.vary) or rb.DEFAULT_AXES
    analyses = [a.strip() for a in args.analyses.split(",") if a.strip()]
    if set(analyses) - set(rb.ANALYSES) or not analyses:
        sys.exit(f"Choose --analyses from {', '.join(rb.ANALYSES)}.")
    if args.resume and not args.out:
        sys.exit("--resume needs --out naming the earlier output.")
    settings = {"tolerance": args.tolerance}
    if args.ms:
        settings.update(ms=args.ms, average_ms=args.average_ms)
    if "reach" in analyses:
        settings.update(reach_seeds=numbers(args.reach_seeds, int), reach_duration_s=args.reach_duration)
    variants = rb.variants(base, grid, seed=args.seed)
    stem = output_stem("robustness", args.out)
    log = TrialLog(stem, args.resume)
    hashes = [rb.variant_hash(v, analyses, settings) for v in variants]
    todo = [k for k, h in enumerate(hashes) if h not in log.saved]
    print(f"Evaluating {len(todo)} of {len(variants)} variants ({', '.join(analyses)}) on {args.workers} worker(s); "
          f"finished variants go to {shown(log.jsonl)} …", flush=True)

    def finished(index, row):
        log.add({**row, "variant": todo[index]})
        print(f"Variant {todo[index]} " + (f"failed: {row['error']}" if row["error"] else "done"), flush=True)
    new = dict(zip(todo, rb.run([variants[k] for k in todo], analyses, workers=args.workers, on_result=finished, **settings)))
    rows = [{**(new[k] if k in new else log.saved[h]), "variant": k} for k, h in enumerate(hashes)]
    names = list(grid)
    columns = []
    if "bias" in analyses:
        columns += [("equal_input_turn", "Equal input"), ("turn_target_right", "Target right (0.3 / 0.7)"),
                    ("turn_target_left", "Target left (0.7 / 0.3)"), ("mirror_asymmetry", "Mirror asymmetry")]
    if "readouts" in analyses:
        columns += [(f"turn_at_{b:g}", rb.target_label(b)) for b in rb.BEARINGS]
    if "reach" in analyses:
        columns += [("reached", "Reached"), ("first_turns_toward", "First turn toward")]
    print(f"\nCircuit {base.circuit} unless varied. Turn commands (positive = rightward); variant 0 is the baseline.\n")
    print("| # | " + " | ".join(names + [label for _, label in columns]) + " |")
    print("|" + " --- |" * (len(names) + len(columns) + 1))
    for row in rows:
        settings_cells = [str(row.get(n)) for n in names]
        if row["error"]:
            print(f"| {row['variant']} | " + " | ".join(settings_cells) + f" | failed: {row['error']} |")
            continue
        values = []
        for key, _ in columns:
            if key == "reached":
                values.append(f"{row['reached']}/{row['reach_trials']}")
            elif key == "first_turns_toward":
                values.append(f"{row['first_turns_toward']}/{row['lateral_trials']}")
            elif key == "mirror_asymmetry" and row.get(key) is not None:
                values.append(f"{row[key]:.3f}")
            else:
                values.append(cell(row.get(key)))
        print(f"| {row['variant']} | " + " | ".join(settings_cells + values) + " |")
    result = rb.report(rows, names, base=base.model_dump(), grid=grid, analyses=analyses, settings=settings)
    print("\n| Conclusion | Baseline | Same in | Differs in |\n| --- | --- | --- | --- |")
    for item in result["survival"]:
        differs = ", ".join(f"#{k}" for k in item["differs_in"]) or "—"
        if item["differs_only_with"]:
            differs += " (exactly the variants with " + ", ".join(f"{a}={v}" for a, v in item["differs_only_with"].items()) + ")"
        print(f"| {item['description']} | {item['baseline']} | {item['holds']}/{item['variants']} | {differs} |")
    print(f"\nA turn within ±{args.tolerance:g} counts as none. {rb.SCOPE}")
    circuits = list(dict.fromkeys(v["parameters"].circuit for v in variants))
    save(stem, rows, result, circuits)
    if result["errors"]:
        sys.exit(f"{result['errors']} of {len(rows)} variants failed (see the error column); they are left out of the "
                 "comparison. Rerun with --resume and the same --out to retry only those.")


def readouts(args):
    from digitalfly import robustness as rb
    p = parameters(args.set)
    table = rb.readout_table(p, numbers(args.bearings), args.distance, ms=args.ms, average_ms=args.average_ms,
                             seed=args.seed, tolerance=args.tolerance)
    types = table["readout_types"]
    print(f"Circuit {p.circuit}, {p.dynamics} dynamics. Open loop: the fly held at the origin, the target held still "
          f"{args.distance:g} mm away, geometric sensor; activity after {args.ms} ms"
          + (f" (averaged over the last {args.average_ms} ms)" if args.average_ms else "") + ". Positive = rightward.\n")
    print("| Target | Sensor left / right | " + " | ".join(f"{t} R − L" for t in types) + " | Turn command | Turn command means |")
    print("|" + " --- |" * (len(types) + 4))
    for row in table["rows"]:
        means = row["direction"].capitalize() + {True: ", toward", False: ", away", None: ""}[row["toward"]]
        print(f"| {row['target']} | {row['sensor_left']:.3f} / {row['sensor_right']:.3f} | "
              + " | ".join(f"{row['right_minus_left'][t]:+.3f}" for t in types) + f" | {row['turn']:+.3f} | {means} |")
    rows = [{**{k: v for k, v in r.items() if k != "right_minus_left"},
             **{f"{t} right_minus_left": r["right_minus_left"][t] for t in types}} for r in table["rows"]]
    save(output_stem("readouts", args.out), rows, {"command": "readouts", "parameters": p.model_dump(), **table}, [p.circuit])


def add_assumption_commands(commands):
    r = commands.add_parser("robustness", help="Rerun bias, readout and reach analyses across modelling assumptions")
    r.add_argument("--vary", action="append", default=[],
                   help="KEY=V1,V2: one assumption axis (repeatable); default: other_transmitters × synapse_threshold × dynamics")
    r.add_argument("--analyses", default="bias", help="Comma-separated: bias, readouts, reach (default bias)")
    r.add_argument("--tolerance", type=float, default=.01, help="Turn commands within ±this count as no turn")
    r.add_argument("--ms", type=int, default=0, help="Clamp length for every open-loop analysis (default: as published)")
    r.add_argument("--average-ms", type=int, default=0, help="With --ms: average over this final window")
    r.add_argument("--seed", type=int, default=0, help="Seed of the open-loop analyses unless seed is an axis")
    r.add_argument("--reach-seeds", default="1-3", help="Seeds of the reach trials (toy body, ±45° and ±90° at 12 mm)")
    r.add_argument("--reach-duration", type=float, default=5.0, help="Simulated seconds per reach trial (default 5)")
    r.add_argument("--workers", type=int, default=1, help="Parallel processes, one variant each (default 1)")
    r.add_argument("--resume", action="store_true", help="Skip variants already saved without an error in --out's .jsonl")
    r.set_defaults(handler=robustness)
    o = commands.add_parser("readouts", help="Readout R − L and turn command for a target held at fixed bearings")
    o.add_argument("--bearings", default="45,90,0,-45,-90", help="Target bearings, degrees; positive = left")
    o.add_argument("--distance", type=float, default=12.0, help="Target distance, mm (default 12)")
    o.add_argument("--ms", type=int, default=600, help="Milliseconds of held input before reading (default 600)")
    o.add_argument("--average-ms", type=int, default=0, help="Average over this final window (spiking)")
    o.add_argument("--seed", type=int, default=0)
    o.add_argument("--tolerance", type=float, default=.01, help="Turn commands within ±this mean no turn")
    o.set_defaults(handler=readouts)
    for sub in (r, o):
        sub.add_argument("--set", action="append", default=[], help="KEY=VALUE ConnectomeParameters setting (repeatable)")
        sub.add_argument("--out", help="Output file stem (.csv and .json are written)")


# Shuffled-wiring comparisons (digitalfly.nulls): the measured circuit against null (rewired) versions of it.
#   scripts/toolkit.py nulls --set circuit=fafb783-steering --families degree,cell-type --draws 100 --workers 2
#   scripts/toolkit.py nulls --families all --draws 5 --modes both --score my_scores.py:score
#   scripts/toolkit.py nulls --set circuit=fafb783-whole-brain --families degree --draws 1 --check-only

HEADLINE = ("turn_target_right", "turn_target_left", "equal_input_turn", "steering_contrast", "toward_both",
            "mirror_asymmetry", "readout_activity_equal")


def null_report_markdown(base, comparison, draws, scores, open_score=None, turns=True) -> str:
    def number(v, fmt="{:+.3f}"):
        return "—" if v is None else fmt.format(v)
    families = comparison["families"]
    modes = list(dict.fromkeys(f["mode"] for f in families))
    lines = [f"Circuit {base.circuit}, {base.dynamics} dynamics: the measured wiring against {draws} null draws per "
             f"family, scored in {' and '.join(modes)} mode." + (" Positive turn = rightward." if turns else "") + "\n",
             *([f"Open-loop score (engineered drive, no body): {open_score}.\n"] if open_score else []),
             "| Family | Draws | Claims kept in | Violated | Pairs kept from the measured wiring | In-strength change, "
             "median (largest) | Out-strength change, median (largest) | Groups left measured |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for f in families:
        if f["mode"] != modes[0]:
            continue  # the same draws in every mode
        ok = f["draws"] - f["errors"]
        violated = ", ".join(f"{k} ({v})" for k, v in f["violated"].items()) or "—"
        change = {side: f"{number(c['median_of_medians'], '{:.0%}')} ({number(c['largest'], '{:.0%}')})"
                  for side, c in f["strength_change"].items()}
        lines.append(f"| {f['family']} | {ok}" + (f" ({f['errors']} failed)" if f["errors"] else "")
                     + f" | {ok - f['draws_with_violations']}/{ok} | {violated} | "
                     + number(f["pairs_retained_mean"], "{:.1%}") + f" | {change['in']} | {change['out']} | "
                     f"{f['groups_restored']} |")
    same = [f for f in families if f.get("draws_same_as_measured") is not None and f["mode"] == modes[0]]
    if same:  # relative weights (format 4): draws that kept the measured wiring could not test it
        lines += ["", "Relative weights: in-strength and out-strength are summed weights. Draws identical to the measured "
                      "wiring (nothing could be moved, as in a complete graph): "
                      + "; ".join(f"{f['family']} {f['draws_same_as_measured']}" for f in same) + "."]
    fits = [f for f in families if f.get("strength_fit") and f["mode"] == modes[0]]
    if fits:  # relative weights: how closely each family kept every node's strength (approximate, never claimed)
        lines += ["", "**How closely each family kept the strengths** (in-strength, relative error over nodes; Pearson and "
                      "Spearman correlation of measured and drawn in-strength over the draws). Only what a family claims "
                      "is kept exactly.\n",
                  "| Family | Largest error, median of draws (worst) | Median error, median of draws | Pearson r, median "
                  "(smallest) | Spearman, smallest |", "| --- | --- | --- | --- | --- |"]
        for f in fits:
            c = f["strength_fit"]["in"]
            lines.append(f"| {f['family']} | {number(c['largest_error_median'], '{:.1%}')} "
                         f"({number(c['largest_error_max'], '{:.1%}')}) | {number(c['median_error_median'], '{:.1%}')} | "
                         f"{number(c['pearson_median'], '{:.4f}')} ({number(c['pearson_min'], '{:.4f}')}) | "
                         f"{number(c['spearman_min'], '{:.4f}')} |")
    lengths = [f for f in families if f.get("lengths") and f["mode"] == modes[0]]
    if lengths:  # node positions: how far each family moved the connection lengths
        lines += ["", "**Connection lengths** (from node positions, mm): the Kolmogorov-Smirnov distance between the "
                      "measured and the drawn length distributions, and the drawn mean length.\n",
                  "| Family | KS distance, median (largest) | Mean length, median of draws |", "| --- | --- | --- |"]
        for f in lengths:
            g = f["lengths"]
            lines.append(f"| {f['family']} | {number(g['ks_median'], '{:.3f}')} ({number(g['ks_max'], '{:.3f}')}) | "
                         f"{number(g['mean_length_mm_median'], '{:.1f}')} mm |")
    tuned = [f for f in families if f.get("retune")]
    if tuned:
        rule = comparison["retune_rule"]
        lines += ["", f"Re-tuned mode (engineered): each draw's global gain set so that the {rule['statistic']} matches "
                      f"the measured circuit's ({rule['search']}).\n",
                  "| Family | Re-tuned global gain: median (range) | Not reached |", "| --- | --- | --- |"]
        for f in tuned:
            r = f["retune"]
            lines.append(f"| {f['family']} | {number(r['median_global_gain'], '{:.3g}')} ({number(r['min_global_gain'], '{:.3g}')}"
                         f" to {number(r['max_global_gain'], '{:.3g}')}) | {r['not_reached']} |")
    real = (comparison["real"] or {}).get("scores") or {}
    names = [n for n in HEADLINE if n in real] + [n for n in real if "." in n] if scores else []
    def note(name):
        if name in comparison["score_notes"]:
            return comparison["score_notes"][name]
        for prefix, text in (("open_loop.activity.", "open-loop mean activity of {} (with the manipulations, if any)"),
                             ("open_loop.change.", "change in the open-loop mean activity of {} that the manipulations "
                                                   "make")):
            if name.startswith(prefix):
                return text.format(name.removeprefix(prefix))
        return "user score"
    for name in names:
        lines += ["", f"**{name}**: {note(name)}. Measured: {number(real.get(name))}.\n",
                  "| Family | " + ("Mode | " if len(modes) > 1 else "") + "Null mean ± SD | Null 2.5–97.5% | "
                  "Measured percentile | Effect size | p (two-sided) |",
                  "| --- | " + ("--- | " if len(modes) > 1 else "") + "--- | --- | --- | --- | --- |"]
        for f in sorted(families, key=lambda f: [g["family"] for g in families].index(f["family"])):
            s = f["scores"].get(name) or {}
            q = s.get("quantiles") or {}
            lines.append(f"| {f['family']} | " + (f"{f['mode']} | " if len(modes) > 1 else "")
                         + f"{number(s.get('mean'))} ± {number(s.get('sd'), '{:.3f}')} | "
                         f"{number(q.get('0.025'))} to {number(q.get('0.975'))} | {number(s.get('percentile'), '{:.1f}')} | "
                         f"{number(s.get('effect_size'), '{:+.2f}')} | {number(s.get('p_two_sided'), '{:.3f}')} |")
    split = comparison["wiring_vs_weight_placement"]
    if split and names:
        relative = any("wiring_keeping_in_degree_per_weight_bin" in parts for by in split.values() for parts in by.values())
        lines += ["", "**Wiring versus weight placement** (Bertamini et al. 2026), reported separately and never summed. "
                      + ("Weight placement: the weights null (topology fixed, relative weights moved). Wiring: the degree "
                         "null (partners moved, each connection keeps its weight) and the strength null (the same, within "
                         "equal-count weight bins, keeping every node's number of inputs per bin; input weight moves).\n"
                         if relative else
                         "Weight placement: the weights null (topology fixed, synapse counts moved). Wiring: the degree "
                         "null (partners moved, each connection keeps its synapse count) and the strength null (the same, "
                         "keeping every neuron's input synapses too).\n"),
                  "| Score | Mode | Part | Null mean | Effect size | p (two-sided) |", "| --- | --- | --- | --- | --- | --- |"]
        for mode, by_score in split.items():
            for name in names:
                for part, stats in by_score[name].items():
                    lines.append(f"| {name} | {mode} | {part.replace('_', ' ')} ({stats['family']}) | "
                                 f"{number(stats['mean'])} | {number(stats['effect_size'], '{:+.2f}')} | "
                                 f"{number(stats['p_two_sided'], '{:.3f}')} |")
    if len(modes) > 1:
        flips = [d for d in comparison["mode_disagreements"] if d["score"] in names]
        lines += ["", "**Fixed and re-tuned modes disagree in sign** (measured − null mean) for: "
                  + ("; ".join(f"{d['family']} {d['score']} ({d['fixed_effect']:+.3f} fixed, {d['retuned_effect']:+.3f} "
                               f"re-tuned)" for d in flips) if flips else "no headline score.")]
    lines.append(f"\nEffect size = (measured − null mean) / null SD; p = empirical, two-sided, with the +1 correction. "
                 f"{comparison['scope']}")
    return "\n".join(lines)


def open_score(args):
    """The declarative open-loop score from --open-measure, --open-drive and the --open- manipulations, or None."""
    from digitalfly import nulls as nl
    named = args.open_drive or args.open_silence or args.open_scale or args.open_activate
    if not args.open_measure:
        if named:
            sys.exit("The open-loop score measures cell types: add --open-measure TYPE (repeatable).")
        return None
    changes = [{"name": n, "side": s, "mode": "silence"} for n, s in map(_target, args.open_silence)]
    for flag, mode, values in (("--open-activate", "activate", args.open_activate), ("--open-scale", "scale", args.open_scale)):
        changes += [{"name": n, "side": s, "mode": mode, "value": v} for n, s, v in (_valued(t, flag) for t in values)]
    return nl.open_loop_score(args.open_measure, [_valued(t, "--open-drive") for t in args.open_drive], changes,
                              args.open_ms, args.open_average_ms)


# An edited brain (digitalfly.edits) is a what-if, so its reports never call it the measured wiring.
EDITED_WORDS = (("the measured wiring", "the edited brain"), ("measured wiring", "edited brain's wiring"),
                ("the measured circuit's", "the edited brain's"), ("the measured circuit", "the edited brain"),
                ("the measured one", "the edited brain"), ("measured and rewired", "edited and rewired"),
                ("measured − null", "edited − null"), ("Measured percentile", "Edited-brain percentile"),
                ("Measured:", "Edited brain:"), ("Measured", "Edited brain"),
                ("from the measured", "from the edited brain's"), ("measured and the drawn", "edited brain's and the drawn"))


def as_edited(text: str) -> str:
    for old, new in EDITED_WORDS:
        text = text.replace(old, new)
    return text


def nulls(args):
    from digitalfly import nulls as nl
    from digitalfly.neural.connectome import edit_summary, load_circuit, structure_label
    base = open_parameters(args)
    edited = load_circuit(base.circuit).edit
    words = as_edited if edited else (lambda text: text)
    names = nl.families(args.families)
    spec = open_score(args)
    builtin = not (args.no_builtin or args.check_only)
    if builtin and spec is not None and getattr(load_circuit(base.circuit), "body", "fly") != "fly":
        builtin = False  # a circuit without a body has no turn command: its open-loop score stands alone
        print(f"The {base.circuit} circuit has no body, so the built-in turn scores are left out and the open-loop "
              "score is used alone.")
    scores = ([] if not builtin else ["builtin"]) + ([] if args.check_only or spec is None else [spec]) \
        + ([] if args.check_only else args.score)
    if args.resume and not args.out:
        sys.exit("--resume needs --out naming the earlier output.")
    if args.save and len(names) * args.draws > 20:
        sys.exit("--save writes every draw into data/circuits/local/; keep it to 20 draws or fewer in all.")
    modes = list(nl.MODES) if args.modes == "both" else [m.strip() for m in args.modes.split(",") if m.strip()]
    modes = ["fixed"] if args.check_only else modes  # nothing is scored, so nothing is re-tuned
    specs = nl.plan(base, names, args.draws, args.seed, scores, args.multi_edges, args.score_seed, args.save, modes)
    stem = output_stem("nulls", args.out)
    log = TrialLog(stem, args.resume)
    todo = [s for s in specs if s["hash"] not in log.saved]
    print(words(f"Scoring {len(todo)} of {len(specs)} wirings of {base.circuit} (the measured one and {args.draws} draws "
                f"of {', '.join(names)}, {' and '.join(modes)}) on {args.workers} worker(s); finished rows go to "
                f"{shown(log.jsonl)} …"), flush=True)

    done = [0]

    def finished(index, row):
        log.add(row)
        if row["error"]:
            print(f"{row['family']} draw {row['draw']} ({row['mode']}) failed: {row['error']}", file=sys.stderr, flush=True)
        done[0] += 1
        if args.progress:
            print(f"@progress {done[0] / max(1, len(todo)):.3f}", flush=True)
    new = nl.run(base, workers=args.workers, on_result=finished, skip=set(log.saved), specs=specs)
    rows = [n if n is not None else log.saved[s["hash"]] for n, s in zip(new, specs)]
    comparison = nl.compare(rows)
    text = words(null_report_markdown(base, comparison, args.draws, bool(scores),
                                      nl.describe_open_loop_score(spec) if spec is not None and not args.check_only
                                      else None, turns="builtin" in scores))
    if edited:  # the report's own scope and labels say what the circuit is
        comparison["scope"] = as_edited(comparison["scope"])
        text = f"{structure_label(load_circuit(base.circuit))[:1].upper()}{structure_label(load_circuit(base.circuit))[1:]}.\n\n" + text
    from digitalfly.neural.connectome import fit_state
    state = fit_state(load_circuit(base.circuit), base)  # a fitted brain: which of its states every wiring ran in
    if state is not None:
        text = f"{state['text']}\n\n" + text
    print("\n" + text)
    examples = {}
    data = nl.load_circuit(base.circuit)
    for name in names:  # the full preservation report of each family's first draw
        examples[name] = nl.preservation(data, nl.draw(data, name, args.seed, base, args.multi_edges), base)
    write_text(toolkit.with_ending(stem, ".md"), text + "\n")
    stats = [{"family": f["family"], "mode": f["mode"], "score": k, **{x: y for x, y in s.items() if x != "quantiles"},
              **{f"q{q}": v for q, v in (s.get("quantiles") or {}).items()}}
             for f in comparison["families"] for k, s in f["scores"].items()]
    if stats:
        write_csv(stem.with_name(stem.name + "-statistics.csv"), stats)
    errors = sum(bool(r.get("error")) for r in rows)
    save(stem, [{k: v for k, v in r.items() if k != "preservation"} for r in rows],
         {"command": "nulls", "parameters": base.model_dump(), "families": names, "draws": args.draws, "seed": args.seed,
          "multi_edges": args.multi_edges, "modes": modes, "scores": scores, "score_seed": args.score_seed, "errors": errors,
          "comparison": comparison, "first_draw_preservation": examples,
          **({"edited": edit_summary(edited), "labels": {"structure": structure_label(data)}} if edited else {}),
          **({"fitted_state": state} if state is not None else {}),
          "rows": [{k: v for k, v in r.items() if k != "preservation"} for r in rows]}, [base.circuit])
    print(f"Also saved {shown(stem)}.md" + (f" and {shown(stem)}-statistics.csv" if stats else "")
          + f"; per-draw preservation reports are in {shown(log.jsonl)}.")
    if errors:
        sys.exit(f"{errors} of {len(rows)} wirings failed (see the error column); they are left out of the statistics. "
                 "Rerun with --resume and the same --out to retry only those.")


def add_nulls_command(commands):
    n = commands.add_parser("nulls", help="Score the measured circuit against null (rewired) versions of its wiring")
    n.add_argument("--set", action="append", default=[], help="KEY=VALUE ConnectomeParameters setting (repeatable)")
    n.add_argument("--families", default="base",
                   help="Comma-separated null families, 'base' (default: the eight without -sign) or 'all' (the "
                        "sixteen). strength-sa (relative weights) and geometry (node positions) are named one by one")
    n.add_argument("--draws", type=int, default=100, help="Draws per family (default 100)")
    n.add_argument("--seed", type=int, default=0, help="Seed of the first draw; draw k uses seed + k (default 0)")
    n.add_argument("--score", action="append", default=[], help="path/to/file.py:function, a score of your own (repeatable)")
    n.add_argument("--no-builtin", action="store_true", help="Only the --score functions, not the built-in bias scores")
    n.add_argument("--score-seed", type=int, default=0, help="Seed of the open-loop analyses (spiking dynamics)")
    n.add_argument("--multi-edges", choices=["repair", "keep"], default="repair",
                   help="repair (default): remove self-loops and repeated pairs by swaps; keep: leave them")
    n.add_argument("--modes", default="fixed",
                   help="fixed (default: the same parameters for every wiring), retuned (each draw's global gain re-set "
                        "to the measured circuit's operating point; rate dynamics), or both")
    n.add_argument("--check-only", action="store_true", help="Make the draws and their preservation reports, score nothing")
    n.add_argument("--save", action="store_true", help="Also write every draw into data/circuits/local/ (at most 20)")
    n.add_argument("--workers", type=int, default=1, help="Parallel processes, one wiring each (default 1)")
    n.add_argument("--resume", action="store_true", help="Skip wirings already saved without an error in --out's .jsonl")
    n.add_argument("--out", help="Output file stem (.json, .csv, .md and .jsonl are written)")
    n.add_argument("--suggested", action="store_true",
                   help="Start from the circuit's suggested parameters (engineered starting values, if it has any)")
    n.add_argument("--progress", action="store_true", help="Print @progress lines as wirings finish (for the app)")
    o = n.add_argument_group("open-loop score", "A score that needs no code: drive cell types, optionally manipulate "
                             "others, and score the mean activity of the measured types. Works with or without a body; "
                             "without a body the built-in turn scores are left out.")
    o.add_argument("--open-measure", action="append", default=[], help="Cell type whose mean activity is a score (repeatable)")
    o.add_argument("--open-drive", action="append", default=[],
                   help="TYPE=VALUE or TYPE@left=VALUE: sensor-style input 0-1 (repeatable)")
    o.add_argument("--open-silence", action="append", default=[], help="TYPE or TYPE@left|right to silence (repeatable)")
    o.add_argument("--open-activate", action="append", default=[], help="TYPE=VALUE: clamped rate 0-1 (rate) or Hz (spiking)")
    o.add_argument("--open-scale", action="append", default=[], help="TYPE=VALUE: output × VALUE (0-2)")
    o.add_argument("--open-ms", type=int, default=500, help="Milliseconds of each open-loop run (default 500)")
    o.add_argument("--open-average-ms", type=int, default=100, help="Average over this final window (default 100)")
    n.set_defaults(handler=nulls)


# Validation scorecard (digitalfly/scorecard.py): published perturbation → behavior results, scored per model.
#   scripts/toolkit.py scorecard --model engineered
#   scripts/toolkit.py scorecard --circuit fafb783-dna02 --circuit fafb783-steering --set dynamics=spiking
#   scripts/toolkit.py scorecard --all --engine flygym --workers 4
#   scripts/toolkit.py scorecard --list                            # the tests, their sources and rules

COMMITTED = ("fafb783-dna02", "fafb783-steering", "fafb783-dna02-balanced", "fafb783-steering-balanced")


def scorecard(args):
    from digitalfly import scorecard as sc
    if args.list:
        for test in sc.definitions():
            print(f"{test['id']}: {test['title']}\n  Source: {test['source']['citation']} (doi:{test['source']['doi']})\n"
                  f"  Finding: {test['source']['finding']}\n  Manipulation: {test['manipulation']}\n"
                  f"  Measure: {test['measure']}\n  Rule: {test['rule']}\n")
        return
    fixed = {k.removeprefix(PREFIX): v for k, v in settings(args.set).items()}
    dynamics = fixed.pop("dynamics", "rate")
    circuits = list(COMMITTED) if args.all else list(args.circuit)
    if "circuit" in fixed:
        circuits.append(fixed.pop("circuit"))
    if args.model == "engineered" and (circuits or fixed) and not args.all:
        sys.exit("The engineered model has no circuit or connectome settings; leave out --circuit and --set.")
    targets = ([sc.Target("engineered")] if args.model == "engineered" or args.all else []) + [
        sc.Target("connectome", circuit=c, dynamics=dynamics, settings=fixed) for c in dict.fromkeys(circuits)]
    if not targets:
        targets = [sc.Target("connectome", dynamics=dynamics, settings=fixed)]
    tests = [t for t in (args.tests or "").split(",") if t] or None
    if tests == ["none"]:  # with --plugin-tests: only the plugin tests
        tests = []
    plugin_tests = [t for t in (args.plugin_tests or "").split(",") if t] or None
    seeds = numbers(args.seeds, int) if args.seeds else None
    total = len(targets)
    cards = []
    for k, target in enumerate(targets):
        def progress(done, count, k=k):
            if args.progress:
                print(f"@progress {(k + done / count) / total:.3f}", flush=True)
        card = sc.run(target, engine=args.engine, seeds=seeds, duration_s=args.duration, workers=args.workers,
                      tests=tests, on_progress=progress, plugins=plugin_tests)
        card["provenance"] = toolkit.provenance([target.parameters().circuit] if target.model == "connectome" else [])
        if not args.progress:
            print(sc.markdown(card) + "\n")
        stem = output_stem(f"scorecard-{card['key']}", args.out if total == 1 else None)
        toolkit.with_ending(stem, ".json").write_text(json.dumps(card, indent=1, default=str))
        write_csv(toolkit.with_ending(stem, ".csv"), card["trials"])
        # Partial cards and cards with plugin tests never replace the app's latest (default) scorecard.
        published = None if args.no_publish or tests is not None or plugin_tests else sc.publish(card, args.publish_dir)
        if not args.progress:
            print(f"Saved {shown(stem)}.json and .csv" + (f"; latest for the app: {shown(published)}" if published else
                                                          " (not published to the app: --tests, --plugin-tests or "
                                                          "--no-publish)"))
        cards.append({"key": card["key"], "label": card["model"]["label"], "summary": card["summary"]["text"]})
    if args.progress:  # background jobs read the last line as the result
        print(json.dumps({"scorecards": cards}), flush=True)


def add_scorecard_command(commands):
    s = commands.add_parser("scorecard", help="Score a model against published perturbation → behavior results")
    s.add_argument("--model", choices=["connectome", "engineered"], default="connectome")
    s.add_argument("--circuit", action="append", default=[], help="Circuit to score (repeatable; default fafb783-dna02)")
    s.add_argument("--all", action="store_true", help="The engineered model and the four committed circuits")
    s.add_argument("--set", action="append", default=[],
                   help="KEY=VALUE ConnectomeParameters setting, e.g. dynamics=spiking (repeatable)")
    s.add_argument("--engine", choices=["toy", "flygym"], default="toy")
    s.add_argument("--seeds", help="Seeds, e.g. 1-3 (default 1-3 on the toy body, 1-2 on FlyGym)")
    s.add_argument("--duration", type=float, help="Simulated seconds per trial (default 3 toy, 2 FlyGym)")
    s.add_argument("--tests", help="Comma-separated test ids, or none (default all; a partial scorecard is not published)")
    s.add_argument("--workers", type=int, default=1, help="Parallel processes (default 1)")
    s.add_argument("--out", help="Output file stem for one model (.json and .csv); default runs/toolkit/")
    s.add_argument("--no-publish", action="store_true", help="Do not replace the app's latest scorecard for the model")
    s.add_argument("--publish-dir", help="Folder of the app's latest scorecards (default runs/scorecards)")
    s.add_argument("--plugin-tests", help="Also run tests from installed plugins: plugin:test names, comma-separated, "
                                          "or all (the card is then not published to the app)")
    s.add_argument("--progress", action="store_true", help="Print @progress lines and a final JSON line (for the app)")
    s.add_argument("--list", action="store_true", help="List the tests, their sources and rules, and exit")
    s.set_defaults(handler=scorecard)
# ---------------------------------------------------------------------------------------------------------------------
# Plugins (digitalfly.plugins): list them, compute their metrics on saved runs, and run their commands.

def plugin_list(args):
    from digitalfly import plugins
    listing = plugins.describe()
    if args.json:
        print(json.dumps(listing, indent=1))
        return
    if not listing["enabled"]:
        print("Plugins are turned off (DIGITALFLY_PLUGINS=0).")
    if not listing["plugins"]:
        print(f"No plugins installed (entry point group {plugins.GROUP}; see docs/PLUGINS.md).")
    for item in listing["plugins"]:
        print(f"{item['name']} {item['version'] or ''} ({item['distribution'] or 'unknown distribution'}): "
              f"{item['status']}" + (f": {item['error']}" if item["error"] else ""))
        for kind, entries in item["contributions"].items():
            for entry in entries:
                print(f"  {kind}: {item['name']}:{entry['name']}  {entry['title']}")


def metrics(args):
    from digitalfly import plugins
    names = [n for n in (args.metric or "").split(",") if n] or None
    report = {"runs": [plugins.run_metrics(_run_folder(run), names) for run in args.runs]}
    for result in report["runs"]:
        print(f"\n{result['run']}")
        if not result["metrics"]:
            print("  No plugin metrics are installed.")
        for m in result["metrics"]:
            print(f"  {m['metric']}: " + (f"error: {m['error']}" if m.get("error") else
                                          f"{json.dumps(m['value'])} {m['unit']}".rstrip()))
    rows = [{"run": r["run"], **{m["metric"]: json.dumps(m["value"]) if isinstance(m["value"], dict) else m["value"]
                                 for m in r["metrics"]}} for r in report["runs"]]
    save(output_stem("metrics", args.out), rows, {"command": "metrics", **report})


def add_plugin_commands(commands):
    i = commands.add_parser("plugins", help="List installed plugins and what they contribute")
    i.add_argument("--json", action="store_true", help="Print the listing as JSON")
    i.set_defaults(handler=plugin_list)
    m = commands.add_parser("metrics", help="Compute installed plugins' metrics on saved runs")
    m.add_argument("runs", nargs="+", help="Saved run folders (runs/<id>)")
    m.add_argument("--metric", help="Only these plugin:metric names, comma-separated (default: every installed metric)")
    m.add_argument("--out", help="Output file stem (.json and .csv are written)")
    m.set_defaults(handler=metrics)
    from digitalfly import plugins
    for item, command in plugins.commands():
        # Always "plugin:command", so a plugin can never replace or shadow a built-in command.
        c = commands.add_parser(f"{item.name}:{command.name}", help=f"{command.help} (plugin {item.name} {item.version})")
        if command.add_arguments:
            command.add_arguments(c)
        c.set_defaults(handler=command.run)

# ---------------------------------------------------------------------------------------- open-loop experiments
# The body-free "perturb X, measure Y" for any circuit, imported animals without a body included (docs/CONNECTOMES.md).

def _target(text: str) -> tuple[str, str]:
    """TYPE or TYPE@left / TYPE@right: a cell type and the side it applies to."""
    name, at, side = text.rpartition("@")
    if at and side in ("left", "right", "both"):
        return name.strip(), side
    return text.strip(), "both"


def _valued(text: str, flag: str) -> tuple[str, str, float]:
    target, sep, raw = text.rpartition("=")
    if not sep or not target:
        sys.exit(f"Use {flag} TYPE=VALUE (or TYPE@left=VALUE), not {text!r}.")
    try:
        return (*_target(target), float(raw))
    except ValueError:
        sys.exit(f"{flag} {text!r}: {raw!r} is not a number.")


def open_parameters(args) -> ConnectomeParameters:
    """--set settings, starting from the circuit's suggested parameters with --suggested (labelled engineered), or
    from a fitted brain's fitted parameters with --fitted (labelled fitted)."""
    chosen = {k.removeprefix(PREFIX): v for k, v in settings(args.set).items()}
    if getattr(args, "fitted", False):
        from digitalfly import fit
        fitted, _ = fit.as_fitted(chosen.get("circuit", ConnectomeParameters().circuit))
        print(f"The brain as fitted (fitted to targets, not measured): {json.dumps(fitted)}")
        return ConnectomeParameters.model_validate({**fitted, **chosen})
    if args.suggested:
        from digitalfly.neural.connectome import load_circuit
        brain = load_circuit(chosen.get("circuit", ConnectomeParameters().circuit))
        fit = brain.provenance.get("fit")
        if isinstance(fit, dict) and fit.get("standing"):  # never a silent half-fitted brain
            sys.exit(f"The {brain.key} brain is fitted and has fitted output multipliers, which the suggested parameters "
                     "do not carry, so a run from them would be only half fitted. Run it as fitted (--fitted), or leave "
                     "out --suggested and set the parameters yourself to run it with its fitted signs only.")
        suggested = brain.defaults.get("suggested_parameters")
        if not suggested:
            sys.exit("This circuit suggests no starting parameters; set them with --set.")
        print(f"Suggested starting parameters (engineered, not fitted): {json.dumps(suggested)}")
        chosen = {**suggested, **chosen}
    return ConnectomeParameters.model_validate(chosen)


def open_manipulations(args) -> list[dict]:
    items = [{"name": n, "side": s, "mode": "silence"} for n, s in map(_target, args.silence)]
    for flag, mode, values in (("--activate", "activate", args.activate), ("--scale", "scale", args.scale)):
        items += [{"name": n, "side": s, "mode": mode, "value": v} for n, s, v in (_valued(t, flag) for t in values)]
    return items


def _side_text(item):
    return "" if item.get("side", "both") == "both" else f" ({item['side']})"


def open_standing(args, p: ConnectomeParameters) -> list[dict] | None:
    """A fitted brain's output multipliers with --fitted (applied in every run), or none."""
    if not getattr(args, "fitted", False):
        return None
    from digitalfly import fit
    standing = fit.as_fitted(p.circuit)[1]
    if standing:
        print("Fitted output multipliers, in every run: " + ", ".join(f"{s['name']} ×{s['value']:.4g}" for s in standing))
    return standing or None


def open_loop(args):
    p = open_parameters(args)
    drive = [_valued(t, "--drive") for t in args.drive]
    result = toolkit.open_loop(p, open_manipulations(args), drive, args.measure or None, args.ms, args.average_ms,
                               args.seed, standing=open_standing(args, p))
    done = "; ".join(f"{i['cell_type']}{_side_text(i)} {i['effect']}" for i in result["interventions"]) or "none"
    driven = ", ".join(f"{n}{_side_text({'side': s})} at {v:g}" for n, s, v in drive) or "none"
    lines = [f"Circuit {result['circuit']} ({result['species']}), {result['dynamics']} dynamics, open loop, "
             f"{result['ms']} ms, mean of the last {result['average_ms']} ms. Drive: {driven}. Manipulations: {done}.\n",
             "| Cell type | Neurons (L/R) | Without | With | Change | Change L | Change R |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in result["rows"][:args.top]:
        flag = " (driven)" if r["driven"] else " (manipulated)" if r["manipulated_type"] else ""
        sides = " | ".join("—" if r[f"change_{s}"] is None else f"{r[f'change_{s}']:+.4f}" for s in ("left", "right"))
        lines.append(f"| {r['cell_type']}{flag} | {r['neurons']} ({r['left']}/{r['right']}) | {r['baseline']:.4f} | "
                     f"{r['manipulated']:.4f} | {r['change']:+.4f} | {sides} |")
    if len(result["rows"]) > args.top:
        lines.append(f"\nThe first {args.top} of {len(result['rows'])} rows; all are in the JSON and CSV.")
    lines.append(f"\nUnits: {result['units']}. Signs: {result['labels']['signs']}. {result['note']}")
    print("\n".join(lines))
    stem = output_stem("open-loop", args.out)
    write_text(toolkit.with_ending(stem, ".md"), "\n".join(lines) + "\n")
    save(stem, result["rows"], {"command": "open-loop", "parameters": p.model_dump(), **result}, [p.circuit])


def open_loop_gains(args):
    p = open_parameters(args)
    drive = [_valued(t, "--drive") for t in args.drive]
    try:
        gains = [float(g) for g in args.gains.split(",")] if args.gains else None
    except ValueError:
        sys.exit("--gains takes numbers separated by commas, such as 0.0005,0.001,0.002.")
    def progress(done, total):
        if args.progress:
            print(f"@progress {done / total:.3f}", flush=True)
    result = toolkit.open_loop_gains(p, open_manipulations(args), drive, args.measure or None, gains, args.ms,
                                     args.average_ms, args.seed, on_progress=progress)
    done = "; ".join(f"{i['cell_type']}{_side_text(i)} {i['effect']}" for i in result["interventions"]) or "none"
    driven = ", ".join(f"{n}{_side_text({'side': s})} at {v:g}" for n, s, v in drive) or "none"
    lines = [f"Circuit {result['circuit']} ({result['species']}), open loop at {len(result['gains'])} global gains, "
             f"{result['ms']} ms, mean of the last {result['average_ms']} ms. Drive: {driven}. Manipulations: {done}. "
             f"The experiment's own gain is {result['gain']:g}.\n"]
    table = [{"cell_type": r["cell_type"], "driven": r["driven"], "manipulated_type": r["manipulated_type"], "gain": g,
              "baseline": b, "manipulated": m, "change": m - b}
             for r in result["rows"] for g, b, m in zip(result["gains"], r["baseline"], r["manipulated"])]
    for r in result["rows"][:args.top]:
        flag = " (driven)" if r["driven"] else " (manipulated)" if r["manipulated_type"] else ""
        lines += [f"**{r['cell_type']}**{flag}\n", "| Gain | Without | With | Change |", "| --- | --- | --- | --- |",
                  *(f"| {g:.4g}{' (own)' if g == result['gain'] else ''} | {b:.4f} | {m:.4f} | {m - b:+.4f} |"
                    for g, b, m in zip(result["gains"], r["baseline"], r["manipulated"])), ""]
    if len(result["rows"]) > args.top:
        lines.append(f"The first {args.top} of {len(result['rows'])} types. All are in the JSON and CSV.")
    lines.append(f"Units are {result['units']}. Signs are {result['labels']['signs']}. {result['note']}")
    print("\n".join(lines))
    stem = output_stem("open-loop-gains", args.out)
    write_text(toolkit.with_ending(stem, ".md"), "\n".join(lines) + "\n")
    save(stem, table, {"command": "open-loop-gains", "parameters": p.model_dump(), **result}, [p.circuit])


def open_loop_scan(args):
    p = open_parameters(args)
    if (args.value is None) != (args.mode == "silence"):
        sys.exit("--mode scale and --mode activate need --value; silencing takes none.")
    drive = [_valued(t, "--drive") for t in args.drive]
    def progress(done, total):
        if args.progress:
            print(f"@progress {done / max(1, total):.3f}", flush=True)
    scan = toolkit.open_loop_scan(p, args.target, drive, args.mode, args.value or 0., args.side, args.type or None,
                                  args.workers, args.ms, args.average_ms, args.seed, on_progress=progress,
                                  standing=open_standing(args, p))
    lines = [f"Circuit {scan['circuit']} ({scan['species']}), {scan['dynamics']} dynamics, open loop: each of "
             f"{scan['types_scanned']} cell types {args.mode}d in turn; target {', '.join(scan['target'])} at "
             f"{scan['baseline_target_activity']:.4f} without manipulation.\n",
             "| Cell type | Neurons (L/R) | Target activity | Change |", "| --- | --- | --- | --- |"]
    for r in scan["rows"][:args.top]:
        result = f"{r['target_activity']:.4f} | {r['change']:+.4f}" if r["error"] is None else f"failed: {r['error']} | —"
        lines.append(f"| {r['cell_type']}{' (driven)' if r['driven'] else ''} | {r['neurons']} ({r['left']}/{r['right']}) "
                     f"| {result} |")
    if len(scan["rows"]) > args.top:
        lines.append(f"\nThe first {args.top} of {len(scan['rows'])} rows; all are in the JSON and CSV.")
    lines.append(f"\n{scan['note']}")
    print("\n".join(lines))
    stem = output_stem("open-loop-scan", args.out)
    write_text(toolkit.with_ending(stem, ".md"), "\n".join(lines) + "\n")
    save(stem, scan["rows"], {"command": "open-loop-scan", "parameters": p.model_dump(), **scan}, [p.circuit])
    if scan["errors"]:
        sys.exit(f"{scan['errors']} of {scan['types_scanned']} cell types failed (see the error column); the others are saved.")


AT_FORM = 'Use --at "TIME:ACTION TYPE", such as --at "200:silence KC", --at "200:scale KC@left=0.5" or --at "350:release KC"'


def at_event(text: str) -> dict:
    """--at "TIME:ACTION TYPE[@left|right][=VALUE]": one switch of a trace's timetable."""
    time, colon, rest = text.partition(":")
    action, _, target = rest.strip().partition(" ")
    if not colon or not target.strip():
        sys.exit(f"{AT_FORM}, not {text!r}.")
    digits = time.strip().removesuffix("ms").strip()
    if not re.fullmatch(r"[0-9]{1,9}", digits):  # ASCII digits only: int() would also read other scripts' digits
        sys.exit(f"--at {text!r}: {time.strip()!r} is not a whole number of milliseconds. {AT_FORM}.")
    at = int(digits)
    if action in toolkit.TRACE_VALUED:
        name, side, value = _valued(target, f"--at {time}:{action}")
        return {"at_ms": at, "action": action, "cell_type": name, "side": side, "value": value}
    name, side = _target(target)
    return {"at_ms": at, "action": action, "cell_type": name, "side": side}


def trace_events(args) -> list[dict]:
    events = []
    if args.events:
        try:
            loaded = json.loads(Path(args.events).read_text())
        except (OSError, ValueError) as exc:
            sys.exit(f"--events {args.events}: cannot read it as JSON ({exc}).")
        loaded = loaded.get("events") if isinstance(loaded, dict) else loaded
        if not isinstance(loaded, list):
            sys.exit("--events takes a JSON list of switches, or an object with an \"events\" list.")
        events += loaded
    return events + [at_event(t) for t in args.at]


def open_loop_trace(args):
    p = open_parameters(args)
    twice = sorted({m for m in args.measure if args.measure.count(m) > 1})
    if twice:
        sys.exit(f"List each measured part once ({', '.join(twice)} is given twice with --measure).")
    drive = [_valued(t, "--drive") for t in args.drive]
    events = trace_events(args)

    def progress(done, total):
        if args.progress:
            print(f"@progress {done / max(1, total):.3f}", flush=True)
    from digitalfly.probes import Probe, Uncertainty
    result = toolkit.open_loop_trace(p, open_manipulations(args), drive, args.measure or None, args.ms,
                                     args.average_ms, args.seed, events, args.record_every,
                                     standing=open_standing(args, p), significant=9, on_progress=progress,
                                     probe=Probe.model_validate_json(args.probe) if args.probe else None,
                                     uncertainty=Uncertainty.model_validate_json(args.uncertainty)
                                     if args.uncertainty else None)
    done = "; ".join(f"{i['cell_type']}{_side_text(i)} {i['effect']}" for i in result["interventions"]) or "none"
    driven = ", ".join(f"{n}{_side_text({'side': s})} at {v:g}" for n, s, v in drive) or "none"
    lines = [f"Circuit {result['circuit']} ({result['species']}), {result['dynamics']} dynamics, open loop over time, "
             f"{result['ms']} ms recorded every {result['record_every_ms']} ms ({result['samples']} samples of "
             f"{result['types_measured']} cell types). Drive from 0 ms: {driven}. Changes from 0 ms: {done}.\n"]
    if args.uncertainty:
        lines.append(result["labels"]["uncertainty"])
    if args.probe:
        lines.append(result["labels"]["probe"])
    if result["events"]:
        lines += ["| Time | Switch | Neurons | What it replaces, ends or keeps |", "| --- | --- | --- | --- |"]
        for e in result["events"]:
            lines.append(f"| {e['at_ms']} ms | {e['text']} | {e['neurons']} | {e.get('effect') or '—'} |")
        lines.append("")
    lines += [f"At the end, the mean over the last {result['average_ms']} ms, without and with the changes.\n",
              "| Cell type | Neurons (L/R) | Without | With | Change | Change L | Change R |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in result["rows"][:args.top]:
        flag = " (driven)" if r["driven"] else " (manipulated)" if r["manipulated_type"] else ""
        sides = " | ".join("—" if r[f"change_{s}"] is None else f"{r[f'change_{s}']:+.4f}" for s in ("left", "right"))
        lines.append(f"| {r['cell_type']}{flag} | {r['neurons']} ({r['left']}/{r['right']}) | {r['baseline']:.4f} | "
                     f"{r['manipulated']:.4f} | {r['change']:+.4f} | {sides} |")
    if len(result["rows"]) > args.top:
        lines.append(f"\nThe first {args.top} of {len(result['rows'])} rows. All are in the JSON.")
    lines.append(f"\nThe series over time are in the JSON (trace) and the CSV ({args.csv} form), to nine significant "
                 f"digits. Units are {result['units']}. Signs are {result['labels']['signs']}. {result['note']}")
    print("\n".join(lines))
    stem = output_stem("open-loop-trace", args.out)
    write_text(toolkit.with_ending(stem, ".md"), "\n".join(lines) + "\n")
    report = {"command": "open-loop-trace", "parameters": p.model_dump(), **result,
              "provenance": toolkit.provenance([p.circuit])}
    write_text(toolkit.with_ending(stem, ".json"), json.dumps(report, separators=(",", ":"), default=str))
    write_csv(toolkit.with_ending(stem, ".csv"), toolkit.trace_csv_rows(result, args.csv))
    print(f"\nSaved {shown(stem)}.json and {shown(stem)}.csv")


def sign_coverage(args):
    result = toolkit.sign_coverage(args.circuit, args.threshold)
    if "weights" in result:  # relative weights (format 4): summed weight, never counted as synapses
        print(f"Circuit {result['circuit']} ({result['species']}): what has a sign under the file's own rule, every "
              f"connection, by presynaptic super class. Weights are relative ({result['weights']['quantity']}).\n")
        print("| Super class | Nodes signed | Connections signed | Weight signed | Excitatory | Inhibitory |\n"
              "| --- | --- | --- | --- | --- | --- |")
        for r in result["rows"]:
            frac = f" ({r['weight_fraction']:.0%})" if r["weight"] else ""
            print(f"| {r['super_class']} | {r['neurons_signed']:,} of {r['neurons']:,} | {r['connections_signed']:,} of "
                  f"{r['connections']:,} | {r['weight_signed']:.4g} of {r['weight']:.4g}{frac} | "
                  f"{r['weight_excitatory']:.4g} | {r['weight_inhibitory']:.4g} |")
        print(f"\nSigns: {result['sign_rule'].get('rule')}\n{result['note']}")
        save(output_stem("sign-coverage", args.out), result["rows"], {"command": "sign-coverage", **result}, [args.circuit])
        return
    print(f"Circuit {result['circuit']} ({result['species']}): what has a sign under the file's own rule, connections "
          f"of at least {result['synapse_threshold']} synapses, by presynaptic super class.\n")
    print("| Super class | Neurons signed | Connections signed | Synapses signed | Excitatory | Inhibitory |\n"
          "| --- | --- | --- | --- | --- | --- |")

    def part(r, k):
        return f"{r[k + '_signed']:,} of {r[k]:,}" + (f" ({r[k + '_fraction']:.0%})" if r[k] else "")
    for r in result["rows"]:
        print(f"| {r['super_class']} | {part(r, 'neurons')} | {part(r, 'connections')} | {part(r, 'synapses')} | "
              f"{r['synapses_excitatory']:,} | {r['synapses_inhibitory']:,} |")
    print("\n" + "; ".join(f"{nt} {v['neurons']:,} neurons, sign {v['sign']}" for nt, v in result["transmitters"].items()))
    print(f"\nSigns: {result['sign_rule'].get('rule', 'the fly rule')}\n{result['note']}")
    save(output_stem("sign-coverage", args.out), result["rows"], {"command": "sign-coverage", **result}, [args.circuit])


def add_open_loop_commands(commands):
    c = commands.add_parser("sign-coverage", help="Share of neurons, connections and synapses with a sign under a "
                                                  "circuit's own rule, by super class (reads the file only)")
    c.add_argument("circuit", help="A circuit name (scripts/toolkit.py circuits lists them)")
    c.add_argument("--threshold", type=int, default=1, help="Count connections of at least this many synapses (default 1)")
    c.add_argument("--out", help="Output file stem (.csv and .json are written)")
    c.set_defaults(handler=sign_coverage)
    o = commands.add_parser("open-loop", help="Drive and manipulate cell types with no body; measure mean activity "
                                              "against the unmanipulated run (any circuit, any animal)")
    o.add_argument("--silence", action="append", default=[], help="TYPE or TYPE@left|right to silence (repeatable)")
    o.add_argument("--activate", action="append", default=[], help="TYPE=VALUE: clamped rate 0-1 (rate) or Hz (spiking)")
    o.add_argument("--scale", action="append", default=[], help="TYPE=VALUE: output × VALUE (0-2)")
    o.add_argument("--measure", action="append", default=[], help="Cell type to report (repeatable; default every type)")
    o.set_defaults(handler=open_loop)
    g = commands.add_parser("open-loop-gains", help="The same open-loop experiment at other global gains, to see "
                                                    "whether what it found depends on that engineered setting")
    g.add_argument("--silence", action="append", default=[], help="TYPE or TYPE@left|right to silence (repeatable)")
    g.add_argument("--activate", action="append", default=[], help="TYPE=VALUE: clamped rate 0-1")
    g.add_argument("--scale", action="append", default=[], help="TYPE=VALUE: output × VALUE (0-2)")
    g.add_argument("--measure", action="append", default=[], help="Cell type to report (repeatable; default every type)")
    g.add_argument("--gains", help="Gains separated by commas (default nine, from a quarter of the experiment's own to "
                                   "four times it). The experiment's own is always among them")
    g.add_argument("--progress", action="store_true", help="Print @progress lines as gains finish (for the app)")
    g.set_defaults(handler=open_loop_gains)
    s = commands.add_parser("open-loop-scan", help="Manipulate each cell type in turn with no body and rank the change "
                                                   "in the target types' mean activity")
    s.add_argument("--target", action="append", required=True, help="Cell type to measure (repeatable)")
    s.add_argument("--mode", choices=["silence", "scale", "activate"], default="silence")
    s.add_argument("--value", type=float, help="The scale factor or activation for --mode scale or activate")
    s.add_argument("--side", choices=["both", "left", "right"], default="both")
    s.add_argument("--type", action="append", default=[], help="Only scan these cell types (repeatable)")
    s.add_argument("--workers", type=int, default=1, help="Parallel processes (default 1)")
    s.add_argument("--progress", action="store_true", help="Print @progress lines as cell types finish (for the app)")
    s.set_defaults(handler=open_loop_scan)
    t = commands.add_parser("open-loop-trace", help="Open loop over time: each part's activity through the run, with "
                                                    "switches at chosen times (--at), against the run without the "
                                                    "manipulations")
    t.add_argument("--uncertainty", help="Inline JSON with seed, spread and optional unknown_excitatory_probability")
    t.add_argument("--probe", help="Inline JSON: kind (cut, gap or patch), source, target, strength")
    t.add_argument("--silence", action="append", default=[], help="TYPE or TYPE@left|right to silence from 0 ms")
    t.add_argument("--activate", action="append", default=[], help="TYPE=VALUE from 0 ms: clamped rate 0-1 (rate) "
                                                                   "or Hz (spiking)")
    t.add_argument("--scale", action="append", default=[], help="TYPE=VALUE from 0 ms: output × VALUE (0-2)")
    t.add_argument("--measure", action="append", default=[], help="Cell type to record (repeatable; default every "
                                                                  "type, within the size cap)")
    t.add_argument("--at", action="append", default=[], metavar='"TIME:ACTION TYPE"',
                   help="A switch from TIME ms (repeatable): silence TYPE, scale TYPE=V, activate TYPE=V, release TYPE "
                        "(ends its manipulation), drive TYPE=V or stop-drive TYPE; TYPE@left or @right for one side")
    t.add_argument("--events", help="A JSON file of events [{at_ms, action, cell_type, side, value}], before the --at "
                                    "ones")
    t.add_argument("--record-every", type=int, help="Record every this many ms (default: about 250 samples a run, "
                                                    "within the cap of 50,000 numbers)")
    t.add_argument("--progress", action="store_true", help="Print @progress lines as the runs advance (for the app)")
    t.add_argument("--csv", choices=["long", "wide"], default="long",
                   help="CSV form: long, one row per time, part and side (default), or wide, one row per time")
    t.set_defaults(handler=open_loop_trace)
    for sub in (o, g, s, t):
        sub.add_argument("--set", action="append", default=[], help="KEY=VALUE ConnectomeParameters setting (repeatable)")
        sub.add_argument("--suggested", action="store_true",
                         help="Start from the circuit's suggested parameters (engineered starting values, if it has any)")
        if sub is not g:  # a fitted brain's gain was chosen by its fit
            sub.add_argument("--fitted", action="store_true",
                             help="Run a fitted brain as fitted: its fitted gains and output multipliers (digitalfly.fit)")
        sub.add_argument("--drive", action="append", default=[],
                         help="TYPE=VALUE or TYPE@left=VALUE: sensor-style input 0-1 to a cell type (repeatable)")
        sub.add_argument("--ms", type=int, default=500, help="Milliseconds of the run (default 500)")
        sub.add_argument("--average-ms", type=int, default=100, help="Average over this final window (default 100)")
        sub.add_argument("--seed", type=int, default=0)
        sub.add_argument("--top", type=int, default=25, help="Rows to print (all are saved)")
        sub.add_argument("--out", help="Output file stem (.csv and .json are written)")
# ---------------------------------------------------------------------------------------------------------------------
# Edited brains (digitalfly.edits): a changed copy of a circuit, a what-if and never measured wiring.

class _Ordered(argparse.Action):
    """Keep every operation flag in the order given, across flags."""
    def __call__(self, parser, namespace, values, option_string=None):
        items = list(getattr(namespace, "operations", None) or [])
        items.append((self.dest, values))
        namespace.operations = items


def _edit_parts(text: str, parent: str, flag: str) -> dict:
    """TYPE, TYPE@left|right, or set:NAME (a set saved on the Parts page, by name or id) with an optional @side."""
    target, side = _target(text)
    if target.startswith("set:"):
        from digitalfly.data import partsets
        wanted = target[4:].strip()
        found = [s for s in partsets.list_sets() if s["id"] == wanted] or \
            [s for s in partsets.list_sets(parent) if s["name"].casefold() == wanted.casefold()]
        if not found:
            sys.exit(f"{flag} {text!r}: there is no saved set named {wanted!r} for {parent}.")
        return {"set": found[0]["id"], "side": side}
    if not target:
        sys.exit(f"{flag} {text!r} names no part.")
    return {"types": [target], "side": side}


def _edit_between(text: str, parent: str, flag: str, valued: bool) -> dict:
    """PRE>POST, PRE>POST=VALUE, each with an optional ;same-side or ;crossing."""
    body, _, pairs = text.partition(";")
    pairs = pairs.strip() or "all"
    if pairs not in ("all", "same-side", "crossing"):
        sys.exit(f"{flag} {text!r}: the pairs after ; are same-side or crossing.")
    number = None
    if valued:
        body, sep, raw = body.rpartition("=")
        try:
            number = float(raw) if sep else None
        except ValueError:
            number = None
        if number is None:
            sys.exit(f"Use {flag} PRE>POST=VALUE, not {text!r}.")
    pre, sep, post = body.partition(">")
    if not sep or not pre.strip() or not post.strip():
        sys.exit(f"Use {flag} PRE>POST (a part, a > and a part), not {text!r}.")
    item = {"pre": _edit_parts(pre.strip(), parent, flag), "post": _edit_parts(post.strip(), parent, flag),
            "pairs": pairs}
    return item, number


def edit_operations(items, parent: str) -> list[dict]:
    out = []
    for flag, text in items or []:
        if flag == "cut":
            out.append({"op": "cut", **_edit_between(text, parent, "--cut", False)[0]})
        elif flag in ("scale", "add"):
            item, number = _edit_between(text, parent, f"--{flag}", True)
            out.append({"op": flag, **item, ("factor" if flag == "scale" else "amount"): number})
        elif flag == "remove":
            out.append({"op": "remove", "parts": _edit_parts(text, parent, "--remove")})
        elif flag == "sign":
            target, sep, word = text.rpartition("=")
            if not sep or word.strip() not in ("excitatory", "inhibitory", "unknown"):
                sys.exit(f"Use --sign TYPE=excitatory|inhibitory|unknown, not {text!r}.")
            out.append({"op": "sign", "parts": _edit_parts(target, parent, "--sign"), "sign": word.strip()})
        elif flag == "op":
            try:
                out.append(json.loads(text))
            except json.JSONDecodeError as exc:
                sys.exit(f"--op {text!r} is not JSON: {exc}.")
        elif flag == "ops_file":
            try:
                loaded = json.loads(Path(text).read_text())
            except (OSError, json.JSONDecodeError) as exc:
                sys.exit(f"--ops-file {text}: {exc}")
            out += loaded if isinstance(loaded, list) else loaded.get("operations", [])
    return out


def _amount_text(value, relative):
    return f"{value:,.4g}" if relative else f"{int(round(value)):,}"


def edit_markdown(report: dict, saved: dict | None) -> str:
    relative = report["parent"]["relative"]
    w = report["words"]
    t = report["totals"]
    lines = [f"# {report['title']}\n",
             f"Parent: {report['parent']['name']}"
             + (f" ({report['parent']['title']})" if report['parent']['title'] != report['parent']['name'] else "")
             + f", SHA-256 "
             f"{report['parent']['sha256'][:12]}. " + (f"Saved as {saved['name']}." if saved else
                                                     f"Not saved (a dry run). It would be {report['name']}.")]
    if report.get("note"):
        lines.append(f"\nThe question: {report['note']}")
    lines.append("\n## Operations\n")
    lines += [f"{o['number']}. {o['text']}" for o in report["operations"]]
    lines += ["\n## Before and after\n", "| | Before | After | Removed | Added |", "| --- | --- | --- | --- | --- |",
              f"| {w['members'].capitalize()} | {t['neurons']['before']:,} | {t['neurons']['after']:,} | "
              f"{t['neurons']['removed']:,} | 0 |",
              f"| Connections | {t['connections']['before']:,} | {t['connections']['after']:,} | "
              f"{t['connections']['removed']:,} | {t['connections']['added']:,} |",
              f"| {w['amount'].capitalize()} | {_amount_text(t['amount']['before'], relative)} | "
              f"{_amount_text(t['amount']['after'], relative)} | {_amount_text(t['amount']['removed'], relative)} | "
              f"{_amount_text(t['amount']['added'], relative)} |",
              f"| {w['parts'].capitalize()} | {t['parts']['before']:,} | {t['parts']['after']:,} | "
              f"{len(t['parts']['removed']):,} | 0 |"]
    if t["connections"]["scaled"]:
        lines.append(f"\n{t['connections']['scaled']:,} connections were scaled, from "
                     f"{_amount_text(t['amount']['scaled_before'], relative)} to "
                     f"{_amount_text(t['amount']['scaled_after'], relative)} {w['amount']}.")
    if t["connections"]["resigned"]:
        lines.append(f"{t['connections']['resigned']:,} connections changed sign.")
    lines += ["\n## Signs\n", f"| Sign | {w['members'].capitalize()} before | After | {w['amount'].capitalize()} before "
              "| After |", "| --- | --- | --- | --- | --- |"]
    for word in ("excitatory", "inhibitory", "unsigned"):
        b, a = report["signs"]["before"][word], report["signs"]["after"][word]
        lines.append(f"| {word} | {b['neurons']:,} | {a['neurons']:,} | {_amount_text(b['amount'], relative)} | "
                     f"{_amount_text(a['amount'], relative)} |")
    for key, words in (("lost_inputs", "lost every input"), ("lost_outputs", "lost every output")):
        item = report[key]
        if item["count"]:
            more = f" and {item['count'] - len(item['names'])} more" if item["count"] > len(item["names"]) else ""
            lines.append(f"\n{item['count']:,} {w['parts']} {words}: {', '.join(item['names'])}{more}.")
    lines.append(f"\n{report['body']['text']}")
    if report["format"].get("text"):
        lines.append(report["format"]["text"])
    for warning in report["warnings"]:
        lines.append(f"\nNote: {warning}")
    lines.append("\nAn edited brain is a what-if, not measured wiring. Results on it describe this simulation of a "
                 "changed brain, not the animal.")
    return "\n".join(lines)


def edit(args):
    from digitalfly import edits
    if args.list:
        items = edits.list_edits()
        print("| Edited brain | Parent | Operations | Body |\n| --- | --- | --- | --- |")
        for item in items:
            changed = " (parent changed since)" if item["parent_changed"] else "" if item["parent_exists"] else \
                " (parent gone)"
            print(f"| {item['name']} | {item['parent']}{changed} | {' '.join(item['text'])} | {item['body']} |")
        if not items:
            print("| none yet | | | |")
        return
    in_use = set()
    if args.delete or args.replace:  # ask every running app what it uses, so nothing in use is replaced or deleted
        in_use, silent = edits.apps_busy()
        if silent and not args.force:
            sys.exit(f"The command line cannot tell whether the edit is in use: {', '.join(silent)} did not answer. "
                     "Wait for it, stop it, or add --force if you are sure nothing uses the edit.")
    if args.delete:
        try:
            print(json.dumps(edits.delete(args.delete, in_use=in_use)))
        except (edits.EditRefused, edits.EditConflict) as exc:
            sys.exit(str(exc))
        return
    if not args.parent:
        sys.exit("Name the circuit to edit (the parent), or use --list or --delete NAME.")
    operations = edit_operations(getattr(args, "operations", None), args.parent)
    if not operations:
        sys.exit("Give at least one operation: --cut, --scale, --remove, --sign, --add, --op or --ops-file.")
    try:
        if args.dry_run:
            report, saved = edits.preview(args.parent, operations, args.name, args.note), None
        else:
            saved = edits.save(args.parent, operations, args.name, args.note, replace=args.replace, in_use=in_use)
            report = saved.pop("report")
    except (edits.EditRefused, edits.EditConflict) as exc:
        sys.exit(str(exc))
    text = edit_markdown(report, saved)
    print(text)
    stem = output_stem("edit", args.out)
    write_text(toolkit.with_ending(stem, ".md"), text + "\n")
    save(stem, [], {"command": "edit", "circuit": args.parent, "dry_run": bool(args.dry_run), "saved": saved,
                    "operations": operations, "report": report},
         [args.parent] + ([saved["name"]] if saved else []))


def add_edit_command(commands):
    e = commands.add_parser("edit", help="Make an edited copy of a circuit (a what-if, not measured wiring): cut, "
                                         "scale, remove, re-sign or add connections, in order")
    e.add_argument("parent", nargs="?", help="The circuit to edit (scripts/toolkit.py circuits lists them)")
    e.add_argument("--cut", action=_Ordered, dest="cut", metavar="PRE>POST[;same-side|crossing]",
                   help="Remove every connection from PRE onto POST (a part is TYPE, TYPE@left|right or set:NAME)")
    e.add_argument("--scale", action=_Ordered, dest="scale", metavar="PRE>POST=FACTOR[;pairs]",
                   help="Multiply those connections (synapse counts round half up and keep at least 1)")
    e.add_argument("--remove", action=_Ordered, dest="remove", metavar="TYPE[@side]",
                   help="Remove a part's neurons (or one side of them) with all their connections")
    e.add_argument("--sign", action=_Ordered, dest="sign", metavar="TYPE[@side]=excitatory|inhibitory|unknown",
                   help="Set the sign of a part's neurons")
    e.add_argument("--add", action=_Ordered, dest="add", metavar="PRE>POST=AMOUNT[;pairs]",
                   help="Add invented connections of AMOUNT synapses (or weight) where none exist")
    e.add_argument("--op", action=_Ordered, dest="op", metavar="JSON",
                   help="One operation as JSON, as the API takes it (for several parts on a side)")
    e.add_argument("--ops-file", action=_Ordered, dest="ops_file", metavar="FILE",
                   help="A JSON list of operations (or an object with \"operations\")")
    e.add_argument("--name", help="Save as edit-NAME (default: the parent's name and a short hash)")
    e.add_argument("--note", help="The question the edit is made for, in a sentence (kept in the file)")
    e.add_argument("--replace", action="store_true", help="Replace an earlier edit of this name (never anything else)")
    e.add_argument("--dry-run", action="store_true", help="Print the report and write no circuit")
    e.add_argument("--force", action="store_true",
                   help="Replace or delete even when a running app cannot be asked whether it uses the edit")
    e.add_argument("--list", action="store_true", help="List the edited brains on this computer")
    e.add_argument("--delete", metavar="NAME", help="Delete an edited brain (only one the editor wrote)")
    e.add_argument("--out", help="Output file stem for the report (.md and .json are written)")
    e.set_defaults(handler=edit, operations=[])


# ---------------------------------------------------------------------------------------------------------------------
# Fitting a brain (digitalfly.fit): free settings chosen to meet targets, with the honesty report.

def _fit_part(value, where: str):
    """A part as the targets file may write it: {"type": ...} or {"set": id}, or the text TYPE, TYPE@left|right or
    set:NAME (a set saved on the Parts page, by name or id)."""
    if not isinstance(value, str):
        return value
    target, side = _target(value)
    if target.startswith("set:"):
        from digitalfly.data import partsets
        wanted = target[4:].strip()
        found = [s for s in partsets.list_sets() if s["id"] == wanted or s["name"].casefold() == wanted.casefold()]
        if not found:
            sys.exit(f"{where}: there is no saved set named {wanted!r}.")
        return {"set": found[0]["id"], "side": side}
    return {"type": target, "side": side}


def fit_targets(path: str) -> list[dict]:
    """The targets of a JSON file: a list, or an object with "targets". Parts may be written as text (TYPE@left,
    set:NAME) and drive items as TYPE=VALUE."""
    try:
        raw = json.loads(Path(path).read_text())
    except (OSError, ValueError) as exc:
        sys.exit(f"--targets {path}: {exc}")
    items = raw.get("targets") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        sys.exit(f"--targets {path}: give a JSON list of targets, or an object with a \"targets\" list.")
    out = []
    for k, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            sys.exit(f"--targets {path}: target {k} is not an object.")
        item = dict(item)
        for key in ("measure", "compare"):
            if key in item and item[key] != "unmanipulated":
                item[key] = _fit_part(item[key], f"target {k}")
        item["drive"] = [dict(zip(("cell_type", "side", "value"), _valued(d, "drive"))) if isinstance(d, str) else d
                         for d in item.get("drive", [])]
        out.append(item)
    return out


def fit_free(items: list[str]) -> list[dict]:
    """--free global_gain, input_gain=LOW:HIGH, sign:TYPE, multiplier:TYPE=LOW:HIGH."""
    out = []
    for text in items:
        body, eq, bounds = text.rpartition("=") if "=" in text else (text, "", "")
        kind, colon, part = body.partition(":")
        item = {"kind": kind.strip()}
        if colon:
            item["part"] = part.strip()
        if eq:
            low, sep, high = bounds.partition(":")
            try:
                item.update(low=float(low), high=float(high))
            except ValueError:
                sys.exit(f"--free {text!r}: bounds are LOW:HIGH, two numbers.")
        out.append(item)
    return out


def fit_request(args):
    from digitalfly import fit
    if args.request:
        try:
            return fit.FitRequest.model_validate_json(args.request)
        except ValidationError as exc:
            sys.exit("; ".join(f"{'.'.join(map(str, e['loc']))}: " * bool(e["loc"]) + e["msg"] for e in exc.errors()))
    chosen = {k.removeprefix(PREFIX): v for k, v in settings(args.set).items()}
    if "circuit" not in chosen:
        sys.exit("Name the brain with --set circuit=NAME (scripts/toolkit.py circuits lists them).")
    if not args.targets or not args.free:
        sys.exit("Give the targets (--targets FILE.json) and at least one free setting (--free).")
    body = {"circuit": chosen.pop("circuit"), "suggested": args.suggested, "parameters": chosen or None,
            "free": fit_free(args.free), "targets": fit_targets(args.targets), "holdout": args.holdout,
            "starts": args.starts, "fit_seed": args.fit_seed, "ms": args.ms, "average_ms": args.average_ms,
            "seed": args.seed, "workers": args.workers, "note": args.note}
    if args.evaluations:
        body["evaluations"] = args.evaluations
    if args.wiring:
        body["wiring"] = {"families": [f.strip() for f in args.wiring.split(",") if f.strip()], "draws": args.draws,
                          "seed": args.wiring_seed, "multi_edges": args.multi_edges}
    if body["parameters"] is None:
        body.pop("parameters")
    return fit.FitRequest.model_validate(body)


def _fit_save(report: dict, name: str, args, report_id: str | None):
    from digitalfly import edits, fit
    in_use = set()
    if args.replace:  # ask every running app what it uses, so nothing in use is replaced
        in_use, silent = edits.apps_busy()
        if silent and not args.force:
            sys.exit(f"The command line cannot tell whether the fitted brain is in use: {', '.join(silent)} did not "
                     "answer. Wait for it, stop it, or add --force if you are sure nothing uses it.")
    try:
        saved = fit.save(report, name, replace=args.replace, in_use=in_use, report_id=report_id)
    except (edits.EditRefused, edits.EditConflict) as exc:
        sys.exit(str(exc))
    print(f"\nSaved the fitted brain {saved['name']}: {saved['title']}")
    print(f"Run it as fitted: scripts/toolkit.py open-loop --set circuit={saved['name']} --fitted ...")
    return saved


def fit_command(args):
    from digitalfly import fit
    from digitalfly.data import reports
    if args.from_report:
        if not args.save:
            sys.exit("--from-report saves an earlier fit: give --save NAME.")
        try:
            report = json.loads(reports.report_file(ROOT, args.from_report).read_text())
        except (KeyError, OSError, ValueError) as exc:
            sys.exit(f"There is no readable report {args.from_report!r} ({type(exc).__name__}).")
        _fit_save(report, args.save, args, args.from_report)
        return
    request = fit_request(args)
    try:
        plan = fit.plan(request)
    except fit.FitRefused as exc:
        sys.exit(str(exc))
    print(f"Fitting {len(request.free)} settings of {request.circuit} to {len(request.targets)} targets: "
          f"{plan['fits']} fits, up to {plan['runs_planned']:,} model runs (at most about "
          f"{max(1, round(plan['seconds_planned'] / 60))} min of model time) on {request.workers} worker(s) …", flush=True)

    def progress(done, total):
        if args.progress:
            print(f"@progress {done / max(1, total):.3f}", flush=True)
    report = fit.run(request, on_progress=progress, plan_=plan)
    text = fit.markdown(report)
    print("\n" + text)
    stem = output_stem("fit", args.out)
    write_text(toolkit.with_ending(stem, ".md"), text + "\n")
    rows = [{"number": t["number"], "role": t["role"], "target": t["text"], "source": t.get("source"),
             "default_a": t["default"]["a"], "default_b": t["default"]["b"], "default_residual": t["default"]["residual"],
             "fitted_a": t["fitted"]["a"], "fitted_b": t["fitted"]["b"], "fitted_residual": t["fitted"]["residual"],
             "left_out_residual": (t.get("left_out") or {}).get("residual")} for t in report["targets"]]
    save(stem, rows, report, [request.circuit])
    if args.save:
        where = stem.parent.relative_to(ROOT / "runs/toolkit") if stem.parent.is_relative_to(ROOT / "runs/toolkit") \
            else None
        report_id = None if where is None else (stem.name if str(where) == "." else f"{where}:{stem.name}")
        _fit_save(report, args.save, args, report_id)


def add_fit_command(commands):
    f = commands.add_parser("fit", help="Fit free settings of a brain (gains, unknown signs, output multipliers) to "
                                        "targets, with held-out and shuffled-wiring checks")
    f.add_argument("--set", action="append", default=[], help="KEY=VALUE ConnectomeParameters setting; circuit=NAME")
    f.add_argument("--suggested", action="store_true", help="Start from the circuit's suggested parameters")
    f.add_argument("--free", action="append", default=[],
                   help="A free setting: global_gain, input_gain, sign:TYPE or multiplier:TYPE, each with "
                        "=LOW:HIGH bounds if wanted (repeatable)")
    f.add_argument("--targets", help="A JSON file of targets (docs/FITTING.md)")
    f.add_argument("--request", help="The whole request as JSON, as POST /api/experiments/fit takes it")
    f.add_argument("--holdout", choices=["auto", "chosen", "leave-one-out", "none"], default="auto")
    f.add_argument("--starts", type=int, default=4, help="Starts of the optimiser (default 4)")
    f.add_argument("--fit-seed", type=int, default=0, help="Seed of the random starts")
    f.add_argument("--evaluations", type=int, help="Loss evaluations per start (default 25 × (settings + 1))")
    f.add_argument("--wiring", help="Run the wiring test with these shuffled-wiring families (comma-separated)")
    f.add_argument("--draws", type=int, default=10, help="Draws of each family in the wiring test (default 10)")
    f.add_argument("--wiring-seed", type=int, default=0)
    f.add_argument("--multi-edges", choices=["repair", "keep"], default="repair")
    f.add_argument("--ms", type=int, default=500, help="Milliseconds of each run (default 500)")
    f.add_argument("--average-ms", type=int, default=100, help="Average over this final window (default 100)")
    f.add_argument("--seed", type=int, default=0, help="The model's seed")
    f.add_argument("--workers", type=int, default=1, help="Parallel processes, at most 4 (default 1)")
    f.add_argument("--note", help="What the fit is for, in a sentence (kept with the fit)")
    f.add_argument("--progress", action="store_true", help="Print @progress lines (for the app)")
    f.add_argument("--save", metavar="NAME", help="Save the fit as the fitted brain edit-fit-NAME")
    f.add_argument("--replace", action="store_true", help="Replace an earlier fitted brain of this name")
    f.add_argument("--force", action="store_true", help="Replace even when a running app cannot be asked")
    f.add_argument("--from-report", metavar="ID", help="Save the fit of an earlier report (with --save)")
    f.add_argument("--out", help="Output file stem (.md, .json and .csv are written)")
    f.set_defaults(handler=fit_command)


# ---------------------------------------------------------------------------------------------------------------------


def measure_study(args):
    from digitalfly import studies
    request = studies.Comparison.model_validate_json(args.comparison)
    result = studies.compact(studies.analyze(ROOT, request))
    stem = output_stem("study", args.out)
    lines = ["# Trace comparison", "", result["note"], "", "| Report | Part | Mean change | Peak |",
             "| --- | --- | --- | --- |"]
    for row in result["rows"]:
        lines.append(f"| {row['report_id']} | {row['cell_type']} | {row['change']:+.6g} | {row['peak']:+.6g} |")
    print("\n".join(lines))
    write_text(toolkit.with_ending(stem, ".md"), "\n".join(lines) + "\n")
    columns = ("report_id", "cell_type", "side", "start_ms", "end_ms", "units", "change", "peak", "integral")
    save(stem, [{k: r[k] for k in columns} for r in result["rows"]],
         {"command": "study", "comparison": request.model_dump(), **result})


# Checks of finished studies and the page that describes each. They read saved results or recordings that are not in the
# repository, so elsewhere they stop with the message below.
STUDY_CHECKS = {
    "maze-study": "docs/MAZE-RESULTS.md", "leg-response": "docs/LEG-RESULTS.md", "leg-voltage": "docs/PASSIVE-RESULTS.md",
    "leg-vibration": "docs/VIBRATION-RESULTS.md", "spike-latency": "docs/PFL3-SPIKES.md",
    "pfl3-steering": "docs/PFL3-RESULTS.md", "imaging-clock": "docs/PLUME-PILOT.md", "relay-map": "docs/RELAY-RESULTS.md",
    "odor-rank": "docs/ODOR-RESULTS.md"}


def from_saved_files(args, work):
    """work(), with one plain message when a file the study check reads is not here or is not the recorded one."""
    try:
        return work()
    except (ValueError, FileNotFoundError) as exc:
        absent = isinstance(exc, FileNotFoundError) and exc.filename
        if not absent and not str(exc).startswith("Missing"):
            raise
        # Two of the messages already say part of what follows.
        what = f"Missing {shown(Path(exc.filename))}." if absent else re.sub(
            r" (Saved results are not in the repository|See docs/\S+)\.$", "", str(exc))
        page = "docs/ODOR-TRANSFER-RESULTS.md" if getattr(args, "cross_study", False) else STUDY_CHECKS[args.command]
        sys.exit(f"{args.command} checks a finished study and cannot run here. {what} It needs saved results or "
                 f"recordings that are not in the repository. {page} describes the study.")


def imaging_timing(args):
    """Audit exposure times in a fixed development recording."""
    from digitalfly import plume_clock
    result = from_saved_files(args, lambda: plume_clock.report(ROOT, horizon_ms=args.horizon_ms, guard_ms=args.guard_ms))
    text = plume_clock.markdown(result)
    stem = output_stem("imaging-clock", args.out)
    print(text)
    write_text(toolkit.with_ending(stem, ".md"), text)
    save(stem, result["rows"], result)


def recorded_summary(args):
    """Only check saved receipts or use development files. No confirming run via CLI or MCP."""
    if args.command == "maze-study":
        from digitalfly import maze_archive as report, maze_study as source
        prefix = "maze"
    elif args.command == "relay-map":
        from digitalfly import relay_review as report, relay_study as source
        prefix = "relay-map"
    elif args.command == "pfl3-steering":
        from digitalfly import pfl3_review as report, pfl3_study as source
        prefix = "pfl3-steering"
    elif args.command == "spike-latency":
        from digitalfly import pfl3_spikes as report
        source = report
        prefix = "spike-latency"
    elif args.command == "leg-vibration":
        from digitalfly import vibration_study as report
        source = report
        prefix = "leg-vibration"
    elif args.command == "leg-voltage":
        from digitalfly import passive_study as report
        source = report
        prefix = "leg-voltage"
    elif args.command == "odor-rank":
        if args.cross_study:
            from digitalfly import odor_transfer as report
            prefix = "odor-cross"
        else:
            from digitalfly import odor_receipt as report
            prefix = "odor"
        source = report
    else:
        from digitalfly import leg_receipt as report
        source = report
        prefix = "legs"
    result = from_saved_files(args, lambda: source.development(ROOT) if args.development else report.saved(ROOT))
    text = report.markdown(result)
    stem = output_stem(prefix + "-" + result["phase"], args.out)
    print(text)
    write_text(toolkit.with_ending(stem, ".md"), text)
    rows = report.csv_rows(result) if args.command == "relay-map" else result["rows"]
    save(stem, rows, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    t = commands.add_parser("trials", help="Closed-loop trials over targets, seeds and varied settings")
    t.add_argument("--duration", type=float, default=10.0,
                   help="Simulated seconds per trial (default 10; trials keep no recording, so any length works)")
    t.add_argument("--bearings", help=f"Target bearings in degrees; positive = left (default {DEFAULTS['bearings']})")
    t.add_argument("--distances", help=f"Target distances in mm (default {DEFAULTS['distances']})")
    t.add_argument("--seeds", help=f"Seeds, e.g. 1-5 or 1,7,9 (default {DEFAULTS['seeds']})")
    t.add_argument("--vary", action="append", default=[], help="KEY=V1,V2: one grid axis (repeatable)")
    t.add_argument("--resume", action="store_true", help="Skip trials already saved without an error in --out's .jsonl")
    t.set_defaults(handler=trials)
    b = commands.add_parser("bias", help="Open-loop turn commands over sensor inputs, and the mirror test")
    b.add_argument("--levels", default=".25,.5,.75,1")
    b.add_argument("--differences", default="-.4,-.2,0,.2,.4", help="Right − left sensor values; write --differences=-.2,0,.2")
    b.set_defaults(handler=bias)
    a = commands.add_parser("ablation", help="Silence (or scale, or activate) each cell type in turn and rank the change in turning")
    a.add_argument("--left", type=float, default=.5)
    a.add_argument("--right", type=float, default=.5)
    a.add_argument("--types", help="Comma-separated cell types to scan (default: all except the readout)")
    a.add_argument("--type", action="append", default=[], help="One cell type to scan; repeat it, and use it for names with commas")
    a.add_argument("--mode", choices=["silence", "scale", "activate"], default="silence",
                   help="silence (default); scale: output × --value (0-2); activate: --value Hz (spiking) or clamped rate 0-1 (rate)")
    a.add_argument("--value", type=float, help="The scale factor or activation for --mode scale or activate")
    a.add_argument("--side", choices=["both", "left", "right"], default="both",
                   help="Manipulate both sides (default) or one; types without neurons on that side are skipped")
    a.add_argument("--top", type=int, default=25)
    a.set_defaults(handler=ablation)
    for sub in (b, a):
        sub.add_argument("--ms", type=int, default=500, help="Milliseconds of clamped input before reading the turn")
        sub.add_argument("--average-ms", type=int, default=0, help="Average the turn over this final window (spiking)")
        sub.add_argument("--seed", type=int, default=0)
    p = commands.add_parser("paths", help="Strongest cell-type paths between two types")
    p.add_argument("--source", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--hops", type=int, default=4)
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(handler=paths)
    j = commands.add_parser("jump", help="Record and export a run whose target jumps to a random side (for compare)")
    j.add_argument("--preset", help="Start from a Workbench preset. --engine and --set override its settings.")
    j.add_argument("--duration", type=float, default=60.0,
                   help="Simulated seconds, at most 299.99: the exported run is recorded (default 60)")
    j.add_argument("--every", type=float, default=2.0, help="Seconds between jumps (default 2)")
    j.add_argument("--distance", type=float, default=10.0, help="Target distance after each jump, mm (default 10)")
    j.add_argument("--max-bearing", type=float, default=120.0, help="Largest jump from the heading, degrees (default 120)")
    j.add_argument("--jump-seed", type=int, default=0, help="Seed of the jumps; the model's seed is --set seed=N")
    j.add_argument("--export-dir", help="Folder for the exported run (default runs/)")
    j.set_defaults(handler=jump)
    c = commands.add_parser("circuits", help="List committed and local circuits")
    c.set_defaults(handler=circuits)
    w = commands.add_parser("nwb", help="Write a saved run as NWB and check it with pynwb's validator")
    w.add_argument("run", help="Saved run folder (runs/<id>)")
    w.add_argument("--out", help="NWB file to write (default: <run folder>/<run key>.nwb)")
    w.set_defaults(handler=nwb)
    f = commands.add_parser("manifest", help="Print a saved run's RO-Crate provenance manifest")
    f.add_argument("run", help="Saved run folder (runs/<id>)")
    f.set_defaults(handler=manifest)
    d = commands.add_parser("methods", help="Draft a methods paragraph for a run, or for several runs (a comparison)")
    d.add_argument("runs", nargs="+", help="Saved run folders (runs/<id>)")
    d.set_defaults(handler=methods)
    for name, purpose in (
        ("motor-study", "Test steering, foot contact, measured neural signals, cord timing and matched walks"),
        ("single-transfer", "Score the fixed small-turn rule on seven single-cell recordings"),
        ("cord-transfer", "Score the frozen recurrent cord on Collie recordings with no target training"),
        ("joint-calibration", "Fit spiking parameters to paired DNa01 and DNa02 on development fly 03"),
        ("validate-steering", "Check visual events and turning in the paired study and optionally Collie et al."),
        ("vnc-paths", "Rebuild the BANC v888 projection to leg motor neurons"),
    ):
        bench = commands.add_parser(name, help=purpose)
        if name in ("motor-study", "single-transfer", "cord-transfer"):
            from digitalfly import nulls
            bench.add_argument("--wiring-draws", type=int, default=nulls.FORECAST_DRAWS,
                               help="Positive draw count per wiring family for BANC forecasts (default 99)")
            bench.add_argument("--wiring-seed", type=int, default=nulls.FORECAST_SEED,
                               help="Nonnegative wiring seed (default 20261221)")
        if name == "motor-study":
            bench.add_argument("--cohort", required=True, choices=MOTOR_COHORTS)
        if name == "single-transfer":
            bench.add_argument("--development", action="store_true", help="Previously inspected Collie trials only")
        if name == "cord-transfer":
            bench.add_argument("--paired", action="store_true", help="Separate four-fly development check")
            bench.add_argument("--run", action="append", default=[], help="Optional dynamic spiking run, repeatable")
        if name == "vnc-paths":
            bench.add_argument("--run", help="Optional balanced spiking run to project onto six motor pools")
        if name == "joint-calibration":
            bench.add_argument("--run", required=True, help="Source run folder for the six-second sensory replay")
        elif name == "validate-steering":
            bench.add_argument("--run", action="append", default=[], help="Optional balanced spiking run, repeatable")
            bench.add_argument("--external", action="store_true", help="Also evaluate the cached Collie archive")
        bench.add_argument("--out", help="Output file stem")
        bench.set_defaults(handler=joint_study, analysis=name)
    for name, purpose in (
        ("calibrate-steering", "Fit spiking drive and synaptic strength on a fixed sensory replay"),
        ("spike-audit", "Test DNa02 spike thresholds and compare the development fly to reference processing"),
        ("paired-steering", "Evaluate DNa02 and DNa01 together on separate same-side recordings"),
    ):
        bench = commands.add_parser(name, help=purpose)
        if name == "calibrate-steering":
            bench.add_argument("--run", required=True, help="Run folder supplying the 10 ms sensory trace")
            bench.add_argument("--circuit", default="fafb783-dna02", choices=["fafb783-dna02", "fafb783-steering-balanced"])
            bench.add_argument("--recording", required=True, help="One development DNa02 pair (.mat)")
        else:
            bench.add_argument("--recording", required=True, action="append", help="Verified .mat recording, repeatable")
        if name == "paired-steering":
            bench.add_argument("--bilateral", action="store_true", help="Bilateral DNa02 instead of same-side DNa02 and DNa01")
            bench.add_argument("--run", action="append", default=[], help="Optional spiking run to transfer, repeatable")
        bench.add_argument("--out", help="Output file stem")
        bench.set_defaults(handler=steering_study, analysis=name)
    m = commands.add_parser("compare", help="Fit turning to right − left readout activity in recordings and/or runs")
    m.add_argument("--recording", action="append", default=[],
                   help="Fly recording: CSV/NPZ (columns in digitalfly/compare.py) or a Rayshubskiy et al. 2025 dual .mat; "
                        "repeat it for several flies (adds their mean and spread)")
    m.add_argument("--calibrate-lag", metavar="FLY", help="Select the delay on this development recording only, "
                   "then score frozen predictions on separate --recording files")
    m.add_argument("--alternate-run", help="Also test a second simulated run with its own unmodified fit")
    m.add_argument("--transfer", action="store_true", help="Test the frozen spiking-run fit against recordings")
    m.add_argument("--positive-yaw", choices=["right", "left"], default="right",
                   help="Which way the .mat file's positive yaw turns (default right, inferred; see the research guide)")
    m.add_argument("--include-stimulus", action="store_true",
                   help="Keep the .mat file's optogenetic stimulus epochs in the fits (default: leave them out)")
    m.add_argument("--save-recording", help="Also write the converted .mat recording as a CSV here")
    m.add_argument("--run", action="append", default=[], help="Exported Connectarium run folder (runs/<id>); repeatable")
    m.add_argument("--readout", help="Readout cell type (default: the run's first readout, or DNa02)")
    m.add_argument("--max-lag", type=float, default=.5, help="Largest lag of turning behind the neurons, s")
    m.add_argument("--out", help="Output file stem (.json is written)")
    m.set_defaults(handler=compare)
    for sub in (t, j):
        sub.add_argument("--engine", choices=["toy", "flygym"], default="toy" if sub is t else None)
    for sub in (t, b, a, p, j):
        sub.add_argument("--set", action="append", default=[], help="KEY=VALUE setting (repeatable)")
    for sub in (t, a):
        sub.add_argument("--workers", type=int, default=1, help="Parallel processes (default 1)")
    for sub in (t, b, a, p):
        sub.add_argument("--out", help="Output file stem (.csv and .json are written)")
    j.add_argument("--out", help="Output file stem for the report (.json); the run itself goes to --export-dir")
    add_assumption_commands(commands)
    add_nulls_command(commands)
    add_scorecard_command(commands)
    add_explore_commands(commands)
    add_plugin_commands(commands)
    add_open_loop_commands(commands)
    add_edit_command(commands)
    add_fit_command(commands)

    def study_check(name, help):
        return commands.add_parser(name, help=f"Finished study: {help}", description=f"{help}. This checks a finished "
                                   "study. It reads saved results or recordings that are not in the repository. "
                                   f"{STUDY_CHECKS[name]} describes the study.")
    maze = study_check("maze-study", help="Verify a saved Y-maze result or repeat the development screen")
    maze.add_argument("--development", action="store_true", help="Run seven folds on short Canton-S records only")
    maze.add_argument("--out", help="Output file stem (.md, .json and .csv are written)")
    maze.set_defaults(handler=recorded_summary)
    legs = study_check("leg-response", help="Verify the five-line response or repeat the four-fly pilot")
    legs.add_argument("--development", action="store_true", help="Use only the four development flies")
    legs.add_argument("--out", help="Output file stem (.md, .json and .csv for nonempty tables)")
    legs.set_defaults(handler=recorded_summary)
    voltage = study_check("leg-voltage", help="Verify repeated passive leg responses or rerun early IDs")
    voltage.add_argument("--development", action="store_true", help="Use only the seven development recordings")
    voltage.add_argument("--out", help="Output file stem (.md, .json and .csv for nonempty tables)")
    voltage.set_defaults(handler=recorded_summary)
    vibration = study_check("leg-vibration", help="Verify 10Bα harmonic measurements or use five early recordings")
    vibration.add_argument("--development", action="store_true", help="Use only the five development recordings")
    vibration.add_argument("--out", help="Output file stem (.md, .json and .csv)")
    vibration.set_defaults(handler=recorded_summary)
    latency = study_check("spike-latency", help="Check the timing of PFL3 spike calls against two July traces")
    latency.add_argument("--development", action="store_true", help="Recompute from raw development data at 10 kHz")
    latency.add_argument("--out", help="Output file stem (.md, .json and .csv)")
    latency.set_defaults(handler=recorded_summary)
    pfl3 = study_check("pfl3-steering", help="Check the bilateral 150 ms forecast or replay July 1")
    pfl3.add_argument("--development", action="store_true", help="Use only July 1 folds with whole animals held out")
    pfl3.add_argument("--out", help="Output file stem (.md, .json and .csv for complete results)")
    pfl3.set_defaults(handler=recorded_summary)
    clock = study_check("imaging-clock", help="Check when the first plume fly's images become available")
    clock.add_argument("--horizon-ms", type=int, default=150, help="Target time in milliseconds (1 to 5000)")
    clock.add_argument("--guard-ms", type=int, default=75, help="Buffer after the last slice (0 to 1000 ms)")
    clock.add_argument("--out", help="Output file stem (.md, .json and horizon .csv)")
    clock.set_defaults(handler=imaging_timing)
    relay = study_check("relay-map", help="Verify six leg-nerve patterns in two anatomical reconstructions")
    relay.add_argument("--development", action="store_true", help="Compare the two sides of BANC only")
    relay.add_argument("--out", help="Output file stem (.md, .json and per-leg .csv)")
    relay.set_defaults(handler=recorded_summary)
    odor = study_check("odor-rank", help="Verify response ranks or rerun earlier recording dates")
    odor.add_argument("--cross-study", action="store_true", help="Check the separate Chan to Campbell transfer")
    odor.add_argument("--development", action="store_true", help="Use only the 11 earlier flies")
    odor.add_argument("--out", help="Output file stem (.md, .json and .csv for nonempty tables)")
    odor.set_defaults(handler=recorded_summary)
    study = commands.add_parser("study", help="Compare and validate saved traces")
    study.add_argument("--comparison", required=True, help="Inline JSON with measurements and optional mapping")
    study.add_argument("--out")
    study.set_defaults(handler=measure_study)
    args = parser.parse_args()
    try:
        args.handler(args)
    except ValidationError as exc:  # a setting out of range, in one line per problem
        sys.exit("; ".join(f"Invalid setting {'.'.join(map(str, e['loc']))}: " * bool(e["loc"])
                           + e["msg"].removeprefix("Value error, ") for e in exc.errors()))
    except explore.ExploreError as exc:
        sys.exit(str(exc))
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        sys.exit(f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
