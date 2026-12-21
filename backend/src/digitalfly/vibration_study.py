"""Replay the development screen or verify one completed 10Bα harmonic measurement."""
from __future__ import annotations

import json
from pathlib import Path

from . import vibration_archive as archive, vibration_spectrum as spectrum, vibration_stats as stats
from .maze import digest

RUN = Path("runs/audit/leg-vibration-20261221")
PLAN = Path("docs/VIBRATION-PLAN.md")
LOCK = Path("docs/VIBRATION-LOCK.json")
SEAL = Path("docs/VIBRATION-CHECKSUMS.json")


def development(root):
    return stats.summarize([spectrum.evaluate(*rec) for rec in archive.development(root)], development=True)


def _read(path, expected):
    if not path.is_file() or digest(path) != expected:
        raise ValueError(f"Missing or modified vibration receipt {path.name}.")
    return json.loads(path.read_text())


def saved(root):
    """Only use already stored per-recording measurements. No raw traces or new scoring."""
    if not (root / SEAL).is_file():
        raise ValueError("No sealed vibration report. No new test was started.")
    seal = json.loads((root / SEAL).read_text())
    lock = _read(root / LOCK, seal["lock_sha256"])
    inputs = lock["inputs"]["files"]
    _read(root / archive.MANIFEST, inputs[str(archive.MANIFEST)])
    if digest(root / PLAN) != inputs[str(PLAN)]:
        raise ValueError("Vibration decision rule changed.")
    folder = root / RUN
    if (folder / "failed.json").exists():
        raise ValueError("Conflicting vibration receipts.")
    _read(folder / "development.json", lock["development_sha256"])
    expected = seal["sha256"]
    if set(expected) != {"started", "decision", *map(str, archive.RESERVED)}:
        raise ValueError("Incomplete vibration receipts.")
    start = _read(folder / "started.json", expected["started"])
    if start != {k: seal[k] for k in ("started_utc", "score_commit", "lock_sha256")}:
        raise ValueError("Vibration start and completion records disagree.")
    rows = [_read(folder / f"{i}.json", expected[str(i)]) for i in archive.RESERVED]
    result = stats.summarize(rows)
    if result != _read(folder / "decision.json", expected["decision"]):
        raise ValueError("The vibration decision does not match its measurements.")
    return result


def markdown(r):
    dev = r["phase"] == "development"
    lines = ["# Does voltage follow both halves of a leg vibration?", "",
             "Exploration on early recordings." if dev else "One locked comparison verified from saved measurements.",
             "", f"**{r['status'].capitalize()}** · {r['n']} of {r['total']} recordings usable", "",
             "At 200 Hz stimulation, align each 400 Hz voltage component to twice the actuator phase. "
             "The margin is its coherent peak amplitude minus the largest of five contamination estimates. "
             "Each recording has one vote. This measurement cannot identify the electrical or neural source.", ""]
    if r["n"]:
        lo, hi = r["interval_uv"]
        lines.extend([f"Median margin **{r['median_uv']:+.3f} µV**. Recording bootstrap interval "
                      f"{lo:+.3f} to {hi:+.3f} µV. {r['wins']} of {r['n']} cleared the controls. "
                      f"One-sided sign probability {r['sign_p']:.4g}.", ""])
    if r["rules"]:
        lines.extend([f"{sum(r['rules'].values())} of {len(r['rules'])} checks passed.", "",
                      *[f"- {name.capitalize()} · {'passed' if value else 'failed'}"
                        for name, value in r["rules"].items()], ""])
    lines.extend(["| ID | Repeats | 400 Hz (µV) | Largest control (µV) | Margin (µV) | Phase consistency |",
                  "| --- | ---: | ---: | ---: | ---: | ---: |"])
    for row in r["rows"]:
        if "excluded" in row:
            lines.append(f"| {row['fly']} | Excluded | {row['excluded']} | — | — | — |")
        else:
            lines.append(f"| {row['fly']} | {row['repeats']} | {row['amplitude_uv']:.3f} | "
                         f"{row['reference_uv']:.3f} | {row['margin_uv']:+.3f} | {row['phase_lock']:.3f} |")
    lines.extend(["", "Controls include neighboring frequencies, bracketing quiet time, other vibrations, "
                  "direct 400 Hz stimulation and the response at the drive frequency. "
                  "This is a voltage measurement during imposed vibration. It does not test walking or steering.", ""])
    return "\n".join(lines)
