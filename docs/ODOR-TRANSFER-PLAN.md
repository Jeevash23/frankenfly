# Can a response history transfer between imaging studies?

**Question 18 · 21 December 2026.** This is the second and final planned test of the same scientific line as [the unsuccessful nine-fly comparison](ODOR-RESULTS.md). Its earlier decision stands. Here the instruments, timing, panel and background measurements differ. The model can use only features common to both studies. Even success could establish at most a predictive association between measured signals. The specific multi-channel comparison in question 17 cannot be repeated on this archive.

## Sources and prior comparisons

We checked the published work, Zenodo and GitHub before starting. [Campbell et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC3685844/) describe odor identity and behavioral comparisons, cell-body region selection, the mean response between 0.5 and 4.5 seconds, and a peak criterion based on five samples and 2.33 baseline standard deviations. [Srinivasan et al.](https://journals.plos.org/plosbiology/article?id=10.1371/journal.pbio.3002206) analyze reliable and variable responses and their different roles in discrimination. Their data availability section names the repeated-stimulus recordings used here. [Chan et al.](https://doi.org/10.1016/j.celrep.2026.117911) investigate odor grouping. We did not find this exact source-to-destination prediction of response ranks from a single earlier panel. The search does not establish novelty.

The source is the [Chan release](https://doi.org/10.5281/zenodo.21821328). Fit only the [11 early recordings](../data/recordings/odor-dates.json). No later Chan response is reused. The destination is the [Campbell release by Srinivasan et al.](https://doi.org/10.5281/zenodo.8166598). Both optical datasets are CC BY 4.0. See [source hashes](../data/recordings/odor-downloads.json) and [destination hashes](../data/recordings/campbell-downloads.json).

### Separation and timing

Before acquiring the new recordings we assigned the main file to a **format and timing pilot only** and reserved all seven supplementary files. The main file never contributes an outcome, fit or comparison. It is gzip-compressed tar despite a zip filename. The supplement is a plain tar containing uncompressed tar archives. Recordings and selection were checked using member names and sizes, schedules, frame and region counts from delimiters, and SHA-256 checksums. No supplementary optical values, threshold calls, reliability classifications or correlation tables were read as numbers before the lock. We verified a distinct digest for each of the 199 supplementary trial files. The locked reader separately checks for duplicates across the selected trials and main file.

The paper reports typical measurements near 3.8 Hz. The pilot header gives 0.42966 s per frame and onset at 7 s. Its 124 regions have 44 frames per trial. On pre-stimulus samples ending more than 1.5 s before the nominal valve time, the pooled lag-one correlation of standardized traces was 0.714. First differences correlated at **+0.364**, compared with −0.460 for synthetic independent noise, −0.105 for an autoregression of coefficient 0.8 and +0.436 for independent noise after a centered Gaussian of width one sample. The two neighboring steps near the beginning and end of each trial correlated at 0.976 and 0.975. Across trial boundaries the corresponding step correlation was −0.030. The mean signal had already risen by the sample 0.13 s before nominal onset.

The pilot strongly suggests within-trial processing. Neither autocorrelation nor the paper’s separate detection routine identifies the transfer function of the stored arrays. Treat these traces as potentially centered. Check pre-stimulus correlations against additional centered smoothing on every reserved recording **inside the scoring run before constructing any predictors**. Never use a within-trial lead, trial count inferred from activity or future-target mask as a feature. Compare separate complete trials. The nominal time is zero-based sample index times the header period minus the header latency. A required sensitivity check shifts that time forward by one sample, keeping all coefficients fixed. No latency or causal conclusion is possible. Shared registration may incorporate multiple trials. No contemporaneous motion or paired local-tissue channel is available. The blank, the region’s own earlier response and its pre-pulse fluctuations provide controls for some shared variation.

### Eligibility

One supplemental file, `10062010`, has just one active stimulus, isoamyl acetate, plus an empty trial. There is no other active odor from which to construct its alternative history. Exclude it on metadata alone. Use all six remaining files. The first block is one occurrence of each label, including the blank. The next block contains each label again in a separate trial. Score all shared active labels in the second block. Never substitute a different trial, block, animal or release. Later trials in `110107_1` have incomplete region axes beginning at trial 23. Both planned blocks finish at trial 16.

| Outer recording label | Active odors per panel | Original regions | Frames | Period, seconds |
| --- | ---: | ---: | ---: | ---: |
| 09042009 | 7 | 161 | 32 | 0.59778 |
| 110106_4 | 5 | 149 | 70 | 0.26199 |
| 110107_1 | 7 | 107 | 70 | 0.26199 |
| 110108_2 | 7 | 136 | 70 | 0.26199 |
| 110109_1 | 7 | 137 | 70 | 0.26199 |
| 110109_2 | 7 | 132 | 70 | 0.26199 |

The unit is the outer **recording**. The five date prefixes provide groups, keeping the two `110109` files together. Four files reuse the same internal directory label even though their data differ. We cannot establish animal independence from these names. Also omit each of the three internal folder names as a whole in a required influence check. All six recordings and all 40 active-odor pairs are required. If any is unusable the attempt is inconclusive and consumed.

## Common response definition

On source data choose the first two usable sessions with at least seven active odors, requiring a usable oil trial in the first. Omit within-session duplicate odor keys. Treat `oil`, `empty` and `paraffin-oil` as the designated blank for their respective protocols. These are procedural controls, without an assumption of zero response. A panel is formed independently. For each presentation use its own guarded mean in [−7.5, −1.5) seconds. On the raw source divide by that positive mean and subtract one. On the signed destination data subtract the guarded mean. Average the result in [0.5, 4.5) seconds. Use available samples when a window extends beyond the trace.

Require finite coverage of at least the greater of three or floor(60% of baseline frames), and the greater of two or floor(65% of response frames). Reject infinite values. Require 90% region coverage per included stimulus. Take the intersection of usable regions within each panel, including the earlier blank only. Require at least 20 regions in each panel and 20 shared indices. For each stimulus rank each summary among its panel’s regions, with midranks for ties. Center (rank − 0.5) divided by the number of regions at zero. Center predictions on the full earlier region set before matching to the later data. The earlier panel is an input for each new recording. No model parameter is estimated from any Campbell file.

Features include the mean signed response rank, peak, and four one-second bin ranks. Use the closest time sample to the midpoint if acquisition misses a bin, or the trial mean if those samples are masked. Pre-pulse variables include the baseline standard deviation and final two guarded baseline samples’ mean, using zero when both are missing. For each history include the cube and absolute value of the mean rank and its interaction with average pre-pulse variability on the other odors. The same-odor history uses the named earlier response. The other-odor history averages ranks over the other active stimuli and also uses their rank standard deviation. Both share pre-pulse variables for the named and other presentations and eight blank summaries. Blank responses never enter the other-odor average.

The published-style detector uses an extra centered five-sample mean confined to the earlier trial. Compare the maximum in the response window with 2.33 times the sample standard deviation in [−8, 0) seconds. Use a binary indicator and a peak-to-noise ratio with denominator at least 10⁻⁸. These are adaptations to two protocols. We do not import published significance tables, which may use other trials.

## Development and hard comparisons

The initial screen compared 13 readouts including copying the earlier rank and predicting the midpoint. It tried three windows of 3, 4 or 5 seconds beginning at 0.5 s and three ridge penalties of 0.01, 0.1 and 0.3. The gain from both histories over the same odor was 0.0050 to 0.0071 in mean rank RMSE. A second development screen added the blank to five model specifications at each penalty. We retained the paper’s four-second window and the earlier penalty of 0.1 for every model. The 11 source animals contributed 116 comparisons and 13,143 matched observations. Leave out the entire recording date for these development checks.

The final combined model gave development RMSE 0.247745. Same odor with blank gave 0.252778 and adding the peak criterion improved that to 0.252085. Other odors with blank gave 0.264040. The simpler model with both histories and no blank scored 0.247376. Thus there is no basis for claiming the value of a blank or of model complexity. All alternatives and the selected development score are exploratory.

Fit one standardized ridge regression per readout on the 11 source recordings. Center the features within the earlier panel’s region set for each odor. Use weighted root mean square plus 10⁻⁸ as scale, no intercept and the same weights as in [the earlier test](ODOR-PLAN.md). Use one fixed model per comparison for both clock conventions. The primary combined model uses both histories, blank and pre-pulse controls. The 14 reference competitors are fixed.

- Six detailed single histories, one per history with blank and pre-pulse variables, with pre-pulse variables alone and with neither.
- The same-odor model with blank, pre-pulse variables, detector and peak-to-noise ratio, and the detector alone.
- Blank plus pre-pulse, pre-pulse alone, scaled same rank, scaled average other rank, direct copy and population midpoint.

Report three additional joint models as context, combining histories without the blank, combining two ranks, and adding the average other rank to the same-odor model with blank. Joint alternatives do not count as a single-history benchmark.

## Decision

For each odor take mean squared rank error across matched regions. Average over odors within a recording and take its square root. Average RMSE equally across recordings. The **sole primary measure** is the mean RMSE of the best of the 14 references minus that of the prespecified joint model. Compute MAE and Spearman correlations with equal odor and recording weights. A constant vector has correlation zero.

Use the existing seed 20261224. Resample the five date codes together with all their recordings 20,000 times, giving every sampled recording equal weight. Reselect the strongest reference within each resample. Report the 2.5th and 97.5th percentiles as a descriptive interval conditional on this panel and training data. Use 999 matched shuffles per direction as in [the earlier plan](ODOR-PLAN.md). The generator for each recording uses the seed and an index starting at 20 in table order. Reuse the seed for the clock check. Break a single history’s fitted contribution within quintiles of the other rank. Count all ties within 10⁻¹² as favorable to the controls and add one to the numerator and denominator. These shuffles are diagnostics of the fixed predictor, without preserving all joint dependencies.

Require **all seven checks**.

1. The primary gain is at least 0.001, the same 0.1 percentile point floor as before.
2. The date interval is entirely positive.
3. At least four of six recordings improve in RMSE against each of the 14 references.
4. Mean absolute error is strictly lower than every reference.
5. The gain stays strictly positive omitting each outer date group and each inner directory name, reselecting the strongest reference each time.
6. Both matched control ranks are at most 0.05.
7. The gain against all 14 references remains positive when the destination clock advances one sample.

Lock the source revision, plan, inputs, inventory, fitted coefficients and development result before decoding reserved values. Only the immediately following lock-only commit can start the run. Exclusively write the start file before any conversion. Do not retry after starting. A failure on this second attempt ends the line. Whatever the result, it cannot determine whether predictive differences reflect neurons, optical mixing, registration or response scaling.
