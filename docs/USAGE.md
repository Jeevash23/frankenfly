# Using Connectarium

## Starting and stopping

```sh
./scripts/start.sh --open                      # geometric sensing, opens your browser
./scripts/start.sh --vision --open             # rendered compound-eye input
./scripts/start.sh --no-render                 # real physics without the 3D camera
./scripts/start.sh --toy                       # kinematic toy demo, no physics
./scripts/start.sh --port 8001                 # use another port
./scripts/start.sh --config steering-circuit       # start from a preset (see below) or a configuration file
./scripts/start.sh --gpu                       # from the GPU environment: the GPU brain backend is available
```

Installing, Docker, the dev container, headless servers and updating after `git pull` are covered in [INSTALL](INSTALL.md).

The app opens paused at http://127.0.0.1:8000. The server listens on this computer only; containers need the explicit option described in [Listening beyond localhost](INSTALL.md#listening-beyond-localhost). To stop the server, click **Quit** in the upper-right corner, optionally saving the current run first, or press **Control+C** in the terminal that started it. Closing the browser tab or pressing Pause does not stop the server.

Extra browser tabs on the same computer share one simulation: Run, Reset, interventions and Quit affect all of them. A copy of the project on another computer runs independently, with its own saved runs.

When the server starts, it removes what an interrupted export, run deletion, replay check or circuit build left behind more than an hour earlier (hidden `runs/.tmp-*`, `runs/.deleting-*` and `.part` files), and names them in the terminal.

### Presets

A preset is a named run configuration. `--config` takes a preset name or the path of a configuration file. These ship with Connectarium, in `configs/`:

| Preset | Starts |
| --- | --- |
| `default` | The default configuration: FlyGym body, engineered six-unit model, geometric sensing |
| `steering-circuit` | The connectome model on the 4,000-neuron steering circuit, rate dynamics |
| `spiking-dna02` | The DNa02 circuit with spiking neurons |
| `steering-calibrated` | Spiking DNa02 fitted to a recorded rate distribution with a motor delay |
| `steering-single`, `steering-dual`, `steering-triple` | Matched balanced circuits with DNa02, then DNa01 and DNp09 added to the motor readout. [Run and compare](STEERING.md) |
| `flyvis-eyes` | FlyVis eyes driving the DNa02 circuit; needs the optional FlyVis install and OpenGL |
| `first-experiment` | The engineered model with the 2 s target-reversal protocol of the research guide's first experiment |

On the Workbench, **Presets** lists them: choose one and press **Load preset** to start a fresh run with its configuration (if the current run has advanced, the app asks first, since an unexported run is lost). Presets this computer cannot run are listed but disabled, and **N presets unavailable here** says why. **Save current settings as preset** saves the configuration with the interventions in force now (with a protocol loaded, its starting interventions) under a name you choose, with an optional description; the name is checked as you type. A preset saved on this computer shows **(saved here)** and can be deleted with the bin button next to **Load preset**. When `configs/local/` cannot be written (`presets.writable` is false in `GET /api/capabilities`, for example in a container without a volume there), saving is disabled and the panel says why; shipped presets still load.

Presets you save, in the app or through the API, go to `configs/local/`, which git ignores:

```sh
curl http://127.0.0.1:8000/api/configs                       # every preset, with a description
curl http://127.0.0.1:8000/api/configs/steering-circuit      # one preset's configuration
curl -X POST -H 'Content-Type: application/json' http://127.0.0.1:8000/api/configs \
     -d '{"name": "my-setup", "description": "Steering circuit, seed 7", "config": {"seed": 7, "neural_model": "connectome", "connectome_parameters": {"circuit": "fafb783-steering"}}}'
curl -X DELETE http://127.0.0.1:8000/api/configs/my-setup
```

Names use lowercase letters, digits, `-` and `_` (up to 48 characters); a preset file may be at most 1 MB, as may a configuration sent to `POST /api/reset` or `/api/batch/start`, which holds the largest valid one. Saving checks the configuration in full, circuit included, and replaces a local preset of the same name; the shipped presets cannot be replaced or deleted. Every preset is checked again whenever it is listed or read: one this computer cannot run (FlyVis not installed, a circuit that is not there) is listed with `"available": false` and the reason, and a damaged file is listed with an `error`, never hiding the others. A preset file holds `{"description": "...", "config": {...}}`; a plain configuration file, such as `configs/default.json` or an export's `initial_config` saved on its own, works too.

## Controls

