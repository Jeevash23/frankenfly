"""BANC v888 unsigned structural paths. Optional PyArrow builder, no change to the brain circuit."""
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from digitalfly import steering
from digitalfly.data.presets import load_config
from digitalfly.neural.connectome import ConnectomeCircuit

ROOT = Path(__file__).resolve().parents[3]
LEGS = tuple(side + "_" + leg for side in ("left", "right") for leg in ("front_leg", "middle_leg", "hind_leg"))


def verified(folder, manifest):
    paths = {}
    for entry in json.loads(manifest.read_text()):
        path = Path(folder) / entry["name"]
        if not path.is_file() or path.stat().st_size != entry["bytes"] or steering.digest(path) != entry["sha256"]:
            raise ValueError(f"Missing or mismatched {path.name}. See docs/STEERING.md.")
        paths[path.name] = path
    return paths


def project(sources, intrinsic, motors, first, second, minimum):
    """One or two directed edges ending on a leg motor cell. Each edge is a fraction of target inputs."""
    via = defaultdict(list)
    for pre, post, count, total in second:
        if pre in intrinsic and post in motors and count >= minimum:
            via[pre].append((post, count / total))
    matrix = {name: dict.fromkeys(LEGS, 0.) for name in sources.values()}
    paths = defaultdict(int)
    relays, reached = set(), set()
    for pre, post, count, total in first:
        if pre not in sources or count < minimum:
            continue
        name = sources[pre]
        direct = post in motors
        for motor, gain in ([(post, 1.)] if direct else via.get(post, [])):
            matrix[name][motors[motor]] += count / total * gain
            paths["direct" if direct else "two_edge"] += 1
            if not direct:
                relays.add(post)
            reached.add(motor)
    return dict(matrix=matrix, minimum=minimum, paths=dict(paths), relays=len(relays), motors=len(reached))


def weights(matrix):
    """Bilateral mean ipsilateral minus contralateral support. Unit DNa02 gain, no inferred muscle signs."""
    bias = {}
    for key, legs in matrix.items():
        cell, side = key.split("_")
        bias[cell] = bias.get(cell, 0.) + .5 * sum(v if k.startswith(side + "_") else -v for k, v in legs.items())
    if bias.get("DNa02", 0) <= 0:
        raise ValueError("No ipsilateral DNa02 reference.")
    return {key: value / bias["DNa02"] for key, value in sorted(bias.items())}


