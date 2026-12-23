"""Read and verify a sealed comparison without access to any reserved traces."""
from __future__ import annotations

import json
from pathlib import Path

from . import maze
from . import odor_archive as archive
from . import odor_rank as rank
from . import odor_study as study

RUN = Path("runs/audit/odor-rank-20261221")
LOCK = Path("docs/ODOR-LOCK.json")
SEAL = Path("docs/ODOR-CHECKSUMS.json")
LABELS = {
    "combined": "Both histories",
    "specific": "Same odor with optical controls",
    "general": "Other odors with optical controls",
    "zero": "Midrank",
    "repeat": "Copy earlier rank",
    "pre": "Before stimulation",
    "optical": "Before stimulation and local tissue",
    "rectified": "Rectified response",
    "same_rank": "Same rank, scaled",
    "other_mean": "Mean of other ranks, scaled",
    "specific_time": "Same odor with simpler optical controls",
    "general_time": "Other odors with simpler optical controls",
    "two_ranks": "Two ranks",
    "compact": "Both histories, summary features",
    "across_groups": "Other groups and same odor, summary features",
    "both_time": "Both histories with simpler optical controls",
}
RULES = {
    "gain_at_least_0.001": "Gain of at least 0.001",
    "positive_interval": "Positive lower interval bound",
    "two_thirds_of_flies": "Lower error in two thirds of flies against each history",
    "lower_absolute_error": "Lower absolute error against both histories",
    "beats_baselines": "Lower squared-error measure than every single-source baseline",
    "matched_controls": "Both matched control ranks at most 0.05",
    "survives_background_subtraction": "Positive gain after subtracting nearby fluorescence",
}


def _read(path, expected):
    if not path.is_file() or maze.digest(path) != expected:
        raise ValueError(f"Missing or modified odor receipt: {path.name}.")
    return json.loads(path.read_text())


def development(root):
    return study.develop(root)[-1]


def saved(root):
    """Recreate the decision from stored errors and matched-control summaries only."""
    if not (root / SEAL).is_file():
        raise ValueError("The sealed odor comparison is unavailable. No new scoring was requested.")
    receipt = json.loads((root / SEAL).read_text())
    lock = _read(root / LOCK, receipt["lock_sha256"])
    for path in (archive.SPLIT, archive.MANIFEST):
        _read(root / path, lock["inputs"]["files"][str(path)])
    if (lock["draws"], lock["seed"]) != (rank.DRAWS, rank.SEED):
        raise ValueError("The scoring constants differ from the lock.")
    folder = root / RUN
    if (folder / "failed.json").exists():
        raise ValueError("Conflicting failure and completion receipts.")
    for key in ("fit", "development"):
        _read(folder / (key + ".json"), lock[key + "_sha256"])
    keys = archive.partition(root)["reserved"]
    hashes = receipt["sha256"]
    if set(hashes) != {"started", "decision", *keys}:
        raise ValueError("Incomplete or inconsistent odor receipts.")
    start = _read(folder / "started.json", hashes["started"])
    if start != {k: receipt[k] for k in ("lock_sha256", "started_utc", "score_commit")}:
        raise ValueError("The completion and start records disagree.")
    seen = set(lock["excluded"])
    records = []
    for key in keys:
        r = _read(folder / (key + ".json"), hashes[key])
        expected = lock["inputs"]["recordings"][key]
        if ((r["fly"], r["driver"], r["date"], r["sha256"])
                != (key, key[:-1], expected["date"], expected["sha256"])):
            raise ValueError("The saved comparison does not match the planned fly.")
        archive.check_unique(r, seen)
        records.append(r)
    decision = _read(folder / "decision.json", hashes["decision"])
    if study.summarize(records) != decision:
        raise ValueError("The decision does not match the stored errors.")
    return {**decision, "lock_sha256": receipt["lock_sha256"], "score_commit": receipt["score_commit"]}


