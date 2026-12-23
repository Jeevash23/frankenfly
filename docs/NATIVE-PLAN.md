# Can a change in foot support anticipate turning and can native neural scans improve uncertainty?

20 December 2026. Local analysis plan for [Aymanns, Chen and Ramdya](https://doi.org/10.7554/eLife.81527), [Harvard Dataverse 1.0](https://doi.org/10.7910/DVN/QQMNQK). Use trials 003, 004 and 005 in all five animals together. None of these 15 sessions has been scored or downloaded at the time of writing. Outcomes will only be requested after committing the predictions. Sessions are new, individuals are familiar. Report results by session and by fly. No model fitting, choice of delay or selection of regions based on held-out data.

## Development disclosure

Trials 001 and 002 were scored in the earlier [joint](JOINT-PLAN.md) and [contact](FOOTHOLD.md) studies. To design this follow-up we re-examined both, including their native calcium recordings. We explored combinations of ground rotation, forefoot recovery, placement and time differences, DNa01, DNa02 and mixed pathways, shorter responses and smoothing filters. A support estimate smoothed over 100 ms tracked current yaw well but was weak for future yaw. Removing its trailing mean while retaining its rapid changes improved average errors on development data. An ordinary 20 or 30 ms exponential filter looked competitive or better than the signed network.

We inspected hemispheric, spatial and whole-population activity, changes over several time scales, and associations with direction and absolute error before and after accounting for movement. We compared multiplicative and directional updates, older signals, direct motion controls, threshold clipping and other gain sizes. Activity across regions looked more useful for uncertainty than direction. A one-second baseline improved the leg distribution in development. Changing the width using the legs themselves looked more valuable. We will test whether fluorescence helps **in addition** to that control.

## Clocks and sample decisions

- Process confirmed numeric blocks only. Check camera alignment against the first warped ROI of the published camera-rate trace, reconstructed from native timestamps with linear interpolation for the first 53,900 samples, tolerance 10⁻⁶ percentage points. This is a clock audit only. Ensure chronological identifiers, consistent dimensions, finite data and timestamps. Camera timing drifts from nominal sample index divided by 100 over nine minutes. Use the released times for cross-modal alignment.
- Use the warped scans at approximately 16 Hz. The time field marks the start of a scan. For each camera frame use the last scan whose **next** start has already occurred. Hold that value until another scan finishes. Compute log(max(.01, 1 + ΔF/F in percent divided by 100)). The floor guards occasional zero intensity. Count affected samples. Average over all regions for the population signal and compare mean image x ≥ 320 minus mean image x < 320 separately. An image side is a proxy. Neither cell identity nor laterality of a steering command is guaranteed. Source motion correction, baseline normalization, alignment and pose estimation are offline.
- Reset at each trial. Use indices 500, 510, …, 52,990 at nominal 100 Hz. No gaps, motion labels or activity exclusions. This leaves the interpolation boundaries and scan startup outside the measurement windows. Each cutoff has at least five seconds of history. Read signed turn increments from the original FicTrac file using the existing camera orientation and sign checks. For the primary endpoint evaluate the change in cumulative angle from +100 to +200 ms relative to camera time, by linear interpolation of cumulative angle at the two times. Divide by .1 s. Also report the original frame-based ten-increment result for comparison. No measured ball input to leg forecasts.

## Point forecast

Let z, s and p denote the [existing](FOOTHOLD-PLAN.md) instantaneous support rotation, recovery and placement signals in °/s. Use the command

    s + p + 0.5 × (z − mean of last ten z, including the current one)

The primary model applies the same normalized 1:2 DNa01:DNa02 BANC filter with 12 ms activation and exp(−150/120) decay as the contact study. The matched static applies decay to the same command. These are simulated descending signals from movement. The neural recording is used separately below.

Require lower mean RMSE and MAE versus both matched static and zero. Separately show comparisons with the old static and dynamic commands, each DN alone, recurrence removed, exact integration of the signed model, a one-pole 20 ms and 30 ms response to this new command and the command without the support difference. Include direct motion with the decay on recent observed yaw, as a privileged secondary comparator. Do not attribute any advantage over static to recurrence if simpler filters are as good.

A secondary signed update adds 25°/s times the change in the right-minus-left signal times min(1, absolute primary prediction / 10°/s). Compare also the opposite sign and the primary multiplied by the population gain below. Use the same 200 ms recent and 1 s reference windows for both. Score against the primary with no calcium contribution. Check the 80–125% absolute mean and P90 criteria separately from error, and test whether a constant positive gain can reach them while beating zero.

## Forecast distribution

Use 20 consecutive, nonoverlapping 100 ms averages of z ending at the cutoff. Let A be their absolute mean over the most recent five and B the absolute mean over the prior 15. Use both signs of each offset, centered on the same primary forecast. Define a motion multiplier as the square root of (A + 10)/(B + 10), clipped to [.6, 1.5]. Use °/s throughout. The population gain is the exponential of the difference between the last 20 camera samples of the held population signal, averaged, and the mean of the immediately preceding 100. Evaluate these alternatives.

- Unmodified offsets, population gain alone, motion multiplier alone, and their product.
- The same product with the population term delayed a full second. Also use a 200 ms delay and inverse population gain as controls. Check the product with shuffled timing by a half-trial circular rotation of the gain, labeled noncausal.
- For each compare continuous ranked probability score (CRPS), Brier score for |yaw| ≥ 30°/s, central 50, 80 and 90% coverage and width, absolute size and absolute P90 of draws. The primary neural requirement is lower mean **CRPS and Brier** for the product versus both motion alone and the product with one-second-old calcium. Report population versus unmodified offsets separately. One cannot rescue the other. Also show coverage and CRPS after a quiet period (absolute most recent 100 ms support below 10°/s) and otherwise. No interval is a signed point success.

## Inference

Average within recording, then across the three sessions of each animal and finally across the five animals. Retain all 15 trial results, comparisons per session, changes after omitting a fly, point and distribution size ratios, sign counts, one-sided exact sign tests and 95% percentile intervals from 5,000 whole-fly bootstrap draws with seed 42. Report Holm adjustments separately for the four primary point comparisons and four primary distribution comparisons. With just five flies even unanimous wins cannot meet a .05 familywise threshold for four one-sided tests. Mean-error and distribution criteria are descriptive. A new session test cannot show independent-animal transfer, identify a cell type or establish causal neural control.
