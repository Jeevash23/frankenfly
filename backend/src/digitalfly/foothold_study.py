"""Two independent locks for camera-derived support and recovery models."""
import csv
import json
from pathlib import Path

import numpy as np

from digitalfly import forecast_controls as controls
from digitalfly import contact_checks, foothold, paired_motion, phase, population, steering, synchronized, turn_range
from digitalfly.foothold import DYNAMIC, STATIC, ZERO

PLAN = phase.PLAN.with_name("FOOTHOLD-PLAN.md")
LINES = ("R30A08", "R39G01", "R69H10", "R87H02", "SS25451", "SS25469", "SS27485", "SS29633",
         "SS30303", "SS31232", "SS31456", "SS32365", "SS36112", "SS36131", "SS38624", "SS38631",
         "SS40134", "SS40489", "SS41605", "SS41822", "SS42008", "SS43652", "SS45605", "SS51029",
         "SS51038", "SS52147")
PAST = "Decayed recent yaw (behavior reference)"
REFERENCES = (ZERO, STATIC)


def lock_path(repeat):
    return PLAN.with_name("SESSION-FORECASTS.json" if repeat else "FOOTHOLD-FORECASTS.json")


def read_chen(path, line, *, target=False):
    """Parse the relevant fields only. Require duplicate pose or target rows to be identical."""
    with path.open() as stream:
        header = next(csv.reader(stream))
    names = ["Date", "Fly", "Trial", "ROI", "Frame_times"]
    names += ["Yaw"] if target else [f"Angle {leg}_leg {a}" for leg in phase.LEGS for a in foothold.ANGLES]
    if any(header.count(name) != 1 for name in names):
        raise ValueError(f"Missing or ambiguous field in {line}.")
    data = np.loadtxt(path, delimiter=",", skiprows=1, usecols=[header.index(k) for k in names], ndmin=2)
    if (not len(data) or not np.isfinite(data).all() or not (data[:, :4] == np.floor(data[:, :4])).all()
            or len(np.unique(data[:, :2], axis=0)) != 1):
        raise ValueError(f"Unexpected identity or nonfinite values in {line}.")
    trials = {}
    for number in np.unique(data[:, 2]):
        rows = data[data[:, 2] == number]
        rois = np.unique(rows[:, 3])
        part = rows[rows[:, 3] == rois[0], 4:]
        if any(not np.array_equal(part, rows[rows[:, 3] == roi, 4:]) for roi in rois[1:]):
            raise ValueError(f"Copies disagree for {line}, trial {number}.")
        if len(part) < 90:
            raise ValueError("A full trial is required.")
        intervals = np.diff(part[:, 0])
        hz = next((h for h in (20, 30) if np.max(abs(intervals-1/h)) <= .003), None)
        if hz is None:
            raise ValueError(f"Camera gap or rate mismatch in {line}, trial {number}.")
        key = phase.trial_name((line, *map(int, rows[0, :3])))
        trials[key] = hz, (360*part[:, 1] if target else part[:, 1:].reshape(-1, 6, 7))
    return trials


def repeat_path(folder, fly, suffix):
    entries = json.loads(synchronized.MANIFEST.read_text())
    hits = [r for r in entries if r["name"].startswith(f"aymanns002-{fly}-") and r["name"].endswith(suffix)]
    if len(hits) != 1:
        raise ValueError(f"Missing manifest entry for {fly} session 002, {suffix}.")
    entry = hits[0]
    path = Path(folder)/entry["name"]
    if (not path.is_file() or path.stat().st_size != entry["bytes"]
            or steering.digest(path) != entry["sha256"]):
        raise ValueError(f"Missing or mismatched {path.name}. Use scripts/fetch_recording.py.")
    return path


