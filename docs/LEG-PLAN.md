# Locked comparison of descending pathways and right-leg movement

**Question 10 · one test.** The [design inventory](LEG-DESIGN.md) gives the five input types, source selection, development records and limits of the shared data. The reserved list was fixed before acquisition from the source metadata. Only the four development flies may be opened before the lock. None of them contributes to confirmation.

## Outcome and weighting

Before access, verify both CSVs, all 33 file checksums, the unique fly identifiers, line, conditions and the reviewed BANC correspondence. The four pilot tables exercise the reader. The reserved archives must remain unopened until scoring. Use the supported headless sessions at nominal power label 10 in [the list](../data/recordings/leg-selection.json). Work only with 100 Hz frame tables from verified archives. Do not execute pickled objects. The source index and marker channel determine the level. The 2D trajectory for each right tibia–tarsus joint is relative to the simultaneously tracked front coxa–femur landmark. Compute speed as 100 times the Euclidean length of a single frame displacement, in pixels per second. This is movement in the image, not a joint angle or force.

Use the digital stimulus’s first positive frame as zero. Compute 250 displacements from frame −300 to −50 and 250 from +50 to +300. The immediately preceding 250 displacements (−550 to −300) provide a trend control. Equal-weight the usable pulses within each session. For the resulting three-vector of speeds, take during minus before, divided by the sum of all six speeds. If all speeds are zero, use three zeros. Average these contrasts equally over sessions within fly and then over flies within line. No response threshold and no fitting against outcomes. The largest change picks the most positive value, even when all three changes are negative. A tie within 10⁻¹² counts as no match.

Require a finite monotonic timestamp with median step within 0.2 ms of 10 ms. Require a complete binary pulse train with rising and falling edges exactly matching the supplied start and stop markers. Require a median stimulation power label of 10 and duration of 480–520 frames. Exclude a pulse for an incomplete window, another pulse in its baseline, frame intervals outside (8, 12) ms, a missing selected coordinate or a step of at least 80 pixels on an axis in the window. Require five valid pulses per session. Preserve the reasons for missing session tables or invalid records. A fly with no eligible session contributes no outcomes. Fewer than three flies in any line makes the test inconclusive. Integrity failures or duplicate tracks halt scoring without a replacement run.

## Wiring and assumptions

Use the full-graph implementation in `leg_projection.py`. Take edges with at least five contacts, excluding autapses, weighted by their share of all inputs to each target. Restrict internal propagation to intrinsic VNC cells with a sign assignment. Keep both sides’ motor pools in the control graph. Let `B` be descending drive, `W` the signed internal and motor matrix and `M` the motor rows. Compute the magnitude at each motor cell as `abs((B + W B + W W B)[M])`. Average within each right leg, then divide by the sum over the three legs. A zero sum predicts equal shares. These are relative drive predictions. Repeat the same calculation with absolute weights and inputs, an unsigned direct and indirect reach benchmark analogous to short-path maps.

Generate **999 draws per family** from seed 20261222 for both models on identical graphs. Keep direct inputs to motor cells in the usual controls. Use the default weight, degree, sign and target draws in `digitalfly.nulls`. In addition, shuffle the entire rows of descending drive among relays of the same neuromere and sign, keeping shared targets together. The own pathway uses direct drive only. No removal of adverse controls, missing support or ties. All rows and draws are fixed before scores.

## Measure and decision

The one primary measure is similarity between the signed model on measured wiring and the observed **line-by-leg interaction**. For each matrix subtract the row means and then the column means, flatten, and take cosine similarity. This removes effects common to one leg or one line. Zero interaction gives zero similarity. The 15 entries are not independent replicates. We test the entire spatial pattern.

For label assignment enumerate all 120 permutations of the five rows, keeping each row intact. Include the identity. Count scores at least as high as measured divided by 120. For each shuffled family count scores at least as high as measured, add one, and divide by 1,000. For both ranks use a tie tolerance of 10⁻¹². These are tests against specified nulls. Their validity as biological significance tests would require exchangeability that the experimental design cannot guarantee.

The single decision requires every condition below.

1. The lower endpoint of the 95% percentile interval for similarity exceeds zero. Use 10,000 resamples with replacement of flies within each line, seed 20261223, holding the five lines fixed.
2. The exact assignment rank and the largest of the five structural rank probabilities are at most 0.05.
3. The measured signed model strictly beats direct drive only, unsigned reach, the pre-stimulus speed share, the pre-stimulus trend, the functional prior and zero interaction. Use the same tolerance for strict superiority.

The functional prior assigns a front-leg preference to the antennal-grooming line aDN1 and equal shares elsewhere. This is an engineered translation of the published grouping, not a quantitative prediction by the authors. The trend uses the same change formula on the two pre-stimulus windows. A constant profile is the neutral reference. The Rayshubskiy differential DNa02 linear comparator with equal bilateral drive has identically zero input difference. It supplies no leg contrast. The intervention label is not a spike train and yaw is not the endpoint. There is no recording-based firing-to-yaw test in this assay.

Show the entire null summary for **both** models. For unsigned reach, a sign shuffle is an exact tie by construction. Also report the number of largest-leg matches, results with each line removed, and similarity in camera coordinates without body subtraction. These are diagnostics only. Any gate failure is a negative result. No selection among secondary measures, changed test set, or follow-up rescore is allowed.
