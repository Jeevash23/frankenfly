"""Recording-level checks for feedback and steering in three distinct HS experiments."""
import numpy as np
from scipy.stats import binomtest

from digitalfly import correction as c, event_control, phase, response_timing, steering, stride_phase, stride_study
from digitalfly.stride_phase import estimate
from digitalfly.stride_study import corr, describe, direction, partial

ZERO, PAST, PLUS, MINUS = "Zero", "Recent yaw", "Yaw plus HS", "Yaw minus HS"
PRIMARY = "Signed voltage rise"


def positive(values):
    result = estimate(values)
    x = np.array([v for v in values if v is not None])
    n, wins = int((x != 0).sum()), int((x > 0).sum())
    p = binomtest(wins, n, alternative="greater").pvalue if n else 1.
    return dict(result, non_ties=n, wins=wins, sign_p=float(p))


def forecast(x, y):
    """Behavior is privileged. No retrospective regression coefficient is used here."""
    last = y["past"]
    rise = 30*x["rise"]
    decay = np.exp(-.210/.120)
    signals = {ZERO: np.zeros_like(last), PAST: last, PLUS: last+rise, MINUS: last-rise}
    rows = {}
    for name, signal in signals.items():
        error = decay*signal-y["target"]
        rows[name] = dict(rmse=float(np.sqrt(np.mean(error**2))), mae=float(np.mean(abs(error))),
                          auc=direction(signal, y["target"]))
    return rows


def spontaneous(key, x, y):
    target, past, older = (y[f] for f in ("target", "past", "older"))
    rise = x["rise"]
    row = dict(source=key, samples=len(target), bouts=int(len(np.unique(x["bout"]))),
               marginal=corr(rise, target), previous=corr(rise, past), change=corr(rise, target-past),
               partial=partial(rise, target, past, older), auc=direction(rise, target),
               past_auc=direction(past, target), previous_yaw=corr(past, target),
               detailed=partial(rise, target, y["history"][:, 0], y["history"][:, 1],
                                y["history"][:, 2:], x["forward_bins"]))
    for field in ("level", "delayed", "rotated"):
        row[field] = partial(x[field], target, past, older)
    for field, keep in (("fast", x["forward"] > 1), ("slow", x["forward"] <= 1)):
        row[field+"_windows"] = int(keep.sum())
        row[field] = (partial(rise[keep], target[keep], past[keep], older[keep]) if keep.sum() >= 50 else None)
    return row


def activation(x, y, rule):
    t = np.arange(-50, 51)
    raw = y["right"]
    changes = raw - raw[:, (t >= -10) & (t < 0)].mean(1, keepdims=True)
    pre = raw[:, (t >= -8) & (t <= -5)].mean(1)-raw[:, (t >= -20) & (t <= -11)].mean(1)
    responses = {}
    for label, state in (("stance", 1), ("swing", 0)):
        use = x[rule] & (x["stance"] == state)
        n = int(use.sum())
        responses[label] = dict(n=n)
        if n:
            v = changes[use].mean(0)
            late = v[(t >= 10) & (t <= 20)]
            responses[label].update(early=float(v[(t >= 2) & (t <= 5)].mean()),
                                    late=float((.5*(late[0]+late[-1])+late[1:-1].sum())/10),
                                    pre=float(pre[use].mean()), trace=v.tolist())
    eligible = min(v["n"] for v in responses.values()) >= 5
    delta = {k: responses["stance"][k]-responses["swing"][k] if eligible else None
             for k in ("early", "late", "pre")}
    return dict(responses, differences=delta, eligible=eligible)


def pulse_summary(records):
    eligible = [v for v in records.values() if v["eligible"]]
    if not eligible:
        raise ValueError("No qualifying pulse response recordings.")
    result = {name: positive([v["differences"][name] for v in eligible]) for name in ("early", "late", "pre")}
    for state in ("stance", "swing"):
        result[state] = {k: estimate(v[state][k] for v in eligible) for k in ("early", "late", "pre")}
        result[state]["trace"] = np.mean([v[state]["trace"] for v in eligible], axis=0).tolist()
        result[state]["events"] = sum(v[state]["n"] for v in eligible)
    return dict(result, excluded=[k for k, v in records.items() if not v["eligible"]],
                recordings=records, time_ms=list(range(-500, 501, 10)))


def silencing(x, y, info):
    stats = {}
    for state in ("slow", "fast"):
        use = x[state]
        stats[state] = {"n": int(use.sum()), **{k: float(a[use].mean()) if use.any() else None
                                                 for k, a in y.items()}}
    eligible = min(v["n"] for v in stats.values()) >= 10
    delta = {k: stats["fast"][k]-stats["slow"][k] if eligible else None for k in ("change", "short")}
    return dict(stats, differences=delta, eligible=eligible, group=info["group"], starts_zero=info["starts_zero"],
                onsets=info["onsets"], complete=len(x["times"]))


