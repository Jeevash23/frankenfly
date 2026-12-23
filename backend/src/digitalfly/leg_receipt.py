"""Local releases of the five-line comparison. Never reopen held-out behavior in the toolkit."""
from __future__ import annotations

import json
from pathlib import Path

from . import leg_motion, leg_study, leg_projection, maze

RUN = Path("runs/audit/leg-response-20261221")
LOCK = Path("docs/LEG-LOCK.json")
SEAL = Path("docs/LEG-CHECKSUMS.json")
MANIFEST = Path("data/recordings/leg-downloads.json")
SELECTION = Path("data/recordings/leg-selection.json")
PILOTS = {7351934: ("DNa01", "003_nohead_t1_p10"),
          7351943: ("DNa02", "002_nohead_t1_p10"),
          7351922: ("DNg14", "004_nohead_t1_p10"),
          7351925: ("DNg14", "003_nohead_t1_p10")}


def selection(root):
    chosen = json.loads((root / SELECTION).read_text())
    ids = {r["file_id"] for r in chosen}
    if len(chosen) != 29 or len(ids) != 29 or ids.intersection(PILOTS):
        raise ValueError("Driver-line selection overlaps development, repeats a file or is incomplete.")
    if (sum(len(r["sessions"]["headless-ball"]) for r in chosen) != 31
            or {r["line"] for r in chosen} != set(leg_projection.LINES)):
        raise ValueError("Unexpected session selection.")
    return chosen


def archives(root, *, development):
    manifest = json.loads((root / MANIFEST).read_text())
    entries = {int(e["url"].split("/")[-1]): e for e in manifest if e["name"].endswith("_novideo.tar.gz")}
    todo = ([{"file_id": i, "line": line, "sessions": {"headless-ball": [key]}}
             for i, (line, key) in PILOTS.items()] if development else selection(root))
    for r in todo:
        if r["file_id"] not in entries:
            raise ValueError("Missing recording manifest entry.")
        item = entries[r["file_id"]]
        name = item["name"]
        if (Path(name).name != name or (not development and any(
                item[k] != r[k] for k in ("name", "md5", "bytes")))):
            raise ValueError("Inconsistent archive selection.")
        yield r, root / ".cache/recordings/braun2024" / name, item["sha256"]


def measure(row, path, sha256):
    return {"line": row["line"], "file_id": row["file_id"],
            **leg_motion.archive(path, row["sessions"]["headless-ball"], sha256)}


def _bank(root):
    lock = json.loads((root / LOCK).read_text())
    path = root / RUN / "bank.json"
    if not path.is_file():
        raise ValueError("Missing leg response receipt bank.json. Saved results are not in the repository.")
    if maze.digest(path) != lock["bank_sha256"]:
        raise ValueError("Changed wiring predictions.")
    bank = json.loads(path.read_text())
    if bank["draws"] != leg_projection.DRAWS or bank["seed"] != leg_projection.SEED:
        raise ValueError("Incorrect number of controls or seed.")
    return bank


def development(root):
    bank = _bank(root)
    records = [measure(*args) for args in archives(root, development=True)]
    return leg_study.summarize(records, bank, development=True)


def saved(root):
    if not (root / SEAL).is_file():
        raise ValueError("The sealed leg-response report is not installed. No new scoring was requested.")
    receipt = json.loads((root / SEAL).read_text())
    if maze.digest(root / LOCK) != receipt["lock_sha256"]:
        raise ValueError("The leg-response lock has changed.")
    lock = json.loads((root / LOCK).read_text())
    for path in (SELECTION, MANIFEST):
        if maze.digest(root / path) != lock["inputs"]["files"][str(path)]:
            raise ValueError("The frozen archive list has changed.")
    bank = _bank(root)
    folder = root / RUN
    if (folder / "failed.json").exists():
        raise ValueError("Conflicting failure and completion receipts.")
    chosen = selection(root)
    files = ["started", *(str(r["file_id"]) for r in chosen), "decision"]
    for key in files:
        path = folder / (key + ".json")
        if not path.is_file() or maze.digest(path) != receipt["sha256"][key]:
            raise ValueError(f"Missing or modified leg response receipt: {key}.")
    start = json.loads((folder / "started.json").read_text())
    if start != {k: receipt[k] for k in ("lock_sha256", "started_utc", "score_commit")}:
        raise ValueError("The completion and start records disagree.")
    records = [json.loads((folder / (key + ".json")).read_text()) for key in files[1:-1]]
    seen = set(lock["excluded"])
    for r, q in zip(records, chosen):
        included, excluded = set(r["sessions"]), set(r["exclusions"])
        if included & excluded or (included | excluded) != set(q["sessions"]["headless-ball"]):
            raise ValueError("Incomplete or unexpected sessions.")
        for session in r["sessions"].values():
            if session["trace_sha256"] in seen:
                raise ValueError("Duplicate tracking sequence among development and confirmation sessions.")
            seen.add(session["trace_sha256"])
    if any((r["file_id"], r["line"]) != (q["file_id"], q["line"]) for r, q in zip(records, chosen)):
        raise ValueError("The receipt does not match the frozen comparison.")
    decision = json.loads((folder / "decision.json").read_text())
    if leg_study.summarize(records, bank) != decision:
        raise ValueError("The decision does not match the saved summaries.")
    return {**decision, "lock_sha256": receipt["lock_sha256"], "score_commit": receipt["score_commit"]}


