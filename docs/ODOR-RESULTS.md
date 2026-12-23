# The repeat-response test missed its gain and uncertainty thresholds

**21 December 2026 · Question 17 · failed confirmation.** For a known odor, we predicted where each registered region would rank in a later imaging session. Combining the same region’s earlier responses to that odor and to other odors lowered rank RMSE by **0.091 percentile points** against the stronger single history. We required at least 0.1. The interval included zero. This test does not establish a reliable benefit from adding the other odors.

The [development screens](ODOR-SCREEN.md), [plan](ODOR-PLAN.md), [lock](ODOR-LOCK.json) and [completion checksums](ODOR-CHECKSUMS.json) document the comparison. The plan was committed at `2cd44e9`. The only scoring run was at `2018b55`. It included all nine reserved 2024–25 flies on seven dates. Each contributed an earlier calibration panel and a separate panel of outcomes. Model weights were fixed from 11 other flies. This is within one study. The 102 repeated odor comparisons and 13,121 matched region observations are clustered within those nine animals.

## What changed

| Inputs from the earlier panel | Rank RMSE | Rank MAE | Spearman |
| --- | ---: | ---: | ---: |
| Both histories and optical controls | 0.264407 | 0.221185 | 0.3702 |
| Same odor and optical controls | 0.265320 | 0.221611 | 0.3647 |
| Other odors and optical controls | 0.273243 | 0.230284 | 0.3112 |
| Same rank and mean other rank | 0.268522 | 0.226076 | 0.3508 |
| Optical controls | 0.276394 | 0.233581 | 0.2831 |
| Rectified response following the paper’s convention | 0.279472 | 0.238843 | 0.2547 |
| Midrank | 0.288664 | 0.249991 | 0.0000 |
| Copy the previous rank | 0.331900 | 0.253659 | 0.3315 |

The smaller reduction in mean RMSE was 0.00091244, compared with 0.00116988 in development. Its 95% date bootstrap interval was **−0.000114 to +0.002059**. A difference of this size is small relative to the errors themselves. A positive rank correlation alone is a poor guide to prediction error. Copying the earlier rank preserved some ordering yet did worse than predicting the midpoint.

| Planned check | Result |
| --- | --- |
| At least 0.001 reduction | **Missed** |
| Positive date interval | **Missed** |
| At least two thirds of flies improved | 6/9 against same odor and 8/9 against other odors |
| Lower mean absolute error | Yes against both |
| Beat all nine other single-source alternatives | Yes |
| Both matched controls | 0/999 tied or better in each direction, plus-one rank 0.001 |
| Positive reduction after subtracting local tissue | +0.001432 |

The matched controls broke one association while retaining the fitted coefficients. Refitting the simpler models on development data gave much stronger comparisons. Shuffling shows dependence of the fixed predictor on those features. It does not show that adding them improves future predictions reliably across flies. The signed subtraction also passed its directional check. That was a sensitivity analysis and cannot replace the primary outcome.

## Dependence on animals and dates

Leaving one date out of the stored errors at a time gave gains of +0.000610 to +0.001412. The exact one-sided date sign-reversal diagnostics were 0.0703 against the same-odor model and 0.0234 against the other-odor model. Seven dates give limited precision. The two `apbp` records had a mean gain of −0.000835. Both were collected on the same day. Driver and recording date are confounded, so this comparison cannot identify a cell-type difference.

These are ranks of fluorescence in registered regions from the [Chan et al. study](https://doi.org/10.1016/j.celrep.2026.117911) and its [public release](https://doi.org/10.5281/zenodo.21821328). There is no simultaneous movement measurement. Shared registration, local optical effects and genuine neural response differences could all contribute. This outcome provides no test of a steering circuit, spike timing or wiring.

## Verify locally

```sh
backend/.venv/bin/python scripts/toolkit.py odor-rank
backend/.venv/bin/python scripts/toolkit.py odor-rank --development
```

The first command verifies the original local receipts, recomputes the decision from errors and writes a report. The second repeats date-held-out development on the earlier 11 files. Both commands are available through `run_toolkit`. The single confirmation is consumed. A separate script that is not in the repository recomputed all 16 model summaries for both channels, the date interval and the decision from per-odor errors and control arrays. It agreed. This cross-check does not independently validate the original imaging measurements.
