"""Verify one development fly's clocks. No download or access to the other imaging flies."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .imaging_clock import stack_support, reconstruct, count_late
from .maze import digest

MANIFEST = Path("data/recordings/plume-clock.json")
CACHE = Path(".cache/recordings/plume2026")
_SOURCE = "7e26383ca2f2d6461249c2618927eb91377ce4d5175b27adc03979d1e50e39ca"
_LAYOUT = {
    "pre": {"ft_raw": (108987, 22, 4), "timing": (28107, 3, 1)},
    "post": {"ft": (108136, 1, 25, 5), "ft2": (18067, 29), "pv2": (18067, 51)},
}


def _read_block(h5py, parent, name, shape, kinds):
    if not isinstance(parent.get(name, getlink=True), h5py.HardLink):
        raise ValueError("Missing or linked clock field.")
    value = parent[name]
    if (not isinstance(value, h5py.Dataset) or value.is_virtual or value.external or value.shape != shape
            or value.dtype.kind not in kinds or value.dtype.itemsize > 32 or value.compression is not None):
        raise ValueError("Expected a local fixed-width timing dataset.")
    return value[:]


def _tables(path, layout):
    """Read explicit blocks only. In particular do not follow or unpickle the ft2 object block."""
    try:
        import h5py
    except ImportError as exc:
        raise ValueError("The imaging clock check needs h5py from the optional NWB or vision environment.") from exc
    out = {}
    with h5py.File(path, "r") as f:
        for name, (height, *widths) in layout.items():
            if not isinstance(f.get(name, getlink=True), h5py.HardLink) or not isinstance(f[name], h5py.Group):
                raise ValueError("Missing imaging table or external link.")
            group = f[name]
            columns = {}
            for k, width in enumerate(widths):
                keys = _read_block(h5py, group, f"block{k}_items", (width,), "S")
                vals = _read_block(h5py, group, f"block{k}_values", (height, width), "fiu")
                for field, values in zip(keys, vals.T, strict=True):
                    key = field.decode("ascii")
                    if not key or key in columns:
                        raise ValueError("Ambiguous imaging table column.")
                    columns[key] = values
            out[name] = columns
    return out


def source(root):
    path = root / MANIFEST
    if path.is_symlink() or not path.is_file() or digest(path) != _SOURCE:
        raise ValueError("Expected the original f1 imaging manifest.")
    files = {row["file"]: row for row in json.loads(path.read_text())["files"]}
    result = {}
    for prefix, layout in _LAYOUT.items():
        name = f"f1-{prefix}processing.h5"
        info = files[name]
        path = root / CACHE / name
        if (path.is_symlink() or not path.is_file() or path.stat().st_size != info["size"]
                or digest(path) != info["sha256"]):
            raise ValueError(f"Missing or changed f1 imaging file {name}. See docs/PLUME-PILOT.md.")
        result.update(_tables(path, layout))
    return result


def _motion(raw, frames, aligned):
    ids = raw["frame"]
    if np.any(np.diff(ids) <= 0) or np.any(np.diff(raw["timestamp"]) <= 0):
        raise ValueError("Unexpected order of camera frames.")
    ix = np.searchsorted(ids, frames["frame"])
    if (np.any(ix == len(ids)) or np.any(np.diff(ix) <= 0)
            or not np.array_equal(ids[ix], frames["frame"])
            or not np.array_equal(raw["df_yaw"][ix], frames["df_yaw"])):
        raise ValueError("Full-rate yaw does not match the original tracking file.")
    delta = np.diff(frames["timestamp"]) * 1e-9
    adjacent = ((np.diff(frames["frame"]) == 1) & (np.diff(frames["sequence_counter"]) == 1)
                & (delta > .015) & (delta < .019))
    mismatch = (np.diff(frames["ft_heading"]) + frames["df_yaw"][1:] + np.pi) % (2 * np.pi) - np.pi
    if not adjacent.any() or not np.allclose(mismatch[adjacent], 0, rtol=0, atol=1e-7):
        raise ValueError("Inconsistent raw heading and rotation.")
    # Restrict the centered-window diagnostic to exact integer center frames.
    g = aligned["frame"]
    j = np.searchsorted(frames["frame"], g)
    interior = (j >= 2) & (j + 2 < len(ix))
    candidate = j[interior]
    ok = ((frames["frame"][candidate] == g[interior])
          & (frames["frame"][candidate + 2] - frames["frame"][candidate - 2] == 4))
    pos = candidate[ok]
    average = frames["df_yaw"][pos[:, None] + np.arange(-2, 3)].mean(1)
    matches = np.isclose(average, aligned["df_yaw"][interior][ok], atol=1e-10, rtol=0)
    return {"frames": len(ix), "consecutive": int(adjacent.sum()), "gaps": int((~adjacent).sum()),
            "resets": int(np.sum(np.diff(frames["sequence_counter"]) < 0)),
            "centered_tested": len(pos), "centered_matches": int(matches.sum())}


def _summary(column):
    return dict(zip(("min", "median", "max"), np.quantile(column * 1000, [0., .5, 1.]).tolist(), strict=True))


def report(root, *, horizon_ms=150, guard_ms=75):
    if type(horizon_ms) is not int or not 1 <= horizon_ms <= 5000:
        raise ValueError("Horizon must be 1 to 5000 whole milliseconds.")
    if type(guard_ms) is not int or not 0 <= guard_ms <= 1000:
        raise ValueError("Guard must be 0 to 1000 whole milliseconds.")
    tables = source(root)
    timing, p = tables["timing"], tables["pv2"]
    clock = p["relative_time"]
    if not np.allclose(p["seconds"] - timing["total_time"][0], clock, atol=1e-6, rtol=0):
        raise ValueError("The display and acquisition clocks disagree.")
    v = np.column_stack([p[f"{j}_{name}"] for name in ("eb", "fsb_upper", "fsb_lower") for j in range(16)])
    if not np.isnan(v[-1]).all() or not np.isfinite(v[:-1]).all():
        raise ValueError("Expected one empty terminal display row.")
    seq = stack_support(timing["relative_time"], timing["idx"], clock[:-1])
    past, n, error = reconstruct(seq, v[:-1])
    delays = seq.delays(guard_ms / 1000)
    steps = set(range(0, 526, 25)) | {horizon_ms}
    # Include both ends of the buffered distribution even with a large guard.
    steps.update(range(guard_ms, guard_ms + 526, 25))
    rows = count_late(delays, sorted(steps))
    return {"command": "imaging-clock", "phase": "development", "status": "timing_check", "fly": "f1",
            "source": "10.5281/zenodo.20751812", "horizon_ms": horizon_ms, "guard_ms": guard_ms,
            "samples": len(delays), "channels": v.shape[1], "stacks": len(past),
            "reconstructed": int(np.isfinite(past[:, 0]).sum()), "checked": n, "max_difference": error,
            "planes": int(timing["idx"].max()), "plane_ms": seq.interval * 1000,
            "delays_ms": {k: _summary(delays[:, i]) for i, k in enumerate(("last_plane", "end", "guarded"))},
            "camera": _motion(tables["ft_raw"], tables["ft"], tables["ft2"]), "rows": rows}


def markdown(result):
    target = result["horizon_ms"]
    row = next(d for d in result["rows"] if d["horizon_ms"] == target)
    camera = result["camera"]
    lines = [
        "# When is a displayed neural sample available?", "",
        f"One navigation recording, f1. At +{target} ms, {row['last_plane']:,} of {result['samples']:,} display "
        "samples still require a later plane label. This is a timing check only.", "",
        "| Last input counted | Minimum delay (ms) | Median (ms) | Maximum (ms) | Later than target |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for name, label in (("last_plane", "Last plane timestamp"), ("end", "Estimated end of exposure"),
                        ("guarded", f"End plus {result['guard_ms']} ms buffer")):
        q = result["delays_ms"][name]
        lines.append(f"| {label} | {q['min']:.2f} | {q['median']:.2f} | {q['max']:.2f} | {row[name]:,} |")
    lines += [
        "", f"Each stack contains {result['planes']} planes. The end estimate allows a full "
        f"{result['plane_ms']:.2f} ms after the last plane label. The buffer is an assumption.",
        "", f"The two reconstruction directions agree at {result['checked']:,} native times across "
        f"{result['channels']} channels within {result['max_difference']:.3g}. Only the preceding interval is "
        "used for a forecast. The empty final display row is omitted.",
        "", f"Among {camera['frames']:,} camera rows there are {camera['gaps']} gaps including "
        f"{camera['resets']} tracker resets. Raw yaw matches heading changes on all {camera['consecutive']:,} "
        f"continuous intervals. {camera['centered_matches']:,} of {camera['centered_tested']:,} eligible "
        "aligned rotations match a five-frame centered mean.",
        "", "Use native frames and only completed stacks at cutoff. A sample ready by the target can still be "
        "too late to serve as input at the earlier cutoff. This check measures exposure overlap, not forecast skill.",
        "", "Derived from [Siliciano et al.](https://doi.org/10.1038/s41586-026-10827-7) and "
        "[the Ruta lab archive](https://zenodo.org/records/20751812) under CC BY 4.0.", "",
    ]
    return "\n".join(lines)
