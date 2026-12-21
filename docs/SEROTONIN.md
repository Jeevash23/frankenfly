# A small improvement in uncertainty on a third imaging preparation

> **Correction · 21 December 2026.** The improvement below holds against a yaw-only reference. On quiet windows, adding forward and sideways motion reduced CRPS from 8.1028 to 7.5691. Adding green to that stronger model gave 7.5739 and helped 0/5 flies. This analysis does not establish extra steering information from fluorescence. [Audit and controls](FORECAST-AUDIT.md)

A change in green fluorescence helped predict the **range** of upcoming yaw after quiet periods in [Howard et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC6935052/). At 150 ms the improvement averaged 0.13% in CRPS and 0.68% in Brier score over motion history alone. All five dated animals improved on both metrics. The effect was much smaller after matching on movement. We cannot tell whether the signal distinguishes turning from a general change in activity.

## What is new

The [released Figure 2 recordings](https://doi.org/10.5281/zenodo.3497587) provide a red optical reference measured alongside the green calcium signal in serotonergic processes. We used every one of the 37 functional recordings from five previously unused dated fly identifiers on four dates. The separate FlyWalker files cannot provide matched legs for these animals. This tests a rule transferred from the [other imaging analyses](QUIET.md), now applied to ball motion. It does not test a measured descending command or dynamic leg feedback.

The [local plan](SEROTONIN-PLAN.md) predates retrieval of the imaging dictionaries. We read specific numeric byte fields without unpickling the files. We [fixed forecasts](SEROTONIN-FORECASTS.json) before computing future targets. At 1,500 to 1,579 samples/s the source's centered 300-sample smoothing window reaches approximately 95 to 100 ms into the future. We ended motion inputs 120 ms before cutoff and optical inputs 250 ms before cutoff. Mean yaw between +100 and +200 ms is itself smoothed and can reflect motion from roughly the cutoff to +300 ms. This is a test on the delivered measurements. No live timing guarantee follows from a guard.

There were 61,663 eligible cutoffs of 63,366 candidates, spaced 100 ms apart. We omitted cutoffs overlapping missing data and never filled gaps. At 40,905 quiet cutoffs the absolute mean yaw over the latest guarded 100 ms was below 10°/s. The green multiplier compares the latest 200 ms with the preceding second in log fluorescence. It changes the spread around a common guarded motion center. We pooled trials within animal and gave each animal equal weight.

## Results

Smaller values are better. The Brier event was absolute yaw of at least 30°/s. CRPS scores the full predictive distribution in °/s.

| Update | CRPS | Brier | 80% coverage | 80% width in °/s |
| --- | ---: | ---: | ---: | ---: |
| Motion only | 25.60041 | 0.129036 | 78.35% | 99.60 |
| Green after quiet | 25.56630 | 0.128152 | 78.34% | 98.90 |
| Red after quiet | 25.59794 | 0.128945 | 78.32% | 99.53 |
| Green one second older | 25.62394 | 0.129387 | 78.27% | 100.20 |
| Green divided by red | 25.56966 | 0.128247 | 78.32% | 98.97 |
| Green at every cutoff | 25.63299 | 0.127876 | 78.58% | 102.28 |

Quiet green beat the three prespecified references on both scores in 33, 34 and 33 of 37 recordings respectively. The changes against motion were −0.034108 °/s [−0.047708, −0.022407] and −0.000884 [−0.001055, −0.000723] from resampling whole animal identifiers. Adjusted exact sign p = 0.1875 for each of six comparisons, even though all five signs favored the update. The mean criterion held when dates received equal weight, with 100 ms more guard on both inputs and when predicting at 250 ms. The quiet-only event rate was 6.69%. The model assigned 8.12% before and 7.85% after the green update. Green at every cutoff improved Brier further while making CRPS worse.

Zero remained the best point forecast at 64.05746 RMSE and 29.72905 MAE. The latest guarded motion gave 66.62414 and 31.45766. The simulated BANC filter applied to measured motion gave 66.88149 and 31.63499. A simple 30 ms filter gave 66.87663 and 31.66281. All errors are in °/s. The BANC filter reproduced 28.67% of the measured mean size and 28.59% of P90. The optical improvement concerns neither the direction nor the magnitude of those point predictions.

## What happens after matching like movements?

We then [specified a retrospective exchange test](SEROTONIN-MATCH.md). We picked mutually nearest histories in the same trial, at least four seconds apart, without the current green change or future outcomes. We compared the original update with exchanging only the green multiplier within each pair. Negative scores favor the original timing. Matched samples change across rows, so these contrasts cannot be subtracted as a formal mediation analysis.

| Matched history at the main threshold | Pairs | Quiet cutoffs retained | CRPS change | Brier change |
| --- | ---: | ---: | ---: | ---: |
| Yaw, predicted risk and red | 9,950 | 48.6% | −0.01351 | −0.000403 |
| Add forward, side and planar rates | 8,605 | 42.1% | −0.00883 | −0.000233 |
| Also match one-second-older green | 8,134 | 39.8% | −0.00780 | −0.000123 |

After adding travel, both scores improved in five of five animals. The tighter 0.15 match retained 8,124 pairs, giving −0.00681 and −0.000148. The looser 0.60 match retained 8,734, giving −0.00653 and −0.000169. At the main threshold, the higher-green member of a pair had a turn event rate of 5.70% versus 5.07% for the lower member. Absolute yaw was 1.13°/s higher, with three of five positive animal differences.

## Turning or movement in general?

In a [further diagnostic](SEROTONIN-SPECIFICITY-PLAN.md) we reused the same 8,605 pairs. Forward and lateral ball rates were averaged over the same future interval and combined by planar length. The higher-green member had 0.30°/s more planar motion on average. At a travel threshold of 30°/s, the 0.63 percentage point increase in large turns divided into 0.33 points for turns alone and 0.29 points for turning and travel together. Only three animals had more isolated turns. The whole-animal interval for the isolated change spans −0.25 to +0.92 points. The log contrast of yaw against travel increased 0.00750 [−0.00068, +0.01574].

Using 15 or 60°/s instead changed the isolated difference to +0.02 or +0.56 points. After excluding pairs where either member overlapped the released CO₂ indicator from −3.0 to +0.5 s, 6,512 pairs remained. The isolated difference was +0.25 points and the log contrast +0.00268. Both means were positive under the specified rule, but both intervals covered zero. These post hoc checks suggest that general movement, timing and stimulus history remain important alternatives. They cannot identify a serotonergic steering pathway.

## Reproduce

Run `scripts/fetch_recording.py --cohort serotonin-test` with the backend Python, then `scripts/toolkit.py motor-study --cohort serotonin-test --out runs/toolkit/serotonin-test`. The raw replay checks all 37 member hashes, clocks and forecasts. The companion evidence archive supplies `optics.py`, `matchedstate.py` and `specificity.py` for independent score calculations and `export_optics.py` for optional numeric regeneration. The matched controls are separate diagnostics in `runs/toolkit/serotonin-diagnostics/`. They do not alter the primary replay.
