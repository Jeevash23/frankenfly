# Does the measured wiring improve a forecast?

**21 December 2026 · exploratory replays.** All previously scored steering cohorts have been used for development or repeated checks. A difference here is a property of a model on old recordings. It cannot confirm a new biological claim. Read the [independent audit](FORECAST-AUDIT.md) and [signal timing warnings](DATA-WARNINGS.md) before interpreting any lead.

## Run a comparison

From the repository root with the corresponding local recordings and BANC assets already in place, run one of these commands. No additional package is required for the controls. Each underlying study retains its own data and dependency requirements.

```sh
export OPENBLAS_NUM_THREADS=1
p=backend/.venv/bin/python
$p scripts/toolkit.py motor-study --cohort contact-test
$p scripts/toolkit.py motor-study --cohort phase-test --wiring-draws 499
$p scripts/toolkit.py single-transfer
$p scripts/toolkit.py cord-transfer --paired
```

Open **Experiments → Reports** and choose the new run. In the wiring comparison select the group and either RMSE or MAE. Read the difference beside each dot. A negative difference means that the control scored better. The interval shows how much scores vary across shuffled graphs. It is **not** a confidence interval over animals. The Markdown report includes the scores in degrees per second, counts and ranks. Download JSON for every draw, graph fingerprints, exclusion indices, per-unit measured, own and zero errors, and the linear filter details where applicable. The CSV retains the original study rows. Older reports are unchanged and contain no retroactive control data.

The same defaults apply to `run_toolkit`. For instance, use `motor-study` with `["--cohort", "contact-test"]`. The Notebook and agent summaries keep the means, counts and ranks. Use the saved file for full arrays. A large run may take several minutes. Limit BLAS to one thread when running several comparisons.

## One fixed comparison

Each report attempts **99 draws per family** with seed `20261221` by default. Both settings are recorded and can be set explicitly with `--wiring-draws` and `--wiring-seed`. Zero draws or an unclassified motor cohort stop the command. A longer run at the same seed keeps the initial draws in each family. Decide resolution and stopping rules in advance for a new experiment.

The measured graph is the signed BANC projection used by the original model. Connectivity is data-derived. Signs, gain rules, timing, model simplifications and the following controls involve assumptions. Each row uses the same input, trial boundaries, issue time, support in the recordings, target windows and scoring unit. Gains are recomputed by the original normalization rule for each graph. No shuffle is tuned to yaw.

| Control | What changes | What stays fixed |
| --- | --- | --- |
| Weight permutation | Permute absolute relay edge weights | Endpoints, signs of sources and total weight distribution |
| Directed degree | Permute postsynaptic endpoints and repair loops and duplicates | Every in- and out-degree and each source’s signed weights |
| Sign | Permute the relay sign labels, one sign per source | Magnitudes, endpoints and total number of relay labels of each sign |
| Target | Remap each input’s nonzero weights to a random set of allowed targets | Weight list and contact count per input. Descending inputs move among relays only. Sensory inputs can move across all nodes. |
| Own pathway | Keep only direct motor input for descending forecasts, or within-leg responses for sensory forecasts | The corresponding timing and gain convention. This deterministic control has no randomization p-value. |

Also compare with zero. Motor or leg responses that are essentially the same after normalization can give essentially identical errors across many graphs. Degree-preserving repair does not promise a uniform sample of all graphs. Effects from these reference distributions depend on the specified transformations.

Each supported draw must have finite predictions. Sensory projections require positive gain above `1e-8` for each leg and afferent class. Descending forecasts require absolute DNa02 gain at least `1e-8`. Frame forecasts additionally require positive DNa01 gain above `1e-8` in DNa02 units. Missing support is determined entirely by the graph. We report the conditional rank and a worst-case rank counting every unsupported draw against the measured graph. Failed graph repair, empty families, unsupported measured or own paths, failed path bounds and incomplete histories stop scoring. There is no replacement draw.

For each error and family count all draws whose error is at most the measured error, including numerical ties within `1e-10 + 1e-12 × measured`. The one-sided rank probability is `(1 + count) / (1 + supported)`. The joint probability is the largest of the eight probabilities across four families and two metrics. A wiring advantage also requires beating the own pathway on **both** metrics. Single reports do not correct across studies. Family membership, the effect direction and the unit of replication matter more than the number of overlapping windows.

## Repeat the fixed 22 comparisons

```sh
backend/.venv/bin/python scripts/forecast_benchmark.py runs/audit/repeat --replay
backend/.venv/bin/python scripts/forecast_benchmark.py runs/audit/repeat
```

The first command needs a fresh directory and the historical study inputs. The second only checks and combines already saved JSON. The list is defined in `scripts/forecast_benchmark.py`. It includes two social splits and chooses one reported primary per comparison. Several reuse the same flies. Holm adjustment covers all 22. At 99 draws the smallest possible rank is 0.01, above 0.05/22. The combined command therefore defaults to 499 attempted draws per family for a minimum possible rank of 0.002 with full support. For the four random families, the primary joint rank uses available draws. The worst-case adjusted rank is shown beside it.

