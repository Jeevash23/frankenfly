"""Campbell optical recordings. Inventory, timing checks and two non-overlapping panels.

The outer and inner supplemental files are plain tar archives despite their
extensions. No files are extracted onto disk. Inventory does not convert any
optical samples. The main pilot never enters fitting, selection or evaluation.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path, PurePosixPath
import re
import tarfile

import numpy as np

from . import odor_portable as model

MANIFEST = Path("data/recordings/campbell-downloads.json")
CACHE = Path(".cache/recordings/odor2013")
PILOT = "fly_dataset_main.zip"
SUPPLEMENT = "fly_supplementary_datasets.tar.gz"
IDENTITIES = ("09042009", "110106_4", "110107_1", "110108_2", "110109_1", "110109_2")
EXCLUDED = "10062010"
BLANKS = ("empty", "paraffin-oil")
BASE_RATE = .26199
FIELDS = ("odor", "stimlat", "stimdur", "extratime", "offset", "fp")


def _read(root, filename):
    files = json.loads((root / MANIFEST).read_text())
    item, = [row for row in files if row["name"] == filename]
    path = root / CACHE / filename
    if path.stat().st_size != item["bytes"] or not 0 < item["bytes"] <= 16_000_000:
        raise ValueError(f"Incorrect size for {filename}.")
    data = path.read_bytes()
    if sha256(data).hexdigest() != item["sha256"]:
        raise ValueError(f"Changed imaging archive: {filename}.")
    return data


def _members(data, *, pilot=False, outer=False):
    """Read only bounded regular files. Never interpret precomputed response calls."""
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz" if pilot else "r:") as t:
        total, seen = 0, set()
        for entry in t:
            if entry.isdir():
                continue
            path = PurePosixPath(entry.name)
            total += entry.size
            if (len(path.parts) != 2 or path.is_absolute() or ".." in path.parts
                    or not entry.isfile() or entry.name in seen or total > 16_000_000
                    or not 0 <= entry.size <= (4_500_000 if outer else 2_000_000)):
                raise ValueError("Unexpected optical archive entry.")
            seen.add(entry.name)
            if outer or path.name == "tseries_head.csv" or re.fullmatch(r"tseries_data[0-9]+\.csv", path.name):
                with t.extractfile(entry) as f:
                    yield path, f.read()


@dataclass(frozen=True)
class Recording:
    name: str
    folder: str
    labels: tuple[str, ...]
    latency: int
    period: float
    trials: tuple[bytes, ...]
    shape: tuple[int, int]

    def inventory(self):
        return {"id": self.name, "folder": self.folder, "group": self.name.split("_")[0],
                "latency": self.latency, "period": self.period, "shape": list(self.shape),
                "labels": list(self.labels), "sha256": [sha256(b).hexdigest() for b in self.trials]}


def _recording(key, contents, *, pilot=False):
    files = dict(_members(contents, pilot=pilot))
    folders = {str(path.parent) for path in files}
    if len(folders) != 1:
        raise ValueError("Missing or mixed trial folders.")
    folder, = folders
    head = PurePosixPath(folder, "tseries_head.csv")
    if head not in files or len(files[head]) > 65536:
        raise ValueError("Missing or oversized trial header.")
    reader = csv.DictReader(StringIO(files.pop(head).decode("ascii")))
    if tuple(reader.fieldnames or ()) != FIELDS:
        raise ValueError("Changed trial labels.")
    schedule = list(reader)
    if (not 4 <= len(schedule) <= 100 or len(files) != len(schedule)
            or any(row["stimdur"] != "1" or row["offset"] != "0.5" for row in schedule)):
        raise ValueError("Unexpected pulse schedule.")
    clocks = {(int(r["stimlat"]), float(r["fp"])) for r in schedule}
    if len(clocks) != 1:
        raise ValueError("Mixed timing within one recording.")
    latency, period = clocks.pop()
    if latency not in (7, 8) or not .2 <= period <= .65:
        raise ValueError("Unsupported acquisition timing.")
    labels = tuple(model.BLANK if r["odor"] in BLANKS else r["odor"] for r in schedule)
    n = len(set(labels))
    if model.BLANK not in labels or (key == EXCLUDED) != (n == 2):
        raise ValueError("The blank stimulus or single-odor exclusion changed.")
    if key != EXCLUDED and (n not in (6, 7, 8) or any(
            set(labels[i:i+n]) != set(labels) for i in (0, n))):
        raise ValueError("The first two odor panels are incomplete.")
    # Pre-check exactly the trials to be used. One later block in 110107_1
    # contains partial matrices. No panel can be substituted after scoring starts.
    size = len(labels) if pilot else 0 if key == EXCLUDED else 2 * n
    trials, shapes = [], set()
    for i in range(1, size + 1):
        path = PurePosixPath(folder, f"tseries_data{i}.csv")
        if path not in files:
            raise ValueError("Missing numbered trial.")
        buf = files[path]
        widths = [row.count(b",") + 1 for row in buf.splitlines() if row.strip()]
        if not 20 <= len(widths) <= 1000 or len(set(widths)) != 1 or not 20 <= widths[0] <= 250:
            raise ValueError("Unexpected region or frame axis.")
        shapes.add((len(widths), widths[0]))
        trials.append(buf)
    if not size:
        return None
    if len(shapes) != 1:
        raise ValueError("Inconsistent dimensions across the first panels.")
    return Recording(key, folder, labels[:size], latency, period, tuple(trials), shapes.pop())


def _reserved(root):
    result = {}
    for path, data in _members(_read(root, SUPPLEMENT), outer=True):
        match = re.fullmatch(r"fly[._]([0-9]+(?:_[0-9]+)?)\.tar\.gz", path.name)
        if not match or path.parts[0] != "fly_learning" or match[1] in result:
            raise ValueError("Ambiguous recording identity.")
        result[match[1]] = _recording(match[1], data)
    if set(result) != {*IDENTITIES, EXCLUDED} or result[EXCLUDED] is not None:
        raise ValueError("The supplementary recording selection changed.")
    return {key: result[key] for key in IDENTITIES}


def catalog(root):
    pilot = _recording("pilot", _read(root, PILOT), pilot=True)
    values = {key: source.inventory() for key, source in _reserved(root).items()}
    hashes = [h for q in [pilot.inventory(), *values.values()] for h in q["sha256"]]
    if len(hashes) != len(set(hashes)):
        raise ValueError("Repeated presentation file in pilot or validation data.")
    return values


def _numeric(buf, shape):
    def number(token):
        return np.nan if token.strip().lower() in ("na", "nan", "") else float(token)

    x = np.loadtxt(BytesIO(buf), delimiter=",", comments=None, converters=number, encoding="ascii", ndmin=2)
    if x.shape != shape or np.isinf(x).any():
        raise ValueError("Unexpected optical values or shape.")
    return x


def timing(data, time):
    """Flag likely processing before any prediction. Within-trial time is descriptive."""
    pre = data[..., time < -1.5]
    sub = pre.reshape(-1, pre.shape[-1])
    sub = sub[np.isfinite(sub).all(axis=-1)]
    scale = np.diff(sub).std(axis=1)
    take = scale > 0.
    if take.sum() < 20:
        raise ValueError("Insufficient signal for the temporal processing check.")
    x = sub[take] / scale[take, None]
    x -= x.mean(axis=1, keepdims=True)

    def corr(a, b):
        return float(np.corrcoef(a.ravel(), b.ravel())[0, 1])

    def lags(a):
        return [corr(t[:, :-1], t[:, 1:]) for t in (a, np.diff(a))]

    smoothed = (x[:, :-2] + x[:, 1:-1] + x[:, 2:]) / 3.
    native = lags(x)
    return {"native": native, "centered_box": lags(smoothed),
            "smooth_signature": native[0] > .5 and native[1] > 0.}


def observed(source):
    """Run only inside the locked scorer. The pilot and single-odor file are disallowed."""
    if source.name not in IDENTITIES:
        raise ValueError("Recording outside the reserved set.")
    n = len(source.labels) // 2
    x = np.stack([_numeric(buf, source.shape) for buf in source.trials])
    t = np.arange(source.shape[1]) * source.period - source.latency
    check = timing(x, t)
    variants = {}
    for variant, offset in (("nominal", 0.), ("step", source.period)):
        blocks = []
        for index in (0, 1):
            start = index * n
            items = {source.labels[j]: model.measure(x[j], t + offset, raw=False)
                     for j in range(start, start + n)}
            block = model.panel(index, items, need_blank=index == 0, minimum=n-1)
            if not block:
                raise ValueError("Incomplete first or second optical panel.")
            blocks.append(block)
        variants[variant] = model.matched(*blocks)
    return check, variants
