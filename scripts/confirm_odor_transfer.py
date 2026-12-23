"""Single-use cross-laboratory comparison. Public command: toolkit.py odor-rank --cross-study."""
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

from digitalfly import campbell, maze, odor_archive as archive, odor_rank as rank  # noqa: E402
from digitalfly import odor_transfer as study  # noqa: E402

FILES = ("backend/src/digitalfly/_odor_arrays.py", "backend/src/digitalfly/odor_archive.py",
         "backend/src/digitalfly/odor_rank.py", "backend/src/digitalfly/odor_study.py",
         "backend/src/digitalfly/campbell.py", "backend/src/digitalfly/maze.py",
         "backend/src/digitalfly/odor_portable.py", "backend/src/digitalfly/odor_transfer.py",
         "scripts/confirm_odor_transfer.py", "scripts/confirm_maze.py",
         "docs/ODOR-TRANSFER-PLAN.md", "docs/ODOR-RESULTS.md",
         str(archive.SPLIT), str(archive.MANIFEST), str(campbell.MANIFEST))


def inputs():
    files = {name: maze.digest(ROOT / name) for name in FILES}
    for row in json.loads((ROOT / archive.MANIFEST).read_text()):
        if maze.digest(ROOT / archive.CACHE / row["name"]) != row["sha256"]:
            raise ValueError("Changed training archives.")
    return {"files": files, "recordings": campbell.catalog(ROOT),
            "python": platform.python_version(), "numpy": np.__version__,
            "scipy": scipy.__version__, "threads": os.environ.get("OPENBLAS_NUM_THREADS", "unset")}


def lock(folder, revision):
    meta = inputs()
    fit, development = study.develop(ROOT)
    if not all(development["rules"].values()):
        raise ValueError("The portable model failed the development checks.")
    new(folder / "fit.json", fit)
    new(folder / "development.json", development)
    new(ROOT / study.LOCK, {"source_revision": revision, "created_utc": now(),
                            "inputs": meta, "fit_sha256": maze.digest(folder / "fit.json"),
                            "development_sha256": maze.digest(folder / "development.json"),
                            "seed": rank.SEED, "draws": rank.DRAWS,
                            "primary": "Mean recording rank RMSE reduction against the best single history",
                            "decision": "Require all checks in ODOR-TRANSFER-PLAN.md."})
    print(study.markdown(development))


def score(folder, revision):
    path = ROOT / study.LOCK
    spec = json.loads(path.read_text())
    if (git("rev-parse", "HEAD^") != spec["source_revision"]
            or git("diff", "--name-only", "HEAD^", "HEAD") != str(study.LOCK)
            or git("diff", "--diff-filter=A", "--name-only", "HEAD^", "HEAD") != str(study.LOCK)):
        raise ValueError("Run only at the commit adding the transfer lock to its source revision.")
    if (inputs() != spec["inputs"] or maze.digest(folder / "fit.json") != spec["fit_sha256"]
            or maze.digest(folder / "development.json") != spec["development_sha256"]):
        raise ValueError("Locked cross-study inputs changed.")
    model = json.loads((folder / "fit.json").read_text())
    start = {"started_utc": now(), "score_commit": revision, "lock_sha256": maze.digest(path)}
    new(folder / "started.json", start)
    records = []
    try:
        for i, (key, source) in enumerate(campbell._reserved(ROOT).items(), start=20):
            meta = source.inventory()
            if meta != spec["inputs"]["recordings"][key]:
                raise ValueError("Changed presentation inventory.")
            timing, panels = campbell.observed(source)
            record = {"recording": key, "group": meta["group"], "folder": meta["folder"],
                      "sha256": meta["sha256"], "timing": timing}
            for variant, trials in panels.items():
                record[variant] = rank.evaluate(trials, model, index=i, draws=rank.DRAWS)
            new(folder / (key + ".json"), record)
            records.append(record)
        result = study.summarize(records)
        new(folder / "decision.json", result)
        hashes = {k: maze.digest(folder / (k + ".json")) for k in ("started", *campbell.IDENTITIES, "decision")}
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
    if (folder / "started.json").exists() or (ROOT / study.SEAL).exists():
        raise ValueError("Comparison consumed. Use toolkit.py odor-rank --cross-study.")
    if git("branch", "--show-current") != "research/notebooks" or git("status", "--porcelain"):
        raise ValueError("Use a clean research/notebooks checkout.")
    if args.stage == "lock" and (ROOT / study.LOCK).exists():
        raise ValueError("This study is already locked.")
    folder.mkdir(exist_ok=True, parents=True)
    {"lock": lock, "score": score}[args.stage](folder, git("rev-parse", "HEAD"))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
