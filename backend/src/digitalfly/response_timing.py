"""Descriptive fixed-clock placebo and response-time checks on archived HS data."""
import zipfile

import numpy as np

from digitalfly import correction as c, steering, stride
from digitalfly.stride_phase import estimate

PLAN = c.PLAN.with_name("RESPONSE-CHECK.md")
STATES = ("stance", "swing")
RULES = {"2sd": (2., 1), "1.5sd": (1.5, 1), "2.5sd": (2.5, 1), "sustained": (2., 2)}


def fixed_times(markers, state, speed):
    """Use all exact pulse markers as anchors. Apply the speed threshold at the control time."""
    c.aligned(markers, state, speed)
    if (not np.isin(state, (0, 1)).all() or np.any((markers < 0) | (markers > 1.01))
            or len(markers) < 101):
        raise ValueError("Invalid fixed-clock control signals.")
    onsets = np.flatnonzero(np.diff(markers.astype(float)) == 1)+1
    if not len(onsets) or np.any(np.diff(onsets) < 600):
        raise ValueError("Missing or overlapping event cycles.")
    grid = np.sort((onsets[:, None]-100*np.arange(1, 6)).ravel())
    t = grid[(grid >= 50) & (grid+50 < len(speed))]
    t = t[(markers[t[:, None]+np.arange(-50, 51)] <= .5).all(1)]
    if not len(t):
        raise ValueError("No complete inter-event controls.")
    return dict(times=t, stance=state[t], select=c.bins(speed, t-1, 1, 50)[:, 0] > 5.)


def controls(archive):
    with zipfile.ZipFile(archive) as z:
        for i, member in enumerate(stride.members(z, c.PULSES, c.COUNTS[c.PULSES]), 1):
            with stride.cell(z, member) as data:
                arrays = [stride.channel(data, name) for name in ("OptStimEvents", "StSwVec", "Vf")]
                x = fixed_times(*arrays)
                y = c.outcomes(stride.channel(data, "VaNS"), x, c.PULSES)
                yield f"{i:02}", x, y


def crossing(trace, rule, *, shared_sd=None):
    """Post-event crossing of the phase-averaged response relative to its own baseline."""
    y = np.asarray(trace)
    if rule not in RULES or y.shape != (101,) or not np.isfinite(y).all():
        raise ValueError("Expected a complete finite 100 Hz response and known crossing rule.")
    factor, n = RULES[rule]
    sd = y[40:50].std(ddof=1)
    threshold = y[40:50].mean()+factor*(sd if shared_sd is None else shared_sd)
    above = y[51:] > threshold
    times = np.flatnonzero(np.lib.stride_tricks.sliding_window_view(above, n).all(1))
    return dict(ms=10*int(times[0]+1) if len(times) else None, sd=float(sd), threshold=float(threshold))


def latency(records, rule):
    times = {}
    for k, d in records.items():
        if not d["eligible"]:
            continue
        pair = {s: d[s]["trace"] for s in STATES}
        if rule == "shared":
            # Equalize the phase thresholds without changing their mean traces.
            sd = np.sqrt(np.mean([np.var(trace[40:50], ddof=1) for trace in pair.values()]))
            times[k] = {s: crossing(pair[s], "2sd", shared_sd=sd) for s in STATES}
        else:
            times[k] = {s: crossing(pair[s], rule) for s in STATES}
    capped, complete = [], []
    for v in times.values():
        a, b = (v[s]["ms"] for s in STATES)
        capped.append((a or 500)-(b or 500))
        if a is not None and b is not None:
            complete.append(a-b)
    return dict(records=times, earlier=sum(v < 0 for v in complete), missing=len(times)-len(complete),
                difference=estimate(complete), capped=estimate(capped),
                sd={s: estimate(d[s]["sd"] for d in times.values()) for s in STATES})


def compare(event, natural):
    if event.keys() != natural.keys():
        raise ValueError("Mismatched periodic and event records.")
    eligible = [k for k, row in event.items() if row["eligible"] and natural[k]["eligible"]]
    fields = {}
    for field in ("early", "late", "pre"):
        def contrast(record, average=False):
            if average:
                return .5*(record["stance"][field]+record["swing"][field])
            return record["differences"][field]
        fields[field] = dict(event=estimate(contrast(event[k]) for k in eligible),
                             reference=estimate(contrast(natural[k]) for k in eligible),
                             residual=estimate(contrast(event[k])-contrast(natural[k]) for k in eligible),
                             common=estimate(contrast(event[k], True)-contrast(natural[k], True) for k in eligible))
    return dict(included=eligible, contrasts=fields,
                intervals=sum(natural[k][s]["n"] for k in eligible for s in STATES))


def evaluate(original, matched, natural):
    events = {k[-2:]: r for k, r in original["select"]["recordings"].items()}
    subsets = {kind: {k[-2:]: r[kind] for k, r in matched["main"]["records"].items()}
               for kind in ("event", "reference", "residual")}
    groups = dict(all_events=events, periodic=natural, **subsets)
    net = [u for u in subsets["residual"].values() if u["eligible"]]
    by_state = {field: {s: estimate(d[s][field] for d in net) for s in STATES}
                for field in ("pre", "early", "late")}
    return dict(protocol_sha256=steering.digest(PLAN), periodic=compare(events, natural), records=natural,
                by_state=by_state, latency={k: {r: latency(g, r) for r in (*RULES, "shared")} for k, g in groups.items()},
                scope="Exploratory. Thresholds act on the mean trace per recording and phase. "
                      "Five events per state required. Capped estimates count missing crossings at 500 ms.")


def markdown(result):
    early = result["periodic"]["contrasts"]["early"]["residual"]
    lines = ["## Timing and periodic controls", "", result["scope"], "",
             f'Against controls at whole seconds between pulses, the early difference in phase contrasts was '
             f'{early["mean"]:.3f}°/s across {early["n"]} recordings.', "",
             "| 2 SD crossing | Both detected | Missing pair | Stance minus swing (ms) | Capped (ms) |",
             "| --- | ---: | ---: | ---: | ---: |"]
    def fmt(value):
        return f"{value:.2f}" if value is not None else "—"
    for k, data in result["latency"].items():
        r = data["2sd"]
        lines.append(f'| {k} | {r["difference"]["n"]} | {r["missing"]} | {fmt(r["difference"]["mean"])} | '
                     f'{fmt(r["capped"]["mean"])} |')
    shared = result["latency"]["all_events"]["shared"]
    lines += ["", "With a common threshold height for both states on the original events, "
              f'the difference was {fmt(shared["difference"]["mean"])} ms '
              f'in {shared["difference"]["n"]} complete pairs.']
    return lines+["", "Event, reference and residual refer to matched intervals. All events and periodic controls "
                  "use their own speed and phase thresholds. A timing difference and a change in mean magnitude "
                  "answer separate questions.", ""]
