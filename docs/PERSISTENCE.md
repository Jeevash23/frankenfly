# When does recent yaw help?

> **Correction · 21 December 2026.** Heading noise makes the near-rest contrast hard to interpret. The informative result is a modest difference between moderate and fast walking. Finer bands show a broad plateau around 1–5 mm/s. [Gattuso et al.](https://doi.org/10.1073/pnas.2407626122) already described related speed and persistence changes. [Audit and controls](FORECAST-AUDIT.md)

In two groups of freely walking flies, the correlation between recent and future yaw fell as speed increased **within moving periods**. That pattern reversed on average when near-still periods entered the ranking. A simple rule that reduces forecasts at higher speed improved some errors. It still produced small point estimates.

This is a new analysis of [Gattuso et al., PNAS 2025](https://doi.org/10.1073/pnas.2407626122) and their [public recordings](https://doi.org/10.5281/zenodo.15047774), CC BY 4.0. The original paper already documents changes in speed, turn rate and persistence across locomotor states. We asked a narrower question motivated by the [earlier running result](OVERGROUND.md). How consistently does recent body rotation predict a turn 150 ms later, and does its usefulness depend on speed? These are body measurements. The experiments have no leg or neural input and cannot establish a VNC mechanism.

## Design

The [plan](PERSISTENCE-PLAN.md) was committed at `4939076` before computing yaw and the [positions, identities and clocks](PERSISTENCE-CLOCKS.json) at `c0f3d56`. The source files include both history and outcome. The local order of work cannot ensure blind labels. Initial checks of positions and coverage in the first cohort informed the 1 mm/s cutoff. No forecast was fitted to either group.

Use the two empty-driver Chrimson controls in the authors’ no-light conditions. When we refer to an odor trial, the whole trial contributes, including the periods before and after presentation. Each column is a 70 s recording. Of the 2,011 columns, all had complete traces. All 1,076 odor and 935 blank trials passed the timestamp and repeated-position checks within their groups. Different animals often share time and environment. Each animal has a date, experiment and fly identifier. Each session groups all flies sharing a date and experiment in that control. The groups have separate session keys but share one calendar date.

- Cutoffs occur every 100 ms, starting at 4 s, without crossing trial boundaries. The current predictor is the mean over the preceding 100 ms and the target is the average from +100 to +200 ms. Recent speed is net displacement over the preceding 100 ms. Angles are unwrapped with signed principal differences. These timestamps use the 50 Hz array clock. Each supplied time vector has one extra entry.
- Take the slow and fast thirds within each animal after restricting speed to ≥1 mm/s. Require at least 30 cutoffs in three trials and two nonconstant yaw series in each extreme. The ranks describe an association. Forecasts never use thresholds estimated from future positions. The forecasts include the middle third as well.
- Average flies within session, then weight sessions equally. The fixed criterion required a negative difference in mean correlations and one-sided exact sign p < 0.05 in each odor group. The 95% intervals resample entire sessions. A sensitivity check grouping by day has very few independent units. Do not interpret sessions or cutoffs as independent days. Some flies also contribute blank trials.

## Main results

| No-light group | Flies | Eligible cutoffs | Slow → fast r | Mean difference [95% interval] | Negative sessions | Sign p |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| PDB odor | 25/31 | 60,461 | .3985 → .1890 | −.2095 [−.2406, −.1806] | 7/7 | .00781 |
| EmptySplit odor | 30/32 | 113,800 | .2944 → .0550 | −.2393 [−.2647, −.2157] | 8/8 | .00391 |
| PDB blank | 15/26 | 22,363 | .2983 → .1734 | −.1249 [−.2060, −.0347] | 7/8 | .03516 |
| EmptySplit blank | 24/30 | 68,174 | .2834 → .0137 | −.2697 [−.3008, −.2376] | 8/8 | .00391 |

Both primary groups passed. The difference was negative for 24/25 and 30/30 flies. Omitting any one session left the PDB difference between −.220 and −.199, and EmptySplit between −.247 and −.230. The speed contrasts were approximately 1.65 → 6.55 and 2.36 → 9.47 mm/s. Mean absolute future yaw stayed relatively similar across speed thirds at 57.35 → 58.02 and 76.77 → 73.76°/s. Reduced predictability here cannot be summarized as a simple loss of turn magnitude.

Grouping the session means by date after scoring gives the same direction on three PDB dates and two EmptySplit dates. Exact one-sided sign tests on those small sets give .125 and .250. The result is consistent across recorded sessions, with limited information about across-day variation. Descriptive bootstrap intervals with seven or eight sessions do not resolve that limitation.

## What changes the answer?

| Analysis | PDB change in r | EmptySplit change in r |
| --- | ---: | ---: |
| Include all speeds | +.2284 | +.0589 |
| ≥1 mm/s, primary | −.2095 | −.2393 |
| ≥3 mm/s | −.2023 | −.2113 |
| ≥5 mm/s | −.0766 | −.1078 |
| Remove abrupt heading steps | −.2095 | −.2388 |
| Use measured durations | −.2081 | −.2377 |
| Trailing three-sample smoothing | −.2297 | −.2614 |

Changing the minimum speed changes the qualifying animals, the cutoffs and what the thirds represent. In particular, the ≥5 mm/s PDB comparison has one-sided p = .227. We should avoid generalizing a monotonic relation to motion near rest. No comparison here assigns a causal effect to walking speed. The [subsequent plan](DIRECTION-PLAN.md) uses separate recordings and absolute bands to test a possible peak in direction agreement.

## Forecast errors and uncertainty

All errors below are in °/s. Recent yaw is multiplied by exp(−150/120). The travel rule multiplies this again by max(0, 1 − speed / 10). Speed here is measured planar motion. The leg experiments approximate travel from supports.

| Odor group | Zero RMSE / MAE | Recent RMSE / MAE | Travel RMSE / MAE | Travel / measured mean absolute yaw |
| --- | ---: | ---: | ---: | ---: |
| PDB | 84.262 / 58.459 | 79.868 / 56.034 | 80.101 / 55.523 | 11.624 / 58.459 |
| EmptySplit | 103.054 / 75.121 | 101.520 / 74.730 | 100.649 / 73.208 | 11.010 / 75.121 |

Both rules improved both errors over zero in both primary groups. The travel rule increased RMSE relative to recent yaw in PDB. Its mean absolute predictions reach only about 20% and 15% of measured sizes.

The uncertainty comparison holds the recent-yaw point forecast fixed. Add the positive and negative magnitudes of the twenty latest 100 ms yaw means. Compare with the same construction using bins from 2–4 s earlier. The [CRPS definition](FOOTHOLD.md#can-the-model-estimate-the-range-of-possible-turns) rewards a narrow distribution only when it remains accurate.

| Odor group | Recent vs older CRPS | Difference [95% interval] | Recent vs older 80% coverage | Mean recent width |
| --- | ---: | ---: | ---: | ---: |
| PDB | 43.192 vs 44.174 | −.982 [−1.164, −.799] | 78.6% vs 71.1% | 203.5°/s |
| EmptySplit | 55.988 vs 56.891 | −.902 [−.995, −.821] | 78.1% vs 74.0% | 253.8°/s |

The latest spread scored better in every primary session. These intervals are wide. This result concerns the timing of uncertainty in measured behavior. It does not count as an improvement in the size of a deterministic point forecast.

## Local replay

```bash
p=backend/.venv/bin/python
"$p" scripts/fetch_recording.py --cohort persistence-test --offline
"$p" scripts/toolkit.py motor-study --cohort persistence-test --out runs/toolkit/persistence-test
```

On a fresh checkout omit `--offline`. The [manifest](../data/recordings/arena-downloads.json) identifies two members of the 9.43 GB release. The fetcher requests approximately 926 MB of compressed data and verifies the compressed and uncompressed SHA-256 values. It needs about 928 MB for the final files and space for one compressed member during download. The JSON contains per-fly and per-session estimates, all threshold checks, omitted-session means and errors. The CSV preserves exclusions. Notebook and MCP keep counts separate by group.
