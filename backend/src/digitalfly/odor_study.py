"""Fixed comparisons of registered regional response ranks across two sessions."""
from __future__ import annotations

from itertools import product

import numpy as np

from . import odor_archive as archive
from . import odor_rank as rank

GAIN = .001
BOOTSTRAP = 20_000
METRICS = ("rmse", "mae", "spearman")
PRIMARY = ("specific", "general")
CONTROLS = ("break_other", "break_same")
BASELINES = ("zero", "repeat", "pre", "optical", "rectified", "same_rank", "other_mean",
             "specific_time", "general_time")
MODELS = ("combined", *PRIMARY, *BASELINES, "two_ranks", "compact", "across_groups", "both_time")


def scored(record, examples, models, index):
    if record["excluded"]:
        return record
    return {**record, "channels": {
        k: rank.evaluate(examples[k], models[k], index=index, draws=rank.DRAWS) for k in rank.CHANNELS}}


def develop(root):
    """Validation omits the entire recording date. Final coefficients use all early flies."""
    data = {k: archive.measure(k, source) for k, source in archive.early(root).items()}
    seen = set()
    for item, _ in data.values():
        archive.check_unique(item, seen)
        if item["excluded"]:
            raise ValueError("Incomplete development comparison.")

    def train(omit):
        return {channel: rank.fit([ex[channel] for rec, ex in data.values() if rec["date"] != omit])
                for channel in rank.CHANNELS}

    folds = {}
    records = []
    for i, (rec, ex) in enumerate(data.values()):
        day = rec["date"]
        if day not in folds:
            folds[day] = train(day)
        records.append(scored(rec, ex, folds[day], i))
    return train(None), sorted(seen), summarize(records, development=True)


def _scores(record, channel):
    row = record["channels"][channel]
    trials = row["trials"]
    if (len({t["odor"] for t in trials}) != len(trials) or len(trials) < rank.MIN_PAIRS
            or any(t["odor"] not in rank.PANEL or t["n"] < rank.MIN_CELLS for t in trials)
            or set(row["scores"]) != set(MODELS)
            or any(set(t["mse_mae_spearman"]) != set(MODELS) for t in trials)):
        raise ValueError("Incomplete or unexpected response comparisons.")
    scores = {}
    for name in MODELS:
        raw = np.asarray([t["mse_mae_spearman"][name] for t in trials], float)
        if (raw.shape != (len(trials), 3) or not np.isfinite(raw).all()
                or (raw[:, :2] < 0).any() or (np.abs(raw[:, 2]) > 1 + 1e-12).any()
                or (raw[:, 1]**2 > raw[:, 0] + 1e-12).any()):
            raise ValueError("Invalid odor error table.")
        mse, mae, rho = raw.mean(0)
        values = np.array((np.sqrt(mse), mae, rho))
        given = [row["scores"][name][key] for key in METRICS]
        if not np.allclose(given, values, atol=1e-12, rtol=0):
            raise ValueError("Per-fly and per-odor values disagree.")
        scores[name] = values
    return scores


def _paired(deltas, dates):
    """Carry both comparisons through the same resampled clusters, weighted by fly."""
    labels, groups = np.unique(dates, return_inverse=True)
    sums = np.array([deltas[groups == i].sum(0) for i in range(len(labels))])
    size = np.bincount(groups)
    rng = np.random.default_rng(rank.SEED)
    draw = rng.integers(len(labels), size=(BOOTSTRAP, len(labels)))
    boot = sums[draw].sum(axis=1) / size[draw].sum(axis=1)[:, None]
    interval = np.quantile(boot.min(axis=1), [.025, .975]).tolist()
    omit = {str(day): float(deltas[groups != i].mean(0).min()) for i, day in enumerate(labels)
            if len(labels) > 1}
    # A second diagnostic. Exact enumeration under the stronger sign-symmetry
    # assumption. At most nine dates are allowed by the fixed partition.
    signs = np.asarray(list(product((-1., 1.), repeat=len(labels))))
    values = signs @ sums
    p = (values >= sums.sum(0) - 1e-12).mean(0)
    return interval, omit, dict(zip(PRIMARY, p.tolist()))


