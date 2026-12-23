"""Exploratory folds and read-only verification of the separate passive leg study."""
from __future__ import annotations

import json
from pathlib import Path

from . import passive_archive as archive, passive_model as model, passive_stats as stats
from .maze import digest
from .passive_steps import pairs

RUN = Path("runs/audit/leg-voltage-20261221")
PLAN = Path("docs/PASSIVE-PLAN.md")
LOCK = Path("docs/PASSIVE-LOCK.json")
SEAL = Path("docs/PASSIVE-CHECKSUMS.json")


def develop(root):
    panels = [pairs(rec) for rec in archive.development(root)]
    if tuple(p["fly"] for p in panels) != archive.EARLY:
        raise ValueError("Development IDs changed.")
    folds = []
    for i, row in enumerate(panels):
        fit = model.fit(panels[:i] + panels[i + 1:])
        folds.append(stats.evaluate(row, fit))
    return model.fit(panels), stats.summarize(folds, development=True)


def development(root):
    return develop(root)[1]


def _read(path, expected):
    if not path.is_file() or digest(path) != expected:
        raise ValueError(f"Missing or modified passive leg receipt {path.name}.")
    return json.loads(path.read_text())


def saved(root):
    """Check locked inputs and recompute the decision from saved errors, without traces."""
    if not (root / SEAL).is_file():
        raise ValueError("No sealed passive leg report. No new test was started.")
    seal = json.loads((root / SEAL).read_text())
    lock = _read(root / LOCK, seal["lock_sha256"])
    _read(root / archive.MANIFEST, lock["inputs"]["files"][str(archive.MANIFEST)])
    if digest(root / PLAN) != lock["inputs"]["files"][str(PLAN)]:
        raise ValueError("The passive leg decision rule changed.")
    folder = root / RUN
    if (folder / "failed.json").exists():
        raise ValueError("Conflicting passive leg receipts.")
    fit = _read(folder / "fit.json", lock["fit_sha256"])
    if tuple(fit["source"]) != archive.EARLY:
        raise ValueError("Incorrect source recording set.")
    _read(folder / "development.json", lock["development_sha256"])
    files = seal["sha256"]
    if set(files) != {"started", "decision", *(str(i) for i in archive.RESERVED)}:
        raise ValueError("The set of passive leg receipts changed.")
    start = _read(folder / "started.json", files["started"])
    if start != {k: seal[k] for k in ("started_utc", "score_commit", "lock_sha256")}:
        raise ValueError("Start and completion receipts disagree.")
    rows = []
    for key in archive.RESERVED:
        row = _read(folder / f"{key}.json", files[str(key)])
        if row["fly"] != key:
            raise ValueError("Inconsistent passive leg recording ID.")
        rows.append(row)
    result = stats.summarize(rows)
    stored = _read(folder / "decision.json", files["decision"])
    if result != stored:
        raise ValueError("The passive leg decision cannot be reproduced from its error tables.")
    return result


def markdown(r):
    lines = ["# Does the response to the same leg movement repeat?", "",
             "Development folds on seven earlier recordings." if r["phase"] == "development"
             else "One locked test, verified from the saved errors.",
             "", f"**{r['status'].capitalize()}** · {r['n']} recordings · {r['pairs']} paired movements",
             "", "Middle-second change in 13Bα voltage under passive movement. The actual angle is available. "
             "Each recording counts once. This cannot establish a steering or wiring effect.", ""]
    for row in r["excluded"]:
        lines.append(f"Excluded ID {row['fly']} · {row['reason']}")
    if r["status"] == "inconclusive":
        lines.append("Fewer than six eligible recordings. No joint decision.")
        return "\n".join(lines) + "\n"
    best = model.LABELS[r["best"]]
    lo, hi = r["interval"]
    lines.extend([f"The RMSE gain from the earlier matched step was {r['gain']:+.5f} mV "
                  f"relative to {best.lower()}. The recording bootstrap interval is "
                  f"[{lo:+.5f}, {hi:+.5f}] mV. Positive values favor matching.",
                  "", f"{r['wins']}/{r['n']} improved. The largest paired sign-flip tail was "
                  f"{r['worst_tail']:.5f}.",
                  "", "| Information available | Mean RMSE (mV) | Mean MAE (mV) |", "| --- | ---: | ---: |"])
    for title, keys in (("Without the matched response", model.REFERENCES),
                        ("With the matched response", model.MATCHED),
                        ("Also observing onset in the new hold", model.CURRENT)):
        lines.append(f"| **{title}** | | |")
        for key in keys:
            score = r["means"][key]
            lines.append(f"| {model.LABELS[key]} | {score['rmse']:.5f} | {score['mae']:.5f} |")
    lines.extend(["", "## Recording differences", "",
                  "| ID | Pairs | Camera (Hz) | RMSE gain (mV) | Gain omitting ID (mV) |",
                  "| --- | ---: | ---: | ---: | ---: |"])
    for row in r["rows"]:
        lines.append(f"| {row['fly']} | {row['steps']} | {row['fps']} | {row['gain']:+.5f} | "
                     f"{row['omitted']:+.5f} |")
    lines.extend(["", "## Checks", ""])
    for k, label in stats.RULES.items():
        lines.append(f"- {'Met' if r['rules'][k] else 'Missed'} · {label}")
    swap = r["swap"]
    if swap["available"]:
        lines.extend(["", f"The matched assignment ranked with {swap['as_good']} of "
                      f"{swap['assignments']} assignments as good or better, including itself."])
    lines.extend(["", "RMSE changes after moving all voltage windows by 100 ms were "
                  f"{r['shifts']['earlier']['gain']:+.5f} mV earlier and {r['shifts']['later']['gain']:+.5f} mV later.",
                  "", "See docs/PASSIVE-PLAN.md for the fixed comparisons and limitations."])
    return "\n".join(lines) + "\n"
