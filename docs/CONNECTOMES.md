# Connectomes beyond the adult fly

DigitalFly started as one animal with one body. The brain layer is now open. Any wiring table of neurons and synapse counts can be imported as a circuit, whatever the animal, and run without a body in open-loop experiments and the explorer. The first animal after the adult fly is the larva of *Drosophila melanogaster*, from the connectome of Winding et al. 2023.

Nothing here changes the fly circuits. Format 1 and 2 files load and compute exactly as before, with FlyWire data, the fixed transmitter rule and the fly body.

## What each part is

| Part | Label | Where it comes from |
| --- | --- | --- |
| Neurons, cell types, sides and synapse counts | data-derived | The source tables, as the recipe maps them |
| Signs | data-derived, assumed or unknown | The sign rule the file carries. It says whether signs were given by the source, assumed from transmitters, or not known at all |
| Cell type names built from several columns | engineered grouping | The recipe joins annotation columns. The import report counts the types where this merges different annotations |
| Dynamics | engineered (rate) or published model (spiking) | The same models as for the fly, with the same global gains |
| Drive and manipulations | engineered | Sensor-style input to chosen cell types, and silence, scale or activate. None is calibrated |
| Suggested parameters in a recipe | engineered | Starting values a recipe may suggest. They are not fitted to any data |

Results describe the simulation, not the animal.

## Bring your own wiring table

You need two tables and a licence you may use.

1. A **neuron table** with one row per neuron (or one row per left and right pair). It needs an ID column and a cell type column. A side, super class, cell class and a transmitter or sign column are optional.
2. An **edge table**. It can be a list with pre and post columns and an optional synapse-count column, where a list without counts counts each row as one synapse. It can also be a dense matrix whose header row and first column are neuron IDs, with presynaptic neurons as rows.

Tables are CSV or TSV. Parquet works when pyarrow is installed (it comes with the builder extra and is never needed at run time). A file may sit inside a zip archive, or a zip inside a zip.

The quickest start is flags. The command writes the circuit to `data/circuits/local/` and can save the recipe it made:

```sh
backend/.venv/bin/python scripts/import_connectome.py table --name worm-test \
  --neurons neurons.csv --edges edges.csv --id-column id --cell-type-column type --side-column side \
  --pre-column pre --post-column post --weight-column synapses \
  --species "Caenorhabditis elegans" --dataset "My table" --release "v1" --coverage "the whole nervous system" \
  --license "CC BY 4.0" --citation "Author A. (2024) Title. Journal. doi:..." --write-recipe worm-test.json
```

A recipe is a small JSON file and the better way to share an import. New connectomes need a recipe, not code. The committed ones are in `data/connectomes/recipes/`. A recipe holds

- `name`, `title`, `species`, `specimen`, `dataset`, `release`, `coverage`, `license` and `citations`. All are required. An import without a licence and at least one citation is refused.
- `sources`, the names of download records in `data/connectomes/downloads.json`, each with its URL, size, SHA-256 and licence.
- `neurons` and `edges`, the files and which columns hold what. `cell_type` may be a list of columns. `cell_type_split`, `cell_type_skip` and `cell_type_max_parts` shape names built from annotation columns.
- `signs`, the sign rule (below).
- `defaults`, with `body` (`"none"` by default), `input` (a super class or a list of cell types for the default input) and optional `suggested_parameters`.
- Options for what to do with problems in the tables (below).

Run a recipe with

```sh
backend/.venv/bin/python scripts/import_connectome.py build path/to/recipe.json
backend/.venv/bin/python scripts/import_connectome.py build larva-winding2023 --fetch   # a committed recipe, downloading its sources first
```

Raw downloads stay in the ignored `.cache/connectomes/`. Built circuits stay in the ignored `data/circuits/local/`. Do not commit either. Commit only recipes, their download records and their licences.

An import replaces only its own earlier output of the same name, and says so. A name that a committed circuit already has is refused, since the committed circuit would always load instead. A local circuit made by another tool, such as a FlyWire build, is never replaced. A download record without a size and a SHA-256 is not fetched.

## The checks

Every check prints what it found, and the circuit keeps the counts in `provenance.import_report`.

