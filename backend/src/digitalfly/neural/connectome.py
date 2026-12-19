"""Connectome-constrained models on FlyWire circuits, with rate or spiking dynamics.

What each part is:
  data-derived  neurons, cell types, sides, predicted transmitters and synapse counts from
                FlyWire FAFB v783 (data/circuits/, built by scripts/build_circuit.py)
  assumed       signs: acetylcholine excitatory; GABA and glutamate inhibitory (as in Shiu et al. 2024);
                dopamine, serotonin, octopamine and unknown transmitters excluded unless switched on
  engineered    the dynamics' global gains; which populations receive the sensors, read out turning
                and (optionally) set walking speed; forward drive as a tonic term; the motor path

Rate dynamics, an Euler update every 1 ms for every neuron i:
  r_i += dt/tau × (clip(sum_j W_ij r_j + input_i, 0, 1) − r_i),  W_ij = sign(j) × synapses(j → i) × global_gain
Spiking dynamics: the leaky integrate-and-fire model and parameters of Shiu et al. 2024, stepped at 0.1 ms.
Interventions (engineered manipulations, docs/ARCHITECTURE.md): silenced neurons are clamped to rest and send nothing;
a scaled neuron sends s × its activity, to its targets and to the readout; an activated neuron's rate is clamped to the
value (rate) or it gets independent Poisson input at the value in Hz, with no refractory period (spiking).
Turning: turn = output gain × Σ_types w_type × (mean right − mean left) over the readout types (w = 1 unless
set; "mean" pooling divides by the number of types). A more active right DNa02 turns the fly right
(Rayshubskiy et al. 2025); FlyGym's HybridTurningController turns right when the left legs' amplitude exceeds
the right's. Motor: the command [forward + turn, forward − turn] passes an optional delay line and first-order
low-pass, updated every neural step (both off by default), then motor = 1.4 × clip(command, 0, 1).

Format 3 files (any animal, written by digitalfly.data.importer) carry their own species, provenance and sign rule
(a sign per transmitter or sign class, or none, with where it comes from), and may declare no body: such a circuit has
no steering readout and runs only open loop (open_loop=True, toolkit.open_loop) and in the explorer. Formats 1 and 2
load and compute exactly as before: FlyWire data, the fixed transmitter rule above, the fly body. See docs/CONNECTOMES.md.

Format 4 files are format 3 with relative weights (weights unit "relative"): real numbers above 0 between nodes that
may be brain regions, such as streamline counts or fibre densities. They have no body. Their rate dynamics divide the
weights by the spectral radius of the nonnegative matrix of the connections the model uses (engineered), so that the
global gain is the spectral radius of the coupling: below 1 the linear part is stable. Spiking dynamics and synapse
thresholds other than 1 (keep every connection) count synapses and are refused for them, by name.
"""
import hashlib
import io
import json
import math
import re
from collections import deque
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple
import numpy as np
from scipy import sparse
from digitalfly.api.models import ConnectomeParameters, Interventions, SensorState

ROOT = Path(__file__).resolve().parents[4]
CIRCUIT_DIR = ROOT / "data/circuits"
LOCAL_DIR = CIRCUIT_DIR / "local"
DEFAULT_CIRCUIT = "fafb783-dna02"
CIRCUIT_PATH = CIRCUIT_DIR / f"{DEFAULT_CIRCUIT}.json"
NAME_PATTERN = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
INPUT_SUPER_CLASS = "visual_projection"
CLASSIC_SIGNS = {"acetylcholine": 1, "gaba": -1, "glutamate": -1}
OTHER_TRANSMITTERS = ("dopamine", "serotonin", "octopamine", "unknown")
VERSIONS = (1, 2, 3, 4)
RELATIVE_VERSION = 4  # format 4: format 3 with relative (real-valued) weights, such as a region-level connectome
WEIGHT_UNITS = {  # what a circuit's edge weights are: "synapses" for formats 1 to 3, "relative" for format 4
    "synapses": "whole synapse counts",
    "relative": "relative weights: real numbers above 0 in the source's own unit (such as streamline counts or fibre "
                "densities between brain regions), not synapse counts",
}
# Rate dynamics on relative weights (engineered): W = sign × weight ÷ ρ × global gain, ρ the spectral radius of the
# nonnegative matrix of the connections the model uses, so the global gain is the coupling's spectral radius.
RELATIVE_SCALE = ("spectral radius of the nonnegative matrix of the weights of the connections the model uses (rows "
                  "postsynaptic), so that the global gain is the spectral radius of |W|; below 1 the linear part of "
                  "the rate dynamics is stable")
# Relative weights must sum to at most this, so that every sum and the spectral radius stay finite.
MAX_TOTAL_WEIGHT = 1e300
POSITION_UNIT = "mm"  # optional node positions (formats 3 and 4): millimetres in a named coordinate space
# Every coordinate lies within ±POSITION_LIMIT mm (a kilometre), so that every distance and its square stay finite.
POSITION_LIMIT = 1e6
POSITION_RANGE = "three finite numbers within ±1,000,000 mm"
TOO_LARGE = ("The relative weights sum to {total:.3g}, above {limit:.0e}, so their sums and spectral radius cannot be "
             "computed. Divide every weight by one constant: relative weights have no fixed unit, and the rate dynamics "
             "give the same result.").replace("{limit:.0e}", f"{MAX_TOTAL_WEIGHT:.0e}")
BODIES = ("fly", "none")  # format 3: the body a circuit's readout drives; "none" runs open loop only
SIGN_BASES = {  # format 3: where a file's sign rule comes from, and the label its signs carry
    "transmitter": "assumed from the transmitter of the presynaptic neuron",
    "source": "given by the source table (data-derived sign classes)",
    "none": "unknown: the source gives no transmitter or sign",
}
REQUIRED_PROVENANCE = ("dataset", "release", "specimen", "license", "coverage", "citations", "sources")
MOTOR_SCALE = 1.4  # Same descending-to-amplitude scale as the engineered model.
TRACE_TYPES = 5
DISPLAY_TYPES = 1500  # larger circuits show the types nearest the readout in the circuit view
# Shiu et al. 2024 (Methods and model.py): leaky integrate-and-fire neurons with alpha synapses.
LIF = {"v_rest_mv": -52.0, "v_reset_mv": -52.0, "v_threshold_mv": -45.0, "tau_membrane_ms": 20.0,
       "tau_synapse_ms": 5.0, "refractory_ms": 2.2, "delay_ms": 1.8, "poisson_scale": 250, "dt_ms": 0.1}


def circuit_path(name: str) -> Path:
    """Committed circuits first, then local ones; only plain files inside the two folders."""
    if not NAME_PATTERN.fullmatch(name) or name == "local" or name.endswith(".flyvis"):
        raise ValueError(f"{name!r} is not a valid circuit name.")
    for folder in (CIRCUIT_DIR, LOCAL_DIR):
        for suffix in (".json", ".npz"):
            path = folder / f"{name}{suffix}"
            if path.is_file() and not path.is_symlink():
                return path
    raise FileNotFoundError(f"There is no circuit named {name}. Build it with scripts/build_circuit.py.")


def _read(path: Path):
    raw = path.read_bytes()
    if path.suffix == ".npz":
        with np.load(io.BytesIO(raw), allow_pickle=False) as archive:
            arrays = {key: archive[key] for key in archive.files}
        header = json.loads(str(arrays.pop("header")))
        neurons = {key.removeprefix("neuron_"): value for key, value in arrays.items() if key.startswith("neuron_")}
        neurons["id"] = arrays["neuron_id"]
        edges = {"pre": arrays["edge_pre"], "post": arrays["edge_post"], "synapses": arrays["edge_synapses"]}
        return raw, header, neurons, edges
    data = json.loads(raw)
    return raw, data, data["neurons"], data["edges"]


