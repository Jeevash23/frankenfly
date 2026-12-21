# Can a new size calibration rescue a signed forecast?

> **Correction · 21 December 2026.** The numerical bounds apply to the stated forecast families. The tradeoff between forecast size and squared error is a [known result in forecast verification](https://doi.org/10.1175/1520-0493%281988%29116%3C2417%3ASSBOTM%3E2.0.CO%3B2). These analyses reuse earlier data and cannot establish a wiring effect. [Audit and controls](FORECAST-AUDIT.md)

**No, for the original fixed static benchmarks and the family of calibrations below.** Across six recording groups, an 80% size requirement forces the mean absolute error above the original matched static MAE. This remains true with separate nondecreasing curves by scoring unit, direction and movement state. The result points to a problem with the predicted directions or the ordering of turn sizes. It does not exclude different signals, a reordering of turn sizes, or a distributional forecast.

This [retrospective analysis](MAGNITUDE-METHOD.md) compares existing predictions with analytical error floors. It reuses recordings. It never optimizes a forecast against those recordings. The reference errors are the original scores and remain fixed. If the static or zero reference were also changed, these conclusions would need to be revisited.

## Results at a mean size of at least 80% of the measurement

Each scoring unit gets separate curves by direction. The movement version adds separate curves for absolute support rotation below 10°/s in the last 100 ms and otherwise. The first two columns of results are original reference errors. The next two are mathematical lower bounds. Units are °/s. The last column is an upper limit on the mean size ratio if the movement version is to **beat zero MAE**. Ratios below it can still fail.

| Recording group | Zero MAE | Static MAE | MAE floor by sign | Floor by sign and movement | Necessary size limit |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Chen, 26 flies](FOOTHOLD.md) | 30.6673 | 29.6002 | 32.4871 | 32.3711 | 63.33% |
| [Aymanns 002, 5 flies](FOOTHOLD.md) | 40.6808 | 39.4344 | 44.6559 | 44.3813 | 54.86% |
| [Aymanns 003–005, 15 sessions](NATIVE.md) | 37.0965 | 35.5303 | 36.7600 | 36.4346 | 85.35% |
| [FlyMABe test1, 21 videos](SOCIAL.md) | 55.2055 | 55.4619 | 73.7637 | 73.7111 | 8.91% |
| [FlyMABe test2, 27 videos](SOCIAL.md) | 64.0742 | 64.2373 | 85.6113 | 85.5513 | 8.94% |
| [FlyMABe testtrain, 33 videos](CONSISTENCY.md) | 66.3224 | 66.3532 | 88.6249 | 88.4934 | 9.20% |

In the 15-session study the movement-specific floor is below zero MAE. Its comparison to zero alone is inconclusive. For curves by direction shared across the three recordings of each fly, without a state split, the MAE floor is 37.10908 against 37.09653 for zero. The gap is small. One pair of curves shared by all five animals gives a floor of 37.59027.

The corresponding movement-specific RMSE floors of 117.9161, 134.9344 and 137.3955 also exceed zero RMSE of 111.6839, 127.7147 and 129.9139 in the three FlyMABe groups. The treadmill RMSE bounds alone are inconclusive. Failure on MAE is sufficient to rule out the joint requirement.

Run [the local replay](USAGE.md#turning-and-neural-recordings) with `magnitude-test`. It reproduces the previous forecasts from the original sources with their clock checks. The portable evidence repeats the inequalities on the resulting series.

## What the limits allow

We use the forecasts **as issued**. A rescaling may assign a larger absolute size to a larger absolute forecast, or the same size. It may shrink a nonzero forecast to zero. It may never reverse a direction or give a zero forecast a direction. Each scoring unit and each sign may use a different nondecreasing function of absolute size. Equal predictions may even receive distinct values in a fixed stable order. For the second analysis each unit also gets separate functions after quiet and moving periods. These rules include constant gains, clipping, thresholds, powers and monotone nonlinear calibrations.

In this retrospective calculation the functions could use knowledge of the outcomes. The code computes inequalities that hold for **every** such choice. It never returns an outcome-adjusted forecast. These limits apply to this set of observations and these scoring weights. New inputs, changes in direction, or a different ranking of future turn sizes within a group are separate questions.

The required mean absolute prediction is at least 80% of the measured mean absolute yaw. We keep the original mean across scoring units. Only the aggregate must reach the threshold. One animal could have tiny predictions if another made up the difference. We can ignore the upper size bound and both P90 constraints here. Adding those constraints cannot lower the error floor.

## Why a bound on MAE is possible

Sort the forecasts by increasing absolute value within a unit, direction and optional state. Write `a` for the observation multiplied by the forecast sign and `f` for the rescaled magnitude. The latter is nonnegative and nondecreasing. For one row, relative to predicting zero, the change in absolute error is

    f − 2 min(f, max(0, a)).

Give each row a weight `q` between zero and one. Require that the weights on **every suffix** of the ordered rows add up to at most one quarter of its length. Any nonnegative nondecreasing vector is a nonnegative sum of suffix indicators. Consequently `sum(q f) ≤ sum(f) / 4`. Also, the smaller of two numbers cannot exceed their weighted average. So

    min(f, max(0, a)) ≤ q f + (1 − q) max(0, a).

In the implementation each position releases a quarter unit of weight. Spend it on the largest positive aligned observation at that position or earlier that still has capacity. This construction satisfies the suffix constraints, which we also check directly with integer counts. The weight is only used in the proof.

Let `D` be the average of `(1 − q) max(0, a)` with zero contribution from zero predictions. Let `M` be mean absolute prediction after rescaling. Take both averages within each scoring unit and then across units. It follows that

    MAE ≥ zero MAE + M / 2 − 2 D.

Repeat with one third in place of one quarter and call the corresponding average `D3`. This gives a second lower bound, `zero MAE + M / 3 − 2 D3`. Both inequalities are valid simultaneously. Report the larger lower bound. If the model beats zero MAE, its mean absolute size must be **strictly below** `min(4 D, 6 D3)`. That is a necessary condition. A smaller size can still fail.

## A separate bound on RMSE

Within each ordered group, pool adjacent decreasing means of `a`, then clip negative values to zero. This gives a nonnegative vector `p` whose sum on any suffix is at least the sum of `a` there. As above, `sum(a f) ≤ sum(p f)`. Give a zero forecast `p = f = 0`. Let `y` denote observed signed yaw. Expanding the squared error within a unit gives

    MSE ≥ mean(y² − p²) + mean((f − p)²)
        ≥ mean(y² − p²) + (mean(f) − mean(p))².

The first term is nonnegative because the sum of squared block means cannot exceed the sum of squares and clipping negative means only reduces it. For each unit take the Euclidean length of the two-component vector `(sqrt(mean(y² − p²)), mean(f) − mean(p))`. Its length lower-bounds the unit RMSE. By the triangle inequality, the mean of those lengths is at least the length of the mean vector. If `R` is the mean first component, `P` the mean of `p` and `T` the minimum required mean size, this gives

    mean RMSE ≥ sqrt(R² + max(0, T − P)²).

The calculation retains the original averaging of within-unit RMSE. It does not take a square root after pooling squared errors across animals. A floor below the reference is inconclusive. It does not certify an attainable error.
