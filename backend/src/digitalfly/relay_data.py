"""Anatomical relay comparison. Read one directed contact table at a time, without matching interneurons."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import re

import numpy as np

from .maze import digest

PANEL = Path("data/malecns/panel.json")
BANC = Path("data/banc/downloads.json")
MALE = Path("data/malecns/downloads.json")
ANNOTATIONS = "body-annotations-male-cns-v1.0-minconf-0.5.feather"
TRANSMITTERS = "body-neurotransmitters-male-cns-v1.0.feather"
EDGES = "connectome-weights-male-cns-v1.0-minconf-0.5.feather"
META = "banc_888_meta.feather"
CONTACTS = "banc_888_edgelist_simple_v3.feather"
NERVES = ("prothoracic_leg_nerve", "mesothoracic_leg_nerve", "metathoracic_leg_nerve")
EXITS = ("ProLN", "MesoLN", "MetaLN")
# Keep two negative categories for the analysis excluding glutamate. Never multiply by -2.
CLASSES = {"acetylcholine": 1, "ach": 1, "gaba": -1, "glutamate": -2, "glut": -2, "glu": -2}
MIN_CONTACTS = 5
MIN_RELAYS = 10


@dataclass(frozen=True)
class Paths:
    names: tuple[str, ...]
    first: np.ndarray   # descending cell, target, contacts, all inputs of that target
    second: np.ndarray  # relay, motor cell, contacts, all inputs of that motor cell
    transmitter: np.ndarray
    pool: np.ndarray
    side: np.ndarray
    segment: np.ndarray
    lineage: np.ndarray


def labels(root):
    record = json.loads((root / PANEL).read_text())
    keys, fixed = (tuple(record[k]) for k in ("eligible", "panel"))
    if (len(keys) != 146 or len(fixed) != 71 or not set(fixed) < set(keys)
            or any(not re.fullmatch(r"DN[a-z][0-9]{2}", k) for k in keys)
            or any(tuple(sorted(set(v))) != v for v in (keys, fixed))):
        raise ValueError("Unexpected relay panel or source order.")
    return keys, fixed


def _arrow():
    try:
        import pyarrow as pa
        import pyarrow.compute as pc
        import pyarrow.feather as ft
    except ImportError:
        raise ValueError("Rebuilding relay maps requires PyArrow in the optional data builder.") from None
    return pa, pc, ft


def _paths(root, manifest, names):
    index = json.loads((root / manifest).read_text())
    folder = root / ".cache" / manifest.parent.name
    paths = {}
    for name in names:
        items = [r for r in index if r.get("name") == name]
        path = folder / name
        if (len(items) != 1 or path.is_symlink() or not path.is_file()
                or path.stat().st_size != items[0]["bytes"] or digest(path) != items[0]["sha256"]):
            raise ValueError(f"Missing or changed wiring file {name}.")
        paths[name] = path
    return paths


def _pair(cells, kind, side, code, names):
    if kind in names:
        if side not in (0, 1) or code in cells:
            raise ValueError("Non-bilateral or duplicate descending source.")
        cells[code] = 2 * names.index(kind) + side


def _check(sources, motors, relays, names, pools):
    if (sorted(sources.values()) != list(range(len(names) * 2))
            or len(set(sources) | set(motors) | set(relays)) != len(sources) + len(motors) + len(relays)
            or tuple(np.bincount(list(motors.values()), minlength=6)) != pools or not relays):
        raise ValueError("Unpaired source, overlapping classes or incomplete leg-nerve pools.")


def _build(names, sources, motors, relays, first, second, totals):
    """Number relays reaching a leg nerve first, including those without a selected descending input."""
    mid = sorted({a for a, _, _ in second})
    end = sorted(motors)
    index = {k: i for i, k in enumerate(mid + end)}
    if not mid or not first:
        raise ValueError("No usable two-hop leg paths.")

    def links(edges, pre):
        rows = sorted((pre[a], index[b], n, totals[b]) for a, b, n in edges if b in index)
        if not rows or len(rows) != len({(i, j) for i, j, _, _ in rows}):
            raise ValueError("Missing or duplicated relay edges.")
        result = np.array(rows, dtype=np.int64)
        if np.any(result[:, 2] < MIN_CONTACTS) or np.any(result[:, 2] > result[:, 3]):
            raise ValueError("Invalid receiving-cell contact fraction.")
        return result

    nt, side, segment, lineage = zip(*(relays[k] for k in mid), strict=True)
    return Paths(names, links(first, sources), links(second, index), np.array(nt),
                 np.array([motors[k] for k in end]), np.array(side), np.array(segment), np.array(lineage))


def relay_counts(paths):
    ix, target = paths.first[:, :2].T
    return np.bincount(ix[target < len(paths.transmitter)], minlength=2 * len(paths.names)).reshape(-1, 2)


def _banc_graph(paths, names):
    pa, pc, ft = _arrow()
    meta = ft.read_table(paths[META], columns=[
        "banc_888_id", "super_class", "cell_type", "fafb_cell_type", "cell_class", "nerve", "side",
        "neuromere", "hemilineage", "neurotransmitter_predicted"], use_threads=False)
    sources, motors, relays = {}, {}, {}
    for uid, cls, kind, fafb, group, nerve, side, seg, lineage, nt in zip(
            *(x.to_pylist() for x in meta.columns), strict=True):
        hand = {"left": 0, "right": 1}.get(side)
        if cls == "descending" and kind == fafb:
            _pair(sources, kind, hand, uid, names)
        elif cls == "motor" and group == "leg_motor_neuron" and hand is not None:
            if nerve in [side + "_" + s for s in NERVES]:
                motors[uid] = hand * 3 + NERVES.index(nerve.removeprefix(side + "_"))
        elif cls == "ventral_nerve_cord_intrinsic" and nt in CLASSES:
            relays[uid] = CLASSES[nt], side or "NA", seg or "NA", lineage or "NA"
    _check(sources, motors, relays, names, (43, 60, 59, 42, 60, 59))
    inp, end = pa.array(list(sources)), pa.array(list(motors))
    first, second, totals = [], [], {}
    raw = pa.ipc.open_file(str(paths[CONTACTS]))
    for i in range(raw.num_record_batches):
        table = raw.get_batch(i).select(["pre", "post", "count", "post_count"])
        table = table.filter(pc.greater_equal(table["count"], MIN_CONTACTS))
        table = table.filter(pc.or_(pc.is_in(table["pre"], value_set=inp), pc.is_in(table["post"], value_set=end)))
        for a, b, n, t in zip(*(x.to_pylist() for x in table.columns), strict=True):
            if a in sources and (b in relays or b in motors):
                first.append((a, b, n))
            elif b in motors and a in relays:
                second.append((a, b, n))
            else:
                continue
            if totals.setdefault(b, t) != t:
                raise ValueError("BANC input totals disagree.")
    return _build(names, sources, motors, relays, first, second, totals)


def development(root):
    """Rebuild BANC from its checksums. Never load a MaleCNS table here."""
    keys, keep = labels(root)
    raw = _banc_graph(_paths(root, BANC, (META, CONTACTS)), keys)
    mask = relay_counts(raw).min(axis=1) >= MIN_RELAYS
    if tuple(np.array(keys)[mask]) != keep:
        raise ValueError("The BANC-defined panel has changed.")
    selected = np.repeat(mask, 2)
    first = raw.first[selected[raw.first[:, 0]]].copy()
    first[:, 0] = np.cumsum(selected)[first[:, 0]] - 1
    return Paths(keep, first, raw.second, raw.transmitter, raw.pool, raw.side, raw.segment, raw.lineage)


def _male_cells(file, names):
    _, _, ft = _arrow()
    tab = ft.read_table(file, columns=["bodyId", "superclass", "type", "flywireType", "somaSide",
                                      "exitNerve", "subclass", "status"], use_threads=False)
    sources, motors, relay_ids = {}, {}, set()
    for uid, cls, kind, flywire, side, nerve, subclass, status in zip(
            *(x.to_pylist() for x in tab.columns), strict=True):
        hand = {"L": 0, "R": 1}.get(side)
        if cls == "descending_neuron" and kind == flywire and status == "Traced":
            _pair(sources, kind, hand, uid, names)
        elif cls == "vnc_motor" and nerve in EXITS:
            j = EXITS.index(nerve)
            if hand is None or subclass != ("fl", "ml", "hl")[j]:
                raise ValueError("Incomplete MaleCNS leg-nerve annotation.")
            motors[uid] = hand * 3 + j
        elif cls == "vnc_intrinsic":
            relay_ids.add(uid)
    _check(sources, motors, relay_ids, names, (41, 58, 62, 40, 58, 60))
    return sources, motors, relay_ids


def _body_labels(file, candidates):
    """Use individual predictions only. Type consensus and matched IDs could transfer the answer."""
    pa, pc, ft = _arrow()
    table = ft.read_table(file, columns=["body", "predicted_nt"], use_threads=False)
    rows = table.filter(pc.is_in(table["body"], value_set=pa.array(sorted(candidates))))
    out, seen = {}, set()
    counts = Counter()
    for uid, nt in zip(*(x.to_pylist() for x in rows.columns), strict=True):
        if uid in seen:
            raise ValueError("Duplicate MaleCNS body transmitter.")
        seen.add(uid)
        label = (nt or "unknown").strip().lower()
        counts[label] += 1
        if label in CLASSES:
            out[uid] = (CLASSES[label], "NA", "NA", "NA")
    if len(out) < .7 * len(candidates):
        raise ValueError("Under 70% of VNC interneurons have an eligible per-body prediction.")
    return out, dict(counts)


def _reserved(root):
    """The private scorer calls this only after the exclusive start receipt."""
    names = labels(root)[1]
    files = _paths(root, MALE, (ANNOTATIONS, TRANSMITTERS, EDGES))
    sources, motors, candidates = _male_cells(files[ANNOTATIONS], names)
    relays, counts = _body_labels(files[TRANSMITTERS], candidates)
    first, second, totals = _male_contacts(files[EDGES], sources, motors, relays)
    return _build(names, sources, motors, relays, first, second, totals), counts

def _male_contacts(path, sources, motors, relays):
    """Sum inputs over the full graph. Count even weak and untraced senders in the denominator."""
    pa, pc, _ = _arrow()
    raw = pa.ipc.open_file(str(path))
    nodes = sorted(set(relays) | set(motors))
    keys = pa.array(nodes, type=pa.int64())
    source, terminal = pa.array(sorted(sources)), pa.array(sorted(motors))
    totals = np.zeros(len(nodes), dtype=np.int64)
    edges = Counter()
    for i in range(raw.num_record_batches):
        batch = raw.get_batch(i).select(["body_pre", "body_post", "weight"])
        # Match all receiving VNC cells. Do not filter on presynaptic tracing or weight here.
        idx = pc.index_in(batch["body_post"], value_set=keys)
        keep = pc.is_valid(idx)
        j = idx.filter(keep).to_numpy()
        selected = batch.filter(keep)
        weights = selected["weight"]
        if weights.null_count or not pa.types.is_integer(weights.type):
            raise ValueError("Expected integer synapse counts.")
        counts = weights.to_numpy()
        if np.any(counts < 0):
            raise ValueError("Negative connection count.")
        # The same cell can receive many edges in a batch and occur in more than one batch.
        np.add.at(totals, j, counts.astype(np.int64, copy=False))
        useful = selected.filter(pc.or_(pc.is_in(selected["body_pre"], value_set=source),
                                        pc.is_in(selected["body_post"], value_set=terminal)))
        for a, b, n in zip(*(x.to_pylist() for x in useful.columns), strict=True):
            if a in sources or (b in motors and a in relays):
                edges[a, b] += n
    first, second = [], []
    for (a, b), n in edges.items():
        if n >= MIN_CONTACTS:
            (first if a in sources else second).append((a, b, n))
    return first, second, dict(zip(nodes, totals.tolist(), strict=True))
