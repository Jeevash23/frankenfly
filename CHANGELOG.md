# Changelog

All notable changes to Connectarium, named DigitalFly until 0.7.0, are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The version is the one in `backend/pyproject.toml`; every export records it as `application_version`, so a saved run can be matched to the release that produced it. Each release below names its version-bump commit.

Unless an entry says otherwise, a release keeps earlier runs replaying with the same numbers: committed circuits, default parameters and recorded runs are not changed silently.

## [Unreleased]

### Fixed

- The Parts page no longer shows its "Skip to the map" link over the text before the keyboard reaches it.
- `./scripts/setup.sh --with recording` downloads the one 71 MB recording it names. It had grown to every file in `data/recordings/downloads.json`, 122 files and 16.8 GB.
- The Other animals page finds the neuron table that is committed next to the worm recipe, so the worm can be imported again without a new download.
- The Agents & MCP page fits a phone, and its commands no longer run under the copy button.
- **Add to notebook** says which notebook the report went to and offers the last one you used. The report stays with you when you switch notebooks, where it used to be dropped.
- A live run refused over a drive or a change names the item and its own range, such as "Drive 1 has a value that is not a number from 0 to 1."
- A scorecard run in the app is listed in Reports as a scorecard with its model, made by this app. It used to be an unnamed report from the command line.
- The weekly check of the pinned downloads works again. It reads every download list and recording manifest, and fails only when a file is gone or its size changed. Outages are warnings. Run it with `python3 scripts/check_links.py`.
- The browser tests run the app in a temporary copy and leave no notebooks, runs or reports in yours.
- Equations and tags have their padding back, **Add to notebook** sits beside the downloads at its own width, and the axis numbers of the small target map can be read.
- A run library of more than five runs scrolls in its own box again. It ran over the paths and outcomes below it.
- On a phone the brain map is tall enough for a name in every row. Thin rows had none.
- The note about a report that has just arrived in a notebook outlasts a reload, and so does the choice to take it to another notebook. The buttons beside it fit a phone.
- The axis of a shuffled-wiring drawing shows its whole title in a notebook.
- The clock of the **Live brain** page could stop 1 ms early from rounding, such as 154 for 155.

### Changed

- The study results that opened STATUS and the research guide have a page of their own, [study results](docs/STUDY-RESULTS.md), with their wording unchanged.
- The nine toolkit commands that check finished studies say so in `--help`. Where their saved files are missing they stop with one plain message that names the page of the study.
- **Other animals** puts what you can do with a brain beside its name, and shows one reference with the rest behind a click. Its plates line up.
- The scan chart marks the strongest type that was not driven, and lists driven types apart from the ranking.
- The **Scorecard** sets every scored model side by side, with the tests down and the models across. Each cell has its result and its number. Passes that follow from the engineered readout are drawn hollow, and the last row counts those that do not. Choosing a cell opens the finding, the rule and the caveats. It used to show one model at a time behind a menu.
- **Shuffled wiring** says a result is near an edge of the draws only outside their 5th to 95th percentile. It used to say so for half of all results by chance. The axis of an activity no longer starts below zero.
- The brain map names every row by its number, under one heading, "Mean connections from the input".
- A notebook shows each attached report as its result in a sentence with its drawing, where it used to show a file name. The table that compares reports starts with their results, writes settings in words, and gives a shuffled-wiring comparison its brain, its drive and its percentiles.
- The **Overview** lists the latest reports with their results and the latest notebooks. The simulation takes one line with its Run button, and the quick actions moved to the command palette, where they already were.
- The **Explorer** draws each path as names with the sign and the synapses on every arrow, and has one set of actions for the cell or path you choose. A path can be tested in Open loop, which drives its start, silences its middle and measures its end. Why the Workbench cannot act is said once.
- The **Workbench** asks for a run where it used to show rows of zeros, and its contact chart stays empty until there is contact over time to draw. The two computer timings moved to the small line that says what drives the fly. The toy body is no longer said to be observed by MuJoCo.
- A shuffled-wiring result beyond every draw says that its p is the lowest so many draws can give.
- The note that the toy body is not physics stands on the pages that run a body, and no longer on pages such as Explorer and Notebook.
- Shorter words on screen. Empty pages say what to do next, the footer names the walking controller only where the fly walks, headings no longer repeat the page title, a finished comparison links to the run library, and every date is written like 29 Dec 2026, 16:42.

### Security

- The lock of the CI audit tool has filelock 4.7.0, past the 30 advisories against 4.2.4, and the audit now reads that lock too. It was never part of the app.

### Added

- CI and `scripts/check.sh` look for unused imports and variables and undefined names in the Python code with ruff.
- Most reports say their result in one sentence with its numbers, such as "Silencing KC lowered MBON-e1 by 100%, from 0.0044 to 8.9e-12". Reports shows it in the list and at the top of the report, and `GET /api/reports` returns it as `result`. A search box looks in it. The other kinds show their file name.
- An open-loop scan is set against the wiring. Each cell type is a dot, with its influence on the target across (a linear estimate from the wiring) and its simulated effect up. A line counts how many types moved the target the way their influence says. Any dot opens as an experiment of its own, with the settings of the scan. `GET /api/reports/{id}/influence` returns the numbers.
- An open-loop result has a button, **Try other gains**, that runs the same experiment at nine global gains, from a quarter of its own to four times it. Each measured type is drawn against the gain without and with the change, with the gain of the result marked. The sentence above says at how many gains the change keeps its direction. The command is `open-loop-gains`, the endpoint `POST /api/experiments/open-loop-gains`, and agents may run it. Defaults and saved results are unchanged.
- An open-loop result has a button, **Test it against shuffled wiring**, that fills in the comparison with the same brain, drive, changes, timing and settings. A comparison of an experiment that changed something opens on the size of that change.
- The paths of saved runs are drawn with the target at each of its places, a scale bar and a mark where each path ends, at one scale in both directions. The chart of a comparison shows every trial and joins the trials that share a seed. `GET /api/batches/{id}/summary` returns those trials.

## [0.12.0] - 2026-12-23

The first public release since 0.8.0. It includes everything listed under 0.11.0 below, which was only ever a local build, and so was the work numbered 0.9 and 0.10.

- **In the app.** Open loop over time, a map of the whole brain, the Live brain page and research notebooks.
- **Studies with recorded flies.** About twenty small offline studies, each with its plan, its controls and its result. Most missed their own criteria, and the pages say so. In 22 comparisons the measured nerve cord wiring did no better than shuffled wiring ([docs/FORECAST-AUDIT.md](docs/FORECAST-AUDIT.md)).

Results remain properties of these models, not biology.

### Fixed

- **`--resume` recognises rows saved by 0.8.0 again.** A setting added since then had changed every configuration hash, so finished trials were run a second time.
- **An exported study no longer holds your home folder's path.** Local paths in the attached reports are shortened, as share-safe run exports already do.
- **Live brain on a slow computer.** The page follows the server when it lowers the most it steps at a time, so running a lost run again no longer stops part way. Run after a failed step takes that step again, where the page used to hang.
- A damaged notebook database gives a clear message in the notebook list.
- A download whose compressed bytes are wrong is deleted, so running the command again starts afresh.
- Tests that need the optional nerve cord graph are skipped without it.

### Security

- Vite 7.3.8 closes a critical hole in its development server. filelock, hydra-core, opentelemetry-api, pyasn1, semver and setuptools are raised past their advisories. Pillow stays at 12.3.0 because FlyGym does not allow 13 yet. Its 43 advisories were reviewed and none can be reached with somebody else's file ([docs/DEPENDENCIES.md](docs/DEPENDENCIES.md#security-audits-and-exceptions)).

### Added

- Add `imaging-clock` to the toolkit and local agent. Inspect timing of interpolated neural signals, camera gaps and centered behavior in [the navigation pilot](docs/PLUME-PILOT.md). Change the target time in Reports to see the effect of an exposure or timing buffer.
- Add `relay-map` to the toolkit and agent for a comparison of six relative leg-nerve patterns across anatomical reconstructions. Check the BANC mirror screen, verify a sealed transfer and export a per-leg CSV. Include ten deterministic controls and eight shuffle families. Inspect all 71 types, both errors, the wiring controls and a separate sensitivity check in Reports. [Plan](docs/RELAY-PLAN.md) and [locked result](docs/RELAY-RESULTS.md).
- Add `pfl3-steering` to the toolkit and agent. Verify a single transfer from saved error totals. Inspect the two steering errors, individual flies, turn magnitudes and spike reporting delays in Reports and Notebook. The [steering comparison](docs/PFL3-RESULTS.md) includes a read-only chart showing which control settings minimize each error.
- Audit PFL3 spike times and frame alignment on two development recordings with `spike-latency`. Report availability separately from peak time.
- Check voltage responses to repeated leg movements and imposed vibration. Add `leg-voltage` and `leg-vibration`, recording-level controls in Reports and notebooks, agent access to saved measurements, and safeguards against reusing a locked cohort.
- Add `odor-rank --cross-study` to compare response histories across two imaging protocols. The recorded decision can be checked from stored scores without reopening any validation recording.
- Compare optical response histories across dates with a checked numeric reader, matched controls and a single locked decision. Add `odor-rank` to verify stored results and reproduce development through the toolkit or MCP. Show each fly’s gain in Reports with a choice of reference.
- Show maze errors and right-leg response charts in Reports and attached notebooks, including an explicit warning for interrupted comparisons.
- Compare supported right-leg movement after stimulation of five descending lines with signed and unsigned BANC projections. Add direct, motion, behavior and shuffled controls, a four-fly pilot and read-only verification through the toolkit and MCP.
- Add Y-maze exit forecasts and read-only verification through the toolkit and MCP. Preserve the [interrupted transfer](docs/MAZE-RESULTS.md) as inconclusive.
- Check Pugliese stimulus metadata without decoding behavior and document why the proposed pathway comparison stopped.
- Keep the Live brain trace numbers synchronized with the last painted sample when a run pauses or replays.
- Show four shuffled graph comparisons, own pathway, zero, rank probabilities and matched errors by default on offline BANC point forecasts. Add linear neural and motion baselines, a 22-comparison replay and a Reports chart for the two errors.
- Correct the interpretation of the steering studies after comparisons to shuffled wiring, direct paths, stronger motion references and a cross-fly neural filter. Document centered smoothing and provide a script that distinguishes zero yaw from three zero ball channels.
- Add `ball-test` to the download, replay, agent and Notebook commands. It checks whether the fixed speed correction predicts large turns and interval coverage in another lab’s recordings.
- Add `native-test`, `magnitude-test`, `quiet-test`, `serotonin-test` and `scene-test` for measured camera clocks, turn size limits, optical controls and prediction near the arena boundary. Expose scores, sampling units and whole-recording comparisons in local reports, the Research Notebook and structured agent results.
- Add `social-test`, `consistency-test` and `voltage-test` to `motor-study`. Preserve video and date counts in the group analyses and distinguish forward from angular speed in the Notebook and agent tools. Fetch selected archive ranges with integrity checks.
- Add eleven opt-in `motor-study` replays for support, 150 ms steering, free walking, neural timing, wind-tunnel behavior, relay signs and archived perturbations. Include animal-level comparisons, early-response controls, prediction intervals and local forecast fingerprints. Existing simulation defaults are unchanged.
- Verify or list recording cohorts in `scripts/fetch_recording.py`. Preserve sample counts, scientific labels and structured results in Notebook comparisons and oversized agent responses.
- Add an offline muscle and neural forecast study with verified inputs, separate amplitude criteria, held-calcium controls and paired animal-level errors.
- Add optional sensory projections, phase-dependent offline VNC dynamics, two frozen 150 ms comparisons, and a separate bilateral DNa02 replay to motor-study, Notebook and MCP.
- Add the optional joint-test motor study for camera-aligned leg pose, population activity, physical angular calibration and matched VNC controls.
- Add frame-development and frame-test to motor-study for DNa01 updates, motion timing controls, stage magnitudes and paired zero-turn comparisons. The earlier decoder and live presets are unchanged.
- Add an optional synchronized DNa01 replay with video feedback controls, per-fly errors and prediction hashes to the toolkit, Notebook and MCP.
- Add opt-in stance feedback, timing and recurrence comparisons, eight DNa01 recordings and three walking examples by manifest, plus matched seed summaries in the toolkit, Notebook and MCP.
- Add the optional FlyGym tibia feedback preset, live gain display, seven single DNa02 recording manifests and the frozen `single-transfer` comparison in the CLI, Notebook and MCP.
- Add the opt-in `steering-dynamic` preset, a verified BANC recurrent subnetwork and live leg motor pools. Add `cord-transfer` with frozen predictions, controls, per-fly intervals, Notebook and MCP support. Correct the Live circuit form increments for 16 Hz drive and the default 100 Hz readout scale.
- Add opt-in steering-joint and steering-vnc presets, paired rate fitting, AI visual spike checks, BANC leg pathways and a second-study test with separate frozen and adapted scores. Existing defaults, recorded circuits and detector behavior remain unchanged.
- Check spike detection against reference normalization, calibrate spiking drive and weight on fixed sensory input and evaluate DNa01 and DNa02 across flies. Add four matched-experiment presets, four same-side recordings to the download manifest, training-only threshold selection, CLI and agent support, and `jump --preset` for repeatable trials. The original simulator and spike detector remain the defaults.
- Add three verified paired DNa02 recordings to the download manifest and a held-out turning benchmark. `compare --calibrate-lag` selects a delay on a separate recording and scores matched samples. `--alternate-run` tests a second simulator fit. Notebook comparisons show mean errors. Simulation defaults and `--transfer` remain unchanged.

