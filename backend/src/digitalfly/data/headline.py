"""One sentence for a saved toolkit report: what was driven and changed, and the largest effect with its numbers. The
report list, the notebook and the Overview all show this line, so it is worded here and nowhere else.

It uses only numbers the report holds, and the effect it names is the one the report's drawing marks: the largest among
the types that were neither driven nor changed by hand. A report of another kind, or one whose fields are missing or
damaged, has no line."""
import math

MINUS = "−"
MODES = {"silence": "Silencing", "scale": "Scaling", "activate": "Activating"}
DONE = {"silence": "silenced", "scale": "scaled", "activate": "activated"}
SMALL = .01  # a change under this share of the activity is said as such and has no direction
PROBES = {"cut": "Cutting the connections from {source} to {target}",
          "patch": "Giving {target} the activity it has when only {source} is driven",
          "gap": "Adding an electrical link between {source} and {target}"}
SCORES = {"turn_target_right": "turn toward a target on the right", "turn_target_left": "turn toward a target on the left",
          "equal_input_turn": "turn with equal input", "abs_equal_input_turn": "size of the side bias"}
FAMILIES = {"erdos-renyi": "Erdős–Rényi", "strength-sa": "annealed strength"}


def _maker(report: dict):
    command = report.get("command")
    if report.get("format") == "digitalfly-scorecard":
        return _scorecard
    return LINES.get(command) if isinstance(command, str) else None


def has_line(report: dict) -> bool:
    """Whether this kind of report has a sentence, given its first fields."""
    return _maker(report) is not None


def result_line(report: dict) -> str | None:
    """The sentence for a report's top-level fields, or None."""
    try:
        make = _maker(report)
        if any(not isinstance(report[k], list) for k in ("drive", "interventions", "events", "rows") if k in report):
            return None  # an empty list says nothing was driven or changed, and a damaged one says nothing
        return make(report) if make else None
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        return None


def number(value: float) -> str:
    """A rate or score as the app writes it (num in frontend/src/lab/lab.ts)."""
    a = abs(value)
    if not math.isfinite(a):
        raise ValueError("not a number")
    if a == 0:
        return "0"
    if a >= 100:
        text = f"{a:.0f}"
    elif a >= 1:
        text = f"{a:.2f}"
    elif a >= .01:
        text = f"{a:.3f}"
    elif a >= 1e-4:
        text = f"{a:.2g}"
        digits = -math.floor(math.log10(float(text))) + 1  # 0.00080 keeps its second digit
        text = f"{float(text):.{digits}f}"
    else:
        mantissa, exponent = f"{a:.1e}".split("e")
        text = f"{mantissa}e{int(exponent)}"
    return MINUS + text if value < 0 else text


def _plural(n: int, word: str) -> str:
    return f"{n:,} {word}" if n == 1 else f"{n:,} {word}s"


def _named(items: list[tuple[str, str]]) -> str:
    """"KC", "KC and LN" or "KC, LN and 4 more types", with the side where it is one side."""
    names = [name if side == "both" else f"{name} ({side})" for name, side in items]
    if len(names) > 3:
        return f"{names[0]}, {names[1]} and {len(names) - 2} more types"
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _drive(report: dict) -> str:
    drive = report["drive"]
    if not drive:
        return "with nothing driven"
    values = {d["value"] for d in drive}
    at = f" at {values.pop():g}" if len(values) == 1 else ""
    return f"with {_named([(d['cell_type'], d['side']) for d in drive])} driven{at}"


def _changing(changes: list[dict]) -> str:
    """"Silencing KC", "Scaling KC ×0.5", or "Changing KC, LN and 4 more types" when they are not all changed alike."""
    what = _named([(c["cell_type"], c["side"]) for c in changes])
    kinds = {(c["mode"], c["value"]) for c in changes}
    if len(kinds) > 1:
        return f"Changing {what}"
    mode, value = kinds.pop()
    return f"{MODES[mode]} {what}" + {"silence": "", "scale": f" ×{value or 0:g}", "activate": f" at {value or 0:g}"}[mode]


