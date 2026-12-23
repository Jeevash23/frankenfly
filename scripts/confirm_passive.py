"""Single lock and scoring run for repeated passive leg movements. Use toolkit.py leg-voltage to verify."""
import argparse
import json
import os
from pathlib import Path
import platform
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
sys.path.insert(0, str(ROOT / "scripts"))

from confirm_maze import git, new, now  # noqa: E402
import numpy as np  # noqa: E402
import scipy  # noqa: E402

from digitalfly import maze, passive_archive as archive, passive_steps as steps  # noqa: E402
from digitalfly import passive_stats as stats, passive_study as study  # noqa: E402

FILES = ("backend/src/digitalfly/maze.py", "backend/src/digitalfly/passive_archive.py",
         "backend/src/digitalfly/passive_steps.py", "backend/src/digitalfly/passive_model.py",
         "backend/src/digitalfly/passive_stats.py", "backend/src/digitalfly/passive_study.py",
         "scripts/confirm_passive.py", "scripts/confirm_maze.py", "docs/PROPRIOCEPTION-SCREEN.md",
         str(study.PLAN), str(archive.MANIFEST))


def inputs():
    archive.catalog(ROOT)
    return {"files": {p: maze.digest(ROOT / p) for p in FILES}, "archive": archive.SHA,
            "source": list(archive.EARLY), "test": list(archive.RESERVED),
            "python": platform.python_version(), "numpy": np.__version__,
            "scipy": scipy.__version__, "threads": os.environ.get("OPENBLAS_NUM_THREADS", "unset")}


def lock(folder, revision):
    info = inputs()
    fit, result = study.develop(ROOT)
    if not all(result["rules"].values()) or set(result["rules"]) != set(stats.RULES):
        raise ValueError("Development checks failed.")
    new(folder / "fit.json", fit)
    new(folder / "development.json", result)
    new(ROOT / study.LOCK, {"source_revision": revision, "created_utc": now(), "inputs": info,
                            "fit_sha256": maze.digest(folder / "fit.json"),
                            "development_sha256": maze.digest(folder / "development.json"),
                            "primary": "Mean recording RMSE reduction over the best unmatched reference in mV",
                            "decision": "All eleven checks in PASSIVE-PLAN.md are required."})
    print(study.markdown(result))


def score(folder, revision):
    path = ROOT / study.LOCK
    lock_data = json.loads(path.read_text())
    if (git("rev-parse", "HEAD^") != lock_data["source_revision"]
            or git("diff", "--name-only", "HEAD^", "HEAD") != str(study.LOCK)
            or git("diff", "--diff-filter=A", "--name-only", "HEAD^", "HEAD") != str(study.LOCK)):
        raise ValueError("Only the commit adding the lock to its source revision can score.")
    if (inputs() != lock_data["inputs"] or maze.digest(folder / "fit.json") != lock_data["fit_sha256"]
            or maze.digest(folder / "development.json") != lock_data["development_sha256"]):
        raise ValueError("Locked passive leg inputs changed.")
    fit = json.loads((folder / "fit.json").read_text())
    if tuple(fit["source"]) != archive.EARLY:
        raise ValueError("Wrong fit split.")
    start = {"started_utc": now(), "score_commit": revision, "lock_sha256": maze.digest(path)}
    new(folder / "started.json", start)
    try:
        rows = []
        for rec in archive._reserved(ROOT):
            try:
                panel = steps.pairs(rec)
            except steps.Unusable as exc:
                record = {"fly": rec.fly, "excluded": str(exc)}
            else:
                record = stats.evaluate(panel, fit)
            new(folder / f"{rec.fly}.json", record)
            rows.append(record)
        if tuple(r["fly"] for r in rows) != archive.RESERVED:
            raise ValueError("Incorrect reserved recording set.")
        result = stats.summarize(rows)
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
        raise ValueError("Test already consumed. Use toolkit.py leg-voltage.")
    if git("branch", "--show-current") != "research/notebooks" or git("status", "--porcelain"):
        raise ValueError("Use a clean research/notebooks checkout.")
    if args.stage == "lock" and (ROOT / study.LOCK).exists():
        raise ValueError("This passive leg study is already locked.")
    folder.mkdir(exist_ok=True, parents=True)
    {"lock": lock, "score": score}[args.stage](folder, git("rev-parse", "HEAD"))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
