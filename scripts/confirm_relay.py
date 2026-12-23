"""One private anatomical lock and one score. Use toolkit.py relay-map to read the result."""
import argparse
import os
from pathlib import Path
import platform
import sys
import json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np  # noqa: E402
import scipy  # noqa: E402

from confirm_maze import git, new, now  # noqa: E402
from digitalfly import relay_data as data, relay_model as model, relay_score as stats, relay_study as study  # noqa: E402
from digitalfly.maze import digest  # noqa: E402

FILES = (str(data.PANEL), str(data.MALE), str(data.BANC), str(study.PLAN), "scripts/confirm_maze.py",
         "scripts/confirm_relay.py", "backend/src/digitalfly/maze.py", "backend/src/digitalfly/nulls.py",
         "backend/src/digitalfly/relay_data.py", "backend/src/digitalfly/relay_model.py",
         "backend/src/digitalfly/relay_score.py", "backend/src/digitalfly/relay_study.py")


def inputs():
    pa = data._arrow()[0]
    return {"files": {name: digest(ROOT / name) for name in FILES},
            "python": platform.python_version(), "numpy": np.__version__,
            "scipy": scipy.__version__, "pyarrow": pa.__version__}


def arrays(path, values):
    if any(a.dtype.hasobject for a in values.values()):
        raise ValueError("Object arrays are not permitted.")
    with path.open("xb") as handle:
        np.savez(handle, **values)
        handle.flush()
        os.fsync(handle.fileno())


def lock(folder, revision):
    info = inputs()
    # Verify bytes before freezing, without opening any target batch.
    data._paths(ROOT, data.MALE, (data.ANNOTATIONS, data.TRANSMITTERS, data.EDGES))
    paths = data.development(ROOT)
    dev, bank = model.prepare(paths, model.DRAWS, progress=lambda k: print("BANC", k, flush=True))
    for k in model.FAMILIES:
        dev[k] = dev[k][:model.PILOT_DRAWS]
    pilot = stats.compare(dev, model.targets(paths, mirror=True), paths.names, mirror=True)
    if not all(pilot["checks"].values()):
        raise ValueError("BANC prescreen failed. No transfer.")
    # Exercise the entire scoring path with a BANC proxy, including all 499 draws per family.
    stats.compare(bank, model.targets(paths, mirror=False), paths.names)
    if info != inputs() or revision != git("rev-parse", "HEAD") or git("status", "--porcelain"):
        raise ValueError("Source changed while preparing relay maps.")
    new(folder / "development.json", pilot)
    arrays(folder / "bank.npz", bank)
    frozen = {"source_revision": revision, "created_utc": now(), "inputs": info,
              "development_sha256": digest(folder / "development.json"), "bank_sha256": digest(folder / "bank.npz"),
              "primary": "Smaller of RMSE and MAE gains against the separately best anatomical references",
              "required": list(stats.CHECKS), "families": list(model.FAMILIES), "references": list(model.REFERENCES),
              "draws": model.DRAWS, "seed": model.SEED}
    study.predictions(ROOT, frozen)
    new(ROOT / study.LOCK, frozen)
    print(study.markdown(pilot))
    print("Locked the BANC predictions. No reserved graph measurements were opened.")


def score(folder, revision):
    path = ROOT / study.LOCK
    frozen = json.loads(path.read_text())
    if (git("rev-parse", "HEAD^") != frozen["source_revision"]
            or git("diff", "--name-only", "HEAD^", "HEAD") != str(study.LOCK)
            or git("diff", "--diff-filter=A", "--name-only", "HEAD^", "HEAD") != str(study.LOCK)
            or inputs() != frozen["inputs"]):
        raise ValueError("Scoring requires the commit adding only the original relay lock and the locked inputs.")
    bank = study.predictions(ROOT, frozen)
    start = {"started_utc": now(), "score_commit": revision, "lock_sha256": digest(path)}
    new(folder / "started.json", start)
    try:
        paths, counts = data._reserved(ROOT)
        # Local audit only. Store selected edges under compact integer indices, with no original body IDs.
        arrays(folder / "paths.npz", {"first": paths.first, "second": paths.second,
                                     "transmitter": paths.transmitter, "pool": paths.pool})
        target = model.targets(paths, mirror=False)
        arrays(folder / "profile.npz", target)
        new(folder / "inventory.json", {"types": list(paths.names), "support": target["support"].tolist(),
            "individual_labels": counts, "motors": np.bincount(paths.pool).tolist(), "relays": len(paths.transmitter),
            "first": len(paths.first), "second": len(paths.second)})
        result = stats.compare(bank, target, paths.names)
        if (tuple(result["checks"]) != stats.CHECKS or start["lock_sha256"] != digest(path)
                or inputs() != frozen["inputs"] or revision != git("rev-parse", "HEAD") or git("status", "--porcelain")):
            raise ValueError("Incomplete decision or altered relay inputs.")
        new(folder / "decision.json", result)
        hashes = {name: digest(folder / name) for name in study.RECEIPTS}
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
    if (ROOT / study.SEAL).exists() or any((folder / k).exists() for k in (*study.RECEIPTS, "failed.json")):
        raise ValueError("Relay comparison consumed. Verify with toolkit.py relay-map.")
    if git("branch", "--show-current") != "research/notebooks" or git("status", "--porcelain"):
        raise ValueError("Use a clean research/notebooks checkout.")
    if args.stage == "lock" and (ROOT / study.LOCK).exists():
        raise ValueError("Relay comparison already locked.")
    folder.mkdir(exist_ok=True, parents=True)
    {"lock": lock, "score": score}[args.stage](folder, git("rev-parse", "HEAD"))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