def _moved(before: float, after: float, name: str, most: bool) -> str:
    """"lowered KC the most, by 76%, from 0.178 to 0.042"."""
    verb = "raised" if after > before else "lowered"
    share = None
    if abs(before) >= 1e-12:
        percent = round(100 * abs(after - before) / abs(before))
        share = f"by {f'{percent:,}%' if percent else 'less than 1%'}"
    text = f"{verb} {name}" + (" the most" if most else "")
    return f"{text}{',' if most else ''} {share}, from {number(before)} to {number(after)}" if share else \
        f"{text}{',' if most else ''} from {number(before)} to {number(after)}"


def _plain(rows: list[dict]) -> list[dict]:
    """The rows that are findings: neither driven nor changed by hand."""
    return [r for r in rows if not r["driven"] and not r["manipulated_type"]]


def _open_loop(report: dict) -> str | None:
    changes, rows = report["interventions"], _plain(report["rows"])
    if not rows:
        return None
    if not changes:
        top = max(rows, key=lambda r: abs(r["baseline"]))
        most = "" if len(rows) == 1 else f", the most of {_plural(report['types_measured'], 'measured type')}"
        return f"{top['cell_type']} averaged {number(top['baseline'])}{most}, {_drive(report)}."
    top = max(rows, key=lambda r: abs(r["change"]))
    if not top["change"]:
        return f"{_changing(changes)} changed {_none(rows)}, {_drive(report)}."
    effect = _moved(top["baseline"], top["manipulated"], top["cell_type"], len(rows) > 1)
    return f"{_changing(changes)} {effect}, {_drive(report)}."


def _gains(report: dict) -> str | None:
    """Whether the effect of an experiment keeps its direction at every gain, for the type it moved most at its own."""
    changes, rows, gains = report["interventions"], _plain(report["rows"]), report["gains"]
    if not rows:
        return None
    own, over = gains.index(report["gain"]), f"from {number(gains[0])} to {number(gains[-1])}"
    if not changes:
        top = max(rows, key=lambda r: abs(r["baseline"][own]))
        return (f"{top['cell_type']} averaged {number(min(top['baseline']))} to {number(max(top['baseline']))} over "
                f"{len(gains)} gains {over}, {_drive(report)}.")
    top = max(rows, key=lambda r: abs(r["manipulated"][own] - r["baseline"][own]))
    pairs = list(zip(top["baseline"], top["manipulated"], strict=True))
    if len(pairs) != len(gains):
        raise ValueError("a gain without a value")
    down, up = (sum(s * (m - b) > max(SMALL * abs(b), 1e-12) for b, m in pairs) for s in (-1, 1))
    name, still = top["cell_type"], len(gains) - down - up
    if not down and not up:
        return f"{_changing(changes)} moved {name} by less than 1% at all {len(gains)} gains {over}, {_drive(report)}."
    parts = [f"{verb} {name} at {n if n < len(gains) else f'all {n}'}" if i == 0 else f"{verb} it at {n if n > 1 else 'one'}"
             for i, (n, verb) in enumerate(sorted(((n, v) for n, v in ((down, "lowered"), (up, "raised")) if n),
                                                  reverse=True))]
    said = parts[0] + (f" of {len(gains)}" if down + up < len(gains) or len(parts) > 1 else "") + f" gains {over}"
    said += f" and {parts[1]}" if len(parts) > 1 else ""
    said += f", and moved it by less than 1% at {f'the other {still}' if still > 1 else 'the other'}" if still else ""
    return f"{_changing(changes)} {said}, {_drive(report)}."


def _none(rows: list[dict]) -> str:
    return f"nothing in {rows[0]['cell_type']}" if len(rows) == 1 else f"none of {_plural(len(rows), 'measured type')}"


