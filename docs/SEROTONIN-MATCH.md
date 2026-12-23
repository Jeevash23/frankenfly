# Matching quiet periods by movement history

20 December 2026. Retrospective sensitivity plan after observing the [guarded optical comparison](SEROTONIN-PLAN.md), before comparing green effects within pairs or inspecting the association with forward motion. Here we investigate an alternative explanation. A green signal could capture whether the fly is walking even if recent yaw is quiet. A yaw-only baseline cannot control for that.

## Design

Use the original five dated fly identifiers and only the original 150 ms cutoffs with absolute mean yaw below 10°/s in the most recent guarded 100 ms bin. Maintain the 120 ms motion and 250 ms optical guards. Require complete coverage in the same forward and side signals used to summarize travel. The forward and side values are ball rotations per second, converted to angular degrees per second. Keep lateral sign for matching. Do not infer leg positions from them.

Within a trial compare pairs of cutoffs at least four seconds apart. Require a finite match within each of these fixed feature sets.

1. Signed most recent yaw divided by 10, log(1 + mean absolute yaw / 10) in the most recent 500 ms and preceding 1.5 s, current motion-based event probability times four, and log red multiplier times five.
2. The first features plus a signed inverse hyperbolic sine of forward and side velocities in each of the last 200 ms, preceding 300 ms and preceding 1.5 s. First average velocity then divide by 30°/s. Include the same transformation of mean planar speed in each interval to preserve unsigned movement.
3. The second features plus log green multiplier one second earlier times five.

Select each cutoff's nearest eligible neighbor by Euclidean distance, with earlier index breaking ties. Use mutual nearest neighbors only. Require a root mean squared feature discrepancy of at most 0.30 in the main comparison. Include thresholds 0.15 and 0.60 separately. A cutoff may appear in only one pair within any comparison. Exclude neither large future turns nor unusual green values. Match without viewing the current green channel or future outcome. All rules are diagnostic and use past summaries. An offline match may involve a later time and cannot be used as a prediction.

## Outcomes

Compare the original green update with the same multipliers exchanged across a pair. Keep the center and motion history fixed and change only the multiplier. Use CRPS and the original Brier event. Also compare the large-turn frequency and mean absolute yaw on the higher versus lower current green change, dropping exact green ties for these contrasts. Summarize paired contrasts within animals after pooling recordings. Report match counts, coverage of quiet windows, matched history differences, signs, whole-fly bootstrap intervals and leave-one-fly-out means. Report both looser and stricter thresholds. Matching cannot address unobserved movement, experimental stimuli or activity changes outside these summaries. Absolute effect sizes, retention and sensitivity to the match all constrain interpretation.
