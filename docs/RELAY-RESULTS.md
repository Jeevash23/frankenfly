# Where a leg pathway carries more or less predicted inhibition

**22 December 2026 UTC · one locked anatomical transfer · passed all seven checks.** The signed relay estimate trained on the female BANC reconstruction predicted a pattern in the male reconstruction across 71 named descending neuron types. It reduced RMSE by **4.26%** and MAE by **6.21%** compared with the closest reference, which used raw contact counts with the same inferred signs. The advantage over that reference was concentrated in a subset of types.

**Correction, 22 December 2026, after the decision.** An independent rebuild from the raw files gave the same errors and the same male pattern. The lead over raw contact counts is not secure. Resampling the 71 types gives an RMSE gain of 0.0021 with a 95% interval of −0.0024 to 0.0065, and an MAE gain of 0.0022 with an interval of −0.0010 to 0.0055. The gain over the lineage and degree mean holds (RMSE 0.0066, 0.0026 to 0.0107). Two near neighbours should be read beside this page. [Albayrak](https://doi.org/10.5281/zenodo.25104956) compares the inhibitory share of relays from descending neurons in the same two animals. [Modi](https://doi.org/10.5281/zenodo.24550559) tests how far a simulated descending neuron screen repeats across three connectomes. Read this result as a wiring pattern that repeats between two animals.

These are two wiring diagrams with related annotations. There were no measured muscle responses or turning traces in this comparison. The result gives no new evidence that a connectome-based model beats motion history on a living fly. See the [separate 150 ms steering test](PFL3-RESULTS.md).

## What did we ask?

If a descending neuron sends more relay input to the front leg, that alone does not tell us whether the mixture of positive and negative paths is different there. We estimated the signed contribution to each of six leg motor pools and subtracted the contribution expected from that pool's share of unsigned input and the source's overall balance of signs. The residuals sum to zero. They have no time or velocity units.

The [development screen](RELAY-DEVELOPMENT.md) used left and right in BANC. It fixed the relative leg order, ten reference models, 71 descending neuron types, one calibration factor and 3,992 shuffle predictions. The male weights and per-neuron transmitter predictions were unopened until the plan and predictions had been committed. We used no relay or motor identity matches between volumes. The descending type labels and some upstream annotation procedures are related across datasets. This is a transfer conditional on those labels.

[The plan](RELAY-PLAN.md) was committed in `3946bcd`, [the lock](RELAY-LOCK.json) in `cb660c2`, and [the single result receipt](RELAY-CHECKSUMS.json) in `3d10f95`. All predictions have equal weight per type and leg, with left and right reflected into same-side and opposite-side coordinates before averaging. The 426 coordinates belong to one comparison of two specimens.

## Errors in the second reconstruction

| Estimate | RMSE | MAE |
| --- | ---: | ---: |
| **Signed, normalized relay paths** | **0.047223** | **0.033811** |
| No relay contrast | 0.064084 | 0.044621 |
| Direct contacts | 0.062563 | 0.043446 |
| Unsigned relay shares | 0.062210 | 0.043272 |
| Fit to direct and unsigned shares | 0.062365 | 0.043487 |
| Other types’ mean | 0.064169 | 0.045177 |
| Unweighted links, signs retained | 0.049862 | 0.036073 |
| Raw counts, signs retained | 0.049325 | 0.036050 |
| Segment mean | 0.063516 | 0.044182 |
| Lineage mean | 0.059104 | 0.041868 |
| Lineage and degree mean | 0.053854 | 0.037487 |
| Unscaled signed estimate, diagnostic only | 0.052386 | 0.037336 |

The raw-count model was the closest competitor on both measures. The RMSE reduction was 0.002102 and the MAE reduction was 0.002238. The **primary margin was +0.002102**. Compared with zero, RMSE fell 26.31% and MAE fell 24.23%. The unscaled estimate lost to counts. This result applies to the complete normalized estimate with its BANC-derived calibration. It does not isolate normalization by itself as the cause.

## How much depends on the wiring?

Each family uses 499 precomputed alterations to BANC. The control draws kept the original male target fixed. Ties count against the estimate.

| Wiring alteration | Mean RMSE | Mean MAE | Draws meeting RMSE / MAE | Adjusted comparison |
| --- | ---: | ---: | ---: | ---: |
| Permute weights | 0.052316 | 0.037211 | 0 / 0 | 0.016 |
| Preserve directed degrees | 0.064015 | 0.044763 | 0 / 0 | 0.016 |
| Permute transmitter signs | 0.063893 | 0.044547 | 0 / 0 | 0.016 |
| Reassign descending targets | 0.064074 | 0.044765 | 0 / 0 | 0.016 |
| Match side, segment and sign | 0.063843 | 0.044555 | 0 / 0 | 0.016 |
| Shuffle signs locally | 0.063901 | 0.044572 | 0 / 0 | 0.016 |
| Permute type labels | 0.083085 | 0.061581 | 0 / 0 | 0.016 |
| Match lineage and motor degree as well | 0.054990 | 0.038794 | 0 / 0 | 0.016 |

Each of the eight larger add-one probabilities was 1/500. Holm adjustment gives 0.016 within this one panel. These are model-based comparisons to the specified wiring perturbations, subject to their exchangeability assumptions. They are not probabilities for a population of animals or a correction across the whole research ledger.

All 71 types had at least 18 eligible relay contacts from each male copy, above the five needed for coverage. The male graph supplied 4,923 leg-projecting relay cells, 319 motor cells and 24,348 relay-to-motor edges. The two releases have different synapse counts and proofing procedures. In both, positive acetylcholine and negative GABA and glutamate are modeling choices. Excluding glutamate from both graphs reduced errors to 0.050037 and 0.034864 against the corresponding zero errors of 0.060703 and 0.041854.

## How widespread is the effect?

The locked breadth and influence rules compared with **zero**. Both errors were lower for 51 of 71 types. Dropping DNa01, DNa02, DNg13 and DNp09 left gains of 0.016328 and 0.010205. Even dropping the ten strongest contributors to each error reduction separately left gains of 0.005797 and 0.004222.

**Additional description after the decision.** Against **contact counts**, the normalized estimate lowered RMSE for 39 types, MAE for 41, and both errors for 39. Thirty types improved on neither. Removing one type at a time preserved both gains. Removing the largest contributors separately for each error shows the limit.

| Removed from the comparison against counts | RMSE gain | MAE gain |
| --- | ---: | ---: |
| None | +0.002102 | +0.002238 |
| Any one, worst case | +0.001313 | +0.001701 |
| Five largest contributors | −0.000966 | +0.000173 |
| Ten largest contributors | −0.003210 | −0.001418 |

These rows are descriptive. They use different sets for the two metrics and do not change the locked decision. For familiar steering neurons, the per-type errors were as follows.

| Type | Signed RMSE / MAE | Counts RMSE / MAE | Zero RMSE / MAE |
| --- | ---: | ---: | ---: |
| DNa01 | 0.04945 / 0.03856 | 0.05102 / 0.04557 | 0.05303 / 0.04681 |
| DNa02 | 0.03671 / 0.03047 | 0.04553 / 0.03340 | 0.05218 / 0.04373 |
| DNg13 | 0.07168 / 0.05928 | 0.06477 / 0.05381 | 0.08188 / 0.06109 |
| DNp09 | 0.02528 / 0.02125 | 0.05693 / 0.05246 | 0.09809 / 0.08167 |

For DNa02 the same-side front leg had a positive predicted residual and the other two same-side legs had negative ones in both reconstructions. The individual amplitudes differ substantially. For DNg13, counts did better on both errors. These illustrative rows are not separate tests of function.

## Could a third reconstruction repeat the test?

The [FANC annotation check](../data/fanc/LICENSE.md) stopped before inspecting any synapses. In the three v1816 annotation tables, 69 of the 71 exact names have two distinct root IDs. DNg16 and DNp38 each have one. Only the left front and right middle main leg nerves appear in the peripheral-nerve tags, and just one of 79,639 valid neuron-information rows has a fast-transmitter tag. These tables cannot supply six matching pools and signs for individual relay cells. Inferring signs from lineage would change the target. This is a limitation of the checked files and matching rule. It does not imply missing anatomy. There is no independent third result.

## Recheck locally

Run `backend/.venv/bin/python scripts/toolkit.py relay-map` to verify the sealed arrays, recalculate the seven checks and export a CSV of all 426 comparisons. The agent can use `run_toolkit` with `relay-map`, followed by `get_report` for the saved ID and 71 rows. In **Experiments → Reports**, search for `relay22-result`. Use **By nerve** to switch type or compare raw counts, **Errors** for the reference list, **Shuffles** for the rearrangements and **Influence** for the later sensitivity check.

A second implementation used scalar arithmetic from the selected contact counts, computing positive and negative path sums separately. It reproduced the six-component vectors, the BANC scaling with and without glutamate, the full error table, every shuffle count and the seven decisions. It did not re-read the original male connectivity. The local archive includes the verifier and a per-type comparison table.
