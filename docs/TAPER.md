# A speed rule on four leg studies

> **Correction · 21 December 2026.** These are reused cohorts. Most of the point-forecast improvement reflects reducing command size. The speed rule does not establish a mechanism in the cord. Read the [Chen timing caveat](DATA-WARNINGS.md) before interpreting history-based comparisons. [Audit and controls](FORECAST-AUDIT.md)

This **retrospective comparison** gives one fixed rule four opportunities to fail. Data and original scores were already inspected. The [plan](TAPER-PLAN.md) and code were saved before measuring the new errors. The [hypothesis](DIRECTION-PLAN.md) came from separate wind-tunnel recordings. No coefficients were fitted to the four test series. These comparisons reuse the animals in the [contact](FOOTHOLD.md) and [overground](OVERGROUND.md) tests.

The model estimates forward velocity from movement of the supporting feet after compensating for rotation. Use the absolute value of the preceding 100 ms estimate, v in mm/s, as a proxy for travel speed. Lateral motion is missing from that proxy. Multiply both the original static and dynamic forecasts by v² below 1 mm/s, 1 from 1–3 mm/s, (8 − v) / 5 between 3 and 8 mm/s, and 0 at higher speeds. Small movements near rest and rapid translation receive less weight.

The constant control multiplies the original dynamic output by one number per unit to match the mean absolute output of the new forecast. It uses the full model trace and cannot be deployed live. It tests whether an equivalent reduction in size alone gives comparable errors. No measured turning enters the control.

## Results at 150 ms

Each cell gives mean RMSE / MAE in °/s. Dynamic and static in the first table have the same multiplier. Keep units separate across rows. A pair counts once.

| Cohort | Zero | Static with taper | Dynamic with taper | Units improving both vs zero | Units improving both vs tapered static |
| --- | ---: | ---: | ---: | ---: | ---: |
| Chen | 59.7001 / 30.6673 | 58.0150 / 29.8562 | 58.0007 / 29.8361 | 24/26 | 12/26 |
| Aymanns | 79.2943 / 40.6808 | 76.6502 / 39.5004 | 76.8937 / 39.5918 | 4/5 | 1/5 |
| Running | 122.7876 / 82.4321 | 121.3755 / 81.6370 | 121.2025 / 81.4507 | 28/53 | 29/53 |
| Courtship | 68.6679 / 40.7733 | 68.8283 / 41.1807 | 68.3327 / 40.7727 | 3/13 | 9/13 |

| Cohort | Original dynamic | Earlier travel limit | Constant size control | New mean size / measured | New P90 / measured |
| --- | ---: | ---: | ---: | ---: | ---: |
| Chen | 57.1883 / 29.5576 | 57.3504 / 29.5739 | 57.7152 / 29.6828 | 14.5% | 14.1% |
| Aymanns | 75.9864 / 39.3857 | 76.2285 / 39.5367 | 76.5945 / 39.5263 | 16.6% | 17.2% |
| Running | 127.3671 / 93.0054 | 120.7353 / 81.0833 | 121.6946 / 81.6292 | 6.4% | 6.4% |
| Courtship | 70.8922 / 42.8946 | 68.4755 / 40.8801 | 68.6625 / 41.0344 | 12.5% | 12.4% |

The tapered rule reduced both mean errors relative to matched static and zero in Chen, running and courtship. It **failed the size criterion everywhere** and lost on both mean errors to the existing dynamic forecast in each treadmill study. The time-varying rule beat constant shrinkage on both errors in 0/26, 1/5, 25/53 and 7/13 units respectively.

- In running, the average differences from zero were −1.585 [−2.791, −.753] RMSE and −.981 [−2.694, +.138] MAE. Both 95% intervals against tapered static included zero. The earlier travel limit developed on the same runs gave smaller mean errors.
- In courtship, the difference in MAE from zero was **−.00058°/s** [−.549, +.484]. RMSE differed by −.335 [−1.280, +.428]. Only three pairs beat zero on both. This nominal mean crossing provides little support for a general improvement. The differences against tapered static were clearer, with intervals [−.835, −.193] RMSE and [−.589, −.225] MAE.
- No single treatment of inferred translation worked best across settings. The speed proxy, durations, camera sampling and movement context all differ. Reducing the output can improve average errors while worsening the magnitude deficit. We left the live model unchanged.

## Replay

Use the [two treadmill inputs](FOOTHOLD.md#reproduce-locally), [three local overground files](OVERGROUND.md#reproduce-locally), BANC graph and optional HDF5 support. The pair archive check also verifies the stair file even though the single stair case is excluded here.

```bash
backend/.venv/bin/python scripts/toolkit.py motor-study --cohort taper-test --out runs/toolkit/taper-test
```

The JSON contains unit-level hashes, 5,000-draw paired intervals, the four original lock hashes and all comparisons. The CSV contains the original and modified predictions’ errors separately for each animal or pair.
