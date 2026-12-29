"""Versioned research notebooks and measurements on saved model traces.

An observation is supplied by the researcher. The software cannot establish its
independence, its calibration or what happened in an animal.
"""
import hashlib
import json
import math
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

import numpy as np
from pydantic import Field, model_validator

from digitalfly.api.models import StrictModel
from digitalfly.data import headline, reports

Name = Annotated[str, Field(min_length=1, max_length=210)]
Note = Annotated[str, Field(max_length=5000)]
LIMIT = 32 << 20


class Observation(StrictModel):
    source: Name
    units: Name
    times: list[int] = Field(min_length=2, max_length=1000)
    values: list[float] = Field(min_length=2, max_length=1000)
    series: Literal["baseline", "manipulated", "change"] = "change"
    held_out: bool = False

    @model_validator(mode="after")
    def aligned(self):
        if not self.source.strip() or len(self.times) != len(self.values) or sorted(set(self.times)) != self.times:
            raise ValueError("Give the source and one value per time, in strictly increasing order.")
        if any(abs(x) > 1e12 for x in self.values):
            raise ValueError("Check the scale of the observation.")
        return self


class Measurement(StrictModel):
    report_id: Name
    cell_type: Name
    side: Literal["both", "left", "right"] = "both"
    start_ms: int = Field(default=0, ge=0, lt=10000)
    end_ms: int | None = Field(default=None, ge=1, le=10000)
    observation: Observation | None = None


class Comparison(StrictModel):
    measurements: list[Measurement] = Field(min_length=1, max_length=12)
    mapping: Note = ""


class Notebook(StrictModel):
    question: str = Field(min_length=1, max_length=500)
    hypothesis: Note = ""
    prediction: Note = ""
    controls: Note = ""
    evidence: Note = ""
    conclusion: Note = ""
    unresolved: Note = ""
    reports: list[Name] = Field(default_factory=list, max_length=24)
    comparison: Comparison | None = None
    id: str | None = Field(default=None, pattern="^[0-9a-f]{32}$")
    revision: int = Field(default=0, ge=0, le=10**9)


def read_report(root, key, remaining=LIMIT):
    try:
        if key.startswith("run:"):
            from digitalfly.data.research import saved_run_directory
            path = saved_run_directory(key[4:], root / "runs") / "metadata.json"
            if path.is_symlink():
                raise ValueError("Run metadata must be a regular file.")
        else:
            path = reports.report_file(root, key)
        with path.open("rb") as f:
            raw = f.read(remaining + 1)
    except (KeyError, OSError):
        raise ValueError(f"Report {key} is unavailable.") from None
    if len(raw) > remaining:
        raise ValueError("Select fewer or smaller reports. A study can read up to 32 MiB.")
    try:
        obj = json.loads(raw)
        json.dumps(obj, allow_nan=False)
        if not isinstance(obj, dict) or not isinstance(obj.get("run_id" if key.startswith("run:") else "command"), str):
            raise ValueError
    except (ValueError, RecursionError):
        raise ValueError(f"{key} is not a complete toolkit report.") from None
    return obj, hashlib.sha256(raw).hexdigest(), len(raw)


def load_many(root, keys):
    remaining, data, hashes = LIMIT, {}, {}
    for key in dict.fromkeys(keys):
        data[key], hashes[key], size = read_report(root, key, remaining)
        remaining -= size
    return data, hashes


def _series(report, item):
    try:
        if report.get("command") != "open-loop-trace" or not isinstance(report.get("units"), str):
            raise ValueError
        t = report["trace"]
        names = [p["cell_type"] for p in t["parts"]]
        if names.count(item.cell_type) != 1:
            raise ValueError
        idx = names.index(item.cell_type)
        suffix = "" if item.side == "both" else "_" + item.side
        arrays = [np.asarray(v, dtype=float) for v in (
            t["t_ms"], t["baseline" + suffix][idx], t["manipulated" + suffix][idx])]
        x, b, m = arrays
        if (x.ndim != 1 or not 2 <= len(x) <= 1000 or x[0] != 0 or x[-1] > 10000
                or np.any(np.diff(x) <= 0) or np.any(x != np.floor(x))
                or any(v.shape != x.shape or not np.isfinite(v).all() or np.max(np.abs(v)) > 1e12 for v in arrays)):
            raise ValueError
        return x, b, m
    except (TypeError, ValueError, IndexError, KeyError, OverflowError):
        raise ValueError(f"{item.report_id} needs a complete trace of {item.cell_type} ({item.side}).") from None


