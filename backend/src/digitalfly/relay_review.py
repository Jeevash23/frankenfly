"""Descriptive comparisons after the single relay decision, calculated from the same sealed predictions."""
from __future__ import annotations

import json

import numpy as np

from . import relay_study as study, relay_score as score


def details(report, bank, profile):
    """Explain the difference against the nearest deterministic predictor. Never update a check."""
    if report["phase"] != "confirmation" or report["best"] != ["counts", "counts"]:
        return None
    if tuple(bank["names"]) != tuple(r["name"] for r in report["rows"]):
        raise ValueError("Mismatched relay comparison order.")
    x = bank["measured"][:, 0]
    y = profile[:, 0]
    counts = bank["counts"][:, 0]
    n = len(x)
    if n <= 10 or x.shape != (n, 6) or counts.shape != x.shape or y.shape != x.shape:
        raise ValueError("Incomplete six-nerve comparison.")

    def losses(a):
        return np.column_stack((((a - y)**2).mean(1), abs(a - y).mean(1)))

    def pooled(v):
        return np.mean(v, axis=0)**[.5, 1.]

    model, baseline = losses(x), losses(counts)
    for key, values in (("counts", baseline), ("measured", model)):
        row = report["methods"][key]
        if not np.allclose(pooled(values), [row["rmse"], row["mae"]], rtol=0, atol=score.TIE):
            raise ValueError("Contact-count errors do not match the sealed comparison.")

    def remaining(indices):
        return pooled(baseline[indices]) - pooled(model[indices])

    leave_one = np.stack([remaining(np.arange(n) != i) for i in range(n)])
    gains = baseline - model
    drop = {}
    for k in (5, 10):
        drop[str(k)] = [float(remaining(np.argsort(gains[:, j], kind="stable")[:-k])[j]) for j in range(2)]
    measured_rows = model**[.5, 1.]
    reference_rows = baseline**[.5, 1.]
    better = measured_rows < reference_rows - score.TIE
    return {"scope": "post_decision", "reference": "counts", "wins": better.sum(0).tolist(),
            "both": int(better.all(1).sum()), "neither": int((~better).all(1).sum()),
            "leave_one_min": leave_one.min(0).tolist(), "drop": drop, "predictions": counts.tolist()}


def saved(root):
    report = study.saved(root)
    folder = root / study.RUN
    seal = json.loads((root / study.SEAL).read_text())
    lock = study._read(root / study.LOCK, seal["lock_sha256"])
    bank = study._arrays(folder / "bank.npz", lock["bank_sha256"])
    target = study._arrays(folder / "profile.npz", seal["sha256"]["profile.npz"])
    extra = details(report, bank, target["profile"])
    return {**report, "review": extra} if extra is not None else report


def markdown(report):
    text = study.markdown(report)
    if "review" not in report:
        return text
    d = report["review"]
    lines = [
        "", "## Sensitivity to which types are included", "",
        "This comparison was added after the decision. The planned influence check used zero. "
        f"Here the reference is raw contact counts. The signed estimate reduced both errors in {d['both']} of "
        f"{report['n']} types. It reduced neither error in {d['neither']}. "
        "Positive values below favor the signed estimate. For each error remove the largest contributors to "
        "that error reduction. The sets can differ.", "",
        "| Types removed | RMSE gain | MAE gain |", "| --- | ---: | ---: |",
    ]
    for label, pair in (("One, worst case", d["leave_one_min"]), ("Five", d["drop"]["5"]), ("Ten", d["drop"]["10"])):
        lines.append(f"| {label} | {pair[0]:+.6f} | {pair[1]:+.6f} |")
    return text + "\n".join([*lines, ""])


csv_rows = study.csv_rows