| Problem | What happens |
| --- | --- |
| A neuron ID appears twice | Refused |
| IDs that are not whole numbers (names such as ASEL) | Refused, unless `number_ids` numbers the neurons 1 to n. The original IDs are kept as the neurons' `name` |
| An edge names a neuron missing from the neuron table | Refused, unless `unlisted_neurons` is `drop` (its edges are dropped and counted) or `keep` (the neuron is added) |
| A weight that is not a number, not finite, zero or negative | Refused |
| A weight that is not a whole number | Refused, with the reason below |
| A sign table that names one transmitter twice in different letter case | Refused |
| The same pair of neurons on several rows | Summed and counted, or refused with `duplicates` set to `error` |
| A neuron connected to itself | Kept and counted, or dropped with `self_loops` set to `drop` |
| A neuron without a cell type or a side | Refused, unless `missing_cell_type` or `missing_side` name the value to use |
| A side other than left, right, center or unknown | Refused. Map other spellings with `side_values` |
| A cell type name longer than 120 characters | Refused. Interventions and the API take at most 120. Shorten names with `cell_type_split` and `cell_type_max_parts` |
| A transmitter or sign value the sign rule does not cover | Refused |

**Weights are synapse counts.** Format 3 takes whole counts of at least 1. Region-level connectomes, normalised weights and fractional strengths are refused on purpose. Synapse thresholds, the explorer's fractions and the spiking model's weight per synapse all count synapses, so a weight of 0.37 has no meaning for them. Silently rounding such weights would change what the model computes without saying so. Support for other weight units would need its own dynamics and is left for a later format.

## Circuit format 3

A format 3 file is the format 2 layout (JSON, or NumPy for larger circuits) with these additions.

| Field | What it holds |
| --- | --- |
| `version` | 3 |
| `species` | The animal, free text |
| `provenance` | `dataset`, `release`, `specimen`, `license`, `coverage`, `citations` and `sources` are required. Each source needs its SHA-256. `build` names the importer and recipe, and `import_report` holds every check's count |
| `sign_rule` | `basis` (`transmitter`, `source` or `none`), a `text` saying where the rule comes from, and `signs`, a sign for every value of `lookups.transmitter`. A sign is 1, -1, 0 or null. Null means "other" |
| `weights` | The unit (`synapses`) and how the counts were formed |
| `defaults` | `body` (`fly` or `none`), `readout_types` (empty without a body), `input` (a super class or cell types, or null) and optional `suggested_parameters` with their label |

The neuron and edge arrays are the same as in format 2. `hop` counts synaptic steps from the default input when there is one, and is -1 otherwise. The attribute names of the loaded circuit (`CircuitData`) are unchanged, so code written for format 2 reads format 3 too.

## Sign rules

The fly circuits use one fixed rule. Acetylcholine excites, GABA and glutamate inhibit, and dopamine, serotonin, octopamine and unknown transmitters are excluded unless `other_transmitters` is `excitatory`. That rule is wrong for other animals. In mammalian cortex glutamate excites, for example.

A format 3 file carries its own rule, and every part of DigitalFly reads it, from the model and the explorer to exports and the methods draft. The three bases are

- **transmitter**. The source gives a transmitter per neuron and the recipe gives a sign per transmitter. These signs are assumed. `"table": "fly"` is shorthand for the fly rule. A mammal-style recipe writes `{"acetylcholine": 1, "glutamate": 1, "gaba": -1}`.
- **source**. The source gives a sign class per neuron, such as excitatory or inhibitory, and the recipe maps each class to a sign. These signs are as data-derived as the source.
- **none**. The source gives neither. Every neuron's transmitter is `unknown` with sign null.

Null always means "other". It is 0 (the connection is left out) by default, and +1 when the model's `other_transmitters` is `excitatory`. So a circuit with no sign data computes nothing until you choose that assumption, and the open-loop experiment says so instead of returning silence.

## Circuits without a body

A circuit whose `defaults.body` is `none` has no steering readout. It describes a brain that DigitalFly cannot connect to a body. Such a circuit works in