def input_trials(folder, repeat):
    if repeat:
        for fly in population.FLIES:
            config = repeat_path(folder, fly, "config.txt").read_text()
            if not any(line.replace(" ", "") == "c2a_r:{0,0,0}" for line in config.splitlines()):
                raise ValueError("Unexpected FicTrac camera orientation.")
            claw, knee = population.pose(repeat_path(folder, fly, "post_processed.pkl"))
            yield fly+"-002", fly, 100, claw, knee
        return
    seen = {tuple(key.split("-")[1:3]) for p in ("PHASE", "AGREEMENT", "MUSCLE")
            for key in json.loads(PLAN.with_name(p+"-FORECASTS.json").read_text())["hashes"]}
    for line in LINES:
        pieces = read_chen(phase.path_for(folder, line), line)
        identity = tuple(next(iter(pieces)).split("-")[1:3])
        if identity in seen:
            raise ValueError(f"Animal already represented in another file for {line}.")
        seen.add(identity)
        for key, (hz, angles) in pieces.items():
            yield key, line, hz, foothold.feet(angles, legacy=True), angles[:, :, 5]


def freeze(folder, repeat=False):
    bank, series, info = {}, {}, {}
    for key, fly, hz, claw, knee in input_trials(folder, repeat):
        if hz not in bank:
            bank[hz] = foothold.kernels(hz)
        pred, jumps = foothold.forecast(claw, knee, hz, bank[hz])
        if key in series or any(x.shape != (len(knee),) or not np.isfinite(x).all() for x in pred.values()):
            raise ValueError("Duplicate trial or incomplete forecasts.")
        series[key] = pred
        info[key] = dict(fly=fly, hz=hz, frames=len(knee), jumps=jumps.sum(0).tolist())
    meta = dict(plan=steering.digest(PLAN), graph=foothold.cord.SHA, trials=info, hashes=phase.hashes(series))
    return series, meta


def targets(folder, series, meta, repeat=False):
    lock = json.loads(lock_path(repeat).read_text())
    if (meta != lock or meta["plan"] != steering.digest(PLAN) or meta["graph"] != foothold.cord.SHA
            or meta["hashes"] != phase.hashes(series)):
        raise ValueError("Protocol or forecasts changed. Refusing to read steering.")
    yaw = {}
    if repeat:
        for fly in population.FLIES:
            dat = np.loadtxt(repeat_path(folder, fly, ".dat"), delimiter=",", usecols=(0, 6))
            population.target(dat)  # Check the clock and orientation convention used in trial 001.
            yaw[fly+"-002"] = -np.degrees(dat[:, 1])*100
    else:
        for line in LINES:
            for key, (hz, y) in read_chen(phase.path_for(folder, line), line, target=True).items():
                if meta["trials"].get(key, {}).get("hz") != hz:
                    raise ValueError("Target clock changed.")
                yaw[key] = y
    if series.keys() != yaw.keys():
        raise ValueError("Mismatched trial lists.")
    if (panel := controls.current()) and panel.cohort != "taper-test":
        label = "Chen" if not repeat else ("Aymanns 002" if panel.cohort == "magnitude-test" else "Aymanns")
        controls.contacts(yaw, series, meta["trials"], label)
    return yaw