def markdown(report):
    lines = ["# Which leg responds most?", "",
             ("Development records only." if report["phase"] == "development"
              else "One frozen five-line comparison, verified from local receipts."),
             "", f"**Decision** · {report['status']}", "",
             "Three right tibia–tarsus landmarks after bilateral stimulation in headless flies on a ball. "
             "Each fly has equal weight within its line. Each line contributes one profile.", ""]
    if not report["rows"]:
        lines.append("Insufficient coverage. See the counts and exclusions in the JSON.")
    else:
        scores = report["scores"]
        labels = {"weights": "Weight permutation", "degree": "Degree-preserving rewire",
                  "sign": "Sign shuffle", "target": "Target shuffle", "segment": "Matched segment and sign"}
        lines += ["Similarity compares line-by-leg differences after removing common line and leg means. "
                  "Larger is better. Each shuffled cell shows its median and the fraction matching or exceeding "
                  "the measured graph with the standard plus-one correction.", "",
                  "| Comparison | Signed | Rank p | Unsigned | Rank p |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        signed, unsigned = scores["signed"], scores["unsigned"]
        for title, key in (("Measured", "similarity"), ("Own, direct only", "direct")):
            lines.append(f"| {title} | {signed[key]:.4f} | – | {unsigned[key]:.4f} | – |")
        for key, title in labels.items():
            a, b = (m["controls"][key] for m in (signed, unsigned))
            lines.append(f"| {title} | {a['median']:.4f} | {a['rank_p']:.3f} | "
                         f"{b['median']:.4f} | {b['rank_p']:.3f} |")
        lines += [f"| Exact label assignments | – | {signed['assignment_p']:.4f} | – | "
                  f"{unsigned['assignment_p']:.4f} |"]
        for key, name in (("past", "Pre-stimulus movement"), ("trend", "Earlier trend"),
                          ("grooming", "Functional prior"), ("bilateral_linear", "Bilateral DNa02 linear reference")):
            value = report["baselines"][key]
            lines.append(f"| {name} | {value:.4f} | – | {value:.4f} | – |")
        lo, hi = report["interval"]
        lines += ["", f"Signed similarity 95% interval **{lo:.4f} to {hi:.4f}**, resampling flies within "
                  f"the observed lines. {signed['controls']['weights']['draws']} draws per family. "
                  "The unsigned score cannot change on a sign shuffle. Equal bilateral drive cancels in a "
                  "Rayshubskiy-style difference filter. There are no recorded spikes or yaw predictions here.", ""]
        if report["status"] == "fail":
            lines += ["Failed checks include " + ", ".join(
                k.replace("_", " ") for k, v in report["rules"].items() if not v) + ".", ""]
        lines += ["| Line | Flies | Pulses | Largest predicted share | Most positive change |",
                  "| --- | ---: | ---: | --- | --- |"]
        for row in report["rows"]:
            lines.append(f"| {row['line']} | {row['flies']} | {row['pulses']} | "
                         f"{row['predicted_top'].replace('_', ' ')} | {row['observed_top'].replace('_', ' ')} |")
        lines += ["", f"Largest-leg matches for the signed model **{signed['matches']} of {len(report['rows'])}**. "
                  f"Similarity without the thoracic reference was {report['signed_camera']:.4f}. "
                  "A largest change may be the smallest decrease. The decision uses the whole pattern.",
                  "", "| Omitted line | Signed similarity in remaining lines |", "| --- | ---: |"]
        for row in report["rows"]:
            if row["similarity_without"] is not None:
                lines.append(f"| {row['line']} | {row['similarity_without']:.4f} |")
    lines += ["", f"Eligible sessions **{report['sessions']}**. "
              f"Excluded sessions **{sum(len(v) for v in report['discarded'].values())}**. "
              f"Pulses dropped within eligible sessions **{sum(len(v) for v in report['dropped_pulses'].values())}**.",
              "", "The engineered mapping measures sustained, camera-projected motion. Centered filtering "
              "and support from the ball limit the interpretation. A timing or force measurement is unavailable.",
              "", "Sources · [Braun et al.](https://doi.org/10.7910/DVN/6IL0X3), CC0, "
              "and [BANC](https://doi.org/10.7910/DVN/7WTH1N), CC BY 4.0. "
              "We derived new movement summaries and signed and unsigned projections."]
    return "\n".join(lines) + "\n"