def measure(report, item):
    """Right-endpoint means and integrals, including a short final step. Require actual sampled boundaries."""
    x, b, m = _series(report, item)
    a = item.start_ms
    z = item.end_ms if item.end_ms is not None else int(x[-1])
    if not a < z or a not in x or z not in x:
        raise ValueError(f"Choose two recorded times in increasing order, from 0 to {int(x[-1])} ms "
                         f"for {item.report_id} (interval {x[1]:g} ms, plus the last sample).")
    use = (x > a) & (x <= z)
    dt = np.diff(x[(x >= a) & (x <= z)])
    d = m - b
    def mean(v):
        return float(np.average(v[use], weights=dt))

    base, treatment, effect = mean(b), mean(m), mean(d)
    peak_index = int(np.argmax(abs(d[use])))
    peak = float(d[use][peak_index])
    peak_time = int(x[use][peak_index])
    onset = np.flatnonzero(abs(d[use]) >= abs(peak) * .1)
    # The last excursion beyond 10% avoids credit for a transient crossing.
    last = int(np.flatnonzero(abs(d) > .1 * abs(peak))[-1]) if peak else len(x)
    recovery = int(x[last + 1] - z) if z < x[-1] and last + 1 < len(x) else None
    if recovery is not None:
        recovery = max(0, recovery)
    result = dict(report_id=item.report_id, circuit=report.get("circuit"), cell_type=item.cell_type, side=item.side,
                  start_ms=a, end_ms=z, units=report.get("units"), labels=report.get("labels"), seed=report.get("seed"),
                  baseline=base, manipulated=treatment, change=effect, percent=100*effect/base if abs(base)>1e-12 else None,
                  integral=effect*(z-a), peak=peak, peak_ms=peak_time if peak else None,
                  latency_ms=int(x[use][onset[0]] - a) if peak else None, recovery_ms=recovery,
                  samples=len(dt), t_ms=x[use].tolist(), baseline_series=b[use].tolist(), series=m[use].tolist())
    if obs := item.observation:
        if not result["units"] or obs.units != result["units"]:
            raise ValueError(f"Match the simulation units exactly ({result['units']}).")
        if obs.times[0] < a or obs.times[-1] > z:
            raise ValueError("Every observation must fall inside the selected time window.")
        series = {"baseline": b, "manipulated": m, "change": d}[obs.series]
        predicted = np.interp(obs.times, x, series)
        residual = predicted - obs.values
        result["validation"] = dict(source=obs.source, held_out_by_user=obs.held_out, n=len(predicted),
                                    rmse=float(np.sqrt(np.mean(residual**2))), bias=float(residual.mean()),
                                    predicted=predicted.tolist(), residual=residual.tolist(), series=obs.series)
    return result


def _design(report, row):
    fields = ("circuit", "species", "parameters", "dynamics", "drive", "interventions", "events", "probe", "uncertainty", "signs",
              "fitted_state", "ms", "record_every_ms", "units", "seed")
    design = {k: report.get(k) for k in fields}
    prov = report.get("provenance") or {}
    if not isinstance(prov, dict) or not isinstance(design["parameters"] or {}, dict):
        raise ValueError("Malformed trace settings or provenance.")
    design.update(circuits=prov.get("circuits"), git_commit=prov.get("git_commit"), git_dirty=prov.get("git_dirty"),
                  packages=prov.get("packages"), standing=report.get("standing"),
                  **{k: row[k] for k in ("cell_type", "side", "start_ms", "end_ms")})
    return design