def _extract(folder, recurrent=False):
    try:
        import pyarrow as pa
        import pyarrow.compute as pc
        import pyarrow.feather as ft
    except ImportError:
        raise ValueError("Use the optional data builder environment for BANC.") from None
    manifest = ROOT / "data/banc/downloads.json"
    files = verified(folder, manifest)
    meta = ft.read_table(files["banc_888_meta.feather"], columns=[
        "banc_888_id", "cell_type", "side", "fafb_match", "super_class", "body_part_effector", "neurotransmitter_predicted"])
    circuit = ConnectomeCircuit(load_config("steering-dual").connectome_parameters)
    crosswalk = {}
    for kind, left, right in circuit.readouts:
        for side, ids in (("left", left), ("right", right)):
            if len(ids) != 1:
                raise ValueError("Expected a single neuron per side.")
            crosswalk[kind + "_" + side] = circuit.data.ids[ids[0]]
    sources, motors, intrinsic = {}, {}, set()
    transmitters = {}
    for cell, kind, side, match, group, leg, nt in zip(*(col.to_pylist() for col in meta.columns)):
        key = f"{kind}_{side}"
        if group == "descending" and key in crosswalk and match == crosswalk[key]:
            sources[cell] = key
        elif group == "ventral_nerve_cord_intrinsic":
            intrinsic.add(cell)
            transmitters[cell] = nt
        elif group == "motor" and f"{side}_{leg}" in LEGS:
            motors[cell] = f"{side}_{leg}"
    if len(sources) != 6 or set(sources.values()) != set(crosswalk):
        raise ValueError("BANC and the balanced circuit must agree on all six identity matches.")
    first, second = [], []
    edges = pa.ipc.open_file(str(files["banc_888_edgelist_simple_v3.feather"]))
    for i in range(edges.num_record_batches):
        batch = edges.get_batch(i).select(["pre", "post", "count", "post_count"])
        for out, field, ids in [(first, "pre", sources), (second, "post", motors)]:
            selected = batch.filter(pc.is_in(batch[field], value_set=pa.array(list(ids))))
            out.extend(zip(*(col.to_pylist() for col in selected.columns)))
    if recurrent:
        # The same threshold and path membership as the static five-contact projection.
        relays = ({b for _, b, n, _ in first if n >= 5} & intrinsic
                  & {a for a, _, n, _ in second if n >= 5})
        drivers = relays | sources.keys()
        output = {b for a, b, n, _ in second if a in drivers and n >= 5}
        ids = pa.array(sorted(relays))
        contacts = []
        for i in range(edges.num_record_batches):
            batch = edges.get_batch(i).select(["pre", "post", "count", "post_count"])
            subset = batch.filter(pc.is_in(batch["pre"], value_set=ids))
            subset = subset.filter(pc.is_in(subset["post"], value_set=ids))
            contacts.extend(zip(*(col.to_pylist() for col in subset.columns)))
        contacts += [edge for edge in first if edge[1] in relays]
        contacts += [edge for edge in second if edge[0] in relays or edge[0] in sources]
        return dict(brain=circuit.data.sha256, sources=sources,
                    relays={cell: transmitters[cell] for cell in sorted(relays)},
                    motors={cell: motors[cell] for cell in sorted(output)},
                    edges=sorted(edge for edge in contacts if edge[2] >= 5))
    return manifest, circuit, crosswalk, sources, intrinsic, motors, first, second


def build(folder):
    manifest, circuit, crosswalk, sources, intrinsic, motors, first, second = _extract(folder)
    results = [project(sources, intrinsic, motors, first, second, n) for n in (5, 1, 10)]
    for item in results:
        item["weights"] = weights(item["matrix"])
    return dict(sources=sources, flywire=crosswalk, circuit_sha256=circuit.data.sha256,
                files=json.loads(manifest.read_text()), thresholds=results,
                note="Data-derived BANC directed contacts. Fractions of postsynaptic inputs, cutoffs and signed "
                     "left/right pooling are engineered. No transmitter signs, muscle action or gait phase inferred.")


def trace(result, folder):
    """Unsigned motor-pool support for each leg at each time in a balanced spiking run."""
    from digitalfly import compare
    folder = Path(folder)
    metadata = json.loads((folder / "metadata.json").read_text())
    if metadata.get("neural", {}).get("circuit_sha256") != result["circuit_sha256"]:
        raise ValueError("Choose a run on the matched balanced steering circuit.")
    channels = {}
    for cell in ("DNa01", "DNa02", "DNp09"):
        rec = compare.model_recording(folder, cell)
        if rec.units != "spikes/s":
            raise ValueError("Choose spiking dynamics for the leg projection.")
        channels[cell + "_left"], channels[cell + "_right"] = rec.left, rec.right
    matrix = result["thresholds"][0]["matrix"]
    activity = np.column_stack([channels[key] for key in matrix])
    support = activity @ np.array([[row[k] for k in LEGS] for row in matrix.values()])
    rows = [dict(time_s=float(t), **dict(zip(LEGS, values.tolist()))) for t, values in zip(rec.t, support)]
    return dict(run=folder.name, telemetry_sha256=steering.digest(folder/"telemetry.csv"), rows=rows,
                mean_support=dict(zip(LEGS, support.mean(axis=0).tolist())),
                note=result["note"] + " Leg columns are unsigned weighted input rates, not motor spikes or forces.")
