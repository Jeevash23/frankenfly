"""Read Liessem et al. walking channels in bounded blocks. No source programs or weights are executed."""
from pathlib import Path
import hashlib
import io
import json
import zlib

import numpy as np
from scipy.signal import find_peaks

from digitalfly import phase, steering, synchronized

PLAN = phase.PLAN.with_name("VOLTAGE-PLAN.md")
LOCK = PLAN.with_name("VOLTAGE-FORECASTS.json")
MANIFEST = synchronized.MANIFEST.with_name("voltage-downloads.json")
GROUPS = ("DopaMeander", "MDN")
LEVELS = (3, 6, 9)
FS = 20000
BIN = FS//10
HEADER = b"FlyID,VM,VelocX,VelocZ,VelocY"
# Derived table columns, one row per complete 100 ms bin.
FLY, RUN, TIME, VM, FORWARD, YAW, LOW, MIDDLE, HIGH = range(9)


def checked(folder):
    records = json.loads(MANIFEST.read_text())
    if len(records) != 2 or {r["group"] for r in records} != set(GROUPS):
        raise ValueError("Need both walking voltage files.")
    for info in records:
        name = "liessem-"+info["group"]+".deflate"
        path = Path(folder)/name
        if (name != info["name"] or not path.is_file() or path.stat().st_size != info["bytes"]
                or steering.digest(path) != info["sha256"]):
            raise ValueError(f"Missing or mismatched {name}. Use scripts/fetch_recording.py --cohort voltage-test.")
    return records


def csv_chunks(stream, info, chunk=131072):
    """Stream a single raw DEFLATE payload, limiting memory and checking expanded length and digest."""
    decoder = zlib.decompressobj(-15)
    emitted, digest = 0, hashlib.sha256()
    while compressed := stream.read(chunk):
        while compressed:
            try:
                raw = decoder.decompress(compressed, 8 << 20)
            except zlib.error as exc:
                raise ValueError("Invalid compressed walking data.") from exc
            compressed = decoder.unconsumed_tail
            emitted += len(raw)
            if emitted > info["csv_bytes"] or decoder.unused_data:
                raise ValueError("Unexpected trailing or oversized data.")
            digest.update(raw)
            if raw:
                yield raw
    if not decoder.eof or emitted != info["csv_bytes"] or digest.hexdigest() != info["csv_sha256"]:
        raise ValueError("Incomplete or mismatched walking data.")


def read_rows(chunks):
    header = True
    pending = b""
    for block in chunks:
        payload = pending+block
        end = payload.rfind(b"\n")+1
        pending = payload[end:]
        if len(pending) > 4096:
            raise ValueError("Unexpected row length.")
        if not end:
            continue
        body = payload[:end]
        if header:
            first, body = body.split(b"\n", 1)
            if first.rstrip(b"\r") != HEADER:
                raise ValueError("Unexpected FlyID or walking channels.")
            header = False
        if body:
            yield parse(body)
    if header:
        raise ValueError("Missing header.")
    if pending:
        yield parse(pending)


def parse(body):
    # A missing VelocY is allowed. The unused lateral column can be entirely NaN.
    count = body.count(b"\n")+int(not body.endswith(b"\n"))
    if body.count(b",") != 4*count:
        raise ValueError("Missing or extra CSV field.")
    table = np.loadtxt(io.BytesIO(body), dtype=float, delimiter=",", comments=None, ndmin=2)
    if table.shape != (count, 5) or not np.isfinite(table[:, 0]).all() or (table[:, 0] % 1).any():
        raise ValueError("Missing or non-integer FlyID, or malformed walking sample.")
    return table[:, :4]


def rate_proxies(voltage):
    """1 ms block averages and local-prominence counts. Do not join neighboring 100 ms bins."""
    if voltage.ndim != 2 or voltage.shape[1] != BIN or not np.isfinite(voltage).all():
        raise ValueError("Require complete 100 ms voltage bins.")
    blocks = voltage.reshape(-1, 100, FS//1000).mean(2)
    rates = np.zeros((len(blocks), len(LEVELS)))
    for i, trace in enumerate(blocks):
        _, stats = find_peaks(trace, distance=5, prominence=LEVELS[0], wlen=15)
        peaks = stats["prominences"]
        rates[i] = [10*np.count_nonzero(peaks >= p) for p in LEVELS]
    return rates


def reduce_rows(tables):
    """Bin contiguous records without splicing FlyIDs, acquisition gaps or partial bins."""
    previous = None
    carry = np.empty((0, 4))
    blocks, missing, samples, run, index = [], 0, 0, -1, 0
    for chunk in tables:
        samples += len(chunk)
        valid = np.isfinite(chunk).all(1)
        missing += int((~valid).sum())
        switch = (np.diff(chunk[:, 0]) != 0) | (valid[1:] != valid[:-1])
        edges = np.r_[0, np.flatnonzero(switch)+1, len(chunk)]
        for start, stop in zip(edges, edges[1:]):
            if not valid[start]:
                previous = None
                carry = np.empty((0, 4))
                continue
            part = chunk[start:stop]
            subject = int(part[0, 0])
            if previous != subject:
                previous, index, run = subject, 0, run+1
                carry = np.empty((0, 4))
            if len(carry):
                part = np.concatenate((carry, part))
            n = len(part)//BIN
            carry = part[n*BIN:].copy()
            if not n:
                continue
            raw = np.ascontiguousarray(part[:n*BIN]).reshape(n, BIN, 4)
            vm = raw[:, :, 1]
            blocks.append(np.column_stack((np.full(n, subject), np.full(n, run), index+np.arange(n),
                                           np.median(vm, axis=1), raw[:, :, 2].mean(1)*8.79,
                                           raw[:, :, 3].mean(1)*158.9, rate_proxies(vm))))
            index += n
    if not blocks:
        raise ValueError("No complete walking bins.")
    table = np.vstack(blocks)
    if not np.isfinite(table).all():
        raise ValueError("Invalid derived voltage table.")
    return table, dict(samples=samples, missing=missing, omitted=samples-missing-len(table)*BIN, runs=run+1,
                       bins=len(table), ids=len(np.unique(table[:, FLY])), hash=synchronized.fingerprint(table))


def reduce_file(folder, info):
    with (Path(folder)/info["name"]).open("rb") as stream:
        return reduce_rows(read_rows(csv_chunks(stream, info)))


def cache_file(folder, key):
    if key not in GROUPS:
        raise ValueError("Unrecognized walking cohort.")
    return Path(folder)/f"liessem-{key}-100ms.npy"


def verified_table(folder, info, expected):
    """Accept an optional local reduction only when its exact values agree with the frozen raw replay."""
    cache = cache_file(folder, info["group"])
    if not cache.is_file():
        table, stats = reduce_file(folder, info)
        if stats != expected:
            raise ValueError("Raw replay disagrees with the frozen reduction.")
        return table
    table = np.load(cache, allow_pickle=False, mmap_mode="r")
    if table.shape != (expected["bins"], 9) or synchronized.fingerprint(table) != expected["hash"]:
        raise ValueError("Derived voltage cache differs from the frozen reduction.")
    return table