def markdown(result):
    n, dates = result["flies"], result["dates"]
    lines = ["# Repeat responses to odors", "",
             f"**{result['phase'].capitalize()} · {result['status']}**",
             "", f"{n} of {result['expected']} flies across {dates} recording dates. "
             f"{result['comparisons']:,} repeated odors and {result['region_pairs']:,} region pairs. "
             "Each animal has equal weight. Repeated regions are dependent observations.", ""]
    if result["phase"] == "development":
        lines += ["Each prediction leaves out the entire recording date. "
                  "Development was used to select features. The checks below are descriptive.", ""]
    else:
        lines += ["Coefficients were fit on the earlier years. Each new fly contributes its first usable "
                  "panel as context. The second panel supplies outcomes. No fit is updated on these flies.", ""]
    if result["channels"]:
        cell = result["channels"]["cell"]
        contrast = result["channels"]["contrast"]
        lo, hi = cell["interval"]
        lines += [f"Gain against the stronger single history **{cell['gain']:+.6f}** rank RMSE "
                  f"({100 * cell['gain']:+.3f} percentile points). Approximate 95% date bootstrap interval "
                  f"{lo:+.6f} to {hi:+.6f}. Short intervals based on very few dates can be misleading.", "",
                  f"Both histories beat same-odor history in {cell['wins']['specific']} of {n} flies "
                  f"and other-odor history in {cell['wins']['general']} of {n} flies. "
                  f"Gain after signed subtraction of local tissue was {contrast['gain']:+.6f}.", "",
                  "Lower rank errors are better. Spearman correlation is averaged over odors then flies. "
                  "The signed subtraction changes both the ranked outcome and earlier rank features.", "",
                  "| Earlier information | RMSE | MAE | Spearman | Subtracted RMSE |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        for key in study.MODELS:
            row = cell["models"][key]
            lines.append(f"| {LABELS[key]} | {row['rmse']:.6f} | {row['mae']:.6f} | "
                         f"{row['spearman']:.4f} | {contrast['models'][key]['rmse']:.6f} |")
        lines += ["", "| History shuffled within bins of the other | Median RMSE | Ties or better | Rank p |",
                  "| --- | ---: | ---: | ---: |"]
        for key, label in (("break_other", "Other odors"), ("break_same", "Same odor")):
            row = cell["controls"][key]
            lines.append(f"| {label} | {row['median']:.6f} | {row['equal_or_better']} of "
                         f"{row['draws']} | {row['rank_p']:.3f} |")
        lines += ["", "These shuffles diagnose dependence on matching. They do not preserve all correlations "
                  "between odors and do not provide a population test.", ""]
        if result["rules"]:
            lines += ["| Check | Met |", "| --- | --- |"]
            for key, label in RULES.items():
                lines.append(f"| {label} | {'Yes' if result['rules'][key] else 'No'} |")
        lines += ["", "| Fly | Date | Odors | Both | Same odor | Other odors |",
                  "| --- | --- | ---: | ---: | ---: | ---: |"]
        for row in result["rows"]:
            lines.append(f"| {row['fly']} | {row['date']} | {row['odors']} | {row['combined']:.6f} | "
                         f"{row['specific']:.6f} | {row['general']:.6f} |")
    if result["excluded"]:
        lines += ["", "Excluded recordings", ""] + [f"- {key} — {why}" for key, why in result["excluded"].items()]
    lines += ["", "The target is relative fluorescence in registered regions for a known odor. "
              "No simultaneous body movement is available. Optical contamination, registration and "
              "animal-specific differences remain possible explanations. There is no test of behavior, "
              "spikes or circuit mechanism here.", "",
              "Derived from [Chan et al.](https://doi.org/10.1016/j.celrep.2026.117911) "
              "and their [shared traces](https://doi.org/10.5281/zenodo.21821328), CC BY 4.0. "
              "We computed guarded responses, ranks and date-separated predictions."]
    return "\n".join(lines) + "\n"
