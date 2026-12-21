# Can short leg movements predict a turn at 150 ms?

> **Correction · 21 December 2026.** Against the direct pathway, the measured graph improved RMSE slightly and worsened MAE. This remains a small, exploratory comparison on videos sharing dates with other splits. [Audit and controls](FORECAST-AUDIT.md)

**Yes against zero and the matched static rule on average.** In 33 new videos the dynamic rule reduced both mean errors relative to those two references. Both comparisons held simultaneously in 15 of 33 videos. The prior static rule still had lower RMSE. A simple forecast using recent measured yaw and speed did better on both errors. The leg forecast gave only 3.62% of the observed mean absolute turn size.

## What changed

On [48 earlier videos](SOCIAL.md), moving feet looked like travel even when flies barely moved. We shortened the rotation input from 100 to 20 ms. We also compare the last five foot-derived translation vectors over 100 ms. Their squared mean-vector length divided by their average squared length is near one for steady travel and small when inconsistent estimates cancel. Multiply the earlier speed-dependent gain by this ratio for both the dynamic model and its matched static reference. The dynamic path mixes simulated BANC responses to DNa02 and DNa01 signals 2 to 1. Neither the incoming command nor foot contact was measured directly.

We specified this comparison in [the plan](CONSISTENCY-PLAN.md) after examining the earlier two splits. We froze [all forecasts and clocks](CONSISTENCY-FORECASTS.json) at `9fb2dd2` before scoring the 33 videos in the [Branson lab release](https://doi.org/10.57967/hf/9656) called `testtrain`. That archive was used for evaluation only. No model was fitted on the new videos. The 33 acquisition names were distinct from the earlier 48. All six dates were also present in the earlier splits. These are new recordings in the same assay. Individual flies can have multiple track identities.

## Forecasts

The target is signed angular velocity over +100 to +200 ms. Each video has one vote after pooling its cutoffs. All 1,017,050 cutoffs in 322 complete tracking segments were used. Each value below is in °/s.

| Forecast | RMSE | MAE | Mean absolute yaw | Absolute P90 |
| --- | ---: | ---: | ---: | ---: |
| Zero | 129.91388 | 66.32241 | 0 | 0 |
| Matched static, 20 ms | 129.59947 | 66.35324 | 3.004 | 9.237 |
| **Dynamic, 20 ms** | **129.56496** | **66.21519** | 2.402 | 7.342 |
| Dynamic, 20 ms without consistency | 129.59300 | 66.84888 | 5.607 | 16.692 |
| Previous static, 100 ms | 129.51148 | 66.47596 | 4.177 | 12.882 |
| Previous dynamic, 100 ms | 129.56077 | 66.47306 | 3.946 | 12.188 |
| Consistent static, 100 ms | 129.61278 | 66.19176 | 1.899 | 5.920 |
| Direct filter | 129.57417 | 66.18127 | 2.131 | 6.550 |
| Two terms | 129.56494 | 66.21552 | 2.404 | 7.347 |
| Dynamic with lateral motion | 129.57989 | 66.16382 | 2.054 | 6.709 |
| Measured yaw with speed multiplier | 129.25436 | 66.08060 | 4.411 | 13.589 |
| Observed | — | — | 66.322 | 191.932 |

The following changes subtract each planned reference. Intervals are descriptive 95% whole-video bootstrap intervals. The p values are exact one-sided sign tests adjusted together by Holm's method. They assume independent video signs. Clustering by date or condition limits that interpretation.

| Reference | RMSE change | Adjusted p | MAE change | Adjusted p | Both lower |
| --- | ---: | ---: | ---: | ---: | ---: |
| Zero | −.34891 [−.42894, −.27624] | 4.66 × 10⁻¹⁰ | −.10722 [−.18615, −.03683] | .0401 | 22/33 |
| Matched static | −.03451 [−.04861, −.02103] | .00455 | −.13805 [−.15735, −.11866] | 4.66 × 10⁻¹⁰ | 25/33 |

Neither mean comparison reversed after omitting any one video. Averaging on acquisition dates first gave lower values for both errors on 5/6 dates against zero and 6/6 against matched static. The dynamic rule beat measured yaw on both errors in 6/33 videos and 0/6 date means. The two-term approximation came within .0004°/s on both metrics. This experiment provides little evidence for the necessity of a specific recurrent circuit.

## The source of the improvement

At fixed 20 ms input the consistency check reduced total MAE by .63369°/s. Below 1 mm/s, within-band MAE fell from 28.558 to 27.660°/s. This contributed .393°/s, **62%** of the overall reduction. Zero prediction was still better in this band at 27.439°/s. Speeds of 1 to below 3 and at least 3 mm/s contributed .073 and .168°/s of improvement. Measured speed defines these diagnostic groups only.

The smallest constant gain that meets both magnitude criteria is 22.09. At that gain RMSE / MAE reach 178.56 / 99.28°/s with positive slopes. The losses are convex in gain. All admissible constant multipliers do worse than zero.

## How much uncertainty should surround a prediction?

Keep the 20 ms center fixed and add both signs of twenty recent support estimates, each over the last 40 ms in a separate 100 ms period. This gives 40 equiprobable values. Smaller continuous ranked probability score (CRPS) is better.

| Offset source | CRPS (°/s) | Nominal 80% coverage | Absolute mean / P90 of draws (°/s) |
| --- | ---: | ---: | ---: |
| Recent 40 ms estimates | 55.03858 | 80.14% | 58.736 / 152.668 |
| Same rule two seconds earlier | 56.72975 | 77.62% | 58.810 / 152.731 |
| Recent 100 ms estimates | 55.01187 | 74.39% | 45.649 / 124.215 |

The recent 40 ms rule improved CRPS against older history in 33/33 videos and against recent 100 ms history in only 11/33. Its mean and P90 draw sizes reached 88.56% and **79.54%** of observation. The latter misses the prespecified 80% minimum. A realistic range of possibilities does not imply a realistic prediction of one signed turn.

A **retrospective** coverage audit split the videos by measured speed. The nominal 80% interval covered 90.1% below 1 mm/s, 73.3% at 1 to below 3, 69.5% at 3 to below 8 and 73.4% at 8 or more. It covered 68.1% of windows currently moving at least 1 mm/s and below that threshold 500 ms earlier. That transition definition permits intermediate stops. Overall coverage masks errors in opposite directions across states.

Run `motor-study --cohort consistency-test` with the [local commands](USAGE.md#turning-and-neural-recordings). The report includes the dates, paired intervals and leave-one-video-out limits. See [data transformations](../data/recordings/LICENSE.md#group-interaction-videos).
