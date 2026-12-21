# Steering and spike detection

> **Correction · 21 December 2026.** Better scores than static or zero do not identify a benefit from BANC wiring. None of 22 comparisons survived all the wiring controls. A cross-fly linear DNa02 filter scored better on RMSE in all three DNa02 groups. The [Chen and Collie timing warnings](DATA-WARNINGS.md) limit claims of a 150 ms lead, especially for the published Collie firing rate. [Audit](FORECAST-AUDIT.md) · [How to run the new comparisons](FORECAST-CONTROLS.md)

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

See [joint calibration and nerve cord paths](#joint-calibration-and-nerve-cord-paths) for the two follow-up presets and the independent study.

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

DNp09 was absent from the recordings. Its 0.05 weight was tested only inside the simulated motor pathway. The two seeds gave different trajectory effects. No improved targeting or biological validation is established. The follow-up below tests joint calibration and transfer. Independent event labels and yaw-sign confirmation are still needed.

## Joint calibration and nerve cord paths

Start either preset using the local steps above. Both keep the 160 ms delay, 16 Hz full-scale sensor input and 0.275 mV per synapse. No extra Poisson drive is required.

| Preset | Right-minus-left command weights | Purpose |
| --- | --- | --- |
| `steering-joint` | DNa02 + 0.5 × DNa01 | Fit both left channels on fly 03, keep the original dual readout |
| `steering-vnc` | DNa02 + 0.50261 × DNa01 + 0.01055 × DNp09 | Change only the readout to a BANC-derived approximation |

### Replication

The joint and static presets work without downloads. The studies require the four mixed files listed above. For the additional archives, put the files named in [the BANC manifest](../data/banc/downloads.json) under `.cache/banc/` and the ZIP named in [the external manifest](../data/recordings/external-downloads.json) under `.cache/recordings/`. Use the URLs in those manifests and keep the ZIP intact. Checksums are checked before reading. On this laptop the files are cached. Other installations need the existing builder extra for PyArrow and the NWB extra for h5py.

```sh
p=backend/.venv/bin/python
"$p" scripts/toolkit.py joint-calibration --run runs/compare/20261219T054248-59854951-799487
"$p" scripts/toolkit.py validate-steering --external
"$p" scripts/toolkit.py vnc-paths
```

For simulation comparisons, append one `--run FOLDER` per exported balanced spiking run to `validate-steering`. For a six-leg time series append a single `--run FOLDER` to `vnc-paths`. A different six-second sensory trace can change the selected fit. The procedure saves reports for notebook comparison. MCP exposes all three commands through `run_toolkit`.

### Event checks

On mixed recordings the original local noise normalization could suppress DNa02 bursts. We tested raw-voltage peaks with 3 mV prominence, a 141-sample window and 35-sample spacing at 10 kHz. DNa01 kept its historical normalized threshold of 5.75. Both settings are specific to these channels. Older commands retain their previous rules.

[Review labels](../data/recordings/visual-events.json) were marked visually by an AI on raw voltage without detection overlays. Development used selected excerpts of flies 02 and 03, with difficult or ambiguous excerpts omitted. For DNa02 on 01 and 04 every 400 ms window starting at 60, 120, 180, 240, 300 and 360 seconds was included. Match each peak once within 2 ms. Of 90 visual marks on those two flies, the old rule matched 27 and the new rule matched 90. Neither produced extra events there. Only 4.8 seconds were checked. The DNa01 check used 21 marks in development windows. Expert adjudication and full-record event accuracy remain open.

On [Collie et al.](https://doi.org/10.5281/zenodo.15474938) voltage at approximately 667 Hz, a separate check compares counts with published smoothed rates in complete one-second bins. We adjusted the window to 11 samples and spacing to three samples. Fixed 3 mV gave mean absolute error 6.84 Hz. Selecting among 3, 2.5, 2 and 1.5 mV by the mean error of the other ten flies chose 1.5 mV in each fold and reduced error to 2.09 Hz. This is an exploratory rate check. The archive lacks independent event timestamps.

### Joint fit and anatomy

Twenty candidates shared six seconds of sensory replay and seed 3. The objective averaged across cells the sum of squared log1p errors in mean and 99th-percentile rates. No turning entered the fit. Left DNa01 and DNa02 means were 17.49 and 23.25 Hz in fly 03 and 15.42 and 17.36 Hz in the selected replay. Real and simulated neural inputs were unmatched. Right-side rates had no target here.

The [BANC v888 dataset](https://doi.org/10.7910/DVN/7WTH1N) has side and FlyWire matches for all six cells. With at least five contacts per edge, the projection includes 59 direct and 2,897 two-edge paths through 305 distinct intrinsic relays, reaching 363 leg motor cells. Each edge contributes its share of the target's total synaptic inputs. Multiply along each path, then sum per leg. For the preset, take the bilateral mean of ipsilateral minus contralateral support and normalize to DNa02. At one and ten contacts DNa01 weights were 0.573 and 0.600, while DNp09 changed sign from 0.041 to −0.004. DNp09 is particularly uncertain. The six-leg output is unsigned structural support. The existing controller still drives the body. Anatomy alone establishes neither muscle force nor a full dynamic VNC.

### Turning scores

The four same-side recordings use 0–500 ms ridge filters trained on the other three flies. Filters trained on simulations instead use a single simulated run. The historical and revised rules gave 166.74 and 164.55°/s mean DNa02 RMSE, versus 167.80°/s at zero. With both cells the errors were 168.89 and 166.37°/s. Detector development and calibration used some of these flies. This is exploratory.

The separate motion-pulse dataset has 316 trials from 11 flies. Each file is one unit. Interpolate published DNa02 rates and yaw within each trial, discard 500 ms of incomplete history and average errors equally across flies. Positive yaw is ipsilateral in that archive, so the training target is negative yaw for the first study's left DNa02 under the inferred right-positive convention. Smoothed rates make this an offline decoder.

| Independent study analysis | Mean RMSE (°/s) | Flies beating zero |
| --- | ---: | ---: |
| Zero | 65.41 | — |
| Turn 200 ms ago | 76.44 | 3 |
| Frozen original | 82.16 | 0 |
| Frozen revised | 76.81 | 2 |
| Revised with per-fly rate centering | 71.95 | 2 |
| Retrained on the other ten flies | 60.99 | 11 |
| Retrained, predictions paired with adjacent trial | 69.66 | 0 |

Centering and refitting were explored after viewing transfer results. Both use each test fly's mean neural activity across its full recording. The adapted filter saw no test yaw in training. Its paired change from zero was −4.42°/s, with a descriptive 95% interval from −6.20 to −2.73°/s from 5,000 fly resamples, seed 42. These resamples keep the fitted folds fixed. The original frozen cross-study result failed to beat zero. A different cohort is needed to confirm the adapted method. There was no simultaneous DNa01, DNp09 or leg motor recording in the external test.

### Simulation-trained filters

Each row averages two separate 30-second FlyGym runs (seeds 3 and 4, jump seed 11). Fixed 3 mV detection keeps the first-study inputs identical across simulations. These are RMSE values in °/s for filters trained on each model's own activity and yaw, then fed measured activity. The first study used both left cells. The external test used DNa02 only.

| Training run | All four | Excluding calibration fly 03 | External eleven | Mean simulated target distance (mm) |
| --- | ---: | ---: | ---: | ---: |
| Zero predictor | 167.80 | 147.59 | 65.41 | — |
| Previous dual | 212.95 | 194.29 | 116.86 | 45.56 |
| Joint | 162.93 | 147.74 | 86.85 | 10.59 |
| Joint + BANC | 164.06 | 147.95 | 78.94 | 17.94 |

The apparent win over zero on four flies vanishes after excluding the calibration fly. One remaining fly contributed to detector development. The external study is the stronger generalization check. Target distance is a separate simulation outcome with only two seeds. Biological leg motion and a full dynamic nerve cord remain unvalidated.

## Dynamic cord and frozen transfer

**On 316 motion-pulse trials from 11 flies, the recurrent model reduced mean per-fly RMSE by 3.09% relative to predicting zero turn.** Mean absolute error rose by 0.69°/s. Only four flies improved by that second measure. The simpler delayed change in firing rate had the lowest mean RMSE among the fixed methods. Removing recurrent connections changed RMSE by less than 0.01°/s.

### What the test measures

The [Collie et al. archive](https://doi.org/10.5281/zenodo.15474938) supplies smoothed firing rates for a single DNa02 and angular velocity relative to the recorded side. The model receives those rates. We assume zero change on the other side and in unobserved channels. This offline test asks how well recorded neural activity explains turning. It cannot establish online forecasting, muscle accuracy or prediction from vision alone.

Earlier work had already exposed aggregate results on this cohort. We fixed the [analysis plan](FROZEN-TRANSFER.md) before scoring this follow-up. The command hashes all predictions before reading recorded yaw. It uses no fit on these flies, whole-trial centering, or search over delays or gains. The test is exploratory. Independent confirmation needs unseen recordings.

| Predictor | RMSE (°/s) | MAE (°/s) | Flies beating zero by RMSE |
| --- | ---: | ---: | ---: |
| Zero turn | 65.410 | 37.462 | — |
| Yaw 200 ms earlier | 76.439 | 42.387 | 3/11 |
| Recurrent cord, primary | 63.388 | 38.149 | 11/11 |
| Remove relay recurrence | 63.380 | 38.142 | 11/11 |
| Static firing-rate contrast, 160 ms delay | 63.045 | 37.922 | 11/11 |
| Recurrent prediction from adjacent trial | 66.772 | 41.350 | 0/11 |
| Filter trained on FlyGym seed 3 | 68.873 | 53.768 | 5/11 |
| Filter trained on FlyGym seed 4 | 62.574 | 39.155 | 10/11 |

With equal weight per fly, the primary difference was −2.022°/s. A paired bootstrap resampling whole flies gave a descriptive 95% interval from −2.684 to −1.397°/s (5,000 draws, seed 42). Large misses contribute more to RMSE. The absolute errors give a reason to keep the zero comparator. Shifting predictions by one trial within each fly removed the benefit. This supports a role for timing, with no measurable advantage from recurrence here. Two ridge filters trained separately on simulated walking averaged 65.724°/s across seeds. Their performance depended on the seed.

In a secondary check on four [Rayshubskiy et al.](https://doi.org/10.7910/DVN/0NCLP1) paired recordings, zero, DNa02 alone and both DNa02 and DNa01 scored 167.798, 166.257 and 166.220°/s RMSE. Both models improved three flies. We used these files earlier for detector development and calibration. Each uninterrupted valid segment starts fresh. The two channels retain the 3 mV DNa02 and normalized 5.75 DNa01 rules. We infer left-positive yaw by reversing the source sign.

### Model and assumptions

The [BANC v888 graph](https://doi.org/10.7910/DVN/7WTH1N) links six descending cells to 305 intrinsic relays and 363 leg motor cells. Of 4,689 retained edges, 1,701 connect relays to relays. Each edge has at least five contacts. Its strength is the fraction of all inputs to the target. Descending drive is positive. We assign positive signs to cholinergic relays and negative signs to GABAergic and glutamatergic relays. These are assumptions.

At each step, subtract a one-second exponential running baseline initialized from the first observation. Split the weighted side difference into opposite half changes at the paired inputs. Relay and motor states approach their current drive with an assumed 20 ms time constant. Sum motor activity by leg, subtract left from right, and divide by the steady DNa02 differential gain before adaptation. The result is limited smoothly by 25 × tanh(x/25). The preset delays the signal by 120 ms before applying it to the engineered walking controller. The six signed pools describe weighted activity. They do not specify forces, muscle activation or proprioceptive feedback.

For the recording test, use the impulse response at 100 Hz and assume one degree per spike. The static control uses the same adaptation and saturation with 160 ms delay. The recurrence control recomputes the steady gain after deleting relay-to-relay edges. Reset each trial and discard the first 500 ms for every method. The primary prediction uses no simulation fit. Optional simulation filters learn a separate intercept and 0–500 ms history from each run's own simulated activity and yaw.

### Run it locally

The graph and both recording sets are cached on the development laptop. On another machine, follow the download instructions in the joint calibration section above, then run `backend/.venv/bin/python scripts/build_vnc.py`. This verifies the source files and writes the pinned graph to `.cache/banc/cord-v1.json`. The graph alone suffices for the interactive preset.

```sh
./scripts/start.sh --config steering-dynamic --open
```

In **Workbench**, click **Run simulation**, wait for activity and click **Pause**. Under **Connectome → Live circuit**, inspect **Leg motor pools**. Switch **Descending pathway** to **Direct readout** and click **Apply parameters** to bypass the cord. Switching back resets the cord state. For controlled comparisons start fresh runs with identical seeds. Stop the app with **Quit** or Ctrl+C.

From the project root, the first command below scores the external recordings. The second computes the separate development check. The third repeats the external test including both simulation controls using the two local run folders.

```sh
p=backend/.venv/bin/python
"$p" scripts/toolkit.py cord-transfer
"$p" scripts/toolkit.py cord-transfer --paired
"$p" scripts/toolkit.py cord-transfer \
  --run runs/compare/20261219T101354-1812a5ec-8a8c70 \
  --run runs/compare/20261219T101357-f9542459-5ced48
```

To regenerate a simulation, use the following command for seeds 3 and 4 in turn, substituting the resulting run paths above.

```sh
backend/.venv/bin/python scripts/toolkit.py jump --preset steering-dynamic \
  --duration 30 --jump-seed 11 --set seed=3 --export-dir runs/compare
```

Each analysis saves Markdown, JSON and CSV under `runs/toolkit/`. On this laptop the two saved reports are `frozen-transfer` and `cord-paired`. Open **Reports** or compare their outcomes in **Notebook**. Agents can call `run_toolkit` with `cord-transfer`. Source files and licensing are listed in the recording and BANC manifests.

## Seven unseen flies and joint feedback

### Frozen recording test

The primary rule beat the zero-turn baseline on both errors for all seven previously unused [Rayshubskiy et al. recordings](https://doi.org/10.7910/DVN/0NCLP1). They are new animals from a study already used for other experiments. The [authors' import notebook](https://github.com/wilson-lab/rayshubskiy_elife_102230_secondary_analysis_code/blob/7e2895349266b5cc5fa1bf53ad56e8ecc6c842e8/import_preprocess_data.ipynb) identifies all seven as single left DNa02. Check the [analysis plan](UNSEEN-PLAN.md) and [clock correction](UNSEEN-CLOCK.md). Those decisions preceded scoring. No coefficients were fitted to the new recordings.

| Prediction | Mean RMSE (°/s) | Mean absolute error (°/s) | Both lower than zero on |
| --- | ---: | ---: | ---: |
| Zero turn | 182.456 | 100.609 | — |
| Original dynamic VNC | 180.554 | 100.608 | 3/7 |
| Thresholded VNC, primary | 181.044 | 100.050 | 7/7 |
| Thresholded static | 180.890 | 99.935 | 7/7 |
| Half-segment shift | 182.605 | 101.170 | 0/7 |

The primary change was −1.412°/s RMSE (−0.77%) and −0.559°/s MAE (−0.56%). The paired 95% bootstrap intervals were [−2.079, −0.841] and [−0.937, −0.209]°/s. Each animal contributes equally. The 1,442,800 scored time points at 100 Hz represent about four hours, with seven independent units for resampling (5,000 draws, seed 42). The two smallest MAE gains were 0.023 and 0.058°/s. The original cord retained lower RMSE. A simpler static method with the same threshold beat the primary on both means. The results provide little evidence for incremental value from recurrence.

**Method.** Preserve a 3 mV prominence, 3.5 ms minimum spacing and ±7 ms window in native 4 kHz voltage. Reset at each acquisition and uninterrupted valid stretch. Remove stimulation and its 0.5 s recovery margin, then omit 0.5 s of model history. Rates use 12.5 ms spike bins and Gaussian smoothing (25 ms standard deviation). Reverse raw right-positive yaw for the left DNa02 comparison using the existing ball scaling. This sign is inferred. No independent spike annotations were available on these electrodes.

For signed recurrent response x after adaptation and steady-state normalization, use sign(x) × max(|x| − 10, 0) before the existing saturation and 120 ms transport delay. The static control applies the same rule directly to adapted rates with a 160 ms delay. The shift control rolls the primary prediction by half each scored stretch. The software hashes all five prediction arrays per animal before loading the yaw variable. It assumes no activity change in unobserved channels. This is offline decoding with smoothed neural activity. It cannot establish online prediction or whole-body fidelity.

### Small turns

The earlier [Collie trials](https://doi.org/10.5281/zenodo.15474938) informed the fixed threshold. Below 10°/s of measured yaw the prior cord predicted 8.40°/s mean magnitude against 2.87°/s observed. A running baseline converts dips in a single neuron's firing into opposite turns even without evidence from the other side. The threshold suppresses these small changes in either direction. On the development data it lowered the predicted magnitude to 3.44°/s. Mean errors fell below zero-turn errors on both metrics, with both improving on 9 of 11 flies.

On the new recordings, predicted magnitude during small turns was already lower than observed (5.06 vs 7.55°/s). The error there was mainly directional. In a descriptive decomposition, wrong-way predictions or nonzero commands during stillness added 1.415°/s to overall MAE, versus 0.118°/s from same-direction overshoots beyond twice the actual turn. The threshold reduced these costs to 0.412 and 0.052°/s. Including helpful predictions, small turns still cost 0.373°/s relative to zero. Other turns saved 0.932°/s. The 10°/s behavioral cutoff is used only for diagnosis. The 10 Hz neural threshold is independent of measured yaw at prediction time.

### FlyGym joint feedback

The `steering-feedback` preset adds an assumed reflex to the previous `steering-dynamic` model. It uses the previous completed interval of each leg's tibia hinge motion. Absolute velocity v in rad/s sets a target multiplier of 1 − 0.4 × tanh(v / 30), smoothed over 30 ms from a starting gain of one. It scales that leg's motor output before left-right pooling and transport. The rule has no measured receptor tuning. The single-cell files lack joint measurements, so the real-fly benchmark does not apply this feedback. The soft threshold is a separate recording analysis. It stays off in both matched walks.

| FlyGym seed | Mean distance without feedback | With feedback |
| --- | ---: | ---: |
| 3 | 10.616 mm | 43.807 mm |
| 4 | 44.793 mm | 27.799 mm |
| Mean | 27.705 mm | 35.803 mm |

Same 30-second protocol and jump seed 11. Each jump is relative to current pose, so world trajectories can differ. Tracking worsened on average across just two seeds. The feedback remains opt-in.

### Reproduce the checks

The development laptop has the graph and recordings. On a new installation follow the graph setup above and fetch the additional single-cell files using this loop.

```sh
for n in 01 03 04 05 06 07 08; do
  backend/.venv/bin/python scripts/fetch_recording.py "rayshubskiy2025-a2_s_${n}.mat"
done
```

```sh
./scripts/start.sh --config steering-feedback --open
```

In Workbench select **Run simulation**, then **Pause**. In **Connectome → Live circuit**, inspect **Leg motor pools** and **Joint gain**. Under **Descending pathway** choose **Dynamic VNC · BANC** and **Apply parameters** to disable the feedback. Switching back initializes new gains. Use fresh runs for matched comparisons. Quit the server with **Quit** or Ctrl+C.

```sh
p=backend/.venv/bin/python
"$p" scripts/toolkit.py single-transfer
"$p" scripts/toolkit.py single-transfer --development
"$p" scripts/toolkit.py jump --preset steering-feedback --duration 30 --jump-seed 11 --set seed=3 --export-dir runs/compare
```

Repeat the jump with seed 4 and with `steering-dynamic` for both seeds. Average the `target_distance_mm` column over all 3,001 rows, including the initial row. Notebook can compare `seven-unseen` and `small-turns-development` under Reports. MCP clients can call `run_toolkit` with `single-transfer` and optionally `--development`. Preserve the distinction between cohorts.

## Timing controls and stance feedback

The fixed [motor study plan](MOTOR-PLAN.md) separates neural decoding, gain replay and walking performance. These tests answer different questions. No test retrains a model. Earlier DNa02 scores were known before the design. The new DNa01 files were unused at that point.

### Why the static control had an advantage

A 120 ms transport delay plus two nominal 20 ms time constants does not guarantee a 160 ms response. Direct paths, signed relays and discrete integration affect the delay. At 100 Hz the DNa02 impulse response has a signed first moment of about 12.25 ms. This puts the previous response near 132 ms. Increasing transport to 150 ms brings the first moment close to the static control. To keep computations causal each lag is rounded to the 10 ms recording clock.

The old decoder subtracts 10 Hz from response magnitude after the cord, with a floor at zero. The new decoder applies that threshold to the adapted input before propagation. Both use the previous 25 Hz saturation and assumed one degree per spike. The aligned control changes only transport. A first-order control matches the DNa02 response moment without a network. The recurrence control removes relay-to-relay edges and matches steady gain. See the reports for predicted-array hashes, per-animal errors, shifted predictions and 5,000 paired whole-fly bootstrap draws with seed 42.

| Cohort | Static RMSE / MAE | Old VNC | Align only | Threshold before VNC | Without recurrence |
| --- | ---: | ---: | ---: | ---: | ---: |
| 7 earlier single DNa02 | 180.890 / 99.935 | 181.044 / 100.050 | 180.893 / 99.936 | 180.882 / 99.919 | 180.882 / 99.918 |
| 11 earlier Collie DNa02 | 63.269 / 36.713 | 63.545 / 36.895 | 63.258 / 36.696 | 63.249 / 36.693 | 63.245 / 36.689 |
| 8 additional DNa01 | 105.378 / 57.366 | 105.487 / 57.351 | 105.487 / 57.351 | 105.371 / 57.381 | 105.370 / 57.383 |

All entries are degrees/s, equal weight per fly. Timing explains almost all of the old static advantage on DNa02. The remaining differences are small. Removing recurrence still slightly lowers DNa02 error. The measured signal already includes upstream smoothing and a single recorded neuron cannot identify the contribution of feedback loops in the animal.

### New DNa01 recordings

The additional [Rayshubskiy et al. files](https://doi.org/10.7910/DVN/0NCLP1) provide six single-channel and two bilateral recordings. Following the [authors' import convention](https://github.com/wilson-lab/rayshubskiy_elife_102230_secondary_analysis_code/blob/7e2895349266b5cc5fa1bf53ad56e8ecc6c842e8/import_preprocess_data.ipynb), A is treated as left and B as right where available. The yaw sign remains inferred. The historical DNa01 detector uses normalized prominence 5.75 at the native sample rate (4 kHz single, 10 kHz bilateral). Noise normalization uses each acquisition. Rate conversion and model history reset on valid stretches after masking stimulation and 500 ms of recovery. Skip the first 500 ms of each stretch. A missing right channel contributes zero change. Use left minus right against negative scaled raw yaw. Prediction arrays are hashed before loading any yaw.

The DNa01 kernel has a positive onset and negative tail. Its steady gain is only 0.120 relative to DNa02. Its signed first moment is unsuitable as a physical delay. The old output threshold therefore suppressed almost all predictions. The predeclared input threshold lowered RMSE on eight of eight animals against zero but raised mean MAE by 0.031°/s. Both measures improved on two of six single and two of two bilateral recordings. The two animals with bilateral data give little precision. There is no independent event annotation for these electrodes. All scores describe offline decoding.

### Walking and real joint replay

The original speed rule reduces gains even in swing and during common motion across all legs. The optional `steering-stance` preset computes each penalty as 0.4 × tanh(absolute tibia speed / 30 rad/s) for a contacting leg and zero otherwise. The target gain is one plus the six-leg mean penalty minus the local penalty. A 30 ms smoother updates each gain from the last completed 10 ms body interval. In the simulation contact is the existing threshold on MuJoCo leg forces. The six gains average one by construction. Unequal leg activities mean that net steering can still change. This engineering rule has no measured receptor parameters.

For an independent input check, replay three [NeuroMechFly walking recordings](https://github.com/NeLy-EPFL/NeuroMechFly/tree/6fdc6212bcf5b71fcd47bca119876c92092c2cd6/data/joint_tracking/walking). Use FTi_pitch in radians for each of six legs, sampled every 20 entries from the authors' [0.5 ms replay grid](https://github.com/NeLy-EPFL/NeuroMechFly/blob/6fdc6212bcf5b71fcd47bca119876c92092c2cd6/scripts/kinematic_replay/run_kinematic_replay). Match positive contact labels at 100 Hz from time zero. Trim to overlap, omit the first and last frames for ±1 frame sensitivity and initialize velocity on the first remaining frame. Score 596, 597 and 597 frames. Mean swing attenuation (positive part of one minus gain on non-contact legs) fell from 18.33% to 0.46%. The reduction held for a one-frame shift either way. This metric directly reflects what the rule was designed to suppress. Neither causal behavior nor simultaneous descending-neuron activity is available in these traces.

Simulate eight new seeds 5–12 with 10-second walks and target jumps every two seconds, jump seed 11. All three conditions retain the original 120 ms live pathway without the offline threshold. Average target distance over all 1,001 samples including the initial state. World targets can differ because jumps are relative to pose. Mean distance was 9.651 mm without feedback, 9.467 mm with original speed feedback and 9.589 mm with stance feedback. Stance beat speed on four of eight seeds. The paired difference was +0.122 mm with a descriptive 95% interval of −0.539 to +0.855 mm. Earlier 30-second seeds used a different duration and are excluded. Keep the new rule optional.

### Exploratory follow-up

The unilateral files lacked an electrode on the opposite side. Following inspection of the fixed scores, we tried replacing opposite-side predictions with zero in those files only. The bilateral predictions stay unchanged. This reduces DNa01 MAE to 57.3394°/s from the 57.3508°/s zero baseline, with RMSE 105.3874 versus 105.4874°/s. Both improve in five of eight flies, including the two bilateral cases. The descriptive MAE change interval spans zero (−0.060 to +0.045°/s). On the six single recordings alone the mean MAE still exceeds zero's error. The rule gives up predicting a direction, which is a serious limitation for a controller. It also raises DNa02 RMSE relative to the primary method. No fitted coefficients were introduced. This comparison needs new animals for confirmation. The original scores and hashes were preserved.

### Commands and provenance

The development laptop has the three neural cohorts, the walking files and the 24 exports cached. To try the live stance model use `./scripts/start.sh --config steering-stance --open`. Run and pause the fly. Open **Connectome → Live circuit → Leg motor pools** and switch **Descending pathway**. The timing and unilateral prediction rules apply only to the offline benchmark. Both original live pathways retain their previous settings.

```sh
p=backend/.venv/bin/python
for cohort in a1 a2 collie gait walks; do
  "$p" scripts/toolkit.py motor-study --cohort "$cohort"
done
```

Reports are available as `motor-a1`, `motor-a2`, `motor-collie`, `motor-gait` and `motor-walks`. Use the same arguments with MCP `run_toolkit`. To reproduce them on another installation, first follow the earlier BANC, DNa02 and Collie setup. Then retrieve the additional public files. The gait reader checks each digest and reads only numeric literals from the pinned formats without running serialized code.

```sh
for n in s_02 s_03 s_05 s_06 s_07 s_08 d_07 d_09; do
  backend/.venv/bin/python scripts/fetch_recording.py "rayshubskiy2025-a1_${n}.mat"
done
PYTHONPATH=backend/src backend/.venv/bin/python - <<'PY'
import json
from pathlib import Path
from digitalfly.data.downloads import download
folder = Path('.cache/gait')
folder.mkdir(exist_ok=True, parents=True)
for r in json.loads(Path('data/recordings/gait-downloads.json').read_text()):
    path = folder / r['name']
    if not path.exists():
        download(r['url'], path, r['bytes'], agent='connectarium-gait')
PY
```

For the matched walk comparison, run the following in a fresh checkout or keep the existing trial files. Each run uses a moving target. The interactive preset alone uses a stationary one.

```sh
for seed in 5 6 7 8 9 10 11 12; do
  for mode in dynamic feedback stance; do
    stem="runs/toolkit/stride-$mode-$seed"
    if ! test -f "$stem.json"; then
      backend/.venv/bin/python scripts/toolkit.py jump --preset "steering-$mode" \
        --duration 10 --jump-seed 11 --set seed="$seed" --export-dir runs/compare --out "$stem"
    fi
  done
done
backend/.venv/bin/python scripts/toolkit.py motor-study --cohort walks
```

## Simultaneous neural, leg and steering replay

[Chen, Hermans et al.](https://doi.org/10.1038/s41467-018-06857-z) recorded both DNa01 cells, camera images and spherical treadmill velocity together. We used the first chronological session from each of the four animals in [Ramdya's DNa01 archive](https://doi.org/10.7910/DVN/ITSOAQ). The [fixed comparison](SYNCHRONIZED-PLAN.md) was committed before reading yaw. No model weights or delays were fit. The 93,510 scored grid points cover 935.1 seconds. The independent units are four flies.

### What the replay measures

The reader checks the archived SHA-256 before opening images or HDF5 data. It follows the structural red channel's local maximum after spatial averaging in each registered cross section, then averages both image channels in the same ellipse. Centers and camera crops were selected from the images alone. An automated time series can still contain movement artifacts. The baseline uses a minimum 2.5 s window, as in the publication. The left and right ordering is inferred from Figure 5. The signed calcium contrast is a proxy for activity. It is sampled at 2.44–2.99 Hz and processed offline. Neither the one Hz per percentage point conversion nor the one degree per spike readout was calibrated here.

The 30 Hz side camera provides three strips above the ball. The fraction of the union of bright pixels (intensity above 160) that changed from the prior frame, divided by elapsed time, drives the same bounded speed inhibition used by the simulated cord. Both legs of each pair share one value. The six leg responses use the existing DNa01 BANC kernel. The delay, threshold, saturation and adaptation are unchanged from the timing study. The static control with motion gates each steady leg contribution separately. No measured foot contacts, independent bilateral joint angles or sensory nerve recordings are available here. This comparison cannot validate the stance pathway or establish causation.

We used the camera step and frame counters to align images. Host timestamps on optical flow were batched. After a first pass we [corrected the target clock](SYNCHRONIZED-CLOCK.md) by spreading samples uniformly between sensor endpoints, keeping all 84 predicted arrays fixed. Intra-session timing remains uncertain. The host timestamp results remain available as a separate sensitivity analysis. No live presets changed.

### Equal-fly errors

| Method | RMSE °/s | MAE °/s |
| --- | ---: | ---: |
| Static | 74.57154 | 49.73170 |
| Static with motion | 74.55584 | 49.71602 |
| Dynamic VNC | 74.55319 | 49.71937 |
| Dynamic VNC with motion | 74.54202 | 49.70659 |
| Dynamic with motion shifted half a trial | 74.54069 | 49.69149 |
| Dynamic with mean gain | 74.54620 | 49.69707 |
| Zero turn | 74.51372 | 49.59152 |

The primary model improved on both static errors in flies 1–3 and worsened both in fly 4. The mean reductions were 0.040% RMSE and 0.051% MAE. Both mean errors also fell relative to the static model with identical motion inputs. Halving and doubling the calcium conversion preserved the comparison with static. Reversing the sign flipped it.

Zero was better on both averages. Predicted turns averaged only 0.87°/s in absolute magnitude against 49.59°/s measured. The shifted control also beat synchronized feedback on both averages. The experiment provides little evidence for a benefit specific to correctly timed feedback. Substantial uncertainty remains about neural timing, amplitude and the feedback proxy. Further validation requires independent recordings with faster identified neural signals and joint tracking.

### Reproduce

Use the project environment with h5py (included with the optional NWB dependencies) and the previously built BANC graph. The tested installation already has the four archives. Elsewhere, fetch them once with the following commands.

```sh
p=backend/.venv/bin/python
for trial in 170516_fly1_1410 170516_fly2_1600 170523_fly3_1346 170523_fly4_1458; do
  "$p" scripts/fetch_recording.py "$trial.zip"
done
"$p" scripts/toolkit.py motor-study --cohort synchronized --out runs/toolkit/motor-synchronized
```

The CLI writes Markdown, a per-fly CSV and JSON with estimates, sensitivity checks, data hashes and sampling diagnostics. Use the same cohort with MCP `run_toolkit`. The report works with Notebook evidence. See [data and attribution](../data/recordings/LICENSE.md).

## DNa01 updates and movement confidence

Can the dynamic cord beat a zero-turn forecast on both metrics? The [frame study plan](FRAME-PLAN.md) separates the four previously examined trials from four new trials. We used session one to design the comparison and committed the rules before inspecting session two yaw. Both groups come from the same four flies in the [Ramdya archive](https://doi.org/10.7910/DVN/ITSOAQ). The second group tests transfer across sessions within those flies. It does not estimate generalization to new animals. No model weights, delays or thresholds were fitted to yaw.

### Why predictions were small

In the first sessions the mean absolute calcium contrast was 39.93 percentage points. The earlier decoder treated each point as one Hz, an assumption. The one-second adaptation reduced the mean absolute contrast to 16.59 and the 10-unit threshold reduced it to 8.71. The DNa01 pathway had only 0.120 of DNa02's steady gain. Summing the six leg responses left 1.09 in model units. Inhibition reduced that to 0.88 and saturation left 0.87°/s versus 49.59°/s measured. The 25°/s output limit by itself precludes matching the recorded mean absolute turn speed. These stages use the same time windows, including the motor delay.

Dividing the old inhibited response by the pathway's steady gain increased predicted magnitude to 5.71°/s but worsened RMSE to 75.126°/s and MAE to 50.840°/s. A stronger response also amplifies false turns.

### Why shifting inhibition helped

In the first sessions the average movement signal on a 0–1 scale was 0.159 at zero recorded yaw and 0.570 during turns of at least 10°/s. The old model inhibited itself most during movement. It thus allowed relatively strong false commands during stillness. The half-session shift reduced that cost from 0.0999 to 0.0867°/s of total MAE. This accounted for roughly 87% of the 0.0151°/s overall improvement. The error terms for opposite directions, overshoot and correct predictions are stored separately. Exact zero is a property of the processed yaw signal and need not imply a motionless animal.

### Fixed change

At each completed microscope update, compare the log of the right-to-left fluorescence ratio with the prior frame. Each side uses its own green-to-red ratio. Taking a difference cancels a fixed multiplicative bias without relying on a future baseline. Multiply by 100 as an approximate percent change, interpreted in assumed Hz. Drive the existing signed, recurrent six-pool response normalized to its DNa01 steady gain. Bound at 25°/s and weight by visible leg movement. The original speed transform is averaged over the three regions and smoothed over 30 ms. A new observation permits a 100 ms command, followed by zero until another update. The final readout delay remains 150 ms. The matched static control uses the same normalized input, saturation, motion, age cutoff and delay.

All zeros count in the scores. The recordings were registered offline and imaging regions located by inspection. After that preprocessing, the main rule only uses observations through 150 ms before each evaluation time. Shifted and retrospective controls access future observations and are excluded from claims of forecasting. Motion comes from one camera and does not measure sensory neurons or individual joint angles. The rule is experimental. No default or live controller changed.

### Running the comparison

With the existing BANC graph and HDF5 support, use the previous synchronized-study downloads for development and these additional files for the new test.

```sh
p=backend/.venv/bin/python
for trial in 170516_fly1_1415 170516_fly2_1605 170523_fly3_1351 170523_fly4_1503; do
  "$p" scripts/fetch_recording.py "$trial.zip"
done
for cohort in frame-development frame-test; do
  "$p" scripts/toolkit.py motor-study --cohort "$cohort" --out "runs/toolkit/$cohort"
done
```

The CLI and MCP `run_toolkit` expose the same options. Use Notebook evidence for the two report stems. The JSON includes prediction hashes, movement and magnitude diagnostics, paired changes, and target clock sensitivities. The CSV gives individual error components. The 95% intervals use paired resampling of four flies and should be treated as descriptive.

### Second-session result

The fixed decoder beat zero on both mean errors in the second sessions. Both errors improved for 3 of four flies. The model issued a nonzero prediction on 27.3% of the grid and averaged 1.16°/s in absolute magnitude, compared with 39.15°/s measured. The test scored 935.47 seconds. Changes from zero with descriptive 95% intervals in °/s were RMSE -0.19646 [-0.41824, -0.02722], MAE -0.04523 [-0.26888, +0.16228].

| Method | RMSE °/s | MAE °/s |
| --- | ---: | ---: |
| Zero | 62.03370 | 39.14821 |
| Static | 61.99583 | 39.29106 |
| VNC + motion | 61.99354 | 39.28846 |
| Old VNC + gain correction | 62.28160 | 40.35038 |
| Frame static + motion | 61.83777 | 39.08082 |
| Frame VNC + motion | 61.83724 | 39.10298 |
| Frame VNC + shifted motion | 61.88996 | 39.30754 |
| Frame VNC without motion | 61.92745 | 39.68186 |
| Frame VNC without cutoff | 61.60088 | 39.10041 |

The new rule reduced equal-fly RMSE by 0.317% and MAE by 0.116% versus zero. Removing fly 4 reversed the MAE result (+0.0587°/s). The paired MAE interval spans zero. The sign of both mean gains survived a ±100 ms target shift and 50 ms target averaging. Literal host timestamps reversed the MAE comparison. The matched static model had lower MAE than the recurrent model, with RMSE worse by only 0.00053°/s. Removing the cutoff produced lower average errors in these second sessions but improved both metrics in just one fly and lost on MAE in development. It was a secondary control.

The earlier inhibition rule incurred 0.1623°/s of total MAE at zero recorded yaw. Rotating the motion by half a trial reduced that term by 0.0185°/s, roughly 70% of the 0.0264°/s improvement. With the new movement gate the corresponding cost rose from 0.0944 to 0.2561°/s when shifted. This identifies a statistical reason for the old timing effect. It is not evidence of a biological feedback circuit.

On nonzero commands the mean absolute output was 4.23°/s against 38.44°/s measured over those windows. Recorded magnitudes exceeded the output cap in 45.4% of all windows. Beating a zero-turn comparator is a weak criterion. The model still substantially underestimates turn amplitude.

The first-session development result was 74.33306 / 49.51888°/s RMSE / MAE versus zero at 74.51372 / 49.59152. Only one fly improved on both and leaving that fly out reversed the average MAE advantage.

In an exploratory check on the second sessions, we rotated the motion signal by 1–99% within each trial and held the rest of the decoder fixed. Of those 99 rotations, 99 lowered MAE for the old inhibition rule and 0 for the new movement gate. For RMSE the counts were 49 and 0, respectively. The rotations are correlated and serve as diagnostics. No offset was selected. These data cannot establish a causal role for proprioceptors.

## Independent joint replay

We evaluated trial 001 from all five new animals in [Aymanns, Chen and Ramdya (2022)](https://doi.org/10.7554/eLife.81527), [Dataverse v1.0](https://doi.org/10.7910/DVN/QQMNQK). This is a different cohort and study from the Chen DNa01 sessions, with overlapping investigators. The recordings contain population fluorescence, tracked leg coordinates and ball rotation. The clock is the authors' aligned camera frame index at 100 Hz. Scoring uses 268,975 overlapping samples covering 2,689.75 seconds. The experimental units are five flies.

The [plan](JOINT-PLAN.md) was committed at `5e24e28`, the implementation and an input boundary note at `9dce3a8`, and [65 forecast hashes](JOINT-FORECASTS.json) at `546ce7c` before downloading any turn measurements. No parameters were fit on these flies. All animals enter the means with equal weight, including their quiet periods. The other trials of these animals remain unused.

### What changed

Six tracked claws estimate surface rotation from relative planar displacement and lever arms. This sets the physical scale without a regression on measured turning. On synthetic tests covering −250, 0, 120 and 360°/s with simultaneous translation, the angular estimator recovered the known speeds within 0.15°/s. Real claws can slip and the tracked poses have already been processed. Each femur–tibia speed contributes to a motion gate and modulates its corresponding motor pool. Contact is inferred from position and motion. There are no direct recordings of sensory neurons or ground forces.

A left–right population calcium change supplies a bounded neural term. The joint-derived command and neural term drive the normalized, data-derived BANC DNa02 pathway with assumed signs and kinetics. This proxy cannot identify DNa02 in the experimental images. The static control uses the exact steady response and the same input, delay and six gains. Only the dynamic version carries state between frames in the VNC. Both see previously processed signals, so the experiment evaluates offline replay. Joint tracking or calcium interpolation can incorporate neighboring samples.

### Fixed comparisons

| Predictor | RMSE °/s | MAE °/s | Mean absolute prediction °/s |
| --- | ---: | ---: | ---: |
| Zero turn | 80.052 | 42.513 | 0.000 |
| Static 150 ms | 85.059 | 45.384 | 22.519 |
| Dynamic 150 ms | 85.417 | 45.549 | 21.497 |
| Dynamic without relay recurrence | 85.420 | 45.549 | 21.452 |
| Joint input alone through the cord | 85.367 | 45.313 | 21.029 |
| Dynamic with a 25°/s soft cap | 79.265 | 42.492 | 8.232 |
| Static 60 ms | 60.132 | 32.325 | 22.523 |
| Dynamic 60 ms | 61.955 | 33.247 | 21.500 |

The primary 150 ms decoder lost on both errors against both controls. The paired excess over static was 0.358°/s RMSE and 0.165°/s MAE. Descriptive 95% intervals from 5,000 whole-fly resamples were [0.017, 0.699] and [0.050, 0.271]. Only fly 4 improved on both metrics against both controls. Leaving out any one fly preserves both aggregate losses. Removing the neural term improved both means slightly. Removing recurrent relay edges while matching the six steady gains changed each mean error by less than 0.004°/s.

The 60 ms comparison was specified as secondary. It leaves 10 ms between the last decoder input and the start of a centered 100 ms target window, compared with 100 ms in the primary test. At this shorter horizon, dynamic improved RMSE by 22.61% and MAE by 21.80% relative to zero, in the same direction for all five flies. Static performed better on both measures in all five. The mean absolute observed speed was 42.513°/s. Matching amplitude alone is insufficient when direction is unreliable.

### Exploratory timing check

We shifted the saved 60 ms prediction arrays later by 0–14 frames without fitting. Across the same five animals, mean within-fly Pearson correlation between the dynamic output and measured turn fell from 0.639 at 60 ms to 0.150 at 150 ms. The wrong-direction contribution to MAE relative to zero grew from 3.464 to 8.870°/s. A matched static 25°/s soft cap gave 78.827 / 42.313°/s at 150 ms, ahead of the capped dynamic control. At 170–200 ms the uncapped dynamic model beat static on both means, but both were worse than zero. No timing or cap setting in this check met all four comparisons. The control inferences describe these replays only.

### Run locally

The tested checkout has the pinned BANC graph and all 25 study files. To prepare another installation, first build the [dynamic cord](#dynamic-cord-and-frozen-transfer), then fetch the trial files with the recording fetcher. Raw downloads total 1,927,643,042 bytes.

```sh
p=backend/.venv/bin/python
for name in $("$p" -c 'import json; print(*(r["name"] for r in json.load(open("data/recordings/downloads.json")) if r["name"].startswith("aymanns2022-")))'); do
    "$p" scripts/fetch_recording.py "$name" || break
done
"$p" scripts/toolkit.py motor-study --cohort joint-test --out runs/toolkit/joint-test
```

The JSON report contains per-fly results, prediction hashes, target hashes, paired intervals and leave-one-out changes. Compare `predictions_sha256` to `hashes` in the committed forecast record on the same numeric stack. Different numeric libraries can change floating-point rounding. The CSV includes all 65 rows. The Notebook reads 26 error metrics. The command is also available through `run_toolkit` using the same cohort.

## Sensory pathways and gait phase at 150 ms

### Question and evidence

Does a gait-dependent VNC lower both mean errors against its own steady counterpart and zero turn? The dynamic model beat matched static on both errors in all nine initial animals and all five follow-up animals. It missed the zero-turn MAE comparison in both cohorts. See the [first plan](PHASE-PLAN.md) and [follow-up plan](AGREEMENT-PLAN.md).

We evaluated 87 trials and 623,723 overlapping windows covering about 5.93 hours from [Chen et al.](https://doi.org/10.1038/s41593-023-01281-z), [Dataverse v1.0](https://doi.org/10.7910/DVN/MR7CH8). These are different animals from all earlier steering tests. The two samples come from the same study. Each line represents a single animal with a different pair of ascending regions. There is no replication within a line. Source files mix predictors and labels. We selected only time, identity, pose and fluorescence columns before [locking 754 forecasts](PHASE-FORECASTS.json) at commit `3816b74`. No outcomes entered parameter estimation. The nine-animal results then motivated a rule requiring agreement between the original prediction and the guarded neural direction. We [locked 435 follow-up forecasts](AGREEMENT-FORECASTS.json) at `75f0262` before reading those five animals' yaw.

### Model

The [BANC v888 derivative](../data/banc/LICENSE.md) contains 245 annotated femoral chordotonal afferents reaching existing relays or motor neurons via 744 connections of at least five contacts. There are two inputs per leg. Claw position is represented by absolute excursion from a 250 ms running center. Hook movement uses rectified angular velocity. Excursion and signed speed supply a phase-plane estimate assuming an 8 Hz reference. The phase modulates transmission and an additional 20–60 ms motor state. These are assumed transformations of joint angles. Sensory action potentials, stance and force were not observed.

The motor pools receive 75% normalized sensory-network output and 25% proximal movement. Contact fractions drive the signed graph with 20 ms cellular kinetics and 180 Hz integration. The rightward command increases with left relative to right leg activity, with 25°/s saturation. Middle and hind movement and a guarded 100 ms difference of paired ascending fluorescence set confidence. The primary static control has identical sensory features, phase, gating and steady gain. It removes cord and motor memory. Separate controls remove one mechanism at a time. See [phase.py](../backend/src/digitalfly/phase.py) and [afferents.py](../backend/src/digitalfly/afferents.py).

Each forecast uses a 100 ms target window starting 100 ms after the input. At 30 Hz it covers frames i+3 through i+5. SS36118 was recorded at 20 Hz and covers i+2 and i+3. This clock exception was detected on timestamps before scoring. Source tracking and calcium interpolation are offline operations. Consecutive windows overlap. We pool by fly and resample whole flies, with each fly weighted equally.

### Results

| Cohort and model | RMSE °/s | MAE °/s | Mean absolute output °/s |
| --- | ---: | ---: | ---: |
| Nine · zero | 54.67236 | 29.85959 | 0 |
| Nine · static | 54.69823 | 29.94609 | 1.31869 |
| Nine · dynamic | 54.62927 | 29.88578 | 0.99253 |
| Five · zero | 55.75027 | 30.89990 | 0 |
| Five · static with agreement | 55.77059 | 30.92302 | 0.67461 |
| Five · dynamic with agreement | 55.74390 | 30.90195 | 0.51639 |
| Five · original dynamic | 55.73000 | 30.90859 | 1.03565 |

In the initial cohort, dynamic minus static was −0.06895°/s RMSE and −0.06031°/s MAE. The descriptive paired 95% intervals were [−0.08938, −0.05115] and [−0.08182, −0.04124]. The corresponding differences against zero were −0.04309 [−0.09869, +0.01131] and +0.02619 [−0.01213, +0.06778]. Only two of nine improved both against zero. Among the three published examples both errors improved in all three versus static and none versus zero. On the full nine, absolute error contributions relative to zero were +0.04906°/s below 10°/s and −0.02287°/s on larger turns.

In the follow-up, dynamic minus gated static was −0.02669°/s RMSE and −0.02107°/s MAE. The corresponding differences against zero were −0.00637 [−0.02253, +0.01171] and +0.00205 [−0.00410, +0.00795]. One of five improved both against zero. Relative to the original dynamic model on these same animals, agreement improved MAE by 0.00664°/s and worsened RMSE by 0.01390°/s. One camera frame earlier, the means beat both comparators. That sensitivity check evaluates 100 or 116.7 ms. A leave-one-out reversal of the MAE sign on omitting SS46233 further limits the conclusion.

### What accounts for the changes?

- Removing the sensory projection or motor memory made both errors worse in every new fly. Removing phase worsened both means in each cohort. Replacing the recurrent network with one without relay recurrence changed each mean error by less than 0.0001°/s. Much of the gain against static comes from motor persistence. In a retrospective check, scaling the static commands to match each fly's average absolute dynamic output still left static behind on both means in both groups.
- The neural-only sign was correct on average for 53.4% and 50.0% of windows with a turn of at least 30°/s after 100 ms below 10°/s. This post-outcome subgroup contains 10,385 and 4,635 overlapping windows. These are not independent events. Treating the second region as right is a hypothesis. Paired imaging of ascending cells does not identify an upcoming motor command.
- In the five-animal cohort the half-trial-shifted neural direction gate beat both baselines. A further 99 circular offsets of 1–99% within each trial beat the aligned gate on both errors in 32 cases. Such offsets use future information. This finding weakens any interpretation of the gate as specific to correct neural timing.
- In separate **development** data, four previously inspected bilateral DNa02 recordings gave dynamic 148.17710 / 81.62380, steady 148.23880 / 81.65533 and zero 148.69407 / 81.89376°/s for RMSE / MAE. Both differences favored dynamic in all four animals. This comparison uses offline smoothed spike rates and lacks leg inputs. It does not validate the new sensory circuit. [Yang et al.](https://doi.org/10.1016/j.cell.2024.08.033) report data available by request. The public code release alone does not supply an independent identified descending-neuron test with tracked legs.

### Reproduction

The development checkout has the verified source files, the cord and the afferent graph. Use these commands there.

```sh
p=backend/.venv/bin/python
for cohort in phase-test phase-agreement phase-identified; do
  "$p" scripts/toolkit.py motor-study --cohort "$cohort" --out "runs/toolkit/$cohort"
done
```

For a clean installation, build the [original BANC graph](#dynamic-cord-and-frozen-transfer) first. Run `PYTHONPATH=backend/src backend/.venv/bin/python -m digitalfly.afferents` with the existing optional data dependencies. Fetch the fourteen `chen2023-` files listed in the phase and agreement protocols and the four `rayshubskiy2025-a2_d_` files in [the manifest](../data/recordings/downloads.json) using `scripts/fetch_recording.py`. The fourteen new CSVs occupy 1,261,988,755 bytes. All model changes are confined to offline replays. Previous results and live defaults are unchanged.

## Muscle and neural forecasts

[Design](MUSCLE-PLAN.md) · [Locked arrays by hash](MUSCLE-FORECASTS.json) · [Recording manifest](../data/recordings/downloads.json)

We tested the remaining eleven paired lines in the Chen et al. matrix, using all 93 trials. Each line contributed a distinct animal. The 685,131 overlapping windows cover roughly 6.4 hours of recordings at 30 Hz. The independent unit is a fly. This is a within-study test on previously unused animals. The recorded calcium is ascending. An independent study with simultaneous identified descending activity, tracked legs and yaw is still needed. [Yang et al.](https://doi.org/10.1016/j.cell.2024.08.033) make their data available by request.

The [protocol](MUSCLE-PLAN.md) was committed in `7e9eb5a`, code in `ce47746`, recording hashes in `1eff335` and 1,581 forecast hashes in `bae4deb` before the yaw pass. All 17 series per trial are included, even zero and the noncausal timing control. Model settings were fixed without training. The original nine animals had informed the choice of foreleg asymmetry. These 11 animals now count as development data for any new design.

### Mechanism

- The existing 245 sensory cells and 744 BANC edges feed 305 relays and 363 motor cells. Relay output signs follow the existing transmitter assumptions. There are 1,941 positive and 2,339 negative matrix entries. We treat GABA and glutamate as inhibitory. The positive-only control removes negative relay outputs and repeats the per-class normalization. Hook input falls with smoothed movement, up to 60% suppression. Claw input remains. This is an assumed functional gate inspired by [Dallmann et al.](https://doi.org/10.1038/s41586-025-09554-2). It does not identify individual presynaptic interneurons.
- The predictor extrapolates fluorescence contrast from 100 ms ago with a damped slope. Its magnitude relative to an adapting center modulates confidence. It supplies no turn sign. The separate calcium test compares projected and last visible contrast against an interpolated sample 150 ms in the future. This measures a different quantity from yaw.
- Each leg has a flexor and extensor. Tibia velocity allocates motor recruitment. Activation relaxes over 35 ms. A bell-shaped force-length curve and a bounded shortening/lengthening relation modulate an assumed 30 µN peak force. The effective model rectifies both phases of pull, with a 0.03 mm moment arm, a 0.6 mm tibia and a 1.2 mm lateral reach. Middle and hind activity load a nominal 0.5 µN mm s/rad drag. An 80 ms filter averages propulsive torque across phases. This approximates gait-averaged traction. Individual foot contacts, muscle forces, body inertia and substrate slip are unresolved.
- Confidence also uses middle and hind movement and the consistency of foreleg speed asymmetry over 125 ms. Static retains the same inputs, confidence, mechanics and torque filter, with a steady cord and instantaneous recruitment. Only the dynamic arm adds cord and activation transients. Both use the same preprocessed angles.

### Results at 150 ms

Average per-fly errors and absolute speeds in degrees/s. Observed mean magnitude was 32.35275 and the mean of individual 90th percentiles was 105.06824. Predictions reached only 3.44% and 3.50% respectively. Both the joint error and magnitude criteria failed.

| Method | RMSE | MAE | Mean absolute prediction |
| --- | ---: | ---: | ---: |
| Zero | 64.55903 | 32.35275 | 0 |
| Static muscle | 64.49613 | 32.45074 | 1.06492 |
| Muscle VNC | 64.49877 | 32.49067 | 1.11138 |
| Previous static | 64.58314 | 32.50743 | 1.33093 |
| Previous phase | 64.51363 | 32.45759 | 1.02358 |
| Steady cord with memory | 64.48802 | 32.48479 | 1.11956 |
| Unattenuated mechanics | 65.14968 | 34.69704 | 6.90578 |

Dynamic minus matched static was +0.00264 RMSE and +0.03993 MAE. Descriptive paired 95% bootstrap intervals were [−0.02605, +0.02639] and [−0.00515, +0.11500]. Dynamic minus zero was −0.06027 [−0.16604, +0.02119] and +0.13792 [−0.02976, +0.41753]. Dynamic lowered both errors for three flies against matched static, four against zero and eight against previous static. The primary criterion also failed after each single-fly omission and at both one-frame offsets.

Suppressing hooks lowered MAE but increased RMSE. Removing inhibitory relay outputs worsened each mean by less than 0.003°/s. Recurrence changed each by less than 0.0001°/s. Projected fluorescence was worse than holding the last observation, with RMSE 18.7814 versus 17.4009 and MAE 13.5498 versus 12.8503 in source units. Holding calcium instead changed turning RMSE by +0.00027 and MAE by −0.00418. The shifted, noncausal confidence signal differed from aligned by only +0.00314 and +0.00061. This is weak evidence for any useful timing information.

### Where errors arise

- Relative to zero, turns under 10°/s contributed +0.19060 to MAE. Larger turns contributed −0.05268. Exact zeros alone contributed +0.12787. Average sign agreement on turns of at least 30°/s was 51.44% and after quiet periods it was 52.76%. This uses the average of within-fly proportions.
- **Exploratory timing check.** Mean correlation with yaw fell from 0.189 in the preceding 100 ms to 0.117 over the next 100 ms and 0.046 in the target window. The movement estimate tracks recent motion more closely than future changes.
- **Exploratory quality check.** In MAN trial 7, the right foreleg tibia changed by over one radian between 42.3% of consecutive samples. The next highest fraction for any leg in another trial was 5.9%. This suggests a pose issue. The original analysis retains every trial. Omitting only this trial retrospectively gave dynamic 64.83033 / 32.52659, static 64.82982 / 32.52495 and zero 64.90970 / 32.52667. The tiny MAE difference against zero provides no independent validation.
- **Exploratory gain bound.** Raw mechanics averaged only 6.91°/s. Confidence reduced that to 1.11. Matching both minimum magnitude criteria with a common positive multiplier would require at least 23.2884 times the dynamic output. At this lower bound RMSE is 87.48 and MAE is 45.76. Both errors are convex in gain because they average norms of affine residuals. Each is already higher than at zero gain, so every larger multiplier also loses. Even the raw mechanical estimate requires at least 4.4767 times its amplitude, with errors of 80.26 and 49.13 there. This rules out a global rescaling of these traces as a solution. It leaves changes in direction and timing open.

### Reproduce

Use the existing BANC graph and afferents as above. From a fresh prepared checkout download the eleven additional CC0 files (1,634,360,529 bytes). The local research checkout already has verified copies.

```bash
p=backend/.venv/bin/python
for line in MAN R36G04 R70H06 R85A11 SS28596 SS29579 SS40619 SS42740 SS42749 SS45363 SS49172; do
  "$p" scripts/fetch_recording.py "chen2023-$line.csv"
done
"$p" scripts/toolkit.py motor-study --cohort muscle-test --out runs/toolkit/muscle-test
```

The CLI reproduces the locked comparisons. The additional timing, trial omission and gain calculations live in the accompanying research archive. No active simulation settings or existing cohort definitions changed.

## Contact, ground transfer and neural controls

1. [Steering from contact and recovery](FOOTHOLD.md) tested 26 unused treadmill flies and five new sessions. Compare locked errors with the independent contact check, the global gain bound and the separate prediction-range diagnostic.
2. [Free walking](OVERGROUND.md) tested 53 running flies, then a speed-dependent hypothesis in 13 pairs and one stair example. Recent motion and future turning behave differently.
3. [Stride and course correction](STRIDE.md) tested archived HS recordings, phase contrasts, naturally occurring movement between events and a response threshold sensitivity. These visual interneurons differ from the simulated descending routes.
4. [Speed in wind tunnels](PERSISTENCE.md) and [turn direction](DIRECTION.md) use different empty-driver recordings to separate kinematic persistence from a leg-based simulation.
5. [Signed paths](KINETICS.md) test time steps, transmitter signs and compressed motor filters. [Leg speed transfer](TAPER.md) checks the same change of speed gain against constant shrinkage in four known cohorts.
6. [Group videos](SOCIAL.md) test the wind-tunnel pattern on two FlyMABe splits. A [travel consistency check](CONSISTENCY.md) in 33 separate videos improved both mean errors against matched static and zero. Measured motion was stronger. The predicted mean turn size was 3.62% of observed.
7. [Walking voltage](VOLTAGE.md) separates the effect of matching movement from the predictive value of voltage and thresholded events.
8. [Native clocks](NATIVE.md) test 15 later sessions from five flies. [Turn size limits](MAGNITUDE.md) bound the benefit of monotone rescaling across six recorded groups.
9. [Quiet periods](QUIET.md) test when neural changes help in two preparations. [Optical controls](SEROTONIN.md) compare activity, red fluorescence and motion in 37 other recordings.
10. [The arena comparison](SCENE.md) asks how much of a forecast comes from location, movement, or a simulated leg filter in 69 further videos.
11. [Treadmill transfer](BALL.md) tests the arena uncertainty rule using ball yaw in nine other flies.
12. [Local replay commands](USAGE.md#turning-and-neural-recordings) include data verification and agent access through MCP.
