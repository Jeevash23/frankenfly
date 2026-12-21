"""One local lock, one local evaluation. Normal use is scripts/toolkit.py maze-study.

Writes preparation files exclusively. The score stage must be run at the commit
that adds only the lock, with a clean tree and the locked inputs. Neither stage
can overwrite a receipt. The public toolkit has no entry point to these stages.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np  # noqa: E402
import scipy  # noqa: E402

from digitalfly import maze, maze_study as study  # noqa: E402

FILES = ("backend/src/digitalfly/maze.py", "backend/src/digitalfly/maze_study.py",
         "scripts/confirm_maze.py", "docs/MAZE-PLAN.md", str(study.MANIFEST))


def new(path, data):
    raw = json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"
    with path.open("x", encoding="utf-8") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())


def now():
    return datetime.now(timezone.utc).isoformat()


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()


def inputs():
    files = {name: maze.digest(ROOT / name) for name in FILES}
    members = {}
    for name in (maze.SOURCE, *maze.TARGETS):
        path, checksum = study.recording(ROOT, name)
        if maze.digest(path) != checksum:
            raise ValueError(f"Unverified input: {name}")
        members[name] = checksum
    return {"files": files, "members": members, "python": platform.python_version(),
            "numpy": np.__version__, "scipy": scipy.__version__,
            "blas_threads": os.environ["OPENBLAS_NUM_THREADS"]}


def lock(folder, revision):
    meta = inputs()
    records, counts = study.measure(ROOT, maze.SOURCE)
    if len(records) < 20 or counts.get("label_disagreement", 0) or counts.get("invalid_label", 0):
        raise ValueError("Unexpected development cohort.")
    fit = {"source": maze.SOURCE, "source_counts": counts, "coefficients": maze.train(records),
           "source_fingerprints": [r.fingerprint for r in records]}
    new(folder / "fit.json", fit)
    new(ROOT / study.LOCK, {"source_revision": revision, "created_utc": now(), "inputs": meta,
                           "order": list(maze.TARGETS), "fit_sha256": maze.digest(folder / "fit.json"),
                           "primary": "Equal-file gain in mean per-record log loss, reference minus updated",
                           "minimum_gain": study.MIN_GAIN, "bootstrap_draws": study.BOOTSTRAPS,
                           "bootstrap_seed": study.SEED, "decision": "All gates in MAZE-PLAN.md required."})
    print("Saved source fit and lock. Confirmation outcomes have not been read.")


def score(folder, revision):
    lock_file = ROOT / study.LOCK
    plan = json.loads(lock_file.read_text())
    if (git("rev-parse", "HEAD^") != plan["source_revision"]
            or git("diff", "--name-only", "HEAD^", "HEAD") != str(study.LOCK)
            or git("diff", "--diff-filter=A", "--name-only", "HEAD^", "HEAD") != str(study.LOCK)):
        raise ValueError("Score only at the commit that adds the lock to the frozen source revision.")
    if (plan["inputs"] != inputs() or plan["order"] != list(maze.TARGETS)
            or plan["fit_sha256"] != maze.digest(folder / "fit.json")):
        raise ValueError("Environment, inputs or fitted coefficients changed after the lock.")
    fit = json.loads((folder / "fit.json").read_text())
    started = {"score_commit": revision, "started_utc": now(), "lock_sha256": maze.digest(lock_file)}
    new(folder / "started.json", started)  # The single-use boundary, before any target decoding.
    samples = []
    seen = set(fit["source_fingerprints"])
    try:
        for name in maze.TARGETS:
            records, counts = study.measure(ROOT, name, seen=seen)
            rows = maze.evaluate_all(records, fit["coefficients"])
            sample = {"cohort": name, "counts": counts, "rows": rows}
            new(folder / (name + ".json"), sample)
            samples.append(sample)
            seen.update(r.fingerprint for r in records)
            del records
        decision = study.decide(samples, fit["source_fingerprints"])
        new(folder / "decision.json", decision)
        digests = {k: maze.digest(folder / (k + ".json")) for k in
                   ("started", "fit", *maze.TARGETS, "decision")}
        new(ROOT / study.SEAL, {**started, "finished_utc": now(), "sha256": digests})
        print(study.markdown(decision))
    except Exception as error:
        new(folder / "failed.json", {"at": now(), "error": str(error), "type": type(error).__name__})
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["lock", "score"])
    args = parser.parse_args()
    folder = ROOT / study.RUN
    if (folder / "started.json").exists() or (ROOT / study.SEAL).exists():
        raise ValueError("The single confirmation run is already consumed. Use toolkit.py maze-study.")
    if git("branch", "--show-current") != "research/notebooks" or git("status", "--porcelain"):
        raise ValueError("The study requires a clean research/notebooks checkout.")
    if args.stage == "lock" and (ROOT / study.LOCK).exists():
        raise ValueError("The source fit is already locked.")
    folder.mkdir(parents=True, exist_ok=True)
    {"lock": lock, "score": score}[args.stage](folder, git("rev-parse", "HEAD"))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
