"""One locked transfer decision. Recheck saved record scores without reading target recordings."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from digitalfly import maze

RUN = Path("runs/audit/maze-20261221")
LOCK = Path("docs/MAZE-LOCK.json")
SEAL = Path("docs/MAZE-CHECKSUMS.json")
MANIFEST = Path("data/recordings/maze-downloads.json")
BOOTSTRAPS = 20_000
SEED = 20261221
MIN_GAIN = .001
MIN_RECORDS = 20


def recording(root, name):
    if name not in (maze.SOURCE, *maze.SIMULATIONS, *maze.TARGETS):
        raise ValueError("Unknown maze cohort.")
    filename = f"Turndata_{name}.mat"
    items = [r for r in json.loads((root / MANIFEST).read_text()) if r["name"] == filename]
    if len(items) != 1:
        raise ValueError(f"Expected one manifest entry for {name}.")
    return root / ".cache/recordings/lebovich2024" / filename, items[0]["sha256"]


def measure(root, name, *, seen=()):
    return maze.load(*recording(root, name), seen=seen, simulation=name in maze.SIMULATIONS)


def describe(sample):
    rows = sample["rows"]
    counts = sample["counts"]
    if (counts["eligible"] != len(rows) or counts["choices"] != sum(r["n"] for r in rows)
            or len(set(r["row"] for r in rows)) != len(rows)):
        raise ValueError("Inconsistent record counts.")
    result = {"cohort": sample["cohort"], "records": len(rows), "choices": counts["choices"]}
    if not rows:
        return result
    for key in ("reference_loss", "updated_loss", "same_arm_loss", "position_loss",
                "reference_brier", "updated_brier", "reference_accuracy", "updated_accuracy", "gain"):
        result[key] = float(np.mean([r[key] for r in rows]))
    if all("donor_loss" in r for r in rows):
        result["donor_loss"] = float(np.mean([r["donor_loss"] for r in rows]))
    gains = np.array([r["gain"] for r in rows])
    if (not all(np.isfinite(v) for k, v in result.items() if k != "cohort")
            or any(abs(r["reference_loss"] - r["updated_loss"] - r["gain"]) > 1e-12 for r in rows)):
        raise ValueError("Invalid scores or paired differences.")
    result.update(improved=int((gains > 0).sum()), median_gain=float(np.median(gains)),
                  median_lead_s=float(np.median([r["median_seconds_left"] for r in rows])),
                  row_groups=len({r["row"] // 48 for r in rows}))
    if len(rows) > 5:
        result["without_top_five"] = float(np.sort(gains)[:-5].mean())
    return result


def _interval(samples, *, groups=False):
    """Every file keeps equal weight. Resampled row groups retain all member records."""
    rng = np.random.default_rng(SEED + int(groups))
    joint = np.zeros(BOOTSTRAPS)
    for sample in samples:
        rows = sample["rows"]
        gain = np.array([r["gain"] for r in rows])
        labels = [r["row"] // 48 if groups else r["row"] for r in rows]
        _, index, n = np.unique(labels, return_inverse=True, return_counts=True)
        total = np.bincount(index, weights=gain)
        for block in range(0, BOOTSTRAPS, 512):
            k = min(512, BOOTSTRAPS - block)
            select = rng.integers(len(n), size=(k, len(n)))
            joint[block:block + k] += total[select].sum(1) / n[select].sum(1)
    return np.quantile(joint / len(samples), [.025, .975]).tolist()


def decide(samples, seen=()):
    """All gates apply to the single, equally stratified comparison."""
    if tuple(s["cohort"] for s in samples) != maze.TARGETS:
        raise ValueError("The complete ordered set of confirmation samples is required.")
    previous = set(seen)
    problems = []
    table = []
    for s in samples:
        table.append(describe(s))
        c = s["counts"]
        name = s["cohort"]
        if c["eligible"] < MIN_RECORDS:
            problems.append(f"{name} has fewer than {MIN_RECORDS} records")
        if c.get("label_disagreement", 0) + c.get("invalid_label", 0) > .01 * c["choices"]:
            problems.append(f"{name} exceeds the label error limit")
        for row in s["rows"]:
            if row["fingerprint"] in previous:
                raise ValueError("An eligible record occurs more than once.")
            previous.add(row["fingerprint"])
    result = {"command": "maze-study", "phase": "confirmation", "rows": table,
              "exclusions": {s["cohort"]: s["counts"] for s in samples}, "problems": problems}
    if problems:
        return dict(result, status="inconclusive")
    gain = float(np.mean([t["gain"] for t in table]))
    interval = _interval(samples)
    scores = {k: float(np.mean([t[k] for t in table])) for k in
              ("reference_loss", "updated_loss", "same_arm_loss", "position_loss", "donor_loss",
               "reference_brier", "updated_brier", "reference_accuracy", "updated_accuracy", "without_top_five")}
    rules = {"each_improves": all(t["gain"] > 0 for t in table),
             "minimum_gain": gain >= MIN_GAIN, "lower_above_zero": interval[0] > 0,
             "beats_chance": bool(scores["updated_loss"] < np.log(2)),
             "beats_position": scores["updated_loss"] < scores["position_loss"],
             "beats_each_donor": all(t["updated_loss"] < t["donor_loss"] for t in table)}
    return dict(result, status="pass" if all(rules.values()) else "fail", rules=rules,
                gain=gain, interval=interval, row_group_interval=_interval(samples, groups=True),
                means=scores, bootstrap_draws=BOOTSTRAPS, seed=SEED)


def development(root):
    """Keep discovery separate even if every raw member is available locally."""
    records, counts = measure(root, maze.SOURCE)
    sample = {"cohort": maze.SOURCE, "rows": maze.cross_validate(records), "counts": counts}
    return {"command": "maze-study", "phase": "development", "status": "exploratory",
            "rows": [describe(sample)], "exclusions": {maze.SOURCE: counts}}


def saved(root):
    """Verify the sealed local scores. No loading raw confirmation data, and no fallback to scoring."""
    if not (root / SEAL).is_file():
        raise ValueError("No sealed maze result is installed. Use --development for a source-only screen.")
    seal = json.loads((root / SEAL).read_text())
    if maze.digest(root / LOCK) != seal["lock_sha256"]:
        raise ValueError("The maze lock has changed.")
    folder = root / RUN
    for key in ("fit", "started", *maze.TARGETS, "decision"):
        path = folder / (key + ".json")
        if not path.is_file() or maze.digest(path) != seal["sha256"][key]:
            raise ValueError(f"Missing or modified maze receipt: {key}.")
    fit = json.loads((folder / "fit.json").read_text())
    samples = [json.loads((folder / (name + ".json")).read_text()) for name in maze.TARGETS]
    expected = json.loads((folder / "decision.json").read_text())
    if decide(samples, fit["source_fingerprints"]) != expected:
        raise ValueError("Saved maze decision disagrees with record-level checks.")
    return {**expected, "lock_sha256": seal["lock_sha256"], "score_commit": seal["score_commit"]}


def markdown(result):
    dev = result["phase"] == "development"
    lines = ["# Y-maze exit forecast", "",
             "Development only, seven folds split by record." if dev else
             "Frozen transfer, checked from the sealed record scores.",
             "", f"**Result** · {result['status']}", "",
             "Binary log loss in nats per completed choice, equally weighted by record. "
             "Positive gain means the updated count improved on the reference.", "",
             "| Recording | Records | Choices | Position | Reference | Updated | Same arm | Donor | Gain |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for row in result["rows"]:
        values = [f"{row[k]:.6f}" if k in row else "–" for k in
                  ("position_loss", "reference_loss", "updated_loss", "same_arm_loss", "donor_loss", "gain")]
        lines.append(f"| {row['cohort']} | {row['records']} | {row['choices']} | " + " | ".join(values) + " |")
    if "interval" in result:
        lo, hi = result["interval"]
        lines += ["", f"Equal-file gain **{result['gain']:.6f}**. Paired record bootstrap 95% interval "
                  f"**{lo:.6f} to {hi:.6f}**."]
        if result["status"] == "fail":
            lines += ["", "Failed checks include " + ", ".join(
                k.replace("_", " ") for k, v in result["rules"].items() if not v) + "."]
    if result.get("problems"):
        lines += ["", *result["problems"]]
    lines += ["", "This engineered forecast uses earlier visits and centroid motion. "
              "Each fly remained in one arena. These data cannot distinguish memory, geometry and tracking.",
              "", "Source · [Lebovich et al., 2024](https://doi.org/10.5281/zenodo.13352340), CC BY 4.0. "
              "These are newly derived forecasts of recorded behavior."]
    return "\n".join(lines) + "\n"
