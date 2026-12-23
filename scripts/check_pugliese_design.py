"""Check the sampling units and stimuli without decoding any kinematics or movement labels."""
from collections import Counter
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT/"data/recordings/pugliese-downloads.json"
DESIGN = ("fullfile", "fly", "flyid", "Fly Line", "Head", "Ball", "Sex", "mW", "stimlen", "condnum")


def count_design(reader, batch_size=65536, frames=4500):
    """A fly may have several blocks, each with several distinct movies."""
    import pyarrow as pa

    trials, blocks = {}, {}
    for batch in reader.iter_batches(columns=[*DESIGN, "fnum"], batch_size=batch_size, use_threads=False):
        table = pa.Table.from_batches([batch])
        if any(c.null_count for c in table.columns):
            raise ValueError("Missing trial or stimulus metadata.")
        grouped = table.group_by(list(DESIGN), use_threads=False)
        for row in grouped.aggregate([("fnum", k) for k in ("min", "max", "count", "count_distinct")]).to_pylist():
            key = row["fullfile"]
            identity = {k: row[k] for k in DESIGN}
            item = trials.setdefault(key, dict(meta=identity, frames=0))
            if item["meta"] != identity or blocks.setdefault(row["flyid"], row["fly"]) != row["fly"]:
                raise ValueError("Trial or block has conflicting metadata.")
            if (row["fnum_min"] != item["frames"] or row["fnum_count"] != row["fnum_count_distinct"]
                    or row["fnum_max"]+1 != item["frames"]+row["fnum_count"]):
                raise ValueError("Missing, repeated or disjoint frame numbers.")
            item["frames"] += row["fnum_count"]
    if not trials or any(t["frames"] != frames for t in trials.values()):
        raise ValueError("Missing or incomplete recording.")
    rows = [v["meta"] for v in trials.values()]
    labels = {k: sorted({r[k] for r in rows}) for k in ("Fly Line", "Head", "Ball", "Sex", "stimlen")}
    if labels["stimlen"] != [0., 5.]:
        raise ValueError("Unexpected stimulus durations.")
    groups = {}
    for power in sorted({r["mW"] for r in rows}, key=float):
        group = [r for r in rows if r["mW"] == power]
        groups[power] = dict(flies=len({r["fly"] for r in group}), blocks=len({r["flyid"] for r in group}),
                             stimulated=sum(r["stimlen"] == 5. for r in group),
                             control=sum(r["stimlen"] == 0. for r in group))
    return dict(flies=len(set(blocks.values())), blocks=len(blocks), trials=len(rows),
                frames=frames*len(rows), frames_per_trial=frames, labels=labels, by_power=groups,
                trials_per_fly=dict(sorted(Counter(r["fly"] for r in rows).items())),
                trials_per_block=dict(sorted(Counter(r["flyid"] for r in rows).items())),
                stimulated=sum(g["stimulated"] for g in groups.values()),
                control=sum(g["control"] for g in groups.values()), columns=[*DESIGN, "fnum"])


def main():
    import pyarrow.parquet as pq

    meta, = json.loads(MANIFEST.read_text())
    path = ROOT/".cache/recordings"/meta["name"]
    with path.open("rb") as f:
        if path.stat().st_size != meta["bytes"] or hashlib.file_digest(f, "sha256").hexdigest() != meta["sha256"]:
            raise ValueError("Unexpected Pugliese archive member.")
    result = count_design(pq.ParquetFile(path))
    if result["labels"]["Fly Line"] != ["BDN2-gal4xUAS-CsChrimson"]:
        raise ValueError("Cannot identify this line as the authors' DNg100 cohort.")
    result.update(pathways=["DNg100"], member_sha256=meta["sha256"], dataset=meta["dataset_doi"],
                  eligible=False, reason="One stimulated pathway. No lock and no outcome score.")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