## [0.11.0] - 2026-12-19

A local build that was never published. It reached the public in 0.12.0.

### Research workflows

- The 0.9 notebook work adds version history, study export, report and run comparisons, measurements over selected time windows and agent tools for planning, checking, running and reviewing studies.
- The 0.10 validation work adds recorded series, transfer of a frozen turning fit, explicit cross-circuit mappings, seed intervals and paired draws of uncertain signs and weights.
- The 0.11 interventions add directed cuts, donor patches, assumed electrical coupling and opposing motor inhibition. All are opt-in. See [the study guide](docs/STUDIES.md) for the assumptions and limits.

### Added

- **Open loop over time.** `toolkit.open_loop_trace` and `scripts/toolkit.py open-loop-trace` record every measured part's mean activity through an open-loop run, with and without the manipulations, and take a timetable of switches (`--at "200:silence TYPE"`, `--at "350:release TYPE"`, scale, activate, drive and stop-drive, or an `--events` file). The baseline keeps every drive and drive switch and drops only the manipulations. A switch never resets the state. A trace keeps at most 50,000 numbers and 1,000 samples, about 250 by default. Markdown, compact JSON and a long or wide CSV are saved. `step_open_loop` advances a running model a chunk at a time with the switches given at each call ([docs/CONNECTOMES.md](docs/CONNECTOMES.md#open-loop-over-time)).
- **In the app.** `POST /api/experiments/open-loop-trace` runs it as a background job, checked in full before it is queued, and `GET /api/reports/{id}` returns a trace's series whole. The Open loop page gains an Over time step with switches, a small timetable and a time estimate, and draws the answer as traces of the parts that matter and a film of every part with one cursor, play, pause and keyboard steps. Reports opens a saved trace the same way. The traces (`TraceFigure`), the film (`ActivityFilm`) and its scrubber (`TimeScrubber`) take plain props, for other views to reuse. The MCP server runs `open-loop-trace` and refuses its `--events` file option. The Python client gains `open_loop_trace`.

- **After an independent review.** A switch for one side keeps the other side of a both-sides change or drive, and every switch says what it replaced, ended and kept. Ticking Over time no longer rewrites the form's change, and unticking sends exactly the form. The timetable is checked in the browser row by row, Add a switch only adds rows the server takes, empty number fields are said instead of sent as 0, and the form is kept as a draft. A damaged saved trace is said in a sentence, `get_report` leaves a trace's series in the files, the size refusal names the number of parts that fits, and series keep nine significant digits. The film reads parts out from the keyboard, names few parts on tiles and keeps parts changed by hand off the difference scale. Older bugs fixed on the way: the steering circuit's starting example drove cell types it lacks, an error stayed after a change of brain, and Reports did not follow a changed address.