- the open-loop experiment and its scan (below),
- the explorer (partners, routes and influence, with the file's sign rule in every result),
- the circuit view and the circuit list, where it shows its animal and "no body".

It is refused, with a sentence naming the circuit, wherever a turn command or the fly body is needed. That covers closed-loop runs and the Workbench, `hold`, bias curves, ablation scans of turning, robustness and readout tables, and the fly scorecard. Neuroglancer links are refused for every circuit that is not FlyWire v783 data, since its IDs are not in FlyWire's segmentation. Nothing returns a silent zero turn.

## Open-loop experiments

The open-loop experiment is the body-free form of "perturb X, measure Y". It works on every circuit, fly circuits included.

```python
from digitalfly import toolkit
from digitalfly.api.models import ConnectomeParameters
p = ConnectomeParameters(circuit="larva-winding2023", other_transmitters="excitatory", synapse_threshold=1, global_gain=.002)
result = toolkit.open_loop(p, manipulations=[{"name": "KC", "mode": "silence"}],
                           drive=[("sensory / olfactory", "both", .5)], measure=["MBON / MBON-e1"])
scan = toolkit.open_loop_scan(p, target=["MBON / MBON-e1"], drive=[("sensory / olfactory", "both", .5)], workers=2)
```

```sh
backend/.venv/bin/python scripts/toolkit.py open-loop --set circuit=larva-winding2023 --suggested \
  --drive "sensory / olfactory=0.5" --silence KC --measure "MBON / MBON-e1"
backend/.venv/bin/python scripts/toolkit.py open-loop-scan --set circuit=larva-winding2023 --suggested \
  --drive "sensory / olfactory=0.5" --target "MBON / MBON-e1" --workers 2
```

- **Drive** gives chosen cell types a sensor-style input from 0 to 1, on both sides or one (`TYPE@left=0.5`). Rate dynamics add input gain × value to those neurons' input. Spiking dynamics give them Poisson input at input gain × value × the input rate.
- **Manipulations** silence, scale or activate cell types, exactly as in closed-loop runs (`--silence`, `--scale TYPE=2`, `--activate TYPE=0.8`).
- The run lasts `ms` milliseconds from rest. Activity is averaged over the last `average_ms`, then compared with the same run without the manipulations, with the same drive and the same seed.
- Each row gives a measured cell type's mean activity without and with the manipulations, the change on each side, and flags for driven and manipulated types, whose change is set by the manipulation itself.
- The scan manipulates every cell type in turn (never the targets) and ranks them by the change in the targets' pooled mean activity.
- `--suggested` starts from the parameters a circuit's recipe suggests. They are engineered starting values, printed when used.

Reports are saved as JSON and CSV under `runs/toolkit/` with their provenance, as for every toolkit command.

To ask whether a result depends on the wiring, score the circuit against shuffled versions of it ([docs/NULLS.md](NULLS.md#circuits-without-a-body)). The [open-loop score](NULLS.md#the-open-loop-score) of `nulls` (`--open-measure` with `--open-drive`) needs no code and runs on every circuit, with or without a body.

## From the app and the API

The running app does all of this without a terminal. `GET /api/connectome/recipes` lists the committed recipes with their licence and citations, whether their sources are downloaded and verified on this computer, and whether their circuit is already imported. `POST /api/connectome/import` imports one by name as a background job, and downloads its checked sources first when asked to. It takes recipe names only, never a file path or an upload. It refuses while the live run or an experiment uses that circuit, and it never replaces a circuit that another tool wrote.

`POST /api/experiments/open-loop` and `POST /api/experiments/open-loop-scan` run the open-loop experiment and its scan as background jobs on any circuit. A request can start from the circuit's suggested parameters (`suggested`) and change any of them (`parameters`). Every cell type it names is checked against the circuit before anything is queued. The circuit list gives an imported circuit's default input and suggested parameters, and `GET /api/connectome/cell-types` lists its cell types for pickers. Results are saved under `runs/toolkit/app/` and read with `GET /api/reports`. [docs/USAGE.md](USAGE.md#experiments-and-reports-through-the-api) lists every endpoint.

## Walk-through: the *Drosophila* larva

### The source

Winding et al. 2023 (*Science* 379:eadd9330) reconstructed every neuron of the brain of one first-instar larva and published adjacency matrices and cell-type tables as supplementary data. The recipe `larva-winding2023` reads two of those files.

- **Data S1**, adjacency matrices labelled with neuron skeleton IDs. The recipe uses the all-to-all matrix, which sums the four compartment types (axo-dendritic, axo-axonic, dendro-dendritic and dendro-axonic).
- **Data S2**, the left and right homologous pairs with cell type, extra annotations and a level-7 cluster.

They come from the Europe PMC copy of the author manuscript (PMC7614541), which is licensed CC BY 4.0. Europe PMC's supplementary-files service is the most stable programmatic route found. PubMed Central's own file links now ask the browser to solve a challenge first, and the journal's site refuses scripts. The service builds a zip of all supplementary files on each request (about 11 MB including the PDF, a minute or two to start). Its own hash therefore changes, so `fetch` checks the two files inside it against their recorded sizes and SHA-256 hashes, keeps them (about 1.1 MB) and deletes the rest. The record is in `data/connectomes/downloads.json`.

Netzschleuder's `fly_larva` network carries the same data (2,956 nodes, 352,611 synapses over 110,677 neuron pairs, the same counts as below). It states no licence of its own, so the recipe uses the authors' files.

```sh
backend/.venv/bin/python scripts/import_connectome.py build larva-winding2023 --fetch
```

### What the circuit contains

| | |
| --- | --- |
| Neurons | 2,956. That is the 2,952 of the all-to-all matrix plus 4 of Data S2 that have no connections in it |
| Connections | 110,677 neuron pairs with 352,611 synapses, 1 to 121 per pair. 537 are self-connections (783 synapses), kept and counted |
| Cell types | 303. Each joins the S2 cell type and the parts of its annotation, at most five parts, so that every name fits 120 characters. One type merges two slightly different annotations. 346 matrix neurons missing from Data S2 form the type `unannotated` |
| Sides | 1,300 left, 1,310 right, 346 unknown (the unannotated neurons) |
| Super class | The 17 S2 cell types (sensory, PN, LN, KC, MBON, MBIN, LHN, DN-VNC and others), empty for the unannotated neurons |
| Cell class | The level-7 cluster of Winding et al., as `cluster N` (93 clusters) |
| Default input | Super class `sensory` (434 neurons) |
| Body | None. The larva has no body in DigitalFly |

### What it lacks

- **No transmitters or signs.** Data S1 and S2 give none, so the sign rule's basis is `none`. Every connection is "other". DigitalFly does not invent signs. To run anything you must choose `other_transmitters=excitatory`, which treats every synapse as excitatory. That is an assumption, and it is known to be false for parts of this brain.
- No electrical synapses, neuromodulation, or the ventral nerve cord. Descending neurons have no targets in the circuit.
- No body, so no behaviour.
- One animal, at one stage.

The default synapse threshold of 5 was chosen for FlyWire's automatically detected synapses. Larval synapses were annotated by hand and most pairs have few, so at 5 only 20,533 of the 110,677 connections (19%) remain. The runs below use threshold 1 and repeat the main result at 5.

### What the open-loop runs showed

All runs use rate dynamics, every connection counted excitatory, the 42 olfactory sensory neurons driven at 0.5 on both sides for 500 ms, and the mean of the last 100 ms. Numbers are dimensionless rates.

**Activity falls off with synaptic distance.** At global gain 0.002 and threshold 1, the mean rate is 0.063 in projection neurons, 0.128 in local neurons, 0.014 in Kenyon cells, 0.017 in mushroom-body output neurons, 0.016 in lateral horn neurons and 0.001 in descending neurons to the nerve cord.

**Silencing the Kenyon cells removes most mushroom-body output.** The pooled rate of the 23 MBON types (48 neurons) falls from 0.0165 to 0.0038 (−77%).

**A scan finds the same paths.** With the MBONs as targets, each of 280 cell types was silenced in turn. At gains 0.002 and 0.003 and thresholds 1 and 5, the order at the top was the same every time. First came the driven olfactory neurons, then the Kenyon cells, then the 74 unspecified local neurons (`LN`), then single projection-neuron and broad local-neuron types.

**Input on one side stays mostly on that side.** With the left olfactory neurons driven alone, left projection neurons reach 0.052 and right ones 0.009. Kenyon cells reach 0.011 and 0.002, MBONs 0.012 and 0.004.

**Without inhibition the network runs away.** At gain 0.01, 195 of the 303 types sit above 0.9, near the rate ceiling. Spiking dynamics run too (about 1 s for 500 ms). At the default 0.275 mV per synapse the olfactory neurons fire near 94 Hz and silencing the Kenyon cells lowers MBON firing by about a fifth. At 1 mV per synapse almost every type fires.

### What these results can and cannot mean

They show that the import is complete and that the circuit's wiring routes olfactory input through projection neurons and Kenyon cells to the mushroom-body output, mostly on the same side. That is a property of the published wiring, measured through a simple model. It mostly restates what the connectome paper and earlier anatomy describe.

They cannot say how the larva responds to odours. The model has no inhibition at all, while many larval local neurons are thought to be inhibitory. In this simulation, silencing the local neurons lowers MBON activity, and in the animal it might well do the opposite. The gains, the threshold and the drive are engineered, so the sizes of the changes have no biological unit. No result here has been compared with a recording. Treat these runs as a check that the brain loads and computes, and as a starting point for questions, not as findings about the larva.

## Limits of this version

- Weights must be whole synapse counts. Region-level and normalised connectomes are refused.
- Neuron IDs must be whole numbers, or are renumbered with their original names kept.
- A circuit without a body runs open loop only. There is no larval or worm body.
- A format 3 circuit may declare the fly body and a readout, and then runs closed loop like a FlyWire circuit, with its own licence and sign rule in exports and the methods draft. NWB column descriptions and the robustness report's scope sentence still say FlyWire. No committed recipe declares the fly body.
- Signs are per presynaptic neuron, as in the fly model. Sources that sign each synapse separately have to be summarised per neuron first.
