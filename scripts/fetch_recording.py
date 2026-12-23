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
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
from digitalfly.data.downloads import DownloadError, download, fetch_bytes  # noqa: E402

RECORDS = ROOT / "data/recordings/downloads.json"
HS_RECORDS = (RECORDS.with_name("hs-downloads.json"), RECORDS.with_name("hs-silencing-downloads.json"))
ARENA = RECORDS.with_name("arena-downloads.json")
DIRECTION = RECORDS.with_name("direction-downloads.json")
SOCIAL = RECORDS.with_name("social-downloads.json")
CONSISTENCY = RECORDS.with_name("consistency-downloads.json")
SEROTONIN = RECORDS.with_name("serotonin-downloads.json")
BALL = RECORDS.with_name("ball-downloads.json")
SCENE = RECORDS.with_name("scene-downloads.json")
VOLTAGE = RECORDS.with_name("voltage-downloads.json")
NATIVE = (RECORDS.with_name("native-inputs.json"), RECORDS.with_name("native-targets.json"))
GAIT = RECORDS.with_name("gait-downloads.json")
COHORTS = ("contact-test", "contact-session", "stride-test", "correction-test", "gait-contact",
           "persistence-test", "direction-test", "kinetics-test", "social-test", "voltage-test", "consistency-test",
           "native-test", "magnitude-test", "quiet-test", "serotonin-test", "scene-test", "ball-test")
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
    if cohort == "ball-test":
        return CACHE, json.loads(BALL.read_text())
    if cohort == "scene-test":
        return CACHE, json.loads(SCENE.read_text())
    if cohort == "serotonin-test":
        return CACHE, json.loads(SEROTONIN.read_text())
    if cohort == "quiet-test":
        return CACHE, members("contact-test", records)[1]+members("native-test", records)[1]
    if cohort == "magnitude-test":
        studies = ("contact-test", "contact-session", "native-test", "social-test", "consistency-test")
        return CACHE, [item for title in studies for item in members(title, records)[1]]
    if cohort == "native-test":
        return CACHE, [r for path in NATIVE for r in json.loads(path.read_text())]
    if cohort == "consistency-test":
        return CACHE, json.loads(CONSISTENCY.read_text())
    if cohort == "voltage-test":
        return CACHE, json.loads(VOLTAGE.read_text())
    if cohort == "social-test":
        return CACHE, json.loads(SOCIAL.read_text())
    if cohort == "kinetics-test":
        return CACHE, members("contact-test", records)[1]+members("contact-session", records)[1]
    if cohort == "direction-test":
        return CACHE, json.loads(DIRECTION.read_text())
    if cohort == "persistence-test":
        return CACHE, json.loads(ARENA.read_text())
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
    manifests = (RECORDS, *HS_RECORDS, ARENA, DIRECTION, SOCIAL, VOLTAGE, CONSISTENCY, *NATIVE, SEROTONIN, SCENE, BALL)
    records = {r["name"]: r for path in manifests for r in json.loads(path.read_text())}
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


def byte_range(record, part, total):
    """Resume a stored range without requiring the complete source archive."""
    offset = record["offset"]
    if total <= 0 or offset < 0 or offset+total > record["archive_bytes"]:
        raise DownloadError("Invalid member byte range.")
    done = part.stat().st_size if part.is_file() else 0
    if done > total:
        raise DownloadError(f"Partial file is too long. Check {shown(part)}.")
    with part.open("ab") as stream:
        while done < total:
            end = min(total, done+16*1024*1024)
            data = fetch_bytes(record["url"], offset+done, offset+end, agent="digitalfly-fetch-recording")
            if len(data) != end-done:
                raise DownloadError("Unexpected number of bytes in a recording range.")
            stream.write(data)
            done = end


def member(record, part):
    """Read only the pinned raw DEFLATE payload of one public ZIP member. Never extract archive paths."""
    compressed = part.with_suffix(".deflate.part")
    byte_range(record, compressed, record["compressed_bytes"])
    with compressed.open("rb") as stream:
        changed = hashlib.file_digest(stream, "sha256").hexdigest() != record["compressed_sha256"]
    if changed:
        compressed.unlink()  # resuming a complete but wrong file would fail the same way every time
        raise DownloadError("Compressed SHA-256 differs, so nothing was kept. Run the command again")
    with compressed.open("rb") as stream:
        decoder = zlib.decompressobj(-15)
        written = 0
        with part.open("wb") as output:
            while chunk := stream.read(1 << 20):
                try:
                    block = decoder.decompress(chunk, min(16 << 20, record["bytes"]-written+1))
                except zlib.error as exc:
                    raise DownloadError("Invalid compressed recording stream.") from exc
                if decoder.unconsumed_tail or decoder.unused_data or written+len(block) > record["bytes"]:
                    raise DownloadError("Recording exceeds expected size or compression bounds.")
                written += output.write(block)
        if not decoder.eof or written != record["bytes"]:
            raise DownloadError("Incomplete compressed recording.")
    compressed.unlink()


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
    resume = part.with_suffix(".deflate.part") if "compressed_bytes" in record else part
    done = resume.stat().st_size if resume.is_file() else 0
    print(f"Downloading {record['bytes'] / 1e6:.1f} MB from {record['url']}"
          + (f", resuming after {done / 1e6:.1f} MB" if done else "") + " …", flush=True)
    try:
        if "compressed_bytes" in record:
            member(record, part)
        elif "offset" in record:
            byte_range(record, part, record["bytes"])
        else:
            download(record["url"], part, record["bytes"], agent="digitalfly-fetch-recording")
    except DownloadError as exc:
        kept = resume.stat().st_size if resume.is_file() else 0
        sys.exit(f"Download failed: {exc}."
                 + (f" {kept / 1e6:.1f} MB are kept in {shown(resume)}; run the command again to resume." if kept else ""))
    problems = verify(part, record)
    if problems:
        part.unlink()
        sys.exit(f"The download does not match the record ({'; '.join(problems)}); nothing was kept.")
    part.rename(path)
    print(f"Saved and verified {shown(path)}.")


if __name__ == "__main__":
    main()
