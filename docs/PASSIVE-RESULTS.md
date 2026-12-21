# Copying the earlier response beat the fitted model

**21 December 2026 · Question 22 · the locked comparison failed.** In seven reserved recordings, adding the matched response beat the strongest unmatched reference by **0.00379 mV RMSE**. The target was 0.020 mV. The approximate 95% recording bootstrap interval spanned −0.08848 to +0.08087 mV. **Five of eleven checks passed.** Copying the change measured on the first sweep gave lower error than the fitted model on five of seven recordings.

The [plan](PASSIVE-PLAN.md) and code were committed at `7472f2c`. The only change at `ca58d4e` was the [lock](PASSIVE-LOCK.json). One scoring run produced [checksums](PASSIVE-CHECKSUMS.json) and 148 paired movements across seven distinct IDs in the [Agrawal release](https://doi.org/10.5281/zenodo.4307018). Every eligible ID contributed. ID 11 had been excluded by count mismatch before reading its signals. Each recording received equal weight. None of the seven test recordings fitted any coefficient. Their first responses and measured leg motion were inputs. All scored records are now exploratory.

## What transferred

| Information available | Mean recording RMSE (mV) | Mean recording MAE (mV) |
| --- | ---: | ---: |
| No change | 1.07545 | 0.83007 |
| Normalized position by direction | 0.70575 | 0.54647 |
| Measured movement | 0.84065 | 0.64723 |
| Nearby responses on sweep one, strongest unmatched | 0.64426 | 0.49166 |
| Movement, baseline and nearby responses | 0.74756 | 0.57041 |
| **Add the response at the same step, primary** | **0.64047** | **0.47919** |
| Copy the change on sweep one | 0.50449 | 0.36050 |
| Average the first change and the development step mean | 0.55684 | 0.42103 |
| Observe the onset of the new response | 0.34121 | 0.25841 |
| Observe the onset and include the earlier response | 0.32863 | 0.24787 |

A model can appear to gain 0.107 mV by adding a measured response to its own otherwise identical regression. Comparing against the best of the twelve alternatives nearly erased this gain. The simple neighborhood estimate, which had trailed the regression in development, also transferred better than that regression. The two onset rows have extra information. They cannot be used as evidence that voltage was anticipated before movement.

## Why the decision failed

| ID | Camera (Hz) | Pairs | Primary gain vs nearby responses (mV) | Gain after omitting ID (mV) |
| ---: | ---: | ---: | ---: | ---: |
| 8 | 75 | 22 | −0.02148 | +0.00800 |
| 9 | 75 | 22 | −0.22751 | +0.04234 |
| 10 | 75 | 22 | −0.07331 | +0.01664 |
| 12 | 50 | 21 | +0.02272 | +0.00064 |
| 13 | 50 | 20 | +0.11040 | −0.01398 |
| 14 | 50 | 20 | +0.12467 | −0.01635 |
| 15 | 50 | 21 | +0.09106 | −0.01075 |

Coverage, lower absolute error against the unmatched references, both 100 ms shifts, the assignment diagnostic and the onset comparison passed. The true assignment ranked first among all 144 within-camera-rate substitutions on their shared positions. This diagnostic preserves most inputs and tests only the contribution of an earlier response residual. It does not test total prediction accuracy.

The gain threshold, positive interval, paired sign-flip criterion, consistency, single-recording omissions and comparison to simpler matched methods all failed. The largest paired tail was 0.46094. Only four of seven improved. The split by frame rate coincides with the order of the records. This small group cannot establish a camera effect.

A separate program reconstructed every metric from saved errors, enumerated all 823,543 ordered recording bootstrap samples, checked the 128 sign patterns for each reference and recomputed all 144 assignments. It reproduced all eleven decisions. No raw test traces were reopened for this check.

## What might explain the reversal?

These are descriptive checks after scoring. In development the fitted model beat copying in all seven recordings. Mean response RMS rose from 0.707 to 1.075 mV in the reserved set. Fitted predictions averaged 0.792 mV RMS, compared with 1.031 mV for the first sweep itself. The regression underestimated the typical size. It also missed some of the shape. Average within-recording correlation with the outcome was 0.779 for the fit and 0.842 for copying. The largest loss against the neighborhood method was in ID 9, where the model actually **overestimated** RMS. A single gain correction would miss this problem.

Two of the later files, IDs 12 and 13, had positive adjacent voltage-difference correlations of +0.126 and +0.039 in quiet windows. The other five were negative. This suggests the signal statistics changed across recordings. It cannot identify a particular centered filter. There is no latency claim. Shifting the voltage clock earlier or later gave gains of 0.00816 and 0.00306 mV. Neither reached the floor.

The [original study](https://elifesciences.org/articles/60299) established direction-dependent position tuning. This additional negative comparison concerns the predictive model and threshold. The copied response and assignment results motivate a narrower question about repeatable response shape. They do not rescue the joint test. Apparatus, mechanics and recording differences are inseparable from cell identity here. There is no evidence from this experiment about steering or the superiority of a simulated cord.

## Open the evidence

Run `backend/.venv/bin/python scripts/toolkit.py leg-voltage` to check the saved receipts and regenerate a table of all 19 methods. Adding `--development` recomputes only the seven early folds. The verification command requires the local receipts but reads no raw test series.
