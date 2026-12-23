"""Verified inputs for the Chan et al. recording split.

Archive inspection reads metadata and validates the fixed array layout. Only
development examples are available via the toolkit. The one-use driver calls
measure() on the remaining files after writing its start record.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tarfile

from . import _odor_arrays, odor_rank as rank

MANIFEST = Path("data/recordings/odor-downloads.json")
SPLIT = Path("data/recordings/odor-dates.json")
CACHE = Path(".cache/recordings/odor2026")
DRIVERS = ("all", "ab", "apbp", "g")
SIZES = {"development": 11, "reserved": 9}
GROUPS = ("food", "mating", "danger")


def partition(root):
    parts = json.loads((root / SPLIT).read_text())
    expected = {f"{line}{i}" for line in DRIVERS for i in range(5)}
    if (set(parts) != set(SIZES) or any(len(parts[k]) != n for k, n in SIZES.items())
            or set(parts["development"] + parts["reserved"]) != expected):
        raise ValueError("Incomplete or overlapping recording partition.")
    return parts


def _read(root, name):
    entries = json.loads((root / MANIFEST).read_text())
    row, = [x for x in entries if x["name"] == name]
    path = root / CACHE / name
    if path.stat().st_size != row["bytes"] or row["bytes"] > 20_000_000:
        raise ValueError(f"Unexpected file size for {name}.")
    payload = path.read_bytes()
    if sha256(payload).hexdigest() != row["sha256"]:
        raise ValueError(f"Archive digest changed for {name}.")
    return BytesIO(payload)


@dataclass(frozen=True)
class Source:
    date: str
    rate: float
    stimuli: list[list[str]]
    blob: bytes

    @property
    def panels(self):
        return [list(dict.fromkeys(row)) for row in self.stimuli]

    @property
    def repeated(self):
        return {(i, key) for i, panel in enumerate(self.stimuli)
                for key, n in Counter(panel).items() if n > 1}

    def header(self):
        a, _ = _odor_arrays.decode(self.blob, self.panels, schema=True)
        return {"date": self.date, "rate": self.rate, "sha256": sha256(self.blob).hexdigest(),
                "cells": next(iter(a.values()))[0], "sessions": len(self.stimuli),
                "presentations": len(a), "repeated": [list(k) for k in sorted(self.repeated)]}


def _sources(root, selection):
    """Use full schema checks for the lock or read only early files for development."""
    if selection not in ("headers", "development", "reserved"):
        raise ValueError("Unknown recording selection.")
    parts = partition(root)
    with tarfile.open(fileobj=_read(root, "code.tar.xz"), mode="r:xz") as archive:
        member = archive.getmember("code/metadata.json")
        if not member.isfile() or not 0 < member.size < 1_000_000:
            raise ValueError("Unexpected metadata layout.")
        with archive.extractfile(member) as f:
            meta = json.load(f)
    odors = meta.pop("odors")
    names = dict(zip(odors["index"], odors["acronym"], strict=True))
    if (tuple(tuple(names[j] for j in odors[key]) for key in GROUPS) != rank.CATEGORIES
            or set(meta) != set(parts["development"] + parts["reserved"])):
        raise ValueError("Stimulus panel or animal identities changed.")
    sessions = set()
    rows = {}
    for key, info in meta.items():
        trials = info["trials"]
        dates = {q[field][:6] for q in trials for field in ("signal_fname", "structure_fname")}
        if len(dates) != 1:
            raise ValueError("Mixed or missing dates within a recording.")
        day = datetime.strptime(dates.pop(), "%y%m%d").date()
        year = (2022, 2023) if key in parts["development"] else (2024, 2025)
        if day.year not in year:
            raise ValueError("A recording is in the wrong time split.")
        for q in trials:
            if q["signal_fname"] in sessions or len(q["odor_start_frames"]) != len(q["odors"]):
                raise ValueError("Repeated session or missing onset labels.")
            sessions.add(q["signal_fname"])
        rate, = info["frame_rate"]
        if not .75 <= rate <= 1.2:
            raise ValueError("Unexpected acquisition rate.")
        rows[key] = day.isoformat(), rate, [[names[i] for i in t["odors"]] for t in trials]
    paths = {f"traces/{key}/traces.npz": key for key in rows}
    found, result = set(), {}
    with tarfile.open(fileobj=_read(root, "traces.tar.xz"), mode="r|xz") as archive:
        for member in archive:
            if member.isdir():
                continue
            if (not member.isfile() or member.name not in paths or member.name in found
                    or not 0 < member.size <= 12_000_000):
                raise ValueError("Unexpected recording layout.")
            found.add(member.name)
            key = paths[member.name]
            if selection != "headers" and key not in parts[selection]:
                continue
            with archive.extractfile(member) as f:
                result[key] = Source(*rows[key], f.read())
    if found != set(paths):
        raise ValueError("Missing recording files.")
    if selection == "headers":
        census = {key: entry.header() for key, entry in result.items()}
        if len({row["sha256"] for row in census.values()}) != len(census):
            raise ValueError("Repeated recording content.")
        return census
    return {key: result[key] for key in parts[selection]}


def catalog(root):
    return _sources(root, "headers")


def early(root):
    return _sources(root, "development")



def measure(key, source):
    """Read one file and separately rank both panels. Return no raw values for publication."""
    soma, ring = _odor_arrays.decode(source.blob, source.panels)
    # Fingerprint the paired, unprocessed matrices of each usable presentation.
    # Reordered presentation labels or a different outer container do not affect the hashes.
    panels, notes = rank.blocks(soma, ring, rate=source.rate, repeated=source.repeated)
    fingerprints = []
    for block in panels:
        for odor in block.odors:
            tag = (block.index, odor)
            h = sha256(soma[tag].tobytes())
            h.update(ring[tag].tobytes())
            fingerprints.append(h.hexdigest())
    record = {"fly": key, "driver": key[:-1], "date": source.date, "notes": notes,
              "sha256": sha256(source.blob).hexdigest(), "fingerprints": fingerprints,
              "selected": [x.index for x in panels]}
    if len(panels) < 2:
        return {**record, "excluded": "fewer than two eligible sessions"}, {}
    examples = {k: rank.examples(*panels, k) for k in rank.CHANNELS}
    if len(examples["cell"]) < rank.MIN_PAIRS:
        return {**record, "excluded": "insufficient shared regions or odors"}, {}
    return {**record, "excluded": None}, examples


def check_unique(record, seen):
    for h in record["fingerprints"]:
        if h in seen:
            raise ValueError("Repeated pair of optical measurements.")
        seen.add(h)
