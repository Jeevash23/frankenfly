# What the original turning comparisons establish

**21 December 2026 · exploratory reassessment of local revision `cecd22b`**

The forecasts reproduce. Across 22 previously scored cohorts, **none provided evidence of a wiring advantage on both errors against all four shuffle families**. A result can beat a static output or zero while doing little better than a low-pass filter. Some properties of the graph affect the prediction, sometimes in the wrong direction. These comparisons test this particular implementation. They cannot decide whether wiring matters in an animal.

All existing Chen, Aymanns, Collie, Rayshubskiy, Howard, Gattuso, Fujiwara, Liessem, Brezovec, overground and social data are exploration data. Replays and audits of these measurements cannot confirm a new claim. Plan and forecast hashes establish local file consistency and order, without proving blinding.

## Checks repeated

These observations refer to the independent audit and its saved draws. The [new tool replays](FORECAST-CONTROLS.md) regenerate controls from scratch using a separate seed sequence.

We reran the independent audit scripts from copies with their paths redirected to separate local outputs. We used the saved per-trial arrays for model comparisons and returned to the original Chen CSVs for the three-axis zero check. We reran the real-kernel equivalence check and recomputed the aggregate null table from the saved draws. We also recounted the number of shuffles at least as good as the measured graph for every error and recalculated multiplicity corrections independently. We did not regenerate thousands of graphs for this table. The original and corrected interpretations are intentionally both visible.

- The phase, agreement and muscle scores matched the saved original per-fly errors exactly. The real kernel reconstruction checks passed. The table assembled from the saved draws matched the independent audit byte for byte. Refit filter scores agreed at the reported precision, with small floating-point differences.
- The [timing audit](DATA-WARNINGS.md) distinguishes smoothing in the released data from future reads by the analysis code. The latter was checked by replacing data after the cutoff. The former requires source-code and signal checks.
- There were many variants and repeated uses of the same flies. The counts below refer to comparisons. They do not count independent replications.

## What made the earlier comparisons look encouraging?

**Leg and muscle signals.** Normalization gives each of the two sensory classes about half of its own leg's steady response, with every cross-leg coefficient below 0.01. A steady mapping with phase memory recovers about 94% of the phase RMSE gap and 90% of the MAE gap. In the three early sensory cohorts, skill against zero was about 0.02–0.19%, measured as one minus the squared ratio of the equal-fly mean RMSEs. That range applies only to those cohorts. It is not a pooled coefficient of determination for every leg-based model. Later support and arena forecasts can have larger gains against zero without demonstrating a benefit from wiring.

**Time response.** Inhibitory relays offset part of the direct descending drive. Normalizing the net response gives a rapid peak followed by a negative tail. Two terms capture almost all of the effect on contact-test. A hand-set direct coefficient of 1.6 gave 57.18752 / 29.55760 against 57.18827 / 29.55764 for the full circuit. Increasing it to 2.0 lowered RMSE in that retrospective search. The same temporal effect hurts in other cohorts. The sign comparison alone cannot identify a wiring-specific improvement.