def compare(data, request):
    rows, designs = [], []
    for item in request.measurements:
        report = data[item.report_id]
        row = measure(report, item)
        rows.append(row)
        designs.append(_design(report, row))
    changes = [k for k in designs[0] if any(v[k] != designs[0][k] for v in designs[1:])]
    if "units" in changes or "dynamics" in changes:
        raise ValueError("Compare like units and dynamics. Keep rate and spiking experiments separate.")
    if {"cell_type", "species", "circuit", "circuits"} & set(changes) and not request.mapping.strip():
        raise ValueError("Explain how the parts correspond across circuits or cell types before comparing them.")
    if {"start_ms", "end_ms"} & set(changes):
        raise ValueError("Choose the same window for every trace.")
    effects = [r["change"] for r in rows]
    settings = [d["parameters"] or {} for d in designs]
    varied = {k: [p.get(k) for p in settings] for k in sorted(set().union(*settings))
              if any(p.get(k) != settings[0].get(k) for p in settings[1:])}
    ci = None
    if (changes == ["seed"] and designs[0]["dynamics"] == "spiking" and len(rows) >= 3
            and designs[0]["circuits"] and all(isinstance(r["seed"], int) for r in rows)
            and len({r["seed"] for r in rows}) == len(rows)):
        from scipy.stats import t
        margin = float(t.ppf(.975, len(rows)-1) * np.std(effects, ddof=1) / math.sqrt(len(rows)))
        ci = [float(np.mean(effects)) + sign * margin for sign in (-1, 1)]
    return dict(rows=rows, changed=changes, parameters=varied, mapping=request.mapping,
                differences={k: [d[k] for d in designs] for k in changes if k != "parameters"},
                effect_range=[min(effects), max(effects)], seed_mean_95=ci,
                direction=("single" if len(rows) == 1 else "unchanged" if not changes else
                           "all positive" if min(effects) > 0 else "all negative" if max(effects) < 0 else "mixed or zero"),
                note="Model responses only. Sampling intervals and assumptions can affect estimates. "
                     "A seed interval describes simulation noise, not biological variation.")


def analyze(root, request):
    data, hashes = load_many(root, [m.report_id for m in request.measurements])
    return dict(compare(data, request), sha256=hashes)


def _db(root: Path):
    directory = root / "runs" / "notebooks"
    if directory.is_symlink() or (directory / "studies.sqlite3").is_symlink():
        raise ValueError("The notebooks folder and database must not be links.")
    directory.mkdir(exist_ok=True, parents=True)
    conn = sqlite3.connect(directory / "studies.sqlite3", timeout=5)
    conn.execute("CREATE TABLE IF NOT EXISTS revisions (id TEXT, revision INTEGER, saved TEXT, "
                 "question TEXT, content TEXT, PRIMARY KEY(id,revision))")
    return conn


def list_books(root):
    with closing(_db(root)) as db:
        return [dict(id=k, revision=r, question=q, saved=s) for k,r,q,s in db.execute(
            "SELECT id,max(revision),question,saved FROM revisions GROUP BY id ORDER BY saved DESC")]


def get_book(root, key, revision=None):
    if revision is not None and not 1 <= revision <= 10**9:
        raise ValueError("Choose a saved revision.")
    with closing(_db(root)) as db:
        row = db.execute("SELECT content FROM revisions WHERE id=? AND (? IS NULL OR revision=?) "
                         "ORDER BY revision DESC LIMIT 1", (key,revision,revision)).fetchone()
    if not row:
        raise ValueError("No such saved notebook revision.")
    return json.loads(row[0])


