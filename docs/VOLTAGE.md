# Do voltage rises precede changes in walking?

> **Correction · 21 December 2026.** The primary criterion remains unmet. These flies and the detector comparisons now count as exploration data. Further comparisons on these traces cannot confirm a new neural lead. [Audit and controls](FORECAST-AUDIT.md)

A rise in voltage preceded a small increase in forward speed for DopaMeander and a decrease for moonwalker descending neurons (MDNs). **The joint test missed its threshold.** We also tried using voltage to adjust ongoing turns. That update raised both errors compared with simple decayed motion in each group.

[Liessem et al. (2026)](https://doi.org/10.1016/j.cub.2026.06.045) studied these two cell populations. We used their [walking recordings](https://doi.org/10.6084/m9.figshare.29625239.v1) for a separate 150 ms prediction question. These data do not measure the simulated BANC circuit. The [protocol](VOLTAGE-PLAN.md) and [numerical lock](VOLTAGE-FORECASTS.json) precede scoring. The two records in the [manifest](../data/recordings/voltage-downloads.json) identify compressed ranges. The code checks the expanded CSVs while streaming them.

## Matched observations

At the assumed 20 kHz sample rate we obtained 127,786 complete 100 ms bins for DopaMeander and 141,886 for MDN. Trial boundaries, timestamps, recording side and manual event labels are absent. We separate FlyIDs and contiguous segments. Sample frequency and conversions of forward velocity and yaw follow the original analysis code. IDs are specific to a file.

Each disjoint second offers a cutoff at 600 ms. We matched epochs in the same elapsed minute and segment using forward velocity and yaw in two past intervals. Each epoch may appear once. We order a pair by the difference between its recent median voltage and the average of the preceding four medians. The difference between those rises must reach 1 mV. Each ID with at least 20 retained pairs gets one vote. For each pair we subtract the recent forward speed from its value 100–200 ms after the cutoff and compare that change, higher rise minus lower.

| Group | Eligible IDs | Retained pairs | Change in mm/s, 95% interval | Expected sign | Exact one-sided p |
| --- | ---: | ---: | ---: | ---: | ---: |
| DopaMeander | 25/27 | 3,992 | +.0629 [.0071, .1267] | 17/25 | .05388 |
| MDN | 21/22 | 4,142 | −.0694 [−.1353, −.0153] | 15/21 | .03918 |

Both sign tests had to pass .05. The intervals resample the **mean** across IDs. The sign tests count consistent directions and can give different conclusions. Before the cutoff the matched forward differences averaged −.0032 and −.0209 mm/s. The latter imbalance is appreciable relative to the effect. Tightening the movement match changed the estimates to +.0402 and −.0262 mm/s, with p = .0173 and .0946. These are observational associations.

Absolute yaw changed by +1.459 [−.466, +3.288] and +.453 [−1.520, +2.001]°/s. Signed yaw differences had the same sign in alternating minutes in 13/23 and 13/21 eligible IDs. No directional side was selected from the outcomes.

## Forecasts without retraining

Using the qualifying IDs yields 126,360 and 140,988 point forecasts. Compare recent yaw times exp(−150/120) to the same reference multiplied by 1 + 0.5 × tanh(voltage rise / 3 mV). All scores weight IDs equally. The older control moves the voltage window back 500 ms and holds recent motion fixed.

| Rule | DopaMeander RMSE / MAE (°/s) | MDN RMSE / MAE (°/s) |
| --- | ---: | ---: |
| Zero yaw | 38.0576 / 18.7587 | 33.5702 / 18.0560 |
| Decayed yaw | 37.4896 / 18.5092 | 33.1580 / 17.9490 |
| Voltage update | 37.5601 / 18.5426 | 33.3104 / 18.0305 |
| Older update | 37.5949 / 18.5598 | 33.1977 / 17.9730 |

The updated mean absolute turn size reached 29.0% and 28.1% of observed. The forward update also lost to persistent speed on both errors. An association between voltage and a future change can be too small or variable to justify a fixed update.

## What event detection supports

Counts use peaks in 1 ms averages, 5 ms separation, and a ±7 ms prominence search within each 100 ms block. With thresholds of 3, 6 and 9 mV the median per-ID rates were 4.87, 4.54 and 1.51/s in DopaMeander and 8.52, 1.48 and 0/s in MDN. At 9 mV no MDN ID had enough pairs for the rate contrast. The relationship to movement depends on that choice. These are event proxies. There is no spike ground truth in these files, and no threshold was chosen from these contrasts.

Run `motor-study --cohort voltage-test` using the [cohort instructions](USAGE.md#turning-and-neural-recordings). Original streams are checked even if a local verified reduction is present. A first raw replay can take several minutes. See [license and transformations](../data/recordings/LICENSE.md#dopameander-and-mdn-voltage).
