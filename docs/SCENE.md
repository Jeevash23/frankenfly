# The arena predicts some of the next turn

> **Correction · 21 December 2026.** The wall tendency agrees with [earlier work](https://doi.org/10.1371/journal.pone.0046570). Relative to the direct path, the full wiring improved RMSE by about 0.005°/s and worsened MAE by 0.043°/s. Most of the MAE gain over static came from command size. Measured motion plus the wall beat the full forecast. [Audit and controls](FORECAST-AUDIT.md)

The dynamic leg forecast with a boundary cue beat zero and a static leg forecast with the same cue on both mean errors in 69 previously unused [FlyMABe v3](https://doi.org/10.57967/hf/9656) videos. All four comparisons held on each of seven acquisition dates. The **margin against static was small**. Tapered measured yaw plus the wall cue beat the primary on both errors. The primary produced only 12.57% of the observed mean turn size.

The strongest practical result was in the uncertainty forecast. A speed rule reduced the average deviation from 80% coverage across three bands from 7.93 to 0.77 percentage points. It also improved both distribution scores in 64 of 69 videos. Even this rule predicted too many large turns.

## What was new?

We designed the boundary correction and width rule after inspecting 33 [earlier videos](CONSISTENCY.md). The [local plan](SCENE-PLAN.md) preceded trajectory acquisition. The 69 names were disjoint from the 81 earlier videos. The [source labels](https://huggingface.co/datasets/kristinbranson/FlyMABe2022/blob/main/README.md) call this split `usertrain`. We used it strictly for evaluation. Conditions, dates and animals may overlap. No parameters were fitted on these 69 recordings.

The study used 3,545,746 frames at 150 Hz. All 69 videos contributed. There were 675 continuous track segments with 2,149,881 complete cutoffs, 100 ms apart. We reset history on gaps, slot changes, missing landmarks or identity changes. We scored mean signed angular velocity over +100 through +200 ms. [Hashes of cutoffs, components and predictions](SCENE-FORECASTS.json) were saved before forming either future endpoint. Source tracking and identity assignment were computed offline. We use video as the unit and show date sensitivity because one date accounts for 27 videos.

The cue combines location, direction and translation. It increases when the current velocity projects outward toward the arena edge over the next 150 ms. Its sign comes from the nearer tangent and its magnitude vanishes for inward headings, at rest or for exact head-on approaches. The [challenge](https://www.aicrowd.com/challenges/multi-agent-behavior-challenge-2022/problems/mabe-2022-fruit-fly-groups) specifies an arena radius of 26.689 mm. The cue measures no force, wall contact or recorded sensory firing. The leg model combines inferred support from six tracked foot tips with the simulated BANC response. There is no concurrent identified neural recording here.

## Point forecasts at 150 ms

Errors and sizes are in °/s, averaged equally across videos. P90 is the 90th percentile of absolute yaw.

| Method | RMSE | MAE | Mean size | P90 |
| --- | ---: | ---: | ---: | ---: |
| Zero | 132.41315 | 67.03910 | 0 | 0 |
| Static legs | 132.14363 | 67.13026 | 2.91 | 8.98 |
| Dynamic legs | 132.11546 | 66.98122 | 2.31 | 7.05 |
| Wall alone | 131.03649 | 66.13046 | 6.71 | 25.74 |
| Wall and static legs | 130.79919 | 66.26246 | 8.94 | 29.58 |
| **Wall and dynamic legs** | **130.76555** | **66.11007** | **8.43** | **28.54** |
| Wall and tapered measured yaw | 130.47277 | 65.97513 | 9.88 | 32.91 |
| Wall plus equal parts measured yaw and dynamic legs | 130.49341 | 65.88975 | 8.95 | 30.14 |
| Reversed wall and dynamic legs | 134.92342 | 70.07327 | 8.11 | 27.55 |
| Measured | — | — | 67.04 | 195.03 |

- **Compared with zero**, primary RMSE fell 1.64760 [1.44963, 1.84960] and MAE fell 0.92903 [0.68674, 1.15704]. 68 and 61 videos respectively had lower errors.
- **Compared with matched static**, RMSE fell 0.03364 [0.02493, 0.04238] and MAE fell 0.15240 [0.13866, 0.16574]. 51 and 69 videos respectively had lower errors. The intervals resample whole videos. All four held jointly in 45/69 videos. On the base-to-antenna axis, 44/69 passed jointly. The two axes share a landmark.
- **Equal dates** gave 119.91927 / 60.02187 for the primary, 119.95930 / 60.17506 for matched static and 121.50165 / 60.86440 for zero. All seven dates favored the primary on all four comparisons. One-sided sign p = 0.03125 after Holm correction across the four. The same seven dates passed on the second axis. Video and date analyses use the same animals and are not separate replications.
- **Legs alone** also passed on equal-video and equal-date means. All four comparisons held for 25/69 videos and 5/7 dates.
- **Against wall alone**, the primary lowered RMSE by 0.27094 and MAE by 0.02040. The MAE interval for the reduction was [−0.0236, 0.0655]. The cue changed 958,912 forecasts, 44.82% on average across videos. In the affected windows, adding legs reduced MAE from 82.68030 to 82.53731. In unaffected windows the leg forecast raised MAE from 53.93007 to 53.99860. The cue explains most of the improvement over zero.

## What do the dynamics contribute?

We specified [four additional controls](SCENE-CONTROLS.md) while the source ranges were downloading. We exchanged the sign and size of the leg command separately before adding the common wall term. We averaged each factor's contribution when switched first and when switched last. The changes sum to the dynamic minus matched static difference.

| Change in leg command | RMSE change | MAE change |
| --- | ---: | ---: |
| Direction | −0.01156 | −0.00896 |
| Size | −0.02208 | −0.14344 |

About 94% of the MAE change was associated with command size. Reducing every static command by 20% recovered 65% of the MAE improvement and made RMSE worse. Averaging over 40 ms gave 130.77449 / 66.14092. Dynamic beat this simple average on both in 65/69 videos. Yet a direct filter reached 130.76972 / 66.06740, and a two-term filter reached 130.76556 / 66.11045. The comparison does not establish a need for a detailed recurrent cord.

## How large could the point forecast be?

No single positive gain can reach the required size and retain the win. The admissible interval for matching 80–125% of mean size and P90 was 6.366 to 8.541. At its lower end, errors had already increased to 151.35304 / 87.04861 and the lower supporting slopes were positive.

We then applied the earlier [order-preserving bounds](MAGNITUDE.md) retrospectively to this additional split. Give every video and direction a separate curve, allow the three speed bands, and separate nonzero from zero wall corrections. Further allow different curves depending on whether the predicted direction agrees with recent yaw and whether recent absolute yaw reached 30°/s. That gives up to 24 states within every video and sign. A curve must preserve exact zero, direction and within-state amplitude order.

Even with this flexibility, at **80% mean size** the primary has RMSE at least **134.57** and MAE at least **80.33**. For the stronger wall and measured-yaw control the bounds are 134.31 and 79.87. All exceed zero. The mean-size requirement alone suffices. These limits concern the stated curve family on these recordings. A predictor that changes which cutoffs receive the largest turns is outside the proof. The evidence package includes `scene_limits.py` and `reports/scene-diagnostics/limits.json`.

## Distribution forecasts

Apply the fixed speed multiplier clip(0.3 + 0.7 × speed in mm/s, 0.3, 1.3) to the 40 paired offsets derived from recent leg support. Keep the point prediction unchanged. The event for Brier score is absolute yaw of at least 30°/s.

| Width | CRPS | Brier | 80% coverage | Below 1 mm/s | 1 to below 3 | 3 or faster |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Unchanged | 55.04178 | 0.207194 | 80.74% | 90.40% | 73.63% | 72.98% |
| Speed dependent | 54.35206 | 0.179614 | 79.99% | 80.47% | 78.58% | 79.59% |
| Speed dependent about wall alone | 54.43816 | 0.179127 | 80.07% | 80.77% | 78.40% | 79.49% |

The speed rule reduced CRPS in 65/69 and Brier in 67/69 videos. Both improved on all seven date averages. Its samples reproduced 99.38% of mean size and 93.54% of P90. Nominal 50% and 90% intervals covered 56.66% and 87.77%. The mean event probability was 45.28% against 39.66% observed. Good average 80% coverage does not imply full calibration. The wall-only center with the same leg-derived offsets had slightly better Brier, keeping the source of the information in perspective.

## Reproduce

Run the [standard commands](USAGE.md#turning-and-neural-recordings) with `scene-test`. The [eight input ranges](../data/recordings/scene-downloads.json) select 3.18 GB of landmark, time and identity information. The report JSON retains both axes, all point controls, all date summaries, the direction and size exchange, width checks, omitted-unit ranges and paired contrasts. No live preset, circuit or default parameter was changed.