def _describe(path: Path, raw: bytes, header: dict) -> dict:
    """What the circuit list shows, from the file's header alone."""
    prov = header["provenance"]
    build, counts = prov.get("build", {}), prov.get("counts", {})
    if header["version"] == 1:
        seeds, readout = ["DNa02"], ["DNa02"]
    else:
        seeds, readout = [s["seed"] for s in prov.get("seeds", [])], header["defaults"]["readout_types"]
    extra = {}
    if header["version"] >= 3:  # only format 3 adds keys, so older circuits list exactly as before
        defaults = header["defaults"]
        extra = {"species": header.get("species"), "body": defaults.get("body", "fly"),
                 "dataset": prov.get("dataset"), "release": prov.get("release"),
                 "sign_rule": (header.get("sign_rule") or {}).get("basis"),
                 # What the app offers as defaults for experiments: the default input (a super class or cell types,
                 # or null) and the recipe's suggested parameters (engineered, null when it suggests none).
                 "default_input": defaults.get("input"),
                 "suggested_parameters": defaults.get("suggested_parameters"),
                 "suggested_label": defaults.get("suggested_label")}
    if header["version"] >= RELATIVE_VERSION:  # only format 4 adds this key: what its weights are
        extra["weights"] = header.get("weights")
    if header["version"] >= 3 and isinstance(header.get("positions"), dict):  # only files with node positions
        extra["positions"] = {k: header["positions"].get(k) for k in ("unit", "space")}
    # Copies that are not measured wiring say so, and of what (only they add these keys): edited brains
    # (digitalfly.edits) and shuffled-wiring draws (digitalfly.nulls).
    if isinstance(prov.get("edit"), dict):
        extra["edited"] = edit_summary(prov["edit"])
    if isinstance(prov.get("fit"), dict):  # a fitted brain (digitalfly.fit): what was fitted, and how to run it as fitted
        extra["fitted"] = fit_summary(prov["fit"])
    if isinstance(prov.get("null_draw"), dict):
        null = prov["null_draw"]
        extra["null_draw"] = {"parent": (null.get("parent") or {}).get("name"), "family": null.get("family"),
                              "seed": null.get("seed")}
    return {"name": path.stem, "title": header["name"], "committed": path.parent == CIRCUIT_DIR,
            "format": path.suffix[1:], "version": header["version"], "neurons": counts.get("neurons"),
            "connections": counts.get("connections"), "cell_types": counts.get("cell_types"),
            "seeds": seeds, "readout_types": readout,
            "build": {**{k: build.get(k) for k in ["synapse_threshold", "hops", "neuron_cap", "whole_brain", "seeds"]},
                      "balance_sides": bool(build.get("balance_sides"))},  # absent before v0.6 and in unbalanced builds
            "coverage": prov.get("coverage"), "license": prov.get("license"), "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(), **extra}


@lru_cache(maxsize=64)
def _info(path: str, mtime_ns: int) -> dict:
    path = Path(path)
    raw = path.read_bytes()
    if path.suffix == ".npz":
        with np.load(io.BytesIO(raw), allow_pickle=False) as archive:
            header = json.loads(str(archive["header"]))
    else:
        header = json.loads(raw)
    if header.get("format") != "digitalfly-circuit" or header.get("version") not in VERSIONS:
        raise ValueError(f"{path.name} is not a Connectarium circuit file.")
    return _describe(path, raw, header)


def edit_summary(block: dict) -> dict:
    """What the circuit list says of an edited copy (digitalfly.edits): its parent, the measured circuit it descends
    from, how many operations made it and whether it has invented connections."""
    chain = block.get("chain") or []
    parent = block.get("parent") or {}
    return {"parent": parent.get("name"), "parent_sha256": parent.get("sha256"),
            "root": (chain[0] or {}).get("name") if chain else parent.get("name"),
            "operations": len(block.get("operations") or []),
            "chain_operations": sum(len(c.get("operations") or []) for c in chain) + len(block.get("operations") or []),
            "invented_connections": int(block.get("invented_connections") or 0),
            "rewired": any((c or {}).get("kind") == "null draw" for c in chain),
            "text": list(block.get("text") or [])[:20], "label": block.get("label")}


def fit_summary(block: dict) -> dict:
    """What the circuit list says of a fitted brain (digitalfly.fit): its fitted gains (its suggested parameters),
    its standing output multipliers, its settings and errors, and the wiring test's verdict."""
    wiring = block.get("wiring_test") or {}
    return {"parameters": dict(block.get("parameters") or {}), "standing": list(block.get("standing") or []),
            "settings": [{k: s.get(k) for k in ("kind", "part", "fitted", "sign", "verdict")}
                         for s in block.get("settings") or []],
            "errors": block.get("errors"), "report": block.get("report"), "label": block.get("label"),
            "wiring": (wiring.get("verdict") or {}).get("text"), "warnings": list(block.get("warnings") or [])[:8]}


FITTED_PARENT = ("Its parent was a fitted brain. The fitted gains and output multipliers were not carried over, because "
                 "they were fitted to the parent's wiring, and the parent's errors and wiring test are not this copy's. "
                 "The signs the fit set stay, labelled as set by a fit on the parent's wiring.")


def unfit_header(header: dict, data) -> dict | None:
    """Turn a copy of a fitted brain's header (an edit or a shuffled draw of it) into a header that is not a fitted
    brain: drop the fit record, put back the suggested parameters the brain had before it was fitted (none when the
    record does not keep them), and return what the copy records of its fitted parent. None for any other parent,
    whose header is left exactly as it is."""
    provenance = header.get("provenance") or {}
    block = provenance.pop("fit", None)
    if not isinstance(block, dict):
        return None
    defaults = header.get("defaults")
    if isinstance(defaults, dict):
        before = block.get("parent_suggested") or {}
        if before.get("parameters"):
            defaults["suggested_parameters"] = dict(before["parameters"])
            defaults["suggested_label"] = before.get("label")
            if defaults["suggested_label"] is None:
                defaults.pop("suggested_label")
        else:
            defaults.pop("suggested_parameters", None)
            defaults.pop("suggested_label", None)
    return {"name": data.key, "sha256": data.sha256, "report": block.get("report"), "text": FITTED_PARENT}


FIT_STATES = {
    "as fitted": ("Run as fitted, with its fitted signs, gains and output multipliers.",
                  "fitted: signs, gains and output multipliers chosen by a fit to targets, all applied; not measured"),
    "fitted gains without the fitted multipliers": (
        "Not run as fitted. It ran with its fitted signs and gains but without its fitted output multipliers.",
        "fitted: signs and gains chosen by a fit to targets; the fitted output multipliers were not applied; not "
        "measured"),
    "fitted signs only": (
        "Not run as fitted. It ran with its fitted signs only: the gains are the ones this run set, not the fitted "
        "ones{multipliers}.",
        "fitted: signs chosen by a fit to targets; the gains are not the fitted ones{multipliers}; not measured"),
    "fitted signs and multipliers, other gains": (
        "Not run as fitted. It ran with its fitted signs and output multipliers, with gains other than the fitted "
        "ones.", "fitted: signs and output multipliers chosen by a fit to targets; the gains are not the fitted ones; "
                     "not measured"),
}


def gains_fitted(parameters: dict) -> dict:
    return {k: v for k, v in parameters.items() if k in ("global_gain", "input_gain")}


def fit_state(data, parameters, standing=()) -> dict | None:
    """Which of a fitted brain's states a run is in: "as fitted" (its fitted parameters and output multipliers),
    its fitted gains without the multipliers, its fitted signs only, or its signs and multipliers with other gains.
    The signs are in the file, so every run has them. None for any brain that is not a fitted brain."""
    block = _fitted(data)
    if block is None:
        return None
    fitted = dict(block.get("parameters") or {})
    dumped = parameters.model_dump(mode="json")
    gains = all(dumped.get(k) == v for k, v in fitted.items())
    want = sorted((s["name"], s.get("side", "both"), float(s["value"])) for s in block.get("standing") or [])
    got = sorted((s.name, s.side, float(s.value)) if hasattr(s, "name") else
                 (s["name"], s.get("side", "both"), float(s["value"])) for s in standing or [])
    if gains and got == want:
        state = "as fitted"
    elif gains and not got:
        state = "fitted gains without the fitted multipliers"
    elif not got:
        state = "fitted signs only"
    else:
        state = "fitted signs and multipliers, other gains"
    extra = ", and its fitted output multipliers were not applied" if want and not got else ""
    text, label = (t.replace("{multipliers}", extra) for t in FIT_STATES[state])
    if state == "as fitted":  # name only what this brain had fitted
        kinds = {x.get("kind") for x in block.get("settings") or [] if x.get("verdict") != "unseen"}
        what = [w for w, on in (("signs", "sign" in kinds), ("gains", bool(gains_fitted(fitted))),
                                ("output multipliers", bool(want))) if on]
        joined = what[0] if len(what) == 1 else ", ".join(what[:-1]) + " and " + what[-1] if what else "settings"
        text = f"Run as fitted, with its fitted {joined}."
        label = f"fitted: {joined} chosen by a fit to targets, all applied; not measured"
    return {"state": state, "text": text, "label": label, "has_multipliers": bool(want)}


def _fitted(data) -> dict | None:
    fit = getattr(data, "provenance", {}).get("fit")
    return fit if isinstance(fit, dict) else None


def classic_fly(data) -> bool:
    """Format 1 and 2 FlyWire circuits, and their edited copies written as format 3 (digitalfly.edits), which keep
    format 2's input population, unit names and sign texts."""
    return data.version < 3 or getattr(data, "classic_fly", False)


def _whole(values, field: str, size: int | None = None) -> np.ndarray:
    """A list of whole numbers, each an index below `size` when given, or a ValueError naming the field."""
    array = np.asarray(values)
    if array.ndim != 1 or (array.size and array.dtype.kind not in "iu"):
        raise ValueError(f"Circuit field {field} must be a list of whole numbers.")
    if size is not None and array.size and (array.min() < 0 or array.max() >= size):
        bad = int(array[(array < 0) | (array >= size)][0])
        raise ValueError(f"Circuit field {field} has index {bad}, outside the {size} entries it refers to.")
    return array.astype(np.int64)


def _sign_rule(rule, transmitters: list[str]) -> dict:
    """A format-3 sign rule, checked: a basis, a text and a sign (+1, −1, 0, or null for "other") for every name."""
    if not isinstance(rule, dict) or not isinstance(rule.get("basis"), str) or rule["basis"] not in SIGN_BASES \
            or not isinstance(rule.get("signs"), dict):
        raise ValueError(f"A format-3 circuit needs a sign_rule with a basis ({', '.join(SIGN_BASES)}) and signs.")
    bad = {k: v for k, v in rule["signs"].items() if v not in (1, -1, 0, None) or isinstance(v, bool)}
    if bad:
        raise ValueError(f"Sign rule values must be 1, -1, 0 or null: {bad}.")
    missing = [t for t in transmitters if t not in rule["signs"]]
    if missing:
        raise ValueError(f"The sign rule gives no sign for {', '.join(map(str, missing))}.")
    return rule


class CircuitData:
    """One circuit file (format 1, 2 or 3, JSON or NumPy), validated once and shared by every model."""

    def __init__(self, path: Path):
        try:
            self._load(path)
        except KeyError as exc:  # a hand-made or truncated file: a validation error, not a crash
            raise ValueError(f"{path.name} lacks the circuit field {exc}.") from exc
        except (TypeError, AttributeError, IndexError) as exc:  # a field of the wrong kind (a list for a table, say)
            raise ValueError(f"{path.name} is not a valid circuit file: {type(exc).__name__}: {exc}.") from exc

    def _load(self, path: Path):
        raw, header, neurons, edges = _read(path)
        if header.get("format") != "digitalfly-circuit" or header.get("version") not in VERSIONS:
            raise ValueError(f"{path.name} is not a Connectarium circuit file.")
        self.path = path
        self.info = _describe(path, raw, header)
        self.sha256 = self.info["sha256"]
        self.bytes = len(raw)
        self.version = header["version"]
        self.name = header["name"]
        self.key = path.stem
        self.provenance = header["provenance"]
        # An edited copy's record (digitalfly.edits), or None for every other circuit.
        self.edit = self.provenance.get("edit") if isinstance(self.provenance.get("edit"), dict) else None
        # An edited copy of a format 1 or 2 fly circuit, written as format 3, that keeps format 2's wording.
        self.classic_fly = isinstance(header.get("classic_fly"), dict)
        lookups = header["lookups"]
        self.ids = [str(i) for i in np.asarray(neurons["id"]).tolist()]
        n = len(self.ids)
        if len(set(self.ids)) != n:
            raise ValueError("Circuit neuron IDs must be unique.")
        for key in ["cell_type", "super_class", "cell_class", "transmitter", "side", "hop"]:
            if len(neurons[key]) != n:
                raise ValueError(f"Circuit field {key} has {len(neurons[key])} entries for {n} neurons.")
        # Every lookup column must index its table: an out-of-range or negative index would otherwise wrap or crash later.
        column = {key: _whole(neurons[key], key, len(lookups[key]))
                  for key in ["cell_type", "super_class", "cell_class", "transmitter", "side"]}
        self.type_names = list(lookups["cell_type"])
        self.type_index = column["cell_type"]
        self.super_class = np.asarray(lookups["super_class"], dtype=object)[column["super_class"]]
        self.cell_class = np.asarray(lookups["cell_class"], dtype=object)[column["cell_class"]]
        self.transmitter = np.asarray(lookups["transmitter"], dtype=object)[column["transmitter"]]
        self.side = np.asarray(lookups["side"], dtype=object)[column["side"]]
        self.hop = _whole(neurons["hop"], "hop")
        self.pre = _whole(edges["pre"], "edge pre", n)
        self.post = _whole(edges["post"], "edge post", n)
        self.synapses = np.asarray(edges["synapses"], dtype=np.float64)
        if self.synapses.ndim != 1 or not (len(self.pre) == len(self.post) == len(self.synapses)):
            raise ValueError("Circuit edge arrays differ in length.")
        if self.version >= RELATIVE_VERSION:  # relative weights: any finite real number above 0
            if not np.isfinite(self.synapses).all() or (self.synapses <= 0).any():
                raise ValueError("Circuit weights must be finite numbers above 0.")
            if not self.synapses.sum() <= MAX_TOTAL_WEIGHT:
                raise ValueError(TOO_LARGE.format(total=float(self.synapses.sum())))
        elif not np.isfinite(self.synapses).all() or (self.synapses < 1).any():
            raise ValueError("Circuit synapse counts must be positive." + (
                " Relative weights (such as a region-level connectome) are circuit format 4." if self.version == 3 else ""))
        # Formats 1 and 2 are FlyWire v783 circuits for the fly body, with the fixed transmitter rule (sign_rule None).
        self.species, self.sign_rule, self.body = "Drosophila melanogaster", None, "fly"
        self.weight_unit, self.weight_info = "synapses", None  # formats 1 to 3 count synapses
        self.positions, self.position_info = None, None  # optional node positions (format 3 and 4 only)
        if self.version >= 3:
            self._load_v3(header, lookups)
            self._load_positions(header, neurons, n)
        elif self.version == 1:  # v0.3 files describe one DNa02 pair
            dna02 = self.provenance["dna02"]
            self.seeds = [{"seed": "DNa02", "cell_types": ["DNa02"], "left": [dna02["left"]],
                           "right": [dna02["right"]], "other": []}]
            self.defaults = {"readout_types": ["DNa02"], "input": INPUT_SUPER_CLASS}
        elif self.version == 2:
            self.seeds = self.provenance["seeds"]
            self.defaults = header["defaults"]
        self.type_counts = np.bincount(self.type_index, minlength=len(self.type_names))
        order = np.argsort(self.type_index, kind="stable")
        bounds = np.searchsorted(self.type_index[order], np.arange(len(self.type_names) + 1))
        self.type_members = {name: order[bounds[i]:bounds[i + 1]] for i, name in enumerate(self.type_names)}
        threshold = self.provenance.get("build", {}).get("synapse_threshold", 5)
        self.build_threshold = None if threshold is None and self.weight_unit == "relative" else int(threshold)

    def _load_v3(self, header, lookups):
        """Format 3: any animal. Species, the required provenance, a sign rule and defaults that may declare no body.
        Format 4: the same, with relative weights that its header declares, and no body."""
        missing = [k for k in REQUIRED_PROVENANCE if k not in self.provenance]
        if missing:
            raise ValueError(f"A format-{self.version} circuit's provenance needs {', '.join(missing)}.")
        if any(not isinstance(s, dict) or not s.get("sha256") for s in self.provenance["sources"]):
            raise ValueError(f"Every source in a format-{self.version} circuit's provenance needs its SHA-256.")
        self.species = str(header["species"])
        self.sign_rule = _sign_rule(header["sign_rule"], list(lookups["transmitter"]))
        weights = header.get("weights")
        unit = weights.get("unit") if isinstance(weights, dict) else None
        if self.version == 3:
            if unit not in (None, "synapses"):
                raise ValueError(f"A format-3 circuit holds synapse counts, and this one declares weights in "
                                 f"{unit!r}. Relative weights (such as a region-level connectome) are circuit format 4.")
            # Whole synapse counts only: thresholds, the explorer and the spiking weights all count synapses.
            if (self.synapses != np.round(self.synapses)).any():
                raise ValueError("Format-3 weights must be whole synapse counts of at least 1. Relative weights (such "
                                 "as a region-level connectome) are circuit format 4, which declares them in its header.")
        else:
            if unit != "relative" or not isinstance(weights.get("quantity"), str) or not weights["quantity"].strip():
                raise ValueError('A format-4 circuit declares relative weights: a weights block with "unit": "relative" '
                                 'and a "quantity" saying what each weight is.')
            self.weight_unit, self.weight_info = "relative", dict(weights)
        self.defaults = dict(header["defaults"])
        self.body = self.defaults.get("body", "fly")
        if self.body not in BODIES:
            raise ValueError(f"Circuit body must be one of {', '.join(BODIES)}, not {self.body!r}.")
        if self.weight_unit == "relative" and self.body != "none":
            raise ValueError("A circuit with relative weights has no body: the fly body's readout and gains were set "
                             "for synapse counts. Its defaults.body must be \"none\".")
        readout = self.defaults.get("readout_types")
        if not isinstance(readout, list) or (self.body == "none" and readout):
            raise ValueError("A circuit without a body has no steering readout: its readout_types must be [].")
        unknown = [t for t in readout if t not in lookups["cell_type"]]
        spec = self.defaults.get("input")
        if spec is not None:
            if not isinstance(spec, dict) or len(spec) != 1 or not ({"super_class", "cell_types"} & set(spec)):
                raise ValueError('A default input is {"super_class": name} or {"cell_types": [names]}.')
            unknown += [t for t in spec.get("cell_types", []) if t not in lookups["cell_type"]]
        if unknown:
            raise ValueError(f"Circuit defaults name cell types it lacks: {', '.join(unknown)}.")
        self.seeds = self.provenance.get("seeds", [])

    def _load_positions(self, header, neurons, n: int):
        """Optional node positions (formats 3 and 4): a `positions` block in the header naming the unit (millimetres)
        and the coordinate space, and a position per node (neurons.position, n × 3). Only the shuffled-wiring families
        that keep geometry read them; every other part of Connectarium ignores them."""
        block, values = header.get("positions"), neurons.get("position")
        if block is None and values is None:
            return
        if not isinstance(block, dict) or block.get("unit") != POSITION_UNIT or not isinstance(block.get("space"), str) \
                or not block["space"].strip():
            raise ValueError('Node positions need a positions block in the header with "unit": "mm" and a "space" '
                             "naming the coordinate space.")
        if values is None:
            raise ValueError("The header declares node positions and the file holds none (neurons.position).")
        try:
            array = np.asarray(values)
            array = array.astype(np.float64) if array.dtype.kind in "iuf" else None
        except ValueError:  # rows of different lengths
            array = None
        if array is None or array.shape != (n, 3) or not np.isfinite(array).all():
            raise ValueError(f"Node positions must be {n} rows of three finite numbers (x, y, z in mm).")
        if (np.abs(array) > POSITION_LIMIT).any():
            raise ValueError(f"Node positions must be {POSITION_RANGE} (x, y, z), so that every distance can be computed.")
        self.positions, self.position_info = array, dict(block)

    def members(self, cell_type: str, side: str | None = None) -> np.ndarray:
        if cell_type not in self.type_members:
            raise ValueError(f"{cell_type} is not a cell type in the {self.key} circuit.")
        members = self.type_members[cell_type]
        return members if side is None else members[self.side[members] == side]

    def summary(self) -> dict:
        return {**self.info, "neurons": len(self.ids), "connections": int(len(self.synapses)),
                "cell_types": len(self.type_names)}


@lru_cache(maxsize=3)
def _load(path: str, mtime_ns: int) -> CircuitData:
    return CircuitData(Path(path))


def load_circuit(circuit: str | Path = DEFAULT_CIRCUIT) -> CircuitData:
    path = circuit if isinstance(circuit, Path) else circuit_path(circuit)
    if not path.is_file():
        raise FileNotFoundError("The connectome circuit file is missing. Rebuild it with scripts/build_circuit.py.")
    return _load(str(path), path.stat().st_mtime_ns)


def list_circuits() -> list[dict]:
    """Every circuit the app can load by name: committed ones, then locally built ones."""
    result, seen = [], set()
    for folder in (CIRCUIT_DIR, LOCAL_DIR):
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if path.suffix in {".json", ".npz"} and NAME_PATTERN.fullmatch(path.stem) and path.name != "downloads.json" \
                    and path.stem != "local" and not path.stem.endswith(".flyvis") and path.stem not in seen \
                    and path.is_file() and not path.is_symlink():
                seen.add(path.stem)
                try:
                    result.append(_info(str(path), path.stat().st_mtime_ns))
                except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
                    # One malformed file, whatever is wrong with it, is listed with its error and never hides the rest.
                    result.append({"name": path.stem, "error": f"{type(exc).__name__}: {exc}"})
    return result


def bridge_path(data: "CircuitData") -> Path:
    """Where a circuit's FlyVis bridge lives: next to the circuit file (scripts/build_circuit.py flyvis-bridge)."""
    return data.path.with_name(f"{data.path.stem}.flyvis.json")


@lru_cache(maxsize=4)
def _bridge(path: str, mtime_ns: int, circuit_sha256: str, n: int):
    raw = json.loads(Path(path).read_text())
    if raw.get("format") != "digitalfly-flyvis-bridge" or raw.get("circuit_sha256") != circuit_sha256:
        raise ValueError(f"{Path(path).name} does not belong to this version of the circuit; rebuild it.")
    e = raw["entries"]
    columns = np.asarray(e["eye"], dtype=np.int64) * len(raw["flyvis"]["types"]) + np.asarray(e["type"], dtype=np.int64)
    matrix = sparse.csr_matrix((np.asarray(e["weight"], dtype=np.float64), (np.asarray(raw["neurons"])[e["neuron"]], columns)),
                               shape=(n, 2 * len(raw["flyvis"]["types"])))
    return matrix, raw["flyvis"]["types"]


def load_bridge(data: "CircuitData"):
    """(sparse weights from FlyVis eye × type responses to neurons, FlyVis type names) for a circuit."""
    path = bridge_path(data)
    if not path.is_file():
        raise FileNotFoundError(f"The {data.key} circuit has no FlyVis bridge. Build it with: "
                                f"backend/.venv/bin/python scripts/build_circuit.py flyvis-bridge --circuit {data.key}")
    return _bridge(str(path), path.stat().st_mtime_ns, data.sha256, len(data.ids))


def known_cell_types(circuit: str = DEFAULT_CIRCUIT) -> set[str]:
    return set(load_circuit(circuit).type_names)


def sign_table(data, other_transmitters: str) -> dict:
    """Sign per transmitter name: the file's rule (format 3), where null means "other" (0 when excluded, +1 when
    `other_transmitters` is "excitatory"), or the fixed fly rule of formats 1 and 2 for the names it knows."""
    other = 1 if other_transmitters == "excitatory" else 0
    rule = getattr(data, "sign_rule", None)
    if rule is None:
        return {nt: CLASSIC_SIGNS.get(nt, other) for nt in dict.fromkeys(data.transmitter.tolist())}
    return {name: other if sign is None else sign for name, sign in rule["signs"].items()}


def transmitter_signs(data: CircuitData, other_transmitters: str) -> np.ndarray:
    other = 1 if other_transmitters == "excitatory" else 0
    if getattr(data, "sign_rule", None) is None:  # formats 1 and 2: the fixed fly rule, as always
        return np.array([CLASSIC_SIGNS.get(nt, other) for nt in data.transmitter], dtype=np.float64)
    table = sign_table(data, other_transmitters)
    return np.array([table[nt] for nt in data.transmitter], dtype=np.float64)


def relative_weights(data) -> bool:
    """Whether a circuit's weights are relative (format 4) rather than synapse counts."""
    return getattr(data, "weight_unit", "synapses") == "relative"


def relative_text(data, what: str) -> str:
    quantity = (getattr(data, "weight_info", None) or {}).get("quantity", "relative weights")
    return (f"The {data.key} circuit's weights are relative ({quantity}), not synapse counts, so {what}")


def check_weights(data, dynamics: str | None = None, threshold: int | None = None):
    """Raise ValueError when settings that count synapses meet a circuit with relative weights: spiking dynamics (each
    synapse adds w_syn) and any synapse threshold but 1, which keeps every connection. Nothing for synapse counts."""
    if not relative_weights(data):
        return
    if dynamics == "spiking":
        raise ValueError(relative_text(data, "spiking dynamics cannot run on it: the spiking model of Shiu et al. 2024 "
                                             "adds a fixed voltage per synapse. Use rate dynamics."))
    if threshold is not None and int(threshold) != 1:
        raise ValueError(relative_text(data, f"a synapse threshold of {threshold} has no meaning for it. Set "
                                             "synapse_threshold to 1, which keeps every connection."))


def kept(data, threshold: int) -> np.ndarray:
    """The connections a synapse threshold keeps: at least `threshold` synapses, or every connection of a circuit with
    relative weights (whose threshold must be 1, check_weights)."""
    if relative_weights(data):
        check_weights(data, threshold=threshold)
        return np.ones(len(data.synapses), dtype=bool)
    return data.synapses >= threshold


PERRON = {"tolerance": 1e-13, "max_iterations": 200_000, "dense_fallback_rows": 2000}


def perron_root(matrix) -> dict:
    """The spectral radius ρ of a square nonnegative sparse matrix, computed so that it cannot depend on the number of
    BLAS threads: only SciPy's serial sparse products and elementwise NumPy arithmetic, in a fixed order.

    ρ is the largest spectral radius of the matrix's strongly connected components (the eigenvalues of a reducible
    matrix are those of its components). A component of one node contributes its self-connection, so a matrix with no
    component of two or more nodes and no self-connection has no cycle and ρ = 0 exactly. Each larger component is
    irreducible: power iteration on A + sI (s its largest row sum, which makes it aperiodic) from a vector of ones
    converges, and the Collatz-Wielandt bounds min (Ax)_i / x_i ≤ ρ ≤ max (Ax)_i / x_i hold at every step. It stops
    when they agree to PERRON["tolerance"] (relative) and returns their midpoint. When they do not converge within
    PERRON["max_iterations"], a component of at most PERRON["dense_fallback_rows"] rows uses dense eigenvalues (whose
    last bits can depend on the thread count, which the result says) and a larger one returns the midpoint with the
    width of the bounds. The result says which happened."""
    from scipy.sparse import csgraph
    m = sparse.csr_matrix(matrix, dtype=np.float64)
    m.sum_duplicates()
    m.eliminate_zeros()
    if not m.nnz:
        return {"value": 0., "cycles": False, "method": "no connection", "iterations": 0, "relative_bound": 0.}
    count, label = csgraph.connected_components(m, directed=True, connection="strong")
    sizes = np.bincount(label, minlength=count)
    diag = m.diagonal()
    value, method, iterations, bound = float(diag.max(initial=0.)), "the largest self-connection", 0, 0.
    cycles = bool((sizes > 1).any() or (diag > 0).any())
    for c in np.flatnonzero(sizes > 1):
        members = np.flatnonzero(label == c)
        block = m[members][:, members].tocsr()
        shift = float(np.asarray(block.sum(axis=1)).max())
        x = np.ones(members.size)
        low = high = 0.
        for step in range(PERRON["max_iterations"]):
            y = block @ x + shift * x
            ratio = y / x
            low, high = float(ratio.min()) - shift, float(ratio.max()) - shift
            x = y / y.max()
            if high - low <= PERRON["tolerance"] * high or not (x > 0).all():
                break
        iterations = max(iterations, step + 1)
        width = (high - low) / high if high > 0 else 0.
        if np.isfinite(low) and np.isfinite(high) and (x > 0).all() and width <= PERRON["tolerance"]:
            root, how = (low + high) / 2, "power iteration with Collatz-Wielandt bounds"
        elif members.size <= PERRON["dense_fallback_rows"]:
            root = float(np.abs(np.linalg.eigvals(block.toarray())).max())
            how, width = ("dense eigenvalues, since the power iteration did not converge (the last bits can depend "
                          "on the number of BLAS threads)"), 0.
        else:
            root, how = (low + high) / 2, "power iteration that did not converge: the midpoint of its bounds"
        bound = max(bound, width)
        if root >= value:
            value, method = root, how
    return {"value": value, "cycles": cycles, "method": method, "iterations": iterations, "relative_bound": bound}


def spectral_radius(matrix) -> float:
    """The spectral radius of a square nonnegative sparse matrix (perron_root)."""
    return perron_root(matrix)["value"]


def relative_scale(data, active: np.ndarray) -> dict:
    """What the rate dynamics divide relative weights by (engineered): the spectral radius ρ of the nonnegative matrix
    of the active connections' weights (perron_root, which no thread or worker count changes), so that the global gain
    is the spectral radius of |W|. A matrix with no cycle has ρ = 0, and its weights are divided by their largest
    in-strength instead (the rule says so)."""
    n = len(data.ids)
    matrix = sparse.csr_matrix((data.synapses[active], (data.post[active], data.pre[active])), shape=(n, n))
    matrix.sum_duplicates()
    root = perron_root(matrix)
    if root["cycles"] and root["value"] > 0:
        return {"rule": "spectral radius", "value": root["value"], "text": RELATIVE_SCALE,
                "method": root["method"], "iterations": root["iterations"], "relative_bound": root["relative_bound"]}
    strength = float(np.asarray(matrix.sum(axis=1)).max(initial=0)) if matrix.nnz else 0.
    if strength > 0:
        return {"rule": "largest in-strength", "value": strength,
                "text": "largest in-strength of the active connections (their matrix has no cycle, so its spectral "
                        "radius is 0): the global gain bounds every node's summed input weight"}
    return {"rule": "none", "value": 1., "text": "no active connection, so nothing to scale"}


def _edited(data) -> dict | None:
    return getattr(data, "edit", None)


def _edited_ops(data, *kinds) -> int:
    edit = _edited(data)
    chain = [*(c.get("operations") or [] for c in edit.get("chain") or []), edit.get("operations") or []] if edit else []
    return sum(1 for ops in chain for op in ops if op.get("op") in kinds)


def weights_label(data) -> str:
    """What the weights are, for labels. An edited copy whose weights were scaled or added says so."""
    edited = _edited_ops(data, "scale", "add") if _edited(data) else 0
    tail = "; some scaled or invented by an edit (what-if)" if edited else ""
    if not relative_weights(data):
        return "data-derived synapse counts" + tail if not edited else f"edited: synapse counts{tail}"
    text = f"relative weights ({data.weight_info['quantity']}), not synapse counts"
    return f"edited: {text}{tail}" if edited else f"data-derived {text}"


def describe_signs(data, other_transmitters: str) -> dict:
    """The sign rule in words, for descriptions and exports: the fly rule's text for formats 1 and 2 (unchanged), the
    file's own rule for format 3."""
    rule = getattr(data, "sign_rule", None)
    if rule is None or getattr(data, "classic_fly", False):
        out = {"acetylcholine": "+1 (assumed)", "gaba": "-1 (assumed)", "glutamate": "-1 (assumed)",
               "dopamine, serotonin, octopamine, unknown": "excluded (assumed)" if other_transmitters == "excluded"
               else "+1 (assumed, Shiu et al. 2024 convention)"}
        for name, entry in ((rule or {}).get("edited") or {}).items():  # an edited fly copy: its edited signs too
            sign = rule["signs"].get(name, entry.get("sign"))
            said = ("excluded (no sign)" if other_transmitters == "excluded" else "+1 (other_transmitters is "
                    "excitatory)") if sign is None else {1: "+1", -1: "-1", 0: "0 (excluded)"}[sign]
            out[name] = f"{said} (edited: set by an edit, a what-if)"
        return out
    label = "data-derived, as the source gives it" if rule["basis"] == "source" else "assumed"
    out = {}
    for name, sign in rule["signs"].items():
        if sign is None:
            out[name] = ("excluded (no sign: other_transmitters is excluded)" if other_transmitters == "excluded"
                         else "+1 (assumed: other_transmitters is excitatory)")
        else:
            out[name] = {1: "+1", -1: "-1", 0: "0 (excluded)"}[sign] + f" ({label})"
    return {**out, "rule": f"{SIGN_BASES[rule['basis']]}. {rule.get('text', '')}".strip()}


def signs_label(data) -> str:
    rule = getattr(data, "sign_rule", None)
    if rule is None:
        return "assumed"
    text = {"transmitter": "assumed from transmitters (the file's rule)", "source": "data-derived sign classes",
            "none": "assumed: the source gives no signs"}[rule["basis"]]
    if getattr(data, "classic_fly", False) and not rule.get("edited"):
        return "assumed"  # an edited fly copy whose signs were not edited reads as its format-2 parent
    if _edited(data) and rule.get("edited") and _fitted(data):  # a fitted brain: signs set by a fit to targets
        names = sorted({v.get("base", k) for k, v in rule["edited"].items()})
        return f"fitted: {text.split(':')[0]}, and set by a fit to targets for some neurons (what-if, not measured; " \
               f"transmitters {', '.join(names[:5])})"
    if _edited(data) and rule.get("edited"):  # an edited copy whose signs were set by an edit
        names = sorted({v.get("base", k) for k, v in rule["edited"].items()})
        by_fit = [k for k in rule["edited"] if k.endswith("by a fit)")]
        if by_fit:  # an edit or a draw of a fitted brain: those signs came from the fit, on the parent's wiring
            how = ("set by a fit on the wiring of a fitted brain before it" if len(by_fit) == len(rule["edited"]) else
                   "set by an edit, or set by a fit on the wiring of a fitted brain before it,")
            return f"edited: {text.split(':')[0]}, and {how} for some neurons (what-if, not measured; transmitters " \
                   f"{', '.join(names[:5])})"
        return f"edited: {text.split(':')[0]}, and set by an edit for some neurons (what-if; transmitters " \
               f"{', '.join(names[:5])})"
    return text


def structure_label(data) -> str:
    """Where the wiring comes from, for labels: FlyWire v783 for formats 1 and 2, the file's dataset for format 3.
    An edited copy (digitalfly.edits) says it is one, of what, and that it is not measured wiring."""
    edit = _edited(data)
    if edit:
        chain = edit.get("chain") or [{}]
        root = chain[0] or {}
        n = _edited_ops(data, "cut", "scale", "remove", "sign", "add")
        invented = "; includes invented connections" if int(edit.get("invented_connections") or 0) \
            or _edited_ops(data, "add") else ""
        null = data.provenance.get("null_draw")
        if isinstance(null, dict):  # a shuffled-wiring draw of an edited brain: both facts
            return (f"edited and rewired: a shuffled-wiring draw ({null.get('family')}) of "
                    f"{(null.get('parent') or {}).get('name', 'an edited brain')}, a what-if copy of "
                    f"{root.get('name', 'measured wiring')} changed by {n} {'edit' if n == 1 else 'edits'}; not "
                    f"measured wiring{invented}")
        rewired = any((c or {}).get("kind") == "null draw" for c in chain)
        if _fitted(data) and not _edited_ops(data, "cut", "scale", "remove", "add") and not rewired:
            signs = _edited_ops(data, "sign")
            return (f"fitted: a what-if copy of {root.get('name', 'its parent')} whose free settings were fitted to "
                    f"targets ({signs} sign {'operation' if signs == 1 else 'operations'}); the connections are "
                    "unchanged; not measured")
        return (f"edited: a what-if copy of {root.get('name', 'its parent')}, "
                + ("rewired by a shuffled-wiring draw and " if rewired else "")
                + f"changed by {n} {'edit' if n == 1 else 'edits'}; not measured wiring{invented}")
    if data.version < 3:
        return "data-derived (FlyWire v783)"
    return f"data-derived ({data.provenance['dataset']} {data.provenance['release']})"


def no_body_text(data, what: str) -> str:
    return (f"The {data.key} circuit ({data.species}) has no steering readout and no body: it was imported to run "
            f"open loop only, so it cannot be used for {what}. Use the open-loop experiment (scripts/toolkit.py "
            "open-loop, digitalfly.toolkit.open_loop) or the explorer instead.")


def require_body(data, what: str = "a closed-loop run or a turn command"):
    """Raise ValueError when the circuit has no body (format 3, body "none"): no silent zero turn."""
    if getattr(data, "body", "fly") != "fly":
        raise ValueError(no_body_text(data, what))


def default_input(data) -> tuple[np.ndarray, str]:
    """(mask over neurons, description) of the circuit's default sensor input: every visual projection neuron for
    formats 1 and 2; for format 3 the file's default input, or none."""
    if data.version < 3:
        return data.super_class == INPUT_SUPER_CLASS, f"super class {INPUT_SUPER_CLASS}"
    spec = data.defaults.get("input")
    if spec is None:
        return np.zeros(len(data.ids), dtype=bool), "none (the circuit declares no default input)"
    if "super_class" in spec:
        return data.super_class == spec["super_class"], f"super class {spec['super_class']}"
    return np.isin(data.type_index, [data.type_names.index(t) for t in spec["cell_types"]]), \
        f"cell types {', '.join(spec['cell_types'])}"


def input_population(data: CircuitData, input_types: list[str] | None) -> tuple[np.ndarray, np.ndarray]:
    """Left and right sensor-input neurons: the named cell types, or the circuit's default input (every visual
    projection neuron in formats 1 and 2)."""
    if input_types is None:
        visual = default_input(data)[0]
        return np.flatnonzero(visual & (data.side == "left")), np.flatnonzero(visual & (data.side == "right"))
    return tuple(np.unique(np.concatenate([data.members(t, side) for t in input_types])) for side in ("left", "right"))


def check_flyvis_inputs(data: CircuitData, input_types: list[str] | None = None):
    """Raise ValueError unless the circuit's FlyVis bridge reaches input neurons on both sides. Bridges feed visual
    projection neurons only, so FlyVis eyes on other input types would leave the circuit without input."""
    fed = load_bridge(data)[0].getnnz(axis=1) > 0
    blind = [side for side, members in zip(("left", "right"), input_population(data, input_types)) if not fed[members].any()]
    if blind:
        raise ValueError(f"FlyVis eyes reach no sensor-input neuron on the {' or '.join(blind)} side of the {data.key} "
                         "circuit: its FlyVis bridge feeds visual projection neurons only. Choose visual projection "
                         "cell types as the sensor input, or another sensor model.")


class Manipulation(NamedTuple):
    """What one set of interventions does to a circuit's neurons (ConnectomeCircuit.manipulation)."""
    silenced: np.ndarray  # neuron indices held at rest, sending nothing
    scaled: np.ndarray  # neuron indices whose output is scaled
    scale: np.ndarray | None  # output factor per neuron (1 elsewhere); None when nothing is scaled
    activated: np.ndarray  # neuron indices activated
    activation: np.ndarray  # per activated neuron: the clamped rate (rate dynamics) or a Poisson rate in Hz (spiking)
    items: list  # each intervention, described for the run's provenance


class SpikingState:
    """Leaky integrate-and-fire network after Shiu et al. 2024, stepped at 0.1 ms (forward Euler).

    dv/dt = (v_rest − v + g) / tau_m and dg/dt = −g / tau_s, both frozen while refractory. A spike
    resets v and g and, 1.8 ms later, adds sign × synapses × w_syn to g of each target. Input
    neurons receive Poisson spikes that add 250 × w_syn to v and have no refractory period.
    Each substep follows Brian2's schedule, which Shiu et al.'s code runs on: state update,
    threshold, delayed synaptic and Poisson input, reset. A neuron that spiked at step s is
    frozen until step s + 22 (Brian2: timestep(t − lastspike) ≥ timestep(refractory)).
    """

    def __init__(self, data: CircuitData, active: np.ndarray, signs: np.ndarray, parameters: ConnectomeParameters,
                 inputs: tuple[np.ndarray, np.ndarray]):
        n = len(data.ids)
        self.data, self.n, self.inputs = data, n, inputs
        dt = LIF["dt_ms"]
        self.substeps = round(1 / dt)
        self.delay = round(LIF["delay_ms"] / dt)
        self.slots = self.delay + 1
        self.refractory = np.full(n, round(LIF["refractory_ms"] / dt), dtype=np.int64)
        for side in inputs:
            self.refractory[side] = 0  # as for Poisson targets in Shiu et al.'s code
        self.base_refractory = self.refractory
        self.decay_membrane, self.decay_synapse = dt / LIF["tau_membrane_ms"], dt / LIF["tau_synapse_ms"]
        # Interventions (see manipulate): none until the circuit applies some.
        self.manipulation, self.scale, self.scaled_weights = None, None, None
        self.activated, self.activation_chance = np.array([], dtype=np.int64), np.array([])
        # Spike times kept for chosen neurons (record_spikes): a mask over neurons, and (substep, neurons) per hit.
        self.record_mask, self.recorded, self.recorded_count = None, [], 0
        self.configure(active, signs, parameters)
        self.reset(0)

    def configure(self, active: np.ndarray, signs: np.ndarray, parameters: ConnectomeParameters):
        """Weights and parameter-dependent constants. Keeps v, g, the delay queue, rates, the step count and the
        random generator, so a live parameter edit continues the run; spikes already queued keep their weights."""
        p, data, n = parameters.spiking, self.data, self.n
        weights = signs[data.pre[active]] * data.synapses[active] * p.synapse_weight_mv
        matrix = sparse.csc_matrix((weights, (data.post[active], data.pre[active])), shape=(n, n))
        matrix.sum_duplicates()
        self.indptr, self.indices, self.weights = matrix.indptr, matrix.indices, matrix.data
        self.parameters = parameters
        self.kick = LIF["poisson_scale"] * p.synapse_weight_mv
        self.rate_decay = math.exp(-LIF["dt_ms"] / p.rate_window_ms)
        self.rate_jump = 1000 / p.rate_window_ms  # Hz added per spike, so a steady f Hz train averages f
        self._scale_weights()

    def manipulate(self, manipulation: "Manipulation"):
        """Interventions from the next substep: each neuron's spikes deliver scale × its weights, and activated
        neurons receive independent Poisson input at their rate in Hz, each event adding the sensor input's kick
        (250 × w_syn) to v, with no refractory period (as Poisson targets in Shiu et al.'s code). A neuron without
        input (0 Hz, which validation refuses) keeps its refractory period."""
        if manipulation is self.manipulation:
            return
        self.manipulation, self.scale, self.activated = manipulation, manipulation.scale, manipulation.activated
        self.activation_chance = np.minimum(1., manipulation.activation * LIF["dt_ms"] / 1000)
        self.refractory = self.base_refractory
        driven = self.activated[manipulation.activation > 0]
        if len(driven):
            self.refractory = self.base_refractory.copy()
            self.refractory[driven] = 0
        self._scale_weights()

    def _scale_weights(self):
        if self.scale is None:
            self.scaled_weights = None
        else:  # CSC columns are presynaptic neurons
            self.scaled_weights = self.weights * self.scale[np.repeat(np.arange(self.n), np.diff(self.indptr))]

    def reset(self, seed: int):
        self.v = np.full(self.n, LIF["v_rest_mv"])
        self.g = np.zeros(self.n)
        self.blocked = np.zeros(self.n, dtype=np.int64)
        self.queue = np.zeros((self.slots, self.n))
        self.rate_hz = np.zeros(self.n)
        self.step_index = 0
        self.rng = np.random.default_rng([int(seed), 0x5B1])

    def rest(self, neurons: np.ndarray):
        """Silenced neurons to rest at once (ConnectomeCircuit.apply_silencing): v = v_reset, g = 0, rate 0."""
        self.v[neurons], self.g[neurons], self.rate_hz[neurons] = LIF["v_reset_mv"], 0, 0

    def quiet(self, neurons: np.ndarray):
        """Silenced neurons' firing rate reads 0 after a step."""
        self.rate_hz[neurons] = 0

    def advance(self, left: float, right: float, silenced: np.ndarray, drive: np.ndarray | None = None,
                substeps: int | None = None):
        """One neural step of `substeps` 0.1 ms substeps (by default ten: 1 ms). Returns the number of spikes. With
        `drive` (one value per neuron, from FlyVis), each neuron's Poisson rate follows its own drive instead of its
        side's sensor."""
        p = self.parameters
        if drive is None:  # the v0.4 arithmetic, unchanged, so recorded spiking runs replay exactly
            chances = [min(1., p.input_gain * value * p.spiking.input_rate_hz * LIF["dt_ms"] / 1000) for value in (left, right)]
            inputs = self.inputs
        else:
            targets = np.flatnonzero(drive > 0)
            inputs = [targets]
            chances = [np.minimum(1., p.input_gain * drive[targets] * p.spiking.input_rate_hz * LIF["dt_ms"] / 1000)]
        v, g, blocked = self.v, self.g, self.blocked
        weights = self.weights if self.scaled_weights is None else self.scaled_weights
        activated, record = self.activated, self.record_mask
        total = 0
        for _ in range(self.substeps if substeps is None else substeps):
            np.subtract(blocked, 1, out=blocked, where=blocked > 0)
            free = blocked == 0
            # Masked arithmetic instead of boolean indexing: the same values, several times faster.
            dv = LIF["v_rest_mv"] - v
            dv += g
            dv *= self.decay_membrane
            dg = g * self.decay_synapse
            dv *= free
            dg *= free
            v += dv
            g -= dg
            v[silenced], g[silenced] = LIF["v_reset_mv"], 0
            spikes = np.flatnonzero(free & (v > LIF["v_threshold_mv"]))
            if record is not None and len(spikes):  # passive: the spike times of recorded neurons, at this substep
                hit = spikes[record[spikes]]
                if len(hit):
                    self.recorded.append((self.step_index, hit))
                    self.recorded_count += len(hit)
            slot = self.step_index % self.slots
            if len(spikes):
                starts, ends = self.indptr[spikes], self.indptr[spikes + 1]
                lengths = ends - starts
                if lengths.sum():
                    offsets = np.repeat(starts - np.cumsum(lengths) + lengths, lengths) + np.arange(lengths.sum())
                    # The target slot was emptied when it was last delivered, one substep ago.
                    np.add.at(self.queue[(slot + self.delay) % self.slots], self.indices[offsets], weights[offsets])
            g += self.queue[slot]
            self.queue[slot] = 0
            for population, chance in zip(inputs, chances):
                if np.any(chance > 0):  # a scalar per side, or one value per neuron (FlyVis)
                    v[population[self.rng.random(len(population)) < chance]] += self.kick
            if len(activated):  # activation interventions: independent Poisson input
                v[activated[self.rng.random(len(activated)) < self.activation_chance]] += self.kick
            v[spikes], g[spikes] = LIF["v_reset_mv"], 0
            blocked[spikes] = self.refractory[spikes]
            self.rate_hz *= self.rate_decay
            self.rate_hz[spikes] += self.rate_jump
            self.step_index += 1
            total += len(spikes)
        if not np.isfinite(v).all():
            raise FloatingPointError("Nonfinite neural state; simulation paused.")
        return total


def _reported_parameters(parameters: ConnectomeParameters) -> dict:
    """Keep the historical circuit fingerprint when the optional motor relay is off."""
    return parameters.model_dump(exclude={"motor_inhibition"} if not parameters.motor_inhibition else set())


class ConnectomeCircuit:
    """A connectome circuit with rate (default) or spiking dynamics and configurable populations."""
    kind = "connectome"

    def __init__(self, parameters: ConnectomeParameters | None = None, path: Path | None = None,
                 open_loop: bool = False):
        self.path = path  # an explicit file (tests); otherwise parameters.circuit names one
        # Open loop (toolkit.open_loop): no body, so a steering readout and a two-sided input are optional, and circuits
        # without a body (format 3, body "none") load. turn() and motor() then refuse when there is no readout.
        self.open_loop = open_loop
        self._drive = None  # per-neuron input drive set by set_drive (open loop), used like a FlyVis drive
        self.data = None
        self.spiking = None
        self._torch_rate = None  # rate dynamics on the torch backend (neural/gpu.py); self.rates is then unused
        self._seed = 0
        self.cord = None
        self._manipulation_key = self._manipulation = None
        self._applied = None  # the Manipulation last applied: scaled output shows in the activity
        self.visual = None  # FlyVis responses (eyes × types) when the FlyVis sensor drives the circuit
        self._history = self._lowpassed = None  # the motor path's delay line and low-passed command, when on
        self._motor_steps = self._motor_clipped = 0
        self._advanced = False
        self.configure(parameters or ConnectomeParameters())

    def configure(self, parameters: ConnectomeParameters):
        """Apply parameters. A live edit keeps the network state: the rates, or in spiking dynamics v, g, the delay
        queue, rates, step count and random generator, as long as circuit and input population are unchanged. It
        also keeps the loaded circuit, never reading the file again: the cache may have dropped it since."""
        source, data = self.path or parameters.circuit, self.data
        if data is None or (data.path != source if isinstance(source, Path) else data.key != source):
            data = load_circuit(source)
        if not self.open_loop:
            require_body(data, "a closed-loop run, the Workbench or a turn command")
        check_weights(data, parameters.dynamics, parameters.synapse_threshold)  # relative weights: before any change
        if self.visual is not None:  # FlyVis drives the circuit: its input neurons must be reachable
            check_flyvis_inputs(data, parameters.input_types)
        self._visual_checked = self.visual is not None
        torch_device = None
        if parameters.backend == "torch":
            from digitalfly.neural.gpu import device
            torch_device = device()  # ValueError when PyTorch or the GPU is missing, before anything changes
        cord = None
        if parameters.dynamic_vnc:
            from digitalfly.neural.cord import Cord, checked
            graph = checked(data, parameters.readout_types or data.defaults["readout_types"])
            if parameters.dynamics != "spiking":
                raise ValueError("Dynamic VNC requires spiking dynamics.")
            same = self.cord is not None and self.data is data and self.cord.feedback == parameters.proprioception
            cord = self.cord if same else Cord(graph, feedback=parameters.proprioception)
        if self._torch_rate is not None:  # bring the host copy up to date: the device state may go below
            self.rates = self._torch_rate.values().copy()
        fresh = data is not self.data
        if fresh:
            self.data = data
            self.rates = np.zeros(len(data.ids))
            self._manipulation_key = self._applied = None
            self._history = self._lowpassed = None
        self.parameters = parameters.model_copy(deep=True)
        p = self.parameters
        readout_types = p.readout_types if p.readout_types is not None else data.defaults["readout_types"]
        if not readout_types and not self.open_loop:
            raise ValueError(f"Choose readout cell types: the {data.key} circuit has no default steering readout.")
        unweighted = sorted(set(p.readout_weights or {}) - set(readout_types))
        if unweighted:
            raise ValueError(f"Readout weights name cell types that are not read out: {', '.join(unweighted)}.")
        self.readouts = []
        for name in readout_types:
            left, right = data.members(name, "left"), data.members(name, "right")
            if not len(left) or not len(right):
                raise ValueError(f"{name} needs neurons on both sides to read out turning.")
            self.readouts.append((name, left, right))
        self._readout_weights = [float((p.readout_weights or {}).get(name, 1.)) for name in readout_types]
        self.input_left, self.input_right = input_population(data, p.input_types)
        input_label = "Visual input" if p.input_types is None and classic_fly(data) else "Input"
        if (not len(self.input_left) or not len(self.input_right)) and not self.open_loop:
            raise ValueError("The chosen input population has no neurons on one side.")
        self.speed = np.unique(np.concatenate([data.members(t) for t in p.speed_types])) if p.speed_types else None
        self.unit_names = [f"{name} {side}" for name, _, _ in self.readouts for side in ("L", "R")] + \
            [f"{input_label} L", f"{input_label} R", "Circuit mean"] + (["Speed drive"] if self.speed is not None else [])
        signs = transmitter_signs(data, p.other_transmitters)
        keep = kept(data, p.synapse_threshold)
        active = keep & (signs[data.pre] != 0)
        n = len(data.ids)
        self.weight_scale = None  # relative weights: what the rate dynamics divide them by (relative_scale)
        if p.dynamics == "spiking":
            inputs, state = (self.input_left, self.input_right), self.spiking
            if torch_device is None:
                kind, build = SpikingState, lambda: SpikingState(data, active, signs, p, inputs)
            else:
                from digitalfly.neural.gpu import TorchSpikingState
                kind, build = TorchSpikingState, lambda: TorchSpikingState(data, active, signs, p, inputs, torch_device)
            if state is not None and type(state) is kind and state.data is data \
                    and all(map(np.array_equal, state.inputs, inputs)):
                state.configure(active, signs, p)
            else:
                self.spiking = build()
                self.spiking.reset(self._seed)
                if state is not None:  # spike recording continues in the rebuilt network
                    self.spiking.record_mask, self.spiking.recorded = state.record_mask, state.recorded
                    self.spiking.recorded_count = state.recorded_count
            self.W = None
            self._torch_rate = None
        else:
            self.spiking = None
            if relative_weights(data):  # engineered: the global gain is the spectral radius of |W|
                self.weight_scale = relative_scale(data, active)
                weights = signs[data.pre[active]] * (data.synapses[active] / self.weight_scale["value"]) * p.global_gain
            else:
                weights = signs[data.pre[active]] * data.synapses[active] * p.global_gain
            self.W = sparse.csr_matrix((weights, (data.post[active], data.pre[active])), shape=(n, n))
            self.W.sum_duplicates()
            self.W.sort_indices()
            if torch_device is None:
                self._torch_rate = None
            else:  # the rates carry over a live edit, as on the CPU
                from digitalfly.neural.gpu import TorchRate
                if self._torch_rate is None or fresh:
                    self._torch_rate = TorchRate(n, torch_device)
                    self._torch_rate.load(self.rates)
                self._torch_rate.configure(self.W, self.input_left, self.input_right)
        self.tau = p.tau_ms / 1000
        self.counts = {
            "connections_total": int(len(data.synapses)),
            "connections_active": int(active.sum()),
            "excluded_below_threshold": int((~keep).sum()),
            "excluded_by_sign_assumption": int((keep & (signs[data.pre] == 0)).sum()),
            "excitatory_connections": int((active & (signs[data.pre] > 0)).sum()),
            "inhibitory_connections": int((active & (signs[data.pre] < 0)).sum()),
        }
        if self.cord is not cord:
            self.cord = cord
            self._history = self._lowpassed = None
        if not (p.motor_delay_ms or p.motor_tau_ms):
            self._history = self._lowpassed = None
        elif self._history is None:  # switched on: the delay line starts full of the current command
            self._restart_motor_path()

    def manipulation(self, interventions: Interventions) -> Manipulation:
        """What the interventions do to this circuit's neurons. Raises ValueError when they do not fit it: a cell type
        or side it lacks, or an activation its dynamics cannot take. Cached for the last interventions seen."""
        key = (self.parameters.dynamics, interventions.silence_dna02, tuple(interventions.silence_types),
               tuple((c.name, c.side, c.mode, c.value) for c in interventions.cell_types))
        if key != self._manipulation_key:
            self._manipulation, self._manipulation_key = self._compile(interventions), key
        return self._manipulation

    def _compile(self, interventions: Interventions) -> Manipulation:
        data, spiking = self.data, self.parameters.dynamics == "spiking"
        interventions.for_dynamics(self.parameters.dynamics)
        chosen, items = [], []

        def item(name, side, mode, value, neurons, field):
            effect = {"silence": "no output: held at rest" + (", no spikes" if spiking else ", rate 0"),
                      "scale": f"output × {value:g} to its targets and the readout",
                      "activate": f"independent Poisson input at {value:g} Hz to each neuron, no refractory period"
                                  if spiking else f"rate clamped to {value:g}"}[mode]
            items.append({"cell_type": name, "side": side, "mode": mode, "value": None if mode == "silence" else value,
                          "neurons": int(neurons), "effect": effect, "field": field})
        if interventions.silence_dna02 != "none":
            if "DNa02" not in data.type_members:
                raise ValueError(f"The {data.key} circuit has no DNa02 neurons to silence.")
            sides = ["left", "right"] if interventions.silence_dna02 == "both" else [interventions.silence_dna02]
            chosen += [data.members("DNa02", side) for side in sides]
            item("DNa02", interventions.silence_dna02, "silence", 0, sum(map(len, chosen)), "silence_dna02")
        for name in interventions.silence_types:
            chosen.append(data.members(name))
            item(name, "both", "silence", 0, len(chosen[-1]), "silence_types")
        scale, scaled, activated, activation = None, [], [], []
        for c in interventions.cell_types:
            members = data.members(c.name, None if c.side == "both" else c.side)
            if not len(members):
                raise ValueError(f"{c.name} has no {c.side} neurons in the {data.key} circuit.")
            if c.mode == "silence":
                chosen.append(members)
            elif c.mode == "scale":
                scale = np.ones(len(data.ids)) if scale is None else scale
                scale[members] *= c.value
                scaled.append(members)
            else:
                activated.append(members)
                activation.append(np.full(len(members), float(c.value)))
            item(c.name, c.side, c.mode, c.value, len(members), "cell_types")
        silenced = np.unique(np.concatenate(chosen)).astype(np.int64) if chosen else np.array([], dtype=np.int64)
        scaled = np.unique(np.concatenate(scaled)).astype(np.int64) if scaled else np.array([], dtype=np.int64)
        activated, activation = (np.concatenate(activated).astype(np.int64), np.concatenate(activation)) if activated \
            else (np.array([], dtype=np.int64), np.array([]))
        free = ~np.isin(activated, silenced)  # silencing wins
        return Manipulation(silenced, scaled, scale, activated[free], activation[free], items)

    def silenced(self, interventions: Interventions) -> np.ndarray:
        return self.manipulation(interventions).silenced

    @property
    def _output_scale(self) -> np.ndarray | None:
        return None if self._applied is None else self._applied.scale

    @property
    def activity(self) -> np.ndarray:
        """Rates for the rate model; for the spiking model, firing rate ÷ the rate scale. Scaled neurons show their
        output, scale × that activity, which is what their targets and the readout receive."""
        if self.spiking is not None:
            activity = self.spiking.rate_hz / self.parameters.spiking.rate_scale_hz
        else:
            activity = self.rates if self._torch_rate is None else self._torch_rate.values()
        scale = self._output_scale
        return activity if scale is None else activity * scale

    def _activity_of(self, neurons: np.ndarray) -> np.ndarray:
        """activity[neurons], without computing it for every neuron."""
        if self.spiking is not None:
            activity = self.spiking.rate_hz[neurons] / self.parameters.spiking.rate_scale_hz
        else:
            activity = (self.rates if self._torch_rate is None else self._torch_rate.values())[neurons]
        scale = self._output_scale
        return activity if scale is None else activity * scale[neurons]

    def apply_silencing(self, interventions: Interventions):
        """Apply interventions at once, between steps: silenced neurons go to rest and, with rate dynamics, activated
        ones to their clamped rate; scaled output shows in the activity from now on."""
        m = self._applied = self.manipulation(interventions)
        silenced = m.silenced
        if self.spiking is not None:
            self.spiking.rest(silenced)
        elif self._torch_rate is not None:
            self._torch_rate.clamp(silenced, m.activated, m.activation)
        else:
            self.rates[silenced] = 0
            if len(m.activated):
                self.rates[m.activated] = m.activation

    def reset(self, seed: int | None = None):
        if seed is not None:
            self._seed = int(seed)
        self.rates.fill(0)
        if self._torch_rate is not None:
            self._torch_rate.zero()
        if self.spiking is not None:
            self.spiking.reset(self._seed)
        self._motor_steps = self._motor_clipped = 0
        self._advanced = False
        if self.cord is not None:
            self.cord.reset()
        if self._history is not None:
            self._restart_motor_path()

    def record_spikes(self, neurons: np.ndarray | None):
        """Keep the spike time of every spike of these neurons (indices) from now on, or stop with None. Spiking
        dynamics only; recording changes no number of the run. See spike_record()."""
        if self.spiking is None:
            raise ValueError("Spike times exist only with spiking dynamics.")
        if neurons is None:
            self.spiking.record_mask = None
            return
        mask = np.zeros(len(self.data.ids), dtype=bool)
        mask[np.asarray(neurons, dtype=np.int64)] = True
        self.spiking.record_mask = mask

    def spike_record(self) -> tuple[list, int]:
        """The recorded spikes as a list of (0.1 ms substep since the reset, neuron indices) and their count. A spike
        at substep k happened at k × 0.1 ms, the start of the substep whose state update crossed the threshold (as
        Brian2's SpikeMonitor stamps it). The list's items never change once added, so a copy of it is a snapshot."""
        if self.spiking is None:
            return [], 0
        return list(self.spiking.recorded), self.spiking.recorded_count

    def restart_spiking(self):
        """Rebuild the spiking network at rest, its random generator seeded with the run's seed: what every live
        parameter edit did up to v0.5 (export schema 3). scripts/replay.py uses it to replay those runs."""
        if self.spiking is not None:
            self.spiking = None
            self.configure(self.parameters)

    def set_visual(self, responses: np.ndarray | None):
        """Drive the input neurons from FlyVis (an eyes × types array, left eye first) through the circuit's
        FlyWire bridge, or return to the left/right sensor values with None. Returns the mean drive per side."""
        if responses is None:
            self.visual = self._visual_drive = None
            return None
        if not self._visual_checked:
            check_flyvis_inputs(self.data, self.parameters.input_types)
            self._visual_checked = True
        matrix, types = load_bridge(self.data)
        responses = np.asarray(responses, dtype=np.float64)
        if responses.shape != (2, len(types)):
            raise ValueError(f"FlyVis responses must be 2 × {len(types)}.")
        drive = np.zeros(len(self.data.ids))
        inputs = np.concatenate([self.input_left, self.input_right])
        drive[inputs] = (matrix @ responses.ravel())[inputs]
        self.visual, self._visual_drive = responses, drive
        return float(drive[self.input_left].mean()), float(drive[self.input_right].mean())

    def set_drive(self, drive: np.ndarray | None):
        """Open loop: drive chosen neurons directly, one value per neuron (0 elsewhere), in place of the left/right
        sensor values, the way a FlyVis drive does: input gain × drive is added to the rate input, or sets each
        neuron's Poisson rate in spiking dynamics. None returns to the sensor values."""
        if drive is None:
            self._drive = None
            return
        drive = np.asarray(drive, dtype=np.float64)
        if drive.shape != (len(self.data.ids),) or not np.isfinite(drive).all() or (drive < 0).any():
            raise ValueError(f"A drive is one value of at least 0 per neuron ({len(self.data.ids)}).")
        self._drive = drive

    def advance(self, sensors: SensorState, interventions: Interventions, dt: float = .001):
        m = self._applied = self.manipulation(interventions)
        silenced = m.silenced
        visual = self._visual_drive if self.visual is not None else self._drive
        if self.spiking is not None:
            substeps = dt * 1000 / LIF["dt_ms"]  # the spiking network follows dt in whole 0.1 ms substeps
            if round(substeps) < 1 or not math.isclose(substeps, round(substeps)):
                raise ValueError(f"Spiking dynamics step in multiples of {LIF['dt_ms']:g} ms, not {dt * 1000:g} ms.")
            self.spiking.manipulate(m)
            self.spiking.advance(sensors.left, sensors.right, silenced, visual, round(substeps))
            self.spiking.quiet(silenced)
        elif self._torch_rate is not None:
            self._torch_rate.advance(sensors.left, sensors.right, visual, silenced, m.activated, m.activation, m.scale,
                                     self.parameters.input_gain, dt / self.tau)
        else:
            rates, clamped = self.rates, len(m.activated) > 0
            rates[silenced] = 0
            if clamped:
                rates[m.activated] = m.activation
            drive = self.W @ (rates if m.scale is None else rates * m.scale)
            gain = self.parameters.input_gain
            if visual is not None:
                drive += gain * visual
            else:
                drive[self.input_left] += gain * sensors.left
                drive[self.input_right] += gain * sensors.right
            np.clip(drive, 0, 1, out=drive)
            rates += dt / self.tau * (drive - rates)
            rates[silenced] = 0
            if clamped:
                rates[m.activated] = m.activation
            if not np.isfinite(rates).all():
                raise FloatingPointError("Nonfinite neural state; simulation paused.")
        if self.cord is not None:
            from digitalfly.neural.cord import TYPES
            hz = self.parameters.spiking.rate_scale_hz
            delta = {name: w * hz * (self._activity_of(right)[0] - self._activity_of(left)[0])
                     for w, (name, left, right) in zip(self._readout_weights, self.readouts)}
            self.cord.advance([delta[name] for name in TYPES], dt)
        self._advanced = True
        if self._history is not None:
            self._advance_motor_path(dt)

    def turn(self) -> float:
        """Positive when the readout's right side is more active: a rightward turn command."""
        if not self.readouts:  # open loop without a readout: refuse rather than report a silent zero turn
            require_body(self.data, "a turn command")
            raise ValueError(f"No readout cell types are set for the {self.data.key} circuit, so there is no turn command.")
        p = self.parameters
        if self.cord is not None:
            divisor = len(self.readouts) if p.readout_pool == "mean" else 1
            return p.output_gain * self.cord.turn_hz / (p.spiking.rate_scale_hz * divisor)
        total = sum(w * (self._activity_of(right).mean() - self._activity_of(left).mean())
                    for w, (_, left, right) in zip(self._readout_weights, self.readouts))
        if p.readout_pool == "mean":
            total /= len(self.readouts)
        return p.output_gain * float(total)

    def forward(self) -> float:
        p = self.parameters
        return p.tonic_drive if self.speed is None else p.tonic_drive + p.speed_gain * float(self._activity_of(self.speed).mean())

    def command(self) -> np.ndarray:
        """The descending command [forward + turn, forward − turn] now, before the motor path and the clip."""
        turn, forward = self.turn(), self.forward()
        command = np.array([forward + turn, forward - turn])
        if self.parameters.motor_inhibition:
            command -= self.parameters.motor_inhibition * np.maximum(command[::-1], 0)
        return command

    def _restart_motor_path(self):
        command = self.command()
        self._history, self._lowpassed = deque([command]), command

    def _advance_motor_path(self, dt: float):
        """One neural step of the engineered motor path: a delay line of whole neural steps, then a first-order
        low-pass, on the descending command."""
        p, history = self.parameters, self._history
        slots = round(p.motor_delay_ms / (1000 * dt)) + 1
        if history.maxlen != slots:  # the delay changed: keep the newest commands, repeat the oldest to fill
            history = self._history = deque([history[0]] * (slots - len(history)) + list(history), maxlen=slots)
        history.append(self.command())
        delayed = history[0]
        if p.motor_tau_ms:
            self._lowpassed = self._lowpassed + (1 - math.exp(-1000 * dt / p.motor_tau_ms)) * (delayed - self._lowpassed)
        else:
            self._lowpassed = delayed

    def motor(self, baseline: bool = False) -> np.ndarray:
        if baseline:
            return np.ones(2)
        command = self.command() if self._lowpassed is None else self._lowpassed
        if self._advanced:  # count each command sent after the circuit advanced: one per control interval
            self._advanced = False
            self._motor_steps += 1
            self._motor_clipped += bool((command < 0).any() or (command > 1).any())
        # Larger left-leg amplitude turns FlyGym's body (and the toy body) to the right.
        return np.clip(command, 0, 1) * MOTOR_SCALE

    @property
    def motor_clipped_fraction(self) -> float:
        """Engineered diagnostic: the fraction of control intervals since the reset whose descending command left
        [0, 1] on either side, so the clip, not the circuit, set that side's amplitude."""
        return self._motor_clipped / self._motor_steps if self._motor_steps else 0.

    def readout(self) -> list[float]:
        r = self.activity
        values = [float(r[side].mean()) for _, left, right in self.readouts for side in (left, right)]
        values += [float(r[side].mean()) if len(side) else 0. for side in (self.input_left, self.input_right)] + [float(r.mean())]
        return values + ([float(r[self.speed].mean())] if self.speed is not None else [])

    def type_means(self) -> np.ndarray:
        """Mean activity per cell type; 0 for a type the file lists without neurons (never NaN, which JSON lacks)."""
        sums = np.bincount(self.data.type_index, weights=self.activity, minlength=len(self.data.type_names))
        return sums / np.maximum(self.data.type_counts, 1)

    @staticmethod
    def _device_description() -> str:
        from digitalfly.neural.gpu import available
        return available()[1]

    def description(self):
        data, p = self.data, self.parameters
        prov = data.provenance
        spiking = p.dynamics == "spiking"
        flyvis = self.visual is not None
        if flyvis:
            bridge = bridge_path(data)
            input_mapping = ("Engineered, unsigned FlyVis bridge: each sensor-input neuron's drive = input gain × Σ over eyes and "
                             "FlyVis cell types of bridge weight (its FlyWire v783 synapse fraction from that type and eye) × "
                             "pooled FlyVis response; every optic-lobe input counts as excitatory, unlike the circuit's sign rule"
                             + ("; Poisson spikes at input rate × input gain × that drive" if spiking else ""))
        else:
            input_mapping = ((f"Engineered: the left/right sensor value × input gain drives every neuron of {', '.join(p.input_types)} on that side"
                              if p.input_types else "Engineered: the left/right sensor value × input gain drives every visual projection neuron on that side"
                              if classic_fly(data) else f"Engineered: the left/right sensor value × input gain drives the circuit's default input ({default_input(data)[1]}) on that side")
                             + (" as Poisson spikes (input rate × sensor)" if spiking else ""))
        readout = ", ".join(name if p.readout_weights is None else f"{w:g} × {name}"
                            for w, (name, _, _) in zip(self._readout_weights, self.readouts))
        path = ([f"delayed by {p.motor_delay_ms:g} ms (in whole neural steps)"] if p.motor_delay_ms else []) + \
            ([f"low-passed with tau {p.motor_tau_ms:g} ms (each neural step: c += (1 − exp(−dt/tau)) × (input − c))"]
             if p.motor_tau_ms else [])
        if p.motor_inhibition:
            path.insert(0, f"subtract {p.motor_inhibition:g} × the positive opposite command (engineered)")
        motor = ("command = [forward + turn, forward − turn], " + ", then ".join(path) + "; motor = 1.4 × clip(command, 0, 1)"
                 if path else "motor = 1.4 × clip([forward + turn, forward − turn], 0, 1)")
        return {
            "kind": self.kind, "unit_names": self.unit_names, "parameters": _reported_parameters(p),
            "circuit": data.key, "circuit_file": str(data.path.relative_to(ROOT)) if data.path.is_relative_to(ROOT) else data.path.name,
            "circuit_sha256": data.sha256, "circuit_name": data.name,
            "dataset": f"{prov['dataset']} {prov['release']} · {prov['specimen']}",
            "license": prov["license"], "coverage": prov["coverage"],
            "neurons": len(data.ids), "cell_types": len(data.type_names), **self.counts,
            "readout": [{"cell_type": name, "left": [data.ids[i] for i in left], "right": [data.ids[i] for i in right]}
                        for name, left, right in self.readouts],
            **({"species": data.species, "sign_rule": data.sign_rule["basis"]} if data.version >= 3 else {}),
            "input_population": {"cell_types": p.input_types or default_input(data)[1],
                                 "left": int(len(self.input_left)), "right": int(len(self.input_right))},
            "speed_population": p.speed_types or None,
            "dynamics": p.dynamics,
            **({"backend": {"name": "torch", "device": self._device_description(),
                            "agreement": "rate dynamics: the CPU path's numbers within float rounding; spiking dynamics: "
                                         "the same model with other random numbers, so equal in distribution only"}}
               if p.backend == "torch" else {}),
            "readout_units": "firing rate (spikes/s) ÷ rate scale" if spiking else "dimensionless rate",
            "equation": ("Shiu et al. 2024 LIF: dv/dt = (v_rest − v + g)/tau_m, dg/dt = −g/tau_s; spike → g_post += sign × synapses × w_syn after 1.8 ms"
                         if spiking else "r += dt/tau * (clip(W @ r + input, 0, 1) - r); W_ij = sign(j) * weight(j->i) / rho * global_gain"
                         if self.weight_scale is not None else "r += dt/tau * (clip(W @ r + input, 0, 1) - r); W_ij = sign(j) * synapses(j->i) * global_gain"),
            **({"weights": {**data.weight_info, "scale": self.weight_scale, "label": weights_label(data)}}
               if self.weight_scale is not None else {}),
            "spiking_constants": LIF if spiking else None,
            "signs": describe_signs(data, p.other_transmitters),
            "input_mapping": input_mapping,
            "flyvis_bridge": {"file": str(bridge.relative_to(ROOT)) if bridge.is_relative_to(ROOT) else bridge.name,
                              "signs": "unsigned: every FlyVis cell type's input counts as excitatory"} if flyvis else None,
            **({"dynamic_vnc": self.cord.describe()} if self.cord is not None else {}),
            "output_mapping": (f"Engineered BANC dynamic VNC on weighted rate differences ({readout}), "
                               f"pooled as {p.readout_pool}, normalized to DNa02 then scaled by output gain. "
                               f"Forward = tonic plus optional speed drive. {motor}." if self.cord is not None else
                               f"Engineered readout: turn = output gain × {'mean' if p.readout_pool == 'mean' else 'Σ'} (right − left) over "
                               f"{readout}; forward = tonic"
                               + (f" + speed gain × mean({', '.join(p.speed_types)})" if p.speed_types else "")
                               + f"; {motor}. "
                               "Direction: higher right DNa02 → rightward turn (Rayshubskiy et al. 2025); larger left amplitude turns right (FlyGym HybridTurningController)."),
            "motor_clipped_fraction": self.motor_clipped_fraction,
            # The interventions in force when described (for an export: at its end; events hold the schedule).
            "interventions": self._applied.items if self._applied is not None else [],
            # An edited copy (digitalfly.edits) says so; every other circuit's description is as before.
            **({"edited": edit_summary(data.edit)} if data.edit else {}),
            "labels": {"structure": structure_label(data) if data.edit else "data-derived", "signs": signs_label(data), "dynamics": "engineered" if not spiking else "published model (Shiu et al. 2024 parameters)",
                       "input_mapping": "engineered, unsigned FlyVis bridge" if flyvis else "engineered",
                       "output_mapping": "engineered, direction from literature",
                       "motor_path": ("BANC connectivity, assumed signs and engineered dynamics" if self.cord is not None
                                      else "engineered (readout weights and pooling, delay, low-pass)"),
                       "motor_clipped_fraction": "engineered diagnostic",
                       "interventions": "engineered manipulations; activation as Poisson drive (spiking) or a clamped "
                                        "rate (rate) approximates optogenetic activation and is not calibrated"},
        }


def _display_types(data: CircuitData, keep: set[int], limit: int) -> np.ndarray:
    n_types = len(data.type_names)
    if n_types <= limit:
        return np.arange(n_types)
    layer = np.full(n_types, 99, dtype=np.int64)
    hops = np.where(data.hop < 0, 98, data.hop)
    np.minimum.at(layer, data.type_index, hops)
    order = np.lexsort((np.arange(n_types), -data.type_counts, layer))
    chosen = list(keep) + [int(t) for t in order if int(t) not in keep]
    return np.array(sorted(chosen[:max(limit, len(keep))]))


def circuit_summary(parameters: ConnectomeParameters | None = None, limit: int = DISPLAY_TYPES) -> dict:
    """Cell-type view of a circuit for display: counts, layers and sign-aggregated connections."""
    parameters = parameters or ConnectomeParameters()
    bodiless = getattr(load_circuit(parameters.circuit), "body", "fly") != "fly"  # shown with no readout, open loop
    # This rate-only copy computes brain structure. The spiking motor path lives on the running circuit.
    structure = parameters.model_copy(update={"dynamics": "rate", "dynamic_vnc": False, "proprioception": False})
    model = ConnectomeCircuit(structure, open_loop=bodiless)
    data = model.data
    signs = transmitter_signs(data, parameters.other_transmitters)
    active = kept(data, parameters.synapse_threshold) & (signs[data.pre] != 0)
    # Sums of synapse counts are whole; sums of relative weights stay real numbers (never rounded to a count).
    relative = relative_weights(data)
    amounts = (lambda values: values.tolist()) if relative else (lambda values: values.astype(np.int64).tolist())
    special = {data.type_names.index(name) for name, _, _ in model.readouts}
    special |= {int(data.type_index[i]) for i in np.concatenate([model.input_left, model.input_right])} if parameters.input_types else set()
    if model.speed is not None:
        special |= {int(t) for t in np.unique(data.type_index[model.speed])}
    shown = _display_types(data, special, limit)
    visible = np.zeros(len(data.type_names), dtype=bool)
    visible[shown] = True
    t_pre, t_post = data.type_index[data.pre[active]], data.type_index[data.post[active]]
    keep = visible[t_pre] & visible[t_post]
    n_types = len(data.type_names)
    key = ((t_pre[keep] * n_types + t_post[keep]) * 2 + (signs[data.pre[active]][keep] > 0)).astype(np.int64)
    unique, inverse = np.unique(key, return_inverse=True)
    synapses = np.bincount(inverse, weights=data.synapses[active][keep])
    connections = np.bincount(inverse)
    inputs = np.zeros(len(data.ids), dtype=bool)
    inputs[model.input_left] = inputs[model.input_right] = True
    types = []
    for t in shown.tolist():
        name = data.type_names[t]
        members = data.type_members[name]
        transmitters = {}
        for nt in data.transmitter[members]:
            transmitters[nt] = transmitters.get(nt, 0) + 1
        hops = data.hop[members]
        types.append({
            "index": t, "name": name, "count": int(len(members)),
            "layer": int(hops[hops >= 0].min()) if (hops >= 0).any() else -1,
            "super_class": max(set(data.super_class[members]), key=list(data.super_class[members]).count),
            "transmitters": transmitters, "transmitter": max(transmitters.items(), key=lambda item: (item[1], item[0]))[0],
            "sign": int(np.sign(signs[members].sum())),
            "left": int((data.side[members] == "left").sum()), "right": int((data.side[members] == "right").sum()),
            "input": bool(inputs[members].any()),
        })

    def into(neurons):
        # Inputs to one side of a readout type, by presynaptic cell type and sign.
        mask = active & np.isin(data.post, neurons)
        pre_type = data.type_index[data.pre[mask]]
        pre_sign = signs[data.pre[mask]].astype(np.int64)
        keys, back = np.unique(pre_type * 2 + (pre_sign > 0), return_inverse=True)
        return {"pre": (keys // 2).tolist(), "sign": np.where(keys % 2 == 1, 1, -1).tolist(),
                "synapses": amounts(np.bincount(back, weights=data.synapses[mask]))}

    return {
        "name": data.key, "title": data.name, "sha256": data.sha256, "parameters": _reported_parameters(parameters),
        "neurons": len(data.ids), "connections_active": int(active.sum()),
        "types_total": n_types, "types_shown": int(len(shown)),
        "readouts": [{"cell_type": name, "type_index": data.type_names.index(name),
                      "left": [data.ids[i] for i in left], "right": [data.ids[i] for i in right],
                      "inputs": {"left": into(left), "right": into(right)}} for name, left, right in model.readouts],
        "provenance": {k: data.provenance[k] for k in ["dataset", "release", "specimen", "license", "coverage"]},
        "citations": data.provenance.get("citations", []),
        **({"edited": edit_summary(data.edit)} if data.edit else {}),
        "types": types,
        "edges": {"pre": (unique // 2 // n_types).tolist(), "post": (unique // 2 % n_types).tolist(),
                  "sign": np.where(unique % 2 == 1, 1, -1).tolist(), "synapses": amounts(synapses),
                  "connections": connections.tolist()},
        **({"species": data.species, "body": data.body, "sign_rule": describe_signs(data, parameters.other_transmitters)}
           if data.version >= 3 else {}),
        # Format 4 only: the "synapses" fields above hold sums of relative weights, in the unit this names.
        **({"weights": {**data.weight_info, "label": weights_label(data),
                        "note": "the synapses fields hold sums of relative weights, not synapse counts"}} if relative else {}),
        "labels": {"structure": structure_label(data),
                   "signs": "assumed from predicted transmitters" if data.version < 3 else signs_label(data),
                   "layout": "layers are hop distance to the seeds, not anatomy"},
    }


def trace_paths(parameters: ConnectomeParameters, source: str, target: str, max_hops: int = 4,
                limit: int = 10, beam: int = 400) -> dict:
    """Strongest cell-type paths from `source` to `target` within the circuit.

    A step's strength is the input fraction it carries: synapses from the source type onto the target
    type ÷ every synapse onto the target type in the circuit. A path multiplies its steps; its net sign
    multiplies each step's assumed sign. Beam search keeps the strongest `beam` partial paths per depth.
    """
    data = load_circuit(parameters.circuit)
    for name in (source, target):
        data.members(name)
    signs = transmitter_signs(data, parameters.other_transmitters)
    active = kept(data, parameters.synapse_threshold) & (signs[data.pre] != 0)
    n_types = len(data.type_names)
    t_pre, t_post = data.type_index[data.pre[active]], data.type_index[data.post[active]]
    key = t_pre * n_types + t_post
    unique, inverse = np.unique(key, return_inverse=True)
    signed = np.bincount(inverse, weights=signs[data.pre[active]] * data.synapses[active])
    total = np.bincount(inverse, weights=data.synapses[active])
    incoming = np.bincount(data.type_index[data.post], weights=data.synapses, minlength=n_types)
    edge_pre, edge_post = unique // n_types, unique % n_types
    fraction = total / incoming[edge_post]
    outgoing = {}
    for a, b, f, s in zip(edge_pre.tolist(), edge_post.tolist(), fraction.tolist(), np.sign(signed).tolist()):
        if a != b:
            outgoing.setdefault(a, []).append((b, f, int(s)))
    start, goal = data.type_names.index(source), data.type_names.index(target)
    frontier, found = [((start,), 1.0, 1)], []
    for _ in range(max_hops):
        extended = []
        for path, strength, sign in frontier:
            for nxt, f, s in outgoing.get(path[-1], []):
                if nxt in path:
                    continue
                candidate = (path + (nxt,), strength * f, sign * s)
                (found if nxt == goal else extended).append(candidate)
        frontier = sorted(extended, key=lambda c: -c[1])[:beam]
    found.sort(key=lambda c: -c[1])
    return {"source": source, "target": target, "max_hops": max_hops, "circuit": data.key,
            "paths": [{"cell_types": [data.type_names[t] for t in path], "strength": strength,
                       "net_sign": sign} for path, strength, sign in found[:limit]],
            "rule": ("Step strength = relative weight onto the next type ÷ all its input weight in the circuit; "
                     if relative_weights(data) else "Step strength = synapses onto the next type ÷ all its input synapses in the circuit; ")
                    + "net sign multiplies the assumed signs. Strongest paths by beam search."}
