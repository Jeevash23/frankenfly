# The quiet-period calcium effect did not transfer

> **Correction · 21 December 2026.** The failed Chen transfer stands. A later apparent improvement in the Howard recordings disappears against a stronger motion reference. The [timing warning](DATA-WARNINGS.md) applies to Chen yaw, including interpretation of its future window. [Audit and controls](FORECAST-AUDIT.md)

In the [15 later sessions](NATIVE.md) the green population signal slightly improved both probability scores when the recent estimate of support rotation was below 10°/s. In the [26 Chen animals](FOOTHOLD.md) it worsened both mean scores in that same condition. The recordings image different populations. A single rule for widening or narrowing the forecast distribution from activity alone is not supported across these preparations.

## What was tested

We inspected the native result and then wrote [the method](QUIET-PLAN.md) at `d68cb9a`. We verified the [Chen clocks and optical inputs](QUIET-INPUTS.json) at `86be809` before computing this comparison. Every animal had already been scored for steering. We used 3,745,986 fluorescence values from one to seven regions per trial. All 165 trials had consistent region clocks. No value required the input floor.

The original signed forecasts and +100 to +200 ms yaw targets stayed fixed. A motion-only width rule takes the most recent 20 bins of 100 ms support, then adjusts their size using activity of the feet in the past half-second relative to the preceding 1.5 seconds. The proposed optical update multiplies the width by the exponential of recent mean log fluorescence minus its preceding one-second mean. The quiet-only version applies this adjustment when the absolute mean of support rotation in the latest bin is below 10°/s. Low support rotation can include a straight walk, mixed movements that cancel, or poor contact. It does not mean behavioral rest.

The [Chen data](https://doi.org/10.7910/DVN/MR7CH8) consist of synchronized ascending-neuron fluorescence and pose with [offline interpolation](https://pmc.ncbi.nlm.nih.gov/articles/PMC10076225/). End the neural input three 30 Hz frames before cutoff for the primary check. A guard cannot prove live availability. [Aymanns data](https://doi.org/10.7910/DVN/QQMNQK) use the latest completed native scan. Pool trials within each Chen fly and average trials equally within each Aymanns fly. Then weight individuals equally.

## Signed differences in scores

Subtract motion alone. Negative values indicate improvement. The first three differences compare the always-on optical multiplier separately within conditions. The last two compare the quiet-only rule across the full sample.

| Preparation | Quiet CRPS (°/s) | Quiet Brier | Moving CRPS (°/s) | All CRPS (°/s) | All Brier |
| --- | ---: | ---: | ---: | ---: | ---: |
| Aymanns, completed scan | −.015835 | −.000559 | +.122571 | −.008640 | −.000308 |
| **Chen, 100 ms guard** | **+.012533** | **+.000242** | **+.041610** | **+.007948** | **+.000150** |
| Chen, 0 ms guard | +.013213 | +.000260 | +.046002 | +.008378 | +.000160 |
| Chen, 200 ms guard | +.012023 | +.000225 | +.036376 | +.007491 | +.000140 |

- **Chen** had 712,384 quiet windows of 1,208,282. Quiet CRPS improved in 6/26 animals, Brier in 8/26, and both in 5/26. The 95% whole-fly intervals on the changes were [+.005519, +.023105] and [+.000098, +.000418]. Both adjusted p values for improvement were 1. On common cutoffs the gated rule lost on average to both a one-second-older optical signal and the inverse change.
- **Aymanns** had 46,616 quiet windows of 78,750. Quiet CRPS and Brier improved in all five animals. The adjusted one-sided sign tests in the development group gave p = .09375. The moving-period CRPS worsened in all 15 sessions when activity was used. Mean width there increased by 6.00°/s, while central 80% coverage rose from 74.67% to 75.21%.
- In Chen the CRPS change was more favorable in the quiet state than in movement in 19/26 animals. Mean difference −.029078°/s, 95% whole-fly interval [−.055906, −.010030], Holm-adjusted p = .04344. The smaller loss in quiet periods still exceeded the motion-only loss. This contrast does not satisfy either primary improvement requirement.

## Why the distinction matters

On Chen, the motion-only central 80% interval covered **79.92% overall**, but **86.08% after quiet support** and only **68.87% during movement**. During movement it predicted large turns with probability .514 against .559 observed. On Aymanns the corresponding quiet-state probabilities were .106 predicted and .062 observed. The direction of the calibration error depends on the state and recording system.

These comparisons support retaining motion-only widths as a reference and reporting coverage within conditions. The project leaves the live circuit unchanged. Run [the offline replay](USAGE.md#turning-and-neural-recordings) with `quiet-test` for all timing guards, paired effects, probabilities and widths.
