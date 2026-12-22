# Does the signed leg pattern repeat in another anatomical reconstruction?

**Local plan · 22 December 2026 UTC · question 37.** Use [BANC v888](https://doi.org/10.7910/DVN/7WTH1N) to predict one pattern per descending neuron type in [MaleCNS v1.0](https://male-cns.janelia.org/download/). Each pattern contains six estimates, one for each main leg nerve. The primary result is the smaller reduction in RMSE and MAE compared with the separately strongest references. The same frozen estimate must pass all seven checks below.

## What is new here?

The [neck-connective comparison](https://doi.org/10.1038/s41586-025-08925-z) and its [DNa02 analysis](https://github.com/flyconnectome/2023neckconnective/blob/main/code/3_DNa02_downstream.Rmd) already show recurring strong first-order partners across reconstructions. The [MANC analysis](https://doi.org/10.7554/eLife.96084) traces routes to motor cells and compares input-normalized paths. [BANC](https://doi.org/10.1038/s41586-026-10735-w) and [cross-volume alignment work](https://doi.org/10.64898/2026.06.14.732053) associate cell classes across datasets. Searches included papers, GitHub and Zenodo. We found no prior test of this specific residual and control panel. There is no claim of priority.

The question concerns where positive and negative **predicted** relay contributions concentrate *after removing the spatial pattern expected from the total sign balance and unsigned paths*. No relay identity is matched across reconstructions. The sources are named descending cells. There is no descending spike train, neural trace, optical signal, ball motion, response time or yaw to forecast. An anatomical label such as DNa02 does not supply the inputs or outcome of a steering filter. This comparison cannot establish when a foot moves or whether the VNC forecast predicts turns.

## Split and scope

- Development used the two sides of the one BANC reconstruction. The [pilot](RELAY-DEVELOPMENT.md) records what informed these choices.
- Confirmation uses a single [male reconstruction](https://doi.org/10.1016/j.cell.2026.08.015). Before the lock we checked its neuron annotations, file sizes, checksums and Arrow field names. We did not read connection values or per-body transmitter predictions. These two tables will each be decoded in one evaluation. An earlier MANC release would not supply another animal.
- Correspondence is conditional on the published labels. Type annotations can draw on anatomy and connectivity across datasets. The two reconstructions have different acquisition, segmentation, tracing and transmitter-prediction errors. There is no estimate of variability among animals and no sex comparison. A pass is limited to this particular transfer.

## Cells and links

Use the [pinned panel](../data/malecns/panel.json) in lexical order. Conventional names match `DN[a-z][0-9][0-9]`. Require one cell on each side in each catalog with agreeing published source and FlyWire type labels. Require traced male sources. Of 148 bilateral names, 146 satisfied the joint label requirements. Retain the 71 with at least ten distinct eligible leg-projecting interneurons contacted by each source side in **BANC only**. No selection, calibration, fitting or threshold search in the second reconstruction.

Keep VNC intrinsic interneurons and motor neurons in the main prothoracic, mesothoracic and metathoracic leg nerves. Use the anatomical leg label and side in BANC, and the motor subclass, exit nerve and soma side in MaleCNS. Exclude accessory nerves. In left front, middle, hind and then right front, middle, hind order there are 43, 60, 59, 42, 60 and 59 BANC motor cells. The corresponding male catalog has 41, 58, 62, 40, 58 and 60. Use all eligible motor cells in a pool, even those receiving no qualifying contacts.

Use individual predictions, BANC `neurotransmitter_predicted` and MaleCNS `predicted_nt`. No male type consensus, matched IDs or ground-truth overrides. Assign acetylcholine +1, GABA and glutamate −1. Other categories are excluded. If fewer than 70% of the male VNC interneurons have one of these three predictions, the measurement is uninterpretable. Stop as inconclusive. The signs are modeling assumptions. The descending cell itself supplies a unit input of unspecified transmitter.

For each directed pair require at least five contacts. Divide each weight by the receiving cell's total inputs before thresholding. Use the BANC v3 `post_count` and in MaleCNS sum all `weight` values onto the receiver in the full minimum-confidence 0.5 table, including weak and untraced senders. Aggregate duplicate male pairs before the threshold. No recurrence. Include all eligible relay cells with a qualifying motor connection when drawing controls, even if they receive no selected descending input.

## The six numbers

For each source side, multiply the two input fractions on each path to a leg motor neuron. Sum over intervening neurons and average over receivers in that leg. Compute this once with the relay signs and once with all signs positive. Divide each vector by the sum of the six unsigned entries. With no support, return zero.

Write the normalized vectors as signed `r` and unsigned `u`. Set `z = r − u × sum(r)`. Each row sums to zero. For example, if every destination has the same mix of relay signs, z is zero even when some receive many more contacts. Positive means more positive than the overall mix predicts. It does not mean the muscle contracts. Order coordinates as same-side front to hind, then opposite-side front to hind. Mirror the right copy into this order before aggregation. The target is the mean z of the two male copies. Zero-support rows stay in the denominator.

The source estimate starts from the two BANC vectors. To reduce the noise from copying one side, multiply their mean by one common factor frozen on BANC. For predictor x and the opposite BANC copy y, sum x times y across types, sides and coordinates. Divide by twice the summed squared norms of the per-type mean x. Clip to [−1, 1] and use zero for a zero denominator. For the signed model this is the Spearman–Brown formula applied to uncentered mirror agreement. This scaling is engineered. Its assumptions are not properties of these animals.

## Competitors and wiring controls

The ten deterministic references below compete for **each error separately**. Include the own-pathway control in the same table. For quantities comparable to z use the same BANC-only scalar rule as above, fitted separately for each. All averaging within anatomical strata occurs before projection.

1. No relayed contribution, giving zero. This is the direct-only model's prediction for the relay residual.
2. Direct descending contacts alone, input-normalized, averaged per motor pool, normalized to shares and centered across legs.
3. Centered unsigned relay shares.
4. Direct and unsigned fit. Predict the other BANC side from leg indicators, both shares, their products with a same-versus-opposite sign, their squares and their product. Ridge penalty 0.001. Exclude both copies of the predicted type from the fit and center each predicted vector. Average its two estimates, with no extra scalar.
5. Mean BANC pattern of all other types, with no extra scalar.
6. Replace retained contact weights by ones on both layers while keeping the relay signs.
7. Use the raw contact count on each layer while keeping the relay signs.
8. Replace each relay's vector of incoming descending inputs by the mean over its soma side, segment and sign.
9. Also match the relay's hemilineage when taking that mean.
10. Also match the bin of the number of eligible motor partners, with bins 1, 2–4, 5–9, 10–19 and 20 or more.

Run 499 draws in each of eight families, seeded by 20261222, family index and draw index. Each rearrangement acts on BANC alone. Use [the existing nulls](../backend/src/digitalfly/nulls.py) for permutation of relay-to-motor input fractions, directed in- and out-degree preserving rewiring without duplicate edges, relay sign permutation and resampling of descending targets among eligible relays. Also permute full descending input rows within side, segment and sign. Shuffle signs within side, segment and motor-degree bin. Permute the 71 complete calibrated predictions among type labels. Finally permute full descending input rows within side, segment, sign, hemilineage and motor-degree bin. The last preserves 837 anatomical strata in the development graph. For every wiring draw recalibrate its own scalar against unmodified BANC mirror targets before freezing. The type permutation retains the signed model's calibration.

Two sensitivity summaries are outside the competing set. The unscaled estimate measures the effect of calibration. Removing glutamatergic relays from both graphs tests dependence on an uncertain sign convention. Recompute both unsigned normalization and the BANC scaling in that sensitivity analysis.

## Scoring once

Give all 71 types the same weight. Compute each error over 426 numbers, taking the square root only after pooling squared differences. Count a tie within 1e−12 against the estimate. For each metric subtract the signed model’s error from the lowest reference error. The primary gain is the smaller of these two differences.

All seven conditions are required.

1. At least 60 types have five or more qualifying relays on **both** male sides.
2. The primary gain is positive beyond the tie tolerance.
3. In every family use `(1 + number with error no higher than the estimate) / 500` for each error. Take the larger probability and apply Holm over the eight family values. Every adjusted value must be at most 0.05.
4. RMSE and MAE must each drop by more than 10% relative to zero.
5. More than half the types must have lower RMSE and MAE than zero within their six coordinates.
6. Both errors must beat zero after dropping DNa01, DNa02, DNg13 and DNp09. They must also beat zero after removing the ten strongest contributors for each error separately, ranked by reduction of per-type squared or absolute error.
7. Both errors must beat zero in the matched analysis excluding glutamate.

These probabilities describe the specified rearrangements of one graph. They do not provide independent-animal confidence intervals. The eight families and the sensitivity checks form one decision.

The sole lock records the code, this plan, both source inventories, BANC development result and every prediction before outcome access. Only its immediate commit can score. Write the exclusive start receipt before reading either reserved table. A failed read or inconsistent structure consumes the attempt and leaves an inconclusive result. Save the selected contact counts under compact indices, the target vectors, inventory, decision and hashes once. A separate calculation can check the sums from those selected paths without returning to the raw connectome. The public command and agent recalculate the result from these receipts only. Neither can initiate a second score.
