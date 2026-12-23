"""Numeric reading and clock checks for the Howard et al. 2019 functional recordings."""
import codecs
import hashlib
import json
from pathlib import Path
import re
import zlib

import numpy as np

from digitalfly import native_data, steering, synchronized

PLAN = native_data.PLAN.with_name("SEROTONIN-PLAN.md")
LOCK = PLAN.with_name("SEROTONIN-FORECASTS.json")
MANIFEST = native_data.MANIFEST.with_name("serotonin-downloads.json")
STUDY = "10.5281/zenodo.3497587"
COUNTS = {"20180903-fly3": 5, "20180904-fly5": 7, "20180906-fly1": 3,
          "20180910-fly1": 12, "20180910-fly2": 10}
CHANNELS = ("timeSec", "GC", "tdTom", "velTurn")


def payload(folder, item):
    """The original member stays compressed. Check both its stored bytes and decoded content."""
    name = item["name"]
    if (Path(name).name != name or not name.endswith(".deflate") or item["dataset_doi"] != STUDY
            or not 0 < item["bytes"] <= 20_000_000 or not 0 < item["uncompressed_bytes"] <= 120_000_000):
        raise ValueError("Invalid functional recording metadata.")
    path = Path(folder)/name
    if (not path.is_file() or path.stat().st_size != item["bytes"] or steering.digest(path) != item["sha256"]):
        raise ValueError(f"Missing or changed {name}. Run scripts/fetch_recording.py --cohort serotonin-test.")
    decoder = zlib.decompressobj(-15)
    try:
        out = decoder.decompress(path.read_bytes(), item["uncompressed_bytes"]+1)
    except zlib.error as exc:
        raise ValueError("Damaged functional recording.") from exc
    if (len(out) != item["uncompressed_bytes"] or not decoder.eof or decoder.unused_data
            or f"{zlib.crc32(out):08x}" != item["crc32"]
            or hashlib.sha256(out).hexdigest() != item["uncompressed_sha256"]):
        raise ValueError("Unexpected size or checksum in decoded functional recording.")
    return out


def numeric(raw, field):
    """Read only a single named little-endian byte string. Never invoke a pickle loader."""
    if field not in CHANNELS + ("velForw", "velSide") or not raw.startswith(b"(dp0\n"):
        raise ValueError("Expected a known functional recording field.")
    key = b"S'"+field.encode("ascii")+b"'\n"
    i = raw.find(key)
    if i < 2 or raw[i-2:i] not in (b"\ns", b"0\n", b"bs", b"as") or raw.find(key, i+1) != -1:
        raise ValueError(f"Unexpected number or location of {field} fields.")
    header = raw[i:i+350]
    shape = re.search(rb"\(I1\n\(I(\d{1,7})\ntp\d+\n", header)
    if not shape or int(shape[1]) < 1:
        raise ValueError("Missing numeric recording dimensions.")
    count = int(shape[1])
    start = header.find(b"I00\nS'", shape.end())
    dtype = header[shape.end():start]
    if ((field == "velTurn" and not (b"(S'f8'\n" in dtype and b"S'<'\n" in dtype and b"Rp12\n" in dtype))
            or (field != "velTurn" and dtype != b"g12\n") or start < 0):
        raise ValueError(f"Unknown numeric layout for {field}.")
    start += i+6
    end = raw.find(b"\n", start)
    if end <= start or raw[end-1:end+2] != b"'\np" or end-start > 32*count+1:
        raise ValueError("Damaged numeric field boundary.")
    decoded = codecs.escape_decode(raw[start:end-1])[0]
    if len(decoded) != 8*count:
        raise ValueError("Unexpected numeric block length.")
    return np.frombuffer(decoded, dtype="<f8")


def decode(folder, item):
    raw = payload(folder, item)
    return tuple(numeric(raw, k) for k in CHANNELS)


def clock(t, channels):
    if (t.ndim != 1 or len(t) < 301 or t[0] != 0. or not np.isfinite(t).all()
            or any(v.shape != t.shape for v in channels) or np.any(np.diff(t) <= 0.)):
        raise ValueError("Unexpected clock or channel dimensions.")
    step = float(t[-1]/(len(t)-1))
    if 150*step > .110 or not 1400. <= 1./step <= 1600. or np.max(abs(np.diff(t)-step)) > 1.e-8:
        raise ValueError("Unexpected optical sampling or centered smoothing guard.")
    candidates = np.arange(30, int(np.floor((t[-1]-.5)*10.))+1, dtype=float)/10.
    starts = np.maximum(0, np.searchsorted(t, candidates-3., side="right")-1)
    stops = np.searchsorted(t, candidates+.5, side="left")
    invalid = np.zeros(len(t), dtype=bool)
    for v in channels:
        invalid |= ~np.isfinite(v)
    prefix = np.r_[0, np.cumsum(invalid)]
    if np.any(stops >= len(t)):
        raise ValueError("Incomplete recording boundary.")
    keep = prefix[stops+1] == prefix[starts]
    cutoffs = candidates[keep]
    return cutoffs, dict(frames=len(t), seconds=float(t[-1]), hz=1./step, halfwidth_ms=150000.*step,
                         candidates=len(candidates), windows=len(cutoffs), invalid_samples=int(invalid.sum()),
                         time_sha256=synchronized.fingerprint(t), cutoff_sha256=synchronized.fingerprint(cutoffs))


def recordings():
    items = json.loads(MANIFEST.read_text())
    counts = {}
    if len(items) != sum(COUNTS.values()) or len({q["name"] for q in items}) != len(items):
        raise ValueError("Missing or duplicated functional recording.")
    for item in items:
        unit = item["day"]+"-"+item["fly"]
        if (unit not in COUNTS or item["name"] != f'howard2019-{unit}-{item["trial"]}.deflate'
                or not item["member"].endswith("/output/DicDataForMovie-RES.p")):
            raise ValueError("Unexpected fly identifier, trial or archive member.")
        counts[unit] = counts.get(unit, 0)+1
    if counts != COUNTS:
        raise ValueError("Unexpected number of functional recordings per fly.")
    return items
