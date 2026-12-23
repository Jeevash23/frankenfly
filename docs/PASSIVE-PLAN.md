# Does a particular voltage response recur on the next sweep?

**Question 22 · 21 December 2026 · decision before opening the reserved signals.** The primary measure is the reduction in mean per-recording RMSE, in mV, from including the earlier response to the **same** leg movement. Each recording gets equal weight. The comparator is the best of twelve methods without that matched response. A positive result requires all eleven checks below. This is the first confirming attempt on this question.

## Limits and prior work

[Agrawal et al.](https://elifesciences.org/articles/60299) found similar position tuning of 13Bα cells, differences in amplitude and a dependence on movement direction. Their [analysis](https://github.com/sagrawal/InterneuronAnalysis) uses the middle second of a hold and normalizes responses across cells. Related [circuit work](https://pmc.ncbi.nlm.nih.gov/articles/PMC8665017/) describes proprioceptive pathways. We searched publications, GitHub and Zenodo. We did not locate this specific test of whether the first response at a matched movement adds to a model with motion, pre-movement voltage and the remainder of the sweep. This is a limited search.

The [CC0 data](https://doi.org/10.5281/zenodo.4307018) are passive tibia movements. We use measured angles even during the outcome interval. This makes the question retrospective. We cannot infer a causal delay, steering performance, an individual trait that lasts between sessions or the effect of any particular synapse. Repeatable mechanical loading, immobilization, stimulus order, electrode properties and other aspects of a recording could all contribute. No graph or DNa02 signal enters this study.

## Separation

The [split and signal checks](PROPRIOCEPTION-SCREEN.md) preceded the comparison. The [inventory](../data/recordings/agrawal-steps.json) records MAT cell headers and checksums. Only the initially extended file is eligible. IDs 1 through 7 were available during development. Reserve 8, 9, 10, 12, 13, 14 and 15 for one scoring run. ID 11 has a mismatch of 1.70 s between the counts of frame triggers and angles and is excluded on metadata. The other order is never used because cross-file animal identity is unclear.

The only coefficients and standardization constants are fitted on the seven development IDs. The first sweep of each test recording supplies measured predictors. No regression is fitted on that recording. No observed voltage change in the second sweep is used to choose the comparison, tune the fit or change the panel. Every test ID receives the same frozen model. This checks transfer to new recordings of one protocol in one study. It does not test transfer to another laboratory.

## Signals and inclusion

1. Before extracting any windows, compare lag-one correlations of levels and differences with those after a deliberate centered three-sample box average. Use low-range half-second angle windows and a subsample of quiet 50 ms voltage windows. Save the statistics. Do not select records by apparent smoothing or response amplitude. These checks cannot rule out arbitrary filters.
2. Use the deposited 1-based frame-to-sample clock, cropped to the common length. Reject invalid clocks, absolute count discrepancies greater than 0.30 s and signals with fewer than six quiet windows. Detect peaks in the absolute angle change across about 160 ms with change at least 2.5°, separation at least 0.8 s and no more than 0.24 s spanned. No voltage enters the event finder. Reject zero or over 200 candidate peaks.
3. Match by direction and time. Use eleven flexions followed by eleven extensions, twice. Spacing is 3.06 s, with group offsets 0, 38.65, 92.25 and 130.9 s, from the earlier recordings. Among candidate starts based on same-sign alignments choose the first minimizing summed nearest same-sign error capped at 0.4 s per movement. Accept errors below 0.20 s. Require at least 36 detected movements and no separation below 2.86 s. The latter protects consecutive measurement windows from overlap at each clock setting.
4. Use half-open windows relative to the measured movement. Pre-movement is −0.85 to −0.25 s, peak is 0.05 to 0.20 s, early is 0.25 to 0.65 s, recent is 0.70 to 0.90 s and middle is 1 to 2 s. The response is the mean middle voltage minus pre-movement voltage in the same sweep. Shift all voltage windows together by −100 and +100 ms in two sensitivity checks. Keep movement timing, angle windows and fitted coefficients fixed. Require at least 60% of nominal angle frames, finite measurements and complete voltage intervals at all three clocks. Require 18 paired positions with at least eight each way per recording. Record any coverage exclusion. An unexpected exception consumes the run.
5. Use the same paired steps in every main comparison. A separate substitution check restricts to the intersection within camera rate.

## Models and comparisons

The [fixed implementation](../backend/src/digitalfly/passive_model.py) defines the exact features. Ridge regressions center and scale on the development rows with a 0.025 floor on standard deviation. Standardized features are limited to ±4, training changes to ±2.5 mV and the ridge penalty is 12 including the intercept. Test outcomes are never clipped. The primary model adds the change on the first presentation of that exact step to a regression with the following inputs.

- Measured position in the current hold, direction, angular displacement and recent motion, differences from sweep one, endpoint indicators and smooth position functions by direction.
- Pre-movement membrane potential, drift, variability, an amplitude scale and the first sweep's mean change at the other steps in that direction.
- The angle-weighted mean change at **other** steps of the first sweep in the same direction, using a Gaussian width of 20°. The target step has zero weight.

The twelve references include no voltage change, the development mean by protocol step, the normalized direction-specific position curve, motion regression, the neighborhood alone, motion plus neighborhood, the complete primary regression without the exact step, its 9° and 32° alternatives, and three regressions using the preceding, next or fifth other response in cyclic order within the direction. For the normalized curve we interpolate each development recording’s normalized middle voltages by direction and average the curves. Multiply the predicted change along the curve by the test recording's first-sweep 5–95% pre-movement voltage range with a 0.25 mV floor. That conversion to a prediction is ours.

Two additional matched methods copy the earlier change or average it equally with the development step mean. Four more methods can observe the beginning of the current response. They use the recent voltage change alone, three onset windows, those windows with motion, or onset windows from both sweeps plus the earlier middle change. Onset methods have an extra information source. They test whether earlier responses add value once the new response is visible.

## Decision

For each recording compute RMSE and MAE across its pairs. The primary gain is the smallest mean RMSE of the twelve unmatched references minus the matched model’s mean RMSE. Positive numbers favor the model. Choose the strongest MAE reference separately. The following thresholds were chosen on development data. The 0.020 mV floor reflects about 5% of the pilot reference error. It is an analytical threshold with no established behavioral interpretation.

| Check | Required outcome |
| --- | --- |
| Coverage | At least six eligible recordings. Otherwise report inconclusive. |
| Primary | RMSE gain ≥ 0.020 mV. |
| Uncertainty | The lower 2.5% quantile of the recording bootstrap gain is positive. |
| Paired differences | Largest one-sided paired sign-flip tail across all twelve comparisons ≤ 0.05. |
| Absolute error | Lower MAE than every unmatched reference. |
| Consistency | At least 80% of recordings improve on RMSE against the best pooled reference. |
| Influence | Positive gain after omitting each recording and selecting the best remaining reference anew. |
| Clock | Positive RMSE gain against the best unmatched reference at each of the two shifted clocks. |
| Specificity | At most 5% of the camera-rate-matched assignments score as well as the correct pairing, counting ties and the identity. |
| Simple matched methods | Lower RMSE and MAE than both copying and averaging. |
| Current onset | The two-sweep onset model beats all three current-only onset comparisons on both mean errors. |

For the bootstrap enumerate all equally likely samples of recordings with replacement, grouping by multiplicities, and recompute the best reference for every draw. Use the inverse empirical CDF. For sign flips enumerate all sign patterns of the paired RMSE differences for each reference. Count means at least as large as observed, including ties within numerical tolerance. Each comparison must pass. The tails assume independent recordings and symmetric differences under the relevant null. Neither the narrowest possible interval nor the count of movement pairs substitutes for the small number of independent records. The ratio of passing checks is a description of this decision rule, never a probability.

For the assignment check keep each recording's position, gain, neighborhood and fitted model. Exchange only the departure of the first response from its neighborhood, scaled by the donor’s pre-movement range and restored in the recipient’s units. Use the intersection of steps in each group with the same rounded camera rate, requiring at least 12 shared steps. Enumerate every bijection within groups. Compare the resulting mean RMSE to the original using exactly those steps. Failure of coverage in this check fails specificity. Camera matching does not ensure biological exchangeability. The assignment rank is a specificity diagnostic.

## Audit trail

The seven leave-one-recording-out development predictions had mean RMSE 0.36832 mV versus 0.41570 for motion plus neighboring responses, with six improvements. The simple average had 0.40038 mV. The two-sweep onset regression gave 0.2795 versus 0.2827 mV for the strongest current-only onset method. Identity was first of 144 assignments. The development result informed the rule and supports no separate claim.

Commit the plan and implementation, then run `scripts/confirm_passive.py lock` with one BLAS thread. Commit only the new lock. The score command requires that exact successor commit and verifies the source, raw file and fit hashes. It creates an exclusive start receipt before converting any reserved signals. Save one receipt per ID, a single decision and a completion inventory. Any post-start failure consumes the comparison. The public `scripts/toolkit.py leg-voltage` only checks these receipts and re-aggregates errors. Add `--development` to use only IDs 1–7.