def save_book(root, book):
    if not book.question.strip() or bool(book.id) != bool(book.revision):
        raise ValueError("Give the question. To revise a notebook supply its id and current revision together.")
    if book.comparison:
        for m in book.comparison.measurements:
            if m.report_id not in book.reports:
                raise ValueError("Attach every measured report to this notebook.")
    if len(set(book.reports)) != len(book.reports):
        raise ValueError("Attach each report only once.")
    if book.comparison and len({m.report_id for m in book.comparison.measurements}) != len(book.comparison.measurements):
        raise ValueError("Choose one measurement per notebook report.")
    data, hashes = load_many(root, book.reports)
    answer = compare(data, book.comparison) if book.comparison else None
    key = book.id or uuid4().hex
    saved = datetime.now(timezone.utc).isoformat()
    draft = dict(book.model_dump(), id=key, revision=book.revision+1)
    result = dict(book=draft, saved=saved, sha256=hashes, analysis=answer)
    with closing(_db(root)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT revision,content FROM revisions WHERE id=? ORDER BY revision DESC LIMIT 1",
                              (key,)).fetchone()
        if book.revision != (previous[0] if previous else 0):
            raise RuntimeError("The notebook changed. Reopen the latest revision or save a new copy.")
        if previous:
            old = json.loads(previous[1])["sha256"]
            if any(hashes[k] != old[k] for k in hashes.keys() & old.keys()):
                raise ValueError("An attached report changed on disk. Review it and save a new copy.")
        db.execute("INSERT INTO revisions VALUES(?,?,?,?,?)",
                   (key,draft["revision"],saved,book.question,json.dumps(result, allow_nan=False)))
    return result


def export(root, key, revision=None):
    from digitalfly.simulation.experiment import shareable
    result = get_book(root, key, revision)
    data, hashes = load_many(root, result["book"]["reports"])
    if hashes != result["sha256"]:
        raise ValueError("A report changed since this revision. Export stopped.")
    return dict(result, format="connectarium-study-1", reports=shareable(data),
                method="Right-endpoint integration on (start_ms, end_ms]. Latency and sustained recovery at 10% "
                       "of absolute peak. Source digests refer to original file bytes.",
                notice="Local study. Local paths in the reports are shortened. Review notes, provenance and data "
                       "licences before sharing.")


def plan(request, question=""):
    from digitalfly.data.experiments import validate_trace
    p, data, _, sampling = validate_trace(request)
    controls = ["Keep the same drive and seed in both runs. The trace already includes this baseline.",
                "Compare to rewired circuits with the same degree constraints.",
                "Reserve independent observations before tuning any setting."]
    warnings = []
    if request.probe:
        controls.append("Repeat with a different source or target of similar size.")
    elif not request.manipulations and not any(e.action in ("activate","scale","silence") for e in request.events):
        warnings.append("Only drive changes are set. Both traces will have the same input and no intervention.")
    if not request.drive and not any(e.action == "drive" for e in request.events):
        warnings.append("No external drive. Check for a silent baseline.")
    if p.dynamics == "spiking":
        controls.append("Repeat with at least three distinct seeds and all other settings fixed.")
    if any(e.at_ms % sampling["record_every_ms"] for e in request.events):
        warnings.append("Some switches are between samples. Choose a finer interval for exact window boundaries.")
    variants = []
    for field, value in (("other_transmitters", "excitatory" if p.other_transmitters == "excluded" else "excluded"),
                         ("global_gain", min(1., p.global_gain * 1.2)) if p.dynamics == "rate" else
                         ("seed", (request.seed+1) % 2**31)):
        if field == "global_gain" and value == p.global_gain:
            continue
        alternative = request.model_dump(exclude_unset=True)
        if field == "seed":
            alternative[field] = value
        else:
            alternative["parameters"] = {**(alternative.get("parameters") or {}), field: value}
        try:
            validate_trace(type(request).model_validate(alternative))
        except ValueError:
            continue
        variants.append(alternative)
    steps = request.ms * (3 if request.probe and request.probe.kind == "patch" else 2)
    cost = steps * len(data.ids) * (10 if p.dynamics == "spiking" else 1)
    return dict(question=question, experiment=request.model_dump(exclude_unset=True), controls=controls,
                variants=variants, sampling=sampling, neuron_steps=cost, warnings=warnings, circuit_sha256=data.sha256,
                parameters=p.model_dump(), note="Check variants separately. These are engineered model contrasts.")


def compact(result):
    for row in result["rows"]:
        for k in ("t_ms", "baseline_series", "series"):
            row.pop(k, None)
    return result


class Evidence(StrictModel):
    reports: list[Name] = Field(min_length=1, max_length=24)


