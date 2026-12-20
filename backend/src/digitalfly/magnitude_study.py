"""Check whether monotone changes in size alone could repair six earlier leg forecasts."""
from collections import defaultdict

import numpy as np

from digitalfly import consistency, foothold, foothold_study, native_response, rank_limits
from digitalfly import social_data, social_pose, social_study, steering, synchronized

SIGNED = "By direction"
STATE = "By direction and movement"
NATIVE = "Native sessions"
TITLES = ("Chen", "Aymanns 002", NATIVE, "test1", "test2", "testtrain")


def contact(folder, repeat):
    series, meta = foothold_study.freeze(folder, repeat)
    signals = foothold_study.targets(folder, series, meta, repeat)
    by_fly = defaultdict(list)
    for key, yaw in signals.items():
        info = meta["trials"][key]
        i, y, _, _ = foothold_study.windows(yaw, info["hz"])
        step = info["hz"]//10
        z = series[key]["Instant support rotation"][i[:, None]-np.arange(step)].mean(1)
        by_fly[info["fly"]].append((series[key][foothold.DYNAMIC][i], series[key][foothold.STATIC][i], y, z))
    for name, blocks in by_fly.items():
        yield name, *(np.concatenate(part) for part in zip(*blocks))


def datasets(folder):
    for repeat, name in enumerate(TITLES[:2]):
        for row in contact(folder, bool(repeat)):
            yield name, *row
    for name, _, issued, target, _ in native_response.verified(folder):
        yield (NATIVE, name, issued[native_response.DYNAMIC], issued[native_response.STATIC],
               target["future"], issued["history"][:, 0])
    for name, meta, issued, targets in social_data.verified(folder):
        z = social_study.history(issued)[:, 0]
        yield meta["split"], name, issued[social_pose.DYNAMIC], issued[social_pose.STATIC], targets[0], z
    for name, meta, issued, y in consistency.verified(folder):
        z = social_study.history(dict(issued, history=issued["long"]))[:, 0]
        yield meta["split"], name, issued[consistency.DYNAMIC], issued[consistency.STATIC], y, z


def summarize(rows):
    """The original scoring units are retained even if some have far more windows."""
    if not rows:
        raise ValueError("Need complete records to compare size constraints.")
    stats = rank_limits.bounds(rows)
    for key in ("rmse", "mae"):
        ref = float(np.mean([r["static_"+key] for r in rows]))
        stats["static_"+key] = ref
        stats["rules_out_static_"+key] = stats[key+"_floor"] > ref+1.e-8
    return stats


def shared_native(items):
    """Pooling equal-size sessions preserves mean absolute loss. RMSE is never pooled."""
    if len({len(y) for x, y in items.values()}) != 1:
        raise ValueError("Native MAE pooling requires equal session lengths.")
    results = {}
    for label, group in [("Fly across trials", lambda name: name.split("-")[0]),
                         ("Common across flies", lambda name: "common")]:
        units = defaultdict(list)
        for key, values in items.items():
            units[group(key)].append(values)
        records = []
        for pairs in units.values():
            x, y = (np.concatenate(part) for part in zip(*pairs))
            records.append(rank_limits.measure(x, y))
        stats = rank_limits.bounds(records)
        results[label] = {k: stats[k] for k in ("mae_floor", "necessary_mae_ratio", "zero_mae",
                                                "rules_out_mae", "deficit", "third_deficit")}
    return results


