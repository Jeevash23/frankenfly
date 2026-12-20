"""Offline, animal-weighted error summaries for time-locked steering experiments."""
import numpy as np
from scipy.stats import binomtest

from digitalfly import frame_study, muscle_study, phase


def measures(source, truth, predictions, quiet):
    rows = phase.measurements(source, truth, predictions, quiet)
    big = abs(truth) >= 30.
    p90 = float(np.quantile(abs(truth), .9))
    for row in rows:
        x = predictions[row["predictor"]]
        row.update(p90=float(np.quantile(abs(x), .9)), measured_p90=p90,
                   large_windows=int(big.sum()), large_correct=int(((x*truth > 0) & big).sum()),
                   correlation=float(np.corrcoef(x, truth)[0, 1]) if x.std() and truth.std() else None)
    return rows


def summaries(rows, model):
    results = phase.summarize(rows)
    for name, entry in results.items():
        selected = [r for r in rows if r["predictor"] == name]
        for field in ("p90", "measured_p90", "correlation"):
            values = [r[field] for r in selected if r[field] is not None]
            entry[field] = float(np.mean(values)) if values else None
        for key in ("large", "onset"):
            rates = [r[key+"_correct"]/r[key+"_windows"] for r in selected if r[key+"_windows"]]
            entry[key+"_direction"] = float(np.mean(rates)) if rates else None
            entry[key+"_animals"] = len(rates)
        entry["scale"] = muscle_study.magnitude(entry)
        entry["dynamic_minus"] = frame_study.paired(rows, name, model)
    return results


def comparisons(rows, model, references):
    """Four one-sided exact sign tests with Holm correction. Zero differences are ties."""
    pairs = {ref: frame_study.paired(rows, ref, model) for ref in references}
    tests = []
    for ref, pair in pairs.items():
        for metric in ("rmse", "mae"):
            field = metric+"_deg_s"
            main, other = [{r["source"]: r[field] for r in rows if r["predictor"] == label}
                           for label in (model, ref)]
            n = sum(main[k] != other[k] for k in main)
            p = binomtest(pair[metric]["wins"], n, alternative="greater").pvalue if n else 1.
            pair[metric].update(non_ties=n, sign_p=float(p))
            tests.append(pair[metric])
    adjusted = 0.
    for rank, item in enumerate(sorted(tests, key=lambda x: x["sign_p"])):
        adjusted = max(adjusted, min(1., (len(tests)-rank)*item["sign_p"]))
        item["sign_p_holm"] = adjusted
    return dict(pairs=pairs, lower_all=all(v["lower_both"] for v in pairs.values()))


def changes(rows, model, references):
    """Lightweight sensitivity check of means with the same animal weighting."""
    means = phase.summarize(rows)
    diffs = {ref: {metric: means[model][metric]-means[ref][metric] for metric in ("rmse", "mae")}
             for ref in references}
    return dict(changes=diffs, lower_all=all(x < 0 for pair in diffs.values() for x in pair.values()))


def markdown(result, title):
    main = result["averages"][result["primary"]]
    lines = [f"# {title}", "", result["source"], "", result["assumptions"], "",
             f'Primary method is **{result["primary"]}**. Joint error criterion '
             + ("met." if result["lower_all"] else "missed."),
             f'Observed absolute speed averaged {main["measured"]:.4f}°/s. The within-unit 90th percentile '
             f'averaged {main["measured_p90"]:.4f}°/s. Both prediction ratios must be 80–125%. Scale criterion '
             + ("met." if main["scale"]["passed"] else "missed."), "",
             "Each independent unit has equal weight. All values are in degrees/s. Lower errors are better.", "",
             "| Method | RMSE | MAE | Mean absolute speed | 90th percentile |", "| --- | ---: | ---: | ---: | ---: |"]
    for name, v in result["averages"].items():
        lines.append(f'| {name} | {v["rmse"]:.5f} | {v["mae"]:.5f} | {v["magnitude"]:.4f} | {v["p90"]:.4f} |')
    lines += ["", "Paired differences subtract the reference from the primary. Descriptive 95% bootstrap "
              "intervals resample entire units. The one-sided sign tests use non-ties with Holm correction.", ""]
    for ref, pair in result["pairs"].items():
        lines.append(f'### Against {ref}')
        lines += ["", f'Both errors lower in {pair["wins"]}/{pair["mae"]["n"]}.', ""]
        for k in ("rmse", "mae"):
            r = pair[k]
            lo, hi = r["interval"]
            lines.append(f'- {k.upper()} {r["change"]:+.5f} [{lo:+.5f}, {hi:+.5f}], '
                         f'{r["wins"]}/{r["non_ties"]} wins among non-ties, adjusted p = {r["sign_p_holm"]:.4g}.')
        lines.append("")
    return "\n".join(lines)