def interaction(records, field, skip_zero=False):
    by_group = {}
    for group in (c.AFFECTED, c.CONTROL):
        by_group[group] = [v["differences"][field] for v in records.values() if v["group"] == group
                           and v["eligible"] and not (skip_zero and v["starts_zero"])]
    # compare() tests smaller in its first argument. Use negative contrasts for the leftward alternative.
    test = stride_phase.compare(*[-np.asarray(v) for v in by_group.values()], unit="deg_s")
    test["change_deg_s"] *= -1.
    test["interval"] = [-x for x in reversed(test["interval"])]
    test["groups"] = {group: estimate(values) for group, values in by_group.items()}
    return test


def perturbations(series, targets, info):
    onsets = {}
    for rule in ("select", "crossing"):
        onsets[rule] = pulse_summary({k: activation(series[k], targets[k], rule)
                                      for k, v in info.items() if v["group"] == c.PULSES})
    records = {k: silencing(series[k], targets[k], v)
               for k, v in info.items() if v["group"] in (c.AFFECTED, c.CONTROL)}
    speed = dict(main=interaction(records, "change"), short=interaction(records, "short"),
                 omit_zero_start=interaction(records, "change", True),
                 excluded=[k for k, v in records.items() if not v["eligible"]], recordings=records)
    early = onsets["select"]["early"]
    p1, p2 = early["sign_p"], speed["main"]["permutation_p"]
    first = min(1., 2*min(p1, p2))
    early["p_holm"] = max(first, p1)
    speed["main"]["p_holm"] = max(first, p2)
    return onsets, speed


def score(series, targets, meta):
    if series.keys() != targets.keys() or series.keys() != meta["records"].keys():
        raise ValueError("Recording list changed during analysis.")
    rows, predictions = [], {}
    for key, info in meta["records"].items():
        if info["group"] == c.BOUTS:
            rows.append(spontaneous(key, series[key], targets[key]))
            predictions[key] = forecast(series[key], targets[key])
    fields = ("partial", "marginal", "previous", "change", "level", "delayed", "rotated", "detailed",
              "fast", "slow", "auc", "past_auc", "previous_yaw")
    summary = {f: estimate(row[f] for row in rows) for f in fields}
    summary["partial"] = positive([r["partial"] for r in rows])
    averages = {label: {k: estimate(record[label][k] for record in predictions.values())["mean"]
                        for k in ("rmse", "mae", "auc")} for label in (ZERO, PAST, PLUS, MINUS)}
    averages[PRIMARY] = {k: summary[k]["mean"] for k in ("auc", "partial")}
    onsets, speed = perturbations(series, targets, meta["records"])
    return dict(cohort="correction-test", primary=PRIMARY, rows=rows, averages=averages,
                summary=summary, predictions=predictions, activation=onsets, silencing=speed,
                samples=sum(row["samples"] for row in rows), protocol_sha256=meta["plan"],
                lock_sha256=steering.digest(c.LOCK), archives=meta["sources"], target_sha256=phase.hashes(targets),
                source="Fujiwara, Brotas and Chiappe (2022), doi:10.5281/zenodo.6365304, CC BY 4.0. "
                "Derived voltage contrasts, angular speed windows and responses to archived events.",
                assumptions="Equal recording weights. 60 ms input guard. The conditional analysis is retrospective. "
                "Only the separate fixed forecasts use recent yaw as a predictor. No new intervention was performed.")


def matched_record(x, y):
    n = len(x["event"])
    if (any(a.shape != (n, 101) or not np.isfinite(a).all() for a in y.values())
            or any(x[k].shape != (n, 3) for k in ("exposed", "comparison"))
            or not np.isin(x["stance"], (0, 1)).all() or x["stance"].shape != (n,)):
        raise ValueError("Inconsistent matched walking intervals.")
    keep = dict(stance=x["stance"], all=np.ones(n, dtype=bool))
    def response(arr):
        return activation(keep, {"right": arr}, "all")
    event = response(y["event"])
    natural = response(y["reference"])
    net = response(y["event"]-y["reference"])
    balance = abs(x["exposed"]-x["comparison"])
    return dict(eligible=net["eligible"], candidates=len(x["eligible"]), matches=n,
                event=event, reference=natural, residual=net,
                balance={k: float(v.mean()) if n else None for k, v in zip(event_control.FIELDS, balance.T)})


def matched_summary(series, targets, meta):
    if series.keys() != targets.keys() or series.keys() != meta["records"].keys():
        raise ValueError("Incomplete matched responses.")
    result = dict(protocol_sha256=steering.digest(event_control.PLAN), lock_sha256=steering.digest(event_control.LOCK),
                  target_sha256=phase.hashes(targets), archive_sha256=meta["source"])
    for rule in event_control.RULES:
        records = {k: matched_record(x, targets[k]) for k, x in series.items() if k.startswith(rule+"-")}
        units = [d for d in records.values() if d["eligible"]]
        stats = {key: {m: estimate(d[key]["differences"][m] for d in units) for m in ("early", "late", "pre")}
                 for key in ("event", "reference", "residual")}
        values = [d["residual"]["differences"]["early"] for d in units]
        n = sum(v != 0 for v in values)
        wins = sum(v > 0 for v in values)
        stats["residual"]["early"].update(positive=wins, non_ties=n,
                                           sign_p=float(binomtest(wins, n).pvalue) if n else 1.)
        result[rule] = dict(**stats, records=records, candidates=sum(r["candidates"] for r in records.values()),
                            matches=sum(r["matches"] for r in records.values()),
                            analyzed=sum(r["matches"] for r in units), included=len(units),
                            excluded=[k for k, r in records.items() if not r["eligible"]],
                            counts={k: sum(d["event"][k]["n"] for d in units) for k in ("stance", "swing")},
                            balance={k: estimate(d["balance"][k] for d in units) for k in event_control.FIELDS})
    return result


