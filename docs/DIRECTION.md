# Turn direction was most predictable at intermediate speed

> **Correction · 21 December 2026.** The 18/18 sessions and 52/57 flies reproduce. Both control groups used the same laboratory and tracker. The moderate-versus-fast margins were 4.77 and 3.61 percentage points and shrank to about one point in social videos. The forecast mostly shrinks toward zero. [Audit and controls](FORECAST-AUDIT.md)

On 57 additional freely walking flies, the sign of rotation in the past 100 ms gave the most information about turn direction 100–200 ms later when speed was **1 to below 3 mm/s**. This was the middle of three preselected bands. It gave the highest excess sign agreement in all 18 primary sessions and 52 of 57 individual flies. We did not estimate a continuous optimum.

A fixed forecast that downweighted motion near rest and during rapid translation reduced both **mean** errors against three behavioral baselines in both groups. It still produced turns that were much too small. Using previous turns at similar speeds to estimate uncertainty did not improve on taking the latest two seconds.

## Why this test

The earlier [wind-tunnel experiment](PERSISTENCE.md) found a reversal when near-still periods entered the speed ranking. We inspected several physical speed bands and checked a forecast on those two Chrimson groups. We then specified the [test](DIRECTION-PLAN.md) at `0d845ec` before scoring the separate GtACR controls. The plan and [sampling records](DIRECTION-CLOCKS.json) at `bbfa4fd` pin the sources, speeds, trial indices and pre-cutoff speed histories. This is a local order of operations. The heading file contains both predictors and outcomes. No model was fitted or threshold adjusted on these two test groups.

