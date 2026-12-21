# Steering predictions with completed calcium scans

> **Correction · 21 December 2026.** These sessions came from five previously studied flies. Keeping only direct descending input improved RMSE / MAE from 67.211 / 34.176 to 66.968 / 33.902°/s. The win over static is consistent with smoothing. It does not identify a benefit from the relays. [Audit and controls](FORECAST-AUDIT.md)

**The simulated leg pathway beat zero and matched static on both errors in all 15 new sessions.** A simple 30 ms filter beat the pathway on both mean errors. The signed forecast captured 34.8% of measured mean absolute yaw. The neural width update helped the probability of crossing 30°/s, but made the score for the full distribution worse.

## Which recordings were new?

The [plan](NATIVE-PLAN.md) was committed at `616e098`, before obtaining the new recordings. We used [Aymanns, Chen and Ramdya](https://doi.org/10.7554/eLife.81527), [Harvard Dataverse v1.0](https://doi.org/10.7910/DVN/QQMNQK). All five animals had contributed trials 001 and 002 to earlier experiments and to design of the rule. All three later sessions per animal were new to the project. We committed the [15 forecast records](NATIVE-FORECASTS.json) at `b2a2fc2` before fetching the corresponding [FicTrac outcomes](../data/recordings/native-targets.json). Nothing was fitted on these sessions. A subsequent reporting fix preserved camera-frame counts alongside the frame-based errors. The comparison with the saved first score found no changed result.

The primary target was signed change in cumulative ball angle between 100 and 200 ms after the cutoff, divided by 0.1 s. We interpolated angle on the recorded camera clock. Each trial supplied 5,250 cutoffs sampled every ten camera frames. Scores are first computed in each recording, then averaged over the three recordings of each animal, then over animals. There are **five** animal units for 78,750 cutoffs.

## Two clocks

The [imaging data](https://pmc.ncbi.nlm.nih.gov/articles/PMC9605690/) have roughly sixteen scans per second. The camera time of the last of 54,000 frames was 539.662 to 539.673 s. Using index divided by 100 to align to native scans would have introduced more than 300 ms of drift by the end. For each recording we verified interpolation of the first warped region against the published camera-rate trace, excluding its final second. Maximum discrepancy was below 6 × 10⁻¹⁴ percentage points.

We used only a scan whose successor had started. Its start was on average 92.32 ms before cutoff. No neural interpolation was used for prediction. Two fluorescence values needed the declared intensity floor across 131,504 scans with 75 to 95 regions each. The original alignment, optical processing and pose tracking were offline. Mean absolute difference between the measured-time and frame-count yaw targets was 0.0385°/s. Changing between those targets altered no aggregate point error by more than 0.044°/s.

## Point predictions

The leg command adds foreleg recovery, forefoot placement and half the difference between instantaneous support rotation and its trailing 100 ms mean. The dynamic version uses the original mixed simulated DNa01 and DNa02 response with 12 ms activation, then the same attenuation as matched static. Pose predicts the command. It does not measure descending activity. Units are °/s.

| Input or filter | RMSE | MAE | Absolute mean | Absolute P90 |
| --- | ---: | ---: | ---: | ---: |
| Zero | 73.91060 | 37.09653 | 0 | 0 |
| Matched static | 69.38990 | 35.53027 | 15.2815 | 48.8435 |
| **Dynamic support change** | **67.21137** | **34.17566** | **12.8995** | **43.7571** |
| Earlier static | 67.37740 | 34.25780 | 11.3262 | 37.0153 |
| Earlier dynamic | 67.30510 | 34.04307 | 10.2516 | 34.7224 |
| Simple 20 ms | 66.93298 | 33.97125 | 12.3066 | 41.7871 |
| Simple 30 ms | 66.81008 | 33.80151 | 11.3957 | 38.9038 |
| DNa01 only | 68.78970 | 35.28720 | 15.7356 | 52.5648 |
| DNa02 only | 66.97249 | 33.93003 | 11.8486 | 40.5124 |
| No recurrence | 67.22784 | 34.18981 | 12.9493 | 43.9193 |
| Recovery and placement only | 68.26709 | 34.61701 | 11.9214 | 41.3741 |
| Leg forecast plus image-side signal | 67.21442 | 34.18883 | 12.9252 | 43.9551 |
| Decayed recent measured yaw | 70.74081 | 35.70761 | 10.6269 | 36.6619 |
| Measured | — | — | 37.0965 | 127.8940 |

The mean reductions relative to zero were 6.6992 RMSE and 2.9209 MAE, or 9.1% and 7.9%. Relative to matched static, they were 2.1785 and 1.3546. The four corresponding 95% whole-fly bootstrap intervals on reductions were [5.239, 8.258], [1.939, 3.902], [1.380, 2.866] and [0.928, 1.756]. These intervals are descriptive. Five unanimous signs give one-sided p = .03125 and **Holm p = .125** for all four comparisons. Repeated sessions cannot be substituted for more animals.

| Session | Zero RMSE / MAE | Matched static | Dynamic | Simple 30 ms |
| --- | ---: | ---: | ---: | ---: |
| 003 | 75.32 / 38.72 | 71.92 / 37.73 | 70.10 / 36.53 | 69.92 / 36.30 |
| 004 | 73.63 / 35.92 | 68.63 / 34.09 | 66.30 / 32.62 | 65.76 / 32.14 |
| 005 | 72.79 / 36.66 | 67.62 / 34.77 | 65.23 / 33.37 | 64.75 / 32.96 |

The 30 ms filter reduced both errors versus dynamic in 13/15 trials. Removing recurrence cost just .0165 RMSE and .0142 MAE. The comparison implicates smoothing rapid foot movements more strongly than the particular recurrent simulation. Only 8 of 15 trials favored the new dynamic rule on both errors against the earlier static model. The earlier dynamic model retained the better mean MAE.

The signed model reached 34.77% of mean absolute yaw and 34.21% of its P90. A gain of at least 2.338 is required for both size ratios to reach 80%. At that gain the two errors are already 75.225 and 39.258 and increasing. Convexity excludes larger gains. See [the broader nonlinear bounds](MAGNITUDE.md).

## Probability forecasts

Each distribution has the same signed center. Twenty recent bins of estimated foot support, with both signs, give 40 possible offsets. One motion rule widens them if recent absolute movement exceeds earlier movement. A second multiplier uses the change of mean log fluorescence across all available regions. Smaller continuous ranked probability score (CRPS) and Brier score for absolute yaw of at least 30°/s are better.

| Width rule | CRPS (°/s) | Brier | 80% coverage | Absolute mean / P90 of draws (°/s) |
| --- | ---: | ---: | ---: | ---: |
| Leg history | 28.08587 | .137484 | 77.08% | 39.875 / 128.583 |
| Population alone | 28.08438 | .137006 | 77.24% | 40.269 / 129.939 |
| Motion alone | 27.66313 | .128116 | 77.72% | 38.931 / 121.783 |
| Motion and population | 27.70426 | .127702 | 77.81% | 39.507 / 123.352 |
| Product with population 1 s older | 27.72415 | .128631 | 77.71% | 39.521 / 124.127 |
| Product with inverse population | 27.64815 | .128550 | 77.61% | 38.455 / 120.457 |

The product beat the older signal on both scores in all five flies. Against motion alone, Brier improved by .000414 on average but CRPS worsened by .041129°/s. All five animals showed this split. The primary distribution criterion failed. The draws reached 106.50% and 96.45% of observed absolute size and P90. This is plausible dispersion around a heavily attenuated signed forecast.

## Secondary timing and transfer checks

A retrospective comparison removed 5 s from either end, leaving 77,250 identical cutoffs for 101 optical time shifts without circular wrapping. The best CRPS used the population update from 800 ms **after** cutoff and the best Brier score used 700 ms after cutoff. The first changed CRPS by −.07472°/s relative to motion alone, versus +.03827 at the available time. This supports a delayed association with movement. The optical indicator, the averaging windows, movement artifacts and neuronal timing all contribute possible delays. It provides neither an available forecast nor a latency estimate for a specific circuit.

On the earlier 26 **Chen** animals, applying the same support-change rule with three camera frames per 100 ms gave 57.68883 / 29.98479 across 165 trials. It beat matched static (57.98339 / 30.18755) on both errors in 26/26 animals. It beat the earlier dynamic contact forecast (57.18827 / 29.55764) in only 6/26. The 30 ms filter again had lower means (57.48828 / 29.77547) than the new dynamic response. These were previously inspected recordings. The [conditional neural analysis](QUIET.md) checks the same movement states across the two studies.

Reproduce the primary results with [the local commands](USAGE.md#turning-and-neural-recordings) and `native-test`. The portable evidence includes the additional timing and transfer checks in `reports/native-diagnostics`.
