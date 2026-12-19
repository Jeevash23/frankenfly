# Steering and spike detection

## Try a model locally

From a configured checkout, run the command below. The server listens on this computer only.

```sh
./scripts/start.sh --config steering-dual --open
```

Go to [Workbench](http://127.0.0.1:8000/#/workbench). It starts paused. Click **Step** to advance 10 ms, or **Run** and then **Pause**. Under **Presets**, pick a named configuration and choose **Load preset**. Export any run you want to keep before replacing it. Use **Quit** or Ctrl+C in the launching terminal to stop. If 8000 is busy, append `--port 8011` and use that port in the link. On machines without working on-screen OpenGL, try `MUJOCO_GL=egl ./scripts/start.sh --config steering-dual --no-render` on Linux. For a lightweight control check append `--toy`. Toy results do not reproduce the physics trials.

| Preset | Circuit | Input at full sensor | Weight per synapse | Right-minus-left steering |
| --- | --- | ---: | ---: | --- |
| `spiking-dna02` | DNa02 | 150 Hz | 0.275 mV | DNa02, original delay of zero |
| `steering-calibrated` | DNa02 | 8 Hz | 0.200 mV | DNa02 |
| `steering-single` | Balanced steering | 24 Hz | 0.150 mV | DNa02 |
| `steering-dual` | Balanced steering | 24 Hz | 0.150 mV | DNa02 + 0.5 × DNa01 |
| `steering-triple` | Balanced steering | 24 Hz | 0.150 mV | DNa02 + 0.5 × DNa01 + 0.05 × DNp09 |

All four new presets have a 160 ms engineered motor delay. Only the final three isolate readout changes on the same circuit. Every neuron stays in the network when its direct motor weight is zero. A change in turning changes future sensory input. The smaller DNp09 weight limits its contribution because it fired much faster during the initial replay. These are experimental weights. They were never measured in an animal.

## Repeat a trial

This standalone command runs without the browser. For a quick check, replace 30 with 2. For the full comparison repeat with each preset above and seeds 3 and 4. Exports stay in `runs/` and reports in `runs/toolkit/`. When comparing simulations use the folders printed at the end of the command.

```sh
backend/.venv/bin/python scripts/toolkit.py jump --preset steering-dual \
  --duration 30 --jump-seed 11 --set seed=3
```

A target jumps every two seconds relative to the current pose. The random bearings use the same seed. Positions can differ as the trajectories diverge. The Workbench starts with a stationary target, so simply pressing **Run** there is a different experiment.

## Recording workflows

The data are from [Rayshubskiy et al.](https://doi.org/10.7554/eLife.102230), [Harvard Dataverse release 1.2](https://doi.org/10.7910/DVN/0NCLP1), CC0. Electrode assignments follow the [authors' preprocessing notebook](https://github.com/wilson-lab/rayshubskiy_elife_102230_secondary_analysis_code/blob/main/import_preprocess_data.ipynb). File identities are pinned in [the manifest](../data/recordings/downloads.json). Keep the two recording designs separate. Different flies and different channel layouts make absolute scores across groups incomparable.

| File suffix | Channel A | Channel B | Analysis |
| --- | --- | --- | --- |
| `a2_d_{08,12,13,14}` | Left DNa02 | Right DNa02 | Right minus left, `--bilateral` |
| `a1_a2_d_{01,02,03,04}` | Left DNa02 | Left DNa01 | Two separate inputs on the same side |

Flies 01 and 04 each have two distinct 1,725 s acquisitions in one file. Both clocks restart together. Detrending, noise estimation, event detection, smoothing and masking run separately within each block where applicable. One boundary sample is invalidated so no 500 ms history can span the reset. Both blocks remain in the same animal fold. Flies 02 and 03 have one acquisition each.

On a fresh install, fetch only the files you need. The installed research checkout already holds verified copies. All eight take about 3.67 GB. Run each analysis separately to limit peak memory.

```sh
py=backend/.venv/bin/python
for id in a2_d_08 a2_d_12 a2_d_13 a2_d_14 a1_a2_d_01 a1_a2_d_02 a1_a2_d_03 a1_a2_d_04; do
  "$py" scripts/fetch_recording.py "rayshubskiy2025-${id}.mat"
done
```

From Bash, use these arrays to repeat the analyses. The output stem is optional. The default gives each report a new name.

```bash
py=backend/.venv/bin/python
bilateral=()
joint=()
for id in 13 08 12 14; do bilateral+=(--recording .cache/recordings/rayshubskiy2025-a2_d_${id}.mat); done
for id in 01 02 03 04; do joint+=(--recording .cache/recordings/rayshubskiy2025-a1_a2_d_${id}.mat); done
"$py" scripts/toolkit.py spike-audit "${bilateral[@]}"
"$py" scripts/toolkit.py paired-steering --bilateral "${bilateral[@]}"
"$py" scripts/toolkit.py paired-steering "${joint[@]}"
```

Add `--run runs/YOUR_RUN` to either `paired-steering` command for a frozen model comparison. Repeat the argument to compare runs. Bilateral analysis takes runs with spiking DNa02. Same-side analysis requires both DNa02 and DNa01. It uses only the two left channels from the simulation. No recorded DNp09 signal exists in these files. The mapping learned from a three-output simulation can be scored on two measured inputs, but cannot validate DNp09.

For neural calibration, supply the original 30 s spiking DNa02 run from the [zero-delay protocol](RESEARCH.md#testing-a-delay-on-separate-flies). Replace RUN with its folder name. Choose either supported circuit.

```sh
backend/.venv/bin/python scripts/toolkit.py calibrate-steering --run runs/RUN \
  --recording .cache/recordings/rayshubskiy2025-a2_d_13.mat --circuit fafb783-steering-balanced
```

The CLI commands `calibrate-steering`, `paired-steering` and `spike-audit` are available through MCP `run_toolkit`. Agents can attach the saved report IDs to a notebook. CLI results are available in **Reports**. The JSON contains the full results and input hashes. The paired analysis also exports one CSV row per predictor, threshold setting and test animal.

## Interpretation

**Spike checks.** The historical high-pass detector uses contiguous one-second windows and linearly interpolated noise scales. The reference comparison on fly 13 also detrends over 120 s and 30 s and reproduces the Wilson Lab code's column-wise MAD and Fourier resampling. See the [original code](https://github.com/wilson-lab/rayshubskiy_elife_102230_secondary_analysis_code/blob/main/a2lib/spike_tools.py) and [notice](../NOTICE). Events are counted on the full trace. Rate summaries and scoring exclude stimulation and 500 ms after it. The fraction of intervals shorter than 2 ms is a quality diagnostic. Detection counts cannot establish sensitivity or specificity without annotated events. The authors flagged the DNa01 recording on fly 02 as especially difficult. It is retained.

**Calibration.** The first six seconds of a recorded geometric-sensor trace drive all 22 candidates with neural seed 3. The grid includes the simulator default and the Cartesian product of input rates 2, 4, 6, 8, 12, 16 and 24 Hz with weights 0.275, 0.200 and 0.150 mV. Rank by summed squared differences of log(1 + rate) for the pooled DNa02 mean and 99th percentile against development fly 13 at prominence 15. No yaw samples enter selection. This does not identify biological synapse strengths. The simulator uses a decaying rate readout, while recorded spikes are binned and Gaussian smoothed. The two preparations also experience different stimuli. Check the separate closed-loop trials for generalization.

**Prediction.** The exploratory filters use 51 time lags at 10 ms intervals and a shared intercept. Each training fly contributes equal weight to the normal equations. Each channel and lag is regularized by its training variance. Each outer test fly is entirely absent from the fitted coefficients. For nested selection, hold out each remaining training animal in turn and choose the threshold combination minimizing their mean RMSE. Refit on those training animals and score once on the outer fly. Fixed thresholds are DNa02 prominence 15, 10 and 7.5 with DNa01 at 5.75, plus DNa01 7.5 and 10 with DNa02 at 15. Selection is from these precomputed combinations. Equal ties use the first setting. Thresholds that help decoding need not yield more accurate spike counts.

Only intact, valid 500 ms histories are compared. Yaw sign follows the existing inference. Gaussian smoothing and zero-phase filtering use future samples, so this is offline decoding. All recordings have now been examined. These within-study checks do not establish performance on a new study or causal control of an animal.

## Local results on 19 December 2026

At prominence 15 on fly 13 the historical detector found 571 and 1,888 spikes, versus 856 and 2,564 for reference normalization. Exactly 571 and 1,884 indices were shared. This detector choice substantially affects the rate target. Pooled historical mean and p99 were 1.93 and 32.93 Hz. The selected fixed replay achieved 2.01 and 22.40 Hz for the original circuit and 2.24 and 23.70 Hz for balanced steering. In separate closed-loop trials the calibrated original circuit reached means of 3.40 and 1.28 Hz for seeds 3 and 4. Its single-delay transfer RMSE on the three other bilateral flies was 163.91 and 164.77°/s. The prior delayed model achieved 162.49°/s. Better matching of firing means did not improve this prediction.

For a recording-trained decoder using bilateral DNa02, the mean RMSE over all four animals was 159.03°/s for zero turning, 157.78°/s for the training mean, 155.04°/s for prominence 15 and 148.84°/s with nested threshold selection. Each training fold chose 7.5. This analysis reuses an earlier study group. Separate test flies prevent direct fitting on the predicted animal but cannot undo earlier exploratory choices.

### Same-side DNa02 and DNa01 recordings

The four additional animals each supplied simultaneous left DNa02 and left DNa01 voltage. Two recordings each contained two acquisition blocks. They were split at the synchronized clock reset, filtered separately and held out together as one animal. All scores use measured neural inputs apart from the controls. Fixed thresholds were 15 for DNa02 and 5.75 for DNa01. Nested scores choose detection thresholds separately for each predictor, inside the training group.

| Predictor | Fly 01 | Fly 02 | Fly 03 | Fly 04 | Mean RMSE (°/s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Zero turn | 97.48 | 239.04 | 228.41 | 106.26 | 167.80 |
| Training mean | 93.44 | 237.04 | 228.81 | 107.84 | 166.78 |
| DNa02 fixed | 93.61 | 237.17 | 228.45 | 107.72 | 166.74 |
| DNa01 fixed | 105.21 | 235.57 | 226.64 | 107.97 | 168.85 |
| Both fixed | 105.91 | 235.55 | 226.25 | 107.84 | 168.89 |
| DNa02 nested | 93.82 | 236.71 | 226.92 | 106.04 | 165.87 |
| DNa01 nested | 105.21 | 236.81 | 228.45 | 107.61 | 169.52 |
| Both nested | 106.10 | 236.92 | 228.04 | 107.47 | 169.63 |

Adding DNa01 raised the nested error on each fly. At fixed thresholds the two-input model improved on two animals but lost on the other two. The file-specific event counts and small cohort limit conclusions. These results describe the tested decoder and do not show that DNa01 is unimportant for turning.

At the fixed thresholds, the six simulation-trained filters for the same-side recordings had mean errors ranging from 189.32 to 324.19°/s. All exceeded the 167.80°/s zero baseline. One remaining problem is DNa01 activity. Detected left DNa01 averaged 6.60–18.14 Hz across the four flies. The balanced simulations had 0.10–0.27 Hz on the left. The calibration target only used DNa02. Matching that single population does not fix the rest of the circuit.

DNp09 was absent from the recordings. Its 0.05 weight was tested only inside the simulated motor pathway. The two seeds gave different trajectory effects. No improved targeting or biological validation is established. The next study should calibrate several populations together, verify the event labels and yaw sign independently, then evaluate the frozen model on new animals.
