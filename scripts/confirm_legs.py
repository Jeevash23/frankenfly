"""One-use local study driver. The reporting CLI has no link to these stages."""
import argparse
import csv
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

from digitalfly import leg_receipt as receipt, leg_projection as graph, leg_study as study, maze  # noqa: E402

FILES = ("backend/src/digitalfly/leg_projection.py", "backend/src/digitalfly/leg_motion.py",
         "backend/src/digitalfly/leg_study.py", "backend/src/digitalfly/leg_receipt.py",
         "backend/src/digitalfly/_tracking_columns.py", "backend/src/digitalfly/nulls.py",
         "backend/src/digitalfly/vnc.py", "backend/src/digitalfly/maze.py", "scripts/confirm_legs.py",
         "scripts/confirm_maze.py", "docs/LEG-PLAN.md", "docs/LEG-DESIGN.md",
         "data/banc/downloads.json", "data/banc/descending-downloads.json",
         str(receipt.MANIFEST), str(receipt.SELECTION))


def verify_index():
    """Validate selection and identity using archive metadata alone. No response fields."""
    cache = ROOT / ".cache/recordings/braun2024"
    entries = json.loads((ROOT / receipt.MANIFEST).read_text())
    for entry in entries:
        if entry["name"].endswith(".csv") and maze.digest(cache / entry["name"]) != entry["sha256"]:
            raise ValueError("Unexpected study index.")
    if {e["name"] for e in entries if e["name"].endswith(".csv")} != {
            "predictions_summary_df.csv", "headless_summary_df.csv"}:
        raise ValueError("Study indexes incomplete.")
    groups = {}
    with (cache / "predictions_summary_df.csv").open() as f:
        for row in csv.DictReader(f):
            key = Path(row["fly_dir"]).name + "_novideo.tar.gz"
            if (row["head"].upper() in ("FALSE", "0") and row["laser_power"] == "10"
                    and row["stim_location"] == "t1" and row["CsChrimson"] in graph.LINES):
                groups.setdefault(key, []).append(row)
    if len(entries) != 35 or len({e["name"] for e in entries}) != len(entries):
        raise ValueError("Incomplete or duplicate archive inventory.")
    picked, fly_ids = set(), set()
    for dev in (True, False):
        for row, path, _ in receipt.archives(ROOT, development=dev):
            tracks = groups.get(path.name, [])
            ids = {r["fly_id"] for r in tracks}
            if len(ids) != 1 or ids & fly_ids or {r["CsChrimson"] for r in tracks} != {row["line"]}:
                raise ValueError("Ambiguous or repeated fly identity.")
            fly_ids.update(ids)
            for key, sessions in row["sessions"].items():
                if sorted(r["trial_name"] for r in tracks if "headless-" + r["walkon"] == key) != sessions:
                    raise ValueError("Session selection differs from metadata.")
            if not dev:
                picked.add(path.name)
    pilot = next(e["name"] for e in entries if e["url"].endswith("/7351934"))
    if picked != {k for k, rows in groups.items() if k != pilot
                  and {"ball", "no"}.issubset({r["walkon"] for r in rows})}:
        raise ValueError("Reserved fly selection differs from the published indexes.")
    crosswalk, = json.loads((ROOT / "data/banc/descending-downloads.json").read_text())
    path = ROOT / ".cache/banc" / crosswalk["name"]
    if maze.digest(path) != crosswalk["sha256"]:
        raise ValueError("Changed BANC crosswalk.")
    roots = {"720575940616185531", "720575940624319124"}
    with path.open() as f:
        matches = [r for r in csv.DictReader(f) if r["match_id"] in roots and r["valid"] == "t"]
    if ({r["match_id"] for r in matches} != roots or {r["match_cell_type"] for r in matches} != {"DNg62"}):
        raise ValueError("Unresolved aDN1 mapping.")


def inputs():
    import pyarrow as pa
    verify_index()
    files = {name: maze.digest(ROOT / name) for name in FILES}
    for development in (True, False):
        for _, path, sha in receipt.archives(ROOT, development=development):
            if maze.digest(path) != sha:
                raise ValueError(f"Input mismatch: {path.name}")
    return {"files": files, "python": platform.python_version(), "numpy": np.__version__,
            "scipy": scipy.__version__, "pyarrow": pa.__version__,
            "threads": os.environ.get("OPENBLAS_NUM_THREADS", "unset")}


def lock(folder, revision):
    meta = inputs()
    bank = graph.bank(graph.compile_graph(ROOT))
    if len(set(bank["digests"])) != len(bank["prediction"]):
        raise ValueError("Repeated control graphs.")
    # All inputs to the development screen precede the one-use boundary.
    pilots = [receipt.measure(*args) for args in receipt.archives(ROOT, development=True)]
    development = study.summarize(pilots, bank, development=True)
    fingerprints = [s["trace_sha256"] for r in pilots for s in r["sessions"].values()]
    new(folder / "bank.json", bank)
    new(folder / "development.json", development)
    new(ROOT / receipt.LOCK, {"source_revision": revision, "created_utc": now(),
                             "inputs": meta, "bank_sha256": maze.digest(folder / "bank.json"),
                             "development_sha256": maze.digest(folder / "development.json"),
                             "excluded": fingerprints, "seed": graph.SEED, "draws": graph.DRAWS,
                             "primary": "Signed spatial interaction similarity across five lines",
                             "decision": "Every gate in LEG-PLAN.md required."})
    print(receipt.markdown(development))


def score(folder, revision):
    p = ROOT / receipt.LOCK
    lock = json.loads(p.read_text())
    if (git("rev-parse", "HEAD^") != lock["source_revision"]
            or git("diff", "--name-only", "HEAD^", "HEAD") != str(receipt.LOCK)
            or git("diff", "--diff-filter=A", "--name-only", "HEAD^", "HEAD") != str(receipt.LOCK)):
        raise ValueError("Run only at the commit adding this lock to its exact source revision.")
    if (inputs() != lock["inputs"]
            or maze.digest(folder / "development.json") != lock["development_sha256"]):
        raise ValueError("Locked inputs changed.")
    bank = receipt._bank(ROOT)
    started = {"started_utc": now(), "score_commit": revision, "lock_sha256": maze.digest(p)}
    new(folder / "started.json", started)  # Before opening any confirmation tar members.
    records = []
    seen = set(lock["excluded"])
    try:
        for args in receipt.archives(ROOT, development=False):
            record = receipt.measure(*args)
            for s in record["sessions"].values():
                if s["trace_sha256"] in seen:
                    raise ValueError("A previously used tracking sequence was encountered.")
                seen.add(s["trace_sha256"])
            new(folder / (str(record["file_id"]) + ".json"), record)
            records.append(record)
        decision = study.summarize(records, bank)
        new(folder / "decision.json", decision)
        keys = ["started", *(str(r["file_id"]) for r in records), "decision"]
        hashes = {key: maze.digest(folder / (key + ".json")) for key in keys}
        new(ROOT / receipt.SEAL, {**started, "finished_utc": now(), "sha256": hashes})
        print(receipt.markdown(decision))
    except Exception as exc:
        new(folder / "failed.json", {"at": now(), "error": str(exc), "type": type(exc).__name__})
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["lock", "score"])
    args = parser.parse_args()
    folder = ROOT / receipt.RUN
    if (folder / "started.json").exists() or (ROOT / receipt.SEAL).exists():
        raise ValueError("Single-use confirmation consumed. Use toolkit.py leg-response.")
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
