# Bilateral PFL3 activity and steering on another recording day

**21 December 2026 UTC · Failed · Six of seven checks passed.** On five new flies, adding bilateral fluorescence to a motion and landmark predictor reduced both steering errors in every fly. The stronger question was whether that one forecast beat the lowest RMSE and the lowest MAE among 1,404 controls. It missed both. We have no confirmation that both optical channels were necessary. This was the only evaluation for [questions 28, 30 and 31](EXPLORATION-LOG.md).

## What was fixed

[Mussells Pires et al.](https://doi.org/10.1038/s41586-023-07006-3) already report that PFL3 activity precedes turns. We asked how much of this information transfers beyond recent motion, an estimated heading history and optical controls. The [archive](https://zenodo.org/records/10145317) supplies measurements on a treadmill. No synaptic model, VNC predictions, DNa02 or direct leg measurements enter this comparison. The two dates are from one study.

Only July 1, 2022 contributed to [model selection and fitting](PFL3-DEVELOPMENT.md). The [plan](PFL3-PLAN.md), code and tests were committed at `44587eb`. Commit `af01e12` added just the [lock](PFL3-LOCK.json). One run at that commit opened the July 3 signals and saved aggregate error totals. Commit `86767d8` recorded the [receipt hashes](PFL3-CHECKSUMS.json). All nine sessions and all five reserved fly IDs were retained. The trained coefficients, mixture, thresholds and polarity stayed fixed. Session brightness scaling uses only earlier observations.

The 136,300 windows sample **five animals**. Compute the errors in each session, average sessions within each fly, then average the five flies. Each target is a single wrapped angular velocity sample centered 148.32–149.17 ms ahead on the processed clock. Its units are degrees per second. Integrating over the entire interval would answer a different question. The source advances its ball channels by 30 ms. The last included ball measurement was 39.29–39.92 ms old on the released time grid. Eligible imaging midpoints were 108.76–228.33 ms old. Each recording passed the clock checks, the centered-filter comparison on 12 traces, and three prefix tests for each of two feature sets. These checks cannot certify all upstream processing.

## Errors on the five flies

All values are degrees per second. Lower errors are better. The fractional weight is the share of the motion model optimized for absolute error.

| Predictor | RMSE | MAE |
| --- | ---: | ---: |
| No turn | 85.9498 | 55.8041 |
| Hold recent yaw | 113.5086 | 77.2732 |
| Matched motion and landmark, 65% | 80.4571 | 53.2291 |
| Long heading history, 65% | 80.3734 | 53.1893 |
| Red contrast, 65% | 80.4752 | 53.2495 |
| Common green, 65% | 80.4596 | 53.2317 |
| Left green, 65% | 80.3881 | 53.1766 |
| Right green, 65% | 80.4149 | 53.1831 |
| Green from 92 volumes earlier | 80.4478 | 53.2309 |
| Reversed correction | 80.9720 | 53.6891 |
| **Frozen bilateral forecast, 65%** | **80.2909** | **53.0851** |
| Long heading and left green, 50% | 80.2680 | 53.2762 |
| Long heading and left green, 65% | 80.2869 | 53.1274 |
| Long heading and left green, 100% | 80.4927 | 52.9476 |

Relative to zero, mean errors fell **6.58% and 4.87%**. Most of that reduction was already available from motion and the landmark. The extra reduction over the identical motion estimate was **0.21% and 0.27%**. Against zero, one fly had worse MAE. Against matched motion all five improved by both measures.

| Fly | Windows | Bilateral RMSE | Bilateral MAE | RMSE gain over matched | MAE gain over matched | MAE gain over zero |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 6 | 30,294 | 84.6928 | 58.1582 | +0.2719 | +0.2517 | −0.3952 |
| 7 | 30,289 | 67.4382 | 42.6274 | +0.0306 | +0.0241 | +6.4863 |
| 8 | 30,286 | 81.1772 | 50.3173 | +0.2171 | +0.2230 | +1.4889 |
| 9 | 30,286 | 93.5097 | 65.0190 | +0.1412 | +0.0971 | +2.6765 |
| 10 | 15,145 | 74.6366 | 49.3034 | +0.1702 | +0.1243 | +3.3385 |

## Why the verdict is negative

| Locked criterion | Observed | Outcome |
| --- | --- | --- |
| Coverage | 9 of 9 sessions, 5 of 5 flies | Passed |
| Beat the separately best controls | RMSE −0.0229, MAE −0.1375. Smaller gain −0.1375 | **Failed** |
| Matched gain at least 0.10 and 0.05 | +0.1662 and +0.1440 | Passed |
| Matched 95% fly intervals above zero | +0.0900 to +0.2312 and +0.0734 to +0.2150 | Passed |
| At least four flies improve on both errors | Five | Passed |
| Both gains positive after omitting each fly | Minimum +0.1398 and +0.1171 | Passed |
| Timing and subsets | Beat delayed and reversed controls. Matched gains were positive in each half and away from landmark jumps | Passed |

We enumerated all 3,125 ordered fly resamples, reselecting the best competitor separately in every draw. The best-control gain intervals were −0.1557 to +0.0205 for RMSE and −0.3328 to −0.0206 for MAE. The interval for their minimum was **−0.3328 to −0.0745**. The matched-motion one-sided sign-flip diagnostics were 1/32 for each metric. Neither diagnostic changes the criterion that failed. Five flies sampled on one test date cannot estimate between-day variation.

After the decision, a count from the stored totals showed that 12 controls improved RMSE and 290 improved MAE relative to the candidate. **No single member of the control set improved both at once.** The best values belonged to different settings of the left-only model with longer heading history. A separately optimized movement and heading predictor also gave lower MAE (52.9977) than the candidate. On the development day the best optical controls had used the opposite side. The test does not establish a preferred side or an advantage of an asymmetric circuit.

The distinction between controls and diagnostics matters. The prespecified diagnostic with both optical channels **and** longer heading history reached 80.2202 and 53.0528. That changes the forecast and still misses the lowest control MAE. The earlier short-baseline recipe gave 80.3256 and 53.0776. Neither can replace the candidate after seeing the outcome.

## Small turns and large turns

The bins use absolute **observed future speed**, solely for diagnosis. The magnitudes and errors are averaged by session and fly within each bin. A positive gain means the bilateral forecast did better than matched motion.

| Speed range (°/s) | Windows | Observed magnitude | Forecast magnitude | RMSE gain | MAE gain |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0 to <15 | 50,122 | 5.75 | 11.99 | +0.136 | +0.210 |
| 15 to <40 | 27,294 | 26.02 | 20.11 | +0.260 | +0.154 |
| 40 to <90 | 28,140 | 62.08 | 26.46 | +0.120 | +0.038 |
| 90 to <180 | 21,961 | 126.22 | 32.83 | +0.083 | −0.030 |
| 180 and above | 8,783 | 238.04 | 38.32 | +0.382 | +0.410 |

The forecast compresses the range of observed speeds. In the fastest group it predicts only a small part of a typical turn. Selecting bins by the future outcome itself can produce this pattern even for a well-calibrated conditional forecast. These numbers cannot identify the source of the compression or justify multiplying all predictions by a fitted factor. The stored totals do not allow a reliability curve grouped by predicted speed. No new calibration was made on the test day.

## Verification and limits

An independent standard-library calculation used the hashed session sums, enumerated the 126 distinct resampling multisets with their multiplicities, evaluated all 32 sign assignments and checked the totals of every partition. It recovered every decision. To verify the saved result locally, run `backend/.venv/bin/python scripts/toolkit.py pfl3-steering`. The public command does not read the July 3 samples. The optional `--development` run uses July 1 only. In the July 3 report, **Control tradeoff** shows the 11 settings for which no other control is as good on both measures and strictly better on one. The slider selects a pair of stored errors. The CLI and agent expose the same points in `tradeoff.frontier` and identify this summary as `post_decision`.

The [Westeinde et al. study](https://doi.org/10.1038/s41586-024-07039-2) directs requests for the original recordings to the authors. The [analysis repository](https://github.com/wilson-lab/WesteindeWilson_AnalysisCode) does not include a matching independent recording set. No external replication was made. The five test flies are now used. This result cannot validate the static or dynamic ventral nerve cord, or establish a causal role for a particular pathway.
