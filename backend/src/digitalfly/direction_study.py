"""Summaries of direction by speed and of separate behavior-only forecasting tests."""
from collections import defaultdict

import numpy as np
from scipy.stats import binomtest

from digitalfly import contact_checks, direction as d, persistence, phase, steering
from digitalfly.stride_phase import estimate
from digitalfly.stride_study import describe

OUTER = ("quiet", "upper")


def mean(values):
    numbers = [x for x in values if x is not None]
    return float(np.mean(numbers)) if numbers else None


def average(units):
    """The same aggregation for animals within a session and for sessions within a group."""
    result = {"bands": {}}
    for name in d.BANDS:
        values = [u["bands"][name] for u in units]
        fields = ("observed", "expected", "excess", "magnitude", "correlation", "share", "speed")
        result["bands"][name] = {k: mean(v[k] for v in values) for k in fields}
    if "point" in units[0]:
        for section in ("point", "ranges"):
            result[section] = {k: contact_checks.means([u[section][k] for u in units])
                               for k in units[0][section]}
    return result


def contrast(items, outer):
    delta = [u["bands"]["middle"]["excess"]-u["bands"][outer]["excess"] for u in items]
    n = sum(x != 0. for x in delta)
    positive = sum(x > 0. for x in delta)
    prob = float(binomtest(positive, n, alternative="greater").pvalue) if n else 1.
    return dict(**estimate(delta), positive=positive, non_ties=n, sign_p=prob)


def benchmarks(sessions, averages):
    def differences(section, method, references, fields):
        return {k: {field: estimate(u[section][method][field]-u[section][k][field] for u in sessions)
                    for field in fields} for k in references}
    point = differences("point", d.TAPER, (d.ZERO, d.RECENT, d.LIMIT), ("rmse", "mae"))
    spread = differences("ranges", d.MATCH, (d.LATEST, d.OLDER), ("crps",))
    def lower(comparisons):
        return all(e["mean"] < 0 for metrics in comparisons.values() for e in metrics.values())
    a = averages["point"][d.TAPER]
    scale = all(a[y] > 0 and .8 <= a[x]/a[y] <= 1.25 for x, y in (("magnitude", "measured"), ("p90", "measured_p90")))
    return dict(point_minus=point, spread_minus=spread, lower_all=lower(point), scale=scale, spread_lower=lower(spread))


def summarize(records, check):
    by_session = defaultdict(list)
    windows = 0
    for record in records:
        sample = record["checks"][check]
        if sample["eligible"]:
            by_session[record["session"]].append(sample)
            windows += sum(q["n"] for q in sample["bands"].values())
    sessions = {name: average(rows) for name, rows in by_session.items()}
    units = list(sessions.values())
    effects = {b: contrast(units, b) for b in OUTER}
    result = dict(flies=sum(len(v) for v in by_session.values()), available=len(records), windows=windows,
                  sessions=sessions, contrasts=effects,
                  supported=all(e["sign_p"] < .05 and e["mean"] > 0. for e in effects.values()))
    if sessions:
        days = defaultdict(list)
        for key, unit in sessions.items():
            days[key.split("-")[0]].append(unit)
        daily = [average(rows) for rows in days.values()]
        result.update(averages=average(units), day_contrasts={b: contrast(daily, b) for b in OUTER})
        if check == "main":
            result.update(benchmarks(units, result["averages"]))
    return result


