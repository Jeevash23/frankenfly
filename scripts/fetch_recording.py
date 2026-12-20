"""Download a recorded-fly dataset listed in data/recordings/ into .cache/recordings/.

    backend/.venv/bin/python scripts/fetch_recording.py rayshubskiy2025-a2_d_13.mat

    backend/.venv/bin/python scripts/fetch_recording.py --cohort contact-test --offline

Each file is checked against its size, SHA-256 and MD5 where provided. Nothing is
downloaded when a verified copy is already cached. Network errors are retried with backoff; an
interrupted download stays in a .part file, and running the command again resumes it (HTTP Range,
where the server supports it). Raw data stays out of version control.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
from digitalfly.data.downloads import DownloadError, download  # noqa: E402

RECORDS = ROOT / "data/recordings/downloads.json"
HS_RECORDS = (RECORDS.with_name("hs-downloads.json"), RECORDS.with_name("hs-silencing-downloads.json"))
GAIT = RECORDS.with_name("gait-downloads.json")
COHORTS = ("contact-test", "contact-session", "stride-test", "correction-test", "gait-contact")
CACHE = ROOT / ".cache/recordings"


def verify(path, record):
    md5, sha256, size = hashlib.md5(), hashlib.sha256(), 0
    with Path(path).open("rb") as handle:
        while chunk := handle.read(1 << 20):
            md5.update(chunk)
            sha256.update(chunk)
            size += len(chunk)
    problems = []
    if size != record["bytes"]:
        problems.append(f"{size} bytes instead of {record['bytes']}")
    if "md5" in record and md5.hexdigest() != record["md5"]:
        problems.append("MD5 differs")
    if sha256.hexdigest() != record["sha256"]:
        problems.append("SHA-256 differs")
    return problems


def shown(path):
    return path.relative_to(ROOT) if path.is_relative_to(ROOT) else path


def members(cohort, records):
    if cohort == "gait-contact":
        return CACHE.with_name("gait"), json.loads(GAIT.read_text())
    if cohort == "contact-test":
        from digitalfly.foothold_study import LINES
        names = [f"chen2023-{line}.csv" for line in LINES]
    elif cohort == "contact-session":
        names = sorted(k for k in records if k.startswith("aymanns002-"))
        if len(names) != 15:
            raise ValueError("Expect poses, settings and rotation for five repeat sessions.")
    elif cohort in ("stride-test", "correction-test"):
        names = ["fujiwara2022-Data2.zip"]
        if cohort == "correction-test":
            names.append("fujiwara2022-Data1.zip")
    else:
        raise ValueError("Unknown recording cohort.")
    return CACHE, [records[name] for name in names]


def main(argv=None):
    records = {r["name"]: r for path in (RECORDS, *HS_RECORDS) for r in json.loads(path.read_text())}
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("name", nargs="?", choices=sorted(records), metavar="RECORDING")
    group.add_argument("--cohort", choices=COHORTS, help="Fetch the input files for one motor-study cohort")
    parser.add_argument("--offline", action="store_true", help="Only verify existing copies")
    parser.add_argument("--list", action="store_true", help="Print names and sizes without downloading")
    args = parser.parse_args(argv)
    if args.cohort:
        folder, selected = members(args.cohort, records)
    elif args.name:
        folder, selected = CACHE, [records[args.name]]
    elif args.list:
        folder, selected = CACHE, list(records.values())
    else:
        parser.error("Supply a recording name, --cohort or --list.")
    if args.cohort or args.list:
        size = sum(r["bytes"] for r in selected)
        unit = "file" if len(selected) == 1 else "files"
        print(f"{len(selected)} {unit} ({size:,} bytes) in {shown(folder)}")
    for item in selected:
        if args.list:
            print(f'{item["name"]}  {item["bytes"]:,} bytes')
        else:
            fetch(folder, item, args.offline)


def fetch(folder, record, offline):
    path = folder / record["name"]
    if path.is_file():
        problems = verify(path, record)
        if problems:
            sys.exit(f"{shown(path)} does not match the record ({'; '.join(problems)}). Delete it to download again.")
        print(f"{shown(path)} is present and verified ({record['bytes']:,} bytes).")
        return
    if offline:
        sys.exit(f"{shown(path)} is missing. Run without --offline to download {record['bytes'] / 1e6:.1f} MB.")
    folder.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + ".part")
    done = part.stat().st_size if part.is_file() else 0
    print(f"Downloading {record['bytes'] / 1e6:.1f} MB from {record['url']}"
          + (f", resuming after {done / 1e6:.1f} MB" if done else "") + " …", flush=True)
    try:
        download(record["url"], part, record["bytes"], agent="digitalfly-fetch-recording")
    except DownloadError as exc:
        kept = part.stat().st_size if part.is_file() else 0
        sys.exit(f"Download failed: {exc}."
                 + (f" {kept / 1e6:.1f} MB are kept in {shown(part)}; run the command again to resume." if kept else ""))
    problems = verify(part, record)
    if problems:
        part.unlink()
        sys.exit(f"The download does not match the record ({'; '.join(problems)}); nothing was kept.")
    part.rename(path)
    print(f"Saved and verified {shown(path)}.")


if __name__ == "__main__":
    main()