def _switched(report: dict) -> str | None:
    """What the second run of a trace changed, and when: "Silencing AOTU025 from 200 to 350 ms"."""
    probe = report.get("probe")
    if probe:
        return PROBES[probe["kind"]].format(**probe)
    held = [{**m, "from": 0} for m in report["interventions"]]
    done = []
    for event in report["events"]:
        if event["action"] in ("drive", "stop-drive"):
            continue
        for item in [h for h in held if h["cell_type"] == event["cell_type"]
                     and "both" in (h["side"], event["side"], "both" if h["side"] == event["side"] else "")]:
            held.remove(item)
            done.append({**item, "to": event["at_ms"]})
        if event["action"] != "release":
            held.append({"cell_type": event["cell_type"], "side": event["side"], "mode": event["action"],
                         "value": event["value"], "from": event["at_ms"]})
    changes = done + held
    if not changes:
        return None
    if len(changes) > 1:
        names = {(c["cell_type"], "both"): c for c in changes}
        alike = len({(c["mode"], c["value"]) for c in changes}) == 1
        return (_changing([{**c, "side": "both"} for c in names.values()]) if alike else f"Changing {_named(list(names))}") \
            + (" at chosen times" if report["events"] else "")
    change = changes[0]
    when = f" from {change['from']} to {change['to']} ms" if "to" in change else \
        f" from {change['from']} ms" if change["from"] else ""
    return _changing([change]) + when


def _trace(report: dict) -> str | None:
    """The largest difference between the two runs at any moment, which the drawing marks as what moved most."""
    changed, trace = _switched(report), report["trace"]
    parts = [i for i, p in enumerate(trace["parts"]) if not p["driven"] and not p["manipulated_type"]]
    if not parts:
        return None
    best = None
    for i in parts:
        for t, a, b in zip(trace["t_ms"], trace["baseline"][i], trace["manipulated"][i], strict=True):
            size = None if a is None or b is None else abs(b - a) if changed else abs(b)
            if size is not None and (best is None or size > best[0]):
                best = (size, i, t, a, b)
    if best is None:
        return None
    size, i, t, a, b = best
    name = trace["parts"][i]["cell_type"]
    if not changed:
        return f"{name} peaked at {number(b)} at {t:g} ms, {_drive(report)}."
    if not size:
        return f"{changed} changed {_none([trace['parts'][k] for k in parts])}, {_drive(report)}."
    return f"{changed} {_moved(a, b, name, len(parts) > 1)} at {t:g} ms, {_drive(report)}."


def _scan(report: dict) -> str | None:
    rows = [r for r in report["rows"] if r["error"] is None and not r["driven"]]
    if not rows:
        return None
    top, target = max(rows, key=lambda r: abs(r["change"])), report["target"]
    name = target[0] if len(target) == 1 else f"the {len(target)} targets"
    tried = f"Of {_plural(report['types_scanned'], 'type')} {DONE[report['mode']]} one by one"
    if not top["change"]:
        return f"{tried}, none changed {name}, {_drive(report)}."
    effect = _moved(report["baseline_target_activity"], top["target_activity"], name, True)
    return f"{tried}, {top['cell_type']} {effect}, {_drive(report)}."


def score_subject(name: str) -> str:
    for start, words in (("open_loop.activity.", "activity of "), ("open_loop.change.", "change in ")):
        if name.startswith(start):
            return words + name[len(start):]
    return SCORES.get(name, name.replace("_", " "))


def placings(report: dict) -> tuple[str, list[tuple[str, dict]]]:
    """The score a shuffled-wiring report opens on and, for each kind of shuffle, its name and that score's statistics
    in the first mode. An experiment that changed something opens on the change, since that is what it asks about, and
    any other on its first score (openingScore in frontend/src/lab/lab.ts)."""
    real = report["comparison"]["real"]["scores"]
    name = min(real, key=lambda n: 0 if n.startswith("open_loop.change.") else 1 if n.startswith("open_loop.") else 2)
    found = []
    for f in report["comparison"]["families"]:
        s = f["scores"].get(name) if f["mode"] == report["modes"][0] else None
        if s and s["n"]:
            base = f["family"].removesuffix("-sign")
            found.append((FAMILIES.get(base, base.replace("-", " ")) + (" by-sign" if base != f["family"] else ""), s))
    return name, found


