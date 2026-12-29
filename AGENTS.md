# For agents

How an AI agent works with Connectarium, either driving it to run experiments or changing its code. Everything here works with no person at the screen.

Connectarium is a hub for brain models built from measured wiring in several animals (the adult fly, the larva, the worm and a region-level human cortex). DigitalFly is the fly inside it, the only animal here with a body. The Python package, the circuit format, the settings variables and the plugin group are still named `digitalfly` ([names you will still see](README.md#names-you-will-still-see)).

## Ground rules

- Read `STATUS.md` first for what works and how it was checked. The plan is in `docs/ROADMAP.md`. The rules for changes are in `CONTRIBUTING.md` and they are binding.
- Numbers you report must come from saved outputs under `runs/`, or from the JSON a command prints or saves. Never from memory.
- Results describe these simulations, not the animal. Keep the labels (data-derived, assumed, engineered, published model) with every result you pass on.
- **Replay safety.** Committed circuits, default parameters and saved runs must keep giving the same numbers. Put new behavior behind a new option or a new file format whose default changes nothing. Never edit a file in `data/circuits/` by hand.
- **Data.** Never commit raw downloads or locally built circuits. `.cache/` and `data/circuits/local/` are ignored for that reason. New data needs its source, size, SHA-256 and license recorded as `CONTRIBUTING.md` says.
- **Dependencies.** No new runtime dependency without the owner's word. The app runs on NumPy and SciPy.
- Do not start the app on a port a person is using. The default is 8000. Pick a spare one with `--port`.

## Driving it from the command line

Every command prints a Markdown report and saves JSON (plus CSV for tables) under `runs/toolkit/`, with its provenance. `COMMAND --help` lists the options.

| Task | Command |
| --- | --- |
| List the circuits (brains) on this computer | `backend/.venv/bin/python scripts/toolkit.py circuits` |
| Drive or silence cell types and measure others, any animal, no body | `scripts/toolkit.py open-loop --set circuit=NAME --drive "TYPE=0.5" --silence TYPE --measure TYPE` |
| Watch activity over time, switching parts on and off at chosen times | `scripts/toolkit.py open-loop-trace --set circuit=NAME --drive "TYPE=0.5" --at "200:silence TYPE" --at "350:release TYPE" --measure TYPE` |
| Ask whether a result holds at other global gains | `scripts/toolkit.py open-loop-gains --set circuit=NAME --drive "TYPE=0.5" --silence TYPE --measure TYPE` |
| Rank every cell type by its effect on a target | `scripts/toolkit.py open-loop-scan --set circuit=NAME --drive "TYPE=0.5" --target TYPE --workers 2` |
| How much of a circuit has a sign, by super class | `scripts/toolkit.py sign-coverage NAME` |
| Ask whether a result depends on the wiring | `scripts/toolkit.py nulls --set circuit=NAME --draws 100 --workers 2` |
| Make an edited copy of a brain (a what-if), or see what an edit would change | `scripts/toolkit.py edit NAME --cut "PRE>POST" --sign TYPE=inhibitory --name NEW [--dry-run]`, `edit --list`, `edit --delete edit-NEW` |
| Fit free settings (gains, unknown signs, output multipliers) to targets, with held-out and shuffled-wiring checks | `scripts/toolkit.py fit --set circuit=NAME --free global_gain --free "sign:TYPE" --targets FILE.json --wiring degree --draws 19 [--save NAME]` |
| Run a fitted brain as fitted | `scripts/toolkit.py open-loop --set circuit=edit-fit-NAME --fitted --drive "TYPE=0.5"` |
| Partners, routes and influence in a wiring diagram | `scripts/toolkit.py partners`, `route`, `influence` |
| Closed-loop trials of the fly on its body | `scripts/toolkit.py trials --set neural_model=connectome` |
| Score a fly model against published experiments | `scripts/toolkit.py scorecard --all` |
| Import another animal's wiring table | `scripts/import_connectome.py build RECIPE` or `table --name ... --neurons ... --edges ...` |
| Installed plugins and their commands | `scripts/toolkit.py plugins --json` |

Prefix each with `backend/.venv/bin/python`. Guides are `docs/CONNECTOMES.md` (other animals, open-loop experiments), `docs/NULLS.md` (shuffled wiring), `docs/EDITS.md` (edited brains), `docs/FITTING.md` (fitting a brain), `docs/RESEARCH.md` (the fly analyses) and `docs/USAGE.md`.

A circuit imported without a body runs in `open-loop`, `open-loop-scan`, `nulls` with the open-loop score (`--open-measure`, no code needed) or a score function of your own, and the explorer. It is refused, by name, wherever a turn command or the fly body is needed.

## Driving the running app: the MCP server

`scripts/mcp.py` is an MCP server over the app's local API. It needs the app running (`./scripts/start.sh`) and the MCP extra (`./scripts/setup.sh --with mcp`). `backend/.venv/bin/python scripts/mcp.py --list-tools` lists its tools with what each may change.

- Read-only tools carry the read-only hint. No tool deletes or overwrites saved runs, presets or measured circuits. `save_edit` writes an edited brain and `delete_edit` deletes one, by name only, and neither ever touches anything else.
- `start_fit` fits a brain with its targets given inline, `save_fit` saves a fit report as a fitted brain (`edit-fit-NAME`) and `list_fits` lists them. A fitted setting is fitted, never measured. Report it with its verdict (pinned, not pinned, not seen), the held-out error and the wiring test's verdict.
- An edited brain is a what-if. Report results on it with its `edited` label and its parent, never as measured wiring.
- `run_toolkit` runs the toolkit commands above in a separate process. A trace takes its switches with `--at`, and its `--events` file option is refused. The server chooses where results go (`runs/toolkit/mcp/`), caps workers at 4, and runs one command at a time.
- `import_recipe` imports a committed connectome recipe by name. It takes no file paths.
- Agents do not need a live session (the **Live brain** page and `/api/live`, made for a person at the screen). Run `open-loop-trace` with its switches as `--at` instead, which gives the same numbers, and the MCP server has no live tools.
- A `nulls` score file is code, so `--score` and `--save` are refused through the server. Run those from the command line. The open-loop score (`--open-measure` and the other `--open-` options) is not code and is allowed.
- `list_reports` and `get_report` read saved toolkit reports, including those of experiments started in the app. `list_recipes` and `list_cell_types` list the committed recipes and a circuit's cell types.
- The running app also starts these experiments itself, as background jobs (`POST /api/experiments/...`, [docs/USAGE.md](docs/USAGE.md#experiments-and-reports-through-the-api)).
- Every call is appended to `audit/mcp.jsonl` before and after it runs.

The setup lines for Claude Code and other clients are on the app's **Agents & MCP** page and in `docs/USAGE.md`.

## Changing the code

- Work on a branch. Keep commits small, with messages in the style of `git log`.
- Tests. `./scripts/check.sh --fast` runs the backend suite without the FlyGym physics. `./scripts/check.sh` runs everything, including the frontend format check, unit tests and build. Run the browser tests (`npm --prefix frontend run e2e`) when you change the interface or an endpoint it uses.
- The physics tests need an OpenGL context. On a machine with a person at it, use `MUJOCO_GL=egl` so that no window opens.
- When you change `backend/src/digitalfly/api/models.py` or an endpoint's model, run `backend/.venv/bin/python scripts/gen_types.py` and commit the result.
- A new analysis is a function in a module under `backend/src/digitalfly/`, a command in `scripts/toolkit.py`, tests in `backend/tests/`, a section in the docs, and entries in `CHANGELOG.md` (under `Unreleased`) and `STATUS.md`.
- A test that needs optional data (FlyVis networks, the prepared FlyWire archive, a recording, a downloaded connectome) skips with a reason when the data is absent. Tests never need the network.
- A test that has to assert an exact list of installed plugins is wrong. Other plugins may be installed.
- Before calling something done, try to break it. Check the old circuits still give the same numbers as on `main`, feed the new code malformed input, and run it on a circuit that differs from the ones it was written on (one with self-connections, one without a body, one with no signs).

## Where things are

| Path | What |
| --- | --- |
| `backend/src/digitalfly/neural/connectome.py` | Circuit files (formats 1 to 4) and the rate and spiking models |
| `backend/src/digitalfly/toolkit.py` | Trials, sweeps and the open-loop analyses |
| `backend/src/digitalfly/nulls.py` | Shuffled-wiring families, preservation reports and the harness |
| `backend/src/digitalfly/edits.py` | Edited brains: operations, the edited circuit file and its report |
| `backend/src/digitalfly/fit.py` | Fitting a brain's free settings to targets, the honesty report and fitted brains |
| `backend/src/digitalfly/data/importer.py` | The generic connectome importer |
| `backend/src/digitalfly/explore.py`, `scorecard.py` | The connectivity explorer and the validation scorecard |
| `backend/src/digitalfly/mcp.py`, `plugins.py` | The MCP server and the plugin API |
| `frontend/src/` | The app's interface (React and TypeScript) |
| `data/circuits/`, `data/connectomes/` | Committed circuits, and recipes and download records for other animals |

## Research notebooks and paired interventions

Use `plan_experiment`, `validate_experiment`, `suggest_controls` and `start_trace` to plan and budget traces. Use `get_trace_window`, `compare_reports`, `check_robustness` and `compare_evidence` to inspect results. Notebook tools append revisions. See [the study guide](docs/STUDIES.md#agents-and-api) before exporting private notes or recording metadata.
