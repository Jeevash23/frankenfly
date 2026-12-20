# Will the speed correction travel from an arena to the treadmill?

20 December 2026. Local protocol written after checking the public file listing, dataset descriptions and channel metadata from fly 098, before decoding any behavior samples or computing predictions. Metadata range reads can also contain compressed data. This is a separate test of the behavioral rule from the [arena study](SCENE-PLAN.md). The ball recordings have no tracked feet in the processed channels. Whole-brain volumes in 098 are acquired at about 1.88 Hz. We will make no neural or leg forecasts from this collection.

## Animals and clocks

Use every behavior NWB file from [Brezovec, Berger, Druckmann and Clandinin, DANDI 000727](https://doi.org/10.48324/dandi.000727/0.240106.0043), version 0.240106.0043. Fly IDs are 087, 089, 094, 097, 098, 099, 100, 101 and 105. Require a common nominal 50 Hz clock with start zero. The [conversion notes](https://catalystneuro.com/nwb-conversions/thomas-clandinin/) specify a 9 mm ball and uniform times inferred from the start of recording. They do not establish measured frame timing. Use the native [FicTrac fields](https://github.com/rjdmoore/fictrac/blob/master/doc/data_header.txt). Treat AnimalHeading as radians, regardless of the spatial container's common length conversion. Multiply both Position columns by the 4.5 mm ball radius. Check principal differences in heading against lab-frame z rotation and displacement against the scalar speed channel, accounting for axis sign. Report any mismatch. Use neither of these diagnostic fields to tune the rule.

Use zero-based indices t = 200, 205, … with t + 10 in range. Require finite heading and position over the entire four-second history and the next ten frames. Use all eligible cutoffs. No smoothing or magnitude exclusions. Wrap differences onto the principal circle. Target is degrees of heading change from t + 5 through t + 10 divided by 0.1 s. Record the input and forecast hashes in git before forming that endpoint. Later cutoffs share observations with earlier targets. Audit causality by recomputing predictions at selected cutoffs with suffixes removed.

## Predictions

Let s be the net 100 ms speed in mm/s, r the signed trailing 100 ms angular rate in degrees/s. Reuse the motion-only control T = exp(−1.25) r min(s, 1)² clip((8 − s) / 5, 0, 1). Compare with zero and with exp(−1.25) r without speed gating. These are secondary point forecasts.

Every distribution has center T. For j from 0 through 19 include both signs of the trailing 40 ms heading rate ending at t − 5j as offsets about T. This substitutes ball yaw for the earlier 40 ms foot support estimate. Compare multiplying all offsets by clip(0.3 + 0.7 s, 0.3, 1.3) against leaving them unchanged. As checks, repeat both rules with trailing 100 ms rates, and with 40 ms offsets at j from 20 through 39. Neither the center nor any offset uses future yaw. There is no parameter search.

## Decision rule

Give each fly equal weight. For each, measure the following three primary changes from scaling the 40 ms offsets. Require all three means to fall to call this a complete transfer.

1. Empirical continuous ranked probability score (CRPS) of the forty values.
2. Brier score for absolute yaw rate at least 30°/s.
3. Mean absolute distance from 80% coverage over speed bands below 1, from 1 to below 3, and at least 3 mm/s, weighting occupied bands equally within fly. Report band counts and widths. Use half-widths halfway between the 16th and 17th ordered absolute offsets. Also report 50% and 90% results with the corresponding midpoint convention.

Report 5,000 whole-fly paired bootstrap intervals with seed 727, leave-one-fly-out ranges, one-sided exact sign tests omitting ties and Holm correction over the three primary contrasts. Repeat means with acquisition dates weighted equally as a sensitivity check. Score point RMSE, MAE, mean absolute magnitude and absolute P90, and the size of distribution samples separately. Report event frequencies. Do not declare transfer of the original leg model because the sensor differs. A failure on any endpoint remains a failure even if a secondary variant works.
