# Predicting steering from feet at 150 ms

A pose-only model cleared both mean error thresholds on **26 previously unused flies**. Most of the improvement came from the movement estimate. The dynamic circuit contributed little beyond its matched static version. The forecasts remained too small. A separate session replay did not reproduce the static comparison on both metrics.

## What changed

The [earlier muscle study](STEERING.md#muscle-and-neural-forecasts) recovered only a small part of the turning magnitude. We revisited the geometry using 25 already inspected [Chen et al. animals](https://doi.org/10.7910/DVN/MR7CH8). This exploratory development affected cue selection and timing. No forecast coefficients were fit to the new animals. We did not use measured fluorescence, motion labels or the ball signal as inputs to the model.

1. Estimate the six foot positions using seven angles per leg, or use the authors' measured 3D poses when available. Downweight elevated and forward-moving feet. Subtract common translation across supports before measuring apparent ground rotation.
2. Add two signals from the front legs. The first describes lateral motion relative to each leg's elevation. The second measures the lateral displacement of the two feet relative to a trailing center. Movement of middle and hind legs and abrupt knee changes affect confidence. No trials are discarded based on prediction errors.
3. The static version applies an assumed 120 ms persistence timescale to this command. The dynamic version adds the signed impulse response of the existing BANC leg graph, mixing the DNa02 and DNa01 routes 2 to 1, with 12 ms activation. Both routes have unit steady gain. These are simulated pathways with engineered inputs. This experiment does not identify descending activity or prove a recurrent mechanism.

The [local plan](FOOTHOLD-PLAN.md) specifies coordinates, assumptions and the statistical tests. The [new-fly hashes](FOOTHOLD-FORECASTS.json) were committed at `466f6e5` before decoding yaw. The [session hashes](SESSION-FORECASTS.json) were committed at `11ee4a7` before downloading those FicTrac files. The original recordings were processed offline. Prefix tests establish causality of our own calculations only. The shifted control is intentionally noncausal.

## Results

The target is mean angular speed in the interval 100–200 ms after the prediction time. Errors and absolute speeds are in degrees per second. Each fly gets one vote after pooling all its valid windows. The 26 new animals contributed 165 trials, 11.29 hours and 1,208,282 overlapping windows. All 51 Chen files are now used. Trial 002 from [Aymanns et al.](https://doi.org/10.7910/DVN/QQMNQK) contributed 268,900 windows from the same five flies that supplied earlier trial 001. This second study tests session transfer. Its animals are separate from Chen and familiar from prior work.

| Input and model | Chen RMSE | Chen MAE | Aymanns RMSE | Aymanns MAE |
| --- | ---: | ---: | ---: | ---: |
| Zero | 59.70011 | 30.66735 | 79.29434 | 40.68085 |
| Static contact | 57.22112 | 29.60018 | 75.77841 | 39.43443 |
| Dynamic contact | 57.18827 | 29.55764 | 75.98641 | 39.38566 |
| Remove recurrence | 57.18562 | 29.55806 | 75.97743 | 39.38382 |
| Rotate predictions by half a trial | 61.10644 | 33.68100 | 81.7990 | 46.3169 |
| Decayed measured yaw, privileged behavior | 56.86148 | 29.55504 | 80.4797 | 41.5508 |

The dynamic model beat zero by 4.21% RMSE and 3.62% MAE in Chen, with both errors improving for 24 of 26 flies. The paired mean differences were −2.51185 [−3.17261, −1.88006] and −1.10971 [−1.50631, −0.74143]. These are descriptive 95% intervals from 5,000 whole-fly resamples. The separate one-sided sign tests, Holm adjusted over four endpoints, gave p = 0.00000161 and 0.0000157.

Against static, mean differences were −0.03285 [−0.07665, +0.00282] and −0.04255 [−0.07894, −0.01447]. The direction of both mean differences survived removing any one fly. Only 11/26 flies improved on both. Adjusted sign-test p values were 0.837 and 0.0755. A reduction in the mean does not imply a consistent advantage. Four of five repeat sessions improved on both errors versus zero, and two of five versus static. The mean RMSE rose by 0.20800 compared with static. Both datasets show that removing recurrence leaves the numbers nearly unchanged.

The two primary comparisons used the same scoring windows within each study. A change of one camera frame in either direction preserved the mean pattern. Adding another 100 ms of delay erased the advantage over zero. Overlap and upstream processing preclude treating individual frames as independent validation.

## Where the model fails

| Measurement | Chen | Aymanns |
| --- | ---: | ---: |
| Current support estimate / observed mean absolute speed, preceding 100 ms | 24.73 / 30.67 | 38.48 / 40.68 |
| Current reconstruction correlation | 0.827 | 0.973 |
| Forecast mean magnitude as a fraction of measured | 21.8% | 25.6% |
| Forecast 90th percentile as a fraction of measured | 20.4% | 25.4% |
| Direction correct on turns ≥30°/s | 65.8% | 61.6% |
| Direction correct on those turns after a quiet interval | 55.8% | 61.0% |

The Chen MAE cost relative to zero on speeds below 10°/s was +0.6862°/s. The contribution on the remaining windows was −1.7960°/s. Both denominators include all windows. Current motion is recoverable, while anticipating onset is difficult.

The following diagnostics were designed **after** scoring the primary experiments. They do not modify the frozen verdict.

- The 80–125% target applies to mean absolute speed and the mean of fly-specific 90th percentiles. The smallest allowed gains are 3.9272 for Chen and 3.1459 for Aymanns. Errors at those gains are 66.3398 / 35.9419 and 87.6824 / 46.4022. Each metric averages norms of affine residuals and is convex in gain. Both are already worse than zero and increasing at the lower endpoint. A larger global multiplier cannot fix these traces.
- The response to a held command assigns 87.4% of the steady output to the first 30 Hz frame, versus 28.4% at 100 Hz. Keeping all Aymanns poses and targets fixed and updating the command every three frames gave 75.72442 / 39.33831. Every starting phase was interleaved. This is a timing sensitivity, selected from several rates on the same data. It does not establish a preferred biological update frequency.
- A two-sample filter matched to the first dynamic coefficient reached 57.20989 / 29.56392 in Chen. Both this and the recurrence control temper the case for a circuit-specific effect.
- The JSON `retrospective` field includes per-fly results for the common-window horizon sweep. At 50, 150 and 250 ms the mean Chen correlations were approximately 0.582, 0.289 and 0.079. The common-window subset is slightly smaller than the primary set.

## Independent check of contact estimation

In three previously inspected [NeuroMechFly examples](https://github.com/NeLy-EPFL/NeuroMechFly/tree/6fdc6212bcf5b71fcd47bca119876c92092c2cd6/data/joint_tracking/walking) the continuous weight separated labeled stance from swing with mean within-leg AUROC 0.972, compared with 0.914 for low height, 0.935 for rearward speed and 0.460 after a half-trial shift. All 18 legs qualified. At offsets of −10 and +10 ms the values were 0.839 and 0.875. The [support check](SUPPORT-PLAN.md) tests ranking of contact likelihood on three examples. It cannot validate ground force, a turning prediction or a general mechanism.

## Reproduce locally

The contact experiments require the [cached BANC graph](STEERING.md#dynamic-cord-and-frozen-transfer). The annotation check only needs the six gait files. On a prepared checkout run the following from the repository root. On a fresh machine omit `--offline` to retrieve the individually checked recordings. Use `--list` to see the size of each cohort.

```bash
p=backend/.venv/bin/python
for cohort in contact-test contact-session gait-contact; do
  "$p" scripts/fetch_recording.py --cohort "$cohort" --offline
  "$p" scripts/toolkit.py motor-study --cohort "$cohort" --out "runs/toolkit/$cohort"
done
```

Each command writes Markdown, JSON and a recording-level or leg-level CSV. The Notebook can compare the reports. See the [HS recording experiments](STRIDE.md) for a separate question about measured neural signals.
