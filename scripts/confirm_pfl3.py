"""Single lock and once-only scoring on the second PFL3 imaging day. Normal use is toolkit.py pfl3-steering."""
import argparse
import json
import os
import platform
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
sys.path.insert(0, str(ROOT / "scripts"))

from confirm_maze import git, new, now  # noqa: E402
import numpy as np  # noqa: E402

from digitalfly import maze, pfl3_archive as archive, pfl3_features as features, pfl3_model as model  # noqa: E402
from digitalfly import pfl3_context as context, pfl3_stats as stats, pfl3_study as study  # noqa: E402

FILES = (*study.FOLD_FILES, "backend/src/digitalfly/maze.py", "backend/src/digitalfly/pfl3_context.py",
         "backend/src/digitalfly/pfl3_stats.py", "backend/src/digitalfly/pfl3_study.py",
         "scripts/confirm_maze.py", "scripts/confirm_pfl3.py", "docs/PFL3-DEVELOPMENT.md", str(study.PLAN))


def inputs():
    import h5py
    import sklearn

    return {"files": {k: maze.digest(ROOT / k) for k in FILES},
            "sources": archive.catalog(ROOT), "folds": study.folds(ROOT)[1],
            "python": platform.python_version(), "numpy": np.__version__,
            "h5py": h5py.__version__, "sklearn": sklearn.__version__,
            "threads": [os.environ.get(k) for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS")]}


def lock(folder, revision):
    info = inputs()
    if info["threads"] != ["1", "1"]:
        raise ValueError("Use one OpenBLAS and one OpenMP thread for this fit.")
    print("Recomputing only the July 1 folds.", flush=True)
    pilot = study.development(ROOT)
    # The locked decision still requires a separate day. Check the prescreen before consuming it.
    if (pilot["windows"] != 136266 or pilot["controls"] != 1404 or pilot["excluded"]
            or not np.allclose(pilot["means"][stats.PRIMARY], [84.6078, 56.9429], atol=.0002, rtol=0)
            or pilot["both"] < 4 or pilot["joint"] <= 0):
        raise ValueError("July 1 prescreen failed. The other day was not opened.")
    print(study.markdown(pilot), flush=True)
    print("Fitting the motion trees and partial fluorescence corrections on July 1.", flush=True)
    params = {"base": model.fit(model.prepare(ROOT)), "context": context.fit(context.prepare(ROOT))}
    study._source(params["base"])
    if (info != inputs() or git("rev-parse", "HEAD") != revision or git("status", "--porcelain")):
        raise ValueError("PFL3 source changed during preparation.")
    new(folder / "development.json", pilot)
    new(folder / "fit.json", params)
    new(ROOT / study.LOCK, {"source_revision": revision, "created_utc": now(), "inputs": info,
                            "fit_sha256": maze.digest(folder / "fit.json"),
                            "development_sha256": maze.digest(folder / "development.json"),
                            "primary": "Smaller gain over the separately best RMSE and MAE controls in deg/s",
                            "competitors": len(context.CONTROLS), "required": list(stats.RULES)})
    print("Locked the single July 3 comparison.", flush=True)


def score(folder, revision):
    path = ROOT / study.LOCK
    lock = json.loads(path.read_text())
    if (git("rev-parse", "HEAD^") != lock["source_revision"]
            or git("diff", "--name-only", "HEAD^", "HEAD") != str(study.LOCK)
            or git("diff", "--diff-filter=A", "--name-only", "HEAD^", "HEAD") != str(study.LOCK)):
        raise ValueError("Only the commit adding the PFL3 lock can score.")
    if (inputs() != lock["inputs"] or list(stats.RULES) != lock["required"]
            or len(context.CONTROLS) != lock["competitors"]):
        raise ValueError("The frozen PFL3 inputs changed.")
    params = study.check_fit(ROOT, lock)
    start = {"started_utc": now(), "score_commit": revision, "lock_sha256": maze.digest(path)}
    new(folder / "started.json", start)
    try:
        rows = []
        for data in archive._reserved(ROOT):
            name, fly = data[:2]
            try:
                r = context.expanded(data)
            except features.Unusable as exc:
                record = {"session": name, "fly": fly, "excluded": str(exc)}
            else:
                record = stats.evaluate(r, params["base"], params["context"])
                del r
            new(folder / (name + ".json"), record)
            rows.append(record)
            print("Stored", name, flush=True)
        result = stats.summarize(rows)
        if not result["excluded"] and tuple(result["checks"]) != stats.RULES:
            raise ValueError("PFL3 decision incomplete.")
        new(folder / "decision.json", result)
        keys = ["started", "decision", *(row["session"] for row in rows)]
        hashes = {k: maze.digest(folder / (k + ".json")) for k in keys}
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
    if (ROOT / study.SEAL).exists() or any((folder / f"{k}.json").exists() for k in ("started", "decision", "failed")):
        raise ValueError("PFL3 test consumed. Verify with toolkit.py pfl3-steering.")
    if git("branch", "--show-current") != "research/notebooks" or git("status", "--porcelain"):
        raise ValueError("Use a clean research/notebooks checkout.")
    if args.stage == "lock" and (ROOT / study.LOCK).exists():
        raise ValueError("PFL3 comparison already locked.")
    folder.mkdir(exist_ok=True, parents=True)
    {"lock": lock, "score": score}[args.stage](folder, git("rev-parse", "HEAD"))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
