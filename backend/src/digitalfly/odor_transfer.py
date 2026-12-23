"""Single-model transfer of region ranks from Chan to Campbell recordings."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import campbell, maze, odor_archive as archive, odor_portable as features
from . import odor_rank as rank, odor_study as study

RUN = Path("runs/audit/odor-transfer-20261221")
LOCK = Path("docs/ODOR-TRANSFER-LOCK.json")
SEAL = Path("docs/ODOR-TRANSFER-CHECKSUMS.json")
HISTORY = ("specific", "general")
REFERENCES = {
    "specific": "Same odor with blank",
    "general": "Other odors with blank",
    "peak_adjusted": "Same odor with blank, peak and threshold",
    "specific_plain": "Same response features only",
    "general_plain": "Other response features only",
    "specific_no_blank": "Same odor with pre-pulse controls",
    "general_no_blank": "Other odors with pre-pulse controls",
    "optical": "Blank and pre-pulse controls",
    "pre": "Pre-pulse variation only",
    "same_rank": "Same rank, scaled",
    "other_mean": "Mean of other ranks, scaled",
    "detected": "Peak above 2.33 baseline deviations",
    "repeat": "Copy the earlier rank",
    "zero": "Population midpoint",
}
JOINT = {"combined": "Both histories with blank", "combined_no_blank": "Both without blank",
         "two_ranks": "Two ranks", "blend": "Same history and mean of others"}
MODELS = {**JOINT, **REFERENCES}
RULES = {"gain_at_least_0.001": "At least 0.1 percentile points over all single histories",
         "positive_interval": "Lower bound above zero",
         "consistent": "At least two thirds improved against each reference",
         "absolute": "Lower mean absolute error against each reference",
         "influence": "Positive after omitting each date or internal folder",
         "controls": "Both matched controls",
         "timing": "Positive after shifting the clock one sample"}


def develop(root):
    """One source fit, plus one exploratory prediction per animal at a new date."""
    sources = archive.early(root)
    data = {k: features.matched(*features.source_panels(v)) for k, v in sources.items()}
    fits, rows = {}, []
    for i, (key, pairs) in enumerate(data.items()):
        day = sources[key].date
        if day not in fits:
            fits[day] = rank.fit([q for k, q in data.items() if sources[k].date != day])
        rows.append({"recording": key, "group": day, "folder": day,
                     "nominal": rank.evaluate(pairs, fits[day], index=i, draws=rank.DRAWS)})
    return rank.fit(list(data.values())), summarize(rows, development=True)


def _scores(record):
    trials = record["trials"]
    if (len(trials) < rank.MIN_PAIRS or len(set(t["odor"] for t in trials)) != len(trials)
            or set(record["scores"]) != set(MODELS)
            or any(t["n"] < features.MIN_REGIONS or t["odor"] == features.BLANK
                   or set(t["mse_mae_spearman"]) != set(MODELS) for t in trials)):
        raise ValueError("Incomplete portable response comparisons.")
    result = {}
    for name in MODELS:
        values = np.array([t["mse_mae_spearman"][name] for t in trials], dtype=float)
        if (values.shape != (len(trials), 3) or not np.isfinite(values).all()
                or (values[:, :2] < 0).any() or (abs(values[:, 2]) > 1. + 1.e-12).any()
                or (values[:, 1]**2 > values[:, 0] + 1.e-12).any()):
            raise ValueError("Invalid error table.")
        mse, mae, rho = values.mean(0)
        result[name] = np.array([np.sqrt(mse), mae, rho])
        given = [record["scores"][name][key] for key in study.METRICS]
        if not np.allclose(given, result[name], atol=1.e-12, rtol=0):
            raise ValueError("Inconsistent recording and odor scores.")
    return result


def _compare(records, variant):
    scores = [_scores(r[variant]) for r in records]
    values = {key: np.stack([s[key] for s in scores]) for key in MODELS}
    means = {k: dict(zip(study.METRICS, v.mean(0).tolist())) for k, v in values.items()}
    deltas = np.column_stack([values[k][:, 0] - values["combined"][:, 0] for k in REFERENCES])
    wins = dict(zip(REFERENCES, np.count_nonzero(deltas > 0., axis=0).tolist()))
    best = min(REFERENCES, key=lambda k: means[k]["rmse"])
    controls = {}
    for key in study.CONTROLS:
        draws = np.array([r[variant]["control_rmse"][key] for r in records])
        if (draws.shape != (len(records), rank.DRAWS) or not np.isfinite(draws).all()
                or (draws < 0).any()):
            raise ValueError("Incomplete control table.")
        pooled = draws.mean(0)
        count = int(np.count_nonzero(pooled <= means["combined"]["rmse"] + 1.e-12))
        controls[key] = {"equal_or_better": count, "draws": rank.DRAWS,
                         "median": float(np.median(pooled)), "rank_p": (count + 1) / (rank.DRAWS + 1)}
    return {"models": means, "wins": wins, "best": best,
            "gain": float(deltas.mean(0).min()), "controls": controls}, deltas


def paired(delta, labels):
    """Re-select the most accurate of all 14 baselines within every date resample."""
    groups, ids = np.unique(labels, return_inverse=True)
    if len(groups) < 2:
        raise ValueError("Need multiple independent groups.")
    weights = np.bincount(ids)
    sums = np.stack([delta[ids == i].sum(0) for i in range(len(groups))])
    draw = np.random.default_rng(rank.SEED).integers(len(groups), size=(study.BOOTSTRAP, len(groups)))
    gains = sums[draw].sum(axis=1).min(axis=1) / weights[draw].sum(axis=1)
    omit = {str(key): float(delta[ids != i].mean(0).min()) for i, key in enumerate(groups)}
    return np.quantile(gains, [.025, .975]).tolist(), omit


def summarize(records, *, development=False):
    names = [r["recording"] for r in records]
    groups = [r["group"] for r in records]
    folders = np.array([r["folder"] for r in records])
    if (len(names) != len(set(names)) or (development and len(names) != archive.SIZES["development"])
            or (not development and (tuple(names) != campbell.IDENTITIES or len(set(groups)) != 5
                                     or len(set(folders)) != 3))):
        raise ValueError("Incomplete independent imaging comparison.")
    result, delta = _compare(records, "nominal")
    interval, omit = paired(delta, groups)
    result.update(interval=interval, without_group=omit, without_folder={
        str(f): float(delta[folders != f].mean(0).min()) for f in np.unique(folders)})
    models = result["models"]
    rules = {"gain_at_least_0.001": result["gain"] >= study.GAIN, "positive_interval": interval[0] > 0.,
             "consistent": 3 * min(result["wins"].values()) >= 2 * len(names),
             "absolute": all(models["combined"]["mae"] < models[k]["mae"] for k in REFERENCES),
             "influence": min(*omit.values(), *result["without_folder"].values()) > 0.,
             "controls": all(result["controls"][k]["rank_p"] <= .05 for k in study.CONTROLS)}
    summary = {"phase": "development" if development else "confirmation",
               "command": "odor-rank", "study": "cross-study", "status": "exploratory",
               "records": len(names), "dates": len(set(groups)), "rows": [], "rules": rules,
               "nominal": result, "seed": rank.SEED, "draws": rank.DRAWS}
    if not development:
        alternative, _ = _compare(records, "step")
        summary["step"] = alternative
        rules["timing"] = alternative["gain"] > 0.
        summary["status"] = "pass" if all(rules.values()) else "fail"
        summary["timing"] = {r["recording"]: r["timing"] for r in records}
    for rec in records:
        scores, trials = rec["nominal"]["scores"], rec["nominal"]["trials"]
        if not development:
            if [t["odor"] for t in trials] != [t["odor"] for t in rec["step"]["trials"]]:
                raise ValueError("The timing comparison changed the stimulus panel.")
        summary["rows"].append({"recording": rec["recording"], "group": rec["group"],
                                "odors": len(trials), "region_pairs": sum(t["n"] for t in trials),
                                **{key: scores[key]["rmse"] for key in MODELS},
                                "mae": scores["combined"]["mae"], "spearman": scores["combined"]["spearman"]})
    summary["comparisons"] = sum(r["odors"] for r in summary["rows"])
    summary["region_pairs"] = sum(r["region_pairs"] for r in summary["rows"])
    return summary



def development(root):
    return develop(root)[1]


def _read(path, expected):
    if not path.is_file() or maze.digest(path) != expected:
        raise ValueError(f"Missing or modified cross-study receipt: {path.name}.")
    return json.loads(path.read_text())


def saved(root):
    """No optical data are accessed. Re-aggregate saved errors under the frozen decision."""
    if not (root / SEAL).is_file():
        raise ValueError("No sealed cross-study report. No new test was started.")
    seal = json.loads((root / SEAL).read_text())
    lock = _read(root / LOCK, seal["lock_sha256"])
    for name in (archive.SPLIT, archive.MANIFEST, campbell.MANIFEST):
        _read(root / name, lock["inputs"]["files"][str(name)])
    folder = root / RUN
    if (folder / "failed.json").exists():
        raise ValueError("Conflicting cross-study receipts.")
    for key in ("fit", "development"):
        _read(folder / (key + ".json"), lock[key + "_sha256"])
    hashes = seal["sha256"]
    if set(hashes) != {"started", "decision", *campbell.IDENTITIES}:
        raise ValueError("Cross-study receipt set changed.")
    start = _read(folder / "started.json", hashes["started"])
    if start != {k: seal[k] for k in ("started_utc", "lock_sha256", "score_commit")}:
        raise ValueError("The start record disagrees with the completion receipt.")
    records = []
    for key in campbell.IDENTITIES:
        rec = _read(folder / (key + ".json"), hashes[key])
        expected = lock["inputs"]["recordings"][key]
        if (rec["recording"] != key or rec["group"] != expected["group"]
                or rec["folder"] != expected["folder"] or rec["sha256"] != expected["sha256"]):
            raise ValueError("Unexpected recording identity.")
        n = len(expected["labels"]) // 2
        labels = [s for s in expected["labels"][:n] if s != features.BLANK]
        for variant in ("nominal", "step"):
            trials = rec[variant]["trials"]
            if ([r["odor"] for r in trials] != labels
                    or any(r["n"] > expected["shape"][0] for r in trials)):
                raise ValueError("Unexpected scored region or stimulus set.")
        records.append(rec)
    decision = _read(folder / "decision.json", hashes["decision"])
    if summarize(records) != decision:
        raise ValueError("Cross-study result differs from the saved errors.")
    return {**decision, "lock_sha256": seal["lock_sha256"], "score_commit": seal["score_commit"]}


def markdown(result):
    confirm = result["phase"] == "confirmation"
    raw, checks = result["nominal"], result["rules"]
    best = raw["best"]
    lo, hi = raw["interval"]
    lines = ["# Odor responses across studies", "",
             f"**{result['phase'].capitalize()} · {result['status']}**", "",
             f"{result['records']} recordings across {result['dates']} date groups. "
             f"{result['comparisons']} repeated odors and {result['region_pairs']:,} region pairs. "
             "All recordings have equal weight.", ""]
    if confirm:
        lines += ["The model was fit on 11 early Chan recordings. No coefficient was fit on Campbell data. "
                  "An earlier panel of odors and a blank from each recording supplies context. "
                  "Only the following panel supplies outcomes. Recording identifiers are file labels.", ""]
    else:
        lines += ["These predictions omit the entire recording date. Features were selected on these data. "
                  "The separate clock check applies only to the external study.", ""]
    lines += [f"Gain **{100 * raw['gain']:+.3f} percentile points** against the strongest of "
              f"{len(REFERENCES)} references ({MODELS[best].lower()}). Approximate 95% group bootstrap "
              f"interval {100 * lo:+.3f} to {100 * hi:+.3f}. Very few groups limit precision.", "",
              "Rank RMSE and MAE are in fractions of the rank range. Smaller errors are better. "
              "Wins count recordings with lower RMSE for both histories plus blank.", "",
              "| Earlier information | RMSE | MAE | Spearman | Wins |",
              "| --- | ---: | ---: | ---: | ---: |"]
    for name, label in MODELS.items():
        row = raw["models"][name]
        lines.append(f"| {label} | {row['rmse']:.6f} | {row['mae']:.6f} | {row['spearman']:.4f} | "
                     f"{raw['wins'].get(name, '–')} |")
    lines += ["", "The first four models combine histories. All others enter the reference set.", "",
              "| Shuffled history | Median RMSE | Ties or better | Rank p |",
              "| --- | ---: | ---: | ---: |"]
    for k, label in (("break_same", "Same odor"), ("break_other", "Other odors")):
        c = raw["controls"][k]
        lines.append(f"| {label} | {c['median']:.6f} | {c['equal_or_better']} of {c['draws']} | "
                     f"{c['rank_p']:.3f} |")
    lines += ["", "The controls shuffle one history within bins of the other. These are diagnostics "
              "of the fitted model without a population significance interpretation.", "",
              "| Check | Met |", "| --- | --- |"]
    for k, label in RULES.items():
        if k in checks:
            lines.append(f"| {label} | {'Yes' if checks[k] else 'No'} |")
    if confirm:
        lines += ["", f"One-sample timing shift gave a gain of {100 * result['step']['gain']:+.3f} "
                  "percentile points. The time series are processed within trials. Their alignment "
                  "cannot support a latency claim.", ""]
    lines += ["", "| Recording | Repeated odors | Both | Same | Other | Reference winner |",
              "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for r in result["rows"]:
        lines.append(f"| {r['recording']} | {r['odors']} | {r['combined']:.6f} | {r['specific']:.6f} | "
                     f"{r['general']:.6f} | {r[best]:.6f} |")
    lines += ["", "The studies have different indicators, odor panels and processing. A blank and pre-pulse "
              "variability do not replace a local optical channel or a motion measurement. This test estimates "
              "a rank association only. It cannot establish a cellular mechanism or behavioral effect.", "",
              "Regional response summaries derived from [Chan et al.](https://doi.org/10.5281/zenodo.21821328) "
              "and the [Campbell data released by Srinivasan et al.](https://doi.org/10.5281/zenodo.8166598), "
              "both CC BY 4.0."]
    return "\n".join(lines) + "\n"
