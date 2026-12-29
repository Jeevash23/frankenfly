<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/banner-dark.jpg">
  <img src=".github/banner-light.jpg" alt="Connectarium, a local workbench for brain models built from measured wiring" width="100%">
</picture>

<h1 align="center">Connectarium</h1>

<p align="center">Connectarium is a local workbench for brain models built from measured wiring in several animals, from the adult fruit fly and its larva to the worm <i>C. elegans</i> and a region-level human cortex.<br>
Any of these brains can run in open-loop experiments, be tested against shuffled versions of its own wiring, and be edited or fitted.<br>
DigitalFly is the fly inside it, the only animal here with a body, and most of this page is about it.</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/front-dark.jpg">
  <img src="docs/images/front.jpg" alt="The front page of Connectarium, with the words Brains you can poke, a painted fly and a meadow" width="100%">
</picture>

<p align="center"><b>DigitalFly, a virtual fruit fly you can poke.</b><br>
A physics-simulated fly walks toward what it sees, steered by a brain you can inspect, silence and tune:<br>six hand-built units, or circuits wired from the FlyWire connectome, with rate or spiking neurons.<br>
Build your own circuit around any cell type, manipulate any cell type on either side, run batch experiments,<br>test which modelling assumptions a result depends on, and compare with recorded flies.<br>
Everything runs on your own computer, in your browser.</p>

<p align="center"><img src="docs/images/demo.gif" width="560" alt="The simulated fly walks to a green target, turns to follow it when the target jumps, and stops short once its descending neurons are silenced"></p>