def score(stream):
    rows, records, native = [], defaultdict(dict), {}
    for title, name, x, reference, y, support in stream:
        if name in records[title] or title not in TITLES or y.shape != support.shape or y.shape != reference.shape:
            raise ValueError("Invalid, repeated or misaligned magnitude comparison.")
        if not np.isfinite(support).all() or not np.isfinite(reference).all():
            raise ValueError("Incomplete support or reference forecast.")
        records[title][name] = dict(windows=len(y), dynamic=synchronized.fingerprint(x),
                                    static=synchronized.fingerprint(reference), target=synchronized.fingerprint(y),
                                    support=synchronized.fingerprint(support))
        if title == NATIVE:
            native[name] = x, y
        for method, state in [(SIGNED, None), (STATE, abs(support) < 10.)]:
            stats = rank_limits.measure(x, y, state)
            rows.append(dict(group=title, source=name, method=method, **stats,
                             static_rmse=float(np.sqrt(np.mean((reference-y)**2))),
                             static_mae=float(np.mean(abs(reference-y)))))
    groups, averages = {}, {}
    sizes = [len(foothold_study.LINES), 5, 15, 21, 27, 33]
    for i, (group, count) in enumerate(zip(TITLES, sizes)):
        if len(records[group]) != count:
            raise ValueError(f"Incomplete magnitude study group {group}.")
        unit = "fly" if i < 2 else "session" if i == 2 else "video"
        windows = sum(s["windows"] for s in records[group].values())
        stats = {m: summarize([r for r in rows if r["group"] == group and r["method"] == m])
                 for m in (SIGNED, STATE)}
        groups[group] = dict(unit=unit, units=count, windows=windows, methods=stats)
        a = stats[SIGNED]
        averages[group] = {k: a[k] for k in ("rmse", "mae", "rmse_floor", "mae_floor", "necessary_mae_ratio")}
    return dict(cohort="magnitude-test", primary=SIGNED, unit="cohort", records=records,
                groups=groups, averages=averages, rows=rows, shared_native=shared_native(native))


def replay(folder):
    originals = (foothold_study.lock_path(False), foothold_study.lock_path(True), native_response.LOCK,
                 social_data.LOCK, consistency.LOCK)
    return dict(**score(datasets(folder)), original_locks={f.name: steering.digest(f) for f in originals},
                protocol_sha256=steering.digest(foothold_study.PLAN.with_name("MAGNITUDE-METHOD.md")),
                graph_sha256=foothold.cord.SHA,
                source="Prior 150 ms replays of Chen (10.7910/DVN/MR7CH8), Aymanns (10.7910/DVN/QQMNQK), "
                       "both CC0, and Branson lab FlyMABe (10.57967/hf/9656), CC BY 4.0.",
                assumptions="Retrospective lower bounds using observations for the audit only. "
                            "Direction preserved, zero stays zero. Size cannot reverse rank within a group. "
                            "The simultaneous mean size requirement is 80% of measurement. "
                            "A floor below a reference is inconclusive.")


def markdown(result):
    lines = ["# Can rescaling alone recover realistic turn magnitudes?", "", result["source"], "",
             result["assumptions"], "",
             "Each recording unit may have separate curves for left and right turns. The movement analysis also "
             "splits on absolute support rotation below 10°/s over the last 100 ms. Errors are in °/s. "
             "The last column is a strict upper bound on the mean size ratio required to beat zero MAE.", ""]
    for method in (SIGNED, STATE):
        lines.extend([f"## {method}", "",
                      "| Group | RMSE floor | Zero RMSE | MAE floor | Zero MAE | Static MAE | Size limit |",
                      "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"])
        for name, group in result["groups"].items():
            r = group["methods"][method]
            lines.append(f'| {name} | {r["rmse_floor"]:.4f} | {r["zero_rmse"]:.4f} | {r["mae_floor"]:.4f} | '
                         f'{r["zero_mae"]:.4f} | {r["static_mae"]:.4f} | {r["necessary_mae_ratio"]:.3%} |')
        lines.append("")
    lines += ["## Sharing a calibration over the 15 native sessions", "",
              "The sessions have equal length. These extra bounds apply only to MAE.", ""]
    for label, r in result["shared_native"].items():
        lines.append(f'- {label} gives a floor of {r["mae_floor"]:.5f}°/s against zero {r["zero_mae"]:.5f}°/s.')
    lines += ["", "See docs/MAGNITUDE.md for the proof and scope. No forecast is fitted by this calculation.", ""]
    return "\n".join(lines)
