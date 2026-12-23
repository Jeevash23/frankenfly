"""Read-only explanation of the sealed bilateral comparison, computed after the decision.

No new forecasts or fits. The 1,404 controls were specified in the lock. Diagnostic
variants containing the candidate signal stay outside this control table.
"""
from __future__ import annotations

import json

from . import pfl3_archive as archive
from . import pfl3_context as context
from . import pfl3_stats as stats
from . import pfl3_study as study


def tradeoff(records, decision):
    """Count strictly lower errors and retain one point for each non-dominated pair."""
    scores = stats.table(records, archive.RESERVED).mean(0)
    means = {k: pair.tolist() for k, pair in zip(context.METHODS, scores, strict=True)}
    candidate = means[stats.PRIMARY]
    controls = context.CONTROLS
    if (decision["controls"] != len(controls) or decision["phase"] != "confirmation"
            or any(means[k] != row for k, row in decision["means"].items())
            or [min(controls, key=lambda k: means[k][i]) for i in (0, 1)] != decision["best"]):
        raise ValueError("The control means disagree with the sealed PFL3 decision.")
    better_rmse = {k for k in controls if means[k][0] < candidate[0]}
    better_mae = {k for k in controls if means[k][1] < candidate[1]}
    frontier = []
    for k in sorted(controls, key=lambda k: (means[k], k)):
        # Sort on RMSE first, then MAE. Only a strict fall in MAE can improve the tradeoff.
        if not frontier or means[k][1] < frontier[-1]["mae"]:
            frontier.append({"method": k, "label": stats.label(k), "rmse": means[k][0], "mae": means[k][1]})
    return {"scope": "post_decision", "total": len(controls), "lower_rmse": len(better_rmse),
            "lower_mae": len(better_mae), "lower_both": len(better_rmse & better_mae),
            "frontier": frontier}


def saved(root):
    """Preserve the exact recorded verdict and attach an optional descriptive view."""
    result = study.saved(root)
    if result["excluded"]:
        return result
    seal = json.loads((root / study.SEAL).read_text())
    records = [study._read(root / study.RUN / (name + ".json"), seal["sha256"][name])
               for name, fly in archive.SESSIONS.items() if fly in archive.RESERVED]
    return {**result, "tradeoff": tradeoff(records, result)}


def markdown(result):
    text = study.markdown(result)
    if "tradeoff" not in result:
        return text
    info = result["tradeoff"]
    return text + "\n".join([
        "", "## How the controls traded off the two errors", "",
        f"Of {info['total']:,} control settings, {info['lower_rmse']} achieved lower RMSE, "
        f"{info['lower_mae']} achieved lower MAE and {info['lower_both']} achieved both at once.",
        "", "The following rows show the lowest attainable MAE as the allowed RMSE increases. "
        "These are observed comparisons from saved totals. This description was added after the test "
        "and does not change its decision. The diagnostic variants are outside the control set.", "",
        "| Control | RMSE | MAE |", "| --- | ---: | ---: |",
        *(f"| {row['label']} | {row['rmse']:.4f} | {row['mae']:.4f} |" for row in info["frontier"]),
        "",
    ])
