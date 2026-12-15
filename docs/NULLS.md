# Shuffled-wiring comparisons

Does a model do what it does because of its wiring? `scripts/toolkit.py nulls` answers that for a connectome circuit. It scores the measured circuit and many null versions of it, each rewired in a stated way, and reports where the measured value falls among the nulls. Every draw comes with a preservation report that checks what its family claims to keep against the measured wiring and flags anything it claimed and did not keep.

The code is `backend/src/digitalfly/nulls.py` (NumPy and SciPy only).

```sh
# The measured steering circuit against 100 draws of each of the eight base families, two worker processes
backend/.venv/bin/python scripts/toolkit.py nulls --set circuit=fafb783-steering --draws 100 --workers 2
# All sixteen families, scored with fixed parameters and with each draw re-tuned, plus a score of your own
backend/.venv/bin/python scripts/toolkit.py nulls --families all --modes both --draws 100 --score my_scores.py:score
# Only make draws and check them, without running the model (here one draw of the whole brain)
backend/.venv/bin/python scripts/toolkit.py nulls --set circuit=fafb783-whole-brain --families degree --draws 1 --check-only
```

## What a null keeps

Every family keeps the neurons and all their labels (cell type, side, super class, transmitter) and the number of connections. Only which neurons connect, and with how many synapses, changes. In these circuits the sign of a connection belongs to its presynaptic neuron (it comes from the neuron's predicted transmitter), so no family can flip a single connection's sign.

Most families move postsynaptic ends. Each connection keeps its presynaptic neuron and its synapse count, and the postsynaptic ends are permuted among the connections of a group (a stub permutation). This keeps every neuron's out-degree, in-degree and output synapses, and the number of excitatory and inhibitory connections. The groups decide what else is kept.

| Family | How a draw is made | Keeps exactly (checked for every draw) |
| --- | --- | --- |
| `weights` | Topology fixed. Synapse counts permuted across all connections | The same connected pairs, so every degree, block count, side count, reciprocity and path length. The multiset of synapse counts |
| `degree` | Postsynaptic ends permuted across all connections | In- and out-degree, out-strength, the synapse-count multiset, excitatory and inhibitory connection and synapse counts |
| `strength` | As `degree`, within connections of the same synapse count | As `degree`, plus every neuron's input synapses (in-strength) |
| `side` | As `degree`, within the same (presynaptic side, postsynaptic side) | As `degree`, plus connection counts between every pair of sides |
| `super-class` | As `degree`, within the same pair of super classes | As `degree`, plus connection counts between every pair of super classes |
| `cell-type` | As `degree`, within the same pair of cell types | As `degree`, plus connection and synapse counts between every pair of cell types |
| `boundary` | Connections out of the sensor-input population and onto the readout population stay. The rest are permuted among themselves | As `degree`, plus every boundary connection with its synapses (an interior shuffle) |
| `erdos-renyi` | The same number of connections between pairs drawn uniformly, with the synapse counts permuted onto them | The neurons, the number of connections and the synapse-count multiset |
| `<family>-sign` | The same, also split by the presynaptic neuron's sign class | Also every neuron's number of excitatory, inhibitory and sign-excluded inputs. `weights-sign` permutes synapse counts within a sign class and `erdos-renyi-sign` draws each class's connections from that class's neurons, so both keep the synapses per sign class |

The input and readout populations of `boundary` are the model's own. They are the visual projection neurons (or `--set input_types=…`) and the readout types (the circuit's default or `--set readout_types=…`). Sign classes follow the model's sign rule (`--set other_transmitters=…`).