A fresh 99-draw replay of all 28 direct command variants yielded 47 group tables. All 22 primary errors reproduced to better than `1e-8` degrees per second. The maximum discrepancy in any reconstructed measured prediction across all 28 was `5.12e-13` degrees per second. The smallest unadjusted joint rank was 0.09574. Zero of 22 passed, even before multiplicity correction. This is an independent draw sequence from the [original audit](FORECAST-AUDIT.md). Neither replay changes the evidence status.

### Higher resolution replay

All 22 comparisons reproduced again with **499 attempts per family**. Seven beat the own pathway on both errors. None passed the shuffle criterion even without adjustment. The smallest joint rank probability was 0.082 (contact-test) and every Holm-adjusted value was 1. The worst-case check gave the same decision. Of 499 target shuffles, 19 lacked sensory support and 31 failed the frame gain rule. The different normalization requirements explain the different counts.

Compared with the archived benchmark, measured, own and zero error differences were at most `3.42e-13` degrees per second. All 23,712 overlapping shuffled error values agreed within `1.28e-13` degrees per second across 30 tables. The synchronized replay was repeated once at 99 draws to include a static row added during development. Its primary score and every primary draw were identical to the first run. The [full comparison table](FORECAST-BENCHMARK.md) records the numerical results.

On the original workstation the 31 study reports and combined table are under `runs/toolkit/wiring21-*`, with machine-readable checks in `runs/audit/`. For primary comparisons these are the 499-draw versions. Additional exploratory reports use 99. No earlier report was replaced.

## Stronger neural and motion comparisons

When DNa02 is an input to a recording forecast, compare a [Rayshubskiy-style linear filter](https://doi.org/10.7554/eLife.102230) on the same targets. The fit is an adaptation for this benchmark. An outer fly is held out completely, a second inner holdout selects the ridge penalty, and training weights each fly equally. Refit only the baseline, never the historical forecast. The legacy lag-calibration test applies its linear readout learned from the source simulation only. The new comparisons include paired DNa02, the mixed paired preparation and external Collie data through `paired-steering` and `validate-steering --external`.

The nominal 150 ms filter histories end 20 ms earlier for Rayshubskiy yaw and 230 ms earlier for Collie yaw. A guarded detector bins raw voltage peaks ending 10 ms earlier, with bounded local prominence windows and no global amplitude scaling. It uses 3 mV or 1.5 mV in Collie. These checks leave the historical detector, rate and delays unchanged. A smoothed rate can include future values. This includes reconstructed smoothed rates, even when a trace was not supplied by the authors. The DNa01-only electrode replay has no guarded DNa02 row. A single signal roughness statistic cannot certify causality. See the [source and timing checks](DATA-WARNINGS.md).

| DNa02 recording set | Yaw RMSE | Guarded spikes + yaw RMSE | Lower RMSE | Yaw MAE | Guarded spikes + yaw MAE |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bilateral, four flies | 148.5935 | 135.6824 | 4/4 | 77.5829 | 75.0035 |
| Single, seven flies | 166.8605 | 160.9244 | 7/7 | 96.4398 | 101.4356 |
| Collie, eleven flies | 65.8210 | 61.8077 | 9/11 | 37.9083 | 39.4857 |
| Same-side mixed preparation, separate check | 153.5190 | 152.0872 | 2/4 | 97.7822 | 103.7053 |

These are degrees per second from the guarded sensitivity check. The first three sets reproduce the direction of a published neural forecasting effect in 20/22 flies for RMSE. MAE rises in two sets. The mixed preparation is separate and weaker. The [audit](FORECAST-AUDIT.md) uses its own event detector and reference filters. Avoid pooling the two analyses.

## Scope and implementation

`digitalfly.nulls.forecast_draws` and `forecast_comparison` handle graph controls and ranks. `forecast_bank` expands each linear path with a bound on the omitted terms. `forecast_controls.study` captures original histories inside a report-specific context. No state is attached to a live fly. All supported graphs see the same recorded samples. The reported measured errors come from the original predictions after a pointwise reconstruction check within `1e-8` degrees per second. Scores average within trials or blocks as specified by the study, then within experimental units, then across units.

The CLI wraps the graph-dependent primary offline point forecasts and relevant matched controls. A Python caller using a low-level freeze, extractor or raw replay alone gets the original function. For a controlled comparison use the CLI or wrap the scorer as below.

```python
from digitalfly import forecast_controls, foothold_study

with forecast_controls.study("contact-test") as panel:
    result = foothold_study.replay(recordings)
    result["wiring"] = panel.finish()
```

A conditional distribution, diagnostic ablation or historical timing sweep printed below the comparison is not a separate wiring test. Distribution studies show controls for their underlying wired point forecasts. Motion-only, gait gain and descriptive analyses, live actions and physics trials do not issue these graph forecasts. An empirical readout trained from optional saved simulation telemetry lacks counterfactual trajectories. Its score cannot be used as evidence for the wiring that generated the telemetry. The general [circuit nulls](NULLS.md) command remains available for circuit experiments.
