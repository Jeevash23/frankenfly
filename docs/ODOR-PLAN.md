# Does response history for other odors help predict a repeat?

**Question 17 · 21 December 2026 · one local confirmation.** The target is the relative response of each registered region when a known odor is presented again in a different imaging session. Do both the history for that odor and the history for other odors add information after accounting for earlier optical measurements? This is a retrospective prediction under the conditions of [Chan et al.](https://doi.org/10.1016/j.celrep.2026.117911). The [development record](ODOR-SCREEN.md) covers related work, feature selection, a failed simpler predictor and the temporal-processing audit.

## What is fixed before access

Use the [processed traces](https://doi.org/10.5281/zenodo.21821328) under CC BY 4.0, with these [archive digests](../data/recordings/odor-downloads.json) and the [date split](../data/recordings/odor-dates.json) recorded before acquiring the traces. Eleven 2022–23 flies are for development. Reserve **all nine 2024–25 animals**, across seven recording dates. The two sets share a study, instrument family and stimulus panel. This cannot establish transfer across laboratories.

The archive was downloaded together. We checked digests, structural metadata, stimulus schedules, sessions, nominal recording rates, dimensions, variable names and numeric buffer lengths on both sides before the test. Only the earlier responses were converted to numbers. Each file contains two aligned sets of optical traces, cell body and surrounding tissue. No downloaded code or serialized object is executed. The reader recognizes the release's fixed array layout.

The lock fixes these files, analysis source, versions, coefficients, development results and hashes of the usable earlier paired matrices. Only the next commit adding the lock may score. Write an exclusive start receipt before converting any reserved fluorescence. Compare fingerprints across usable presentations. A duplicate paired matrix, failed input check or processing error after the start terminates the attempt. No alternative selection, repair and retry, additional cohort within this release or refitting.

## Unit, eligibility and measurements

Use the authors' registered region indices within a fly. No matching across flies. Use the order of the listed imaging sessions, which need not be consecutive acquisitions. Use only the 12 labeled odors, grouped as in the release. Omit oil and any odor repeated inside a session whose keyed array cannot uniquely identify the presentation. For example, skip both copies of a repeated key because the corresponding onset would be ambiguous. Timing and identity are known when making a prediction. Every region in one presentation shares the same odor and onset. That information by itself gives a tied prediction for all regions.

Each window contains 20 frames before onset and nine from onset. The nominal acquisition rates are close to one volume per second. Avoid interpreting differences as latency. Use frames −20 through −5 for baseline and +1 through +5 for response. For a presentation and region to qualify, require at least seven finite baseline and three finite response samples in each channel, three jointly observed response samples, positive baseline means, and no infinities. Require at least 90% usable regions per odor. Within each session, take the intersection of regions good for its eligible odors. Take the **first two** sessions meeting both floors of seven odors and 20 regions. Score their shared odors and registered regions. Require at least five common odors and 20 shared regions per fly. Record any exclusion. Coverage is adequate only if at least eight flies, at least six distinct dates and all four driver groups remain. Otherwise the test is inconclusive.

Normalize each channel by dividing by its own baseline mean and subtracting one. For each region take the mean cell-body response. For each odor separately, rank across the full usable region set in that session, using average ranks for ties. The outcome is (rank − 0.5) / region count − 0.5. Transform predictors similarly. Compute earlier ranks, features and prediction centering **before matching** to the regions observed later. Later measurements never enter a predictor. Shared image registration may use the entire recording. The first session supplies context in each new animal, so this is not prediction from a previously unseen animal without a calibration panel.

## Compared predictors

Every regression is linear on its listed features. Withhold an entire recording date per development fold. Fit final coefficients once using all 11 earlier flies. Weight flies equally, odors equally within fly and matched regions equally within odor. Center each predictor using all earlier regions for that odor, scale by the weighted root mean square plus 10⁻⁸, and use a ridge penalty of 0.1 on standardized coefficients, without intercept. Center outputs on all earlier regions. No outcome from the new animals updates the coefficients, penalty or model choice.

| Feature set | Earlier information |
| --- | --- |
| Optical controls | Baseline level, relative noise and mean late baseline deviation at the same odor and averaged across the others. Surrounding-tissue response rank at the same odor, across other odors and across the other members of its group. Five separate local frame ranks for this odor and their corresponding averages across the others. |
| Same odor | Response rank, cube, absolute value, peak, last frame, rectified comparator, five per-frame ranks, interactions of response rank with mean prior brightness and noise from other presentations. |
| Other odors | Mean, within-group mean and spread of response ranks excluding the named odor, five mean frame ranks, mean peak and mean rectified response ranks, absolute mean rank, and interactions with brightness and noise. |

If no other member of the group is present, use all other odors for its mean. A missing late baseline average is set to zero before ranking. Missing single frames use the corresponding response mean. The rectified comparator approximates the authors' inclusive baseline through onset, five seconds from onset rounded to frames, positive-only local subtraction with factor 0.7 and zero floor. If unavailable, apply the rectification to the guarded means. The two reduced predictors include identical optical controls plus one history. The combined predictor contains those controls once and both histories.

Compare also with the population midpoint, copying the earlier rank, scaled earlier rank, scaled mean other rank, rectified response, baseline only, optical controls only, and either detailed history with simpler optical controls omitting the ten local frame measures. Report four additional **joint** references for context, comprising two ranks, compact histories, other groups plus same odor, and detailed histories with simpler optical controls. The question concerns adding information from the other history. There is no claim that model complexity is necessary.

For a robustness check change the per-region response to the mean of cell-body minus 0.7 times local fractional signal on jointly observed frames. Recompute ranks, separate coefficients and outcomes for this comparison. Peak, rectification, tail, five-frame and baseline features retain their original definitions. This signed contrast checks sensitivity to one specific subtraction. It does not establish a clean neuronal signal.

## Primary measure and decision

Take mean squared prediction error across matched regions per odor, then the mean across odors and then the square root for each fly. Average these RMSEs equally across flies. The **only primary measure** is the smaller of the two reductions in mean RMSE from adding the missing history. Equivalently, subtract combined RMSE from the lower mean of the two reduced models. A positive difference favors combining. Also average MAE and within-odor Spearman correlation over odors then flies, assigning zero correlation to a constant vector.

Resample whole dates with replacement 20,000 times with NumPy's default generator, seed 20261224. Keep all animals on each sampled date together. Divide each sum by the sampled fly count and reselect the stronger comparator in every draw. Use the 2.5th and 97.5th percentiles. This is a small-cluster descriptive interval, conditional on the fixed coefficients and these odors. Report date omissions, driver groups and exact enumeration of sign reversals of paired differences by date as sensitivity analyses. Those sign tests additionally assume symmetry.

For a matched control, break the contribution of one history within approximate quintiles of the other history's earlier rank (same odor or mean of others). Order ties stably and split into five near-equal sets. Permute the whole contribution within each set across all earlier cells before taking the scoring overlap. Keep the other terms intact. Use 999 draws for each direction, permuted separately by odor. Initialize each channel's generator with [20261224, zero-based fly position in the full ordered split]. Average RMSE across flies for each draw. Rank probability is (1 + draws matching or improving on the combined error within 10⁻¹²) / 1000. These diagnostics may disrupt correlations between odors and are not exact randomization tests.

Require adequate coverage **and all seven checks** for a pass.

1. The smaller RMSE reduction is at least 0.001, equal to 0.1 percentile points. This practical reporting floor was chosen after development. It has no established biological significance.
2. The date bootstrap lower bound is positive.
3. The combined predictor has lower RMSE in at least two thirds of flies against each reduced predictor.
4. Mean MAE is lower than both reduced predictions.
5. Combined mean RMSE beats every additional single-source baseline listed above.
6. Both matched-control rank probabilities are at most 0.05.
7. The smaller RMSE reduction is also strictly positive for the signed contrast.

A missed check with sufficient coverage is a failure. Report all comparisons whichever way they go. No simultaneous body tracking is available. The local ring may contain neural activity as well as optical contamination. A positive result would support only a small predictive association for ranked responses in registered regions, without identifying excitability, movement, spiking, wiring, causality or steering.