**Self-loops and repeated pairs.** The committed circuits have neither. Some imported circuits have measured self-connections (the larva has 537). Those stay where they are under the default policy and in the Erdős–Rényi families, so `simple` means the same for every circuit. They keep their synapse counts too, except in the `weights` families, which permute counts over every connection. A permutation can create both. By default (`--multi-edges repair`) they are removed by random swaps of postsynaptic ends between connections of the same group, and every swap keeps every count in the table. Some blocks are fully connected, so no other arrangement exists. A group that still has a self-loop or a repeated pair after 200 rounds (or 50 rounds without progress) keeps its measured wiring, and the report counts these groups and connections. `--multi-edges keep` leaves self-loops and repeats and lets measured self-connections move like any other connection, as the whole-brain null study under [Prior work](#prior-work) did. The model then sums a repeated pair's synapses, and the report no longer claims a simple graph.

**Reproducibility.** A draw is fixed by the circuit file's SHA-256, the family, the settings the family uses (the multi-edge policy, the sign rule for `-sign` families, the populations for `boundary`) and the seed. Draw k of a run uses seed `--seed` + k. Each draw also has a content hash of its connections (`wiring_sha256`), independent of their order.

## The preservation report

Every draw is checked against the measured wiring, exactly, for each property below. The report says whether the family claims it and whether the draw kept it. `violations` lists the properties claimed and not kept. It is empty for every draw of a correct family, and the summary table prints how many draws kept all their claims.

| Property | What is compared |
| --- | --- |
| `connections`, `same_pairs` | The number of connections, and the set of connected pairs |
| `out_degree`, `in_degree` | Every neuron's number of output and input connections |
| `out_strength`, `in_strength` | Every neuron's output and input synapses |
| `weights` | The multiset of synapse counts |
| `type_blocks`, `type_block_synapses` | Connections and synapses between every pair of cell types |
| `super_class_blocks`, `side_blocks` | Connections between every pair of super classes, and of sides |
| `sign_connections`, `sign_synapses`, `sign_in_degree` | Connections and synapses from excitatory, inhibitory and sign-excluded neurons, and every neuron's inputs of each class |
| `boundary_connections` | Every connection out of the input population or onto the readout population, with its synapses |
| `reciprocity` | The share of connected pairs whose reverse is also connected |
| `simple` | No repeated pairs, and no self-connections except the measured ones, each left in place |
| `input_readout_hops` | The fewest active connections from each side's input population to each readout type on each side |

Active connections are those the model uses, at its synapse threshold and with a nonzero sign. Properties a family does not claim can still be kept by chance, and the per-draw report lists them (`kept_unclaimed`). It also gives the draw's own values of the small measures (side table, sign counts, reciprocity, hops), the share of the measured pairs the draw kept (`pairs_retained`), and the repair counts.

**Strength change.** A family can keep every degree and still move a lot of input. For each draw the report gives, separately for in- and out-strength, the median, 90th percentile and largest relative change per neuron (|draw − measured| ÷ measured, over neurons with any) and the share of neurons whose strength changed at all. The summary table prints the median and the largest change for each family. The `strength` family keeps in-strength exactly, so it separates "the same inputs, differently wired" from the degree null.

The command saves the full report of each family's first draw in the JSON output (`first_draw_preservation`) and a short report for every draw in the JSONL file. From Python, `nulls.preservation(data, draw, parameters)` returns the full report.

## Scores and statistics

The built-in scores come from the open-loop bias curve (`toolkit.bias_curve`, held 500 ms with rate dynamics as in the robustness analysis). They are the turn command for input 0.3 / 0.7 (`turn_target_right`), 0.7 / 0.3 (`turn_target_left`) and 0.5 / 0.5 (`equal_input_turn`, the side bias, and its size), whether each lateral case turns toward the stronger input (`toward_right`, `toward_left`, `toward_both`, 1 or 0, with a turn within ±0.01 counting as none), the steering contrast (right turn minus left turn), the mirror asymmetry, each readout type's right − left activity in the three cases, and the mean readout activity with equal input (near 0 means a silent readout).

For every family and score the report gives the measured value and the null distribution (mean, SD, 2.5, 25, 50, 75 and 97.5 percentiles). It also gives the measured value's percentile among the draws (mid-rank, with ties counted half), the effect size (measured − null mean) ÷ null SD, and an empirical two-sided p-value with the +1 correction, min(1, 2 × min(1 + #draws ≥ measured, 1 + #draws ≤ measured) ÷ (draws + 1)). With 100 draws the smallest possible p is 0.0198. Per-draw scores are saved in the CSV (one `score.<name>` column each) and the JSONL.

**Wiring versus weight placement.** Following Bertamini et al. (2026), the report keeps two effects apart and never adds them up. The weight-placement effect comes from the `weights` null, which keeps who connects to whom and moves the synapse counts. The wiring effect comes from the `degree` null, which moves the partners while each connection keeps its own synapse count, and from the `strength` null, which does the same while keeping every neuron's input synapses.

## Fixed and re-tuned scoring

Liu (2026) shows that a measured wiring's advantage over its nulls can depend on how the model's physiology is set for each null. So `--modes` offers two settings, and `--modes both` reports them side by side.

- **Fixed** (the default). The measured circuit and every draw run with the same parameters.
- **Re-tuned** (engineered, rate dynamics only). Before scoring, each draw's global gain is set so that the draw sits at the measured circuit's operating point. The operating point is the quantity behind the default gain's half-saturation criterion ([parameters](RESEARCH.md#parameters-and-how-the-defaults-were-chosen)), namely the largest mean readout activity over readout types and sides with both sensor inputs held at 1.0 for 500 ms. The gain is found by bisection on its logarithm between the set gain ÷ 256 and × 256 (at most 1), 12 steps, keeping the closer end of the final bracket. The measured circuit needs no re-tuning, since its own gain gives its operating point by definition.

Each re-tuned row records the gain, the operating point reached and the target. In some draws the operating point jumps across the target as the gain rises (activity running away), or no gain in the range reaches it. Those draws are marked "not reached" and scored at the closest gain found, and the report counts them. The report also lists every family and score whose effect (measured − null mean) has opposite signs in the two modes.

## The open-loop score

A score that needs no code. It drives named cell types with sensor-style input, applies any manipulations, and scores the mean activity of the measured cell types over the end of the run, as the [open-loop experiment](CONNECTOMES.md#open-loop-experiments) does. It works on every circuit, with a body or without one. Because it is not code, the app and agents may use it.

```sh
backend/.venv/bin/python scripts/toolkit.py nulls --set circuit=larva-winding2023 --suggested --set synapse_threshold=1 \
  --set global_gain=0.002 --open-drive "sensory / olfactory=0.5" --open-silence KC --open-measure "MBON / MBON-e1" \
  --families weights,degree --draws 100 --workers 2
```

| Option | What it does |
| --- | --- |
| `--open-measure TYPE` | A cell type whose mean activity is a score. Repeatable, at least one and at most 32 |
| `--open-drive TYPE=VALUE` | Sensor-style input from 0 to 1, on both sides or one (`TYPE@left=0.5`). Repeatable |
| `--open-silence TYPE`, `--open-scale TYPE=VALUE`, `--open-activate TYPE=VALUE` | Manipulations, as in `open-loop` |
| `--open-ms`, `--open-average-ms` | The length of each run from rest (default 500 ms) and the final window that is averaged (default 100 ms) |

Each measured type gives a column `score.open_loop.activity.TYPE`, its mean activity with the manipulations applied. With manipulations it also gives `score.open_loop.change.TYPE`, the change they make against the same run without them. The seed is `--score-seed`. The numbers are the ones `toolkit.open_loop` reports for the same settings, on the measured file and on each draw's file. From Python the score is `nulls.open_loop_score(measure, drive, manipulations, ms, average_ms)`, passed in `scores`.

The score is part of each wiring's task hash, so `--resume` scores the wirings again whenever the score changes. On a circuit without a body the built-in turn scores are left out, and the command says so. A circuit with a body runs both. `--suggested` starts from the circuit's suggested parameters, as in `open-loop`. The drive, the manipulations and the score are engineered, and the scores describe the simulation, not the animal.

## Writing a score function

A score is any function that takes the model's `ConnectomeParameters` and the path of a circuit file and returns a dict of numbers. It runs once for the measured circuit (with its own file) and once per draw (with the draw's temporary file). In re-tuned mode it receives the re-tuned parameters.

```python
# my_scores.py
from digitalfly import toolkit

def score(parameters, path):
    held = toolkit.hold(parameters, .2, .8, ms=600, path=path)
    return {"turn_far_right": held["turn"], "speed_drive": held["forward"]}
```

`--score my_scores.py:score` adds columns `score.score.turn_far_right` and so on (the function's name, then each key). `--no-builtin` leaves out the built-in scores. `toolkit.hold` and `toolkit.bias_curve` take `path=` for this purpose, and `ConnectomeCircuit(parameters, path=path)` runs any analysis on a draw. A score that raises, or returns something other than a dict of numbers, turns that wiring into an error row.

### Circuits without a body

A circuit imported without a body ([docs/CONNECTOMES.md](CONNECTOMES.md)) has no turn command. The built-in scores and re-tuning read one, so both are refused for it, by name, before anything runs. Score such a circuit in fixed mode with [the open-loop score](#the-open-loop-score), or with a function of your own built on the open-loop experiment. `toolkit.open_loop` takes the same `path=`.

```python
# larva_scores.py
from digitalfly import toolkit

def mbon(parameters, path):
    result = toolkit.open_loop(parameters, drive=[("sensory / olfactory", "both", .5)],
                               measure=["MBON / MBON-e1"], path=path)
    return {"mbon_e1": result["rows"][0]["baseline"]}
```

```sh
backend/.venv/bin/python scripts/toolkit.py nulls --set circuit=larva-winding2023 --set other_transmitters=excitatory \
  --set synapse_threshold=1 --set global_gain=0.002 --no-builtin --score larva_scores.py:mbon --draws 100 --workers 2
```

Every family works on such a circuit. `boundary` keeps the connections out of the circuit's default input, since there is no readout population. A circuit with neither population has no boundary, and `boundary` is then refused instead of quietly becoming the `degree` null. The `-sign` families split by the sign rule the file carries.

## From the app and the API

The running app starts a comparison as a background job (`POST /api/experiments/nulls`). The request names the circuit, the families, the draws (at most 1,000 per family and 20,000 wirings in all), the modes, the multi-edge policy, the workers (at most 4) and optionally the open-loop score. It takes no score files and cannot save draws. Every request is checked before it is queued, and a refusal says what to change. The job saves its report under `runs/toolkit/app/`. `GET /api/reports/{id}` then gives the Markdown and each family's statistics without the per-draw rows, and the full JSON, CSV and statistics are downloads. Agents use the same score through the MCP server's `run_toolkit` (`--open-measure` and the other `--open-` options), and its `list_reports` and `get_report` tools read the results. [docs/USAGE.md](USAGE.md#experiments-and-reports-through-the-api) lists the endpoints.

## Draws as circuit files

A draw is written in its parent's format (JSON or NPZ) as an ordinary `digitalfly-circuit` file, so every existing analysis can run on it. Its header is the parent's, every field kept, including ones this code does not know. Three things change. The title reads "NULL DRAW, not measured wiring: …", the kind says the connections are not data-derived, and a `null_draw` block is added to the provenance with the parent's name, title and SHA-256, the family, its settings, the seed, the content hash and the claims. Its file name is `null-<parent>-<family>-s<seed>-<hash>`, so a draw can never load under the measured circuit's name.

The harness writes each draw to a temporary folder, scores it and deletes it. `--save` also writes every draw into `data/circuits/local/` (at most 20 per command), where the app and `--set circuit=null-…` can load it by name. A saved draw carries its parent's licence in its header (CC BY-NC 4.0 for the FlyWire circuits), and local files are not committed. A draw that was saved before is used as it is, so both modes of one comparison share one file. A draw has no FlyVis bridge, so FlyVis eyes cannot drive it. Its `hop` column is the parent's and no longer describes its wiring.

## Running, resuming and speed

Outputs go to `runs/toolkit/` (or `--out`). They are Markdown (`.md`, also printed), JSON with the comparison and provenance, a CSV of rows, a `-statistics.csv` with one row per family, mode and score, and a JSONL file appended as each wiring finishes. `--resume` with the same `--out` skips wirings already saved. `--workers` scores wirings in parallel processes. Every draw and score depends only on its own seed, so the numbers do not depend on the number of workers (a test checks this).

On the reference laptop, a draw of a 3,000-neuron circuit takes 0.01 to 0.4 s (the `cell-type` families up to 2 s, because their fully connected blocks need many repair rounds). Its report takes about 0.1 s and the built-in scores about 0.5 s. Re-tuning adds about 2 s per draw. The whole brain (134,180 neurons, 2.7 million connections) fits in a 3 GB memory limit. A `degree` draw took 12 s and its report 15 s, with a peak of 0.75 GB. A `cell-type` draw took 272 s, with a peak of 0.86 GB, and left 15,164 connections (0.6%) in 224 fully connected blocks at their measured partners.

## Relative weights

A region-level connectome (circuit format 4, [CONNECTOMES](CONNECTOMES.md#region-level-connectomes-circuit-format-4)) has real weights, such as fibre densities, in place of synapse counts. Every family works on it with weights in place of counts, and every report says "weights" where it would say "synapses". Sums of weights in the preservation report are correctly rounded (Python's `math.fsum`), so a permutation of the same weights sums to the same last bit and the report stays exact.

**Strength is binned.** Real weights are almost never equal, so grouping connections by equal weight would leave every connection where it is. For relative weights `strength` cuts the measured weights into ten equal-count bins at their quantiles (engineered) and permutes partners within a bin. Each node keeps its number of inputs in each bin, which the report claims and checks as `in_degree_by_weight_bin`. A node's input weight is not kept and not claimed. How far it moved is in the report's strength change, and each draw gives the bin edges, their counts and the largest ratio of weights within one bin (about 12 for the human connectome of the walk-through). The wiring-versus-weight-placement split then calls this part "wiring keeping in-degree per weight bin".

**The scale of each wiring.** The rate dynamics divide a wiring's weights by its spectral radius, so every draw has its own. Each row of a comparison records it (`weight_scale` and `weight_scale_rule`). It is computed in serial arithmetic, so the same comparison gives the same numbers with any number of worker processes, and a resumed run cannot mix values computed under different thread counts ([CONNECTOMES](CONNECTOMES.md#dynamics-on-relative-weights)).

**Dense graphs.** A complete graph leaves a degree-preserving family nothing to swap, and a dense one little. A draw whose only group cannot be repaired keeps the measured wiring. For relative weights each row says whether its draw is the measured wiring, and the comparison counts these draws per family. One of 100 degree draws of the 68-region human connectome (28% of pairs connected) kept the measured wiring.

**What is not offered.** For dense, spatially embedded region graphs the literature's nulls usually keep geometry or strength. Váša and Mišić (2022) review them. Weight-conserving randomisation keeps each node's strength approximately (Rubinov and Sporns 2011), and the simulated-annealing algorithm of Milisav et al. (2024) rewires a weighted network while matching every node's strength closely. Geometry-preserving nulls keep the distribution of connection lengths. DigitalFly offers none of these. Its families keep degrees, blocks or weight bins, rewire directed connections even when the source is undirected (the reciprocity check shows the asymmetry they create), and know nothing of distance. A result against them says the measured graph differs from graphs with the same degrees or weights. It does not say whether the difference goes beyond what space and strength explain.

## Prior work

Null models of wiring are common, and most studies write their own. igraph rewires fast while keeping degrees, but knows nothing of cell types, signs or inputs and outputs. flyconn has degree-preserving rewiring, sign shuffles and activity-matched nulls inside its silencing screens, for fly datasets and its own spiking model. brainsim has four nulls (degree-preserving, weight shuffle, Erdős–Rényi and matched attractors) tied to one memory-capacity test. brainnulls covers spatial and strength-preserving nulls for maps of brain regions, not neurons. The Open Brain Institute's connectome-manipulator, which is maintained again, rewires SONATA circuits at scale. None of these reports what a null actually preserved. Phren@home's network files (Zenodo, doi:10.5281/zenodo.24629456) come closest. They check their degree-preserving rewiring over 20 draws per network and report that the input weight a neuron receives changes on average by 36% to 148%, depending on the network, although every neuron keeps its number of partners. That is why this report gives strength changes for every draw. The families here follow a whole-brain null study by DigitalFly's author (not yet public). Its N2, N3 and N4 match `degree`, `cell-type` and `boundary` with `--multi-edges keep`, with its own sensory and motor populations for N4. Its N1 moves signed weights, whereas here a sign stays with its neuron.

## Limits

- A null keeps what its report says and nothing more. Each answer is relative to that choice of null, and different nulls can disagree.
- The committed circuits are 3,000- and 4,000-neuron samples of the brain. Rewiring them says nothing about the wiring outside them.
- Re-tuning sets one global gain by one engineered rule. Other rules, or tuning more parameters (Liu's protocols tune physiology more broadly), can give other answers.
- Scores are open-loop turn commands of this model with assumed signs and engineered input and output. They describe the simulation, not flies.
- On relative weights the families keep degrees, blocks or weight bins, not geometry or exact strengths ([above](#relative-weights)).

## Citations

- Liu Y. (2026) When does the real wiring win? Testing connectome structure-function claims against unmeasured physiology. arXiv:2611.14508.
- Bertamini R., Calamita C., Pascual R., Picciano A., Pagano N. (2026) Is newborn wiring special? Separating wiring from weight placement in connectome reservoirs. arXiv:2611.01213.
- Yavuz A. (2026) From published nervous system maps to runnable networks: the wiring stage of Phren@home. Zenodo, doi:10.5281/zenodo.24629456.
- Váša F., Mišić B. (2022) Null models in network neuroscience. Nature Reviews Neuroscience 23:493-504. doi:10.1038/s41583-022-00601-9
- Rubinov M., Sporns O. (2011) Weight-conserving characterization of complex functional brain networks. NeuroImage 56:2068-2079. doi:10.1016/j.neuroimage.2011.03.069
- Milisav F., Bazinet V., Betzel R.F., Mišić B. (2024) A simulated annealing algorithm for randomizing weighted networks. Nature Computational Science 5:48-64. doi:10.1038/s43588-024-00735-z
