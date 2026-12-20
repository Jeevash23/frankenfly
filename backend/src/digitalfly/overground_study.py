"""Score the prospectively frozen short-bout transfer comparison, one vote per fly."""
from pathlib import Path

import numpy as np

from digitalfly import contact_checks, overground as run, paired_motion, phase, steering
from digitalfly.foothold import DECAY, DYNAMIC, STATIC, ZERO

PAST = "Decayed recent yaw (behavior reference)"
REFS = (ZERO, STATIC)
CHECKS = ("wing", "smoothed", "early", "late", "clean", "long", "dense")


def select(x, y, check):
    clock = x[run.CLOCK]
    if check not in (*CHECKS, "primary"):
        raise ValueError("Use a declared endpoint.")
    outcome = check if check in ("wing", "smoothed", "early", "late") else "primary"
    if (clock.ndim != 2 or clock.shape[1] != 4 or not np.array_equal(y["complete"], clock[:, 3] >= 240)
            or any(a.shape != (len(clock),) or not np.isfinite(a).all() for a in y.values())):
        raise ValueError("Incomplete or misaligned heading measurements.")
    keep = np.ones(len(clock), dtype=bool)
    if check == "late":
        keep = y["complete"]
    elif check == "clean":
        keep = clock[:, 2] == 1
    elif check == "long":
        keep = clock[:, 1] >= 167
    elif check == "dense" and len(clock) < 100:
        keep[:] = False
    return keep, y[outcome][keep]


def sensitivity(series, targets, check):
    units = []
    for k, x in series.items():
        keep, y = select(x, targets[k], check)
        if not keep.any():
            continue
        methods = {name: contact_checks.errors(x[name][keep], y)
                   for name in (*REFS, DYNAMIC, run.HOLD, run.FLAT, "Flat static")}
        units.append(dict(fly=k, windows=len(y), methods=methods))
    if not units:
        return dict(flies=0, windows=0, averages={})
    return dict(flies=len(units), windows=sum(v["windows"] for v in units),
                averages={label: contact_checks.means([u["methods"][label] for u in units])
                          for label in units[0]["methods"]}, units=units)


def score(series, targets, meta):
    if series.keys() != targets.keys() or series.keys() != meta["counts"].keys():
        raise ValueError("Mismatched running identities.")
    rows, current, pairs = [], [], []
    for key, x in series.items():
        y = targets[key]
        _, truth = select(x, y, "primary")
        estimates = {name: v for name, v in x.items() if name not in (run.CURRENT, run.CLOCK)}
        estimates[PAST] = DECAY*y["current"]
        rows.extend(paired_motion.measures(key, truth, estimates, y["quiet"]))
        current.extend(paired_motion.measures(key, y["current"], {run.CURRENT: x[run.CURRENT]}, y["quiet"]))
        pairs.append((x[DYNAMIC], truth))
    averages = paired_motion.summaries(rows, DYNAMIC)
    return dict(cohort="overground-test", primary=DYNAMIC, **paired_motion.comparisons(rows, DYNAMIC, REFS),
                averages=averages, rows=rows, current_rows=current,
                current=paired_motion.summaries(current, run.CURRENT)[run.CURRENT],
                secondary=paired_motion.comparisons(rows, run.HOLD, REFS),
                sensitivity={name: sensitivity(series, targets, name) for name in CHECKS},
                omit={fly: paired_motion.changes([r for r in rows if r["source"] != fly], DYNAMIC, REFS)
                      for fly in series}, gain=contact_checks.scale_test(pairs),
                subjects=len(series), trials=sum(meta["counts"].values()), windows=sum(meta["windows"].values()),
                trial_counts=meta["counts"], protocol_sha256=meta["plan"], graph_sha256=meta["graph"],
                input_sha256=meta["input"], target_sha256=phase.hashes(targets),
                lock_sha256=steering.digest(run.LOCK),
                source="Ispizua et al. (2026), doi:10.64898/2026.05.03.722293, preprint. "
                       "Local running archive, no data redistributed. BANC v888, CC BY 4.0.",
                assumptions="Independent free-running dataset. Equal weight per fly, 100 ms warm-up. "
                            "The legs and subsequent heading use distinct frames of the same camera tracks. "
                            "No measured neural inputs. The rotated control is noncausal. Prior yaw is privileged.")


def replay(folder):
    path = Path(folder)/run.FILE
    series, meta = run.freeze(path)
    return score(series, run.targets(path, series, meta), meta)


def markdown(result):
    header = paired_motion.markdown(result, "Transfer to freely running flies at 150 ms")
    parts = [header, "## Coverage and endpoint checks", "",
             f'{result["subjects"]} flies contributed {result["trials"]:,} of 2,213 bouts. '
             f'{result["windows"]:,} windows qualified. Short bouts lack a complete history or target. '
             "The one-in-three update is a secondary test. The main result keeps all 100 Hz updates.", "",
             "| Check | Flies | Windows | Dynamic RMSE / MAE | Static RMSE / MAE | Zero RMSE / MAE |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for name, data in result["sensitivity"].items():
        cells = [name, str(data["flies"]), f'{data["windows"]:,}']
        for k in (DYNAMIC, STATIC, ZERO):
            r = data["averages"].get(k)
            cells.append(f'{r["rmse"]:.3f} / {r["mae"]:.3f}' if r else "—")
        parts.append("| "+" | ".join(cells)+" |")
    parts += ["", "Wing uses the bilateral hinge axis. Smoothed uses eight-frame endpoint blocks. "
              "Early and late centers are 50 and 250 ms. Clean requires unchanged source spans. "
              "Long uses 200 ms of history. Dense requires 100 eligible windows per fly.", ""]
    return "\n".join(parts)