We used two more empty-driver controls from the **same laboratory** and [Gattuso et al. release](https://doi.org/10.5281/zenodo.15047774). The [published study](https://doi.org/10.1073/pnas.2407626122) already examined locomotor states, angular velocity and speed. Our new comparison fixes the lead time, asks whether current and future directions agree more than expected from trial-specific bias, and tests prespecified errors and forecast ranges. No legs or neural activity enter. It cannot validate the simulated cord.

## Design and coverage

The Gal4 and Split no-light groups supplied 436 and 448 odor trials and 444 and 484 blank trials. All 1,812 trials were complete. No session identity overlapped the earlier groups or the other test group. Both groups each have four recording dates with one date shared. Different flies recorded in one experiment on one date count as a session. The primary comparison uses the entire odor trial. Blank trials can share the same flies.

Every 100 ms after four seconds of history, compare the sign of the past 100 ms of body rotation with that of the average 100–200 ms ahead. A zero in either window counts as no agreement. Use the previous 100 ms of displacement to determine the speed band. Each band must have ≥30 cutoffs in ≥3 trials for the same animal. All 27 and 30 primary animals qualified, providing 287,324 and 295,232 cutoffs. One of 26 Gal4 blank records failed the band coverage check. All 30 Split blank records qualified.

Imagine randomly reordering the future signs within each trial and band. Compute the expected fraction of matches analytically from the observed left and right counts. Subtract this from the observed fraction, then average within sessions and across sessions, giving every session equal weight. This checks whether a preference for one direction throughout the trial could account for the agreement. It does not isolate the cause of the remaining association.

| Group | Speed (mm/s) | Share of cutoffs | Sign agreement | Expected | Excess | Mean absolute target (°/s) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Gal4 | <1 | 60.1% | 51.59% | 49.77% | 1.83 pp | 14.18 |
| Gal4 | 1 to <3 | 16.3% | 64.75% | 51.81% | 12.94 pp | 63.26 |
| Gal4 | ≥3 | 23.6% | 59.10% | 50.94% | 8.17 pp | 63.06 |
| Split | <1 | 75.0% | 50.16% | 49.05% | 1.11 pp | 9.52 |
| Split | 1 to <3 | 11.1% | 64.71% | 51.69% | 13.02 pp | 52.99 |
| Split | ≥3 | 13.9% | 60.44% | 51.03% | 9.41 pp | 59.97 |

Excess is expressed in percentage points (pp). A band can have many cutoffs yet little directional information. That helps explain why adding near-still periods changes the correlation analysis. This test estimates signs. The earlier analysis estimated correlations weighted by angular variation.

## Consistency and limits

All four planned contrasts had to be positive and pass a one-sided exact sign test at p < .05. All did. Intervals below resample whole sessions, 5,000 draws.

| Group | Middle minus slowest, pp [95% interval] | Middle minus fastest, pp [95% interval] | Sessions positive on both | p for each contrast |
| --- | ---: | ---: | ---: | ---: |
| Gal4 odor | +11.11 [9.19, 13.34] | +4.77 [3.62, 6.11] | 8/8 | .00391 |
| Split odor | +11.91 [10.87, 12.86] | +3.61 [2.75, 4.48] | 10/10 | .00098 |
| Gal4 blank | +10.96 [8.67, 13.56] | +3.25 [1.68, 5.01] | 8/8 | .00391 |
| Split blank | +11.10 [9.64, 12.50] | +3.24 [2.21, 4.23] | 10/10 | .00098 |

- Grouping by **recording date** left all four dates positive in each group on both primary contrasts. Four dates imply p = .0625 even with perfect directional agreement. We have limited information about variation across days.
- Conditioning the direction control on 10 s epochs as well as trial and band retained the advantage over the upper band at +3.39 and +2.13 pp. For an upper band restricted to ≥8 mm/s the corresponding differences were +8.90 and +8.63 pp.
- Restricting to windows where recent and future absolute yaw are both ≥30°/s retained positive average differences for both comparisons in both groups. This check uses future information and cannot select the windows of a real forecast.
- Trial context, pausing, changing gait and tracking precision near rest could contribute. The result is an association on a tether-free wind-tunnel task, with sampling at 50 Hz. Activity of a particular neuron or a causal effect of speed cannot be inferred.

## Separate forecast tests

All eligible cutoffs contribute, including time near rest. Multiply recent measured yaw by exp(−150/120). The travel rule reduces this linearly to zero at 10 mm/s. The new taper applies a different multiplier of v² at speeds below 1 mm/s, one from 1–3 mm/s, (8 − v) / 5 from 3–8 mm/s and zero above 8 mm/s, with v in mm/s. We did not use a fly’s speed percentiles. Both the gain and the speed thresholds were fixed before testing these groups.

| Primary group | Zero | Decayed recent yaw | Travel limit | Taper |
| --- | ---: | ---: | ---: | ---: |
| Gal4 | 65.983 / 34.083 | 63.780 / 33.006 | 63.788 / 32.836 | **63.751 / 32.778** |
| Split | 47.689 / 21.420 | 46.301 / 20.848 | 46.168 / 20.743 | **46.114 / 20.641** |

Cells show mean RMSE / MAE (°/s). The taper reduced both errors versus zero in all sessions. Against the travel rule, both fell in only 3/8 and 8/10 sessions. Mean RMSE differences against travel were −.037 [−.123, +.026] and −.054 [−.105, +.008]°/s. The differences against zero are clearer at −2.232 [−2.833, −1.751] and −1.575 [−1.908, −1.242]°/s. The criterion for lower means passed. Small changes versus the other rules remain uncertain.

The taper reached 17.7% and 16.2% of observed mean absolute yaw. Its 90th percentiles reached 20.5% and 17.2% of the measured values. **Both groups failed** the 80–125% size criterion. For a different question, compare 40 possible turns distributed symmetrically around this forecast, with offsets derived from 20 recent 100 ms bins. Compare with offsets from 2–4 seconds earlier or the closer speed from each recent and older pair.

| Group | Latest CRPS | Older CRPS | Speed-matched CRPS | Latest 80% coverage | Latest width |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gal4 | 25.661 | 27.022 | 25.717 | 78.25% | 112.65°/s |
| Split | 16.185 | 16.946 | 16.194 | 78.40% | 69.99°/s |

Lower continuous ranked probability score (CRPS, °/s) is better. The **speed-matching criterion failed**. The latest two seconds gave the lowest mean score in both groups. Samples from these latest distributions averaged 35.33 and 22.17°/s in absolute size, compared with 34.08 and 21.42°/s measured. Plausible samples and reasonable average coverage do not imply that we can predict the size of the next individual turn.

## Local replay

```bash
p=backend/.venv/bin/python
"$p" scripts/fetch_recording.py --cohort direction-test --offline
"$p" scripts/toolkit.py motor-study --cohort direction-test --out runs/toolkit/direction-test
```

Omit `--offline` on a new machine to fetch the [two members](../data/recordings/direction-downloads.json), about 1.29 GB compressed. The fetcher verifies compressed and extracted bytes separately. The report includes per-band counts, per-session contrasts, day sensitivity, all controls and the four verdicts separately. The [transfer check](TAPER.md) explains why this rule is less convincing when speed comes from inferred foot motion.
