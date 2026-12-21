"""One-use comparison of response ranks. For everyday use, run toolkit.py odor-rank."""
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

from digitalfly import maze, odor_archive as archive, odor_rank as rank  # noqa: E402
from digitalfly import odor_receipt as receipt, odor_study as study  # noqa: E402

FILES = ("backend/src/digitalfly/_odor_arrays.py", "backend/src/digitalfly/odor_archive.py",
         "backend/src/digitalfly/odor_rank.py", "backend/src/digitalfly/odor_study.py",
         "backend/src/digitalfly/odor_receipt.py", "backend/src/digitalfly/maze.py",
         "scripts/confirm_odor.py", "scripts/confirm_maze.py", "docs/ODOR-PLAN.md",
         "docs/ODOR-SCREEN.md", str(archive.MANIFEST), str(archive.SPLIT))


def inputs():
    files = {name: maze.digest(ROOT / name) for name in FILES}
    return {"files": files, "recordings": archive.catalog(ROOT),
            "python": platform.python_version(), "numpy": np.__version__,
            "scipy": scipy.__version__, "threads": os.environ.get("OPENBLAS_NUM_THREADS", "unset")}


def lock(folder, revision):
    meta = inputs()
    fit, seen, development = study.develop(ROOT)
    if not development["rules"] or not all(development["rules"].values()):
        raise ValueError("Development lead did not survive the planned comparison.")
    new(folder / "fit.json", fit)
    new(folder / "development.json", development)
    new(ROOT / receipt.LOCK, {"source_revision": revision, "created_utc": now(),
                             "inputs": meta, "fit_sha256": maze.digest(folder / "fit.json"),
                             "development_sha256": maze.digest(folder / "development.json"),
                             "excluded": seen, "seed": rank.SEED, "draws": rank.DRAWS,
                             "primary": "Smaller reduction of mean fly rank RMSE against the two histories",
                             "decision": "Require all checks in ODOR-PLAN.md."})
    print(receipt.markdown(development))


def score(folder, revision):
    path = ROOT / receipt.LOCK
    locked = json.loads(path.read_text())
    if (git("rev-parse", "HEAD^") != locked["source_revision"]
            or git("diff", "--name-only", "HEAD^", "HEAD") != str(receipt.LOCK)
            or git("diff", "--diff-filter=A", "--name-only", "HEAD^", "HEAD") != str(receipt.LOCK)):
        raise ValueError("Scoring requires the commit adding only the lock to its exact source revision.")
    if (inputs() != locked["inputs"] or maze.digest(folder / "fit.json") != locked["fit_sha256"]
            or maze.digest(folder / "development.json") != locked["development_sha256"]):
        raise ValueError("Locked inputs changed.")
    models = json.loads((folder / "fit.json").read_text())
    started = {"started_utc": now(), "score_commit": revision, "lock_sha256": maze.digest(path)}
    new(folder / "started.json", started)  # Exclusive write before converting any reserved trace.
    seen = set(locked["excluded"])
    records = []
    try:
        sources = archive._sources(ROOT, "reserved")
        for index, (key, source) in enumerate(sources.items(), start=archive.SIZES["development"]):
            if source.header() != locked["inputs"]["recordings"][key]:
                raise ValueError("A recording changed after the lock.")
            rec, pairs = archive.measure(key, source)
            archive.check_unique(rec, seen)
            row = study.scored(rec, pairs, models, index)
            new(folder / (key + ".json"), row)
            records.append(row)
        decision = study.summarize(records)
        new(folder / "decision.json", decision)
        keys = ["started", *sources, "decision"]
        hashes = {key: maze.digest(folder / (key + ".json")) for key in keys}
        new(ROOT / receipt.SEAL, {**started, "finished_utc": now(), "sha256": hashes})
    except Exception as exc:
        new(folder / "failed.json", {"at": now(), "type": type(exc).__name__, "error": str(exc)})
        raise
    print(receipt.markdown(decision))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["lock", "score"])
    args = parser.parse_args()
    folder = ROOT / receipt.RUN
    if (folder / "started.json").exists() or (ROOT / receipt.SEAL).exists():
        raise ValueError("Single-use comparison consumed. Use toolkit.py odor-rank.")
    if git("branch", "--show-current") != "research/notebooks" or git("status", "--porcelain"):
        raise ValueError("The study requires a clean research/notebooks checkout.")
    if args.stage == "lock" and (ROOT / receipt.LOCK).exists():
        raise ValueError("This study is already locked.")
    folder.mkdir(exist_ok=True, parents=True)
    {"lock": lock, "score": score}[args.stage](folder, git("rev-parse", "HEAD"))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
