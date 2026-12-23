"""Freeze and score the single 10Bα check. For ordinary use, run toolkit.py leg-vibration."""
import argparse
import os
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
sys.path.insert(0, str(ROOT / "scripts"))

from confirm_maze import git, new, now  # noqa: E402
import numpy as np  # noqa: E402
import scipy  # noqa: E402

from digitalfly import maze, vibration_archive as archive, vibration_spectrum as spectrum  # noqa: E402
from digitalfly import vibration_stats as stats, vibration_study as study  # noqa: E402

FILES = ("backend/src/digitalfly/maze.py", "backend/src/digitalfly/passive_archive.py",
         "backend/src/digitalfly/vibration_archive.py", "backend/src/digitalfly/vibration_spectrum.py",
         "backend/src/digitalfly/vibration_stats.py", "backend/src/digitalfly/vibration_study.py",
         "scripts/confirm_maze.py", "scripts/confirm_vibration.py", str(archive.MANIFEST), str(study.PLAN))


def inputs():
    archive.catalog(ROOT)
    return {"files": {k: maze.digest(ROOT / k) for k in FILES}, "archive": archive.SHA,
            "python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__,
            "threads": os.environ.get("OPENBLAS_NUM_THREADS", "unset")}


def lock(folder, revision):
    info = inputs()
    pilot = study.development(ROOT)
    if (pilot["wins"], pilot["phase_matches"], pilot["timing_matches"]) != (4, 4, 4):
        raise ValueError("Development screen did not reproduce.")
    new(folder / "development.json", pilot)
    new(ROOT / study.LOCK, {"source_revision": revision, "created_utc": now(), "inputs": info,
                            "development_sha256": maze.digest(folder / "development.json"),
                            "primary": "Median aligned 400 Hz peak amplitude above the largest control in microvolts",
                            "required": list(stats.RULES)})
    print(study.markdown(pilot))


def score(folder, revision):
    import json

    path = ROOT / study.LOCK
    data = json.loads(path.read_text())
    if (git("rev-parse", "HEAD^") != data["source_revision"]
            or git("diff", "--name-only", "HEAD^", "HEAD") != str(study.LOCK)
            or git("diff", "--diff-filter=A", "--name-only", "HEAD^", "HEAD") != str(study.LOCK)):
        raise ValueError("Only the commit adding the vibration lock to its source can score.")
    if (inputs() != data["inputs"] or list(stats.RULES) != data["required"]
            or maze.digest(folder / "development.json") != data["development_sha256"]):
        raise ValueError("Locked vibration inputs changed.")
    start = {"started_utc": now(), "score_commit": revision, "lock_sha256": maze.digest(path)}
    new(folder / "started.json", start)
    try:
        rows = []
        for rec in archive._reserved(ROOT):
            try:
                record = spectrum.evaluate(*rec)
            except spectrum.Unusable as exc:
                record = {"fly": rec[0], "excluded": str(exc)}
            new(folder / f"{rec[0]}.json", record)
            rows.append(record)
        result = stats.summarize(rows)
        if tuple(result["rules"]) != stats.RULES:
            raise ValueError("Vibration decision is incomplete.")
        new(folder / "decision.json", result)
        hashes = {str(k): maze.digest(folder / f"{k}.json") for k in ("started", *archive.RESERVED, "decision")}
        new(ROOT / study.SEAL, {**start, "finished_utc": now(), "sha256": hashes})
    except Exception as exc:
        new(folder / "failed.json", {"at": now(), "type": type(exc).__name__, "error": str(exc)})
        raise
    print(study.markdown(result))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["lock", "score"])
    args = parser.parse_args()
    folder = ROOT / study.RUN
    if any((folder / (k + ".json")).exists() for k in ("started", "decision", "failed")) or (ROOT / study.SEAL).exists():
        raise ValueError("Vibration test already consumed. Use toolkit.py leg-vibration.")
    if git("branch", "--show-current") != "research/notebooks" or git("status", "--porcelain"):
        raise ValueError("Use a clean research/notebooks checkout.")
    if args.stage == "lock" and (ROOT / study.LOCK).exists():
        raise ValueError("Vibration test already locked.")
    folder.mkdir(exist_ok=True, parents=True)
    {"lock": lock, "score": score}[args.stage](folder, git("rev-parse", "HEAD"))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