**Optical lead.** [Howard et al.](https://doi.org/10.1016/j.cub.2019.10.042) linked serotonergic activity to walking. On 40,905 quiet cutoffs, the original yaw-only spread model scored 8.1028 CRPS, its green update 8.0495. A model of past yaw plus forward and sideways motion fitted on four flies and tested on the fifth scored 7.5691, a 6.6% reduction. Adding green to that model gave 7.5739 and improved 0/5 flies. A simple quiet-period shrink also improved all-cutoff CRPS more than the original green update. The fixed reference was too weak to support a claim of steering information beyond motion.

**Recorded descending activity.** [Rayshubskiy et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC12279373/) already report the DNa02 relationship, linear filters and a 150 ms alignment. The cross-fly check below uses the same idea with different fitting and validation. These are exploratory replications. The original model received processed inputs, and one bilateral cord row was added during the audit. The mixed pairs and DNa01 analyses were separate.

| Recording | Yaw history RMSE | DN filter RMSE | DN + yaw RMSE | Cord RMSE | Combined lower than yaw alone |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bilateral DNa02 | 148.59 | 140.24 | 134.95 | 157.01 | 4/4 |
| Single DNa02 | 166.86 | 172.39 | 160.53 | 180.88 | 7/7 |
| Collie DNa02 | 65.82 | 61.96 | 61.63 | 63.25 | 9/11 |

The filters use 10 ms causal spike-count bins, target lags of 150–500 ms, first yaw lags of 170 or 380 ms, leave-one-fly-out fitting and penalty selection within the remaining flies. The RMSE gain from adding spikes to motion was 13.64, 6.33 and 4.19°/s. MAE did not consistently improve. A same-side mixed pair model helped only 1/4 flies on RMSE. DNa01 showed no clear added value here. A few milliseconds of spike detection latency and smoothing of the published Collie target limit exact timing claims. The 20/22 figure applies to the specified DNa02 comparisons only.

**Body motion.** The [wind-tunnel study](https://doi.org/10.1073/pnas.2407626122) already linked speed and turn persistence. Heading differences near rest are often comparable to tracking noise. The contrast of interest is between moving bands. In the rechecked control groups the moderate-speed excess sign agreement exceeded that in the faster band by 4.77 and 3.61 percentage points. The finer curve is broad from about 1 to 5 mm/s. The two social-video estimates were 1.05 and 1.44 points and less stable across days. The wall effect is consistent with [known boundary preferences](https://doi.org/10.1371/journal.pone.0046570). Neither result identifies a neural mechanism.

## Recount of the original wiring audit

The real and own columns give RMSE / MAE in °/s. The **own** comparison removes cross-leg terms in normalized sensory kernels or keeps only direct descending input to motors. It has no randomized p-value. The four following columns show the *larger* one-sided p-value of the two errors for each family. A small value requires improvement on both. We count a tie with a favorable null, add one to numerator and denominator, take the largest of those four p-values per cohort and apply Holm across the 22 rows. A claim of improvement would also require beating the own pathway on both errors.

| Historical cohort | Real | Own | Weight | Degree | Sign | Target | Joint Holm |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| phase-test | 54.629/29.886 | 54.628/29.885 | 0.5842 | 0.4158 | 0.5050 | 0.4021 | 1.000 |
| phase-agreement | 55.744/30.902 | 55.744/30.902 | 0.5842 | 0.3861 | 0.3465 | 0.4021 | 1.000 |
| muscle-test | 64.499/32.491 | 64.499/32.491 | 0.8515 | 0.6337 | 0.4554 | 0.0722 | 1.000 |
| contact-test | 57.188/29.558 | 57.326/29.587 | 0.0020 | 0.0040 | 0.0359 | 0.0778 | 1.000 |
| contact-session | 75.986/39.386 | 76.390/39.521 | 0.0020 | 0.0020 | 0.0299 | 0.1078 | 1.000 |
| native-test | 67.211/34.176 | 66.968/33.902 | 1.0000 | 1.0000 | 0.9721 | 0.7984 | 1.000 |
| overground-test | 127.367/93.005 | 127.373/92.911 | 1.0000 | 1.0000 | 0.9721 | 0.7345 | 1.000 |
| travel-test | 68.476/40.880 | 68.459/40.842 | 1.0000 | 1.0000 | 0.9721 | 0.7884 | 1.000 |
| consistency-test | 129.565/66.215 | 129.574/66.181 | 1.0000 | 1.0000 | 0.9721 | 0.8104 | 1.000 |
| scene-test | 130.766/66.110 | 130.770/66.067 | 1.0000 | 1.0000 | 0.9721 | 0.8164 | 1.000 |
| social-test1 | 111.420/55.447 | 111.440/55.417 | 1.0000 | 1.0000 | 0.9721 | 0.7984 | 1.000 |
| social-test2 | 127.361/64.234 | 127.390/64.208 | 1.0000 | 1.0000 | 0.9721 | 0.7964 | 1.000 |
| serotonin-test | 66.881/31.635 | 66.942/31.701 | 0.0020 | 0.0020 | 0.0279 | 0.1118 | 1.000 |
| frozen-transfer | 63.388/38.149 | 63.344/38.111 | 0.9980 | 0.9860 | 0.9601 | 0.6607 | 1.000 |
| seven-unseen | 181.044/100.050 | 181.028/100.036 | 0.9980 | 0.9840 | 0.9541 | 0.6567 | 1.000 |
| motor-a1 | 105.371/57.381 | 105.255/57.395 | 1.0000 | 1.0000 | 0.9621 | 0.7884 | 1.000 |
| cord-paired | 166.257/101.738 | 166.209/101.690 | 0.9980 | 0.9840 | 0.9561 | 0.6567 | 1.000 |
| phase-identified | 148.177/81.624 | 148.169/81.620 | 0.9980 | 0.9780 | 0.9481 | 0.6527 | 1.000 |
| synchronized | 74.542/49.707 | 74.648/49.916 | 0.0020 | 0.0020 | 0.0399 | 0.1996 | 1.000 |
| frame-development | 74.333/49.519 | 74.392/49.536 | 0.0040 | 0.0040 | 0.0539 | 0.0842 | 1.000 |
| frame-test | 61.837/39.103 | 61.855/39.079 | 1.0000 | 1.0000 | 0.9661 | 0.8898 | 1.000 |
| joint-test | 85.417/45.549 | 85.537/45.601 | 0.0040 | 0.0379 | 0.0679 | 0.3154 | 1.000 |

The first three cohorts used 100 draws per family. Four sensory-target draws lacked support and were excluded. The other cohorts used 500 per family. The frame rule excluded 38 of 500 target draws with nonpositive gain. The shuffles permuted relay magnitudes, rewired relay outputs preserving in- and out-degree, permuted relay signs, or reassigned the targets of input channels. Descending target shuffles fixed direct motor inputs. The number of windows, pooling by fly, pair or video, and task-specific normalizations matched the original comparisons.

The smallest joint p was 0.07784 for contact-test before correction. Even dropping the target family, the smallest adjusted p was 0.61477. Several individual comparisons favored the original wiring and others favored the shuffles. This is a negative benchmark result for these forecasts. It is not an equivalence test, and does not cover live body simulations. The magnitudes describe this implementation with its assumed inputs, gains and readouts.

The working checkout keeps the independent scripts and reports in the ignored local audit directory. Original study pages and immutable plans remain available. The [research ledger](EXPLORATION-LOG.md) records what happened after the audit.
