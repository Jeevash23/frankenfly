# Speed helped most when flies were nearly still

> **Correction · 21 December 2026.** This tests motion-derived spread only. It does not validate neural timing or a wiring mechanism. Gains in the full distribution score came from the slowest band. These recordings now count as exploration data. [Audit and controls](FORECAST-AUDIT.md)

On nine new flies from another laboratory, weighting the width of a turn forecast by walking speed improved all three prespecified average scores. Every fly improved on the large-turn Brier score and on conditional 80% coverage. The improvement in the score for the entire distribution was small and uncertain. This experiment tests a behavior rule developed on [arena videos](SCENE.md). It cannot establish that descending neurons or a particular ventral nerve cord circuit are responsible.

## Data and forecasts

[Brezovec, Berger, Druckmann and Clandinin](https://doi.org/10.48324/dandi.000727/0.240106.0043) recorded flies walking on a ball in darkness. Each of the nine IDs has 90,000 nominal 50 Hz samples. Six dates contributed 4.5 hours of data. Each fly supplied 17,958 eligible cutoffs for a total of 161,622. The unit for averages, resampling and tests is the fly. The dates are a separate sensitivity check. Histories overlap heavily.

The [protocol](BALL-PLAN.md) was committed at `a97121a` before behavior was decoded. The [forecast lock](BALL-FORECASTS.json) at `eedaa5f` and [range index](../data/recordings/ball-downloads.json) at `1ea4009` precede computation of the response. These are local records of the work. We used all nine behavior files and no prior outcomes from these flies. Neither parameters nor cutoffs were chosen on the test set.

- Four channels per recording matched the original HDF5 reader byte for byte. Removing the sample suffix after each of three cutoffs per fly left every forecast unchanged.
- The [NWB conversion](https://catalystneuro.com/nwb-conversions/thomas-clandinin/) uses a nominal clock and a 9 mm ball. AnimalHeading contains native radians. Heading changes equal the negative lab-frame z rotation to the reported precision. The largest per-fly mean absolute difference between 2D step length and scalar speed times the radius was below 0.000015 mm per frame.
- The recorded [FicTrac](https://github.com/rjdmoore/fictrac/blob/master/doc/data_header.txt) data have no foot landmarks. The processed imaging clock in fly 098 was about 1.88 volumes/s. We used ball motion alone and made no neural timing inference.
- The fixed center is a speed-tapered version of yaw over the previous 100 ms. Distribution offsets use both signs of the last twenty trailing 40 ms rates, 100 ms apart. Only the width changes in the primary comparison. The rule multiplies those offsets by `clip(0.3 + 0.7 × speed, 0.3, 1.3)` with speed in mm/s. This applies the original factor to a different sensor. The target is mean turn rate from +100 to +200 ms.

## Did the speed correction transfer?

| Lower is better | Original | Speed adjusted | Paired change, 95% fly bootstrap | Improved | Holm p |
| --- | ---: | ---: | ---: | ---: | ---: |
| CRPS (°/s) | 36.64156 | 36.52743 | −0.11413 [−0.29974, +0.11859] | 7/9 | .08984 |
| Brier for absolute yaw ≥ 30°/s | .186071 | .173101 | −.012969 [−.014909, −.011149] | 9/9 | .00586 |
| Mean absolute error in 80% coverage (percentage points) | 8.65 | 2.54 | −6.11 [−6.86, −5.26] | 9/9 | .00586 |

The [protocol](BALL-PLAN.md) requires all three means to fall. Seven flies and four dates improved on all three. The same means remained favorable with equal date weighting and when omitting any one fly. The adjusted sign tests use the three primary comparisons and omit ties. The CRPS interval includes zero. CRPS evaluates the entire distribution. Brier evaluates the probability of one event. The last row averages deviations within each fly before combining flies.

| Speed (mm/s) | Cutoffs | Original 80% | Adjusted 80% | Width before → after (°/s) | Change in CRPS (°/s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Below 1 | 84,193 | 88.96% | 79.41% | 111.78 → 71.01 | −1.29 |
| 1 to below 3 | 34,184 | 74.21% | 79.21% | 197.94 → 247.89 | +0.86 |
| 3 or above | 43,245 | 68.79% | 76.20% | 258.76 → 336.39 | +0.96 |

**Exploratory explanation.** Every fly had lower CRPS below 1 mm/s and higher CRPS in both moving bands. The widest intervals covered more outcomes during fast walking, at a cost in distribution score. Flies 087 and 100 lost more during fast walking than they gained near rest. An interval can cover the right fraction and still give too much weight to implausible values elsewhere in the distribution. This pattern motivates testing separate changes to near-rest and moving forecasts on new data.

Overall, nominal 50%, 80% and 90% intervals covered 53.47%, 79.05% and 87.42%. Large turns were predicted 36.54% of the time versus 33.51% observed. Using older offsets raised adjusted CRPS to 38.38978 and Brier to .219219. Switching to 100 ms offsets gave 36.65970 and .176006. Neither secondary comparison replaced the primary.

## What about single turn estimates?

| Point prediction | RMSE (°/s) | MAE (°/s) | Mean absolute size (°/s) | Absolute P90 (°/s) |
| --- | ---: | ---: | ---: | ---: |
| Zero | 81.77226 | 44.83964 | 0 | 0 |
| Decayed yaw | 77.59064 | 43.95649 | 12.847 | 39.180 |
| Speed-tapered yaw | 78.72467 | 43.93853 | 6.837 | 22.684 |
| Measured | — | — | 44.840 | 136.745 |

The tapered point estimate improved both errors over zero in seven flies. Untapered decay was better on RMSE. Neither point prediction captured realistic turn sizes. The adjusted distribution samples reached 53.245°/s in mean absolute value and 156.601°/s at P90. These are properties of repeated samples, separate from single predictions.

## Run locally

```bash
p=backend/.venv/bin/python
"$p" scripts/fetch_recording.py --cohort ball-test
"$p" scripts/toolkit.py motor-study --cohort ball-test --out runs/toolkit/ball-test
```

Only 85,497,659 bytes of [verified public ranges](../data/recordings/ball-downloads.json) are needed from the roughly 610 GB archive. Add `--offline` to the first command to check a local cache. The replay needs no extra HDF5 library. The range index encodes zlib-compressed little-endian double chunks in column order. Each decoded full channel has a second digest. The [Notebook and agent](USAGE.md#turning-and-neural-recordings) expose the same outcomes as the CLI.
