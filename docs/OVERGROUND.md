# Can the legs predict a turn off the treadmill?

> **Correction · 21 December 2026.** On the 53 runners, the direct pathway alone had lower MAE. In the 13 courtship pairs it had lower RMSE and MAE. The dynamic-versus-static comparisons do not establish that the detailed wiring helps. [Audit and controls](FORECAST-AUDIT.md)

**The model reconstructed recent turning accurately in freely running flies. At 150 ms, predicting zero beat it.** A rule that attenuates the forecast during fast walking helped in a separate test on pairs, but its mean absolute error still exceeded zero’s. No forecast parameters were fit on either test group.

## Recordings and comparisons

We used the curated archives accompanying [Ispizua et al., Whole-body 3D kinematics of freely behaving Drosophila](https://doi.org/10.64898/2026.05.03.722293), a preprint. See the authors’ [data folder](https://drive.google.com/drive/folders/1flBiyFmJYWPA6EIN4Xoh_2Lc5VT2_AoV?usp=sharing) and [processing conventions](https://github.com/elliottabe/3d_tracking_dataset/tree/d346fcc50bc67e41ef57f98a44c0f53bebb2ab8f). These are offline, curated camera measurements. No neural signals, force measurements or motion labels entered these forecasts. We cannot exclude temporal smoothing by the original pose tracker. The joint locations and the steering endpoint come from the same cameras.

For each frame, express the feet in the fly’s own frame of reference and compute knee angles. Average eight frames at a time, from 800 to 100 Hz. The [contact model](FOOTHOLD.md) takes these 3D tips and angles. It infers support and compensates for common translation. Its assumed descending drive, signed BANC impulse responses and activation lag are unchanged. Forecasts reset between bouts. We warm up for 100 ms because many bouts are short. We compute the target separately, from the scutellum-to-antenna axis, in the 100–200 ms interval after each cutoff. Wrapping a turn through ±180° does not change its sign.

Before scoring each cohort, the plan, source checksums, hashes of all forecast arrays and clock indices were saved in local git. The target reader verifies those hashes. The first freeze was [running](OVERGROUND-FORECASTS.json) at `058c1bf`. The second was [pairs and stairs](TRAVEL-FORECASTS.json) at `e5fea68`. This is a local order of operations, without external preregistration. Analyses after viewing the initial outcomes are identified below.

Errors are in °/s. Every fly or pair contributes one value per method after pooling its windows. Differences subtract the reference. Intervals resample whole units. One-sided exact sign tests use non-ties with Holm adjustment over the four primary comparisons in each cohort. The error criterion requires lower mean RMSE **and** MAE than both zero and the matched static model. The separate scale criterion requires both the mean absolute prediction and the average within-unit 90th percentile to be 80–125% of the measured values.

## Transfer to 53 running flies

The [running protocol](OVERGROUND-PLAN.md) retained 1,180 of 2,213 bouts with complete history and outcome, or 20,779 overlapping windows. All 53 flies contributed. These are newly tested animals from another laboratory.

| Method | RMSE | MAE | Mean absolute forecast |
| --- | ---: | ---: | ---: |
| Zero | 122.78763 | 82.43205 | 0.00 |
| Matched static | 129.18334 | 94.38952 | 37.07 |
| Dynamic | 127.36707 | 93.00544 | 34.17 |
| One-pole smoothing | 127.13036 | 92.60476 | 32.94 |
| Dynamic, one update in three | 128.14904 | 93.61344 | 35.69 |
| Decayed measured recent yaw | 123.43564 | 86.86708 | 22.78 |

Dynamic improved both errors in 40/53 flies versus static and 5/53 versus zero. Differences against zero were +4.579 [1.871, 7.280] for RMSE and +10.573 [7.377, 13.625] for MAE. Both error and scale criteria failed. Dynamic forecasts reached 41.5% of the mean absolute measurement and 32.2% of its 90th percentile. A single smoothing filter produced slightly smaller errors than the full circuit. The difference from static alone cannot identify a circuit mechanism.

- Recent support rotation reconstructed preceding yaw with mean correlation 0.965. Its two magnitude ratios were 87.6% and 85.4%. The dynamic forecast correlated only 0.056 with future yaw.
- Using the wing bases as a second axis, averaging the heading endpoints, limiting the data to unchanged source spans, requiring 200 ms of history or dropping sparsely observed flies all retained the loss against zero. Assuming flat ground also failed.
- At 50 ms the dynamic RMSE beat zero, while MAE still lost by 0.434°/s. At 250 ms both errors were worse. The one-in-three update that looked promising on the tethered sessions did not rescue transfer.

### Exploratory speed analysis

After scoring, we used displacement of the midpoint of the wing bases over the previous 100 ms to measure travel speed independently of the support estimate. Within each fly we compared the slowest and fastest thirds. Each extreme required at least 30 windows from at least three bouts. 42 flies qualified.

| Mean within fly | Slow | Fast | Fast minus slow, 95% interval |
| --- | ---: | ---: | ---: |
| Speed (mm/s) | 7.22 | 21.68 | +14.46 [13.36, 15.59] |
| Absolute future yaw (°/s) | 84.24 | 84.29 | +0.05 [−13.57, 13.22] |
| Reconstruction r | 0.982 | 0.979 | −0.003 [−0.009, 0.004] |
| Recent versus future yaw r | 0.290 | −0.065 | −0.355 [−0.453, −0.258] |
| Dynamic versus future yaw r | 0.275 | −0.061 | −0.336 [−0.431, −0.240] |
| Excess dynamic MAE versus zero (°/s) | +0.99 | +20.79 | +19.80 [15.77, 23.82] |

The recent-to-future correlation decreased in 37/42 flies. Tracking of recent yaw remained strong in both groups, so a loss of tracking quality alone is a poor explanation. Speed, bout selection, gait, context and camera processing can all covary. This comparison cannot establish that speed causes the change.

We explored several timing and speed functions before choosing the [travel protocol](TRAVEL-PLAN.md). The final rule estimates forward speed `v` in mm/s from the same supporting feet after compensating for rotation. It multiplies both static and dynamic estimates by `max(0, 1 − 0.15 × max(v, 0) / 1.5)`. The 1.5 mm reach is assumed. In running flies estimated forward speed correlated 0.968 on average with measured displacement speed. The rule set the output to zero in an average 59.7% of windows. Dynamic RMSE and MAE fell to 120.735 and 81.083. Its mean absolute output fell to just 5.51°/s. These are **development results** obtained after inspecting the running flies.

## Test on new paired recordings

The archive has 26 identities in 13 courtship pairs. The paper describes 11 pairs in its analysis. Here the full released set contributes, with no claim of an identical selection. We removed overlapping prefixes, checked geometry and required upright posture over the preceding 88 source frames. Of 369 tracks, 305 contributed 19,311 windows. Pair members share time and environment, so the pair is the unit. This is a separate behavior in the same laboratory.

| Method | RMSE | MAE | Mean absolute forecast |
| --- | ---: | ---: | ---: |
| Zero | 68.66790 | 40.77327 | 0.00 |
| Original static | 72.51162 | 44.40329 | 15.62 |
| Original dynamic | 70.89225 | 42.89458 | 12.73 |
| Static with travel rule | 69.00957 | 41.41236 | 7.49 |
| Dynamic with travel rule | 68.47552 | 40.88014 | 5.90 |

- Against matched static the dynamic model improved both metrics in **11/13** pairs. Differences were −0.534 [−0.918, −0.225] and −0.532 [−0.650, −0.414]. Adjusted sign p values were 0.0337 and 0.00049.
- Against zero it improved both in **4/13**. Differences were −0.192 [−1.216, +0.704] and +0.107 [−0.517, +0.676]. Neither was conclusive. Forecast magnitude ratios were 14.5% and 14.0%. The rule gave zero gain on an average 15.0% of windows. Restricting analysis to positive gain retained the RMSE improvement and the MAE loss.
- Estimated speed correlated 0.918 with measured displacement speed. In 11 eligible pairs the recent-to-future yaw correlation changed from 0.099 to −0.036. The average change was −0.135 [−0.251, −0.024], but only 7/11 decreased (prespecified one-sided sign p = 0.274). Descriptively, 16/19 eligible individuals decreased. The pair-level consistency test did not pass.
- The stair file contained 17 bouts from **one fly**. Its 1,378 windows gave 106.480 / 66.876 for dynamic, 107.377 / 68.094 for matched static and 107.765 / 67.879 for zero. This is a separate single case with an assumed 800 Hz clock. It cannot establish transfer.

## Reproduce locally

The three originals remain outside git. The authors’ data folder did not display a dataset redistribution license. No automated download or copy is distributed. Use the original filenames in `.cache/recordings/`. The [running plan](OVERGROUND-PLAN.md) and [paired plan](TRAVEL-PLAN.md) specify the exact sizes and SHA-256 checksums. The replay uses the [BANC graph](STEERING.md#dynamic-cord-and-frozen-transfer) and the optional HDF5 support from `./scripts/setup.sh --with nwb`.

```bash
p=backend/.venv/bin/python
"$p" scripts/toolkit.py motor-study --cohort overground-test --out runs/toolkit/overground-test
"$p" scripts/toolkit.py motor-study --cohort travel-test --out runs/toolkit/travel-test
```

Use `Full_running_dataset.h5` for the first command. The second uses `Full_courtship_dataset.h5` and `Stairs_dataset.h5`. The Markdown tables give the main comparisons and the CSV files hold per-unit errors. The JSON also records all sensitivity analyses, paired intervals and leave-one-unit-out checks. The running JSON keeps the exploratory speed analysis under `posthoc`. Neither command modifies a saved circuit or the live controller.
