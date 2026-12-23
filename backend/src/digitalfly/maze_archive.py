"""Verify an interrupted study from its original receipts without treating a subset as a test.

The frozen scorer and its decision code stay unchanged. This reader cannot inspect
a recording, compute a replacement decision or resume an interrupted evaluation.
"""
import json
from pathlib import Path

from . import maze, maze_study as study

STOP = Path("docs/MAZE-STOP.json")


def saved(root):
    if not (root / STOP).is_file():
        return study.saved(root)
    if (root / study.SEAL).exists():
        raise ValueError("Conflicting completed and stopped maze records.")
    stop = json.loads((root / STOP).read_text())
    first, second, third = maze.TARGETS
    keys = {"fit", "started", first, "failed"}
    folder = root / study.RUN
    if (stop["status"] != "inconclusive" or stop["completed"] != [first]
            or stop["failed_at"] != second or stop["unreached"] != [third]
            or maze.digest(root / study.LOCK) != stop["lock_sha256"]
            or set(stop["sha256"]) != keys or {p.stem for p in folder.glob("*.json")} != keys):
        raise ValueError("Missing or inconsistent stopped maze records.")
    records = {}
    for key in keys:
        path = folder / (key + ".json")
        if maze.digest(path) != stop["sha256"][key]:
            raise ValueError(f"Modified stopped maze receipt: {key}.")
        records[key] = json.loads(path.read_text())
    lock = json.loads((root / study.LOCK).read_text())
    sample = records[first]
    if (lock["fit_sha256"] != stop["sha256"]["fit"] or lock["order"] != list(maze.TARGETS)
            or records["started"] != {k: stop[k] for k in ("score_commit", "started_utc", "lock_sha256")}
            or records["failed"]["at"] != stop["stopped_utc"]
            or records["failed"]["error"] != f"Unexpected trajectory layout in Turndata_{second}.mat"
            or sample["cohort"] != first):
        raise ValueError("Stopped maze receipts disagree with the lock or failure.")
    fingerprints = set(records["fit"]["source_fingerprints"])
    for row in sample["rows"]:
        if row["fingerprint"] in fingerprints:
            raise ValueError("Repeated maze record.")
        fingerprints.add(row["fingerprint"])
    return {"command": "maze-study", "phase": "confirmation", "status": "inconclusive",
            "completed": [first], "required": list(maze.TARGETS), "rows": [study.describe(sample)],
            "lock_sha256": stop["lock_sha256"], "score_commit": stop["score_commit"],
            "exclusions": {first: sample["counts"]}, "failure": records["failed"],
            "problems": [f"Only {first} was scored. The locked reader rejected the layout of {second} "
                         f"before decoding its trajectories. The run never reached {third}. "
                         "The required three-file comparison is unavailable. No retry or replacement."]}


def markdown(result):
    if "failure" not in result:
        return study.markdown(result)
    return study.markdown(result).replace("Frozen transfer, checked from the sealed record scores.",
                                          "Interrupted transfer. One of three files scored. "
                                          "The numbers below are descriptive only.")
