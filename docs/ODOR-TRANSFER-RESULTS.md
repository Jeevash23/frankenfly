# The cross-study benefit was small and sensitive to recording date

**21 December 2026 · Question 18 · failed, line closed.** This was the second confirmation about the predictive value of other odors. [The first failed](ODOR-RESULTS.md) on different dates within one study. The source model here used only measurements shared across laboratories, with a blank and pre-pulse fluctuations as controls. Combining histories reduced rank RMSE by **0.046 percentile points** relative to the best single-history reference. The approximate 95% interval ran from −0.188 to +0.167 percentile points. **Three of seven requirements passed.** Neither study will be used for another test of this hypothesis.

## Evidence boundary

The [plan](ODOR-TRANSFER-PLAN.md) and source were committed at `fa88ff0`. The [lock](ODOR-TRANSFER-LOCK.json) was the only change at `f6a9585`. The one scoring run completed for all six eligible [Campbell recordings](https://doi.org/10.5281/zenodo.8166598), with 40 odor repeats and 5,456 matched region pairs. Each recording supplied one earlier panel as input. All coefficients were fixed from 11 early [Chan recordings](https://doi.org/10.5281/zenodo.21821328). No response from another laboratory was used to estimate coefficients. One separate Campbell pilot informed file handling and the timing check. One supplemental file had no second active odor and was excluded on metadata.

The group identifiers are derived from file labels. Four records share an internal folder name. Independence of animals cannot be verified from those names. The cluster count is five, so the interval has limited precision. Every included file had a smooth pre-stimulus signature, with lag-one step correlations of +0.325 to +0.381. The shift check addresses clock convention. No timing or motor claim is supported.

## What drove the outcome

| Prediction from earlier responses | Mean recording RMSE | Mean recording MAE | Spearman |
| --- | ---: | ---: | ---: |
| Combined with blank, primary | 0.272882 | 0.230458 | 0.2977 |
| Same odor with blank, peak and threshold | 0.273344 | **0.230445** | 0.2924 |
| Same odor with blank | 0.274427 | 0.231430 | 0.2909 |
| Other odors with blank | 0.285442 | 0.243546 | 0.1696 |
| Blank and pre-pulse variation | 0.291352 | 0.249867 | 0.0846 |
| Midrank | 0.288667 | 0.249991 | 0.0000 |
| Combined without blank, secondary | 0.272357 | 0.230405 | 0.2992 |
| Same history plus mean of others, secondary | 0.272381 | 0.230025 | 0.2965 |

The reference with peak information adapted the [Campbell detection criterion](https://pmc.ncbi.nlm.nih.gov/articles/PMC3685844/). It was strongest among the 14 references on both RMSE and MAE. Including it mattered. Against the simpler same-odor history, the reduction was 0.155 percentile points. Against the stronger reference it fell to 0.046. Even the stronger reference lost on RMSE in four of six files, yet the mean absolute error was marginally **worse** for the combined predictor. Simpler joint variants scored slightly better on some metrics. These secondary readouts cannot replace the locked choice.

| Requirement | Observed | Met |
| --- | --- | --- |
| Gain of at least 0.100 percentile points | +0.046 | No |
| Lower interval endpoint above zero | −0.188 percentile points | No |
| At least four of six improve against each reference | Minimum four | Yes |
| Lower mean absolute error against all | 0.230458 versus 0.230445 | No |
| Positive after deleting any one date or internal folder | Minimum −0.0051 percentile points | No |
| Both matched controls | 0 of 999 tied or better per direction, rank 0.001 | Yes |
| Positive when advancing the sample clock | +0.115 percentile points | Yes |

Removing date label `09042009` or `110109` reversed the gain. The nominal comparison fixes the outcome. Choosing the shifted time, dropping records, or switching predictors based on these results would change the question. The matched controls disrupted the fixed predictor’s inputs. Their performance cannot show that a simpler predictor with its own calibrated parameters is inferior.

## Verification

The [completion record](ODOR-TRANSFER-CHECKSUMS.json) binds the start receipt, per-recording scores and decision to this lock. A second implementation recomputed 18 model summaries for both sample clocks, control counts, all five date omissions and three inner folder omissions, the group interval and all seven checks from the saved losses. It agreed with the decision. It did not reopen the optical files or validate the original registration.

```sh
backend/.venv/bin/python scripts/toolkit.py odor-rank --cross-study
backend/.venv/bin/python scripts/toolkit.py odor-rank --cross-study --development
```

The first command verifies receipts. The second evaluates only the earlier Chan source. The toolkit and MCP cannot start a new confirmation.