def _floor(draws: int) -> str:
    """The smallest two-sided p so many draws can give, never rounded to zero."""
    p = 2 / (draws + 1)
    return f"{p:.3f}" if p >= .001 else number(p)


def _nulls(report: dict) -> str | None:
    """Where the first score sits among the shuffles of each kind."""
    name, found = placings(report)
    clauses, floors = [], set()
    for family, s in found[:3]:
        p, value = s["p_two_sided"], s["real"]
        where = "above all" if value > s["max"] else "below all" if value < s["min"] else "among the"
        clauses.append(f"{where} {s['n']:,} {family} shuffles "
                       f"(p {'<0.001' if p < .001 else f'{p:.3f}'})")
        if p <= 2 / (s["n"] + 1) + 1e-9:  # beyond every draw: the p is as low as so many draws can give
            floors.add(s["n"])
    if not clauses:
        return None
    more = f", with {len(found) - 3} more kinds in the report" if len(found) > 3 else ""
    placed = clauses[0] if len(clauses) == 1 else f"{', '.join(clauses[:-1])} and {clauses[-1]}"
    changes = [m for spec in report["scores"] if isinstance(spec, dict) and name.startswith("open_loop.")
               for m in spec["open_loop"]["manipulations"]]
    held = f" with {_named([(m['name'], m.get('side', 'both')) for m in changes])} " + (
        "silenced" if all(m["mode"] == "silence" for m in changes) else "changed") if changes else ""
    return f"The {score_subject(name)}{held}, {number(found[0][1]['real'])}, is {placed}{more}." + (
        f" With {_plural(min(floors), 'draw')} p cannot be lower than {_floor(min(floors))}." if floors else "")


def _fit(report: dict) -> str:
    labels, errors = [s["label"] for s in report["settings"]], report["errors"]
    what = labels[0] if len(labels) == 1 else f"{labels[0]} and {_plural(len(labels) - 1, 'more setting')}"
    line = (f"Fitting {what} took the error on {_plural(len(report['targets']), 'target')} from "
            f"{number(errors['fitted']['defaults'])} to {number(errors['fitted']['fit'])}.")
    held = errors["held_out"]
    return line + (f" On targets held out it was {number(held['fitted'])}." if held and held.get("fitted") is not None
                   else " No target was held out.")


def _ablation(report: dict) -> str | None:
    top = max(report["rows"], key=lambda r: abs(r["change"]))
    return (f"Of {_plural(report['types_scanned'], 'type')} silenced one by one, {top['cell_type']} changed the turn the "
            f"most, from {number(report['intact_turn'])} to {number(top['turn'])}.")


def _trials(report: dict) -> str:
    trials = report["trials"]
    reached = sum(bool(t["reached"]) for t in trials)
    return f"The fly reached the target in {reached} of {_plural(len(trials), 'trial')} of {report['duration_s']:g} s."


def _scorecard(report: dict) -> str:
    s = report["summary"]
    scored, left = s["scored"], len(report["tests"]) - s["scored"]
    if not scored:
        return f"None of {_plural(left, 'test')} could be scored."
    given = sum(t["status"] == "pass" and bool(t.get("by_construction")) for t in report["tests"])
    return (f"{s['pass']} of {scored} scored tests passed"
            + (f", {given} of them by construction" if given else "")
            + (f", and {s['partial']} passed in part" if s["partial"] else "") + "."
            + (f" {left} could not be scored." if left else ""))


LINES = {"open-loop": _open_loop, "open-loop-gains": _gains, "open-loop-trace": _trace, "open-loop-scan": _scan, "nulls": _nulls, "fit": _fit,
         "ablation": _ablation, "trials": _trials}