def wiring_outcomes(wiring):
    """Expose matched controls alongside measured scores in Notebook report comparisons."""
    out = {}
    for group, g in wiring.get("groups", {}).items():
        prefix = f"Wiring · {group}"
        for metric in ("rmse", "mae"):
            for name in ("measured", "own", "zero"):
                out[f"{prefix} · {name} {metric.upper()} (°/s)"] = g[name][metric]
            for name, stats in g["families"].items():
                out[f"{prefix} · {name} mean {metric.upper()} (°/s)"] = stats[metric]["mean"]
        for name, stats in g["families"].items():
            out[f"{prefix} · {name} joint p"] = stats["p_joint"]
        out[f"{prefix} · both errors and all families p"] = g["p_joint"]
        out[f"{prefix} · including unsupported p"] = g["p_worst"]
        out[f"{prefix} · beats own on both"] = int(g["beats_own"])
    for key, baseline in wiring.get("baselines", {}).items():
        for method, stats in baseline["methods"].items():
            for metric in ("rmse", "mae"):
                out[f"{key} · {baseline['channel']} · {method} {metric.upper()} (°/s)"] = stats[metric]
    return out


def motor_outcomes(report):
    """Comparable units, with reconstruction, prediction and exploratory checks named separately."""
    out = wiring_outcomes(report.get("wiring", {}))
    primary = report.get("primary")
    auc_name = "contact AUROC" if report["cohort"] == "gait-contact" else "turn AUROC"
    for label, summary in report["averages"].items():
        speed_unit = "mm/s" if summary.get("units") == "mm/s" else "°/s"
        for field, unit in (("rmse", f"RMSE ({speed_unit})"), ("mae", f"MAE ({speed_unit})"), ("distance", "distance (mm)"),
                            ("bearing", "absolute bearing (°)"), ("swing_loss", "swing attenuation"),
                            ("auc", auc_name), ("amplitude_mv", "stride amplitude (mV)"),
                            ("partial", "partial correlation"), ("delta_r", "fast minus slow r"),
                            ("sign_p", "one-sided sign p"), ("delta_excess", "excess agreement difference"),
                            ("crps", "CRPS (°/s)"), ("coverage80", "80% coverage")):
            if summary.get(field) is not None:
                out[f"{label} {unit}"] = summary[field]
    block = report["averages"].get(primary, {})
    if "measured_p90" in block:
        out["Measured mean absolute yaw (°/s)"] = block["measured"]
        out["Primary mean absolute yaw (°/s)"] = block["magnitude"]
        out["Measured absolute yaw P90 (°/s)"] = block["measured_p90"]
        out["Primary absolute yaw P90 (°/s)"] = block["p90"]
        if "current" in report:
            out["Recent yaw reconstruction r"] = report["current"]["correlation"]
    if report["cohort"] in ("contact-test", "contact-session") and "ranges" in report:
        ranges = report["ranges"]["averages"]
        for label, r in ranges.items():
            out[f"Exploratory {label} distribution CRPS (°/s)"] = r["crps"]
        out["Exploratory primary 80% interval coverage"] = ranges[primary]["coverage80"]
    if report["cohort"] == "serotonin-test":
        for method, r in report["ranges"].items():
            out[f"{method} CRPS (°/s)"] = r["crps"]
            out[f"{method} Brier score"] = r["brier"]
            out[f"{method} 80% coverage"] = r["coverage80"]
        for check, group in report["groups"].items():
            for ref, comparison in group["comparisons"].items():
                out[f"{check} green minus {ref} CRPS (°/s)"] = comparison["crps"]["change"]
                out[f"{check} green minus {ref} Brier"] = comparison["brier"]["change"]
    if report["cohort"] == "quiet-test":
        for name, guard in report["primary_guards"].items():
            stats = report["groups"][name][guard]
            for band in ("quiet", "moving", "all"):
                label = f"{name} {band}"
                diff = stats["contrasts"][band]["Motion alone"]
                out[f"{label} change in CRPS (°/s)"] = diff["crps"]["change"]
                out[f"{label} change in Brier score"] = diff["brier"]["change"]
                out[f"{label} flies lower on both"] = diff["wins"]
            out[f"{name} quiet minus moving CRPS change (°/s)"] = stats["interaction"]["change"]
            for ref, v in stats["contrasts"]["common"].items():
                out[f"{name} CRPS change vs {ref} (°/s)"] = v["crps"]["change"]
                out[f"{name} Brier change vs {ref}"] = v["brier"]["change"]
    if report["cohort"] == "magnitude-test":
        for group, g in report["groups"].items():
            for method, stats in g["methods"].items():
                base = f"{group} {method}"
                out[f"{base} RMSE floor (°/s)"] = stats["rmse_floor"]
                out[f"{base} MAE floor (°/s)"] = stats["mae_floor"]
                out[f"{base} necessary size ratio limit for lower MAE"] = stats["necessary_mae_ratio"]
            reference = next(iter(g["methods"].values()))
            for k in ("zero_rmse", "zero_mae", "static_rmse", "static_mae"):
                out[f"{group} {k.replace('_', ' ')} (°/s)"] = reference[k]
        for name, stats in report["shared_native"].items():
            out[f"Native {name} MAE floor (°/s)"] = stats["mae_floor"]
    if report["cohort"] == "native-test":
        for label, r in report["ranges"].items():
            out[f"{label} CRPS (°/s)"] = r["crps"]
            out[f"{label} Brier (absolute yaw ≥30°/s)"] = r["brier"]
            out[f"{label} 80% coverage"] = r["coverage80"]
        out["Time since scan start (ms)"] = report["clock"]["mean_age_ms"]
    if report["cohort"] == "ball-test":
        for name, r in report["ranges"].items():
            out[f"{name} CRPS (°/s)"] = r["crps"]
            out[f"{name} Brier (absolute yaw ≥30°/s)"] = r["brier"]
            out[f"{name} 80% coverage"] = r["coverage80"]
            out[f"{name} mean coverage error across speed bands"] = r["coverage_error"]
        out["Flies lower on all three contrasts"] = report["changes"]["wins"]
        out["Dates lower on all three contrasts"] = report["daily_changes"]["wins"]
    if report["cohort"] == "scene-test":
        for name, r in report["ranges"].items():
            out[f"{name} CRPS (°/s)"] = r["crps"]
            out[f"{name} Brier (absolute yaw ≥30°/s)"] = r["brier"]
            out[f"{name} 80% coverage"] = r["coverage80"]
            out[f"{name} mean coverage error across speed bands"] = report["coverage_error"][name]
        out["Fraction receiving the wall correction"] = report["wall_fraction"]
        out["Videos lower on all four comparisons"] = report["joint"]
        out["Dates lower on all four comparisons"] = report["daily"]["joint"]
        out["Videos lower using legs alone"] = report["leg_joint"]
        out["Videos lower using the antenna axis"] = report["alternate_joint"]
    if report["cohort"] == "consistency-test":
        for label, r in report["ranges"].items():
            out[f"{label} distribution CRPS (°/s)"] = r["crps"]
            out[f"{label} distribution 80% coverage"] = r["coverage80"]
        for band, r in report["bands"].items():
            out[f"{band} contribution to change in MAE (°/s)"] = r["change_total"]
    if report["cohort"] == "voltage-test":
        for group, g in report["groups"].items():
            main = g["matched"]["voltage"]
            out[f"{group} matched forward change (mm/s)"] = main["forward"]["mean"]
            out[f"{group} matched one-sided sign p"] = main["forward"]["sign_p"]
            out[f"{group} matched absolute yaw change (°/s)"] = main["abs_yaw"]["mean"]
    if report["cohort"] == "social-test":
        for split, g in report["groups"].items():
            out[f"{split} mean magnitude ratio"] = g["scale"]["ratios"]["magnitude"]
            out[f"{split} absolute P90 ratio"] = g["scale"]["ratios"]["p90"]
            out[f"{split} recent yaw reconstruction r"] = g["diagnostic"]["reconstructed"]["mean"]
            out[f"{split} future yaw from support r"] = g["diagnostic"]["future"]["mean"]
    if report["cohort"] == "kinetics-test":
        for study, results in report["groups"].items():
            controls = results["shuffles"]
            out[f"{study} shuffled signs lower on both (fraction)"] = controls["both_lower"]/controls["draws"]
    if report["cohort"] == "correction-test":
        if "activation" in report:
            out["Event stance minus swing 20–50 ms (°/s)"] = report["activation"]["select"]["early"]["mean"]
        if "matched" in report:
            main = report["matched"]["main"]
            out["Matched stance contrast after natural motion 20–50 ms (°/s)"] = main["residual"]["early"]["mean"]
            out["Matched pre-event contrast (°/s)"] = main["residual"]["pre"]["mean"]
        if "timing" in report:
            data = report["timing"]["latency"]["all_events"]
            for rule in ("2sd", "shared"):
                out[f"Exploratory {rule} stance minus swing latency (ms)"] = data[rule]["difference"]["mean"]
    return out


