# Does neural activity help forecast turns after quiet foot motion?

20 December 2026. A cross-study sensitivity analysis of the [native session result](NATIVE.md). This is a **new comparison on previously scored flies**. All 26 Chen flies and all five Aymanns flies contributed to earlier studies. The Chen leg results, timing, activity annotations and individual examples have been available. We have seen the Aymanns activity results. We fix this test before computing conditional neural effects on these 26 Chen animals. No fitting, exclusion by accuracy, optimizing the delay, region selection or changed motor model.

## Motivation and endpoint

The [native plan](NATIVE-PLAN.md) distinguished quiet and moving periods. In Aymanns trials 003–005 the motion and population distribution improved CRPS and Brier relative to motion alone after quiet foot motion on all five flies, but it worsened CRPS during movement on all five. A late recorded signal can correlate with movement history, and an optical indicator is a delayed proxy. We want to know whether the same conditional pattern occurs in the [ascending recordings](https://doi.org/10.7910/DVN/MR7CH8) of [Chen et al. (2023)](https://pmc.ncbi.nlm.nih.gov/articles/PMC10076225/). The studies image different neurons and use different cameras and processing pipelines. This checks transfer of the **rule**.

Keep the +100 to +200 ms signed yaw target and all 165 Chen trials. Use the original [contact lock](FOOTHOLD-FORECASTS.json) and its 30 Hz windows. For direct comparison, also apply the rule on [the 15 native sessions](NATIVE-FORECASTS.json) with the same clocks and the respective original signed centers. Calculate the quiet label once from the most recent 100 ms of support, including the cutoff. The condition is absolute **mean signed support rotation** below 10°/s. Quiet support can occur during a turn or during other movements. It is neither annotated rest nor a check of the future yaw label.

## Inputs and rules

The released Chen table supplies percent ΔF/F on a synchronized camera grid, with offline interpolation. Require finite values and an identical time vector for every region within a trial. Pool all available regions within a trial by averaging the log of max(.01, 1 + ΔF/F / 100). Keep the leading and trailing samples as delivered. Record the number below the intensity floor. Short windows are six frames (200 ms), each contrasted with the preceding 30 frames (one second). The primary signal ends **three frames before the cutoff** (100 ms guard), approximately matching the 92 ms age since the start of the most recent complete scan in the other study. This guard mitigates interpolation leakage. We cannot certify real-time availability from this release. Separately show zero guard and a six-frame guard. For Aymanns use the native completed-scan signal as before.

The unchanged command predicts the center. Use the 20 most recent 100 ms support bins and the same [motion multiplier](NATIVE-PLAN.md#forecast-distribution). Contrast four changes to that motion-only distribution.

1. Multiply width by the exponential of the population log change at every cutoff.
2. Change width only when support is quiet. Leave the moving distribution untouched.
3. Repeat rule 2 with the population term an additional second old. Never cross a trial start.
4. Repeat rule 2 with the inverse of the current population multiplier.

Use all cutoffs for the primary scores. Compare rules 3 and 4 with rule 2 on common eligible cutoffs only. Bookkeeping for delayed availability is separate. Also track the probability of a large turn, the actual large-turn rate, nominal 80% coverage and width in each condition.

## Criteria and limits

First compare rule 1 minus motion alone after quiet support for CRPS and Brier score for absolute yaw at least 30°/s. Require lower means for both. Also check whether the CRPS difference is more favorable after quiet than after moving support. Compare the quiet-only rule with motion alone on all windows and with delayed and inverse controls. Report every comparison, including effects that disagree. No substitution of sensitivity results for the main test.

Pool cutoffs within each Chen fly, then average flies equally. In Aymanns compute each session score separately and take equal session means within each fly. For paired effects report whole-fly sign counts and 95% percentile intervals with 5,000 resamples, seed 42. One-sided sign tests use the expected reduction on both quiet metrics and the quiet-minus-moving CRPS contrast, Holm adjusted in a family of three within Chen. Record the same descriptive results on the development findings separately. Compare mean changes to changes after leaving one fly out and check absolute effect sizes. A tiny or ambiguous effect cannot establish that recorded calcium causes steering.