- **A map of the whole brain on the Parts page.** **Map** and **Grid** switch between the map and the matrix. A brain of at most 400 neurons or regions is drawn node by node, one of at most 2,000 cell types by cell type and side, and a larger one by class and side. A brain whose file records positions is drawn at them, labelled measured positions, with views from above, the left and the front, left and right marked and a scale bar in the file's unit, and the human cortex's assumed millimetres are quoted from its file. Every other brain is labelled a drawing of the wiring, not anatomy, with rows from the input (or by trophic level), mirror halves and a column per super class, the same every time for the same file. Connections stay faint until a part is chosen or pointed at, and the caption says which connections the cap kept (each node's two strongest, or its strongest, or the strongest overall) and what it left out. An assumed unit is said where the unit appears, in the file's own words. Keyboard, pointer, touch, a text list of every node, and painting by synapses in or out. The front page's plates link to their map ([USAGE](docs/USAGE.md#a-brain-in-parts)).
- `GET /api/parts/map` answers the map, read only, and a reusable `BrainMap` component draws it on a canvas. Painted values (`liveMapValues`) repaint without React, for pages that show activity over time or a live run.
- **A brain live.** The **Live brain** page (`#/simulate/live-brain`) runs any brain with no body as you watch, the larva, the worm, the human cortex and the whole fly brain included, and switches parts off and on as it runs, from the map, a search by name or a saved set. Two runs from rest, with and without the changes, are stepped a chunk at a time at a chosen pace (10 to 200 simulated ms a second), and the brain map is painted from the newest samples by activity or by the difference from the run without the changes, with what is switched by hand ringed in red. Traces of the parts that matter grow below it, every switch is logged with what it replaced or kept, **Save this run** saves it as an ordinary open-loop trace through the trace job, and **Open as an experiment** carries it into Open loop. A live run in any chunks gives the same series, bit for bit, as `open-loop-trace` in one go with the same timetable. It keeps a trace's limits (10,000 ms, 64 switches, 32 changes at once), ends when idle for 2 minutes, takes its requests in order by a sequence number, and ends in a sentence when its brain changes on disk. At most 4 run at once ([docs/CONNECTOMES.md](docs/CONNECTOMES.md#a-brain-live)).
- **After an independent review of the live brain.** A switch made before a run's first step changes what holds from 0 ms, where it was refused. A refused switch is dropped alone, with its sentence beside its control. A switch lands about a fifth of a second after it is made on the small brains, and the page shows it waiting until the time shown reaches it. Pause plays out what was fetched, so a save keeps the time shown. The memory guard holds starts that arrive together, and a refused start ends no other run. A run the app no longer has stays on the page and can be run again. An unreadable brain file ends a run in a sentence. Live requests are strict and refused in sentences, and edits, fits, imports and builds over a brain in a live run are refused with the page named. The phone and tablet layout gained a sheet for the part's card, the map shows the first switch's difference by itself, and strong names on the brain map no longer cover other nodes, with every name the Parts page showed before kept. `open_loop_timetable` resolves each switch through `_apply_switch`, with the same answers.
- `digitalfly.live` and `POST /api/live`, `POST /api/live/{id}/advance`, `/restart`, `/save`, `/keep`, `GET` and `DELETE /api/live/{id}` and `GET /api/live`. Agents use `open-loop-trace` instead, and the MCP server has no live tools. `toolkit.open_model` builds an open-loop model outside the per-process cache, and the cached builder now calls it. The brain map can mark switched and driven parts, ring its chosen part in ink and paint less active in blue. The Live circuit page and the front page's plates link to the new page.

Nothing that existed changes its numbers. `open_loop`, `open_loop_scan`, shuffled draws, a small fit, the circuit list and the summaries of 72 saved reports hashed the same before and after, on the four committed fly circuits and the local larva, worm and human circuits.

### Changed

- The Parts page opens on the map. An address that names the matrix's level or groups still opens the matrix.

## [0.8.0] - 2026-12-16

Version-bump commit `45fc392`.

The release in which the app becomes a hub for several animals and takes the name Connectarium, with DigitalFly as the fly inside it:

- **Other animals.** Circuit formats 3 and 4, a generic importer, and recipes for the *Drosophila* larva, *C. elegans* and a 68-region human cortex ([docs/CONNECTOMES.md](docs/CONNECTOMES.md)).
- **Open-loop experiments.** Drive, silence, scale or activate cell types and measure others, with no body.
- **Does the wiring matter.** Shuffled-wiring comparisons from sixteen seeded null families, and two more for region-level graphs ([docs/NULLS.md](docs/NULLS.md)).
- **A brain in parts.** The Parts page, highlighting and named sets.
- **Edited brains.** Labelled what-if copies of any brain ([docs/EDITS.md](docs/EDITS.md)).
- **Fitting.** Free settings fitted to targets, with a held-out check and a wiring test ([docs/FITTING.md](docs/FITTING.md)).
- **A new look and a front page**, with the new experiments in the app, its API and the MCP server.

Results remain properties of these models, not biology.

### Added

- **Circuit format 3.** A circuit file can now name its species and carry its own sign rule, a sign per transmitter or sign class with where the rule comes from (assumed from transmitters, given by the source, or unknown). It may also declare no body. Provenance needs the dataset, release, specimen, licence, coverage, citations and hashed sources. The explorer, model descriptions, exports and the methods draft follow the file's rule and dataset.
- **A generic importer.** `scripts/import_connectome.py` (logic in `digitalfly.data.importer`) turns a neuron table and an edge list or matrix into a format-3 circuit in `data/circuits/local/`, from a recipe file or from flags. It checks unique IDs, edges to listed neurons, whole positive synapse counts, repeated edges (summed), self-loops (reported), missing types and sides (filled only as the recipe says) and name lengths, and it requires a licence and a citation. `fetch` downloads a recipe's sources with size and SHA-256 checks.
- **The *Drosophila* larva.** The recipe `larva-winding2023` imports the brain connectome of Winding et al. 2023 (2,956 neurons, 110,677 connections, CC BY 4.0) from the authors' supplementary data on Europe PMC. The data has no transmitters, so the circuit's sign rule says so and runs need `other_transmitters=excitatory` as an explicit assumption.
- **Signs for the larva from published work.** The recipe `larva-winding2023-signed` gives the larva a sign rule from `data/connectomes/tables/larva-winding2023-transmitters.csv`, a cited table of 51 transmitter identities by cell type or class (acetylcholine +1, GABA and glutamate −1, amines and unknown "other"). 339 of 2,956 neurons and 27% of synapses get a sign. The unsigned recipe is unchanged.
- **Transmitter tables.** A recipe can name a second file, `neurons.transmitter_table`, that gives a transmitter per value of chosen neuron-table columns, matched most specific first. Ambiguous rows are refused, rows that match no neuron are reported, and the table is hashed into the circuit's sources.
- ***C. elegans* through a recipe alone.** The recipe `celegans-witvliet2021` imports dataset 8 of Witvliet et al. 2021 (a young adult hermaphrodite's nerve ring and ventral ganglion, 180 neurons, 1,939 connections, 7,125 chemical synapses) from the synapse tables deposited on BossDB under CC BY 4.0, with neuron classes and transmitters from Wang et al. 2024.
- The importer reads edge cells that list several neurons (`pre_split`, `post_split`, one synapse per listed pair, for polyadic synapse tables), and looks for a relative table path next to the recipe when it is not in the download cache.
- **Region-level connectomes, circuit format 4.** A circuit's weights may be relative real numbers, such as streamline counts or fibre densities between brain regions, declared in its header with what they are. They are never rounded or read as synapse counts, and DigitalFly versions before this one refuse the file. Rate dynamics divide them by the spectral radius of the coupling, so the global gain is its spectral radius (engineered). Spiking dynamics and synapse thresholds above 1 are refused by name. The explorer, the circuit view, sign coverage, the open-loop experiments, the null families and the app's experiment API handle such a circuit with weights in place of synapses, and everything that needs a body refuses it ([docs/CONNECTOMES.md](docs/CONNECTOMES.md#region-level-connectomes-circuit-format-4)). Formats 1 to 3 compute exactly as before.
- The importer reads relative weights (`weights` in a recipe, `--relative` from flags), undirected sources as two directed connections, matrices without an ID row and column (`"labels": "order"`), MATLAB variables (`"format": "mat"`) and IDs joined from several columns. It reports asymmetry, the diagonal, nodes without connections and the range of the weights.
- **Null families for region-level graphs** ([docs/NULLS.md](docs/NULLS.md#nulls-for-region-level-graphs)). `strength-sa` rewires with degrees kept and then places the weights by simulated annealing so that every node's strength comes close to the measured one (Milisav et al. 2025, as in netneurotools). Strengths are kept approximately, so they are not claimed, and every report gives the largest and median relative strength error and the correlations of measured and drawn strengths. `geometry` swaps connections only when each new one falls in the length bin of the one it replaces, which keeps every degree and the number of connections per length bin exactly, and gives the weights by rank of length (Betzel and Bassett 2018). Both are named one by one and refused where they do not apply. The `nulls` command, the app's API and the Shuffled wiring page offer them.
- **Node positions in imported circuits.** A recipe may give each node a position in millimetres in a named space, and formats 3 and 4 carry it. Only the geometry null reads it. Files without positions are unchanged. The human recipe takes its 68 regions' coordinates from the same Zenodo record (unit assumed to be millimetres), so the human circuit gets a new SHA-256 and, through it, new null draws. Its weights and open-loop numbers are the same.
- For relative weights the `strength` null groups connections into ten equal-count weight bins and keeps each node's inputs per bin, and comparisons count draws that kept the measured wiring ([docs/NULLS.md](docs/NULLS.md#relative-weights)).
- The Explorer page shows a region-level graph by weight in partners, paths and influence, and `GET /api/explore/graphs`, paths and influence carry a `weights` block for such a graph only.
- **A human cortex through a recipe alone.** `human-shafiei2019-dk68` imports the 68-region group consensus structural connectome of Shafiei et al. 2020 (Zenodo 10.5281/zenodo.3067849, CC BY 4.0), with each region's hemisphere and resting-state network.
- `toolkit.sign_coverage` and `scripts/toolkit.py sign-coverage` count the neurons, connections and synapses with a sign under a circuit's own rule, by super class.
- **Open-loop experiments without a body.** `toolkit.open_loop` and `toolkit.open_loop_scan`, and the `open-loop` and `open-loop-scan` toolkit commands, drive chosen cell types, silence, scale or activate others and report the measured types' mean activity against the unmanipulated run, or rank every type by its effect on target types. They work on every circuit.
- Shuffled-wiring comparisons ([docs/NULLS.md](docs/NULLS.md)). `digitalfly.nulls` and `scripts/toolkit.py nulls` score a circuit against null versions of its wiring from sixteen seeded families (weight shuffle, degree, strength, side, super class, cell type, boundary and Erdős–Rényi, each with a sign-preserving variant). Every draw has a preservation report that checks what its family claims to keep against the measured wiring, flags anything claimed and not kept, and gives how far each neuron's in- and out-strength moved. Draws are written as labelled circuit files that every analysis can load, never under the measured circuit's name. The harness reports percentiles, effect sizes and empirical p-values, scores with fixed parameters or with each draw's global gain re-tuned to the measured operating point (engineered), keeps the wiring and weight-placement effects apart, takes score functions of your own, runs in parallel and resumes.
- `toolkit.hold` and `toolkit.bias_curve` take an optional `path` to run a circuit file directly. Without it nothing changes.
- **Agents reach the new commands.** The MCP server's `run_toolkit` runs `open-loop`, `open-loop-scan` and `nulls`, and a new tool, `import_recipe`, imports a committed connectome recipe by name. A `nulls` score file is code, so `--score` and `--save` are refused for agents.
- **An open-loop score for shuffled-wiring comparisons.** `nulls` takes a score that needs no code (`--open-measure`, `--open-drive`, `--open-silence`, `--open-scale`, `--open-activate`, `--open-ms` and `--open-average-ms`, or `nulls.open_loop_score` from Python). It scores the measured types' mean activity under the drive and manipulations, and their change when something is manipulated. It works with and without a body, is part of each wiring's task hash, and leaves out the built-in turn scores by itself on a circuit without a body. Agents may use it through `run_toolkit`. `nulls` also takes `--suggested`.
- **Experiments from the app.** `POST /api/experiments/open-loop`, `/api/experiments/open-loop-scan` and `/api/experiments/nulls` run those analyses as background jobs, and `POST /api/connectome/import` imports a committed recipe by name. Each request is checked in full before it is queued and is refused with a sentence that says what to change. One job of each kind runs at a time. Requests take names and numbers only, with no paths, score files or uploads.
- **Reports in the app.** `GET /api/reports` lists the saved toolkit reports of the app, agents and the command line, newest first, reading only the start of each file. `GET /api/reports/{id}` gives a report's Markdown and a bounded summary (a nulls report without its per-draw rows), and `/files/{kind}` downloads its files. Ids cannot name anything outside `runs/toolkit/` or follow a link.
- `GET /api/connectome/recipes` lists the committed recipes with whether their sources are downloaded and verified and whether their circuit is imported. `GET /api/connectome/cell-types` lists a circuit's cell types for pickers.
- Format 3 entries of the circuit list also give `default_input`, `suggested_parameters` and `suggested_label`. Older entries are unchanged.
- **The experiment pages.** The app has four new pages in its Painted Paper manner ([USAGE](docs/USAGE.md#experiments-in-the-app)). **Open loop** drives, changes and measures cell types in any brain, or scans every type, and draws what changed. **Shuffled wiring** scores a brain against its shuffles and draws where the measured wiring sits, keeping the wiring and weight-placement effects apart. **Other animals** lists the committed recipes with their licences, citations and files, and imports one with a button. **Reports** lists every saved toolkit report, including those agents made, and draws the ones whose kind it knows.
- **A poke on the front page.** Under the plates, the reader silences one cell type of a short pathway in the fly or the larva and the open-loop model answers, with the change in red and what was assumed beside it.
- The front page's plates follow the circuit list by species, so a new animal gets a plate by itself, with its art looked up by name or an empty specimen frame.
- The explorer opens on another brain with `?graph=NAME`, and a brain that is not the fly's starts on its own cell types at 1 synapse.
- The Python client has `open_loop`, `open_loop_scan`, `nulls`, `import_recipe`, `recipes`, `cell_types`, `reports`, `report`, `download_report` and `wait_for_job`. The MCP server has four more read-only tools, `list_reports`, `get_report`, `list_recipes` and `list_cell_types`.
- **A brain in parts.** The new **Parts** page (`#/connectome/parts`) opens any brain on the computer by its own hierarchy (super class, cell type, neuron, or group, region, node), with counts at each level, where its wiring and signs come from, one part close up with its strongest inputs and outputs drawn, and an ink matrix of who connects to whom between super classes or between the cell types of chosen classes, split by sign in proportion, capped at 150 rows and columns with what was left out said. It is backed by read-only endpoints that aggregate on the server, `GET /api/parts`, `/api/parts/types`, `/api/parts/type`, `/api/parts/members` and `/api/parts/matrix` ([USAGE](docs/USAGE.md#a-brain-in-parts)). Existing answers do not change.
- **Highlighting and saved sets.** A part can be picked on the Parts page, in Explorer results, in Open loop and Shuffled wiring answers and in the Live circuit. Picked parts form the brain's highlight, kept in the browser, and carry the same red diamond on every page. The highlight can be saved as a named set for its brain (`GET`, `POST /api/sets`, `PUT`, `DELETE /api/sets/{id}`, stored in `configs/local/part-sets.json`), and a set remembers its circuit's hash and names the parts a changed circuit lost. The Open loop and Shuffled wiring forms take a set or the highlight wherever they take cell types, and the command palette lists the sets.
- **Edited brains.** A changed copy of any circuit from an ordered list of operations: cut, scale, remove, set a sign and add (invented) connections, between cell types, one side of them or saved sets, each checked against the brain with a sentence when it does not fit ([docs/EDITS.md](docs/EDITS.md)). The copy keeps its parent's header whole, says in its title and kind that it is edited and not measured wiring, and records its parent's SHA-256, the chain of edits and every operation with its numbers. The same parent and operations give the same bytes, names start with `edit-`, and only files the editor wrote are replaced or deleted by it. A fly copy that loses its readout or input on one side loses its body by rule. On an undirected brain every operation acts on unordered pairs. A name is held by a lock across processes while it is saved or deleted, a copy is loaded once before it is declared saved, one edit is bounded (50 operations, 200,000 added connections, and fewer operations on brains above three million connections), and the command line asks the running app (`GET /api/edits/busy`) before it replaces or deletes an edit. `digitalfly.edits`, `scripts/toolkit.py edit` (with `--dry-run`, `--list` and `--delete`), `POST /api/edits/preview`, `POST /api/edits`, `GET /api/edits`, `DELETE /api/edits/{name}`, client methods, and the MCP tools `preview_edit`, `list_edits`, `save_edit` and `delete_edit`.
- **Fitting a brain** ([docs/FITTING.md](docs/FITTING.md)). `digitalfly.fit` chooses a brain's free settings (the global gain, the input gain, the signs of cell types whose every neuron has no sign, and output multipliers) so that open-loop runs meet targets a person gives, each with its source. Nothing measured is fitted. The loss is the mean squared residual of the targets, and the optimiser is SciPy's bounded least squares from several seeded starts, with signs rounded and the rest polished, every run going through Open loop's model. The report gives the error on the fitted and on held-out targets (a chosen split or leave-one-out) next to the defaults', each setting's spread across starts, the values that fit about as well and a verdict (pinned, not pinned, not seen, with no number for a setting the targets do not see), and the wiring test, which fits the same targets on shuffled wiring by the same procedure and says in words when they do not show that the wiring matters. Its warnings come first. A fit saves as a fitted brain (`edit-fit-NAME`), written by the editor, titled fitted and not measured, with the fit's record and its fitted gains as suggested parameters. Every request is planned and bounded before it runs (12 settings, 24 targets, 50,000 neurons, about half an hour), and the same request gives the same report with any number of workers or threads. `scripts/toolkit.py fit`, `POST /api/experiments/fit` (a job with progress and cancel), `POST /api/fits`, `GET /api/fits`, client methods and the MCP tools `start_fit`, `save_fit` and `list_fits`.
- **Fitting, after its review.** A setting is pinned only when no other value fits about as well with the other free settings refitted, settings that trade off are named, and one start never reads as agreement. Duplicate targets are refused. A fit stopped by its budget, or beaten by its own profile, is flagged and never pinned. A run is timed when the fit is planned, and a fit past its time limit ends as an error. Cancelling removes the fit's temporary files, and old ones are swept. An edit or a shuffled draw of a fitted brain drops the fit and says its parent was fitted, `edit-fit-` names are kept for fits, and every run on a fitted brain says whether it ran as fitted, without its multipliers or with its signs only (a half-fitted start is refused). The worked example was run again, and its second projection-neuron sign is now reported as not pinned.
- **The Fit a brain page** (`#/experiments/fit`). Choose a brain and what is free, enter targets in a table, choose the held-out check and the wiring test, and read the answer drawn. Each target on a line of activity with the brain before the fit in grey, after it in ink and the error that remains in red, each setting on its bounds, and the wiring test as a strip of shuffles with the brain's mark. Then save the fitted brain and run Open loop on it as fitted.
- `toolkit.open_loop` and `toolkit.open_loop_scan` take `standing` output multipliers, applied in every run, and `open-loop`, `open-loop-scan` and their API requests take `fitted` to run a fitted brain as fitted. Without them nothing changes.
- **The Edit a brain page** (`#/connectome/edit`). Choose a brain, build the list of edits from its parts or saved sets, and see before saving the numbers before and after, one part close up with every changed line in red and its number, and the cells of the matrix the edit touches. Save it under a name, then run one open-loop experiment on the brain and on its edit and read the two answers side by side with the difference in red. The edited brains on this computer are listed with their parents and operations in words. The address keeps the brain, the operations and the part in focus.
- Edited copies are marked wherever a circuit appears: the circuit list and explorer graphs (an `edited` block), the Parts page, the explorer's answers, open-loop and other toolkit reports (their wiring, sign and weight labels say `edited:`), run descriptions and the methods draft. Shuffled-wiring draws are listed with a `null_draw` block. Neither is ever chosen as an animal's plate on the front page or counted as another wiring diagram there. No answer about any other circuit changes.
- Links into the app's pages for a part: `#/experiments/open-loop?circuit=NAME&drive=TYPE` (or `silence`, `measure`) fills in the form, `#/connectome/explorer?type=TYPE&graph=NAME` opens a type's partners in its own brain, and `#/connectome/circuit?type=TYPE` selects it in the live circuit.

### Changed

- **The app is named Connectarium.** It began as DigitalFly, a simulation of one embodied fruit fly, and now holds brain models built from measured wiring in several animals. DigitalFly is now the name of the fly inside it, the adult fly that walks, turns and sees in the Workbench. The docs, the app's messages and command-line help, the API's and the MCP server's titles, and the human-readable names in newly written provenance records, methods drafts and NWB files say Connectarium. What programs read keeps the old name, so that saved runs, circuits, plugins, settings and scripts work as before. That is the Python package `digitalfly`, the circuit format `digitalfly-circuit`, the `DIGITALFLY_*` settings variables, the plugin group `digitalfly.plugins`, the MCP server's own name, the health check's `"service": "DigitalFly"` (the launcher and the doctor recognise a running app by it), the browser's storage keys, the `digitalfly:` terms, ids and keys in provenance records, and the repository name frankenfly. Files of runs saved before the rename are never rewritten and keep the name DigitalFly. The suggested name for registering the MCP server is now `connectarium`, and a registration made earlier under `digitalfly` keeps working. No number changes.
- **A new look.** The interface is white paper and ink with one red for what changed or matters, cobalt as the second series, and a designed dark mode. It is set in Instrument Serif, Instrument Sans and IBM Plex Mono, served from this computer. The front page opens with a painted meadow, the fruit fly and the animals as plates with ink drawings. Small text is one pixel larger. Motion is quiet and switches off under reduced motion. The two typeface packages from npm are no longer used and were removed.
- The older pages follow the Painted Paper style: ruled sections with serif headings instead of boxed cards, underlined tabs, mono labels, ruled number strips and action rows. The leftover greens of the earlier design are gone. The atlas canvas and the imported-connectivity graph draw in the theme's own colours and follow a theme change, with DNa02 in red.
- **Jobs** names every kind of job and links a finished experiment to its report. The end-to-end tests take another port with `E2E_PORT`.
- Imports and circuit builds refuse names that start with `edit-`, which are kept for edited brains. The MCP server's one tool that deletes anything is `delete_edit`, which deletes only edited brains.
- `/api/capabilities` lists the new job kinds (`open-loop`, `open-loop-scan`, `nulls`, `import`).
- `nulls` worker processes load the circuit file the planner resolved instead of looking the name up again, so a comparison never scores two files of one name. The numbers are the same.
- The toolkit writes each report's JSON and Markdown whole before it replaces a file. `open-loop` and `open-loop-scan` also save their Markdown, and `nulls` and `open-loop-scan` print progress lines with `--progress`. `scripts/import_connectome.py build --json` ends with a one-line summary.
- The MCP server refuses abbreviated forms of the options it sets itself (`--ou` for `--out`, `--work` for `--workers`), which the command line would otherwise accept.
- **Undirected circuits stay undirected in their null draws.** Every family rewired the two connections of an undirected pair apart, so draws of the human cortex were asymmetric (in a degree draw only 42% of pairs kept their reverse). Every family now rewires unordered pairs, the families that move partners by double-edge swaps within their groups, and writes both directions, and the preservation report claims `symmetric`. `--multi-edges keep` is refused for such circuits. This changes every null draw of an undirected circuit, and the human comparison in the walk-through was rerun. Of its two earlier findings, precentral receiving less of the visual input than its nulls survives, also against strength and geometry, and superior parietal holds only against the geometry null. Draws of directed circuits are identical to before.
- **The worm counts glutamate as excitatory by default.** The `celegans-witvliet2021` recipe's sign rule gives glutamate, and acetylcholine with glutamate, +1 instead of "other". It is an assumption, stated with its basis (glutamate receptors on the command interneurons and GLR-1 in ASH's targets) and its known exceptions (AWC inhibits AIY through glutamate-gated chloride channels, named GLC-3 by a later paper that also suggests inhibition of AIA). With it the touch and nociceptor neurons drive the circuit with `other_transmitters=excluded`, which left everything at 0 before. The rebuilt worm circuit has a new SHA-256 and changes the numbers of worm runs with `excluded`. Runs with `excitatory` are unchanged. The walk-through gives the new numbers ([the worm](docs/CONNECTOMES.md#walk-through-c-elegans)).
- Circuits without a body are refused with a sentence naming the circuit wherever a turn command or the fly body is needed (closed-loop runs and the Workbench, hold, bias and ablation analyses, robustness and readout tables, the scorecard). Neuroglancer links say why they are refused for data that is not FlyWire v783. The app lists such circuits with their animal and does not offer them to the Workbench.

**Replay compatibility.** Format 1 and 2 circuits load and compute exactly as before, and their circuit-list entries, descriptions and exports are unchanged. Every new behaviour needs a format-3 file or a new function. No default changed. Shuffled draws, edited brains and fitted brains name the version that wrote them. A draw written during development, under the number 0.7.0, and the same draw written by 0.8.0 differ in that one field. The wiring and its hash are the same.

## [0.7.0] - 2026-11-13

Version-bump commit `2ec23c9`.

The first release on the way to a research hub (plan: [docs/ROADMAP.md](docs/ROADMAP.md)), built as the roadmap's five v0.7 tracks and a redesign:

- **A.** A validation scorecard that scores each model against published perturbation results.
- **B.** A connectivity explorer, with Neuroglancer links.
- **C.** A provenance manifest, a methods draft and NWB export for every run.
- **D.** An optional GPU brain backend.
- **E.** An MCP server for AI agents, and a plugin API.
- **Redesign.** The app is reorganised as a hub with a sidebar, an Overview page, a command palette and a dark theme.

Results remain properties of these models, not fly biology.

**Replay compatibility.** Every new option is off by default: the torch backend, plugins, and per-run plugin choices, which are not even serialized when unset. So committed circuits and default parameters compute exactly what v0.6 did, and configuration hashes and exports of runs without the new options are unchanged. Exports move to schema 6 (they add the provenance manifest and methods draft), and runs saved by earlier versions still load, replay, and convert to NWB. No pin that changes replay numbers moved.

**Intentional behavior changes:**

- An empty or unknown address opens the Overview instead of the Workbench.
- The old page addresses (`#/experiments`, `#/atlas/…`) redirect to their new pages.
- Background jobs run with unbuffered output, so a failed job reports its real error.

### Added

- `docs/ROADMAP.md`: the plan from v0.7 to v1.0, with a survey of related tools and datasets.
- **A validation scorecard** (roadmap track A). `scripts/toolkit.py scorecard` and `digitalfly.scorecard` score the engineered model or any circuit, with rate or spiking dynamics, on the toy or FlyGym body, against eight published perturbation → behavior results: DNa02 activated on one side and silenced on both (Rayshubskiy et al. 2025), DNp09 activated on one side (Bidaye et al. 2020), MDN activated (Bidaye et al. 2014), the Giant Fiber (von Reyn et al. 2014), the antennal grooming neurons aDN1/aDN2 (Hampel et al. 2015), left-right symmetry (Buchanan et al. 2015) and sugar taste neurons → MN9 (Shiu et al. 2024). Each test cites its source, manipulates cell types with the existing interventions on matched-seed trials, and gives pass, partial or fail by a rule written down before any model was scored, with the measured number; it is "not testable" when the circuit lacks the cell types and "blocked" when the fly lacks the sense or motor program, and it says when a result follows from the engineered readout ("by construction"). Results go to `runs/toolkit/` and the latest card per model to `runs/scorecards/`. The Experiments page shows them in a **Validation scorecard** panel and scores the Workbench model as a background job (`GET /api/scorecards`, `POST /api/scorecards/run`, job kind `scorecard`). A fast toy-body scorecard of the engineered model and the DNa02 circuit runs with the backend tests. Measured results and caveats: research guide, "Validation scorecard". One measure was corrected after the first FlyGym scores and before release: rotational speed is read over 0.25 s bins, because FlyGym's body yaws with every stride (logged in the guide).
- **A connectivity explorer** (`digitalfly.explore`) over the whole FlyWire v783 brain, read from the prepared archive, or any circuit: upstream and downstream partners by cell type or neuron; the strongest (largest product of input fractions) and shortest (fewest steps) paths between cell types or neurons, exact by Dijkstra, with the best path through each other connection as alternatives; and a steady-state influence score after the BANC ConnectomeInfluenceCalculator (signed synapse counts rescaled so the largest real eigenvalue is 0.99, `r = (I − W̃)⁻¹ s`), labelled a linear approximation. Signs follow the model's transmitter rule. On the reference laptop the whole brain loads in about half a second and holds about 0.4 GB; queries take 0.01–1.4 s. It is exposed through `GET /api/explore/graphs`, `/lookup`, `/partners`, `/paths` and `/influence`, the Python client (`partners`, `paths`, `influence`, `neuroglancer`, `explore_graphs`) and `scripts/toolkit.py partners`, `route`, `influence` and `neuroglancer`.
- **Connectivity explorer tab** in the Neural atlas (`#/atlas/explore`). Every result row silences or activates its cell type in the running circuit in one click, or opens **Build a circuit** with it as the seed; a path can seed a build as a whole.
- **Neuroglancer links** for any selection, path or circuit (`POST /api/explore/neuroglancer`): one coloured layer per group in a brain outline, with the neurons streamed from FlyWire's public v783 segmentation, so nothing is downloaded beforehand. At most 5,000 neurons per link by default.
- **Provenance manifest** (export schema 6). Every export now carries `ro-crate-metadata.json`, an [RO-Crate 1.1](https://w3id.org/ro/crate/1.1) manifest: each file with its SHA-256, DigitalFly's version and git commit (and whether the checkout had uncommitted changes), the installed package versions, the SHA-256 of every dependency lock, the connectome release with its source files' URLs and hashes, the circuit file's hash and build settings, the FlyVis checkpoint and bridge hashes, the seed, the body, sensor and neural model choices, the input schedule, and every setting that differs from the defaults. `metadata.json` gains `code`, `connectome_sources` and `parameter_diff`. For runs saved before, `GET /api/runs/FOLDER/manifest` and `scripts/toolkit.py manifest` build the manifest from `metadata.json` (the git commit is then "not recorded"; connectome sources come from the circuit file only when its hash still matches).
- **Methods draft.** Each export also carries `methods.md`, a methods paragraph drafted only from the manifest (software, body, sensor, circuit and its sources, dynamics, readout, time steps, seed, target, schedule, changed settings, software stack). `GET /api/runs/FOLDER/methods`, `GET /api/batches/COMPARISON_ID/methods` (a comparison: what all trials share, what varies, conditions and statistics) and `scripts/toolkit.py methods RUN [RUN ...]` return it for any saved run.
- **NWB export** (optional; `backend/requirements-nwb.lock` with pynwb 4.2.0, or `./scripts/setup.sh --with nwb`). `digitalfly.nwb`, `GET /api/runs/FOLDER/nwb` and `scripts/toolkit.py nwb RUN` write a saved run as an NWB 2 file that passes pynwb's validator: body position and heading in a behavior module, readout activity as a `TimeSeries` with a table of each column's cell type, side and FlyWire root IDs, per-type activity when recorded, the readout neurons' spikes as `Units`, the target as stimulus `TimeSeries` and the interventions as a `TimeIntervals` table, with the manifest in `scratch`. Runs of every schema the library reads convert.
- **Spike times.** Spiking runs now also save `spikes_readout.npz`: the time of every spike of every readout neuron, with its cell type, side and root ID (up to 5,000,000 spikes per run). Recording them changes no number of the run.
- The run library's download button opens a menu: **ZIP**, **NWB** (when pynwb is installed), **Manifest** and **Methods** (the drafted paragraph, with a copy button). Comparison summaries have a **Methods draft** button, and the export notice links the NWB file.
- **An MCP server** (roadmap track E). AI agents such as Claude Code can drive the running app with `scripts/mcp.py` or the `digitalfly-mcp` command, over stdio.
  - **Tools (32).** They cover:
    - status;
    - circuits and circuit builds;
    - the live run: reset, run, pause, step, `run_for`, target, interventions and connectome parameters;
    - export;
    - comparisons;
    - toolkit trials, sweeps and commands;
    - the scorecard;
    - the connectivity explorer, including Neuroglancer links;
    - saved runs with their manifest and methods draft;
    - NWB export;
    - plugins and their metrics.
  - **Safety.** Every tool goes through `digitalfly.client`. Read-only tools carry MCP's read-only annotation. Nothing deletes or overwrites saved data. `reset_run` and `start_comparison` replace a recorded live run only with `discard_current: true`.
  - **Audit log.** Every call is appended to `audit/mcp.jsonl` (git-ignored) before and after it runs.
  - **Install.** The official MCP Python SDK (mcp 2.3.0) comes from a new optional hashed lock, `backend/requirements-mcp.lock`, through `./scripts/setup.sh --with mcp`. That is 0.72 MB of downloads on top of the FlyVis and NWB locks, about 6.5 MB without them.
  - **Docs.** [USAGE.md](docs/USAGE.md#agents-and-the-mcp-server) shows how to add the server to Claude Code (`claude mcp add digitalfly -- …`) and other MCP clients, next to the Virtual Fly Brain MCP server.
- **Plugins** (plugin API 1, [PLUGINS.md](docs/PLUGINS.md)). Python packages with a `digitalfly.plugins` entry point can add:
  - sensors that replace the geometric encoder's two values (`RunConfig.plugins.sensor`);
  - stimulus programs that write a protocol;
  - scorecard tests (`scorecard --plugin-tests`);
  - metrics on saved runs (`scripts/toolkit.py metrics`, `GET /api/runs/KEY/metrics`);
  - toolkit commands (`scripts/toolkit.py plugin:command`).

  Plugins never change defaults: `RunConfig.plugins` is not even serialized when unset, and cards with plugin tests are never published as the app's latest. A run that uses a plugin records it, with its version, in its metadata, RO-Crate manifest and methods draft. `GET /api/plugins` and a **Plugins** section on the Experiments page list what is installed, with errors for plugins that fail to load. [`examples/plugins/`](examples/plugins/digitalfly-example-plugin) holds an example with one of each contribution.
- `digitalfly.client` adds calls for:
  - circuits and builds, jobs and scorecards;
  - comparisons and their summaries;
  - run manifests, methods drafts, replay checks and NWB downloads;
  - plugins and plugin metrics.
- `scripts/toolkit.py scorecard --tests none`: score only plugin tests. A partial or empty card is never published.
- `scripts/doctor.py` reports whether the MCP SDK is installed, and CI's dependency audit covers the MCP lock.
- **A GPU brain backend** (roadmap track D). `connectome_parameters.backend` chooses where the connectome model runs: `cpu` (default, NumPy and SciPy, unchanged) or `torch`, PyTorch on an NVIDIA GPU (**Brain backend** in the Workbench). Rate dynamics use the same update around one cuSPARSE product per step and match the CPU path within float rounding (at most 6 × 10⁻¹⁶ on every committed circuit and the whole brain). Spiking dynamics integrate every neuron through each 1 ms step in one Triton kernel (no spike reaches another neuron sooner than the 1.8 ms delay) and deliver only the spiking neurons' connections, in fixed point, so a run repeats exactly for its seed; their Poisson input comes from another generator, so they agree with the CPU path in distribution. On the reference laptop's RTX 4050 the whole brain takes 0.69 ms per 1 ms step with rate dynamics and 1.25 ms with spiking dynamics, about 8× and 14× faster than the CPU path measured alongside, in under 100 MB of GPU memory; the 3,000–4,000-neuron circuits gain about 4× with spiking dynamics and nothing with rate dynamics. The backend is fixed for a run, exports record it, GPU runs replay on the GPU, and `/api/capabilities` says whether it is available here and why not.
- **An agreement harness** (`digitalfly.neural.agreement`, `scripts/benchmark.py --check`) checks the GPU backend against the CPU backend on every committed circuit and local whole-brain build: rate dynamics neuron by neuron, spiking dynamics over eight seeds by per-neuron rate correlation, population rate (all and recurrent neurons) and readout spike counts, in the style of the Eon Systems fly-brain harness against Brian2. All circuits pass; the research guide gives the numbers and the harness's sensitivity.
- `scripts/benchmark.py --neural --backend cpu|torch|both` times both backends; reports include GPU memory and what else was using the GPU.
- **An optional GPU environment.** `backend/requirements-gpu.lock` (the runtime lock plus PyTorch 2.13.0 with CUDA 13.0, Triton, and FlyGym's MuJoCo Warp extra: warp-lang 1.14.0, mujoco-warp 3.9.0.1; about 2.9 GB of downloads on Linux x86-64), installed by `./scripts/setup.sh --with gpu` into its own `backend/.venv-gpu`; `./scripts/start.sh --gpu` runs the app from it. The app's environment and the FlyVis lock are unchanged.
- **Batched worlds (experimental).** `digitalfly.simulation.batched` and `scripts/benchmark.py --worlds` run the app's FlyGym body in many MuJoCo Warp worlds at once (FlyGym 2.1's `GPUSimulation`) against CPU MuJoCo, from the same recorded commands. They are not used by the toolkit's trials: the closed loop needs per-step leg contact forces and a batched controller that `GPUSimulation` does not provide, and MuJoCo Warp's float32 physics without the noslip solver drifts from the CPU engine that recorded runs replay on. Throughput and drift are in the research guide.
- `backend/tests/test_gpu.py`: the defaults everywhere, the torch code on PyTorch's CPU device where PyTorch is installed, and the Triton kernels, the harness, replay and batched worlds where CUDA is (`backend/.venv-gpu/bin/python -m pytest backend/tests/test_gpu.py`); they skip cleanly elsewhere.

### Changed

- **The app is a research hub with a sidebar** instead of three tabs under a large banner. The sidebar groups every page: **Overview**; **Simulate** (Workbench); **Experiments** (Protocols & comparisons, Run library, Jobs); **Validate** (Scorecard); **Connectome** (Explorer, Build a circuit, Live circuit); **Anatomy** (Atlas, Imported connectivity); **Extend** (Plugins, and **Agents & MCP**, a short how-to for the MCP server). It collapses to icons (remembered in the browser) and is a drawer on phones. Each page has its own address (`#/experiments/library`, `#/connectome/explorer`, ...); the old ones (`#/experiments`, `#/atlas/circuit`, `#/atlas/explore`, ...) redirect to the page that now holds the same view, without a history entry. Each page opens with a compact header (title, one line, its actions) instead of the banner.
- **Overview**: the live simulation (with Run/Pause and a link to the Workbench), recent runs, the latest scorecard per model as pass / partial / fail chips, running and recent jobs, installed plugins, quick actions (set up the first experiment, build a circuit, explore DNa02, run the scorecard) and the caveat that results are properties of these models, not fly biology. It reads existing endpoints only. An empty or unknown address now opens the Overview rather than the Workbench.
- **Command palette** (Ctrl+K or ⌘K, or the header's search box): jump to any page, run common actions (run or pause, step, export the current run, set up the first experiment, score the Workbench model, switch theme, collapse the sidebar, model notes, Quit) and look up cell types to open in the connectivity explorer (`#/connectome/explorer?type=DNa02`).
- **Dark theme.** Every colour is a theme token on `:root`, with dark values applied under `prefers-color-scheme: dark` or when chosen with the header's sun/moon button (kept in the browser's storage; the palette can return to following the system). Charts, the arena map, the live circuit (its activity colours now mix two tokens) and both anatomy views are drawn from the tokens. `tests/readability.test.mjs` checks 4.5:1 small-text contrast in both themes, that the two dark blocks match, and that no stylesheet writes a light-only colour outside the tokens. A small `theme-init.js`, served by the app, applies a stored choice before the first paint.
- **One component style**: selects (including the explorer's **Graph**), text and number fields, buttons, segmented controls, table headers, chips and cards share one look. The header is compact: brand, search, connection, a running-jobs count that links to **Jobs**, theme, model notes and Quit.
- Page content now adapts to the width of the page column (container queries) rather than of the window, so the sidebar never squeezes a layout meant for a wider screen.

### Fixed

- The end-to-end test of the run library looked for a per-run download link that the export menu had replaced; it now finds the row by its export menu.
- A background job that failed after printing reported its last printed line as the error instead of its error message: Python buffered the job's output, so the error arrived first. Jobs now run unbuffered.
- `./scripts/setup.sh --with nwb` was refused as an unknown part, although the help listed it.

## [0.6.0] - 2026-10-22

Version-bump commit `ccca791`.

A robustness and research-workflow release. The simulation worker, the toolkit and the circuit builder now survive failures instead of stopping; new engineered manipulations, a motor path, side-balanced circuits and an assumption-sensitivity analysis make the connectome model easier to test; runs can be verified, annotated and summarized from the app; and DigitalFly installs through Docker, a dev container or Python 3.13 and 3.14. Results remain properties of these models, not fly biology.

**Replay compatibility.** Committed circuits and default parameters compute exactly what v0.5 did. Every new model option (cell-type manipulations, the motor path, side balancing, per-type activity recording) is off by default, and runs without them were checked bit for bit against v0.5 output on both committed circuits with rate and spiking dynamics. Runs exported by earlier versions (schemas 2 and 3) still load and replay, including v0.5 spiking runs with live parameter edits, which replay through a compatibility path (below). The FlyGym fast path still matches FlyGym's own controller bit for bit. No pin that changes replay numbers (NumPy, SciPy, Numba, MuJoCo, FlyGym) moved.

**Intentional behavior changes** (details under Changed):

- With spiking dynamics, a live parameter edit now keeps the running network; v0.5 restarted it from rest. This was a bug, which v0.5 runs keep for exact replay.
- Fits to the recorded fly leave out the optogenetic stimulation epochs by default (`--include-stimulus` restores v0.5's fit). The published fly fit has not yet been re-run this way.
- A run that reaches the recording limit pauses instead of failing, and the 10,000-change budget counts only manual input changes.
- When a comparison ends, the Workbench returns to the configuration it had before, and Cancel saves the unfinished trial marked partial.
- `MUJOCO_GL` is no longer forced to `egl`: the first FlyGym start picks a backend that works.
- The `/api/docs` page is gone; the schema stays at `/api/openapi.json`.
- Toolkit sweeps save a failed trial as an error row and carry on, then exit with an error.

### Added

#### Neural models and interventions

- **Per-side cell-type manipulations.** `Interventions.cell_types` takes `{name, side, mode, value}` for any cell type of the running circuit, on the left, the right or both sides: `silence`, `scale` (output × 0–2) or `activate` (independent Poisson input above 0 and up to 500 Hz with spiking dynamics, a rate clamped above 0 and up to 1 with rate dynamics). They work live, as initial interventions, in protocol events and in comparisons, are labeled engineered manipulations (equations in `docs/ARCHITECTURE.md`), are listed in exports and counted in the live view.
- **An engineered motor path** between the readout and the legs, all live-editable and replayed: `readout_weights` per readout type, `readout_pool` (`sum` or `mean`), `motor_delay_ms` (0–500, a delay line of whole neural steps) and `motor_tau_ms` (0–1000, a first-order low-pass). The defaults leave it off.
- `motor_clipped_fraction`, the share of control intervals whose motor command was clipped, in exports, the live connectome block and toolkit trial rows, with a warning in the app when turning is saturated more than half the time.
- **Custom comparison conditions**: labeled conditions with their own interventions and, with the connectome model, live-editable parameters, up to six conditions in all.

#### Circuits and science

- **Side-balanced circuits.** `build_circuit.py build --balance-sides` (`balance_sides` in `POST /api/connectome/build`, **Balance left and right** in the app) applies the neuron cap per cell type and side, keeping each type's left and right neurons in pairs. The header records the rule and a `side_balance` report, and the circuit list says which circuits are balanced. Unbalanced builds are unchanged and still rebuild byte for byte.
- **Two new committed circuits**, `fafb783-dna02-balanced` (3,000 neurons) and `fafb783-steering-balanced` (3,999), with their FlyVis bridges (CC BY-NC 4.0). The original circuits are unchanged and remain the defaults. Measured on these models: balancing reduces the DNa02 circuit's left bias (equal-input turn −0.179 → −0.082 with rate dynamics, −0.683 → −0.188 with spiking dynamics) without removing it, and lifts its toy-body reaching from 0/60 to 10/60 while it still orbits the target (radius 7.5 → 2.9 mm); the balanced steering circuit reaches 60/60 where the original reaches 57/60 (see the research guide).
- **Assumption sensitivity.** `scripts/toolkit.py robustness` reruns the bias curve, the held-target readouts and optionally short reach trials over a grid of the model's assumptions (sign rule, synapse threshold, readout pooling and weights, dynamics, circuit, seed) and reports which qualitative conclusions hold in every variant. The DNa02 circuit's left turns (with equal input, and for targets ahead, to the left and 45° right) hold in all 12 sign-rule × threshold × dynamics variants; of the steering circuit's conclusions only "a target 90° left turns it left" does.
- `scripts/toolkit.py readouts`, the command behind the research guide's table "What the circuits compute"; it reproduces the published values.
- Recorded-fly fits: recordings carry per-sample valid flags (an optional `valid` column in CSV recordings), `compare --include-stimulus`, and each source's rate mean, median and 99th percentile. `compare` takes `--recording` and `--run` more than once and reports the spread of each fit across flies and runs (`compare.summarize_fits`).
- `ablation` and `toolkit.ablation_scan` take `--mode scale` or `activate` with `--value`, and `--side left` or `right`; the default scan computes the same numbers as before.

#### Research toolkit

- Resilient sweeps: a failing trial becomes a row with its settings, configuration and error text; results stream to `.jsonl` and `.csv` as they finish; `--resume` skips trials already saved, matched by a hash of the configuration, the run settings and the circuit file. A worker process that dies (killed, out of memory) costs only the trials it held, which rerun alone.
- Statistics in every `trials` report: Wilson intervals for fractions, seeded bootstrap intervals for means and matched-seed paired differences between conditions (`toolkit.summarize`). Every saved report records the git commit, command line, circuits with their SHA-256, Python, platform and package versions.
- `toolkit.TrialLog` (moved from `scripts/toolkit.py`), which `scripts/evaluate_models.py` now uses to stream every trial, with `--resume` and `--out`.
- `scripts/toolkit.py jump` exposes `jumping_target_run`; `paths` saves its result; `ablation` takes a repeatable `--type` for names with commas.
- `Experiment(record=False)` keeps no samples; toolkit trials use it, so they have no 300-second limit, with identical numbers.
- `scripts/benchmark.py --neural` times one 1 ms neural step of every committed circuit (and local whole-brain builds) with both dynamics; `--flyvis` times FlyVis or records why it was skipped.
- **A Python client for the running app**, `digitalfly.client` (standard library, plus `websockets` for streaming): status, reset, run, pause, step, stimulus, interventions and connectome parameters merged into the current values, export, saved runs, `wait_until` and `stream`. `examples/` has a client script and a toolkit batch over seeds, both run by the tests.
- Downloads (`fetch_recording.py`, `fetch_flyvis.py`, the builder's fetch) retry with backoff, resume interrupted files with HTTP Range requests, and fail in one line; sizes and hashes are still checked.

#### Simulation, replay and exports

- **Replay verification from the app.** **Verify replay** in the run library, or `POST /api/runs/{key}/replay`, checks a saved run in a background process and shows the verdict, including whether the recorded Python, package versions and lockfiles still match (`verified` on each run). `scripts/replay.py` is importable (`replay()`, `verdict()`) and `--save` writes `replay.json`.
- **Background jobs**: replay checks and circuit builds run as low-priority subprocesses, one of each kind at a time, listed by `GET /api/jobs` and stopped by `POST /api/jobs/{id}/cancel`.
- **Configuration presets.** `configs/` ships `default`, `steering-circuit`, `spiking-dna02`, `flyvis-eyes` and `first-experiment`; presets saved in the app go to the ignored `configs/local/` (`GET`/`POST`/`DELETE /api/configs`), each validated in full and listed as unavailable, with the reason, when this computer cannot run it. `start.sh --config` takes a preset name.
- **Export schema 5**: `telemetry.csv` appends the target's bearing and distance, the target in effect and a short intervention code (replay ignores them); metrics add `min_target_distance_mm`; `record_activity: "types"` saves every cell type's mean activity per control step in `activity_types.npz`. Exports also record the lockfile hashes and, for FlyVis runs, the network, checkpoint and bridge hashes.
- **Share-safe exports** (`POST /api/export {"share_safe": true}`, **Share-safe export** in the app) leave out the operating-system string and replace absolute paths and the computer's name.
- `GET /api/schema/state` serves the JSON Schema of the live state; `scripts/gen_types.py` turns it and `/api/openapi.json` into the frontend's `src/api.gen.ts`.

#### Run library and comparisons

- `GET /api/runs` pages (`offset`, `limit`, `X-Total-Count`, `include_empty`) and filters by model, circuit, comparison, tag and text; `DELETE /api/runs/{key}` removes a run's folder and ZIP (never the run being recorded); `PATCH /api/runs/{key}` sets tags and notes, kept in `annotations.json` so `metadata.json` never changes.
- `GET /api/batches/{id}/summary` (and `?format=csv`): per condition, the mean, SD and 95% interval of each metric, and matched-seed differences from the first condition, counting only complete trials once per condition and seed.
- Comparisons can run unpaced (`max_speed`, **Run as fast as possible**) with identical results.

#### Browser UI and accessibility

- Workbench and Live circuit controls for per-side silence, scale and activate, with the manipulations in force and their neuron counts; the motor path with a clipping warning; custom conditions, partial-trial and restore notices on the Experiments page; **Verify replay** and a **Background jobs** panel; presets; a **Share-safe export** checkbox; **Remove protocol (free run)** on the protocol banner.
- The run library pages (**Load more**), filters, deletes after a confirm step, shows tags as filter chips and edits tags and notes; a comparison's **Comparison statistics** show each condition's mean, interval and paired differences, a chart and **Download CSV**, with small-n and wide-interval warnings.
- The Build tab's **Balance left and right**, and a left/right balanced badge in the circuit lists and the live view.
- The page and atlas tab live in the URL (`#/workbench`, `#/atlas/circuit`, …), and unsent drafts (protocol, conditions, builds, imported connectivity) persist in the browser until submitted. Error boundaries offer **Reload this view**.
- Accessibility: page and atlas tabs are tablists with arrow keys; segmented controls carry `aria-pressed`; the circuit diagram is one Tab stop with arrow-key movement; the arena target moves with the arrow keys; every control shows a focus ring; live regions announce only transitions; small text reaches 4.5:1 contrast with an 11 px floor.

#### Installation and operations

- **Docker image** (`Dockerfile`, `docker-compose.yml`): Ubuntu 24.04 with Python 3.12 and the hashed locks, the built interface, and Mesa EGL rendering on the CPU without a display (OSMesa fallback); a non-root user, named volumes for runs, caches and presets, a health check, optional `EXTRAS`, and a port published to 127.0.0.1 only. A **dev container** (`.devcontainer/`) builds its `dev` target. [docs/INSTALL.md](docs/INSTALL.md) covers native installs, Docker, the dev container, headless servers and WSL2 (untested).
- `scripts/setup.sh --backend-only` (no Node.js), `--with builder,flyvis,recording` and `--check`; without options setup does what it did before.
- `scripts/doctor.py` checks Python, the installed lock, Node, the frontend build, OpenGL backends, optional parts, caches, disk space, writable data folders and the port, one line per check with a fix.
- **Python 3.13 and 3.14** run the base app (`requires-python <3.15`) through `PYTHON_BIN`; 3.12 stays the default and the recorded stack, and FlyVis needs 3.12.
- `start.sh --host` (or `DIGITALFLY_HOST`) with the explicit acknowledgement `DIGITALFLY_ALLOW_NETWORK_BIND=1`, and `DIGITALFLY_ALLOWED_ORIGINS` for extra exact origins, for containers and tunnels. Without them the bind and the Host, Origin and CSP checks are unchanged.
- At startup the server removes leftovers of interrupted exports, deletions, replay checks and builds older than an hour. `/api/capabilities` reports the code's own limits, whether compound-eye vision can render, and whether jobs and presets (and saving them) are available; `/api/health` reports the version.

#### CI and quality

- CI runs the fast backend tests on Python 3.12, 3.13 and 3.14 with `pip check` and a check that the generated TypeScript types are current; the frontend on Node 24 and 22.12.0; the FlyGym physics tests under Xvfb; browser end-to-end tests; and pip-audit over every lock plus `npm audit`. A Docker workflow builds and smoke-tests the image, a weekly workflow checks every pinned download URL, and Dependabot proposes grouped weekly updates, leaving the replay-sensitive packages alone. The actions move to v7.
- End-to-end tests with Playwright 1.56.1 (`npm --prefix frontend run e2e`): ten tests drive the built app in headless Chromium against the toy engine.
- `./scripts/check.sh` runs the physics tests under `xvfb-run` when there is no display and no working EGL.
- The backend suite grows from 88 to 356 tests (12 of them FlyGym physics tests) and the frontend unit tests from 27 to 81.
- `CONTRIBUTING.md`, `SECURITY.md`, issue forms, a pull request template, this changelog, `CITATION.cff`, the license notices for every committed data asset, and [docs/evidence/README.md](docs/evidence/README.md) with the command behind every published number.

### Changed

#### Simulation and replay

- **Spiking networks keep their state across live parameter edits.** v0.5 rebuilt the network at every connectome parameter edit, even of the readout-only output gain, so the turn command dropped to zero and the Poisson input restarted from the run's seed. Now only a reset, or a new circuit or input population, restarts it. `scripts/replay.py` restarts the network after each edit in runs exported with schema 3 or earlier, so v0.5 runs still replay exactly. The spiking step also honors its `dt` (multiples of 0.1 ms) instead of ignoring it, with identical numbers at the default 1 ms.
- **Recording limits pause the run.** A run that fills its 30,000 samples, or gets a Step after its protocol ended, pauses with a note and stays valid, instead of entering the error state. The 10,000-event budget counts only manual input changes, and a change past it is refused (409) before it is applied, so Export never fails at the limit. Run, pause, step, speed and export events are logged up to 10,000 per run, then one note. Repeated stimulus, engineered-parameter or speed changes within one control step are saved as one event.
- **Comparisons restore the Workbench** configuration (model, controller, interventions, protocol) when they end, and Cancel saves the unfinished trial marked partial. Every trial's configuration is validated before the first trial starts, the engineered model is refused with FlyVis eyes, and speed changes are accepted during a comparison.
- **Exports run off the simulation thread**: a full-length export held the simulation for 1–6 s and now holds it for 10–40 ms. Exports are written into a hidden `runs/.tmp-*` folder and renamed into place when complete.
- **Commands are checked against what runs.** Reset builds the new circuit (and body) before replacing anything, so a configuration that cannot be built leaves the current run as it was. Interventions are checked against the loaded circuit; live parameter edits and the circuit summary refuse a circuit file rebuilt since it was loaded (409, with Reset offered in the app); the app will not rebuild a circuit in use or load one being built. Invalid interventions or readout weights are 422 both live and at a reset.
- Telemetry gets a new revision only when something changed, is rebuilt at most once a second while not running, and is encoded once per revision for every WebSocket client.
- `MUJOCO_GL` is no longer set to `egl` on machines without a display. Unless you set it, the first FlyGym start tests GLFW (with a display), EGL and OSMesa in child processes and uses the first that renders; with none, physics runs without the 3D view and the message names the fixes.
- `POST /api/reset` and `/api/batch/start` accept configurations up to 1 MB (was 16 KB), the same limit as presets.

#### Neural models

- A live connectome parameter edit reuses the circuit the run loaded instead of reloading it by name.
- With FlyVis eyes, the model's description now describes the per-neuron bridge drive and labels the bridge engineered and unsigned (numbers unchanged).

#### Research toolkit and science

- **Recorded-fly fits leave out stimulation epochs by default**: samples with the optogenetic stimulus on, or on within the preceding 0.5 s, are not used (4.3% of the recording is stimulated). `compare --include-stimulus` (`exclude_stimulus=False`) keeps them as v0.5 did; recordings without such flags fit exactly as before. The fly's fit in the research guide was computed with them included and is labeled so.
- `toolkit.run_trials` returns error rows instead of raising; `trials` and `scripts/evaluate_models.py` exit with an error if any trial failed. `evaluate_models.py` runs identical trials once (360 of its 400 toy trials are distinct) and saves partial runs under their own name.
- The CLI refuses a seed or target position given both in `--set`/`--vary` and through `--seeds`/`--bearings`/`--distances` (it used to overwrite them silently) and keeps `stimulus.intensity`. `--vary` takes one JSON list of objects; dotted settings fill an unset group; an out-of-range setting stops the command in one line. `ablation` refuses readout types and unknown names before scanning (it silently dropped readout types).
- Worker processes, including `ablation_scan`'s, inherit the BLAS and OpenMP thread cap before NumPy loads.
- The builder writes circuits atomically through a temporary file and removes only the same name's other format, refuses names ending in `.flyvis`, and asks for the FlyWire metadata's recorded GCS generation.

#### Interface and API

- The live state is typed (Pydantic models for its batch, connectome, metrics and vision parts) and fields without a value are left out rather than sent as null; the frontend's types are generated from the schemas.
- The app's version comes from `/api/health` instead of a hard-coded label, and the model notes, loop and control-mode labels follow the active model and sensor. Switching to the engineered model with FlyVis eyes also switches to rendered compound eyes, with a note.
- Each command tracks its own pending state instead of one global busy flag, so the rest of the interface stays usable; quick successive edits build on the request still in flight; the intensity slider sends while dragging (at most every 200 ms) and once on release.
- The connectivity library lists newest first; run summaries are cached by modification time.

#### Dependencies

- Pillow and MuJoCo are declared as direct dependencies with FlyGym 2.1.0's own ranges; no pin moved.
- React and React DOM 19.3.1, Prettier 3.9.10, pip-tools 7.6.2.
- Python 3.13 and 3.14 are allowed for the base app; the `vision` extra is marked `python_version < '3.13'`.
- `--vision` is unchanged and still means rendered compound eyes with the engineered green-object detector, not FlyVis; the documentation now says so wherever it appears.

### Fixed

#### Simulation and replay

- A failing command or display update could end the only simulation thread, after which every request waited 25 s for a 503. The worker now answers the failing command, puts the run into the error state if its state cannot be published, and a stopped worker answers 503 at once.
- `scripts/replay.py` ignored the circuit SHA-256 that connectome runs record and failed with a shape error after a rebuild; it now stops and names both hashes (`--allow-circuit-mismatch` tries anyway). A NaN or a missing row or column in `telemetry.csv` passed replay unnoticed; it now fails. Readout cell types whose names contain commas no longer make `telemetry.csv` unreadable to replay. A damaged telemetry row no longer turns the run detail into a server error.
- When the run's own data failed validation during a command (a non-finite pose after a step), the server answered 422 as if the request were wrong; it is now a 500.
- `/api/capabilities` always reported compound-eye vision as available; it now reports whether a renderer works.

#### Neural models and circuits

- A circuit file with a cell-type index past the lookup table, a negative super-class index or a missing field loaded and failed later (sometimes as a 500); the loader now checks every lookup column and edge endpoint and names the field.
- A cell type listed without neurons gave a NaN mean that the live state could not send; it is 0. The committed circuits have no such type.
- FlyVis eyes on an input population that the bridge does not reach left the circuit silently blind; this is refused with a reason now.
- Building `steer` deleted every `steer.*` circuit, including `steer.v2` and the FlyVis bridge `steer.flyvis.json`, and a crash mid-write left a truncated file.
- `--hops`, `--threshold`, `--cap` and `--offline` given before the builder's subcommand were silently replaced by its defaults; the cap report's weakest kept path no longer goes missing when the cap leaves a deeper hop empty.
- The FlyVis eye-orientation docstrings said the left eye is mirrored (the code mirrors the right), and the docs claimed more direction testing than exists (only T4 in the right eye is checked).

#### Toolkit and library

- One failing trial, a dead worker process or the recording limit aborted a whole sweep, and nothing was saved until every trial had finished.
- Toolkit trials of 300 simulated seconds or more failed on the app's recording limit.
- The run and connectivity libraries silently stopped at 100 entries.
- `fetch_recording.py` printed a raw traceback on network errors and restarted a lost download from zero.

#### Browser UI

- Applying a gain blanked the Live circuit view; the circuit summary is now keyed on the circuit file's SHA-256 and structural parameters, and is cleared when a build finishes. A late path-trace answer could replace a newer one.
- Dragging the intensity slider did not work while its request was in flight, and one command disabled every control.
- The interface showed v0.3 and outdated model notes.
- Ctrl+C stopped the launcher with a traceback.

### Removed

- The interactive API page at `/api/docs`, which rendered blank under the app's own Content Security Policy (it would need scripts from a CDN). The schema stays at `/api/openapi.json`, and the live state's schema is at `/api/schema/state`.

### Security

- certifi 2026.10.19 in the runtime, data and vision locks: 2026.7.22 still bundled the emSign ECC Root CA - G3, whose intermediates were compromised (PYSEC-2026-4320).
- Vite 7.3.7 (advisories in its bundled launch-editor, dev server only) and source-map-js 1.2.2 (a build-time denial of service); `npm audit` reports none.
- pip 26.2.2, pip-tools 7.6.2 and setuptools now come from a hashed lock (`backend/requirements-tools.lock`), installed before any other lock: a new environment's ensurepip pip (24.0 or 25.0.1) carries known advisories, and the build tools were installed without hashes.
- Listening on any address other than 127.0.0.1 or localhost (`::1` included) requires `DIGITALFLY_ALLOW_NETWORK_BIND=1`, since the API has no login; extra origins must be exact, and a malformed value stops the launcher.
- Replay verdicts, circuit files and column chunks, run annotations, presets and staged export ZIPs are written to new files created exclusively under random names, so a link planted at a predictable name is never followed.
- Run deletion refuses links and anything not named like a run, and presets are limited to 1 MB and cannot replace a shipped preset.
- `.npmrc`, editor and assistant files are ignored in every folder (a `frontend/.npmrc` holding an npm token could be committed), as are raw files copied into `data/recordings/`.
- The eight Pillow 12.3.0 advisories that FlyGym's `pillow<13` blocks are documented as unreachable (DigitalFly decodes only its own JPEG frames) and ignored by ID in the audit.

## [0.5.0] - 2026-10-13

Version-bump commit `66c6d59`.

### Added

- **FlyVis eyes (optional).** A new sensor model, `flyvis`, runs the rendered compound-eye images through FlyVis 1.2.0 (Lappalainen et al. 2024), a connectome-constrained model of the optic lobe, and lets its cell types drive each circuit's visual projection neurons through FlyWire v783 wiring, with rate or spiking dynamics. It renders the eyes every 50 ms, steps FlyVis every 10 ms and adapts to the starting scene for 0.5 s. It needs the FlyGym body, the connectome model and a circuit with a bridge, and runs at about 0.11–0.15× real time. Install it with `backend/requirements-vision.lock` (CPU-only PyTorch, hashed for Linux and macOS) and `scripts/fetch_flyvis.py`, which downloads the pretrained networks (3.4 MB) and keeps them only if the SHA-256 matches; checkpoints are loaded weights-only. Without FlyVis the app works and the option is unavailable, with the reason shown.
- **FlyVis bridges.** `build_circuit.py flyvis-bridge --circuit NAME` writes `<circuit>.flyvis.json`: FlyWire v783 synapse counts from FlyVis-modelled optic-lobe types onto each visual projection neuron, by eye, tied to the circuit's SHA-256. Bridges for both committed circuits are included (CC BY-NC 4.0).
- **A recorded fly to compare with.** `scripts/fetch_recording.py` downloads one paired left/right DNa02 recording from Rayshubskiy et al. 2025 (Harvard Dataverse, CC0, 71 MB) into `.cache/recordings/` and keeps it only if its size, MD5 and SHA-256 match. `data/recordings/` holds the download manifest and license.
- `compare.rayshubskiy_recording` converts those recordings as the authors' MIT-licensed analysis code does (spike detection, firing rates, yaw calibration). The sign of yaw is undocumented in the files, so it is an explicit setting (`toolkit.py compare --positive-yaw`), defaulting to the direction inferred from the data and the paper.
- `compare.fit_filter`, a cross-validated linear filter that measures how much held-out turning a readout predicts, and `toolkit.jumping_target_run`, which records runs whose target jumps from side to side. `toolkit.py compare` reads the `.mat` files directly.

### Changed

- Parallel toolkit workers limit OpenMP, MKL and OpenBLAS threads to their share of the cores, so FlyVis runs no longer oversubscribe the CPU. Results do not change.

## [0.4.0] - 2026-10-13

Version-bump commit `913acfa`.

### Added

- **Any circuit.** The connectome model loads circuits by name from `data/circuits/` and the ignored `data/circuits/local/` (format 1 or 2, JSON or a NumPy archive). Its steering readout, sensor input and an optional walking-speed population are set by cell type.
- **Spiking dynamics.** The leaky integrate-and-fire model and constants of Shiu et al. 2024, in Brian2's update order, with 0.1 ms substeps, a 1.8 ms synaptic delay, a 2.2 ms refractory period and Poisson sensor input. The run seed makes spiking runs repeatable, and they replay exactly.
- **General circuit builder.** `build_circuit.py prepare` converts the cached FlyWire v783 downloads once into a prepared archive and a cell-type catalog; `build_circuit.py build` selects a circuit around any cell types or root IDs with NumPy only, or every connected neuron with `--whole-brain` (134,180 neurons at 5 synapses).
- **Builds from the app.** A **Build a circuit** tab with catalog autocomplete and a build log, backed by `GET`/`POST /api/connectome/build`, which runs one validated builder subprocess at a time. Built-in circuit names are refused.
- **A steering circuit**, `fafb783-steering.json`: DNa01, DNa02 and DNp09 and their presynaptic partners up to two hops back (4,000 neurons, 120,728 connections, 1,650 cell types), with an equal-weight readout over the three types.
- **Research toolkit.** `digitalfly.toolkit` and `scripts/toolkit.py` run closed-loop trials and parameter sweeps (serially or in spawned processes, with identical results), open-loop bias curves with a left-right mirror test, ablation scans over every cell type and path tracing, and save CSV and JSON under the ignored `runs/toolkit/`.
- **Fits against recordings.** `digitalfly.compare` fits rotational velocity to the right − left firing rate of a readout pair, choosing the lag with the best r², for recordings in a documented CSV or NumPy format and for exported runs; `toolkit.py compare` runs it.
- Endpoints that list circuits (`/api/connectome/circuits`), trace the strongest cell-type paths (`/api/connectome/paths`) and serve the cell-type catalog (`/api/connectome/catalog`).
- Workbench circuit and dynamics selectors; a live circuit view for any circuit that draws every readout pair, traces paths and edits populations.

### Changed

- The model is renamed `connectome`. The v0.3 name `connectome_dna02` is still accepted, and runs recorded with v0.3 still load and replay with error 0.
- The live connectome state names the circuit, its dynamics, the rate units and the readout types. Circuit, dynamics and populations are fixed for a run: changing them needs a reset.
- The spiking update is two to three times faster (masked arithmetic, the same values).
- `scripts/evaluate_models.py` runs on the toolkit, covers both circuits and spiking dynamics, and accepts `--workers`.
- Local builds record the download dates when the source hashes match.

## [0.3.0] - 2026-10-13

Version-bump commit `d2dc76f`.

### Added

- **A FlyWire v783 circuit.** `scripts/build_circuit.py` extracts both DNa02 neurons and their presynaptic partners with at least 5 synapses, up to two hops back, capped at 3,000 neurons (78,615 connections, 1,257 cell types), from pinned, hash-checked sources. An offline rebuild reproduces `data/circuits/fafb783-dna02.json` byte for byte. pyarrow is a build-only extra with its own hashed lock.
- **The connectome model** (`connectome_dna02`) next to the unchanged engineered default: leaky rate units on the circuit, signs assumed from predicted transmitters, each sensor driving the visual projection neurons on its side, and turning from the right − left DNa02 difference. Only global parameters are exposed.
- DNa02 and cell-type silencing; model, DNa02 and cell-type comparison conditions; five recorded readouts; exports (schema 3) with the circuit hash and parameters; replay of connectome runs with error 0.
- A connectome interface: a neural-model selector, a live circuit view by cell type with the strongest connections and per-side DNa02 inputs, DNa02 traces, and a DNa02 tint on the female anatomy labeled as model output.
- A one-click first experiment, a note whenever the real-time factor is below 1×, and left/right told apart by line style as well as color.
- `scripts/evaluate_models.py`, a matched-seed evaluation of both models; `scripts/benchmark.py --model`.
- A GitHub Actions workflow on Ubuntu: the non-physics backend tests and the frontend checks, on Node 22.12.0.

### Changed

- FlyGym stepping is 2.4× faster with bitwise-identical results: the body adapter precomputes the upstream controller's lookups and keeps its arithmetic and order. Runs recorded with v0.2 replay with zero error.
- Node 22.12 or newer is enough (Vite 7 needs no more). When no Python 3.12 is found and uv is installed, setup uses a uv-managed Python 3.12.
- On Linux without a display, MuJoCo defaults to EGL.
- SciPy is a declared dependency, with unchanged pins and hashes. The version is read from one place in the backend.
- `App.tsx` is split into focused components, with no behavior change.

## [0.2.0] - 2026-10-12

Version-bump commit `8f60a4d`, the first commit in this repository.

### Added

- A FlyGym / MuJoCo fly body that walks toward a target, steered by an inspectable six-unit engineered circuit with editable parameters and group silencing.
- Geometric sensing or rendered compound-eye input (721 ommatidia per eye) through an engineered green-contrast encoder.
- Timed stimulus protocols, matched-seed condition comparisons, joint, contact and motion measurements, a run library, CSV/JSON/ZIP export and exact replay.
- A male/female anatomy explorer with twelve published neuron skeletons and brain surfaces, and a validated import for small connectivity graphs.
- Graceful Quit and Save current run & quit; a local-only server bound to 127.0.0.1.
- Apache-2.0 `LICENSE` and `NOTICE`, and the third-party data licenses in `data/atlas/LICENSE.md`.

[Unreleased]: https://github.com/Jeevash23/frankenfly/compare/v0.12.0...HEAD
[0.12.0]: https://github.com/Jeevash23/frankenfly/compare/v0.8.0...v0.12.0
[0.11.0]: https://github.com/Jeevash23/frankenfly/compare/v0.8.0...v0.12.0
[0.8.0]: https://github.com/Jeevash23/frankenfly/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/Jeevash23/frankenfly/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/Jeevash23/frankenfly/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/Jeevash23/frankenfly/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/Jeevash23/frankenfly/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/Jeevash23/frankenfly/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Jeevash23/frankenfly/releases/tag/v0.2.0
