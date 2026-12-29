# Connectomes beyond the adult fly

Connectarium started as DigitalFly, one animal with one body. The brain layer is now open. Any wiring table of neurons and synapse counts can be imported as a circuit, whatever the animal, and run without a body in open-loop experiments and the explorer. So can a region-level connectome, where each node is a brain region and each weight a real number such as a fibre density ([below](#region-level-connectomes-circuit-format-4)). The first animal after the adult fly is the larva of *Drosophila melanogaster*, from the connectome of Winding et al. 2023. It comes with and without signs taken from published transmitter studies. The second is the nematode *Caenorhabditis elegans*, from Witvliet et al. 2021, added with a recipe and two small tables and no code of its own.

Nothing here changes the fly circuits. Format 1 and 2 files load and compute exactly as before, with FlyWire data, the fixed transmitter rule and the fly body.

## What each part is

| Part | Label | Where it comes from |
| --- | --- | --- |
| Neurons, cell types, sides and synapse counts | data-derived | The source tables, as the recipe maps them |
| Signs | data-derived, assumed or unknown | The sign rule the file carries. It says whether signs were given by the source, assumed from transmitters, or not known at all |
| Cell type names built from several columns | engineered grouping | The recipe joins annotation columns. The import report counts the types where this merges different annotations |
| Dynamics | engineered (rate) or published model (spiking) | The same models as for the fly, with the same global gains. Relative weights (format 4) run the rate model only, scaled by their spectral radius (engineered) |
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
- `neurons` and `edges`, the files and which columns hold what. `cell_type` may be a list of columns. `cell_type_split`, `cell_type_skip` and `cell_type_max_parts` shape names built from annotation columns. In an edge list, `pre_split` or `post_split` (such as `","`) lets one cell list several neurons. Each listed pair then counts the row's synapses, which is how synapse tables with one presynaptic site and several partners are counted.
- `neurons.transmitter_table`, a second file that names a transmitter per value of chosen neuron-table columns instead of per neuron (below).
- A relative file path is looked for in the download cache first and then next to the recipe, so a recipe can carry a small table committed beside it in `data/connectomes/tables/`.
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
| A weight that is not a whole number | Refused, with the reason below, unless the recipe declares relative weights (format 4) |
| A sign table that names one transmitter twice in different letter case | Refused |
| The same pair of neurons on several rows | Summed and counted, or refused with `duplicates` set to `error` |
| A neuron connected to itself | Kept and counted, or dropped with `self_loops` set to `drop` |
| A neuron without a cell type or a side | Refused, unless `missing_cell_type` or `missing_side` name the value to use |
| A side other than left, right, center or unknown | Refused. Map other spellings with `side_values` |
| A cell type name longer than 120 characters | Refused. Interventions and the API take at most 120. Shorten names with `cell_type_split` and `cell_type_max_parts` |
| A transmitter or sign value the sign rule does not cover | Refused |

**Weights are synapse counts.** Format 3 takes whole counts of at least 1. Normalised weights and fractional strengths are refused on purpose. Synapse thresholds, the explorer's fractions and the spiking model's weight per synapse all count synapses, so a weight of 0.37 has no meaning for them. Silently rounding such weights would change what the model computes without saying so. Real-valued weights have their own format, format 4, which says so in its header ([region-level connectomes](#region-level-connectomes-circuit-format-4)).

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
| `positions` | Optional. `unit` (`mm`), `space` (the coordinate space, in words) and a `text`. With it, `neurons.position` holds three numbers per node (NumPy files `neuron_position`, n × 3) |

The neuron and edge arrays are the same as in format 2. `hop` counts synaptic steps from the default input when there is one, and is -1 otherwise. The attribute names of the loaded circuit (`CircuitData`) are unchanged, so code written for format 2 reads format 3 too.

**Node positions.** A format 3 or 4 file may give each node a position in millimetres, with the coordinate space named. Only the geometry null reads them ([NULLS](NULLS.md#nulls-for-region-level-graphs)). Every other part of Connectarium ignores them, and only files imported from a recipe with positions have them, so other files are unchanged. The loader refuses a file whose positions lack the header block, have another unit, or are not three finite numbers within ±1,000,000 mm (a kilometre) for every node. The bound keeps every distance and its square finite, so no circuit, draw or report holds NaN or Infinity, and circuit and draw files are written as strict JSON. A recipe gives them with a `positions` block, either from three neuron-table columns or from a table of numbers in the neuron table's order.

```json
"positions": {"columns": ["x", "y", "z"], "unit": "mm", "space": "MNI152, 1 mm"}
"positions": {"file": "atlas/Consensus.mat", "format": "mat", "variable": ["S", "Matrices", [0, 3]], "unit": "mm", "space": "..."}
```

The import refuses positions that are not numbers or do not cover every row, refuses them with `unlisted_neurons` set to `keep` (the added nodes would have none), hashes a separate positions file among the sources, and reports the range and the pairs of nodes at one position.

## Sign rules

The fly circuits use one fixed rule. Acetylcholine excites, GABA and glutamate inhibit, and dopamine, serotonin, octopamine and unknown transmitters are excluded unless `other_transmitters` is `excitatory`. That rule is wrong for other animals. In mammalian cortex glutamate excites, for example.

A format 3 file carries its own rule, and every part of Connectarium reads it, from the model and the explorer to exports and the methods draft. The three bases are

- **transmitter**. The source gives a transmitter per neuron, or a transmitter table gives one per cell type, and the recipe gives a sign per transmitter. These signs are assumed. `"table": "fly"` is shorthand for the fly rule. A mammal-style recipe writes `{"acetylcholine": 1, "glutamate": 1, "gaba": -1}`.
- **source**. The source gives a sign class per neuron, such as excitatory or inhibitory, and the recipe maps each class to a sign. These signs are as data-derived as the source.
- **none**. The source gives neither. Every neuron's transmitter is `unknown` with sign null.

**Transmitter tables.** Most connectomes give no transmitter, but papers name the transmitter of many cell types. A transmitter table collects those facts in a CSV with the columns `column`, `value` and `transmitter`, plus any columns for people, such as the source and the evidence. Each row says that neurons whose `column` holds `value` use `transmitter`. The recipe lists the neuron-table columns to match in `transmitter_table.columns`, the most specific first, and `split` lets a value match one part of an annotation cell. The first column with a match decides. Neurons with no match get the rule's missing value, `unknown`. The import refuses a table whose rows disagree for one neuron, repeat a row or name a column not listed. It reports the rows that decided no neuron, which catches typos, and how many neurons each column matched. The table is recorded with its SHA-256 among the circuit's sources. `scripts/toolkit.py sign-coverage NAME` then counts the neurons, connections and synapses with a sign, by super class.

Null always means "other". It is 0 (the connection is left out) by default, and +1 when the model's `other_transmitters` is `excitatory`. So a circuit with no sign data computes nothing until you choose that assumption, and the open-loop experiment says so instead of returning silence.

## Circuits without a body

A circuit whose `defaults.body` is `none` has no steering readout. It describes a brain that Connectarium cannot connect to a body. Such a circuit works in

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

### Other gains

`open-loop-gains` runs one open-loop experiment again at other global gains with everything else held, to see whether what it found depends on that engineered setting.

```sh
backend/.venv/bin/python scripts/toolkit.py open-loop-gains --set circuit=fafb783-dna02 \
  --drive LC10a=0.5 --silence AOTU025 --measure DNa02
```

- Without `--gains` it runs nine, from a quarter of the experiment's own gain to four times it in steps of √2. `--gains 0.0005,0.002` names others. The experiment's own gain is always among them, and none goes above 1.
- At each gain the numbers are those of `open-loop` at that gain, to the last digit. The JSON has one row per type with a list of values in the order of `gains`, and the CSV has one line per type and gain.
- At high gains rates reach their ceiling of 1 and a change can disappear for that reason alone.
- Spiking dynamics have no global gain, and the gain of a brain run as fitted was chosen by its fit. Both are refused.

## Open loop over time

`open-loop-trace` is the same experiment watched as it runs. It records every measured part's mean activity through the run, with its left and right means where it has both sides, and takes a timetable of switches. A switch at a time in milliseconds can silence, scale or activate a part (on one side or both), release a part (end its manipulation), drive a part at a value or stop driving it.

```sh
backend/.venv/bin/python scripts/toolkit.py open-loop-trace --set circuit=larva-winding2023-signed \
  --set synapse_threshold=1 --set global_gain=0.002 --drive "sensory / olfactory=0.5" \
  --at "200:silence KC" --at "350:release KC" --measure "MBON / MBON-e1" --measure KC
```

```python
result = toolkit.open_loop_trace(p, drive=[("sensory / olfactory", "both", .5)], measure=["MBON / MBON-e1"],
                                 events=[{"at_ms": 200, "action": "silence", "cell_type": "KC"},
                                         {"at_ms": 350, "action": "release", "cell_type": "KC"}])
```

- **What is recorded.** Each measured part's mean activity at 0 ms, every `record_every_ms` and at the end, in the run with the changes and switches and in the run without the changes. The end-of-run table (`rows`) is the ordinary open-loop table over the last `average_ms`.
- **The run without the changes.** It keeps every drive and every drive switch and leaves out only the manipulations and their switches. The difference between the two runs is therefore what the manipulations did, under the same drive and seed. A drive switch alone changes both runs alike and shows no difference. The JSON and CSV call the two runs `baseline` and `manipulated`.
- **Switches.** A switch applies from the step that starts at its time, from 0 to one step before the end. It never resets the state, so a released part goes on from where it was. A rate clamped by activation relaxes from its clamp, and a spiking network gets its refractory period and unscaled weights back. Manipulations and drives given without a time hold from 0 ms. Two switches of one part at one time, releasing what is not on, switching on what is already on and times outside the run are refused, each in a sentence. All of these are engineered and labelled so.
- **Sides.** A switch for one side acts on that side only. When the part was changed on both sides, the other side stays as it was, so `--silence RMD --at "100:scale RMD@left=0.5"` leaves RMD's right silenced. A switch for both sides replaces whatever acts on either side. Releasing one side of a both-sides change ends that side and keeps the other. Drives and `stop-drive` work the same way, and two drive items for one part are refused, as the app refuses them. Each resolved switch lists what it replaced, ended and kept (`replaces`, `ends`, `keeps`) and says it in words (`effect`), in the JSON, the Markdown and on the page. The result is the same, bit for bit, as a run that gives the same per-side changes by hand. A part with neurons on neither side cannot be split this way, and a one-side switch of its both-sides change is refused.
- **Size.** A trace keeps at most 50,000 numbers (samples × parts) and 1,000 samples. Without `--record-every` the interval is the finest of 1, 2, 5, 10, 20, 25, 50, 100 ms and so on that keeps about 250 samples and the cap. A run that would need fewer than 20 samples is refused, with the number of parts that does fit for that run length. A 500 ms run takes the worm and the human cortex at 251 samples, the larva's 303 cell types at 101 and the fly circuits' 1,257 and 1,650 at 26. The whole brain (8,827 types) needs a measure list. The saved series keep nine significant digits.
- **What it costs.** Two runs of `ms` steps, as for `open-loop`, plus loading the brain. Measured on the reference laptop with other work running, a step took 0.02 to 0.14 ms with rate dynamics and 0.14 to 0.32 ms with spiking dynamics for the worm, the human cortex (rate only), the larva and the fly circuits. An independent measurement found 0.24 to 0.39 ms for spiking. The whole brain took about 4.4 ms (rate) and 7.8 ms (spiking) a step. The page gives a generous estimate before it starts, and a running job shows how long it has run and how far it is.
- **Checks.** With no switches, the end table is `open-loop`'s, number for number, and the samples of the last `average_ms` average to it within 1e-12 (`record_every_ms=1`). Chunks and the recording interval never change the dynamics, spiking runs repeat with their seed, and one thread or four give the same bytes (`backend/tests/test_open_loop_trace.py`).
- **Files.** Markdown with the switches (what each replaced, ended and kept) and the end table, compact JSON whose `trace` holds the series, and a CSV in long form (one row per time, part and side, with both runs and their difference) or wide form (`--csv wide`, one row per time). An agent's `get_report` gives a trace's size and where its series are, not the series.

In the larva example above, MBON-e1 has a mean activity of 0.0044 at 200 ms in both runs. With the Kenyon cells silenced it falls to 0.00034 by 250 ms and to 2.0e-6 by 350 ms. Once they are released it comes back to 0.0029 by 400 ms and 0.0044 by 500 ms, against 0.0044 in the run without the change. That restates the wiring through an engineered model and describes this simulation, not the larva.

`step_open_loop(model, interventions, drive, steps, start_ms, record_every_ms, parts, window_from_ms, window_total)` advances a running model a chunk at a time with the switches given at each call, and `open_loop_trace` is built on it, so a live view can drive the same stepping.

## A brain live

The **Live brain** page (`#/simulate/live-brain`) runs any brain with no body while you watch, and lets you switch parts off and on as it runs. It is open loop over time, cut into chunks that the page asks for one after another (`digitalfly/live.py`). The fly's **Live circuit** page is something else. It shows the walking fly's own circuit as it steers its body on the Workbench.

- **What runs.** Two runs from rest with the brain, parameters, seed and drive you choose, one with the changes and one without them, as in a trace. Each request brings the switches to apply from the run's time now, in the trace's words (silence, scale, activate, release, drive, stop-drive, on one side or both), and `open_loop_timetable` reads the whole timetable so far. A switch never resets the state. A switch made before the first step changes what holds from 0 ms instead, resolved as the timetable resolves a switch, so moving a drive or letting go of a part kept from a start again works at once. It is not a timed switch, and a saved run lists it with the changes and drive from the start. Both runs are stepped by `step_open_loop`, so a live run advanced in any chunks, with switches at any chunk boundary, gives the same series, bit for bit, as `open-loop-trace` run in one go with the same timetable. `backend/tests/test_live.py` checks this for rate and spiking dynamics on a fly circuit, a synthetic brain, an edited brain, a fitted brain run as fitted and, where they are imported, the worm and the human cortex.
- **Limits.** A live run keeps a trace's limits, so it can always be saved. It runs to 10,000 ms at most, makes at most 64 switches and holds at most 32 changes at once, with at most 32 parts driven. Each brain records every 1, 5 or 25 ms, the finest interval that keeps its numbers per simulated millisecond (parts × 2 runs × mean, left and right) within 2,500. That is 1 ms for the worm, the human cortex and the larva, 5 ms for the fly circuits and 25 ms for the whole fly brain. One request steps at most 1,000 ms, or what takes about 4 seconds on this computer. At most 4 live runs go at once. A fifth ends the one idle longest if it has been idle for 15 seconds, and is refused otherwise, so starts that arrive together never push each other out. A run nobody asks about for 2 minutes ends, and its memory is given back. The memory a start needs is checked and held before its models are built, one start at a time, and a start that would take the live runs past about 1,200 MB or past half the memory free is refused without ending any other run. Twelve whole-brain starts at once gave four runs and eight refusals.
- **The pace.** The page slows the run to a pace a person can follow, 10, 25, 50, 100 or 200 simulated ms per second, 50 at first. Rate dynamics settle within about 100 ms, so at 50 a silence spreads over a second or two. The page asks for about a tenth of a second of the run at a time, a little before it needs it, and draws between samples. Beside the time it says the pace it really plays at, which is lower when a brain cannot keep the one chosen. The pace changes no number.
- **When a switch lands.** A switch applies from the run's time at the next request, a little ahead of the time shown. Until the time shown reaches it, the page shows it as waiting ("silences KC from 349 ms"), and the red ring, what is switched, the count and the log change when the time shown gets there, with a ring that widens from the part. Measured from the click on this computer, a switch landed in 0.17 to 0.24 s at every pace on the worm, the larva and the human cortex. On the steering circuit it landed in 0.14 to 0.29 s from 25 to 200 ms a second and in 0.6 to 0.9 s at 10, because it records every 5 ms. On the whole fly brain, which records every 25 ms, it landed in 1.1 to 1.2 s at 25, 0.5 to 0.6 s at 50 and 0.3 to 0.4 s at 100. Pause plays out what was already fetched and stops, so the time shown, the run's time and what a save keeps are one number. The first switch that changes a part shows the difference from the run without the changes, once, with a way back.
- **What it costs here.** Measured on the reference laptop through the running app with other work going on, for both runs together, per simulated millisecond. Rate dynamics took 0.05 ms for the worm and the human cortex, 0.22 ms for the signed larva, 0.21 ms for the 4,000-neuron steering circuit and 5.6 ms for the whole fly brain. Spiking dynamics took 0.31 ms (worm), 0.70 ms (larva), 0.61 ms (steering circuit) and 12.4 ms (whole fly brain). With the round trips, the whole fly brain keeps about 176 simulated ms a second with rate dynamics and 80 with spiking, so it runs at the slower paces, and every other brain keeps every pace with room to spare. A whole-brain request of 25 ms answers about 280 kB. Memory, measured again apart from the brain's file: a live run of a small brain adds at most about 11 MB. The whole fly brain's file takes about 90 MB once, shared by every run of it, and each whole-brain run then took 60 to 156 MB with rate dynamics and 100 to 125 MB with spiking, started one after another. Four started together from threads took about 245 MB each. The estimate the guard uses (about 180 MB for rate and 250 MB for spiking on the whole brain) is set above these.
- **The Workbench.** Requests run in the server's thread pool, never on its event loop. With the toy fly running on the Workbench and a whole-brain live run stepping as fast as it could, the Workbench's messages still came every 104 ms (median, against 103 ms without it, and the same with spiking dynamics) and the fly stepped 24.7 times a second (against 24.6).
- **In order, once.** Each request carries the run's sequence number. The same request again, after an answer that was lost, gets the same answer without a second step. Any other request out of order is refused, which is how a second tab playing the same run finds out. Two requests at once wait for each other.
- **What ends a run.** Its page ending it, 2 minutes with no request, room for a newer run, or its brain's file being deleted, rebuilt, changed on disk or no longer readable, each with a sentence. While a live run uses a brain, deleting or replacing it as an edit or a fit, importing a recipe over it and building a circuit of its name are refused, with the Live brain page named (`GET /api/edits/busy` lists it).
- **When the app no longer has a run.** The page checks on its keepalive and when the tab is shown again, and says so at once. What it drew stays on screen as the record of what was seen, and it can run the same timetable again from rest to the same time in a new run (the model is deterministic, so the numbers are the same), open it as an experiment, or save it through the trace job from what it holds. The page says the idle rule in one line under the transport.
- **Saving.** **Save this run** starts the ordinary trace job with the run's seed, parameters, drive and changes from 0 ms, its switches at their times and its run length so far. The saved numbers come from the same code path as any trace and anyone can run them again from the command line. The report keeps every part when that leaves at least 100 samples, and otherwise up to 64 parts (those kept drawn, switched, driven and those that moved most), at the finest interval that is a whole number of the run's own and fits the trace's cap of 50,000 numbers and 1,000 samples. Its series are the page's at those times, to nine significant digits. **Open as an experiment** carries the brain, its drive and every switch at its time into the Open loop form instead.
- **On the page.** The brain map is the stage, painted from the newest samples at each animation frame, by activity (ochre, on a log scale from a thirtieth of the top) or by its difference from the run without the changes (blue where it is less active, ochre where it is more). The scale follows the parts that are neither driven nor switched, so those set by hand are painted at full depth and the spread to the rest shows. A part is switched from its card, which opens from the map, from a search of every part by name or as a saved set. What is switched by hand now is ringed in red on the map and listed with a way to let go. Traces of the parts kept drawn, the parts switched and the parts that moved most since the last switch grow below it, against the run without the changes, with a window that scrolls and can be dragged back. Space runs and pauses. The page reads the newest numbers aloud only when asked. The numbers it draws are float32, and the run itself keeps float64.

Agents do not need a live run. They run `open-loop-trace` with the same switches (`--at`), which gives the same numbers, and the MCP server has no live tools. The live endpoints are listed in [USAGE](USAGE.md#experiments-and-reports-through-the-api). As everywhere, the structure and signs come from the circuit's labels, the dynamics, drive, switches and pace are engineered, and results describe this simulation, not the animal.

## From the app and the API

The running app does all of this without a terminal. `GET /api/connectome/recipes` lists the committed recipes with their licence and citations, whether their sources are downloaded and verified on this computer, and whether their circuit is already imported. `POST /api/connectome/import` imports one by name as a background job, and downloads its checked sources first when asked to. It takes recipe names only, never a file path or an upload. It refuses while the live run or an experiment uses that circuit, and it never replaces a circuit that another tool wrote.

`POST /api/experiments/open-loop`, `POST /api/experiments/open-loop-trace` and `POST /api/experiments/open-loop-scan` run the open-loop experiment, the same over time and its scan as background jobs on any circuit. A request can start from the circuit's suggested parameters (`suggested`) and change any of them (`parameters`). Every cell type it names is checked against the circuit before anything is queued. The circuit list gives an imported circuit's default input and suggested parameters, and `GET /api/connectome/cell-types` lists its cell types for pickers. Results are saved under `runs/toolkit/app/` and read with `GET /api/reports`. [docs/USAGE.md](USAGE.md#experiments-and-reports-through-the-api) lists every endpoint.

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
| Body | None. The larva has no body in Connectarium |

### What it lacks

- **No transmitters or signs.** Data S1 and S2 give none, so the sign rule's basis is `none`. Every connection is "other". Connectarium does not invent signs. To run anything you must choose `other_transmitters=excitatory`, which treats every synapse as excitatory. That is an assumption, and it is known to be false for parts of this brain. The recipe `larva-winding2023-signed` adds signs from published work for the cell types that have them ([below](#signs-from-published-transmitters)).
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

### Signs from published transmitters

The recipe `larva-winding2023-signed` reads the same two files and adds a transmitter table, `data/connectomes/tables/larva-winding2023-transmitters.csv`. The unsigned recipe is unchanged.

```sh
backend/.venv/bin/python scripts/import_connectome.py build larva-winding2023-signed --fetch
backend/.venv/bin/python scripts/toolkit.py sign-coverage larva-winding2023-signed
```

**Where the transmitters come from.** Winding et al. 2023 give no transmitter per neuron, and neither does any table deposited with the paper. The table is therefore a compilation of 51 rows from papers on the larva, each with the paper, the evidence and the sentence or table that states it.

| Cell types | Transmitter | Evidence | Source |
| --- | --- | --- | --- |
| DAN-c1, d1, f1, g1, i1, j1, k1 | dopamine | measured in the cell type (antibody staining of matched lines) | Eichler et al. 2017 |
| OAN-e1, g1 | octopamine | measured in the cell type | Eichler et al. 2017 |
| MBON-a1, a2, c1, e1 | acetylcholine | measured in the cell type | Saumweber et al. 2018, Supplementary Table 1 |
| MBON-b1, b2, d1, g1, g2, h1, h2, m1 | GABA | measured in the cell type | Saumweber et al. 2018 and Eichler et al. 2017 |
| MBON-e2, i1, j1, k1 | glutamate | measured in the cell type | Saumweber et al. 2018 and Eichler et al. 2017 |
| APL | GABA | measured in the cell type | Eichler et al. 2017 |
| FBN-7, FB2N-19 | acetylcholine | measured in the cell type | Eschbach et al. 2020 |
| FBN-23, FAN-7 | GABA | measured in the cell type | Eschbach et al. 2020 |
| FB2N-11, FB2N-18 | glutamate | measured in the cell type | Eschbach et al. 2020 |
| Broad LNs (D1, D2, T1 to T3), Choosy LNs, Keystone | GABA | measured for the class or the cell type | Berck et al. 2016 |
| Picky LNs 0 to 4 | glutamate | measured for the class ("at least 4 of the 5") | Berck et al. 2016 |
| Visual projection neurons (nc-LaNs, 5th-LaN, pOLP, PVL09) and photoreceptors | acetylcholine | measured in the cell type, or for the class | Larderet et al. 2017 |
| SP2-1 | serotonin | measured in the cell type | Larderet et al. 2017 |
| Olfactory receptor neurons and uniglomerular projection neurons | acetylcholine | measured for the class (ChAT "in subsets of olfactory ... afferents and in many of the projection neurons") | Python and Stocker 2002 |
| Kenyon cells | acetylcholine | inferred (cholinergic in the adult) | Eichler et al. 2017 |

Data S2 names most of these types. The antennal-lobe local neurons and SP2-1 sit among its unnamed neurons, so their rows match the skeleton ID of the left neuron of each pair. Those IDs come from the neuron names in the public L1EM CATMAID of Virtual Fly Brain, which the table notes for each row. That service states no licence, so only the identities were used, not its transmitter annotations. Those annotations also disagree with each other in places. The table leaves out what could not be checked in a paper. That covers the remaining MBONs, MBIN-b1, b2, e1, e2 and l1, most feedback and feedforward neurons, the lateral horn and convergence neurons, multiglomerular projection neurons, and the gustatory, gut, respiratory and thermal sensory neurons. Those neurons are `unknown`.

**The sign rule.** Acetylcholine +1, GABA −1, glutamate −1, and dopamine, octopamine, serotonin and unknown null ("other").

- Acetylcholine excites. In larval central neurons it gives large excitatory responses blocked by the nicotinic antagonist D-tubocurarine (Rohrbough and Broadie 2002).
- GABA and glutamate inhibit. Both give inhibitory responses in larval central neurons that reverse near rest and are blocked by the chloride-channel blocker picrotoxin (Rohrbough and Broadie 2002). Glutamate inhibits through the glutamate-gated chloride channel GluClα in the adult antennal lobe (Liu and Wilson 2013). The larval recordings are from motor neurons of the nerve cord, and the GluClα evidence is adult, so both are carried over to the larval brain as assumptions.
- Dopamine, octopamine and serotonin get no sign. Their effect depends on the receptor and on volume release, and Eichler et al. 2017 describe two concurrent modes of action for the MBINs.

These signs are assumed from published transmitter identity, by cell type or class. They are not measured synapse by synapse, and one transmitter can act through several receptors.

**Coverage.** Saved by `sign-coverage` under `runs/toolkit/larva-signs/`. Signed means the presynaptic neuron has a sign. Connections and synapses are counted by their presynaptic neuron.

| Super class | Neurons signed | Synapses signed |
| --- | --- | --- |
| KC | 144 of 144 | 41,411 of 41,411 (100%) |
| MBON | 32 of 48 | 10,331 of 13,608 (76%) |
| LN | 32 of 110 | 12,546 of 23,736 (53%) |
| sensory | 71 of 434 | 15,785 of 30,127 (52%) |
| PN | 52 of 206 | 13,086 of 42,343 (31%) |
| MB-FBN | 8 of 108 | 1,885 of 22,509 (8%) |
| MBIN | 0 of 28 (18 have an amine) | 0 of 7,691 |
| Every other super class | 0 | 0 |
| All | 339 of 2,956 (11%) | 95,044 of 352,611 (27%) |

339 neurons have a sign and 20 more have an amine, so 359 of 2,956 have a known transmitter. 21,896 of the 110,677 connections (20%) have a signed presynaptic neuron. Of the signed synapses 75,325 are excitatory and 19,719 inhibitory. At the default threshold of 5 synapses, 5,801 of 20,533 connections (28%) and 64,849 of 199,695 synapses (32%) are signed. The signed part is the olfactory pathway and the mushroom body. Lateral horn, convergence, descending and pre-descending neurons have none.

### What changes with signs

The same open-loop runs as above, rate dynamics, threshold 1, olfactory sensory neurons driven at 0.5 for 500 ms, mean of the last 100 ms. The signed circuit runs twice. With `other_transmitters=excluded` the neurons without a sign drop out. With `excitatory` they count as excitatory, as before. Every number is from the JSON files in `runs/toolkit/larva-signs/`.

| Gain 0.002 unless stated | All excitatory (unsigned recipe) | Signed, unknown excluded | Signed, unknown excitatory |
| --- | --- | --- | --- |
| Mean rate in PNs, LNs, KCs | 0.063, 0.128, 0.014 | 0.021, 0.049, 0.0038 | 0.022, 0.051, 0.0043 |
| Mean rate in MBONs, LHNs | 0.017, 0.016 | 0.0028, 0.0019 | 0.0046, 0.0055 |
| Cell types with any activity | 302 of 303 | 202 | 293 |
| MBONs with the Kenyon cells silenced | −77% | −98% | −74% |
| MBONs with the 74 unnamed local neurons (`LN`) silenced | **−42%** | **+36%** | **+41%** |
| Left drive only, PNs left and right | 0.052 and 0.009 | 0.020 and 0.001 | 0.021 and 0.001 |
| Left drive only, MBONs left and right | 0.011 and 0.004 | 0.0025 and 0.0005 | 0.0038 and 0.0009 |
| Types above 0.9 at gain 0.01 | 195 | 20 | 117 |

- **The local neurons now hold back mushroom-body output.** Without signs, silencing the 74 unnamed local neurons lowered MBON activity. With signs it raises it, in both versions, at gains 0.002 and 0.003 and at threshold 5 (+25% to +66% in the scans). 24 of those 74 neurons are the identified antennal-lobe local neurons, all inhibitory under the rule. The other 50 have no sign. Silencing the Broad D1 pair or APL also raises MBON activity now.
- **The Kenyon cells still carry most of the output.** The scans still rank the olfactory neurons and the Kenyon cells first. With unknown signs excluded, silencing the Kenyon cells removes almost all MBON activity, because the other routes run through neurons without a sign.
- **Activity no longer runs away as far.** At gain 0.01, 195 types sat near the ceiling without signs. With signs, 117 do when unknown counts as excitatory and 20 when it is excluded. Inhibition from about 20,000 signed synapses slows the runaway but does not stop it, since most of the circuit is still unsigned.
- **Excluding unknown signs cuts the circuit off.** Only 202 types carry any activity, because the drive cannot pass through neurons without a sign. Lateral horn and descending neurons fall to almost nothing.
- **Input on one side stays on that side**, more strongly than before.

### What the signed runs can and cannot mean

They show what the published transmitters change in this model. The sign of the local-neuron effect is the clearest case. In the all-excitatory run it came out opposite to what an inhibitory local neuron does, and with published signs it does not. That makes the signed recipe the better starting point for questions about the olfactory pathway and the mushroom body.

They still cannot say how the larva responds to odours. 89% of the neurons have no sign, and the two ways of handling them give different numbers. Signs are per cell type, taken from staining of matched lines, from class statements or, for the Kenyon cells, from the adult. Glutamate and GABA are treated as inhibitory everywhere, although a transmitter's effect depends on its receptor. Amines have no effect at all here, and learning, neuromodulation and electrical synapses are absent. The gains, the threshold and the drive are engineered and nothing is compared with a recording. These remain results about the simulation, not the animal.

## Walk-through: *C. elegans*

The worm is the second animal, added with a recipe, a download record and two compiled tables. It needed two generic importer options, both described above, and no code for the worm. Edge cells may list several partners (`post_split`), and tables may sit next to the recipe.

```sh
backend/.venv/bin/python scripts/import_connectome.py build celegans-witvliet2021 --fetch
```

### The source and its licence

Witvliet et al. 2021 (*Nature* 596:257) reconstructed the nerve ring and ventral ganglion of eight isogenic hermaphrodites from the first larval stage to adulthood. The recipe uses dataset 8, a young adult at 45 hours. The paper's own supplementary tables carry no open licence. The same synapse tables are deposited with the EM volumes on BossDB, and the DataCite record of that dataset's DOI (10.60533/BOSS-2020-FQI7) states CC BY 4.0. The recipe downloads that file, `vast_export_ID.zip` (470,480 bytes, SHA-256 `4afe7431…74ca`), from BossDB's public bucket and reads `Dataset8_synapse_key.csv` inside it.

Other candidates were checked and set aside. The Cook et al. 2019 tables and their WormWiring copies carry no open licence. Varshney et al. 2011 is CC BY, but its data sits on WormAtlas, whose terms could not be read. OpenWorm's packages are MIT for their code but bundle other publishers' files without a separate data licence. Netzschleuder's worm entries state no licence. The Brittin et al. 2021 deposit on Zenodo (CC BY 4.0) covers the adult nerve ring and parts of the nerve cords, but as raw database dumps that need cleaning. It is the candidate for a later recipe with more of the motor circuit.

### Decisions

- **Animal and stage.** One young adult hermaphrodite, dataset 8. The other datasets are other stages and are not used.
- **Chemical synapses only.** Each row of the table is one presynaptic site with its partners listed. Each listed partner counts one synapse, the way the paper's supplementary tables count polyadic synapses. Checked against the paper's Supplementary Table 2 for dataset 8 (used only for the check), 2,165 of its 2,186 pairs have the same count, 21 have one synapse more in the deposited file, and the deposited file has 24 more pairs, all with fragments, the unidentified process or self-connections. The table has no gap junctions, the authors left them out of their analyses, and the model has no electrical synapses. Many worm circuits rely on gap junctions, including parts of the touch circuit.
- **Names, cell types and sides.** Neurons are named as in the worm literature (AVAL). The import numbers them 1 to 180 and keeps the names. The cell type is the neuron class from Wang et al. 2024 (AVAL and AVAR are AVA). The side is left or right for a final L or R and center otherwise, as for AVM, DVA or RMED. These come from `data/connectomes/tables/celegans-witvliet2021-neurons.csv`.
- **What is left out.** Body-wall muscles, glia, unnamed fragments and one unidentified process are partners in the table but not neurons. The import drops their 42 names and counts them. There are no pharyngeal neurons, because the pharynx is outside the volume, and none of the motor neurons of the ventral and dorsal cords. With the muscles dropped, nothing measures motor output.

### Signs

Transmitters come from Supplementary File 2 of Wang et al. 2024 (*eLife* 13:RP95402, CC BY 4.0), which gives the transmitters of all 302 hermaphrodite neurons from reporter alleles. `data/connectomes/tables/celegans-wang2024-transmitters.csv` keeps, for each of the 118 classes, the classical fast transmitters listed (acetylcholine, glutamate, GABA, including dim ones, which are noted). A class with none gets its amine if it has one, and `unknown` otherwise. Orphan neurons, uptake-only neurons and the betaine-only ASI and CAN are unknown.

The rule is acetylcholine +1, glutamate +1 and GABA −1. Counting glutamate as excitatory is an assumption, chosen as the default because without it the touch and nociceptor neurons drive nothing ([below](#what-the-open-loop-runs-showed-1)). Its basis is in three findings. The command interneurons AVA, AVB, AVD, AVE and PVC express up to six ionotropic glutamate receptor subunits (Brockie et al. 2001). The AMPA-type receptor GLR-1 acts in the synaptic targets of the glutamatergic ASH neurons and is needed for withdrawal from nose touch and other mechanical stimuli (Hart et al. 1995, Maricq et al. 1995). A prediction from receptor expression (Fenyves et al. 2020) puts 5% of glutamatergic synapses as inhibitory.

The rule is known to be wrong at some synapses. AWC inhibits AIY through glutamate-gated chloride channels, while it excites AIB through AMPA-type receptors (Chalasani et al. 2007). Chalasani et al. 2010 name the channel at AIY as GLC-3, and their results suggest that AWC's synapses onto AIA are inhibitory too, with GLC-3 involved. The model counts all three AWC synapses as excitatory. Acetylcholine can inhibit too, through ACC chloride channels, and the same prediction puts 30% of cholinergic synapses as inhibitory. The four classes with acetylcholine and glutamate (AFD, DVA, PVN and M5) count as excitatory, since both their transmitters do. SMD, with acetylcholine and GABA, the amines and the unknown classes stay "other". `other_transmitters=excitatory` also counts those as excitatory, a further assumption.

Before this default, glutamate was "other" and every glutamatergic connection was left out unless `other_transmitters=excitatory` was chosen. The worm circuit built from the recipe changed with it (its SHA-256 and sign rule, not its wiring), so earlier saved worm runs with `excluded` give other numbers. Runs with `excitatory` are unchanged.

The rule's sources are Brockie et al. 2001 (doi:10.1523/JNEUROSCI.21-05-01510.2001), Hart et al. 1995 (doi:10.1038/378082a0), Maricq et al. 1995 (doi:10.1038/378078a0), Chalasani et al. 2007 (doi:10.1038/nature06292), Chalasani et al. 2010 (doi:10.1038/nn.2526) and Fenyves et al. 2020 (doi:10.1371/journal.pcbi.1007974). The recipe's citations give them in full.

### What the circuit contains

| | |
| --- | --- |
| Neurons | 180 in 80 classes (left, right and center) |
| Connections | 1,939 neuron pairs with 7,125 synapses. 5 are self-connections (7 synapses), kept and counted |
| Dropped | 42 partner names that are not neurons |
| Signed | 154 of 180 neurons, 1,580 of 1,939 connections (81%) and 6,160 of 7,125 synapses (86%). 5,909 synapses excitatory, 251 inhibitory. 56 neurons are glutamatergic and 5 more have acetylcholine and glutamate. The 26 without a sign are SMD, the dopamine neurons and the classes of unknown transmitter |
| Default input | None. Choose the driven types in each run |
| Body | None |

### What the open-loop runs showed

Rate dynamics, threshold 1, gain 0.01, the named types driven at 0.5 on both sides for 500 ms, mean of the last 100 ms. The runs use the recipe's rule with `other_transmitters=excluded`, so glutamate excites and the 26 neurons without a sign are left out. Each was repeated with `excitatory`, which changes the numbers below by at most 0.001 except where stated. Every number is from `runs/toolkit/worm/`.

- **Sensory input now reaches the interneurons.** The touch receptor neurons ALM and AVM and the nociceptor ASH are glutamatergic. When glutamate was unsigned, driving them with `excluded` left every other type at 0. With glutamate excitatory, driving ASH leaves only AVL at 0.
- **Nociceptor input reaches the backward command interneuron first.** Driving ASH gives AVA 0.097, AIA 0.069, AVB 0.065, AVD 0.063, AIB 0.057 and PVC 0.005. AVA is ASH's largest target in the wiring (36 of 171 synapses), and the scan with AVA as target ranks ASH first, then ADL and AIB. This matches the textbook route from ASH to AVA. With `excitatory`, RIA rises from 0.024 to 0.043, through its unsigned inputs.
- **Anterior touch does not favour backward movement here.** Driving ALM and AVM gives PVC 0.084, AVB 0.046, AVD 0.020 and AVA 0.004. In the chemical wiring of this volume ALM and AVM send 33 synapses to PVC, 13 to AVB and 6 to AVD. Silencing AVD leaves AVA unchanged. The scans rank the driven ALM and AVM first for PVC, AVM and then PVC for AVB, and PVC first for AVA. Chalfie et al. 1985 found two pathways for anterior touch, through AVD and through AVB. In the animal anterior touch makes it move backward, and in this model the forward command interneurons AVB and PVC are the most active.

**What changed and what still does not match.** Counting glutamate as excitatory lets the sensory neurons drive the circuit without the blanket assumption for every unsigned neuron, and the two runs now differ only through the 26 neurons without a sign. It does not change the touch result. The model still lacks gap junctions, on which parts of the touch circuit rely, and it counts every glutamatergic synapse as excitatory, including the inhibitory AWC synapses onto AIY and, as suggested, AIA. Either could explain why anterior touch drives the forward interneurons here. The run cannot tell which.

### What these results can and cannot mean

They show that a second animal imports through a recipe alone, that its counts match the paper's own count, and that the open-loop tools run on it. The ASH result agrees with known anatomy and the touch result does not agree with behaviour, which is a useful warning. A model with only chemical synapses and transmitter-based signs does not recover the worm's touch response.

They cannot say what the worm's neurons do. The worm relies on gap junctions and graded potentials, the volume covers only the head, glutamate's sign is an assumption that is wrong at some synapses, and the gains and drive are engineered. Results describe the simulation, not the animal.

## Region-level connectomes (circuit format 4)

A network-neuroscience connectome has brain regions as nodes. Its weights are real numbers such as streamline counts or fibre densities from diffusion imaging. They are not synapse counts, and Connectarium never treats them as such. They live in circuit format 4, which is format 3 with two differences. Its `version` is 4, and its `weights` block declares `"unit": "relative"` with a `quantity` that says what each weight is. Older versions do not know version 4, so they refuse the file instead of reading a density as a count. A format-3 file that holds fractions is refused with a sentence that points to format 4. A format-3 file whose weights block names another unit is refused the same way.

A format-4 circuit has no body. Each node is a "neuron" in the code. The recipe chooses what its cell type, side and super class are. The walk-through below makes the region's name the cell type, its hemisphere the side and its resting-state network the super class, so the left and right copies of a region form one type, as fly cell types do.

### What each part of Connectarium does with relative weights

| Part | With relative weights |
| --- | --- |
| Loading a file | Weights must be finite numbers above 0. The header must declare `"unit": "relative"` and a quantity, and the body must be `none` |
| Rate dynamics | Handled. Weights are divided by their spectral radius ([below](#dynamics-on-relative-weights)) |
| Spiking dynamics | Refused by name. The spiking model of Shiu et al. 2024 adds a fixed voltage per synapse, and a density has no synapses |
| `synapse_threshold` | Must be 1, which keeps every connection. Any other value is refused by name. No weight threshold is offered |
| Open-loop experiment and scan | Handled, rate dynamics only. Results carry a `weights` block with the scale used and the coupling's spectral radius, and a `weights` label |
| Explorer partners, routes and influence | Handled. Rows give the summed `weight` and leave `synapses` empty (null). Fractions are shares of input or output weight. Threshold 1 only. The app's Explorer page shows weights, nodes and every connection, and never the word synapses, for such a graph |
| Cell-type paths and the circuit view | Handled. The view's sums of weights stay real numbers and a `weights` block says the `synapses` fields hold weights |
| `sign-coverage` | Handled. Weight columns replace synapse columns |
| Null families | Handled, with weights in place of synapse counts. `strength` groups weights into equal-count bins. An undirected circuit is rewired as unordered pairs, so every draw stays symmetric. `strength-sa` keeps strengths approximately and `geometry` keeps connection lengths per bin ([NULLS](NULLS.md#relative-weights)) |
| Node positions | Optional. Read only by the `geometry` null |
| Preservation report | Exact. Sums of relative weights use correctly rounded sums, so a permutation of the same weights sums to the same last bit |
| Re-tuning and the built-in turn scores | Refused, as for every circuit without a body |
| Closed-loop runs, Workbench, `hold`, bias curves, ablation, robustness, readouts, scorecard | Refused, as for every circuit without a body |
| Exports, NWB and the methods draft | Not reached. They need a closed-loop run, which is refused |
| FlyVis bridge and Neuroglancer | Refused. They need FlyWire neurons |
| The importer | Reads relative weights, never rounds them and reports what it found ([below](#importing-relative-weights)) |
| The app's experiment API | Checks the circuit's weights before anything is queued, refusing spiking dynamics and thresholds above 1 with the hint to use the suggested parameters |
| The GPU backend | Rate dynamics run. Spiking is refused as above |

### Dynamics on relative weights

This section's choices are engineered. Nothing in them is fitted to data.

**The unit.** Every circuit runs the same rate unit, an Euler update every 1 ms with r += dt/τ × (clip(W r + input, 0, 1) − r). With relative weights W_ij = sign(j) × weight(j → i) ÷ ρ × global gain. Here ρ is the spectral radius of the nonnegative matrix of the weights the model uses, self-connections included.

**Why the spectral radius.** It makes the global gain mean one thing on every dataset. The gain is then the spectral radius of |W|. Below 1 the linear part of the dynamics is stable, so activity spreads, decays and settles. At 1 the slowest mode no longer decays and activity grows until the rate ceiling holds it. Gains above 1 are outside the parameter's range. Without the scaling the default gain of 0.001 would mean almost nothing on fibre densities near 0.01 and runaway on streamline counts in the thousands. With it, multiplying every weight by a constant changes nothing, which a test checks. A graph without a cycle has ρ = 0, and then the weights are divided by their largest in-strength instead, and the result says which rule was used.

**How ρ is computed.** The same file gives the same ρ to the last bit on every computer, whatever the number of BLAS threads or `--workers`. Dense eigenvalue routines do not promise that, and they moved in the last bits between one and four threads on graphs of a few hundred regions. ρ is therefore the largest Perron root of the graph's strongly connected components. A graph whose components are single nodes without self-connections has no cycle and ρ = 0, recognised at any size. For each larger component, power iteration on A + sI (s its largest row sum) runs in SciPy's serial sparse arithmetic from a vector of ones. The Collatz-Wielandt bounds min (Ax)ᵢ/xᵢ ≤ ρ ≤ max (Ax)ᵢ/xᵢ bracket ρ at every step, and the iteration stops when they agree to 10⁻¹³. If they do not agree within 200,000 steps, a component of up to 2,000 nodes falls back to dense eigenvalues and a larger one gives the midpoint of the bounds, and the result says which happened and how wide the bounds were. Open-loop results give the value, method and bound in `weights.scale`, and each row of a shuffled-wiring comparison gives its wiring's `weight_scale`.

**What the steady state is.** Below saturation and with every connection excitatory, the settled rates are r = (I − gÂ)⁻¹ u, where Â is the scaled weight matrix, g the gain and u the drive. That is the walk sum of Katz (1953), the resolvent form of communicability (Estrada and Hatano 2008), and the steady state of a linear spreading model. Linear models of this kind are a common way to ask where activity can travel on a structural connectome (Honey et al. 2009, Abdelnour et al. 2014). The rate unit adds the clip at 0 and 1 and a time course.

**The threshold.** Synapse thresholds count synapses, so they have no meaning here. A relative circuit takes `synapse_threshold` 1 only, which keeps every connection, and refuses every other value.

**The default operating point.** The recipe suggests `global_gain` 0.8, `synapse_threshold` 1 and `other_transmitters` excitatory. At 0.8 the slowest mode relaxes with time constant τ ÷ (1 − 0.8) = 100 ms for τ = 20 ms, so runs of 1,000 ms reach their steady state. Shorter runs may not. The runs below use 1,000 ms and average the last 100 ms.

**Signs.** Diffusion imaging measures white-matter pathways and gives no sign. The recipe's sign rule has basis `none`, as for the unsigned larva, and runs need `other_transmitters=excitatory`, an assumption stated in every result.

**What this model is not.** It is not a neural-mass model of cortex. Each region is one rate with no excitatory and inhibitory populations, no delays along fibres and no oscillations. The weights are pathways measured by tractography, which cannot tell a pathway's direction and has known biases towards short and large connections. Results describe this simulation on a measured graph, not activity in the brain.

### Importing relative weights

A recipe declares relative weights with a `weights` block.

```json
"weights": {"unit": "relative", "quantity": "fibre density, group consensus", "direction": "undirected"}
```

- `direction` is `directed` (the default) or `undirected`. Undirected data become two directed connections of the same weight. An undirected matrix must be symmetric to a relative tolerance of 10⁻⁹, otherwise the import is refused with the first cell that differs. An undirected edge list may not give a pair in both orders, since it would count twice.
- A matrix without an ID row and column takes `"labels": "order"`, and its row and column k are row k of the neuron table.
- A table or a matrix may be one variable of a MATLAB file (`"format": "mat"`, read with SciPy, MATLAB v7.3 refused). `variable` is the path to it through struct fields and cell indices, such as `["LauConsensus", "Matrices", [0, 4]]`, and a table names its `columns`.
- `id` may be a list of columns, joined with a space, which makes names such as `precentral lh` unique. With `number_ids` they become the nodes' names.
- From flags, `table --relative "QUANTITY" --undirected --matrix-labels order` writes the same recipe.

The checks for relative weights, each kept in `import_report`.

| Problem | What happens |
| --- | --- |
| A negative, zero or non-finite weight, NaN included | Refused. A 0 in a matrix means no connection, and an edge list leaves such pairs out |
| An asymmetric matrix | Reported (connections without the reverse one, reciprocal pairs with a different weight, the largest relative difference). Refused when `direction` is undirected |
| The diagonal | Kept as self-connections and reported with their weight, or dropped with `self_loops` set to `drop` |
| Nodes without inputs, outputs or any connection | Reported, with up to ten names each |
| The range of the weights | Reported as minimum, median, maximum and orders of magnitude |
| Repeated pairs | Summed and reported, or refused with `duplicates` set to `error` |

## Walk-through: the human cortex

### The source and its licence

Shafiei et al. 2020 (*Biological Psychiatry* 87:727) built a group consensus structural connectome from 70 healthy adults scanned with diffusion spectrum imaging in Lausanne. The participants' connectomes are Griffa et al. 2019 on Zenodo. The consensus is deposited as Zenodo record 3067849 (DOI 10.5281/zenodo.3067849) under CC BY 4.0, the licence field of the record. It is one MATLAB file, `Consensus_Connectomes.mat` (10,738,481 bytes, SHA-256 `258439df…f5c122`), with the networks at five resolutions of the Lausanne atlas. The recipe `human-shafiei2019-dk68` reads the coarsest, the 68 cortical regions of the Desikan-Killiany atlas, with their labels.

```sh
backend/.venv/bin/python scripts/import_connectome.py build human-shafiei2019-dk68 --fetch
```

The same file holds a position for each region (`LauConsensus.Matrices{1,4}`, named "coordinates" in the record's readme), in the same row order as the labels and under the same licence. The recipe reads them as the regions' positions. The record gives no unit or template. Millimetres are assumed, because the positions span about 146 by 103 by 72 units, the size of a human cortex, and the record's fibre lengths have a median of 1.4 times the distance between the regions they connect. The axes run from front to back, from right to left and from bottom to top, as the region names show. The origin is not stated, which does not matter for distances.

The weights are fibre densities. Griffa et al. define fibre density as the number of streamlines between two regions, normalised by the streamlines' mean length and the regions' mean surface area (after Hagmann et al. 2008). The consensus keeps the connections that a distance-dependent rule selects across participants (Betzel et al. 2019, as cited by Shafiei et al. 2020). The record itself says only "weighted adj mat", so this description comes from the papers.

Other candidates were checked and set aside. Rosen and Halgren 2021 (HCP-MMP, 360 regions) states CC BY 4.0 on Zenodo but ships the HCP data use terms with it. The same Lausanne consensus at 1,000 regions in the conn2res deposit is far larger than needed. The netneurotools datasets state no licence, the ENIGMA toolbox matrices are HCP-derived under a software licence, and MICA-MICs (CC0) has no group matrix.

### What the circuit contains

| | |
| --- | --- |
| Nodes | 68 cortical regions, 34 per hemisphere. No subcortical regions, cerebellum or brainstem |
| Connections | 641 undirected pairs as 1,282 directed connections. The matrix is symmetric with a zero diagonal |
| Weights | Fibre densities from 6.9 × 10⁻⁷ to 0.163, median 7.6 × 10⁻⁴, 5.4 orders of magnitude. Total weight 6.68 |
| Cell types | 34 region names, each with a left and a right node |
| Super class | The record's resting-state network (visual, somatosensory, auditory, dorsal attention, ventral attention, cingulo-opercular, frontoparietal, default mode, other) |
| Checks | No asymmetry, no self-connections, no node without connections |
| Spectral radius of the weights | 0.207 |
| Positions | One per region, from the record (millimetres assumed). Regions lie 10.8 to 150 mm apart, and connected ones 54 mm on average |
| Signs | None (basis `none`) |
| Body | None |

### What the open-loop runs showed

Rate dynamics with the suggested parameters (gain 0.8, every connection excitatory), drive 0.5 for 1,000 ms, the mean of the last 100 ms. Numbers are dimensionless rates from the JSON files in `runs/toolkit/human/`.

- **Primary visual input stays mostly in the occipital lobe.** Driving pericalcarine (V1 lies in it) on both sides gives cuneus 0.154 and lingual 0.070, then lateral occipital 0.016, superior parietal 0.015, precuneus 0.014 and insula 0.012. The insula's share comes from a direct pericalcarine to insula connection in the consensus. Every other region stays below 0.006.
- **Input on one side stays on that side.** Driving the left pericalcarine alone and reading the change when it is silenced gives cuneus 0.157 left and 0.012 right, lingual 0.060 and 0.008, superior parietal 0.014 and 0.003.
- **Precentral input reaches frontal and medial regions.** Driving precentral gives superior frontal 0.146, paracentral 0.128, posterior cingulate 0.113, caudal middle frontal 0.103 and postcentral 0.038.
- **Auditory input hardly spreads.** Driving transverse temporal gives superior temporal 0.007 and every other region less, because transverse temporal sends little weight in this consensus, 0.013 in all against 0.262 from pericalcarine (`partners-a1`, `partners-v1`).
- **Silencing a relay lowers what lies beyond it.** With pericalcarine driven, silencing the cuneus lowers precuneus from 0.014 to 0.007 and lingual from 0.070 to 0.061. A scan with precentral as the target ranks precuneus and posterior cingulate first after the driven region, though precentral itself only reaches 0.0014.
- **The gain sets how far activity reaches.** At gain 0.5 the cuneus reaches 0.088 and at 0.95 it reaches 0.194, and posterior cingulate rises from 0.006 at 0.8 to 0.035 at 0.95.

### A shuffled-wiring comparison

The same drive scored the measured graph against 100 draws each of seven families, with the open-loop score on cuneus, lingual, lateral occipital, superior parietal and precentral (`runs/toolkit/human/nulls-v2.*`). Five are the general families (weights, degree, binned strength, cell type and Erdős–Rényi). Two keep what region-level studies usually keep. `strength-sa` keeps every region's number of partners and, approximately, its total weight. `geometry` keeps every region's number of partners and how many connections fall in each length bin ([NULLS](NULLS.md#nulls-for-region-level-graphs)). Every draw kept everything its family claims, and every draw is symmetric.

| Score | Measured | Weights | Degree | Strength (binned) | Cell type | Erdős–Rényi | Strength, annealed | Geometry |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Superior parietal | 0.015 | 0.070 (p 0.099) | 0.061 (p 0.12) | 0.026 (p 0.59) | 0.015 (p 0.93) | 0.022 (p 0.73) | 0.023 (p 0.44) | 0.072 (p 0.020) |
| Precentral | 0.0014 | 0.013 (p 0.020) | 0.031 (p 0.020) | 0.025 (p 0.020) | 0.0014 (p 0.20) | 0.015 (p 0.040) | 0.043 (p 0.020) | 0.010 (p 0.020) |
| Cuneus | 0.154 | 0.036 (p 0.040) | 0.023 (p 0.040) | 0.007 (p 0.020) | 0.154 (p 0.99) | 0.020 (p 0.059) | 0.024 (p 0.020) | 0.290 (p 0.020) |

Null means, with the empirical two-sided p-value of 100 draws, whose smallest possible value is 0.020. No p-value is corrected for the 35 pairs of score and family tested.

**Do the two earlier findings survive?** An earlier version of this comparison found that superior parietal and precentral receive less of the visual input than in graphs with the same degrees or weights. Of the two, only precentral survives here.

- **Precentral receives less than in every family that moves partners.** Its 0.0014 lies below all 100 draws of the weights, degree, strength, strength-preserving and geometry families. The strength-preserving null gives it 0.043 on average and the geometry null 0.010. So the low activity is not explained by the regions' strengths alone, nor by the number of short and long connections alone, in this model. The cell-type null, which keeps which region connects to which, leaves it where it is.
- **Superior parietal does not, except against geometry.** With symmetric draws its 0.015 sits at the 4th and 5th percentile of the weights and degree nulls (p 0.099 and 0.12), and in the middle of the binned-strength and strength-preserving nulls (p 0.59 and 0.44). The earlier p-values of 0.02 to 0.04 came from the asymmetric draws described below. Only the geometry null still puts it below every draw (0.072 on average). That null hands the strongest weights to the shortest connections, by rank of length, and in its draws more of the visual input travels the short way to the parietal lobe.
- **The cuneus receives more than in most nulls and less than in the geometry null.** The geometry null gives it 0.290, almost twice the measured 0.154, because the strongest weights of its draws sit on the shortest connections around the driven pericalcarine.

**How closely the strength null kept strengths.** Strengths are not kept exactly, so they are not claimed. Over the 100 `strength-sa` draws the median region's input weight was within 0.3% of the measured one, as a median over draws. The largest error in a draw was 13% in the median draw and 143% in the worst, and the correlation between measured and drawn strengths was at least 0.979 (median 0.9998). The degree null, for comparison, moved the median region's input weight by 56%. The geometry null kept the length distribution to a Kolmogorov-Smirnov distance of at most 0.031, with a mean connection length of 54.7 mm against 54.3 mm measured, where the degree null moved it to 72.4 mm.

**What changed for the earlier nulls.** The human graph is undirected. Each pair of regions is two connections of the same weight. Before this version every family rewired the two connections of a pair independently, so a draw had connections without their reverse and pairs with two different weights. In the degree null only 42% of connected pairs kept their reverse, and the reciprocity column of the earlier report showed it. Since this version every family rewires an undirected circuit as unordered pairs and writes both directions, and the report checks `symmetric` for every draw. Draws of directed circuits are unchanged. The earlier draws of the human graph cannot be reproduced with this version, and the numbers above replace the earlier table. For comparison, main's code before the change, run on the same file with the same seeds and score (`runs/toolkit/human/nulls-v2-directed-rewiring.*`), gave superior parietal 0.151 (p 0.020) in the weights null, 0.156 (p 0.040) in the degree null and 0.086 (p 0.020) in the strength null. These are close to the earlier table, which was made from the file before it carried positions and so had other draws.

### What these results can and cannot mean

They show that a region-level connectome imports through a recipe alone and that every tool runs on it. The routes they find, from V1 to the neighbouring occipital areas and from precentral to medial frontal areas, follow the strongest fibre densities. They mostly restate the measured graph through a linear spreading model.

They cannot say how activity spreads in the human brain. The signs are assumed, each region is one rate, tractography cannot tell direction and favours short connections, and the consensus itself is chosen by a rule that depends on distance. The comparison says that in this model precentral receives less of the visual input than in graphs that keep each region's strength or the distribution of connection lengths. It does not say why. These nulls keep strength or length, not both at once, and they keep lengths only to the resolution of ten bins, while weights in the geometry null follow lengths by rank alone. They are not the spatial permutation tests, such as spin tests, that compare maps of brain regions. The positions are the record's, in a unit assumed from their scale. The gain, the drive and the run length are engineered. Results describe the simulation, not the brain.

### Sources for this section

- Abdelnour F., Voss H.U., Raj A. (2014) Network diffusion accurately models the relationship between structural and functional brain connectivity networks. NeuroImage 90:335-347. doi:10.1016/j.neuroimage.2013.12.039
- Betzel R.F., Bassett D.S. (2018) Specificity and robustness of long-distance connections in weighted, interareal connectomes. PNAS 115:E4880-E4889. doi:10.1073/pnas.1720186115
- Betzel R.F., Griffa A., Hagmann P., Mišić B. (2019) Distance-dependent consensus thresholds for generating group-representative structural brain networks. Network Neuroscience 3:475-496. doi:10.1162/netn_a_00075
- Estrada E., Hatano N. (2008) Communicability in complex networks. Physical Review E 77:036111. doi:10.1103/PhysRevE.77.036111
- Griffa A., Alemán-Gómez Y., Hagmann P. (2019) Structural and functional connectome from 70 young healthy adults. Zenodo. doi:10.5281/zenodo.2872624
- Hagmann P., Cammoun L., Gigandet X., Meuli R., Honey C.J., Wedeen V.J., Sporns O. (2008) Mapping the structural core of human cerebral cortex. PLoS Biology 6:e159. doi:10.1371/journal.pbio.0060159
- Honey C.J., Sporns O., Cammoun L., Gigandet X., Thiran J.P., Meuli R., Hagmann P. (2009) Predicting human resting-state functional connectivity from structural connectivity. PNAS 106:2035-2040. doi:10.1073/pnas.0811168106
- Katz L. (1953) A new status index derived from sociometric analysis. Psychometrika 18:39-43. doi:10.1007/BF02289026
- Milisav F., Bazinet V., Betzel R.F., Mišić B. (2025) A simulated annealing algorithm for randomizing weighted networks. Nature Computational Science 5:48-64. doi:10.1038/s43588-024-00735-z
- Shafiei G., Markello R.D., Makowski C., Talpalaru A., Kirschner M., Devenyi G.A., Guma E., Hagmann P., Cashman N.R., Lepage M., Chakravarty M.M., Dagher A., Mišić B. (2020) Spatial patterning of tissue volume loss in schizophrenia reflects brain network architecture. Biological Psychiatry 87:727-735. doi:10.1016/j.biopsych.2019.09.031. Data: Zenodo, doi:10.5281/zenodo.3067849

## Limits of this version

- Formats 1 to 3 hold whole synapse counts. Real-valued weights are format 4, with rate dynamics only and no synapse threshold ([region-level connectomes](#region-level-connectomes-circuit-format-4)).
- Neuron IDs must be whole numbers, or are renumbered with their original names kept.
- A circuit without a body runs open loop only. There is no larval or worm body.
- There are no electrical synapses, which matters most for the worm.
- A format 3 circuit may declare the fly body and a readout, and then runs closed loop like a FlyWire circuit, with its own licence and sign rule in exports and the methods draft. NWB column descriptions and the robustness report's scope sentence still say FlyWire. No committed recipe declares the fly body.
- Signs are per presynaptic neuron, as in the fly model. Sources that sign each synapse separately have to be summarised per neuron first.
- Region-level circuits run the rate unit only. There is no neural-mass model, no conduction delay and no weight threshold. API requests and command lines on them must set the synapse threshold to 1, since the default of 5 is refused. The app's Explorer starts such a graph at 1, and its open-loop and shuffled-wiring pages use the suggested parameters when a circuit has them, which set it.
- On an undirected circuit the shuffled-wiring families rewire unordered pairs and keep every draw symmetric. `strength-sa` keeps strengths approximately and `geometry` keeps lengths per bin. No family keeps both, and none is a spatial permutation (spin) test for brain maps.
- One human connectome is committed, the 68-region consensus. The finer Lausanne scales in the same file need only another recipe, with names made unique by their index.