def windows(yaw, hz, shift=0):
    """Chen samples begin at frame j. FicTrac increments end on j. Return indices plus two means."""
    if (hz not in (20, 30, 100) or yaw.ndim != 1 or len(yaw) < 3*hz or not np.isfinite(yaw).all()
            or shift not in (-1, 0, 1, hz//10)):
        raise ValueError("Use a complete trace and a planned clock shift.")
    w = hz//10
    first = int(hz == 100)
    i = np.arange(2*hz, len(yaw)-first-2*w+1-max(shift, 0))
    if not len(i):
        raise ValueError("No complete forecast windows.")
    # A positive shift predicts a later window from the same available inputs.
    past = yaw[i[:, None]+first+np.arange(-w, 0)]
    future = yaw[i[:, None]+first+shift+np.arange(w, 2*w)]
    return i, future.mean(1), past.mean(1), abs(past).max(1) < 10.


def collect(yaw, series, info, shift=0):
    by_fly = {}
    for key, y in yaw.items():
        detail = info[key]
        hz = detail["hz"]
        if len(y) != detail["frames"] or any(x.shape != y.shape for x in series[key].values()):
            raise ValueError("A forecast and outcome have unequal length.")
        i, target, recent, quiet = windows(y, hz, hz//10 if shift == "guard" else shift)
        pred = {label: x[i] for label, x in series[key].items() if not shift or label in (*REFERENCES, DYNAMIC)}
        pred[PAST] = foothold.DECAY*recent
        # Foot increments end on the current frame in both cohorts.
        reconstructed = None if shift else series[key]["Instant support rotation"][
            i[:, None]-np.arange(hz//10)].mean(1)
        by_fly.setdefault(detail["fly"], []).append((target, recent, quiet, pred, reconstructed))
    rows, current = [], []
    for fly, parts in by_fly.items():
        target, recent, quiet = (np.concatenate([p[n] for p in parts]) for n in range(3))
        forecasts = {label: np.concatenate([p[3][label] for p in parts]) for label in parts[0][3]}
        rows.extend(paired_motion.measures(fly, target, forecasts, quiet))
        if not shift:
            x = np.concatenate([p[4] for p in parts])
            current.extend(paired_motion.measures(fly, recent, {"Recent support": x}, quiet))
    return rows, current


def score(yaw, series, meta, repeat=False):
    if series.keys() != yaw.keys() or series.keys() != meta["trials"].keys():
        raise ValueError("Trial list changed during scoring.")
    rows, current = collect(yaw, series, meta["trials"])
    sources = list(dict.fromkeys(r["source"] for r in rows))
    averages = paired_motion.summaries(rows, DYNAMIC)
    check = paired_motion.summaries(current, "Recent support")["Recent support"]
    return dict(cohort="contact-session" if repeat else "contact-test",
                primary=DYNAMIC, **paired_motion.comparisons(rows, DYNAMIC, REFERENCES),
                rows=rows, averages=averages, current=check, current_rows=current,
                omit={fly: paired_motion.changes([r for r in rows if r["source"] != fly], DYNAMIC, REFERENCES)
                      for fly in sources},
                sensitivity={str(s): paired_motion.changes(collect(yaw, series, meta["trials"], s)[0],
                                                          DYNAMIC, REFERENCES) for s in (-1, 1, "guard")},
                protocol_sha256=meta["plan"], graph_sha256=meta["graph"], trials=len(series),
                subjects=len(sources), trial_info=meta["trials"], lock_sha256=steering.digest(lock_path(repeat)),
                target_sha256={k: synchronized.fingerprint(v) for k, v in yaw.items()},
                source=("Aymanns et al. 2022, doi:10.7910/DVN/QQMNQK. Same flies, new session 002." if repeat else
                        "Chen et al. 2023, doi:10.7910/DVN/MR7CH8. Previously unused flies in the same study.")
                       + " CC0. BANC v888 CC BY 4.0.",
                assumptions="Equal weight per fly. Preprocessed legs drive simulated descending routes. "
                            "No measured neural input. Foot contact is inferred. The circular shift is noncausal. "
                            "Recent yaw is a separate behavior-only benchmark.")


def replay(folder, repeat=False):
    series, meta = freeze(folder, repeat)
    yaw = targets(folder, series, meta, repeat)
    result = score(yaw, series, meta, repeat)
    result["retrospective"] = contact_checks.diagnostics(yaw, series, meta["trials"], windows)
    result["ranges"] = turn_range.evaluate(yaw, series, meta["trials"], windows)
    return result


def markdown(result):
    header = paired_motion.markdown(result, "Contact and recovery at 150 ms")
    current = result["current"]
    checks = contact_checks.markdown(result["retrospective"]) if "retrospective" in result else ""
    if "ranges" in result:
        checks += turn_range.markdown(result["ranges"])
    return (header + "\n## Separate check of recent motion\n\n"
            f'In the preceding 100 ms the mean absolute estimate was {current["magnitude"]:.3f}°/s '
            f'against {current["measured"]:.3f}°/s measured. This is a reconstruction.\n' + checks)
