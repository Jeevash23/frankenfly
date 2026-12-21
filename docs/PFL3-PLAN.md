# A single 150 ms steering comparison on a separate imaging day

**21 December 2026 · Questions 28, 30 and 31 together · before reading July 3 signals.** Does the bilateral PFL3 fluorescence correction produce one angular-velocity forecast that beats the separately best RMSE and MAE of every prespecified competitor on the other day? The primary measure is the **smaller of the two gains**, in degrees per second. Positive values favor the candidate. Seven criteria below define a pass.

## Scope and split

The [exploration record](PFL3-DEVELOPMENT.md) documents prior work and every family of pilot comparisons. [Mussells Pires et al.](https://doi.org/10.1038/s41586-023-07006-3) already demonstrate a relationship between PFL3 asymmetry and turning. Our additional question concerns prediction across days with strong controls. This is a behavioral measurement from the [processed archive](https://zenodo.org/records/10145317). It does not test anatomical wiring, a ventral nerve cord model or DNa02. No signal comes from a model of synapses. The two dates come from one laboratory, so even a pass would apply to this transfer only.

The [fixed inventory](../data/recordings/pfl3-imaging.json) has two files per session. Learn on July 1, 2022, flies 1–5, with nine sessions. Use July 3, flies 6–10, with nine sessions exactly once. Fly 10 has one session. Each other test fly has two. The only prior checks of the second date are labels, shape, archive offsets, sizes and hashes. Use no coefficient, threshold, polarity or exclusion chosen from July 3 outcomes. Running means on that day only summarize earlier input measurements. They do not fit a target or update model parameters.

## Clock and coverage

Use the original native grids. Before prediction, require finite channels, positive image intensities, increasing clocks, image midpoints 90–130 ms apart, the first image by 0.5 s and complete coverage by ball data. The overlapping behavior grid must have steps strictly between 18 and 22 ms. Compare lag-one correlations of increments against the same series after a centered three-sample average. For angles use their wrapped increments as the series. For optical signals use the original intensities, differences and means in both colors. Require negative native correlations and an increase of at least 0.2 after the average. This screen can detect mismatches to development preprocessing. It cannot certify all earlier processing is causal.

Use every fifth ball time starting at the first sample at or after 36 s, excluding the final image midpoint and the final 11 behavior frames. Require at least 14,000 windows per session. Refuse an absolute ball increment ≥30° in the analysis span including its recent motion history. Use the wrapped yaw difference from frame +7 to +8 divided by the measured time difference. The midpoint must be between 140 and 160 ms after the cutoff. The target is angular velocity at that lag, not integrated rotation over the next 150 ms.

Use ball observations through frame −2 because [source preprocessing](https://github.com/MaimonLab/Converting_allo_goal_to_ego_steering) advances them by 30 ms. Verify that the gap exceeds that amount. Use the displayed bar position and stimulus marker at the cutoff. For imaging use the latest volume whose **next** volume midpoint has already occurred. Never interpolate into the future. Check three fixed prefixes in each session for the original and extended histories. Failures of the declared acquisition checks give an excluded session, and any missing session makes the overall comparison inconclusive. A failed prefix or other software error after the start consumes the attempt.

## One forecast

1. Use histories of wrapped angular velocity on all three axes, landmark position, recent jumps, stimulus marker, circular estimates of heading over 25 to 1,000 behavior samples, movement summaries and state. The complete feature specification is in [pfl3_features.py](../backend/src/digitalfly/pfl3_features.py).
2. Fit two histogram gradient-boosting regressors on the early day with squared and absolute loss. Use the same 115 iterations, learning rate 0.07, up to 12 leaves, minimum 180 samples per leaf, L2 regularization 60 and seed 118. Use no early stopping. Each fly has equal training weight. Sessions divide that weight equally, then all windows divide each session's weight equally. Export numeric splits and compare against direct predictions before the freeze.
3. The movement estimate M is 35% of the first prediction and 65% of the second. Regress the early outcome on the movement and landmark design with interactions. Repeat including the seven right-minus-left fluorescence histories. The penalty is 0.1 times the feature variances, with a 10⁻⁶ variance floor and no intercept penalty. The partial correction D is the second prediction minus the first. The history bands have volume lags bounded by 0, 1, 2, 3, 5, 8, 13 and 21. Divide each side by its own mean of **all volumes strictly before the latest eligible volume**, within the session, then subtract one. No signal from a later volume contributes.
4. Predict M + tanh(|M| / 10) × D. A small predicted turn reduces the correction. This gate uses no knowledge of actual future turn magnitude. Exactly this same forecast enters both errors.

## Hard comparisons

Include all 1,404 control settings in [the forecast inventory](../backend/src/digitalfly/pfl3_context.py). They are related variants, not independent tests. They comprise the 122 initial controls in [the movement study](../backend/src/digitalfly/pfl3_model.py), reversal of the candidate correction and 61 additional controls at 21 weights. The initial controls include zero, persistence, yaw, all three ball channels, landmark, interactions, optical references, one side at a time, older contrast, a reversed short-window adjustment and matched movement. The 21 weights run from 0% to 100% median prediction in five-point steps. Added histories use 140, 250, 500, 1,000, 2,750 or all past volumes. For each, compare left alone, right alone, common green, red difference and green 92 volumes earlier, with and without longer directional history. Directional history alone is also included. It uses past bar and ball angles, walking-weighted headings and previous movement over 30, 60, 120 and 300 approximate seconds and since the start. Color and directional blocks are defined in the frozen code.

Fifteen additional rows include the candidate and diagnostics such as raw linear green, the original short-window recipe, an extra volume of latency, and bilateral activity plus long heading. These rows contain the tested signal. They are reported separately. No secondary setting can replace the selected forecast after scoring.

## Errors and decision

Compute each error within each session. Average the available two sessions equally within each fly, then the five flies equally. The matched forecast is M. In each metric subtract the candidate mean from the minimum mean of all controls, taking the better comparator separately for each error. There is no test-day training. The control selection makes the comparison harder and does not define a deployable estimator.

| Criterion | Required outcome |
| --- | --- |
| Coverage | All nine sessions and five flies eligible |
| Strongest controls | The smaller gain over all controls is strictly positive |
| Matched motion | Mean gains ≥ 0.10°/s RMSE and ≥ 0.05°/s MAE |
| Matched uncertainty | Both lower 2.5% percentiles of the matched fly bootstrap are above zero |
| Consistency | At least four of five flies improve on both errors over M |
| Influence | Both matched gains stay positive when any one fly is omitted |
| Timing | Beat reversed and 92-volume-old corrections on both errors, and beat M on both errors separately in the first half, second half and away from recent landmark jumps |

The magnitude thresholds are analytical floors chosen from development, without a known behavioral interpretation. In the timing check, a recent jump is an absolute bar rate above 1,500°/s in the preceding 100 samples including the current sample. Split each session at half its forecast windows, rounding down. Publish absolute-turn bins of 0–15, 15–40, 40–90, 90–180 and ≥180°/s for diagnosis only. Neither those bins nor future jump labels enter a prediction.

Report all 3,125 ordered resamples of five fly IDs via their exact percentile summaries, reselecting the strongest comparator at each draw. Include the joint interval and the intervals for each error. Report all 32 sign assignments as one-sided diagnostics against matched motion. Intervals over independently resampled flies cannot estimate between-day variability from one extra day. Even a pass with a joint interval crossing zero does not establish superiority to the best controls beyond these recordings.

## Single-use record

A clean local source commit includes this plan, the development account and implementation. The lock phase verifies the July 1 pilot, trains one final pair of movement trees and fixed regressions on July 1 only, and freezes their JSON, source hashes, data identities, thread settings and software versions. Commit only the lock next. The scoring phase requires exactly this successor and creates an exclusive start record before converting any July 3 channels. Each session yields one receipt with counts and sums of absolute and squared errors. Store the decision and completion hashes once. No retry, including a post-start failure. `scripts/toolkit.py pfl3-steering` verifies receipts. Adding `--development` replays only July 1.
