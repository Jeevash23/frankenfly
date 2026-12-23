"""Read-only relay-map report. The public entry points cannot score the reserved graph."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import relay_data as data, relay_model as model, relay_score as score
from .maze import digest

LOCK = Path("docs/RELAY-LOCK.json")
SEAL = Path("docs/RELAY-CHECKSUMS.json")
PLAN = Path("docs/RELAY-PLAN.md")
RUN = Path("runs/audit/relay-map-20261222")
RECEIPTS = ("started.json", "paths.npz", "profile.npz", "inventory.json", "decision.json")


def development(root):
    paths = data.development(root)
    bank, _ = model.prepare(paths, model.PILOT_DRAWS)
    return score.compare(bank, model.targets(paths, mirror=True), paths.names, mirror=True)


def _verify(path, expected):
    if path.is_symlink() or not path.is_file() or digest(path) != expected:
        raise ValueError(f"Missing or changed relay comparison file {path.name}.")


def _read(path, expected):
    _verify(path, expected)
    return json.loads(path.read_text())


def _arrays(path, expected):
    _verify(path, expected)
    with np.load(path, allow_pickle=False) as archive:
        if len(archive.files) != len(set(archive.files)):
            raise ValueError("Duplicate relay array.")
        return {key: archive[key] for key in archive.files}


def predictions(root, lock):
    folder = root / RUN
    if (lock["required"] != list(score.CHECKS) or lock["families"] != list(model.FAMILIES)
            or lock["references"] != list(model.REFERENCES)
            or lock["draws"] != model.DRAWS or lock["seed"] != model.SEED):
        raise ValueError("Comparison differs from the registered relay design.")
    for path in (data.PANEL, data.MALE, data.BANC, PLAN):
        _verify(root / path, lock["inputs"]["files"][str(path)])
    dev = _read(folder / "development.json", lock["development_sha256"])
    if (dev["status"] != "exploratory" or set(dev["checks"]) != set(score.CHECKS)
            or not all(dev["checks"].values())):
        raise ValueError("Missing or failed relay development screen.")
    bank = _arrays(folder / "bank.npz", lock["bank_sha256"])
    if tuple(bank["names"]) != data.labels(root)[1] or float(bank["scale"]) != dev["scale"]:
        raise ValueError("BANC panel or calibration differs from development.")
    return bank


def saved(root):
    """Recompute every metric and rule from the two sealed arrays. Neither raw graph is needed."""
    if not (root / SEAL).is_file():
        raise ValueError("No sealed relay comparison. No evaluation was started.")
    folder = root / RUN
    seal = json.loads((root / SEAL).read_text())
    hashes = seal["sha256"]
    if set(hashes) != set(RECEIPTS) or (folder / "failed.json").exists():
        raise ValueError("Conflicting or incomplete relay receipts.")
    lock = _read(root / LOCK, seal["lock_sha256"])
    start = _read(folder / "started.json", hashes["started.json"])
    if start != {key: seal[key] for key in ("started_utc", "score_commit", "lock_sha256")}:
        raise ValueError("Relay start and completion records disagree.")
    bank = predictions(root, lock)
    _verify(folder / "paths.npz", hashes["paths.npz"])
    target = _arrays(folder / "profile.npz", hashes["profile.npz"])
    inventory = _read(folder / "inventory.json", hashes["inventory.json"])
    names = data.labels(root)[1]
    if tuple(inventory["types"]) != names or inventory["support"] != target["support"].tolist():
        raise ValueError("Target panel or coverage differs from the relay receipt.")
    recorded = _read(folder / "decision.json", hashes["decision.json"])
    result = score.compare(bank, target, names)
    if recorded != result:
        raise ValueError("The sealed relay decision did not reproduce.")
    return result


markdown = score.markdown
csv_rows = score.csv_rows