def evidence(root, selected):
    """A descriptive, aligned view of reports, including embodied run metadata."""
    data, hashes = load_many(root, selected.reports)
    if len(set(selected.reports)) != len(selected.reports):
        raise ValueError("Select each report once.")

    def describe(key, report):
        fields = ("circuit", "dynamics", "species", "parameters", "drive", "events", "interventions",
                  "seed", "ms", "average_ms", "initial_config", "probe", "uncertainty", "families", "modes")
        settings = {k: report[k] for k in fields if k in report}
        outcomes = {}
        if report.get("command") == "nulls":  # its brain and its open-loop score, under the names other reports use
            settings.update({k: report["parameters"][k] for k in ("circuit", "dynamics") if k in report["parameters"]})
            for spec in report.get("scores", []):
                if isinstance(spec, dict) and (score := spec.get("open_loop")):
                    settings.update({k: score[k] for k in ("drive", "ms", "average_ms") if k in score})
                    settings["interventions"] = [{**m, "cell_type": m["name"]} for m in score.get("manipulations", [])]
            name, found = headline.placings(report)
            for family, s in found:
                outcomes[f"{headline.score_subject(name)}, percentile among {family} shuffles"] = s["percentile"]
                outcomes[f"{headline.score_subject(name)}, p against {family} shuffles"] = s["p_two_sided"]
        if isinstance(settings.get("interventions"), list):
            settings["interventions"] = [{"cell_type": m["cell_type"], "side": m.get("side", "both"), "mode": m["mode"],
                                          "value": None if m["mode"] == "silence" else m.get("value")}
                                         for m in settings["interventions"]]
        if (wiring := report.get("wiring")) and report.get("command") in ("motor-study", "cord-transfer", "single-transfer"):
            settings["wiring"] = {k: wiring[k] for k in ("draws_per_family", "seed", "families", "own",
                                                         "targets", "excluded", "graph_sha256", "exploratory")}
            if report["command"] != "motor-study":
                outcomes.update(wiring_outcomes(wiring))
        if key.startswith("run:"):
            outcomes = report.get("metrics", {})
        if report.get("command") == "motor-study":
            settings.update(cohort=report["cohort"], protocol=report["protocol_sha256"])
            settings.update({k: report[k] for k in ("primary", "primary_distribution", "center", "subjects", "unit", "counts_by_group",
                                                                "supported", "lower_all", "scale_passed",
                                                                "spread_lower", "spread_lower_long", "forward_lower") if k in report})
            outcomes.update(motor_outcomes(report))
        if report.get("command") == "single-transfer":
            settings.update(cohort=report["cohort"], protocol=report["protocol_sha256"], clock=report["clock_sha256"])
            for label, summary in report["averages"].items():
                outcomes[f"{label} RMSE (°/s)"] = summary["rmse"]
                outcomes[f"{label} MAE (°/s)"] = summary["mae"]
        if report.get("command") == "cord-transfer":
            settings["protocol"] = report["protocol_sha256"]
            cohort = "Paired" if "recordings" in report else "Frozen"
            for label, summary in report["averages"].items():
                outcomes[f"{cohort} {label} RMSE (°/s)"] = summary["rmse"]
        if report.get("command") == "joint-calibration":
            best = report["best"]
            settings["development"] = report["source"]
            settings["input Hz"] = best["input_hz"]
            settings["weight mV"] = best["synapse_mv"]
            settings["DNa01 extra input Hz"] = best["dna01_drive_hz"]
            outcomes["Joint log rate loss"] = best["loss"]
        if report.get("command") == "vnc-paths":
            base = report["thresholds"][0]
            settings["minimum contacts"] = base["minimum"]
            outcomes["VNC relays"] = base["relays"]
            outcomes["Leg motor cells"] = base["motors"]
        if report.get("command") in ("paired-steering", "validate-steering") and "linear_filters" in report:
            outcomes.update(wiring_outcomes({"baselines": report["linear_filters"]}))
        if report.get("command") == "validate-steering":
            for cohort, group in report["groups"].items():
                for label, summary in group["averages"].items():
                    outcomes[f"{cohort} {label} RMSE (°/s)"] = summary["rmse"]
                    if "mae" in summary:
                        outcomes[f"{cohort} {label} MAE (°/s)"] = summary["mae"]
        if report.get("command") == "calibrate-steering":
            best = report["best"]
            settings["development"] = report["recording"]["source"]
            settings["input Hz"] = best["input_rate_hz"]
            settings["weight mV"] = best["synapse_weight_mv"]
            outcomes["DNa02 replay mean Hz"] = best["rates_hz"]["DNa02"]["mean"]
            outcomes["DNa02 replay p99 Hz"] = best["rates_hz"]["DNa02"]["p99"]
        if report.get("command") == "paired-steering":
            settings["cohort"] = report["cohort"]
            settings["sources"] = [r["source"] for r in report["recordings"]]
            for row in report.get("nested", []):
                outcomes[f"{report['cohort']} {row['predictor']} RMSE (°/s)"] = row["mean_rmse_deg_s"]
            for row in report["averages"]:
                if row["a2_prominence"] == 15 and row["a1_prominence"] in (None, 5.75):
                    outcomes[f"{report['cohort']} {row['predictor']} RMSE (°/s)"] = row["mean_rmse_deg_s"]
        if report.get("command") == "compare":
            if test := report.get("turning_test"):
                settings["lag calibration"] = test["development"]["source"]
                settings["lag (s)"] = test["calibrated_lag_s"]
                settings["simulated run"] = test["model"]["source"]
                settings["test recordings"] = [item["source"] for item in test["tests"]]
                for name, score in test["across_test_recordings"].items():
                    outcomes[f"{name} mean RMSE (°/s)"] = score["mean_rmse_deg_s"]
            for i, row in enumerate(report.get("transfer", [])):
                for k in ("rmse_deg_s", "bias_deg_s", "zero_turn_rmse_deg_s", "r2"):
                    outcomes[f"transfer {i+1} {k}"] = row.get(k)
        if report.get("command") in ("open-loop", "open-loop-trace"):
            for row in report.get("rows", [])[:50]:
                outcomes[f"{row['cell_type']} final mean change ({report.get('units', 'model units')})"] = row["change"]
        return dict(id=key, kind=report.get("command","run"), settings=settings, outcomes=outcomes,
                    labels=report.get("labels"), sha256=hashes[key], result=headline.result_line(report))
    try:
        items = [describe(k, v) for k,v in data.items()]
        def aligned(group):
            columns = [r[group] for r in items]
            keys = sorted(set().union(*columns))
            return {k: [c.get(k) for c in columns] for k in keys}
        fields = aligned("settings")
        changed = {k:v for k,v in fields.items() if any(x != v[0] for x in v[1:])}
        return {"ids": list(data), "kinds": [i["kind"] for i in items],
                "results": [i["result"] for i in items], "changed": changed,
                "outcomes": aligned("outcomes"), "labels": [i["labels"] for i in items], "sha256": hashes,
                "note": "Descriptive only. Check units, model, window and protocol. Open-loop reports show "
                        "up to 50 final-window changes each. Missing entries are not zeros."}
    except (KeyError, TypeError, AttributeError, ValueError):
        raise ValueError("One of the reports has incomplete settings or results.") from None