def _channel(records, channel):
    rows = [_scores(r, channel) for r in records]
    values = {k: np.stack([r[k] for r in rows]) for k in MODELS}
    means = {k: dict(zip(METRICS, m.mean(0).tolist())) for k, m in values.items()}
    wins = {k: int(np.count_nonzero(values[k][:, 0] > values["combined"][:, 0])) for k in PRIMARY}
    rmse = means["combined"]["rmse"]
    deltas = np.column_stack([values[k][:, 0] - values["combined"][:, 0] for k in PRIMARY])
    interval, omit, p = _paired(deltas, [r["date"] for r in records])
    controls = {}
    for key in CONTROLS:
        draws = np.asarray([r["channels"][channel]["control_rmse"][key] for r in records], float)
        if (draws.shape != (len(rows), rank.DRAWS) or not np.isfinite(draws).all() or (draws < 0).any()):
            raise ValueError("Incomplete matched controls.")
        pooled = draws.mean(0)
        equal_or_better = int(np.count_nonzero(pooled <= rmse + 1e-12))
        controls[key] = {"draws": rank.DRAWS, "equal_or_better": equal_or_better,
                         "median": float(np.median(pooled)), "rank_p": (equal_or_better + 1) / (rank.DRAWS + 1)}
    by_driver = {}
    for line in archive.DRIVERS:
        mask = np.array([r["driver"] == line for r in records])
        if mask.any():
            by_driver[line] = {"flies": int(mask.sum()), "gain": float(deltas[mask].mean(0).min())}
    return {"models": means, "gain": float(deltas.mean(0).min()), "wins": wins,
            "interval": interval, "by_driver": by_driver, "without_date": omit,
            "date_sign_p": p, "controls": controls}



def decision(raw, contrast, n):
    best = raw["models"]["combined"]
    return {
        "gain_at_least_0.001": raw["gain"] >= GAIN,
        "positive_interval": raw["interval"][0] > 0.,
        "two_thirds_of_flies": all(3 * raw["wins"][k] >= 2 * n for k in PRIMARY),
        "lower_absolute_error": all(best["mae"] < raw["models"][k]["mae"] for k in PRIMARY),
        "beats_baselines": all(best["rmse"] < raw["models"][k]["rmse"] for k in BASELINES),
        "matched_controls": all(raw["controls"][k]["rank_p"] <= .05 for k in CONTROLS),
        "survives_background_subtraction": contrast["gain"] > 0.,
    }


def summarize(records, *, development=False):
    expected = archive.SIZES["development" if development else "reserved"]
    if len(records) != expected or len({r["fly"] for r in records}) != expected:
        raise ValueError("Missing or duplicated flies in the study.")
    included = [r for r in records if not r["excluded"]]
    days = len({r["date"] for r in included})
    n = len(included)
    rows = []
    for rec in included:
        trials = rec["channels"]["cell"]["trials"]
        other = rec["channels"]["contrast"]["trials"]
        if ([(t["odor"], t["n"]) for t in trials] != [(t["odor"], t["n"]) for t in other]
                or len(rec["selected"]) != 2 or rec["selected"][0] >= rec["selected"][1]):
            raise ValueError("The two channels or paired sessions do not agree.")
        scores = rec["channels"]["cell"]["scores"]
        rows.append({"fly": rec["fly"], "date": rec["date"], "driver": rec["driver"],
                     "earlier": rec["selected"][0], "later": rec["selected"][1],
                     "odors": len(trials), "region_pairs": sum(t["n"] for t in trials),
                     **{k: scores[k]["rmse"] for k in ("combined", *PRIMARY, "optical", "two_ranks")},
                     "mae": scores["combined"]["mae"], "spearman": scores["combined"]["spearman"]})
    result = {"command": "odor-rank", "phase": "development" if development else "confirmation",
              "status": "exploratory" if development else "inconclusive", "rows": rows,
              "flies": n, "dates": days, "expected": expected,
              "comparisons": sum(r["odors"] for r in rows),
              "region_pairs": sum(r["region_pairs"] for r in rows),
              "excluded": {r["fly"]: r["excluded"] for r in records if r["excluded"]},
              "coverage": {r["fly"]: r["notes"] for r in records},
              "rules": {}, "channels": {}, "seed": rank.SEED, "draws": rank.DRAWS}
    if not included:
        return result
    result["channels"] = {k: _channel(included, k) for k in rank.CHANNELS}
    if n >= 8 and days >= 6 and {r["driver"] for r in included} == set(archive.DRIVERS):
        result["rules"] = decision(*[result["channels"][k] for k in rank.CHANNELS], n)
        if not development:
            result["status"] = "pass" if all(result["rules"].values()) else "fail"
    return result
