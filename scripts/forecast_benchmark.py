"""Replay or summarize the fixed 22-cohort exploratory BANC benchmark. No data downloads."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"backend/src"))
from digitalfly import nulls  # noqa: E402

# One previously audited row per cohort. Social's two splits are distinct tests.
PRIMARY = {
    "phase-test": "Phase VNC", "phase-agreement": "Phase VNC", "muscle-test": "Muscle VNC",
    "contact-test": "Chen", "contact-session": "Aymanns", "native-test": "Aymanns",
    "overground-test": "Running", "travel-test": "Pairs", "consistency-test": "testtrain",
    "scene-test": "usertrain", "social-test": ("test1", "test2"), "serotonin-test": "Howard",
    "cord-transfer": "Recurrent VNC", "single-transfer": "Thresholded VNC",
    "a1": "Input threshold 150 ms", "cord-paired": "Recurrent VNC", "phase-identified": "Recurrent VNC",
    "synchronized": "VNC + motion", "frame-development": "Frame VNC + motion",
    "frame-test": "Frame VNC + motion", "joint-test": "Dynamic VNC + joints",
}


def command(name):
    if name == "cord-paired":
        return ["cord-transfer", "--paired"]
    if name in ("single-transfer", "cord-transfer"):
        return [name]
    return ["motor-study", "--cohort", name]


def holm(probabilities):
    """Step-down adjustment including all prelisted comparisons, regardless of overlap."""
    adjusted, bound = {}, 0.
    for i, name in enumerate(sorted(probabilities, key=probabilities.get)):
        bound = max(bound, min(1., (len(probabilities)-i)*probabilities[name]))
        adjusted[name] = bound
    return adjusted


def verify(group, wiring):
    errors = [[group[key][metric] for metric in ("rmse", "mae")] for key in ("measured", "own")]
    comparison = nulls.forecast_comparison(errors+group["draws"], wiring["draws_per_family"],
                                           excluded=wiring["excluded"])
    for key in ("p_joint", "p_worst", "beats_own"):
        if comparison[key] != group[key]:
            raise ValueError(f"Rank mismatch for {key}.")
    for family in nulls.FORECAST_FAMILIES:
        if group["families"][family]["p_joint"] != comparison["families"][family]["p_joint"]:
            raise ValueError(f"Rank mismatch for {family}.")
    return {key: group[key] for key in ("measured", "own", "zero", "units", "windows",
                                         "beats_own", "p_joint", "p_worst")}


def aggregate(folder):
    rows, identity, hashes, networks = {}, None, {}, {}
    for name, groups in PRIMARY.items():
        path = folder/(name+".json")
        raw = path.read_bytes()
        report = json.loads(raw)
        w = report["wiring"]
        if (report["command"] != command(name)[0] or w["cohort"] != name
                or w["families"] != list(nulls.FORECAST_FAMILIES)
                or w["max_reconstruction_error"] > 1.e-8 or not w["exploratory"]):
            raise ValueError(f"Unexpected wiring result for {name}.")
        spec = {k: w[k] for k in ("seed", "draws_per_family", "graph_sha256", "version", "terms")}
        if identity is not None and spec != identity:
            raise ValueError("Mixed model, draw count, seed or algorithm version.")
        identity = spec
        if (len(w["wiring_sha256"]) != 2+4*w["draws_per_family"] or
                networks.setdefault(w["own"], w["wiring_sha256"]) != w["wiring_sha256"]):
            raise ValueError(f"Inconsistent draw identities in {name}.")
        hashes[name] = hashlib.sha256(raw).hexdigest()
        for label in (groups,) if isinstance(groups, str) else groups:
            key = name if isinstance(groups, str) else name+"/"+label
            rows[key] = verify(w["groups"][label], w)
    for field in ("p_joint", "p_worst"):
        for name, probability in holm({k: v[field] for k, v in rows.items()}).items():
            rows[name][field+"_holm"] = probability
    return dict(**identity, exploratory=True, reports_sha256=hashes, cohorts=rows,
                passed=sum(r["beats_own"] and r["p_joint_holm"] <= .05 for r in rows.values()))


def markdown(result):
    lines = ["# Fixed offline wiring benchmark", "", "Exploratory replays of previously seen recordings.",
             f"Seed {result['seed']}, {result['draws_per_family']} attempted draws per family. "
             f"{result['passed']} of {len(result['cohorts'])} comparisons beat the own pathway on both errors "
             "and passed the four shuffle families after Holm adjustment.", "",
             "| Cohort | Units | Windows | RMSE | MAE | Both below own | Joint p | Holm | Worst-case Holm |",
             "| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: |"]
    for name, row in result["cohorts"].items():
        real = row["measured"]
        own = "yes" if row["beats_own"] else "no"
        lines.append(f"| {name} | {row['units']} | {row['windows']} | {real['rmse']:.4f} | {real['mae']:.4f} | "
                     f"{own} | {row['p_joint']:.5g} | {row['p_joint_holm']:.5g} | {row['p_worst_holm']:.5g} |")
    lines.extend(["", "Errors in °/s. The same flies and windows recur across some comparisons. "
                  "Worst-case ranks count every unsupported draw against the measured graph. "
                  "Individual study reports include all four controls, own, zero and full draw errors.", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Folder for the named cohort reports")
    parser.add_argument("--replay", action="store_true", help="Run every scorer in a fresh output directory")
    parser.add_argument("--wiring-draws", type=int, default=499, help="Per family for --replay (default 499)")
    parser.add_argument("--wiring-seed", type=int, default=nulls.FORECAST_SEED)
    args = parser.parse_args()
    folder = args.directory.resolve()
    if args.replay:
        folder.mkdir(exist_ok=True, parents=True)
        if any((folder/(k+s)).exists() for k in PRIMARY for s in (".md", ".json", ".csv", ".log")):
            parser.error("Choose a fresh directory so existing replays are preserved.")
        for name in PRIMARY:
            print("Scoring", name, flush=True)
            with (folder/(name+".log")).open("x") as log:
                subprocess.run([sys.executable, str(ROOT/"scripts/toolkit.py"), *command(name),
                                "--wiring-draws", str(args.wiring_draws), "--wiring-seed", str(args.wiring_seed),
                                "--out", str(folder/name)], check=True, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                               env={**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"})
    result = aggregate(folder)
    content = markdown(result)
    (folder/"benchmark.json").write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    (folder/"benchmark.md").write_text(content)
    print(content)


if __name__ == "__main__":
    main()