def score(records, meta, hashes):
    if records.keys() != meta["records"].keys() or records.keys() != hashes.keys():
        raise ValueError("Incomplete speed cohort.")
    groups, averages, rows = {}, {}, []
    for group in d.GROUPS:
        for condition in persistence.CONDITIONS:
            label = group+" "+condition
            units = {k: u for k, u in records.items() if u["group"] == group and u["condition"] == condition}
            if not units:
                raise ValueError("Missing direction control or condition.")
            for key, u in units.items():
                main = u["checks"]["main"]
                row = dict(source=key, group=group, condition=condition, session=u["session"],
                           trials=u["trials"], complete=u["complete"], eligible=main["eligible"], windows=u["windows"])
                for band, stats in main["bands"].items():
                    for field in ("n", "trials", "observed", "expected", "excess"):
                        row[band+"_"+field] = stats.get(field)
                rows.append(row)
            groups[label] = {check: summarize(list(units.values()), check) for check in d.CHECKS}
            main = groups[label]["main"]
            if main["flies"]:
                for outer, effect in main["contrasts"].items():
                    averages[f"{label} middle minus {outer}"] = dict(delta_excess=effect["mean"], sign_p=effect["sign_p"])
                for section in ("point", "ranges"):
                    averages.update({f"{label} {k}": v for k, v in main["averages"][section].items()})
    def passes(field):
        return all(groups[g+" odor"]["main"].get(field, False) for g in d.GROUPS)
    return dict(cohort="direction-test", primary="Excess direction agreement", unit="session", rows=rows,
                groups=groups, records=records, averages=averages, supported=passes("supported"),
                lower_all=passes("lower_all"), scale_passed=passes("scale"), spread_lower=passes("spread_lower"),
                protocol_sha256=meta["plan"], lock_sha256=steering.digest(d.LOCK),
                manifest_sha256=meta["manifest"], input_sha256=meta["inputs"], target_sha256=hashes,
                source="Gattuso et al. (2025), doi:10.5281/zenodo.15047774, CC BY 4.0. "
                       "No-light trials in two empty-driver GtACR controls.",
                assumptions="Observed body motion only. No leg or neural data. Both odor groups must pass each "
                            "criterion separately. The same flies can also appear in blank trials.")


def replay(folder):
    series, meta = d.freeze(folder)
    records, hashes = {}, {}
    for key, sample, index in d.verified(folder, series, meta):
        signals = persistence.components(sample.theta, sample.time, index)
        records[key] = dict(meta["records"][key], checks=d.animal(index, signals))
        hashes.update(phase.hashes({key: signals}))
    return score(records, meta, hashes)


def markdown(result):
    def verdict(key):
        return "met" if result[key] else "missed"
    lines = ["# Turn direction by walking speed", "", result["source"], "", result["assumptions"], "",
             f'The direction criterion was {verdict("supported")}. The point error criterion was {verdict("lower_all")}. '
             f'The point size criterion was {verdict("scale_passed")}. The CRPS criterion was {verdict("spread_lower")}.',
             "", "Each result is a mean over recording sessions. Excess agreement subtracts the expected fraction "
             "under permutations within each trial and speed band. The middle band is 1 to below 3 mm/s. "
             "Values below show differences in fractions with 95% session bootstrap intervals and one-sided sign p.", "",
             "| Group | Flies | Sessions | Middle minus <1 | p | Middle minus ≥3 | p |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for label, checks in result["groups"].items():
        m = checks["main"]
        cells = [label, f'{m["flies"]}/{m["available"]}', str(len(m["sessions"]))]
        for b in OUTER:
            e = m["contrasts"][b]
            cells.extend([describe(e), f'{e["sign_p"]:.4g}'] if e["n"] else ["—", "—"])
        lines.append("| "+" | ".join(cells)+" |")
    lines += ["", "## Separate forecasts at 150 ms", "",
              "All windows from eligible flies. Point cells give RMSE / MAE in °/s. CRPS is in °/s. "
              "Lower errors and lower CRPS are better.", "",
              "| Group | Zero | Recent | Travel | Taper | Latest CRPS | Older CRPS | Matched CRPS |",
              "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for label, checks in result["groups"].items():
        m = checks["main"]
        if m["flies"]:
            cells = [label]
            a = m["averages"]
            for name in (d.ZERO, d.RECENT, d.LIMIT, d.TAPER):
                x = a["point"][name]
                cells.append(f'{x["rmse"]:.3f} / {x["mae"]:.3f}')
            cells.extend(f'{a["ranges"][name]["crps"]:.3f}' for name in (d.LATEST, d.OLDER, d.MATCH))
            lines.append("| "+" | ".join(cells)+" |")
    return "\n".join(lines+["", "The JSON contains individual results, size, coverage, day and sensitivity checks.", ""])
