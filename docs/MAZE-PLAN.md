# Predicting a later exit from a Y maze

**21 December 2026 · design for question 9, before any confirmation outcome access.**

## Decision to test

Do counts of earlier visits to the two possible destinations, updated through ten decisions ago, improve forecasts of the next completed arm change beyond the first 80 choices, recent behavior, and the path so far? The aim is prediction on other recordings from the same study. An animal stays in one arena. A positive result could reflect the animal, its arena, the tracker or their interaction. It cannot identify memory, a specific cell type or the effects of a mutation.

The primary measure is the difference in binary log loss, in nats per eligible choice, **reference minus updated**. Compute means over choices within a record, then over records within a file, then equally over three files. Larger is better. All fits and normalization use only the short Canton-S development file. No coefficient, cutoff or calibration is learned on confirmation data. Past observable behavior is an input to both frozen forecasts.

## Recordings

[Lebovich et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC11398310/) collected centroid paths in Y mazes. The [archive](https://doi.org/10.5281/zenodo.13352340) contains separate MATLAB members. We used the public descriptions, paper and ZIP directory to choose files. Only size, integrity and license checks are allowed on the confirmation members before locking. The archive's file names and the SHA-256 hashes of extracted files go in the [manifest](../data/recordings/maze-downloads.json).

| File suffix after `Turndata_` | Role |
| --- | --- |
| `ShortYy.mat` | Fit and explore, Canton-S in the short maze |
| `ShortABM_WF_00500.mat` and `ShortABM_NoWF.mat` | Exploratory checks on simulated walkers, outside the primary analysis |
| `LongYy.mat` | Confirmation, longer maze in the same line |
| `ShortNompCYy.mat` | Confirmation, different line in short mazes |
| `ShortDumbYy.mat` | Confirmation, second different line in short mazes |

These three tests of transfer form one joint decision. All three must contribute at least 20 eligible, nonduplicate records. Each file must show a positive mean log loss gain. The equally weighted gain must be at least **0.001 nats** and its two-sided 95% percentile interval from 20,000 paired record resamples, stratified by file, must lie entirely above zero. All conditions are necessary. Other metrics, strata and controls cannot rescue a miss. If eligibility or integrity prevents a valid decision, record that explicitly. No replacement cohort or re-fit.

## Specificity checks fixed before scoring

On the development walkers, transferring both fitted regressions to the wall-following simulation improved log loss even when we replaced the record’s own tally with another walker’s count. Both forecasts lost to 50:50. This can happen because adding a correlated variable changes the other source coefficients. We therefore add two vetoes to the necessary conditions above, before opening any confirmation member.

* The updated forecast must beat both 50:50 and a single lateral-position predictor on pooled log loss.
* It must beat the identical fitted update using another record’s tally in **each** cohort. The donor is the next eligible row in file order, wrapping at the end. Match the arm’s polar index and absolute trip count, stopping at the last donor trip if needed. Swap only the lagged tally. This is a diagnostic, not a randomization test.

These safeguards rule out a win like the one in the wall-following simulation. A miss on either veto fails the joint rule. An ongoing turn tally from the present arm is a further comparator, with no claim of superiority over it. Directional tallies encode much of the same information. Report all these results whatever the primary outcome.

## Eligible samples

Read only the four-column raw `Turncell` or `Turncell_L` array. An observation is a completed change of arm in these segmented data, conditional on track availability. It need not be the first direction the animal briefly explored. A record is one fly in one arena, not proven independent of others on a tray. Use all three arms. Require at least 140 consecutive usable trips from row start, equal x and y lengths of at least two samples, increasing integral frame indices and at least 25 scoreable trips. Compare translation-adjusted fingerprints of the first 16 paths at five decimal places within each file and against eligible earlier files in table order, beginning with development. Drop exact duplicates and report counts. This cannot establish animal identity across sessions.

Estimate the three virtual arm thresholds with eight rounds of median clustering on the first 80 end positions. Require three or more per cluster, shortest radius at least 72% of longest, at least 72 clear transitions and five arrivals and departures per arm. Assign the closest center by squared distance divided by the corresponding squared radius, requiring a value below 0.28. Order the centers by polar angle. From arm `i`, a positive geometric label means an exit to `i−1` modulo three. Other clear exits go to `i+1`. Compare with the archived binary labels. Require at most 1% disagreement or invalid labels relative to eligible choices per real file. Otherwise return an inconclusive design result. Real and simulated files use opposite binary conventions.

Start at trip 101, after the 80-trip calibration and 20 additional trips. Require ten prior clear changes linked continuously to the present start by time and arm. Predict at the **first** sample at or below 0.65 of starting radius on the inward axis, at least 15 frames from the start. No earlier missing coordinate or coordinate step above 0.35 radius on either axis. Count only a later clear change of arm with a binary source label. The label and the rest of the current path are forbidden inputs. Record seconds left at 30 Hz for description only. No yaw, neural trace, or fitted biological model is involved.

## Forecasts

The reference includes position, pre-cutoff midline crossings, movement, time elapsed, preceding duration, camera orientation, warm-up threshold shapes, switching, overall bias, signed choice history, the first 80 arrival imbalance and direction at this arm, and visit differences over the latest 5, 10, 20 and 40 choices. The [published TPI](https://pmc.ncbi.nlm.nih.gov/articles/PMC11398310/) describes how lateral position separates later choices. We use a causal position-only forecast and prefix summaries because full-trip normalization could use the future. We do not claim to replicate the authors’ exact trial selection or TPI.

The updated forecast adds one variable. Before zero-based trip `j`, count exits to `i−1` minus exits to `i+1` among clear trips in `[0, j−10)`, divided by the number of clear trips there plus 36. This overlaps some of the early and recent inputs. We test an updating rule, not a special biological time scale. The same-arm comparator instead adds the cumulative signed turns from this arm divided by the count of those turns plus 12.

Fit each logistic regression on all eligible development rows. Weight rows equally, divide their weight evenly across their choices, and use the same weights for centering and scaling. Add 0.000001 to each scale, clip standardized features to ±5 and use an unpenalized intercept with ridge penalty 0.01 on the other coefficients in mean-loss units (half squared norm). No tuning, standardization or fitting on the new files. Use the locked implementation for exact feature interactions and exclusions.

## Inference and record

Seed the stratified bootstrap with 20261221. Draw independently within each file with replacement, keeping the observed number of records. Use linear quantiles. For sensitivity, show the result after dropping each file’s best five gains and an interval resampling groups of 48 consecutive row numbers (seed 20261222). These groups are **unverified** proxies for trays. Report secondary Brier error, accuracy, number improved, median gain and all exclusions. No secondary test or model can reverse a failure.

Only the frozen source coefficients, code, plan, archive digests and environment in the lock may be used. The one-run driver writes a start receipt exclusively before decoding confirmation cells. It then writes one file of record scores per cohort and a final decision. Verification reads only the saved scores. On a failure, preserve the receipt and report the failure. The primary result cannot be recreated by rerunning a command against the same files.
