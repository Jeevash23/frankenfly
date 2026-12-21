"""Public access to the July 1 pilot and sealed July 3 steering comparison."""
from __future__ import annotations

import json
from pathlib import Path

from . import pfl3_archive as archive, pfl3_context as context, pfl3_stats as stats
from .maze import digest

RUN = Path("runs/audit/pfl3-steering-20261221")
FOLDS = Path("runs/audit/pfl3-development")
PLAN = Path("docs/PFL3-PLAN.md")
LOCK = Path("docs/PFL3-LOCK.json")
SEAL = Path("docs/PFL3-CHECKSUMS.json")
FOLD_FILES = ("backend/src/digitalfly/pfl3_archive.py", "backend/src/digitalfly/pfl3_features.py",
              "backend/src/digitalfly/pfl3_model.py", "scripts/fit_pfl3_development.py", str(archive.MANIFEST))


def folds(root):
    code = {k: digest(root / k) for k in FOLD_FILES}
    models, hashes = {}, {}
    for fly in archive.EARLY:
        path = FOLDS / f"without-{fly}.json"
        if not (root / path).is_file():
            raise ValueError("Missing July 1 fits. Prepare development folds with scripts/fit_pfl3_development.py.")
        hashes[str(path)] = digest(root / path)
        saved = json.loads((root / path).read_text())
        expected = [s for s, i in archive.SESSIONS.items() if i in archive.EARLY and i != fly]
        if saved["files"] != code or saved["model"]["source"] != expected:
            raise ValueError("The July 1 training split or software changed.")
        models[fly] = saved["model"]
    return models, hashes


def development(root):
    fits, hashes = folds(root)
    if (root / LOCK).is_file():
        lock = json.loads((root / LOCK).read_text())
        if hashes != lock["inputs"]["folds"]:
            raise ValueError("The July 1 fold hashes differ from the locked set.")
    train = context.prepare(root)
    extensions = {i: context.fit([row for row in train if row["fly"] != i]) for i in archive.EARLY}
    records = []
    for data in archive.development(root):
        i = data[1]
        records.append(stats.evaluate(context.expanded(data), fits[i], extensions[i]))
    return stats.summarize(records, development=True)


def _read(path, expected):
    if not path.is_file() or digest(path) != expected:
        raise ValueError(f"Missing or changed PFL3 receipt {path.name}.")
    return json.loads(path.read_text())


def _source(model):
    if (model["source"] != [s for s, i in archive.SESSIONS.items() if i in archive.EARLY]
            or model["flies"] != list(archive.EARLY)):
        raise ValueError("Unexpected training session identity.")


def check_fit(root, lock):
    folder = root / RUN
    params = _read(folder / "fit.json", lock["fit_sha256"])
    _source(params["base"])
    if params["context"]["source"] != params["base"]["source"]:
        raise ValueError("PFL3 training sources disagree.")
    _read(folder / "development.json", lock["development_sha256"])
    return params


def saved(root):
    """Verify one-shot receipts and recompute the decision from sums without accessing any recording."""
    if not (root / SEAL).is_file():
        raise ValueError("No sealed PFL3 report. No scoring was started.")
    seal = json.loads((root / SEAL).read_text())
    lock = _read(root / LOCK, seal["lock_sha256"])
    inputs = lock["inputs"]["files"]
    _read(root / archive.MANIFEST, inputs[str(archive.MANIFEST)])
    if digest(root / PLAN) != inputs[str(PLAN)]:
        raise ValueError("The locked PFL3 decision rule changed.")
    folder = root / RUN
    if (folder / "failed.json").exists():
        raise ValueError("Conflicting PFL3 receipts.")
    check_fit(root, lock)
    expected = seal["sha256"]
    sessions = [k for k, v in archive.SESSIONS.items() if v in archive.RESERVED]
    if set(expected) != {"started", "decision", *sessions}:
        raise ValueError("Incorrect set of PFL3 session receipts.")
    start = _read(folder / "started.json", expected["started"])
    if start != {k: seal[k] for k in ("started_utc", "score_commit", "lock_sha256")}:
        raise ValueError("PFL3 start and completion records disagree.")
    rows = [_read(folder / (s + ".json"), expected[s]) for s in sessions]
    result = stats.summarize(rows)
    recorded = _read(folder / "decision.json", expected["decision"])
    if recorded != result:
        raise ValueError("The PFL3 decision could not be reproduced from stored sums.")
    return result


def markdown(result):
    return stats.markdown(result)
