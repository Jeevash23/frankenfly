# Direct contacts and a grooming prediction beat the signed projection

**21 December 2026 · Failed the planned comparison.** The signed BANC model scored **0.413** for agreement with the line-by-leg pattern of movement. Direct descending contacts scored **0.530**. A rule that predicted a front-leg preference for the antenna-grooming line and equal shares elsewhere scored **0.695**. These are similarities from −1 to +1 after removing common line and leg effects. They are neither accuracy percentages nor proportions of variance explained.

The [design](LEG-DESIGN.md) and [decision](LEG-PLAN.md) preceded the [lock](LEG-LOCK.json). One run at `f23e14d` read the reserved outcomes and wrote the [receipt checksums](LEG-CHECKSUMS.json). The rule required all six checks. None passed. This closes the question for the selected model and data. These recordings now count as exploration data.

## What was tested

[The archive used here](https://doi.org/10.7910/DVN/6IL0X3) is from [Braun et al.](https://doi.org/10.1038/s41586-024-07523-9). Four pilot flies were kept out of the comparison. All **29 reserved flies** passed, comprising 31 supported headless sessions and 310 stimulus pulses. All planned sessions and pulses were usable. Two flies had two eligible sessions each. Pulses were averaged within session, then sessions within fly, then flies within line. The analysis compares **five profiles**, with uncertainty over flies within those fixed lines. It does not have 310 independent tests of wiring.

Compare the change in speed at the right front, middle and hind tibia–tarsus landmarks relative to a thoracic reference. The trajectory processing included centered smoothing. The comparison used separated 2.5-second windows with a 0.5-second gap from onset on each side. It does not measure individual muscle forces, order of recruitment, spike timing, steering or performance in freely walking flies.

## The full comparison

The 95% bootstrap interval was **−0.036 to 0.698** for the signed projection across 10,000 within-line fly resamples. Of 120 assignments of predicted profiles to actual lines, **19** matched or exceeded its similarity, including the correct assignment. For the structural draws the table gives the median and one-sided rank including ties with the plus-one correction. The own-pathway row keeps only direct motor contacts.

| Prediction or control | Signed similarity | Rank p | Unsigned similarity | Rank p |
| --- | ---: | ---: | ---: | ---: |
| Measured BANC | 0.4130 | — | 0.4166 | — |
| Own pathway | 0.5302 | — | 0.5302 | — |
| Weight permutation | 0.3713 | 0.182 | 0.3966 | 0.270 |
| Degree-preserving rewire | 0.2785 | 0.060 | 0.2700 | 0.021 |
| Sign shuffle | 0.4077 | 0.390 | 0.4166 | 1.000 |
| Target shuffle | 0.4207 | 0.526 | 0.4154 | 0.499 |
| Targets matched for segment and sign | 0.4228 | 0.575 | 0.4201 | 0.521 |
| Exact line permutations | — | 0.1583 | — | 0.1833 |
| Movement immediately before stimulation | −0.1137 | — | −0.1137 | — |
| Earlier movement trend | −0.4972 | — | −0.4972 | — |
| Simple grooming prediction | 0.6950 | — | 0.6950 | — |
| Bilateral differential linear reference | 0 | — | 0 | — |

The largest structural rank for the primary model was 0.575, above the required 0.05. **574 of 999** shuffles within segment and sign matched or beat the score. The unsigned comparison against degree-preserving rewires alone had rank 0.021. It was secondary and weaker than multiple other controls. Sign shuffling leaves unsigned weights unchanged. The equal bilateral DNa02 assumption cancels in a Rayshubskiy-style difference filter, so the zero row is analytical. The archive provides no spike trains for that comparison.

## What drove the apparent agreement

The columns below show the most positive observed change. If a line suppresses motion at two legs, even a near-zero change in the other leg can win. The last column is the planned diagnostic of removing one entire line and re-centering the remaining four.

| Line | Flies | Pulses | Largest prediction | Most positive change | Similarity without line |
| --- | ---: | ---: | --- | --- | ---: |
| DNa01 | 5 | 60 | Middle | Hind | 0.508 |
| DNa02 | 5 | 50 | Front | Middle | 0.527 |
| DNb02 | 7 | 70 | Hind | Front | 0.586 |
| DNg14 | 7 | 70 | Hind | Hind | 0.309 |
| aDN1 | 5 | 60 | Front | Front | −0.076 |

Only **two of five** largest changes matched. aDN1 contributed much of the agreement. DNb02 was a clear counterexample. The model put about 70% of the relative drive at the hind leg, while the largest observed increase was at the front. Similarity in camera coordinates without the thoracic reference was 0.497. Neither diagnostic changes the decision.

This rejects an advantage for the particular signed, short-path, motor-pool readout under the specified controls. It does not establish that wiring has no function or that direct connections alone cause the measured movements. The link from a weighted path to speed, driver expression, support from the ball and projection of motion into one camera view are all limitations.

## Verification

The second generation of the 4,997 graphs (measured, direct and 5 × 999 randomized) reproduced every development digest and prediction before scoring. A separate calculation from the sealed per-session speeds and predictions used centering matrices and permutations of the observed rows. It reproduced the primary and direct similarities, both assignment ranks, all ten shuffle counts and the bootstrap endpoints. No confirmation table was reopened.

From the repository root run `backend/.venv/bin/python scripts/toolkit.py leg-response` or open `legs21-transfer` under **Experiments → Reports**. The four pilot records are available separately as `legs21-development`. New reports verify checksums and the decision from saved measurements. They cannot run the one-use driver.