| Control | What it changes |
| --- | --- |
| Run / Pause, or Space | Starts or freezes the Python simulation |
| Step | Advances exactly **10 ms** of simulation while paused |
| Reset | Restores the body, controller, neural state, seed, target `(12, 8)` mm at intensity 1, interventions, clock, history and recording. Keeps the selected parameters and any loaded protocol |
| Remove protocol (free run) | On the protocol banner: starts a fresh run without the loaded protocol, so it runs until you pause it |
| Seed | Applied on the next Reset; makes the walking-rhythm initialization repeatable |
| Speed | Requests 0.05–2× simulated time per wall time; your hardware may run slower |
| Specimen | Live 640×288 MuJoCo rendering; the camera follows the body |
| Arena | Labeled top-down map from the simulated body poses; click to place the target, or focus the map (Tab) and use the arrow keys to move it 1 mm (5 mm with Shift) |
| Target X/Y, intensity | Moves the stimulus and its rendered landmark; press Enter or leave the field to apply coordinates. Dragging the intensity slider updates the target a few times a second and once more on release |
| Sensor model | Geometric bearing, rendered compound eyes, or FlyVis eyes (the optional optic-lobe network; needs FlyGym, the connectome model and a circuit with a FlyVis bridge); switching starts a fresh experiment |
| Neural model | The engineered six-unit loop (default) or the connectome circuit; switching starts a fresh experiment. FlyVis eyes drive only the connectome model, so switching to the engineered loop with them selected also switches to rendered compound eyes, with a note |
| Circuit, Dynamics | With the connectome model: which FlyWire circuit (committed or built on this computer) and whether its neurons are rate units or spiking neurons (Shiu et al. 2024). Either change starts a fresh experiment |
| Brain backend | With the connectome model: **CPU (NumPy)**, the default, or **GPU (PyTorch CUDA)**, which runs the same dynamics on an NVIDIA GPU (rate dynamics give the same numbers within float rounding; spiking dynamics the same statistics with other random spikes). The GPU option is available when the server runs from the GPU environment (`./scripts/start.sh --gpu`, after `./scripts/setup.sh --with gpu`); otherwise it is disabled and its tooltip says why. A change starts a fresh experiment. See [the GPU backend](RESEARCH.md#gpu-backend) |
| Sensor switches | Zero the corresponding input to the neural circuit |
| Neural silencing | Engineered model: clamps a group of units to zero |
| Cell-type manipulations | Connectome model: choose a cell type, the side (both, left or right) and **Silence**, **Scale output** (× 0 to 2) or **Activate** (a clamped rate from 0 to 1 with rate dynamics, Poisson input from 0 to 500 Hz with spiking dynamics; the unit is shown), then **Apply**. The list below shows each manipulation in force with a remove button, and how many neurons are silenced, scaled and activated. Each side of a type takes one manipulation: a new one replaces what acted on the same side (the other side of a two-sided one is kept) instead of adding a second. These are engineered manipulations: activation approximates optogenetic activation, and none of them is calibrated |
| Body engine | Starts a new experiment with FlyGym physics or the separately labeled toy demo |
| Control mode | Neural loop, or the controller-only `[1, 1]` baseline that bypasses the neurons; starts a fresh experiment |
| Export | Saves a folder and ZIP with CSV telemetry, configuration, provenance and the input schedule. **Share-safe export** leaves out the operating-system string and replaces absolute paths and the computer's name, for runs you publish |
| Presets | Loads, saves and deletes named configurations (see [Presets](#presets)) |

## Reading the displays

The **geometric** sensor uses the target's bearing and distance. The **compound-eye** mode computes its neural input from the actual eye-camera pixels, through an engineered green-contrast encoder. Behavior always comes from the Python simulation; the browser never animates it.

Neural traces show continuous firing rates, not spikes. Silencing the descending units does not stop the body instantly, because the walking controller and the body keep their own dynamics.

**Driving the fly**, under the world view, names the model that currently drives the body. With the connectome model, **Inside the loop** shows each readout cell type's left and right neurons, the mean input on each side, or the five most active cell types. With spiking dynamics the traces show firing rate ÷ the rate scale (100 spikes/s by default), so they can exceed 1.

**Connectome → Live circuit** shows the circuit by cell type: layers are hop distance to the circuit's seeds (not anatomy), node size is the number of neurons, fill is the live mean activity, solid lines are excitatory and dashed, capped lines inhibitory connections, and the readout neurons sit on the right. Click a type, or find it by name, to see its transmitter, partners and activity, trace its strongest paths to a readout type, or manipulate it on either side or both (the same controls as on the Workbench); manipulated types have a dashed outline, and the list under the inspector shows every manipulation in force. From the keyboard the diagram is a single Tab stop: arrow keys move between cell types and Enter inspects one. Large circuits show the 1,500 cell types nearest the readout. Changing a gain, the tonic drive or a time constant keeps the diagram, the selected type and its traced paths; another circuit, or a rebuilt one, starts the view afresh. Below the diagram, **Global parameters** change the running model from the next step without restarting it (recorded for replay). They include the engineered **motor path**: the motor delay and low-pass time constant, whether readout types are summed or averaged, and a weight per readout type (empty means 1). When the motor command has been clipped to its range in more than half of the control intervals since the run started, a warning says that turning is saturated (the legs follow the sign of the turn, not its size); see "The clip, and how to read `motor_clipped_fraction`" in [the research guide](RESEARCH.md#output-mapping). If the circuit file was rebuilt while a run uses it, the view says so and offers **Reset**, which loads the new build. **Populations by cell type** choose the steering readout, the neurons that receive the sensors and an optional speed drive; names are separated by semicolons, and applying them starts a fresh run.

In **Male & female anatomy**, the two female DNa02 skeletons are tinted by the model's computed DNa02 activity when DNa02 is a readout. That tint is model output, not recorded neural data.

## Comparisons in the app

**Experiments → Protocols & comparisons** runs comparisons: the same stimulus protocol for each seed and condition, one trial at a time, each trial saved to the run library as it finishes. Choose up to four built-in conditions and add **custom conditions** of your own, up to six conditions in all. A custom condition has a label (up to 40 characters, not the name of a built-in condition, different from the others) and holds its interventions for the whole trial: sensors off and, with the engineered model, a silenced group or, with the connectome model, cell-type manipulations; with the connectome model it can also change the output gain, input gain, tonic drive, motor delay or motor low-pass. Its trials carry the label as their condition. Problems are explained under the conditions as you edit, and a refusal from the server is shown there as a sentence. **Run as fast as possible** runs the trials unpaced instead of at the Workbench speed. **Cancel remaining** saves the unfinished trial too, marked **partial** in the run library. When a comparison ends, the Workbench returns to the configuration it had before, and the progress panel says so (or why it could not).

Below the progress panel of a finished comparison, **Comparison statistics** shows what `GET /api/batches/COMPARISON_ID/summary` computes from its saved trials ([below](#saved-runs-and-replay)): for each condition the number of trials `n` and, for each metric, the mean ± standard deviation with its 95% interval; then each condition's paired difference from the first condition (trials with the same seed) with its interval; and a chart of one metric at a time, each condition's mean with its interval on an axis that includes zero. Partial and duplicate trials, which the statistics leave out, are counted above the table. Fewer than five trials or pairs are marked **small n**, and the panel then says that the intervals are approximate: a bootstrap interval of a mean from a handful of trials tends to be too narrow, so read the differences as descriptive and add seeds to narrow them. An interval wider than its own estimate is marked **wide** (dashed in the chart). **Download CSV** saves the same numbers, **Show these trials in the library** opens the run library filtered to them, and **How these numbers are computed** lists the methods. Any trial in the run library opens its comparison's statistics with **Comparison statistics**. The chart draws the mean and interval of one metric for each condition, with every trial as a small dot, joined where trials share a seed.

## Pages, navigation and themes

The sidebar groups the app's pages; every page has its own address, so Back, Forward, bookmarks and reloading keep your place:

| Section | Page | Address |
| --- | --- | --- |
| Overview | The animals on this computer as plates, a small experiment on a real brain, the simulation in a line with its Run button, the latest reports with their results, the latest notebooks, recent runs, the latest scorecard per model, running and recent jobs and installed plugins | `#/overview` |
| Simulate | Workbench · Live brain | `#/workbench`, `#/simulate/live-brain` |
| Experiments | Protocols & comparisons · Open loop · Fit a brain · Run library · Notebook · Reports · Jobs | `#/experiments/protocols`, `#/experiments/open-loop`, `#/experiments/fit`, `#/experiments/library`, `#/experiments/notebook`, `#/experiments/reports`, `#/experiments/jobs` |
| Validate | Scorecard · Shuffled wiring | `#/validate/scorecard`, `#/validate/shuffled-wiring` |
| Connectome | Parts · Explorer · Other animals · Build a circuit · Live circuit | `#/connectome/parts`, `#/connectome/explorer`, `#/connectome/animals`, `#/connectome/build`, `#/connectome/circuit` |
| Anatomy | Atlas · Imported connectivity | `#/anatomy/atlas`, `#/anatomy/connectivity` |
| Extend | Plugins · Agents & MCP (how to let an AI agent drive the app) | `#/extend/plugins`, `#/extend/agents` |

Addresses from earlier versions still work and redirect to the page that now holds the same view: `#/experiments` opens Protocols & comparisons, `#/atlas/anatomy` the Atlas, `#/atlas/circuit`, `#/atlas/build` and `#/atlas/explore` the Connectome pages, and `#/atlas/connectivity` Imported connectivity. An empty or unknown address opens the Overview. `#/connectome/explorer?type=DNa02` opens the explorer on a cell type's partners, and `?graph=larva-winding2023` on another brain, which starts on that brain's own cell types at 1 synapse. `#/experiments/open-loop?circuit=NAME` and `#/validate/shuffled-wiring?circuit=NAME` open those pages on a brain (Open loop also takes `drive`, `silence` and `measure`, each one cell type or several joined by `|`, and fills in its form), `#/connectome/parts?circuit=NAME&part=TYPE` opens a brain on one part ([below](#a-brain-in-parts)), `#/connectome/explorer?type=TYPE&graph=NAME` opens a type's partners in its own brain, `#/connectome/circuit?type=TYPE` selects a type in the live circuit, `#/simulate/live-brain?circuit=NAME` runs a brain live, and `#/experiments/reports?id=ID` opens one report (`?source=agent` lists only the reports agents made).

**Collapse** at the foot of the sidebar shrinks it to icons (remembered in this browser). On a phone the sidebar is a drawer: open it with the menu button in the header. The header shows the connection, a count of running background jobs (it links to **Jobs**), the theme switch, the model notes and **Quit**.

**Command palette.** Press **Ctrl+K** (**⌘K** on a Mac), or click the search box in the header, to jump to any page, run a common action (run or pause, step, export the current run, set up the first experiment, score the Workbench model, switch theme, collapse the sidebar, open the model notes) or type a cell type such as `DNa02` to open it in the connectivity explorer (cell types are looked up in the whole-brain graph once it is prepared, otherwise in the running circuit). Saved sets of parts are listed too, and choosing one makes it its brain's highlight and opens the **Parts** page. Arrow keys move, Enter opens, Escape closes.

**Light and dark themes.** The app follows your system's light or dark setting until you choose one with the sun/moon button in the header (or **Switch to the dark theme** in the palette); the choice is kept in this browser, and **Follow the system theme** in the palette forgets it. Charts, the circuit view and the anatomy views are drawn from the same colour tokens in both themes, and small text keeps at least 4.5:1 contrast in each (checked by `frontend/tests/readability.test.mjs`).

**Keyboard.** Every control shows a focus ring when reached with the keyboard. Space runs and pauses on the Workbench and on Live brain when no control has focus; arrow keys move the Workbench target on the arena map; in the sidebar, the arrow keys, Home and End move between pages; **Skip to content** is the first stop of the Tab key.

**Drafts.** Unsent edits are kept in this browser until you submit them: the protocol, seeds, conditions and custom conditions on **Protocols & comparisons** (until a comparison starts), the **Build a circuit** form (until a build starts) and, in **Imported connectivity**, the dataset on screen with its search and threshold. They live in the browser's local storage, per browser and computer; a private window or blocked site data simply starts without them.

## Building a circuit

**Connectome → Build a circuit** selects a new circuit from FlyWire v783 on your computer. Name it, add seeds (cell types, with suggestions from the full catalog, or FlyWire root IDs), and set the hops back from the seeds, the minimum synapses per connection and the neuron cap, or tick **Whole brain**. **Balance left and right** (`balance_sides`) applies the cap per cell type and side, so each type keeps equal left and right counts where the data allow ([the rule](RESEARCH.md#building-your-own-circuits)); it is a sampling assumption, not a correction, and a whole-brain build, which has no cap, cannot use it. Circuits built that way, such as the committed `fafb783-dna02-balanced` and `fafb783-steering-balanced`, say **left/right balanced** in the list of available circuits and the Workbench's circuit menu, and **LEFT-RIGHT BALANCED** on the live circuit. **Build circuit** runs the builder in the background and shows its log; a 3,000-neuron circuit takes a few seconds. **Use this circuit** (or **Use** in the list of available circuits) starts a fresh run on it. Built circuits are saved in `data/circuits/local/`, which git ignores, and keep the FlyWire license: non-commercial use only.

The builder needs the FlyWire data prepared once (see [the research guide](RESEARCH.md#building-your-own-circuits)); until then the tab shows the command to run. Building never downloads anything. The same builder runs from the command line as `scripts/build_circuit.py build`. Rebuilding a name replaces only that circuit (its file is written in full before it replaces the old one), never other circuits whose names start the same way.

## Exploring connectivity

**Connectome → Explorer** (`#/connectome/explorer`) answers wiring questions about the whole FlyWire v783 brain or any circuit, choosing it under **Graph**. The whole brain reads the prepared FlyWire archive, the same one the builder uses (until it is prepared, the graph is marked "not prepared" and the circuits still work). **Synapse threshold** keeps connections of at least that many synapses (default 5). Names come with suggestions as you type; several cell types or FlyWire root IDs can be given at once, separated by commas (names that contain commas, such as `VES051,VES052`, are recognised whole).

- **Partners**: the upstream (inputs) or downstream (outputs) partners of the query, by cell type or by neuron, with their synapses, their share of the query's input or output, their predicted transmitter and the sign the model would give the connection. **Query side** restricts the query to its left or right neurons.
- **Paths**: from one cell type or neuron to another. **Strongest** finds the path whose steps carry the largest product of input fractions; **Fewest steps** the shortest path, ties broken by strength. The first row is the exact optimum; the next are the best paths through other connections. Each arrow shows the sign and synapses of its step; hover for its share of the input. **Between neurons** uses each neuron's own input, and sides apply there.
- **Influence**: a linear steady-state score after the BANC influence calculator. **Onto the query** ranks what most influences it (summing over a cell type's neurons); **From the query** ranks what stimulating it reaches. Signed by default; untick it to count every connection as excitatory. See [the research guide](RESEARCH.md#the-connectivity-explorer) for what the number means and what it does not.

Choose a cell by its name, or a path by its number, and the line above the results says what can be done with it. **Silence it in Open loop** opens an experiment on the same brain (for the whole brain, the whole-brain circuit where it was built and the DNa02 circuit otherwise). A neuron's whole cell type is silenced, on both sides. **Test it in Open loop** does so for a path. It drives the first part, silences the parts between and measures the last. **Build a circuit around it** opens **Build a circuit** with the cell, or every step of the path, as seeds, and keeps the other settings of an unsent build form. **Silence in the Workbench** and **Activate in the Workbench** apply that manipulation in the running circuit at once (a neuron acts on its own side), at the default activation (rate 0.6 or 80 Hz). They show only when the running circuit can take them. Otherwise the line says why not.

**Neuroglancer**: **Query and rows in Neuroglancer**, a path's **Neuroglancer** and **Running circuit in Neuroglancer** open a [Neuroglancer](https://neuroglancer-demo.appspot.com) view in a new browser tab, one coloured layer per group inside a faint brain outline. The neurons stream from FlyWire's public v783 segmentation (`gs://flywire_v141_m783`) when you open the link; nothing is downloaded beforehand, and the EM layer is off. Links hold at most 5,000 neurons (the first ones are kept and the link says so); the explorer also shows the link to copy. Opening a large circuit makes Neuroglancer stream many meshes, which takes time and data.

The whole brain loads once per app session in about half a second and then holds about 0.4 GB of memory; on the reference laptop, partner queries take under 0.05 s, paths 0.1–0.4 s and influence 0.4–1.4 s (the first influence query also computes the eigenvalue). The same queries run from Python and the command line ([below](#scripting-the-app-from-python), [toolkit](#batch-experiments-and-analysis)).

## FlyVis eyes

With the optional FlyVis install (`./scripts/setup.sh --with flyvis`; see [dependencies](DEPENDENCIES.md#v05-optional-flyvis-vision-and-recorded-fly-data)), **Sensor model → FlyVis eyes** runs the rendered eye images through FlyVis, a connectome-constrained network of the fly's optic lobe, and lets its cell types drive the circuit's visual neurons through FlyWire wiring. It needs the FlyGym body and the connectome model, and the circuit needs a FlyVis bridge: the committed circuits have one; for a circuit you build, run `backend/.venv/bin/python scripts/build_circuit.py flyvis-bridge --circuit NAME`. The bridge reaches only visual projection neurons, so a sensor input of other cell types is refused with FlyVis eyes. The first start builds FlyVis's network cache (about 10 seconds). Runs are slow, about 0.1–0.15× real time, and replay exactly. **Through the eyes** then shows the luminance FlyVis receives.

## Batch experiments and analysis

The commands `odor-rank`, `relay-map`, `pfl3-steering`, `spike-latency`, `leg-vibration`, `leg-voltage`, `leg-response` and `maze-study` check saved study results. They need result files that are not in the repository, and so do the reports named beside them. In a fresh clone they stop with a message that names the missing file and the page of the study. The committed checksums only identify those files. The `--development` options work from public recordings once you have downloaded them, except where a command also needs a saved fit.

Use `backend/.venv/bin/python scripts/toolkit.py odor-rank` to verify the [repeat-response test](ODOR-RESULTS.md) and write a per-fly CSV, JSON and Markdown report. The MCP command is `run_toolkit` with `odor-rank`. The `--development` option recomputes only the earlier years from the locally cached Chan release. It never scores later animals. In **Experiments → Reports**, open `odor21-development` or `odor21-transfer`. Switch between the earlier same odor, other odors, optical controls and two ranks. Read the per-fly changes against the zero mark. The primary measure and decision stay fixed. Append `--cross-study` for the [separate six-recording transfer](ODOR-TRANSFER-RESULTS.md), saved under `transfer21-development` and `transfer21-transfer`. This flag can be combined with `--development` for the earlier-source folds.

Use `backend/.venv/bin/python scripts/toolkit.py imaging-clock --horizon-ms 150 --guard-ms 75` for the [f1 timing check](PLUME-PILOT.md). This reads two [verified HDF5 members](../data/recordings/plume-clock.json) from `.cache/recordings/plume2026/` using optional h5py. The same command and arguments work through the local agent with `run_toolkit`. In Reports, change the forecast horizon to compare the last contributing plane timestamp, a full final exposure and an extra buffer. The CSV records exact counts at each displayed horizon.

Use `backend/.venv/bin/python scripts/toolkit.py relay-map` to verify the stored [anatomical comparison](RELAY-RESULTS.md). The command reads the local checksums, predictions and target profiles. The JSON has one row per descending type and the CSV has one row per relative leg and prediction direction. Use `--development` to rebuild the two BANC sides with 39 shuffles per family. This requires PyArrow and the verified BANC cache. Through the agent, use `run_toolkit` with `relay-map`, then `get_report` with `rows` set to 71. The CLI and agent cannot open the reserved connectivity to score it again.

In **Experiments → Reports**, select `relay22-result` for the saved transfer or `relay22-mirror` for the two BANC directions. **By nerve** compares the six relative legs for a selected type. **Errors** and **Shuffles** compare the same estimate against the fixed references and rewired graphs. For the transfer, **Influence** shows how sensitive the result is to a small number of types. That later comparison uses raw counts as its reference. The original decision used zero for its influence check.

Use `backend/.venv/bin/python scripts/toolkit.py pfl3-steering` to verify the [bilateral forecast](PFL3-RESULTS.md) from local receipts. There is no scoring option in the public command or the agent. Add `--development` to recompute only the early day using the five stored fits and h5py. A re-fit of those folds needs scikit-learn and the files listed in the [imaging manifest](../data/recordings/pfl3-imaging.json). The saved decision needs neither dependency.

The agent returns a preview by default. For all 105 fly and method rows, call `get_report` with the saved report ID and `rows` set to `105` or higher. Check `truncated` before comparing totals. When `run_toolkit` returns a file reference for a long table, open the saved report with `get_report`. The summary includes the full control tradeoff even in the preview.

In **Experiments → Reports**, open the PFL3 steering report or attach it to a notebook. Switch between RMSE and MAE, compare the same forecast with individual controls, or group the errors by observed turn size. Bars to the right mean lower prediction error. Grouping by turn size is diagnostic and uses the future only after prediction. The top decision always uses both errors and all controls. In a verified July 3 report select **Control tradeoff**. Use the slider or the left and right arrow keys to compare the two errors at each setting. The diamond marks the fixed forecast. This view summarizes the saved totals after the decision. Open the spike timing report to see how precision and recall change with the reporting delay.

Use `backend/.venv/bin/python scripts/toolkit.py spike-latency` to verify the saved [two-record timing audit](PFL3-SPIKES.md). With `--development`, it recomputes delayed detections on the two original high-rate traces. The optional NWB or vision environment supplies h5py for that path.

Use `backend/.venv/bin/python scripts/toolkit.py leg-vibration` to verify the [10Bα vibration result](VIBRATION-RESULTS.md). Add `--development` to use only IDs 1–5. In Reports or a notebook, select a control to see the corresponding voltage difference for every recording. The primary result always uses the largest of all five controls per recording.

Use `backend/.venv/bin/python scripts/toolkit.py leg-voltage` to verify [passive tibia movements](PASSIVE-RESULTS.md) from stored recording errors. The corresponding MCP command is `run_toolkit` with `leg-voltage`. Add `--development` to repeat only the seven early folds. In Experiments → Reports, search for `passive21`. Compare RMSE or MAE against the first response, neighboring movements and current onset. The top line always shows the planned comparison. The recorded leg angle is available during these measurements, so they cannot establish steering performance.

Use `backend/.venv/bin/python scripts/toolkit.py leg-response` to check the [five-line stimulation study](LEG-RESULTS.md) from saved local measurements and controls. `--development` needs only the locked prediction bank and four pilot archives. The MCP tool `run_toolkit` accepts `leg-response` with the same options. A missing or changed receipt fails the check. These commands cannot start a new confirmation. In **Experiments → Reports**, open `legs21-transfer` to compare signed, unsigned, direct and grooming scores. Select a model to see predicted shares with the measured change underneath. In `maze21-transfer`, change the metric to see how the completed cohort compared on probability error and accuracy. Both drawings are also available in notebook attachments.

Use `backend/.venv/bin/python scripts/toolkit.py maze-study` for a checked report from the local [maze study](MAZE-RESULTS.md) receipts. The transfer stopped after one cohort and is inconclusive. The same command through `run_toolkit` accepts an empty argument list. Use `--development` for the seven-fold short-maze screen if the source recording is installed. **Experiments → Reports** opens the Markdown summary and downloads. A missing receipt is reported without decoding new recordings.

`scripts/toolkit.py` runs experiments without the web app, in parallel processes, and saves CSV and JSON under `runs/toolkit/`:

```sh
backend/.venv/bin/python scripts/toolkit.py trials --set neural_model=connectome --workers 8
backend/.venv/bin/python scripts/toolkit.py bias --set circuit=fafb783-steering
backend/.venv/bin/python scripts/toolkit.py ablation --workers 8
backend/.venv/bin/python scripts/toolkit.py jump --set neural_model=connectome --duration 60
backend/.venv/bin/python scripts/toolkit.py compare --run runs/YOUR_RUN_FOLDER
backend/.venv/bin/python scripts/toolkit.py partners --query DNa02 --direction upstream
backend/.venv/bin/python scripts/toolkit.py route --source LC10a --target DNa02 --level neuron
backend/.venv/bin/python scripts/toolkit.py influence --query DNa02 --direction onto --graph fafb783-steering
backend/.venv/bin/python scripts/toolkit.py neuroglancer --cell-type DNa02 --cell-type LC10a
```

`partners`, `route`, `influence` and `neuroglancer` are the connectivity explorer's queries, on the whole brain (`--graph brain`, the default) or a circuit by name; they print a Markdown table and save CSV and JSON with provenance (`neuroglancer` prints the link and, with `--out`, saves the Neuroglancer state as JSON).

`trials` writes each trial to a `.jsonl` file and the CSV as soon as it finishes. A trial that fails (for example a FlyGym body that becomes numerically unstable) is saved as a row with an `error` column and the others carry on; the command then exits with an error. A worker process that dies (for example out of memory) costs no trials: the ones it took down run again on their own. Rerun the same command with `--resume` and the same `--out` to run only the trials that are missing or failed; it warns when saved trials were computed by another version of the code. Trials keep no per-sample recording, so `--duration` has no 300-second limit. Every saved report records the git commit, the command line, the circuits with their SHA-256 and the package versions.

`nulls` scores the measured circuit against rewired versions of its wiring and reports, for every draw, what the rewiring kept. It is described in [shuffled-wiring comparisons](NULLS.md).

`readouts` prints the turn command for a target held still at fixed bearings (the research guide's table "What the circuits compute"). `robustness` reruns the bias and readout analyses, and optionally short reach trials, under several modelling assumptions (sign rule, synapse threshold, readout pooling and weights, dynamics, circuit, seed) and reports which conclusions hold in every variant; it saves and resumes like `trials`. See [How sensitive is a result to the modelling assumptions?](RESEARCH.md#how-sensitive-is-a-result-to-the-modelling-assumptions)

To compare with a real fly, fetch the recorded DNa02 data once (71 MB; `./scripts/setup.sh --with recording` does the same) and compare it with an exported run:

```sh
backend/.venv/bin/python scripts/fetch_recording.py rayshubskiy2025-a2_d_13.mat
backend/.venv/bin/python scripts/toolkit.py compare --recording .cache/recordings/rayshubskiy2025-a2_d_13.mat --run runs/YOUR_RUN_FOLDER
```

To test timing on independent flies, use [the held-out procedure](RESEARCH.md#testing-a-delay-on-separate-flies). The same command is available through MCP `run_toolkit` with command `compare`.

A download that is interrupted resumes where it stopped when you run the same command again; network errors are retried a few times first, and a failure ends with a one-line message. `compare` takes `--recording` and `--run` more than once, and then also reports the mean and spread of each fit across the recordings.

Run `scripts/toolkit.py COMMAND --help` for every option, and see the [research guide](RESEARCH.md#the-research-toolkit) for what each analysis measures and for the Python API.

When the real-time factor drops below 1×, a note under the controls says how long one simulated second takes and whether that is the speed you requested or more than the computer can keep up with.

Charts use simulated time and freeze during Pause. Sensor readouts can update while paused when you move the target. Active wall time excludes paused time, and the real-time factor is simulated time divided by active wall time, including rendering. These are measurements, not guarantees of real-time speed.

## Validation scorecard

The scorecard scores a model against published perturbation → behavior results: DNa02 and DNp09 activated on one side, DNa02 silenced on both sides, MDN activated, the Giant Fiber, the antennal grooming neurons, left-right symmetry and sugar taste neurons. Each test cites its source, manipulates cell types with the ordinary interventions on matched-seed trials, and gives **pass**, **partial** or **fail** by a rule written down before any model was scored. A test is **not testable** when the circuit lacks its cell types (or the model has none, like the engineered one) and **blocked** when it needs a sense or a motor program this fly does not have. Results marked *by construction* follow from the engineered readout, not from the wiring. The [research guide](RESEARCH.md#validation-scorecard) has the rules, the measured results and their caveats.

In the app, the **Validate → Scorecard** page sets the latest scorecard of every model scored so far side by side, tests down and models across, each cell with its result and the measured number. A pass that follows from the engineered readout is drawn hollow, and the last row counts the passes that do not. **Score the Workbench model** scores the model, circuit and dynamics loaded on the Workbench as a background job, on the toy body (under a minute for rate dynamics) or the FlyGym body (several minutes); the panel updates when the job finishes, and the job appears under Background jobs. Choose a cell, by a click or the arrow keys, for what was measured, the published finding, its citation, the rule and its caveats.

From the command line:

```sh
backend/.venv/bin/python scripts/toolkit.py scorecard --list                     # the tests, sources and rules
backend/.venv/bin/python scripts/toolkit.py scorecard --model engineered
backend/.venv/bin/python scripts/toolkit.py scorecard --circuit fafb783-steering --set dynamics=spiking
backend/.venv/bin/python scripts/toolkit.py scorecard --all --engine flygym --workers 3   # engineered + 4 circuits
```

The defaults are the toy body with seeds 1–3 and 3 s trials (FlyGym: seeds 1–2, 2 s). Each run prints a Markdown table, saves the scorecard and its per-trial rows under `runs/toolkit/` (JSON and CSV, with provenance), and replaces the app's latest card for that model in `runs/scorecards/` (`--no-publish` keeps it; a partial run with `--tests` never replaces it). Other connectome settings (`--set output_gain=2`) give the card a name of their own.

## Saved runs and replay

Exports are written only inside `runs/`; the app never accepts a destination path. Every export includes the initial configuration, final state, dependency versions and the SHA-256 of each `backend/requirements*.lock`, neural weights, units, time steps, and every event stamped with its control step; FlyVis-eye runs add the FlyVis release, network and checkpoint hash, and the bridge file with its hash. An export is written into a hidden folder in `runs/` and renamed into place only when complete, so an interrupted export never appears in the run library.

Recording keeps every sample from Reset, up to 30,000 (about 300 simulated seconds), rather than silently dropping the start of a run. At that limit the run pauses with a note in the session log; it stays valid and exports normally, and Reset starts a new one. Up to 10,000 manual input changes (target, interventions and parameters) are recorded; after that, further changes are refused until you export and reset. Run, Pause, Step, speed changes and exports never count; the session log keeps the first 10,000 of those per run and then one note that later ones are left out, which never affects replay. Repeated target moves (or engineered-model parameter changes) within the same 10 ms step, such as a target dragged while paused, are saved as one event holding the final value, which is the only one the simulation used. Interventions and connectome parameter changes are saved one by one, even within one step, because each takes effect as it is applied (silencing puts neurons at rest at once).

To publish a run, tick **Share-safe export** under **Export this run**, or through the API, `POST /api/export` with the body `{"share_safe": true}` leaves out the operating-system string and replaces absolute paths with paths relative to the project (or `<local>`) and the computer's name with `<local>` in errors and log messages:

```sh
curl -X POST -H 'Content-Type: application/json' -d '{"share_safe": true}' http://127.0.0.1:8000/api/export
```

The API also lists saved runs page by page (`GET /api/runs?offset=0&limit=100&include_empty=true`; the `X-Total-Count` header gives the total) and deletes one with `DELETE /api/runs/FOLDER_NAME`, which removes its folder and ZIP. The run being recorded cannot be deleted until you Reset, nor a run while a replay check of it waits or runs (409).

The list takes filters, all optional and combined: `model=engineered` or `connectome`, `circuit=NAME` (connectome runs on that circuit), `batch=COMPARISON_ID`, `tag=TAG` and `q=TEXT` (found, ignoring case, in the run's folder name, notes or comparison condition); `X-Total-Count` then counts the matching runs. Each run lists its `tags`, `notes`, `batch_id` and `condition`. To tag a run or write notes on it:

```sh
curl -X PATCH -H 'Content-Type: application/json' -d '{"tags": ["pilot"], "notes": "Target hidden at 2 s"}' \
  http://127.0.0.1:8000/api/runs/YOUR_RUN_FOLDER
```

Up to 10 tags of up to 24 letters, digits, spaces, `_` or `-` each, and up to 2,000 characters of notes; a field you leave out keeps its value. They are saved in the run's `annotations.json`; its `metadata.json` never changes. In the app, the run library (**Experiments → Run library**) has the same filters above its table (**Model**, **Circuit**, **Comparison ID**, **Tag** and **Search**; typed ones apply once you pause, and one the server would refuse is explained instead of sent), and its count then says how many runs match. A run's tags show as chips in its **Tags & notes** column; clicking one lists the runs with that tag. **Add tags or notes** (or **Edit**) opens a form under the row: tags separated by commas, and notes. Tags and notes are checked against the rules above as you type, and a refusal from the server is shown as a sentence. `GET /api/batches/COMPARISON_ID/summary` summarizes a comparison's saved trials: for each condition, the mean, standard deviation and 95% interval of final target distance, path length, net turn and mean speed and, for runs saved since v0.6, the fraction that came within 2 mm of the target; then the differences from the first condition over trials with the same seed. Add `?format=csv` for a table. Only trials that ran their protocol to the end count, once per condition and seed: trials saved unfinished (a cancelled or failed comparison's last trial, or one exported by hand during the comparison, which is saved marked partial) and repeats are left out and counted (`partial_trials`, `duplicate_trials`).

Exporting runs beside the simulation, so the fly, the display and other commands keep going while a long run is written; the export answers once its files are complete. With the connectome model, `"record_activity": "types"` in the configuration you reset with (`POST /api/reset`) also saves `activity_types.npz`, every cell type's mean activity at each control step ([signal definitions](RESEARCH.md#exported-signals)).

```sh
backend/.venv/bin/python scripts/replay.py runs/YOUR_RUN_FOLDER
```

Replace `YOUR_RUN_FOLDER` with a folder created by Export or by a completed comparison. Replay re-runs the recorded schedule and checks body position, yaw, neural rates and motor outputs against the saved telemetry, at a tolerance of `1e-8`. It reports the largest difference in each column and, when they differ, the first sample with the largest one; a damaged `telemetry.csv` (a value that is not a number, missing rows or columns) fails the check. Results match on the same software and graphics stack; other devices or dependency versions may differ slightly. A connectome run records the SHA-256 of its circuit file; if that circuit has since been rebuilt or edited, replay stops and says so (`--allow-circuit-mismatch` tries anyway). `--save` also writes the verdict to the run's `replay.json`.

The running app verifies a saved run the same way, in a separate process, so the simulation never waits for it. In the run library (**Experiments → Run library**), **Verify replay** starts a check; the row then shows its progress (with **Cancel**) and, when it is done, **✓ verified** or **✗ mismatch** with the largest error, plus **software differs** when the installed versions are not the ones the run recorded (hover for the message). **Background jobs** on the same page lists checks and circuit builds, with **Cancel** while they wait or run; the page asks the server for them every 1.5 seconds only while one does. Through the API, `POST /api/runs/FOLDER_NAME/replay` (body `{}`) queues the check and answers 202 with the job. One check runs at a time; others wait their turn, and a FlyGym run is replayed with the OpenGL backend the server chose. The verdict is saved in the run's `replay.json` and appears as `verified` on the run in `GET /api/runs` and `GET /api/runs/FOLDER_NAME`: `ok`, `max_abs_error`, `tolerance`, when it was `checked`, a `message`, and `same_software`, which says whether the Python version, the package versions and the lockfile hashes the run recorded match the installed ones (when they do not, the message lists the differences). A check that cannot run at all, for example because the circuit changed, fails its job with the reason and leaves the previous verdict in place.

```sh
curl -X POST -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:8000/api/runs/YOUR_RUN_FOLDER/replay
curl http://127.0.0.1:8000/api/jobs                                   # replay checks and circuit builds, newest first
curl -X POST -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:8000/api/jobs/JOB_ID/cancel
```

`GET /api/jobs` lists the last 50 jobs (circuit builds from **Build a circuit** included) with their status (`queued`, `running`, `done`, `failed` or `cancelled`), progress, the last 200 lines of output, the result and any error. Cancelling stops the job's process and everything it started. Quitting the server stops running jobs.

To measure throughput on your machine:

```sh
backend/.venv/bin/python scripts/benchmark.py            # the app's worker: real-time factor and memory
backend/.venv/bin/python scripts/benchmark.py --vision   # with rendered compound-eye input
backend/.venv/bin/python scripts/benchmark.py --neural   # wall time per 1 ms neural step, per circuit and dynamics
backend/.venv/bin/python scripts/benchmark.py --flyvis   # FlyVis eyes, when FlyVis is installed
backend/.venv-gpu/bin/python scripts/benchmark.py --neural --backend both   # CPU and GPU, per circuit and dynamics
backend/.venv-gpu/bin/python scripts/benchmark.py --check   # does the GPU backend compute what the CPU computes?
backend/.venv-gpu/bin/python scripts/benchmark.py --worlds  # batched MuJoCo Warp worlds vs CPU MuJoCo (experimental)
```

`--check` runs [the agreement harness](RESEARCH.md#gpu-backend) on every committed circuit and local whole-brain build and exits with an error if any fails. Reports go to `docs/evidence/` (ignored by git).

To run a sweep or scan on the GPU, set the backend like any other parameter, for example `--set connectome_parameters.backend=torch` with `scripts/toolkit.py trials`, or `--set backend=torch` for `bias` and `ablation`, from `backend/.venv-gpu/bin/python`. Keep `--workers` small (1–2): every worker process opens its own CUDA context (a few hundred MB of GPU memory) and they share one GPU.

## Provenance, methods and NWB export

Each row of the run library has an export menu (the download arrow in **Files**):

- **ZIP**: every file of the run, including its provenance manifest and methods draft (runs saved since v0.7).
- **NWB**: the run as a Neurodata Without Borders file. It needs pynwb (`./scripts/setup.sh --with nwb`); without it the entry says so.
- **Manifest**: the run's RO-Crate provenance manifest (`ro-crate-metadata.json`): versions, git commit, lock and data hashes, connectome sources, seed, model choices and the settings changed from the defaults. See [sharing](SHARING.md#provenance-and-standard-formats).
- **Methods**: a methods paragraph drafted from the manifest, under the row, with **Copy**. A comparison's statistics panel has a **Methods draft** button for the whole comparison.

The same from the API and the toolkit:

```sh
curl http://127.0.0.1:8000/api/runs/YOUR_RUN_FOLDER/manifest
curl http://127.0.0.1:8000/api/runs/YOUR_RUN_FOLDER/methods            # {"markdown": "..."}
curl http://127.0.0.1:8000/api/batches/COMPARISON_ID/methods
curl -o run.nwb http://127.0.0.1:8000/api/runs/YOUR_RUN_FOLDER/nwb      # 503 until pynwb is installed
backend/.venv/bin/python scripts/toolkit.py manifest runs/YOUR_RUN_FOLDER
backend/.venv/bin/python scripts/toolkit.py methods runs/RUN_A runs/RUN_B   # one run, or a comparison
backend/.venv/bin/python scripts/toolkit.py nwb runs/YOUR_RUN_FOLDER --out run.nwb   # also validates it
```

### NWB export

`digitalfly.nwb.export_run(folder)` (and the commands above) writes NWB 2 with core types only, and the file passes pynwb's validator (`digitalfly.nwb.validate(path)` returns its problems, none when it conforms):

| Where | What |
| --- | --- |
| `stimulus/target_position`, `stimulus/target_intensity` | The target, piecewise constant: each value holds from its timestamp (the step it was set in) until the next |
| `processing/behavior` | `Position/body_position` (x, y, z) and `CompassDirection/heading` (yaw); `BehavioralTimeSeries`: `speed`, `motor_command` and, with the FlyGym body, `joint_position`, `ground_contact_force` and `cpg_phase` |
| `processing/model` | `sensor_input` and `raw_sensor_input` (left, right); `readout_activity`, one column per telemetry rate column, with `readout_columns` naming each column's cell type, side and FlyWire root IDs; `cell_type_activity` and `cell_types` when the run recorded per-type activity |
| `units` | Spiking runs since v0.7: every readout neuron's spike times, with `cell_type`, `side`, `root_id` and `neuron_index` |
| `intervals/interventions` | One row per interval of constant interventions: `code` (as telemetry's `intervention_code`), the full `interventions` as JSON, and `source` (initial, manual or protocol) |
| `scratch/digitalfly_manifest` | The run's provenance manifest |

Lengths are stored in millimetres with `conversion` 0.001 (so data × conversion is in metres), forces in µN with conversion 1e-6. Spiking readout activity is firing rate ÷ `rate_scale_hz`, stored with `conversion` = `rate_scale_hz`, so it reads in Hz; rate-model activity is dimensionless (`n.a.`). The session description and `experiment_description` (the methods draft) say plainly that every signal is simulated. Runs saved before v0.7 convert too, without the spike times they never recorded.

## Scripting the app from Python

`digitalfly.client` drives the running app with the same commands as the browser. It uses only the Python standard library (plus `websockets`, installed with the app, for live telemetry), so it also works from another environment such as a notebook's, when you copy `backend/src/digitalfly/client.py` there:

```python
from digitalfly.client import Client      # PYTHONPATH=backend/src, or a copy of client.py
fly = Client("http://127.0.0.1:8000")
fly.reset({"engine": "toy", "neural_model": "connectome", "seed": 3})
fly.stimulus(0, 12)                        # target 12 mm to the left
fly.run()
fly.wait_until(lambda state: state["sample"]["t"] >= 2)
fly.interventions(silence_dna02="left")    # merged into the current interventions
fly.connectome_parameters(output_gain=2)   # likewise merged into the current parameters
for state in fly.stream(10):               # live telemetry, about 10 states a second while running
    print(state["sample"]["t"], state["metrics"]["net_turn_deg"])
fly.pause()
saved = fly.export(share_safe=True)        # {run_id, samples, path, download_url}
print(fly.runs(limit=5)["total"])
```

The connectivity explorer has its own calls, which read and change nothing in the running experiment:

```python
fly.partners("DNa02", direction="upstream", group="cell_type", threshold=5)   # graph="brain" by default
fly.paths("LC10a", "DNa02", mode="strongest", level="neuron", graph="fafb783-steering")
fly.influence("DNa02", direction="onto", limit=20, signed=True)
link = fly.neuroglancer([{"label": "DNa02", "cell_type": "DNa02"}], circuit="fafb783-dna02")["url"]
```

Every call returns the server's JSON; commands return the new state, the same object as `fly.status()`. `reset()` without a configuration restarts from the current one, and `reset(seed=4, **{"connectome_parameters.dynamics": "spiking"})` changes single values. `step(n)` advances n control intervals while paused. A refused command raises `ClientError` with the HTTP status and the server's reason, for example 409 for Step while running or 422 for an unknown cell type. Requests carry the `Origin` header of the app's own address, which the server accepts (a foreign origin gets 403), and never go through a proxy.

The app runs a single experiment, so the browser shows what the script does, and a command from either changes it for both. For many trials, use the [research toolkit](RESEARCH.md#the-research-toolkit) instead: it runs without the app, in parallel. [`examples/`](../examples/README.md) has a script for each: a short protocol driven through the client, and a batch over seeds with the toolkit.

## A brain in parts

**Connectome → Parts** (`#/connectome/parts`) opens any brain on this computer by its own parts, from the 68 regions of the human cortex to the 134,180-neuron fly. Everything is added up on the server, so a large brain never reaches the browser whole.

- **The brain.** A plate names the animal and the wiring diagram, with its neurons (or nodes), connections, cell types (or regions) and super classes (or groups), and says where its wiring, weights, parts, transmitters and signs come from, each with its label (data-derived or assumed). The sign rule is said in plain words, with the synapse threshold the file was cut at. A region-level brain speaks of regions, nodes and weights, never of synapses.
- **The parts.** On the left, the brain's hierarchy as ruled rows. A super class opens to its cell types, strongest first by the synapses (or weight) in and out, and a cell type opens to its neurons with their side, transmitter and amounts in and out. Each level has its counts. A search finds a cell type by part of its name. Every row is a button, so the tree works by keyboard.
- **One part, close up.** Choosing a part shows its neurons by side, its transmitters, its sign by the circuit's rule (labelled assumed or data-derived), what it receives and sends, and its strongest inputs above and outputs below as a small drawing. A line's width follows the amount, and its end gives the sign, an arrow for excitation, a bar for inhibition and a ring where the rule gives none. Choosing a partner opens it. Links lead on to its partners in the **Explorer**, to **Open loop** with the form filled in to drive or silence it, and to the **Live circuit** when its brain is the one running.
- **The whole brain, as a map.** Above the close-up, **Map** and **Grid** switch between two views of the whole brain. The map draws one node per neuron for a brain of at most 400 neurons or regions (the human cortex and the worm), one node per cell type and side for a brain of at most 2,000 cell types (the larva and the fly circuits), and one node per class and side above that (the whole fly brain, whose 8,827 cell types fall into 117 classes). A class is a cell type's cell class within its super class, or its super class alone where the data gives no class. Where a smaller level is on offer, **Neurons**, **Cell types** and **Classes** switch between them.
  - **Where the nodes sit.** The page always says which of two things the map shows. A brain whose file records positions, such as the human cortex, is drawn at them, labelled **Measured positions**, with views **From above**, **From the left** and **From the front** that turn into each other, left and right marked and a scale bar in the file's unit. Paler nodes lie further from the reader in a view. Where a file says its unit is assumed, as the human cortex's file says of its millimetres, the page says so above the map in the file's own words, by the scale bar and in each region's numbers. The grey ground is drawn around each side's nodes and is not the outline of a brain. Every other brain is drawn from its wiring and labelled **A drawing of the wiring, not anatomy**. Rows run from the circuit's input to the far end. Drawn neuron by neuron, each neuron sits on the row of its own count of connections from the input. Above that, a node sits on the row of its part's mean count over the part's neurons that are reached, in half steps rounded up, and a node none of whose neurons is reached sits on the last row. Only the input's own parts sit on the input's row. A circuit that declares no input is ranked by trophic level (MacKay, Johnson and Sansom 2020). The brain's left is on the left and its right on the right as mirror halves, and each super class keeps a column of its own. The drawing is the same every time for the same file.
  - **Connections.** They are drawn faintly, up to 1,500. Each node's two strongest connections in and out come first (for an undirected brain, its two strongest links), or its single strongest when two do not fit under the cap, and then the strongest of the rest. When not even each node's strongest fits, the strongest 1,500 are drawn and some nodes show none. The caption says which of these was done, and how many connections and how much of the amount were left out. Choosing or pointing at a part brings its strongest connections forward, ink for what it sends and grey for what it receives, with an arrow where they excite and a dashed blue line with a bar where they inhibit. An undirected region-level brain draws each pair once with its weight.
  - **Reading it.** Hover or move with the arrow keys to read a node's numbers, and click or press Enter to open it close up, as in the tree and the grid. A class opens a card of its strongest cell types. Drag to move, hold Ctrl and scroll or pinch to zoom, use the buttons or + − and 0 on the keyboard. **Shade by** paints the nodes by the synapses (or weight) in or out in ochre, on a log scale from 0, instead of by sign. The chosen part is the one red node, highlighted parts carry the red diamond, and **Every cell type on the map, as a list** reaches every node without the drawing.
- **Who connects to whom.** A matrix in ink between super classes, or between the cell types of one group onto another (**From** and **Onto**). Rows send and columns receive. A cell darkens with the amount on a log scale, and its shape gives the sign. A square excites, a hatched square inhibits, an open frame has no sign by the rule, and a cell that holds several is split in proportion. A brain without any signs, such as the human cortex, is drawn in dots. Rows and columns are grouped by super class. Hover a cell or move through it with the arrow keys to read its numbers, press Enter to open it, and find every number under **The numbers**. At most 150 rows and columns are drawn (40 or 80 by default, the strongest), and the caption says how many and how much were left out.

A small brain opens on its cell types or regions, a large one on its super classes. The address keeps the brain, the part and the matrix's groups (`?circuit=NAME&part=TYPE&level=cell_type&rows=A&columns=B`, groups joined by `|`, `*` for every group), so any view can be linked to. The page opens on the map unless the address names the grid's level or groups. `view=map` or `view=grid` chooses one, and `map=neuron`, `map=cell_type` or `map=class` the map's level. A level too large for the brain draws the automatic one and says so.

The map comes from `GET /api/parts/map?circuit=NAME&level=auto|neuron|cell_type|class&edges=N` (at most 5,000 connections, 1,500 by default), which only reads. A level the brain is too large for is refused with a sentence, or with `fallback=true` replaced by the automatic level, which the answer says (`fell_back`). `per_node` and `per_node_kept` say which connection rule applied, and `positions.unit_assumed` and `unit_text` what the file says of its unit. Each node carries its name, super class, cell class, side, neurons, transmitter, sign, amounts in, out and within, and its place, and the answer says which layout it is, how it was ranked and what was left out. On this computer the first answer for a fly circuit took 0.13 to 0.18 s and about 0.7 to 0.95 MB, later ones 0.04 to 0.05 s. The larva took 0.05 s (0.26 MB), the worm 0.02 s (0.09 MB), the human cortex 0.01 s (0.07 MB), and the whole fly brain 0.8 s the first time and 0.04 s after (0.37 MB).

**For pages that paint the map.** `BrainMap` (`frontend/src/parts/BrainMap.tsx`) takes the answer as `map`, the chosen part, the highlight, optional `values` and the callbacks `onChoose(part, node)` and `onHover(node)`. Values come from `mapValues(record, scale)` or, for numbers that change many times a second, `liveMapValues(scale)`, whose `set(values)` repaints the canvas without React. A value is found by node key, then by part name, and a class takes the mean of its parts.

### Highlighting and saved sets

The diamond beside a part picks it. Picked parts are the brain's **highlight**: they carry the same small red diamond wherever they appear, in the tree, the close-up, the matrix, Explorer results, Open loop and Shuffled wiring answers and their tables, the forms' cell-type lists and the Live circuit. The mark has a shape as well as a colour, and screen readers hear "highlighted". The highlight is kept per brain in this browser's storage, so it follows you between pages and survives a reload.

**Save as a set** keeps the highlight under a name, for that brain. A saved set can be brought back as the highlight (**Highlight these**), replaced by the current highlight (**Update with the highlight**), renamed or deleted. Sets are stored on this computer in `configs/local/part-sets.json`, which git ignores, written whole and renamed into place. A set remembers its circuit's hash. When the circuit has changed since, the set says which of its parts the brain no longer has, and experiments leave those out.

Wherever the experiment forms take cell types, a set or the highlight can be chosen instead: **Drive a set**, **Silence a set** and **Measure a set** in Open loop, and the drive, silence and measure lists of the open-loop score in Shuffled wiring. A set expands to its parts, and a line says how many were added (a drive or change list holds 32 rows, and a measured list 64).

## Edit a brain

**Connectome → Edit a brain** (`#/connectome/edit`) makes a changed copy of a brain and asks what the change does. The copy is always marked as edited. It is a what-if, never measured wiring, and [EDITS](EDITS.md) describes the operations and the file.

- **The brain.** Any brain on this computer, or an edited one for an edit of an edit.
- **The edits, in order.** Choose **Cut**, **Scale**, **Remove**, **Set a sign** or **Add**, name the parts it acts on (cell types or regions by name, one side or both, a saved set or the highlight), and add it. Each edit is checked against the brain as the ones before it left it, and a refusal is said where you acted. Edits can be moved up or down and removed. Choosing a partner in the drawing starts a cut of its connection.
- **What will change.** Before anything is saved, the numbers before and after, one part close up with its strongest inputs and outputs and every line the edit changes in red with its number (dashed and crossed when cut, a faint trace of the old width when scaled, dotted when invented, a red ending for a new sign, a struck node when removed), the cells of the matrix the edit touches, each operation in words with what it changed, the parts that lost every input or output, the sign classes before and after, whether the copy keeps a body, and its labels.
- **Save it.** Under `edit-NAME`, with the question it asks in a sentence. An earlier edit of the same name is replaced only when asked.
- **Ask the question.** The same open-loop experiment, with the same drive, settings and seed, runs on the brain and on its edit as two background jobs, and the two answers are drawn side by side with the difference in red. A part the edit removed is said, never drawn as zero.
- **Edited brains.** Every edited brain on this computer, with its parent, its operations in words and its question, links to the Parts page, Open loop and Shuffled wiring, and a delete that asks twice.

The address keeps the brain, the operations and the part in focus (`?parent=NAME&ops=[...]&focus=TYPE`, and `edit=edit-NAME` for the question), so an edit can be linked to before it is saved. A part's close-up on the Parts page links here with that part as the receiver.

## Fit a brain

**Experiments → Fit a brain** (`#/experiments/fit`) chooses the settings a brain's data leaves free so that the model meets targets you give, and says how well that holds. [FITTING](FITTING.md) describes what is fitted, the loss and every part of the report.

- **The brain.** Any brain on this computer up to 50,000 neurons, with its assumptions said before anything runs, the synapse threshold, the global gain to start from and how unsigned synapses count.
- **What the fit may choose.** The global gain and the input gain, each with bounds, the signs of cell types whose every neuron has no sign, and output multipliers. The page says first that nothing measured is ever fitted.
- **Targets.** A table, one row per target. The condition (what is driven, and one change), the part measured (a cell type, one side of it, or a set or the highlight pooled), what it should be (equal to a value, or above or below another part or itself without the change, by a margin), a short name and a source. A target can be marked held out.
- **How it is checked.** The held-out check (automatic, the marked targets, leave-one-out or none), the starts and their seed, the workers and, if wanted, the wiring test with its shuffles. Under a fold, the run's length and the evaluations per start. The page says how many fits the request makes, and the server refuses one that could run for more than about half an hour.
- **The answer.** Warnings first, in words. Then every target on a line of activity, with a ring for a wanted value or a shaded band for the side a relation asks for, the brain before the fit in grey, after it in ink, and the error that remains in red. Then the error before and after on the fitted and the held-out targets, each setting on its bounds (log scale for gains) with the spread of the starts, the values that fit about as well and its verdict, and the wiring test as a strip of shuffles in grey with the brain's red mark and its verdict above it. A setting the targets do not see has no fitted value.
- **Save it.** As `edit-fit-NAME`, then one link to run Open loop on it as fitted.

Open loop shows **Run it as fitted** for a fitted brain. It applies the fitted gains and the output multipliers in every run, and it is ticked when you arrive from a fit.

## Experiments in the app

These pages run the experiments of [the API below](#experiments-and-reports-through-the-api) as background jobs, follow them in **Jobs**, and draw the answer when the report is saved. Every result keeps its labels (data-derived, assumed, engineered) and the line that results describe the simulation, not the animal. A page remembers its last result for the browser tab.

- **The front page.** The animals whose wiring is on this computer are plates, one per species, found from the circuit list, so an imported animal appears by itself. An animal without a drawing gets an empty specimen frame. Below them, **Poke a brain** draws a short pathway of a brain on this computer with its real connection counts and signs. For the fly the six LC10 types drive DNa02 through four cell types, and for the larva the olfactory neurons reach MBON-e1. Choosing one of the four silences it, and the open-loop model answers with DNa02's (or MBON-e1's) activity with and without it, the change in red and what was assumed beside it. It needs only the committed fly circuits.
- **Open loop** (`#/experiments/open-loop`). Pick any brain. The page says before anything runs whether it has a body, how its signs are assumed and which parameters its recipe suggests (engineered, not fitted). Drive cell types with a value from 0 to 1, silence, scale or activate others, choose what to measure (or leave it empty for the forty types that change most), and run. The answer is drawn per measured type as a grey bar without the change, an ink line with it, and the largest change among the types that were neither driven nor changed in red, with the numbers beside them and a table under a fold. **Over time** (check **Watch it as it runs.**) records every measured part through the run and takes switches at chosen times, such as "At 200 ms silence KC" and "At 350 ms release KC". Ticking it changes nothing already in the form. The changes hold from the start, and unticking it sends exactly what the form shows. **Switch KC off part-way, then let go** is a labelled button that moves the first change into a switch on and a switch off, and says so. The whole timetable is checked with the server's rules as it is typed, each row with its sentence, and **Add a switch** only adds rows the server takes. A small timetable shows what is changed and driven when, side by side where the sides differ, and a line says how long the run should take on this computer and how many samples it keeps. The form is kept as a draft in the browser. The answer lists the switches with what each replaced, ended and kept, and draws against time the parts that moved, were driven, were changed by hand or were named in the measure list, the run without the changes as a grey line and the run with them in ink, the switches as dashed lines with diamonds, and "now" as one red line through every row. It starts where the difference is largest. Parts can be added by name or by clicking them in the film. The film paints every measured part, as named tiles when there are few and as cells grouped by super class and then class when there are many, by its activity or by its difference from the run without the changes (ink where it rose, blue with a fine hatch where it fell, parts changed by hand marked with a dot and kept off that scale). A scrubber with play and pause moves "now" on both. With the film focused, the arrow keys move between parts, comma and full stop step through time, Space plays and the line under the film reads the part out. With reduced motion nothing plays by itself and playing moves in steps. A damaged saved trace is said in a sentence instead of drawn. **Scan every cell type** changes each type in turn and ranks them by their effect on target types, with the job's progress while it runs. Each brain starts on a small example that works, the fly circuits on the LC10 to DNa02 pathway, the larva on its smell pathway with the settings of [the walk-through](CONNECTOMES.md#walk-through-the-drosophila-larva).
- **Other gains.** The global gain is an engineered setting that no measurement fixes. **Try other gains**, under an open-loop result, runs that same experiment at nine gains, from a quarter of its own to four times it (fewer when its own is above 0.25, because the model takes no gain above 1), with the drive, changes, seed and every other setting held. Each measured type is drawn against the gain on a log scale, without the change in grey and with it in ink, and the gain of the result is the red line. The sentence says at how many gains the change keeps its direction. A change under 1% of the activity counts as none. A result that holds only near its own gain is a property of that setting. Rate dynamics only, and not a brain run as fitted, whose gain was chosen by its fit. The command is [`open-loop-gains`](CONNECTOMES.md#other-gains).
- **A scan against the wiring.** **Scan every cell type** ranks the types by their effect on the target, and under the ranking **Does the wiring alone predict it?** draws one dot for each type. Its influence on the target runs across. That is the [explorer's](#exploring-connectivity) linear estimate, computed from the circuit file, synapse threshold and signs of the scan, and it knows neither the drive nor the dynamics. Its simulated effect runs up. The line above counts, among the types that move the target by at least 1% of its activity and were not driven, how many move it the way their influence says. There is no count for spiking dynamics, where one run of each type leaves differences this small to chance, or for types activated below 1, since that lowers a type that was already more active. A type far to one side with no effect is wired to matter and silent under this drive. A type with a large effect and little influence acts through something the linear estimate leaves out. **Log scale on both sides of zero** spreads the small values out. It is linear below a thousandth of the largest value. Click a dot, or walk them with the arrow keys, to read it, and **Open this experiment** runs that type alone with the scan's settings. When the circuit file has changed since the scan, the page says so and draws nothing.
- **Live brain** (`#/simulate/live-brain`). Any brain run live with no body, the larva, the worm, the human cortex and the fly's brain included. It starts paused, with a line that says what to try first on this brain (drive its usual input, then silence one part). **Run** (or Space), **Step** and **Start again** (keeping what is switched from 0 ms, or clearing it) sit in a bar that stays in view, with the pace, the time so far and what is left before the run's limit of 10,000 ms. Choose a part on the map, by keyboard on the map, or by name in **Find a part**, and its card silences, scales or activates it on both sides or one, drives it or lets it go. A saved set can be silenced as a group. What is switched by hand now is ringed in red on the map and listed with a way to let go, and every switch goes in the log with its time and what it replaced or kept. The map shows activity or the difference from the run without the changes, and traces of the parts that matter grow below it. **Save this run** saves it as an ordinary open-loop trace through the trace job and links to it in Reports, and **Open as an experiment** carries it into Open loop. A switch shows as waiting until the time shown reaches it, and Pause plays out what was already fetched. Leaving the page pauses the run, and coming back finds it. A run the app no longer has (left idle for 2 minutes, or a restart of the app) is said at once, stays on the page as the record of what was seen, and can be run again from the start, opened as an experiment or saved. On a narrow screen a part's card is a sheet over the lower part of the screen, with the map still in view. How it works and what it costs is in [CONNECTOMES](CONNECTOMES.md#a-brain-live). The fly's **Live circuit** page shows the walking fly's own circuit as it steers its body instead.
- **Shuffled wiring** (`#/validate/shuffled-wiring`). Choose a brain, the kinds of shuffle (each says what it keeps and which effect it measures), the number of draws, fixed or re-tuned scoring and the score. A brain with a body is scored by the built-in turn scores, and one without by an open-loop score from a small form (drive, silence, measure). **Test it against shuffled wiring**, on an open-loop result, fills the form in with that result's brain, drive, changes, timing and settings. A comparison of an experiment that changed something opens on the size of that change. The answer puts every draw of each kind as a grey dot on one axis (or each kind on its own axis), the measured wiring as a red mark, the percentile, p and effect beside it, and how many draws broke a claim. The wiring effect (degree, strength) and the weight-placement effect (weights) are shown in separate sections and never added. A brain with relative weights also offers the annealed strength shuffle, and one with region positions the geometry shuffle, each with a line saying what it keeps.
- **Other animals** (`#/connectome/animals`). The committed recipes as plates, each with what can be done with it, its source, specimen, coverage, licence, first citation (the others open below it), the model's defaults, and each file with whether it is on this computer and matches its record. One button imports the recipe, downloads and imports it, or, once imported, opens it in Open loop. The job's progress shows on the plate, and the import report (counts, hash and the importer's checks) when it finishes.
- **Fit a brain** (`#/experiments/fit`). See [Fit a brain](#fit-a-brain).
- **Reports** (`#/experiments/reports`). Every saved toolkit report, newest first, from this app, from agents through the MCP server and from the command line, filtered by who made it, the command and the brain. For most experiments the row says the result in one sentence with its numbers. The effect it names is the largest among the types that were neither driven nor changed by hand. The search box looks in that sentence, the brain and the file name. A report opens beside the list with its drawing when the page knows its kind (open loop, open loop over time with its traces and film, scan, shuffled wiring, fit), its labels, its downloads and its full Markdown. This is where to watch what an agent did.

## Experiments and reports through the API

The app starts the open-loop experiments, the shuffled-wiring comparison and recipe imports as background jobs, like the scorecard. Each request is checked before it is queued. A circuit that does not exist, a cell type the circuit lacks or a value out of range gets 422 with a sentence that says what to change. A request that has to wait for something else, such as an import of the circuit it names, gets 409. One job of each kind runs at a time and later ones wait. They are listed by `GET /api/jobs` and cancelled with `POST /api/jobs/{id}/cancel`.

| Endpoint | What it does |
| --- | --- |
| `POST /api/experiments/open-loop` | An [open-loop experiment](CONNECTOMES.md#open-loop-experiments) on any circuit (drive, manipulations, measured types) |
| `POST /api/experiments/open-loop-trace` | The [same experiment over time](CONNECTOMES.md#open-loop-over-time), with `events` (switches at chosen times) and `record_every_ms`. The timetable and the size cap are checked before it is queued. Its report's `trace` holds every series, shown whole by `GET /api/reports/{id}` |
| `POST /api/experiments/open-loop-scan` | Manipulate each cell type in turn and rank them by their effect on target types |
| `POST /api/experiments/open-loop-gains` | The [same experiment at other global gains](CONNECTOMES.md#other-gains) (`gains`, or nine around its own) |
| `GET /api/reports/{id}/influence` | A scan's cell types with their influence on its targets, a linear estimate computed now from the same circuit file, beside their simulated effect |
| `POST /api/experiments/nulls` | A [shuffled-wiring comparison](NULLS.md#from-the-app-and-the-api) with the built-in turn scores and the open-loop score |
| `POST /api/experiments/fit` | A [fit](FITTING.md#through-the-api-and-agents) of free settings to targets, with its held-out check and the wiring test. `fitted: true` in an open-loop request runs a fitted brain as fitted |
| `POST /api/fits`, `GET /api/fits` | Save a fit report as the fitted brain `edit-fit-NAME`, and list the fitted brains |
| `POST /api/connectome/import` | Import a committed recipe by name, optionally downloading its sources first |
| `GET /api/connectome/recipes` | The committed recipes and the state of their sources and circuits |
| `GET /api/connectome/cell-types?circuit=NAME` | A circuit's cell types with their neurons on each side, for pickers |
| `GET /api/parts?circuit=NAME` | A brain by its parts: what it is, its labels and sign rule, and its super classes with their counts |
| `GET /api/parts/types?circuit=NAME` | A page of its cell types (`super_class`, `q`, `order=amount` or `name`, `offset`, `limit` up to 500) |
| `GET /api/parts/type?circuit=NAME&cell_type=TYPE` | One part close up, with its strongest inputs and outputs split by sign (`limit` up to 20) |
| `GET /api/parts/members?circuit=NAME&cell_type=TYPE` | Its neurons or nodes, strongest first (`side`, `offset`, `limit` up to 500) |
| `GET /api/parts/matrix?circuit=NAME` | The amounts between super classes, or (`level=cell_type`, `rows`, `columns`, `focus`) between cell types, split by sign, `limit` 2 to 150 rows and columns |
| `GET /api/sets`, `POST /api/sets` | Saved sets of parts (`?circuit=NAME` for one brain), and save one: `{"circuit", "name", "parts"}` |
| `PUT /api/sets/{id}`, `DELETE /api/sets/{id}` | Rename a set or replace its parts (`{"name"}`, `{"parts"}` or both), or delete it |
| `POST /api/edits/preview` | What an edit would change: `{"parent", "operations", "name"?, "note"?, "focus"?}` ([EDITS](EDITS.md#through-the-api-and-agents)). Writes nothing |
| `POST /api/edits`, `GET /api/edits` | Save an edit as the circuit `edit-NAME` (`replace` for an earlier edit of that name), and list the edited brains |
| `DELETE /api/edits/{name}` | Delete an edited brain the editor wrote; measured circuits are refused |
| `GET /api/edits/busy` | The circuits the app is using now, which no edit may replace or delete (the command line asks this) |
| `POST /api/live` | Start a [live run](CONNECTOMES.md#a-brain-live) of a brain from rest, with `{"circuit", "suggested"?, "parameters"?, "fitted"?, "seed"?, "drive"?, "manipulations"?}`. Answers its parts, limits, recording interval, what is in force and the sample at 0 ms (201) |
| `POST /api/live/{id}/advance` | Apply `switches` (a trace's switches without a time) from now, then step `steps` ms, with `{"seq", "steps", "switches"?}`. Answers every part's samples of the chunk in both runs (float32, base64), the switches as resolved and what is in force. The same request again answers again without a step, and another out of order gets 409 |
| `POST /api/live/{id}/restart` | Back to rest at 0 ms, keeping what is in force (`keep`) or clearing it |
| `POST /api/live/{id}/save` | Save the run so far as an open-loop-trace report, through the trace job (202, `measure` for at most 64 parts) |
| `GET /api/live/{id}`, `POST /api/live/{id}/keep`, `DELETE /api/live/{id}` | A live run's state, keeping a paused one from expiring, and ending it. An ended run answers 410 with the reason, an unknown one 404 |
| `GET /api/live` | The live runs going in this app and their limits |
| `GET /api/reports` | Saved toolkit reports, newest first, from the app, agents and the command line. `result` says in one sentence what a report found, for the kinds that have one |
| `GET /api/reports/{id}` | One report's Markdown and a bounded summary of its JSON |
| `GET /api/reports/{id}/files/{kind}` | Download its `json`, `csv`, `md`, `statistics` or `jsonl` file |

The Parts endpoints read the circuit file and answer at once. Amounts are synapse counts, or relative weights for a region-level circuit, summed over every connection in the file. Each connection carries the sign of its presynaptic neuron by the circuit's own rule, with unsigned transmitters left out, and the amounts are split into excitatory, inhibitory and unsigned. A circuit that does not exist gets 404, and an unknown part or group, a limit out of range or more than 60 groups gets 422 with a sentence. A set's name is up to 60 characters without slashes or angle brackets, unique per brain. It holds 1 to 500 of the brain's own cell types, at most 200 sets are kept, and the file may grow to 2 MB. An unknown part gets 422, a name in use or the limits 409, and a file that cannot be read or written 503, with the file left as it was. Nothing a request names becomes a path.

An experiment's answer holds the job and the id its report will have. The job's `target` is that id too, and once the job is done its `result` is `{"report": id, "complete": true}`. `complete` is false when the command finished with some failed rows, which the report lists. Reports of the app's jobs are saved under `runs/toolkit/app/`, and those an agent ran through the MCP server under `runs/toolkit/mcp/`. Requests take circuit and cell type names and numbers only. The server chooses every output path, and there are no score files, no saved draws and no uploads. The request and answer types are in `frontend/src/api.gen.ts`.

```python
job = fly.open_loop("larva-winding2023", suggested=True, drive=[{"cell_type": "sensory / olfactory", "value": .5}],
                    manipulations=[{"name": "KC", "mode": "silence"}], measure=["MBON / MBON-e1"])
done = fly.wait_for_job(job["job"]["id"])
report = fly.report(done["result"]["report"])     # Markdown, summary and download paths
fly.download_report(report["id"], "csv")
```

## Agents and the MCP server

Connectarium includes an [MCP](https://modelcontextprotocol.io) server. With it, an AI agent such as Claude Code can drive the running app:

- run, pause and step the live experiment, and change its target, interventions and connectome parameters;
- start comparisons, toolkit trials and sweeps;
- score models on the validation scorecard;
- query the connectivity explorer;
- read saved runs with their provenance manifest and methods draft, and export them as NWB.

It works through the same local API and Python client as your scripts, so the app's own validation and refusals apply.

### Setup

```sh
./scripts/setup.sh --with mcp            # the official MCP Python SDK, from backend/requirements-mcp.lock (1-7 MB)
./scripts/start.sh                       # the app; the server talks to it at http://127.0.0.1:8000
backend/.venv/bin/python scripts/mcp.py --list-tools
```

### Adding it to Claude Code

Use absolute paths, so the server starts from any folder:

```sh
claude mcp add connectarium -- /path/to/frankenfly/backend/.venv/bin/python /path/to/frankenfly/scripts/mcp.py
```

A server added earlier under the name `digitalfly` keeps working, and its tools keep the `mcp__digitalfly__` prefix.

Other ways to add it:

- **Shared with everyone working in the repository:** add `--scope project`, which writes `.mcp.json`.
- **The app on another port:** append `--url http://127.0.0.1:8001` after `scripts/mcp.py`, or add `-e DIGITALFLY_URL=http://127.0.0.1:8001` before `--`.
- **The installed command:** `backend/.venv/bin/digitalfly-mcp` does the same as `scripts/mcp.py`.

`claude mcp list` shows whether the server connects. The tools appear as `mcp__connectarium__status`, `mcp__connectarium__reset_run` and so on.

### Other MCP clients

Claude Desktop, Cursor, VS Code and other MCP clients start the same stdio command. Most take a JSON entry like this one; some name the key `servers` instead of `mcpServers`.

```json
{"mcpServers": {"connectarium": {"command": "/path/to/frankenfly/backend/.venv/bin/python",
                                  "args": ["/path/to/frankenfly/scripts/mcp.py", "--url", "http://127.0.0.1:8000"]}}}
```

### Next to Virtual Fly Brain

The [Virtual Fly Brain MCP server](https://www.virtualflybrain.org/docs/tutorials/vfb-mcp-guide/) is hosted and needs no account. It answers anatomy, cell-type, expression and literature questions:

```sh
claude mcp add --transport http virtual-fly-brain https://vfb3-mcp.virtualflybrain.org
```

With both servers added, an agent can look up a neuron in VFB, then silence or activate it in DigitalFly and measure the behaviour. Each server's tools keep their own prefix, so the two never clash. Both use FlyWire cell-type names such as `DNa02`. The explorer's partners, routes and influence describe the FlyWire v783 wiring that DigitalFly simulates, so for a connectivity question that feeds a simulation, prefer them to another dataset.

### The tools

Tools marked read-only carry the MCP `readOnlyHint` and start their description with `[read-only]`.

| Tool | What it does | Kind |
| --- | --- | --- |
| `status` | Live run: status, time, configuration, interventions, latest sample, metrics, events (optionally the installation's capabilities) | read-only |
| `list_circuits`, `list_jobs`, `list_presets` | Circuits and explorer graphs; background jobs; presets | read-only |
| `get_scorecards` | Scorecard tests with sources and rules, and the latest card per model (or one card in full) | read-only |
| `explore_partners`, `explore_route`, `explore_influence`, `neuroglancer_link` | The connectivity explorer, on the whole brain or a circuit | read-only |
| `list_runs`, `get_run`, `comparison_summary` | The run library; a run with its trajectory, RO-Crate manifest and methods draft; a comparison's statistics and methods draft | read-only |
| `list_plugins`, `run_metrics` | Installed plugins; plugin metrics of a saved run | read-only |
| `list_reports`, `get_report` | Saved toolkit reports from the app, agents and the command line, and one report's Markdown and summary | read-only |
| `list_recipes`, `list_cell_types` | Committed connectome recipes and whether their sources and circuits are here, and a circuit's cell types | read-only |
| `reset_run`, `start_comparison` | Start a new live run or a matched-seed comparison; they replace a recorded live run only with `discard_current: true` | changes the live run (guarded) |
| `start_run`, `pause_run`, `step_run`, `run_for` | Run control; `run_for` runs a number of simulated seconds and stops on the 10 ms control interval | changes the live run |
| `set_stimulus`, `set_interventions`, `set_connectome_parameters` | Live changes, recorded and replayed like the browser's | changes the live run |
| `export_run`, `export_nwb`, `replay_check` | Save the live run; write a saved run as NWB (a copy goes to `runs/downloads/`); check a run replays | writes files |
| `build_circuit`, `run_scorecard`, `cancel_job`, `cancel_comparison` | Background jobs in the app | starts or stops jobs |
| `run_trials`, `run_toolkit` | Trials and sweeps, or one toolkit command (bias, ablation, robustness, readouts, scorecard, compare, metrics, explorer, open-loop, open-loop-scan, nulls with the built-in or open-loop scores, plugin commands), in a separate process; results go to `runs/toolkit/mcp/` | writes files |
| `preview_edit`, `list_edits` | What an edit of a brain would change, and the edited brains on this computer ([EDITS](EDITS.md)) | read-only |
| `save_edit`, `delete_edit` | Save an edited brain as `edit-NAME`, or delete one the editor wrote; names only, never paths | writes or deletes an edited brain |
| `import_recipe` | Import a committed connectome recipe by name (such as `larva-winding2023`) as a local circuit, optionally downloading its checked sources | writes a local circuit |

**Limits on the toolkit tools.**

- At most 4 workers, one command at a time, and a timeout (default 15 minutes, at most an hour).
- The server chooses where results are written, so `--out` and similar options are refused.
- Toolkit scorecards are never published as the app's latest card.

**What no tool can do.** Nothing deletes or overwrites saved runs, presets or measured circuits. `delete_edit` deletes only edited brains the editor wrote. The only tools that can lose data, `reset_run` and `start_comparison`, refuse while the live run has recorded samples unless the call says `discard_current: true`. Export first to keep the run.

### Audit log

Every tool call is appended to `audit/mcp.jsonl` in the repository. The folder is ignored by git, and the file is created with mode 0600. Choose another file with `--audit-log` or `DIGITALFLY_MCP_AUDIT`.

Each call writes two lines:

- before it runs, a `call` line with the time, the server session, the tool, whether it is read-only, and the arguments (arguments over 64 KB are truncated);
- after it runs, a `result` line with the outcome, the error if any, the duration and a short summary (run id, status, simulated time, job, path).

The server also writes a `start` line when it starts. A call whose line cannot be written is refused. The log is only ever appended to; to read it:

```sh
tail -f audit/mcp.jsonl
jq -c 'select(.event == "call" and .read_only == false) | {time, tool, arguments}' audit/mcp.jsonl
```

The server keeps no other state. The app runs one experiment for every client, so the browser shows what the agent does.

## Plugins

Plugins are Python packages that add sensors, stimulus programs, scorecard tests, metrics on saved runs, and toolkit commands. Installed plugins are listed on the **Extend → Plugins** page, by `scripts/toolkit.py plugins` and at `GET /api/plugins`.

A plugin's contribution runs only when it is named as `plugin:name`:

- a sensor: `RunConfig.plugins.sensor`;
- scorecard tests: `scorecard --plugin-tests`;
- metrics: `scripts/toolkit.py metrics` or `GET /api/runs/KEY/metrics`;
- a command: `scripts/toolkit.py plugin:command`.

Runs made without plugins are unchanged. A run that uses one records it in its manifest.

[PLUGINS.md](PLUGINS.md) is the API reference, and [`examples/plugins/`](../examples/plugins/digitalfly-example-plugin) holds an example. To try the example:

```sh
backend/.venv/bin/python -m pip install --no-deps -e examples/plugins/digitalfly-example-plugin
backend/.venv/bin/python scripts/toolkit.py plugins
backend/.venv/bin/python scripts/toolkit.py metrics runs/<run folder>
backend/.venv/bin/python scripts/toolkit.py scorecard --model engineered --tests none --plugin-tests example:target_side
```

## Troubleshooting

**Not sure what is wrong:** run `python3 scripts/doctor.py`. It checks Python and the project environment, that installed packages match `backend/requirements.lock`, Node and npm against `frontend/package.json`, whether the built interface is current, which OpenGL backends render, the optional FlyVis and circuit-builder installs, the cache folders, free disk space and port 8000. It prints one line per check with the command that fixes it, and changes nothing. After `./scripts/setup.sh --backend-only`, add `--backend-only` so that it does not expect Node.js or the interface; inside the Docker image it points its fixes at rebuilding the image. For install and update problems, see [INSTALL](INSTALL.md#install-problems).

**Port occupied:** the launcher stops with a message and never kills other processes. Stop your previous server with Ctrl+C, or start on another port with `--port 8001`. The development launcher needs both 8000 and 5173.

**Stale or missing frontend:** run `npm --prefix frontend run build`. The launcher refuses to serve a build older than the frontend source. Restart the server after Python changes.

**Slow first start:** Matplotlib builds a font cache in `.cache/matplotlib` the first time it runs. Setup builds it for you; if you delete `.cache/`, the next start rebuilds it, which takes about 20 seconds.

**macOS `invalid CoreGraphics connection`:** the process has no access to a graphics context, for example inside a restricted sandbox. Start from a normal terminal, or use geometric sensing with `--no-render`.

**No usable renderer:** compound-eye vision needs a graphics context. Without one, physics still runs with the labeled pose map and geometric sensing; `python3 scripts/doctor.py` shows which OpenGL backends work.

**Body viewport disabled:** `--no-render` keeps the real physics and shows the labeled pose map instead. If the body itself fails to initialize, the app shows the error and keeps FlyGym selected; it never switches to the toy demo silently. The pages that run the body (Overview, Workbench, Live circuit and Protocols & comparisons) label the toy demo **"Toy demo: a kinematic body, not FlyGym physics"**. The Scorecard names the body it scores on, and the other pages use none.

**Linux rendering:** unless you set `MUJOCO_GL`, Connectarium tries MuJoCo's default GLFW when there is a display, then EGL, then OSMesa, each in a short test process, and uses the first that renders. A `MUJOCO_GL` you set is never overridden. When none works (a server or container without graphics libraries), physics still runs without the 3D view, compound-eye vision is unavailable, and the message says what to do: start with `--toy`; run under a virtual display with `MUJOCO_GL=glfw xvfb-run -a ./scripts/start.sh`; or install EGL or OSMesa (Debian/Ubuntu: `sudo apt install libegl1`, or `libosmesa6`; recent Mesa releases no longer ship OSMesa). Setup never installs drivers or system packages; the Docker image includes EGL and OSMesa. See [headless servers](INSTALL.md#headless-servers).

**Scripting the running app:** use the Python client ([Scripting the app from Python](#scripting-the-app-from-python)). The REST schema is at http://127.0.0.1:8000/api/openapi.json (OpenAPI 3.1). Open it in the browser, or save it with `curl -o openapi.json http://127.0.0.1:8000/api/openapi.json` and load the file in any OpenAPI viewer or client generator. The app serves no interactive documentation page: one would need scripts from a CDN, which its security policy blocks. The state that `/api/ws` and `/api/status` send is described by `GET /api/schema/state` (JSON Schema); `backend/.venv/bin/python scripts/gen_types.py` turns both schemas into the frontend's TypeScript types (`frontend/src/api.gen.ts`), and `--check` fails when they are out of date.

**Connectome circuit unavailable:** the committed circuits are `data/circuits/fafb783-dna02.json` and `fafb783-steering.json`, and their side-balanced versions `fafb783-dna02-balanced.json` and `fafb783-steering-balanced.json`. If one is missing or edited, restore it from version control or rebuild it with `scripts/build_circuit.py` (see the [research guide](RESEARCH.md#building-the-subcircuit)). A local circuit that no longer loads appears in the circuit list with its error; delete or rebuild it. The app refuses to rebuild the circuit the running experiment uses; if `build_circuit.py` rewrites it anyway, the run keeps its loaded wiring and asks you to Reset before parameter edits.

**"The simulation has stopped … Restart Connectarium":** the simulation thread ended, which a failing command or display update should no longer cause. Stop the server with Ctrl+C and start it again; please report what you did before it happened.

**Builder not ready:** the **Build a circuit** tab and `build_circuit.py build` need the prepared FlyWire archive in `.cache/circuits/`. Run `./scripts/setup.sh --with builder` once, which installs the build-only data lock and runs `scripts/build_circuit.py prepare` (see the research guide).

**Spiking or whole-brain runs are slow:** the spiking 3,000-neuron circuit runs faster than real time on the reference laptop, but the whole brain takes about 7 ms of computing per 1 ms of neural time with spiking neurons and 3 ms with rate units, before the body's own cost. Use the toy body or the toolkit's parallel workers for long experiments.

**Connection lost:** controls disable, the last received state stays on screen with a label, and the page reconnects automatically. The app talks only to your own computer, fonts and meshes included; there are no analytics, accounts or cloud services.

## Research notebooks and paired interventions

Open **Experiments → Notebook** or use **Add to notebook** from a report, Open loop or a saved run’s export menu. The [study guide](STUDIES.md) covers revision history, analysis, comparisons, probes and all thirteen additional MCP tools.

## Joint spiking and motor pathways

Start with `./scripts/start.sh --config steering-joint --open`. In **Workbench** use **Step**, then **Run** and **Pause**. Load **steering-vnc** under **Presets** to switch only the descending weights. Export before switching if you need the trajectory. The research toolkit and MCP `run_toolkit` accept `joint-calibration`, `validate-steering` and `vnc-paths`. The notebook can compare their saved reports. [Data, commands and limits](STEERING.md#joint-calibration-and-nerve-cord-paths).

## Dynamic ventral nerve cord

With the verified BANC graph installed, start `./scripts/start.sh --config steering-dynamic --open`. In **Workbench**, run and pause the fly. Open **Connectome → Live circuit** to see **Leg motor pools**. To switch between direct and dynamic steering, change **Descending pathway** under **Global parameters** and select **Apply parameters**. The initial pools are zero. They track weighted changes in neural activity.

Run `backend/.venv/bin/python scripts/toolkit.py cord-transfer` for the motion-pulse recordings. Use `--paired` separately for the development flies. The same command is available via MCP `run_toolkit`. See [data requirements and controls](STEERING.md#dynamic-cord-and-frozen-transfer).

## Joint feedback and single-cell testing

With FlyGym and the BANC cache, start `./scripts/start.sh --config steering-feedback --open`. View the six joint gains under **Connectome → Live circuit**. Run `backend/.venv/bin/python scripts/toolkit.py single-transfer` for the seven recordings or add `--development` for Collie. See [setup, commands and results](STEERING.md#seven-unseen-flies-and-joint-feedback).

## Stance feedback and timing comparisons

Start `./scripts/start.sh --config steering-stance --open` with the optional BANC graph installed. Run and pause the fly, then choose **Connectome → Live circuit → Descending pathway** to compare stance and speed feedback. For offline evidence run `backend/.venv/bin/python scripts/toolkit.py motor-study --cohort a1`. Use `a2`, `collie`, `gait` or `walks` for the other comparisons. See [inputs, controls and reproduction](STEERING.md#timing-controls-and-stance-feedback).

For a five-animal replay of tracked joints and population activity, use `backend/.venv/bin/python scripts/toolkit.py motor-study --cohort joint-test`. Use the same arguments with `run_toolkit` and inspect the saved report from the Notebook. See the [independent comparison](STEERING.md#independent-joint-replay) for data and controls.

Run `motor-study` with `--cohort phase-test` for the original nine-animal sensory check, `phase-agreement` for the separate five-animal comparison or `phase-identified` for earlier bilateral DNa02 data. [Preparation and interpretation](STEERING.md#sensory-pathways-and-gait-phase-at-150-ms) apply to CLI and MCP. The Notebook exposes RMSE and MAE by model.

Run `backend/.venv/bin/python scripts/toolkit.py motor-study --cohort muscle-test --out runs/toolkit/muscle-test` to reproduce the [muscle study](STEERING.md#muscle-and-neural-forecasts). The paired errors, magnitude ratios and fluorescence check are in the JSON and Markdown reports. The CSV has one row per animal and method.

## Turning and neural recordings

Offline BANC point forecasts now include **measured, own, zero and four shuffled controls** by default. Choose a report to switch between RMSE and MAE. Use `--wiring-draws` and `--wiring-seed` on graph-based `motor-study`, `single-transfer` or `cord-transfer` commands. See [forecast controls and linear filters](FORECAST-CONTROLS.md) for the interpretation, the 22-way adjustment and agent examples.

Start with an existing local report under **Reports** or select it for comparison in the **Research Notebook**. To reproduce a report, run these commands from the repository root. Replace the cohort with any entry below. The example checks the small gait cohort already in the cache. Omit `--offline` for the first download. Use a new output name to keep previous files.

```bash
p=backend/.venv/bin/python
cohort=gait-contact
"$p" scripts/fetch_recording.py --cohort "$cohort" --list
"$p" scripts/fetch_recording.py --cohort "$cohort" --offline
"$p" scripts/toolkit.py motor-study --cohort "$cohort" --out "runs/toolkit/$cohort"
```

| Cohort | Question | Required local inputs |
| --- | --- | --- |
| [gait-contact](FOOTHOLD.md#independent-check-of-contact-estimation) | Can inferred support distinguish labeled stance and swing? | Six NeuroMechFly annotation and angle files |
| [contact-test](FOOTHOLD.md) | Can the frozen model beat static and zero in 26 previously unused flies? | 26 Chen CSVs and the BANC graph |
| [contact-session](FOOTHOLD.md) | Does it transfer to the same five Aymanns flies on trial 002? | 15 camera, pose and FicTrac files and the BANC graph |
| [stride-test](STRIDE.md) | Can a voltage contrast predict turn direction? | Fujiwara Data2 archive, HDF5 support |
| [correction-test](STRIDE.md) | How do prior motion and phase affect the neural comparison? | Fujiwara Data1 and Data2, HDF5 support |
| [overground-test](OVERGROUND.md) | Does tethered performance hold during free running? | Local running HDF5 and BANC graph |
| [travel-test](OVERGROUND.md) | Does reducing gain at high speed help in pairs? | Local pair and stair HDF5 files and BANC graph |
| [persistence-test](PERSISTENCE.md) | Does recent yaw predict turns less well at higher speed? | Two wind-tunnel Chrimson control files |
| [direction-test](DIRECTION.md) | Is turn direction most predictable at intermediate speeds? | Two different wind-tunnel GtACR control files |
| [kinetics-test](KINETICS.md) | How much of the result needs specific paths and signs? | Both treadmill cohorts and the BANC graph |
| [taper-test](TAPER.md) | Does the speed rule help leg-based forecasts? | Both treadmill cohorts, local running, pair and stair archives, and the BANC graph |
| [social-test](SOCIAL.md) | Does moderate-speed direction agreement transfer to interacting flies? | Two FlyMABe test splits, 16 verified ranges and the BANC graph |
| [consistency-test](CONSISTENCY.md) | Does weighting by consistent travel improve a short leg forecast? | 33 other FlyMABe videos, 8 verified ranges and the BANC graph |
| [voltage-test](VOLTAGE.md) | Does voltage add to the prediction from recent motion? | Two walking CSV streams from Liessem et al. |
| [native-test](NATIVE.md) | Does a change in leg support help on the actual camera clock? | 15 Aymanns trials with 90 inputs, 15 motion records and the BANC graph |
| [magnitude-test](MAGNITUDE.md) | Can a monotone change in size preserve the error advantage? | The contact, session, native, social and consistency inputs and the BANC graph |
| [quiet-test](QUIET.md) | Does an activity update during quiet motion transfer? | The contact and native inputs and the BANC graph |
| [serotonin-test](SEROTONIN.md) | Does green activity add information beyond red and measured motion? | 37 compressed Howard recordings and the BANC graph for the motion control |
| [scene-test](SCENE.md) | How much does the arena contribute beyond the legs? | 69 additional FlyMABe videos, 8 verified ranges and the BANC graph |
| [ball-test](BALL.md) | Does the speed adjustment transfer to ball walking in darkness? | 9 verified behavior ranges, 85.5 MB, NumPy and SciPy |

The social, consistency, voltage and scene fetches select about 2.41 GB, 1.64 GB, 2.05 GB and 3.18 GB respectively. Native and serotonin select about 1.9 GB and 402 MB. The magnitude and quiet replays reuse earlier downloads. Voltage replay checks both compressed streams. When a verified reduction is absent, it processes the source CSVs in memory blocks without storing the expanded files.

The overground, travel and taper studies require [external files](OVERGROUND.md#reproduce-locally). For these three, prepare the files directly and skip both fetch commands. For the taper study also fetch the two treadmill datasets with the kinetics cohort. See [cord setup](STEERING.md#dynamic-cord-and-frozen-transfer) and `./scripts/setup.sh --with nwb` for optional HDF5 support. No live app is required to run the toolkit.

An agent can call `run_toolkit` with `{"command":"motor-study","arguments":["--cohort","contact-test"]}`. MCP chooses the output name and never downloads missing recordings. Use `list_reports` and `get_report` to find the saved Markdown and `compare_evidence` to compare outcome columns. For large files the tool returns summary metrics and the full JSON path. Inspect the cohort name, unit, sample counts and protocol hashes before comparing scores. Prediction intervals and retrospective controls have different interpretations from locked point errors.