def matched_text(check):
    r = check["main"]
    lines = ["## Retrospective natural walking comparison", "",
             f'{r["matches"]} of {r["candidates"]} archived events had a matched interval without a pulse. '
             f'{r["analyzed"]} contributed in {r["included"]} recordings with at least five pairs per state. '
             "Each cell is a stance-minus-swing change in degrees/s. The last column subtracts the comparison "
             "within the same recording. Intervals resample complete recordings.", "",
             "| Time | At event | Between events | Difference |", "| --- | ---: | ---: | ---: |"]
    for field, title in (("pre", "Before"), ("early", "20–50 ms"), ("late", "100–200 ms")):
        lines.append("| "+" | ".join([title]+[describe(r[k][field]) for k in ("event", "reference", "residual")])+" |")
    early = r["residual"]["early"]
    lines += ["", f'The early difference was positive in {early["positive"]}/{early["non_ties"]} '
              f'non-tied recordings. Two-sided sign p = {early["sign_p"]:.4g}. '
              "These controls reuse the activation files and cannot substitute for random assignment.", ""]
    return lines


def replay(folder):
    paths = c.archives(folder)
    series, meta = c.freeze(paths)
    matches, lock = event_control.freeze(paths[0])
    results = score(series, c.targets(paths, series, meta), meta)
    results["matched"] = matched_summary(matches, event_control.targets(paths[0], matches, lock), lock)
    results["timing"] = response_checks(paths[0], results)
    return results


def response_checks(archive, results):
    natural = {k: activation(x, y, "select") for k, x, y in response_timing.controls(archive)}
    return response_timing.evaluate(results["activation"], results["matched"], natural)


def markdown(result):
    info = result["summary"]
    primary = info["partial"]
    lines = ["# HS signals and correction of ongoing turns", "", result["source"], "", result["assumptions"], "",
             "## Spontaneous walking", "",
             f'For {result["samples"]:,} windows the mean within-recording partial correlation was '
             f'{describe(primary)}. It was positive in {primary["wins"]}/{primary["non_ties"]} recordings '
             f'with nonzero estimates. One-sided sign p = {primary["sign_p"]:.4g}. '
             "Brackets give 95% intervals resampling recordings.", "",
             "| Check | Mean [95% interval] | Recordings |", "| --- | ---: | ---: |"]
    for label, field in (("Marginal r", "marginal"), ("Adjusted for past yaw", "partial"),
                         ("Detailed velocity history", "detailed"), ("HS voltage level", "level"),
                         ("120 ms guard", "delayed"), ("Rotated by half a record", "rotated"),
                         ("Forward speed >1 mm/s", "fast"), ("Forward speed ≤1 mm/s", "slow")):
        lines.append(f'| {label} | {describe(info[field])} | {info[field]["n"]} |')
    lines += ["", "## Fixed forecasts with behavior available", "",
              "The combined estimates use an assumed 30°/s per mV and a shared 120 ms decay. "
              "Direction uses turns ≥30°/s in absolute speed.", "",
              "| Estimate | RMSE (°/s) | MAE (°/s) | Turn AUROC |", "| --- | ---: | ---: | ---: |"]
    for name in (ZERO, PAST, PLUS, MINUS):
        a = result["averages"][name]
        lines.append(f'| {name} | {a["rmse"]:.4f} | {a["mae"]:.4f} | {stride_study.fmt(a["auc"])} |')
    pulse = result["activation"]["select"]
    speed = result["silencing"]["main"]
    lo, hi = speed["interval"]
    lines += ["", "## Two separate published interventions", "",
              f'The early rightward response difference between stance and swing averaged '
              f'{describe(pulse["early"])}°/s across {pulse["early"]["n"]} recordings, '
              f'adjusted p = {pulse["early"]["p_holm"]:.4g}. '
              f'The analogous pre-event comparison was {describe(pulse["pre"])}°/s. '
              "Gait phase itself can alter motion.", "",
              f'The fast-minus-slow leftward change in the affected group relative to controls was '
              f'{speed["change_deg_s"]:.4f} [{lo:.4f}, {hi:.4f}]°/s over two seconds, '
              f'adjusted p = {speed["p_holm"]:.4g}. Both contrasts reference known published results. '
              "They do not establish that a voltage measurement predicts a subsequent turn.", ""]
    if "matched" in result:
        lines += matched_text(result["matched"])
    if "timing" in result:
        lines += response_timing.markdown(result["timing"])
    return "\n".join(lines)
