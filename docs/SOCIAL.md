# Turn direction in groups of walking flies

> **Correction · 21 December 2026.** The middle-versus-fast difference was only 1.05 and 1.44 percentage points in these splits, with weak date-level support in the first. The real wiring improved RMSE and worsened MAE against the direct pathway. The data support a descriptive motion comparison. [Audit and controls](FORECAST-AUDIT.md)

Recent turn direction was most informative at 1 to below 3 mm/s in **both** public test splits of [FlyMABe2022 v3.0](https://doi.org/10.57967/hf/9656). The same speed pattern had appeared in a separate [wind-tunnel study](DIRECTION.md). This transfer was clearer for sign agreement than for predicting a turn's size with the legs.

These are [Branson lab](https://huggingface.co/datasets/kristinbranson/FlyMABe2022) group videos under mixed social and activation conditions. No behavior labels were used. The [plan](SOCIAL-PLAN.md) and [forecast hashes](SOCIAL-FORECASTS.json) were saved locally before computing future turn errors. These checks record the order of the replay. Source tracking may incorporate future frames.

| Split | Videos | Dates | Contiguous tracks | Cutoffs |
| --- | ---: | ---: | ---: | ---: |
| test1 | 21 | 6 | 210 | 679,121 |
| test2 | 27 | 7 | 275 | 911,558 |

The 48 videos span seven dates. Subjects can change track ID, so the two analyses average over videos, with dates as a sensitivity check. The camera samples at 150 Hz. We require four seconds of uninterrupted history and set cutoffs 100 ms apart. Recent and future yaw are signed changes of the thorax axis over the preceding 100 ms and over +100 to +200 ms. Speeds and yaw rates use raw endpoint coordinates. The camera also supplies the coordinate system in which we reconstruct the legs.

## When direction transfers

For each speed band, compare the observed fraction of same-sign turns to its expectation if outcomes were randomly permuted within a track in the same band. A zero sign counts as a miss. A change in the base rate of left turns can otherwise look like prediction. The last two rows use differences of this excess agreement, in percentage points.

| Direction check | test1 | test2 |
| --- | ---: | ---: |
| Observed agreement at 1 to below 3 mm/s | 57.09% | 57.76% |
| Expected agreement at that speed | 50.30% | 50.31% |
| Advantage over below 1 mm/s | +5.44, 21/21 videos | +5.85, 27/27 |
| Advantage over 3 mm/s or higher | +1.05, 18/21 | +1.44, 21/27 |

The upper-band comparison had one-sided exact sign p = .000745 and .00296. Averaging within date first gave .1094 and .00781. Restricting the shuffles to ten-second periods gave .0133 and .0610. The higher-speed contrast is sensitive to dependence and the time scale of the comparison. Using the antenna axis maintained the pattern. These observations are consistent with greater persistence during moderate movement. They do not establish the cause.

## A separate leg-based prediction at 150 ms

The forecasts use relative tip motion. Pairs of feet with stable separation and little forward movement receive higher weight. Each block of three frames gives a planar rotation and translation estimate. A 100 ms mean of inferred rotation drives either a steady response or the [simulated signed BANC response](KINETICS.md). Both have the same decay and [speed multiplier](TAPER.md) using inferred translation. There is no measured neural input, foot height, force or direct contact measurement. A stronger behavior reference uses measured recent yaw and speed instead.

| Rule | test1 RMSE / MAE | test2 RMSE / MAE |
| --- | ---: | ---: |
| Zero | 111.68394 / 55.20554 | 127.71474 / 64.07424 |
| Static legs | 111.37686 / 55.46191 | 127.30922 / 64.23727 |
| Dynamic legs | 111.41976 / 55.44707 | 127.36084 / 64.23384 |
| Measured yaw with speed multiplier | 111.16717 / 55.09611 | 127.06761 / 63.84110 |

All errors are in °/s. Dynamic reduced RMSE against zero but increased MAE. Against static the ordering reversed. Both errors improved over static in only 1/21 and 2/27 videos. Predicted mean absolute yaw was 6.66% and 6.11% of observed. Even the smallest global multipliers meeting both size thresholds, 12.02 and 13.10, produced errors above zero prediction with positive slopes. Convexity rules out solving this with a single gain.

The support estimate correlated .741 and .721 with recent yaw, but only .075 and .077 with future yaw. For a **distribution** around the forecast, recent two-second support histories improved the continuous ranked probability score (CRPS) over histories two to four seconds old in all 48 videos. Changes averaged −1.429 and −1.563°/s. Nominal 80% intervals covered 75.44% and 74.38%. The mean size of individual draws reached 72.9% and 69.7% of measured size. This comparison holds the center fixed.

## Why look at consistency?

After scoring we split errors by measured translation. Below 1 mm/s, observed speed averaged .211 and .225 mm/s. The legs suggested .559 and .578. This band contributed +.259 and +.236°/s to total MAE above zero, more than the net penalties of +.242 and +.160. Tracking noise or moving feet on a nearly stationary animal can make a speed multiplier too permissive. We inspected timing, speed and consistency options on these same videos and froze one proposal for a [separate set of videos](CONSISTENCY.md).

Run `motor-study --cohort social-test` with the [toolkit instructions](USAGE.md#turning-and-neural-recordings). The JSON retains per-video checks, paired intervals and input hashes. See the [license and extraction notes](../data/recordings/LICENSE.md#group-interaction-videos).