> **Why is the repo called frankenfly?** Because this fly is stitched together from parts: a female fly's physics body ([NeuroMechFly](https://neuromechfly.org/)), brain scans of two *different* flies (one female, one male), and a choice of brains. The default is six hand-built "rate units". The others are patches of the female fly's connectome ([FlyWire](https://flywire.ai/) v783): 3,000 neurons around the DNa02 steering neurons, a 4,000-neuron circuit around three descending neuron types (DNa01, DNa02 and DNp09), side-balanced versions of both, or any circuit you build, up to the whole brain. The body and physics are real. In the connectome brains, who connects to whom, and how strongly, is real data, but each connection's sign is assumed from its predicted transmitter, and the wiring to the eyes and legs is engineered. They are not an uploaded fly brain and not biologically validated. The DNa02 circuit circles the target instead of reaching it (its side-balanced version circles closer, and reaches a few targets on the way); the three-type circuit reaches it, because one of its readouts, DNp09, turns toward it.

## What you can do

- **Keep a research notebook.** Save a question, predictions, controls, linked reports, walking runs and conclusions as a versioned study. Measure a response during a switch, compare across brains and check it against an independent recording. [Follow a worked example](docs/STUDIES.md) with the two shipped DNa02 circuits.
- **Test a mechanism.** Cut a directed connection class, patch activity from a donor simulation, add assumed electrical coupling or perturb uncertain signs and strengths. Each intervention runs beside a matched baseline. The walking model also has an optional opposing motor pathway.
- **Work with an agent.** Plan and check a trace, cap its estimated work, query time windows and compare evidence before saving a notebook revision. [Agents and API](docs/STUDIES.md#agents-and-api)

- **Run the closed loop.** Move the green target and watch the fly turn and walk toward it. Neural activity, leg contacts and walking rhythm update live, and you can look through the fly's own compound eyes (721 facets per eye).
- **Swap the brain.** Drive the body with the engineered six-unit controller or a connectome circuit, with rate units or the spiking neurons of Shiu et al. 2024, and inspect it cell type by cell type while it runs, including the strongest pathways into its steering neurons.
- **Build your own circuit.** Pick any FlyWire cell types or neurons as seeds, choose hops, synapse threshold and size (or the whole brain), optionally keep each cell type's left and right neurons in balance, and run the result: in the app or from the command line.
- **Explore the whole brain's wiring.** For any FlyWire v783 cell type or neuron, list its upstream and downstream partners, find the strongest or shortest paths to another, and score its steady-state influence across all 144,837 neurons (a BANC-style linear approximation), in seconds on a laptop. Every result row silences or activates its cell type in the running circuit, or starts a circuit build around it, in one click, and any selection, path or circuit opens in Neuroglancer, streaming the neurons from FlyWire's public data.
- **Intervene.** Silence the left or right sensor or a group of units, or silence, scale or activate any cell type of the circuit on the left, the right or both sides, live or on a schedule, and see how behavior changes. Every manipulation is labeled engineered: activation approximates optogenetic activation and is not calibrated.
- **Shape the motor path.** Weight and pool the readout neurons, and add a delay and a low-pass between the descending neurons and the legs, with a warning when the motor command saturates.
- **Run experiments.** Start from a one-click first experiment or a saved preset, script timed stimulus changes, compare conditions (including the two brains and labeled conditions of your own) across matched random seeds, and read each comparison's means, intervals and paired differences. Keep every trial in a run library you can filter, tag and annotate; export runs as CSV, JSON and ZIP (share-safe if you publish them), and replay them exactly, or have the app verify the replay in the background.
- **Test your assumptions.** Rerun an analysis over sign rules, synapse thresholds, readout pooling and weights, dynamics, seeds and side-balanced circuits, and see which conclusions survive every variant.
- **Ask whether the wiring matters.** Score a circuit against hundreds of rewired versions of itself from sixteen null families, each with a report of exactly what it kept ([shuffled-wiring comparisons](docs/NULLS.md)).
- **Fit a brain.** Choose the settings a brain's data leaves free (gains, the signs of cell types whose transmitter is unknown, output multipliers) so that the model meets targets you give, each with its source. The report says how far the fit got, how well it holds on targets it did not see, which settings the targets pin down and which they do not see at all, and whether the measured wiring fits better than shuffled wiring fitted the same way. A fit saves as a fitted brain, labelled fitted and not measured ([fitting](docs/FITTING.md)).
- **Edit a brain.** Make a changed copy of any brain (cut or scale the connections between cell types, remove a cell type or one side of it, change a sign, or add connections the data does not have), see what it changes before saving, then run the same experiment on the brain and on its edit side by side. The copy is always marked as edited, a what-if and never measured wiring ([edited brains](docs/EDITS.md)).
- **See through FlyVis eyes (optional).** Run the rendered eye images through FlyVis, a connectome-constrained model of the fly's optic lobe, and let its cell types drive the circuit's visual neurons through FlyWire wiring.
- **Compare with a real fly.** Import a published recording of both DNa02 neurons in a walking fly and fit how its turning follows them, side by side with the model, leaving out the epochs when the fly was stimulated.
- **Score a model against published experiments.** A validation scorecard activates or silences the cell types that published experiments did (DNa02, DNp09, MDN and others), measures the fly's behavior and gives pass, partial or fail by rules fixed in advance, with each source cited; tests the model or the body cannot express yet are listed as not testable or blocked.
- **Analyze at scale.** A research toolkit (Python and command line) runs batches of trials and parameter sweeps in parallel, survives failed trials and resumes interrupted ones, reports intervals, measures a circuit's left/right bias, manipulates every cell type in turn to find what drives it, traces pathways, and fits turning against readout activity in runs or recorded flies. A small Python client drives the running app from scripts and notebooks ([examples](examples/README.md)).
- **Open a brain by its parts.** The Parts page shows any brain by its own hierarchy, from the 68 regions of the human cortex to the whole fly brain, with one part close up and the connections between parts as a matrix. Mark parts, save them as named sets, and use a set wherever an experiment asks for cell types ([a brain in parts](docs/USAGE.md#a-brain-in-parts)).
- **Bring other animals' brains.** Import any wiring table (neurons and synapse counts, from CSV, TSV or Parquet) as a circuit with a small recipe file. The file carries its own species, licence and sign rule, so a mammal-style rule where glutamate excites works too. Brains without a body run in open-loop experiments (drive and manipulate cell types, measure others) and in the explorer. Two come with recipes. The *Drosophila* larva of Winding et al. 2023 comes unsigned and with signs from a cited table of published transmitters for the cell types that have them. *C. elegans* comes from Witvliet et al. 2021, as a recipe alone, with transmitters from Wang et al. 2024. Region-level connectomes with real-valued weights, such as fibre densities between brain regions, import as circuit format 4 and run with rate dynamics scaled by their spectral radius. A 68-region human consensus connectome (Shafiei et al. 2020) comes with a recipe ([connectomes guide](docs/CONNECTOMES.md)).
- **Explore real anatomy.** Rotate male and female fly brains with twelve published neuron reconstructions, or import your own small wiring diagram to inspect.
- **Find everything in one place.** An Overview of the live run, recent runs, the latest scorecards and background jobs; a sidebar that groups every page; a Ctrl+K command palette for pages, actions and cell types; light and dark themes ([navigation](docs/USAGE.md#pages-navigation-and-themes)).

**The brains on one computer**, after the whole fly brain was built and the larva, the worm and the human cortex were imported from their recipes. A fresh copy starts with the fly's four circuits.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/plates-dark.jpg">
  <img src="docs/images/plates.jpg" alt="Four plates on the front page, each an ink drawing with its counts: the adult fly, the larva, the worm and the human cortex" width="100%">
</picture>

**The Workbench**, where DigitalFly walks.

<img src="docs/images/workbench.jpg" alt="The Workbench, with the arena and the fly's path to its target, the stimulus controls, interventions and activity traces">

**The default brain:** six engineered units, live, with every weight visible and editable. The connectome brain has its own live view, by cell type, on the same **Connectome → Live circuit** page.

<img src="docs/images/circuit.jpg" alt="The live six-unit circuit: sensory, steering and descending units with their weights and current activity">

**Real anatomy** from published connectomes. With the connectome brain running, the female DNa02 skeletons glow with its computed activity, labeled as model output.

<img src="docs/images/atlas.jpg" alt="The anatomy atlas, a female fly brain surface with six descending neurons from FlyWire, DNa02 in red">

## Quick start

You need **Python 3.12** (3.13 and 3.14 also run the app, without FlyVis), **Node.js 22.12 or newer** (up to 26) with npm, and OpenGL for the 3D views. v0.12 was checked on x86-64 Linux, with the physics tests, and its Docker image was built and started in CI. The optional FlyVis install was last validated at v0.5. Apple-silicon macOS was last validated at v0.2; later versions have not been run there. See [STATUS](STATUS.md#validation-summary).

```sh
git clone https://github.com/Jeevash23/frankenfly.git
cd frankenfly
./scripts/setup.sh
./scripts/start.sh --open
```

Setup builds a local Python environment and installs pinned, hash-checked dependencies, which takes a few minutes the first time; `python3 scripts/doctor.py` checks the result and names a fix for anything missing. The app opens paused at http://127.0.0.1:8000. Add `--vision` to start with rendered compound-eye input, read by an engineered green-object detector; FlyVis eyes are a separate, optional sensor you pick in the app (see [FlyVis eyes](docs/USAGE.md#flyvis-eyes)). To stop it, click **Quit** in the app or press Ctrl+C in the terminal.

**No Python 3.12?** If [uv](https://docs.astral.sh/uv/) is installed, setup uses a uv-managed Python 3.12, installing one first if needed (about 30 MB). Otherwise install Python 3.12 from [python.org](https://www.python.org/downloads/) or with Homebrew (`brew install python@3.12`), or use a Python 3.13 or 3.14 you already have, and point setup at it:

```sh
PYTHON_BIN=/path/to/python3.12 ./scripts/setup.sh
```

Python 3.12 is the recorded stack: on 3.13 and 3.14 the app, the toolkit and the tests work, but FlyVis does not install, and runs recorded on 3.12 are not guaranteed to replay exactly.

**Or with Docker**, which needs neither Python nor Node.js on your computer and renders without a display:

```sh
docker compose up --build     # then open http://localhost:8000
```

[INSTALL](docs/INSTALL.md) covers every route: native installs and setup options (`--backend-only`, `--with builder,flyvis,recording`, `--check`), updating after `git pull`, Docker, the dev container, headless servers and Windows through WSL2 (untested).

## How it works

```text
target ─► sensors: target bearing, or rendered compound-eye pixels
       ─► neural model, either
            six leaky rate units: sensory ─► steering ─► descending, or
            a FlyWire circuit (rate or spiking): visual projection neurons ─► … ─► readout neurons left/right
       ─► left/right descending command
       ─► FlyGym walking controller: joint and adhesion targets
       ─► MuJoCo physics ─► new body pose ─► back to the sensors
```

All simulation runs in Python; the browser only displays it. Physics advances every 0.1 ms, the neurons every 1 ms, and the descending command every 10 ms. A run is deterministic for its seed, so saved experiments replay exactly on the same software stack.

## Documentation

- [Installation](docs/INSTALL.md): native installs, setup options, updating, Docker, the dev container and headless servers
- [Usage guide](docs/USAGE.md): controls, presets, saved runs, replay, scripting the app and troubleshooting
- [Research guide](docs/RESEARCH.md): a first experiment, signal definitions, data sources, analyses and limits
- [Connectomes](docs/CONNECTOMES.md): importing other animals' wiring tables, circuit formats 3 and 4, region-level connectomes, open-loop experiments, the larva, the worm and the human cortex
- [Shuffled-wiring comparisons](docs/NULLS.md): null families, preservation reports, re-tuning and score functions
- [Fitting a brain](docs/FITTING.md): what is and is not fitted, the loss, the honesty report, fitted brains, a worked example and what a fit cannot tell you
- [Edited brains](docs/EDITS.md): the operations, the edited circuit file, its labels and what an edited brain can tell you
- [Architecture](docs/ARCHITECTURE.md): the closed loop, equations, timing and safety boundaries
- [Dependencies](docs/DEPENDENCIES.md): pinned versions, CI and how to reproduce validation
- [Status](STATUS.md): what's implemented and how it was validated
- [Study results](docs/STUDY-RESULTS.md): what the studies with recorded flies found, most of it negative
- [For agents](AGENTS.md): how an AI agent drives Connectarium or changes its code
- [Changelog](CHANGELOG.md): what changed in each version
- [Examples](examples/README.md): scripts that drive the app and run batches from Python
- [Contributing](CONTRIBUTING.md), [security](SECURITY.md) and [how to cite](CITATION.cff)

## Development

```sh
./scripts/dev.sh                   # hot-reloading UI at http://127.0.0.1:5173
./scripts/check.sh                 # every backend test (including real physics), frontend format check, unit tests and build
./scripts/check.sh --fast          # the same without the FlyGym physics tests
npm --prefix frontend run format   # format the frontend with Prettier
npm --prefix frontend run e2e      # browser end-to-end tests of the built app (toy engine, headless Chromium)
```

The physics tests need an OpenGL context; on Linux without a display or a working EGL, `check.sh` runs them under `xvfb-run` when it is installed ([details](CONTRIBUTING.md#running-the-tests)). The end-to-end tests need Playwright's Chromium once (`cd frontend && npx playwright install chromium`) and a current build (`npm --prefix frontend run build`). After changing the API's models, regenerate the frontend's types with `backend/.venv/bin/python scripts/gen_types.py`. For every pull request, GitHub Actions runs the backend tests on Python 3.12, 3.13 and 3.14, the FlyGym physics tests under Xvfb, the frontend checks on Node 22 and 24, the end-to-end tests, a check that the generated types are current, and pip-audit and npm audit; a change to the Dockerfile, the locks or the setup scripts also builds and smoke-tests the Docker image ([CI](docs/DEPENDENCIES.md#continuous-integration)). To rebuild the connectome circuits or build your own from FlyWire data (about 61 MB of downloads plus a 50 MB build-only dependency, once), see the [research guide](docs/RESEARCH.md#building-your-own-circuits). The research toolkit is `scripts/toolkit.py` ([examples](docs/RESEARCH.md#the-research-toolkit)).

The backend is FastAPI with FlyGym and MuJoCo (`backend/`); the interface is React with Vite (`frontend/`). Restart `dev.sh` after Python changes. To regenerate the demo animation above, run `backend/.venv/bin/python scripts/make_demo_gif.py`.

## What it is not

DigitalFly does not simulate flight, learning, courtship or a male body. By default it does not simulate the nerve cord either. Optional presets add a simplified cord model that has not been validated. The [turning benchmark](docs/RESEARCH.md#testing-a-delay-on-separate-flies) calibrates timing on one fly and tests the readout on three more. The [steering study](docs/STEERING.md) adds same-side recordings from four further flies, a spike audit and experimental presets. In 22 comparisons with recorded flies the measured nerve cord wiring did no better than shuffled wiring ([audit](docs/FORECAST-AUDIT.md), [data warnings](docs/DATA-WARNINGS.md)). Whole-animal behaviour remains unvalidated. The six-unit controller has hand-chosen weights. The connectome model uses real wiring, but assumed signs and an engineered connection to the eyes and legs; the DNa02 circuit, and both original circuits with spiking neurons, steer with a strong left-turn bias. Part of that bias comes from how the neuron cap sampled the two sides: the side-balanced circuits reduce it (the DNa02 circuit's turn with equal input on both sides falls from −0.179 to −0.082) but do not remove it, the balanced DNa02 circuit still circles most targets, and the balanced steering circuit leans right instead. Balancing is another sampling assumption, not a correction, and several conclusions change with the dynamics or the synapse threshold ([which ones](docs/RESEARCH.md#how-sensitive-is-a-result-to-the-modelling-assumptions)). The whole brain can be built but runs far slower than real time. The motor path's delay and low-pass, the cell-type manipulations and the compound-eye encoder (a green-object detector) are engineered, not fitted or calibrated. Results show what these models compute, not established fly biology. The [research guide](docs/RESEARCH.md#what-remains-before-biological-simulation-claims) describes what a biologically validated version would need.

## Names you will still see

Connectarium began as DigitalFly, and the parts that programs read keep that name. The Python package is `digitalfly`, circuit files say `"format": "digitalfly-circuit"`, settings variables start with `DIGITALFLY_`, and plugins register under the entry-point group `digitalfly.plugins`. The same goes for the MCP server's own name, the `digitalfly:` terms in provenance records, the keys the browser saves settings under and the repository, which is still called frankenfly. They keep the old name so that saved runs, circuits, plugins and scripts made before the rename go on working unchanged.

## License and credits

Code and documentation are licensed under [Apache-2.0](LICENSE); see [NOTICE](NOTICE). The scientific data in `data/atlas/` and `data/circuits/`, like the recordings listed in `data/recordings/` and the connectomes listed in `data/connectomes/`, `data/banc/`, `data/malecns/` and `data/fanc/`, is **not** covered by that license and keeps its original licenses, including CC BY-NC 4.0 (non-commercial) for all FlyWire-derived data: the connectome circuits, their FlyVis bridges and the female neuron skeletons. See [data/atlas/LICENSE.md](data/atlas/LICENSE.md), [data/circuits/LICENSE.md](data/circuits/LICENSE.md), [data/recordings/LICENSE.md](data/recordings/LICENSE.md) and [data/connectomes/LICENSE.md](data/connectomes/LICENSE.md). The larval, worm and human cortical connectomes are CC BY 4.0.

Built on [FlyGym / NeuroMechFly](https://github.com/NeLy-EPFL/flygym) (Apache-2.0) and [MuJoCo](https://github.com/google-deepmind/mujoco). Anatomy comes from [FlyWire](https://flywire.ai/), [MaleCNS](https://male-cns.janelia.org/) and [navis-flybrains](https://github.com/navis-org/navis-flybrains). The connectome circuit comes from FlyWire v783 through the [Bates/Lee lab compilation](https://github.com/sjcabs/fly_connectome_data_tutorial) and the data of [Shiu et al. 2024](https://github.com/philshiu/Drosophila_brain_model). The optional FlyVis eyes use [FlyVis](https://github.com/TuragaLab/flyvis) (Lappalainen et al. 2024, MIT), and the recorded fly comes from [Rayshubskiy et al. 2025](https://doi.org/10.7554/eLife.102230) (CC0). Details are in [docs/ATTRIBUTION.md](docs/ATTRIBUTION.md).
