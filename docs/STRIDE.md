# Stride signals and course correction

> **Correction · 21 December 2026.** The descriptive voltage and phase results remain unchanged. These recordings now count as exploration data. The adjustment for previous motion cannot by itself establish a new neural forecasting effect. [Audit and controls](FORECAST-AUDIT.md)

**A conditional association can be real and still fail as a forecast.** A fixed rise in HS voltage predicted the wrong turn direction in these data. Accounting for prior motion reversed the association in evoked walking and in a separate spontaneous set. Simply adding the voltage signal to recent turning made the forecasts worse.

These are computational reanalyses of [Fujiwara, Brotas and Chiappe (2022)](https://doi.org/10.1016/j.neuron.2022.04.008), using their [public HS archive](https://doi.org/10.5281/zenodo.6365304) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Their paper already reports course correction, feedback and phase-dependent responses. Our contribution is a comparison of explicitly timed forecasts, controlled associations and independently summarized archived perturbations. HS cells are visual interneurons. The archive does not directly measure the DNa01 or DNa02 inputs used in the [contact model](FOOTHOLD.md).

## What was fixed before scoring

- [Stride protocol](STRIDE-PLAN.md) and [prediction fingerprints](STRIDE-FORECASTS.json), recorded in local git by `125299b`. Every clip was partitioned at a source boundary. The first comparison used only voltage and leg movement up through 60 ms before the prediction time.
- [Correction protocol](CORRECTION-PLAN.md) and [input fingerprints](CORRECTION-FORECASTS.json), recorded by `b0255bd`. This follow-up was motivated by the previous result. It uses other files in the same publication. It includes an explicit sensitivity to fractional event markers.
- All estimates give one vote to each eligible recording, with 95% bootstrap intervals resampling entire recordings. The independent animal identity of every file cannot be verified. Adjacent windows are correlated. Each comparison below has its own eligibility criteria. No coefficients were trained on any target. Partial correlations are retrospective diagnostics using the recorded outcomes.

## Direction in evoked walking

30 recordings provided 3,250 one-second clips. At four fixed times per clip, we compared an HS voltage contrast and a left-foreleg speed contrast against subsequent angular velocity. The target was the mean velocity from 100 through 200 ms, centered at 150 ms. Of 13,000 windows, 9,517 reached 30°/s in either direction. A recording needed at least ten large turns of each sign to contribute to the direction analysis. 25 qualified. Retain all 30 for continuous correlations.

| Discriminator | Within-recording mean AUROC | 95% interval |
| --- | ---: | ---: |
| Signed HS rise | 0.4114 | 0.3847–0.4374 |
| Left foreleg | 0.4938 | 0.4743–0.5152 |
| Sum after fixed scaling | 0.4253 | 0.4010–0.4493 |
| Delayed HS rise, 120 ms guard | 0.4545 | 0.4148–0.4951 |
| Reversed HS | 0.5886 | 0.5626–0.6153 |
| Half-record rotation | 0.4895 | 0.4743–0.5048 |
| Recent yaw, behavior available | 0.8563 | 0.8231–0.8890 |

Chance is 0.5. The primary score failed its one-sided clip-rotation test (p = 1, null mean 0.501). Left and right recordings gave 0.413 and 0.411. The planned reversed control is the arithmetic complement of the failed score. The average correlation between signed rise and continuous yaw was −0.062. After controlling recent yaw and the preceding 100 ms mean, it was +0.212 [0.165, 0.259].

## Does the reversal transfer?

All 25 spontaneous treadmill records passed the boundary checks. We sampled 124,485 windows in 1,678 bouts. The primary partial correlation was positive in every file, with a mean of **+0.127** [0.101, 0.155] and one-sided sign p = 2.98 × 10⁻⁸. The mean marginal correlation was −0.071 [−0.113, −0.033]. Adjusting for ten recent yaw bins and five speed bins left +0.078 [0.056, 0.102]. With a 120 ms voltage guard it was +0.099. Rotating the signal by half a recording gave −0.001.

One possible explanation is that a component of the voltage tracks an ongoing drift while another is associated with its correction. Conditioning on prior behavior changes what the correlation measures. A shared input, measurement processing or conditioning alone could produce a reversal. This test cannot determine whether the signal caused a correction.

The fixed comparison used a 120 ms decay, a horizon plus guard of 210 ms and an assumed 30°/s per mV. These formulas use privileged past behavior. In the same units and on the same set of windows, they gave the following means.

| Forecast | RMSE (°/s) | MAE (°/s) | AUROC |
| --- | ---: | ---: | ---: |
| Zero | 86.5966 | 59.2751 | 0.5000 |
| Recent yaw | 80.0498 | 54.8703 | 0.8142 |
| Recent yaw plus HS | 80.2510 | 55.1993 | 0.8025 |
| Recent yaw minus HS | 80.0557 | 55.0482 | 0.7919 |

## Does voltage follow the stride?

In 51 separate spontaneous walking files, compute the first harmonic of 12 phase-binned voltage means for left front-leg strides above 5 mm/s. Fifty recordings met the ten-samples-per-bin threshold. The third comparison shares the affected group with the second. These are associations across genotype groups in published data.

| Affected group minus control | Change in amplitude (mV) | 95% interval | Holm p |
| --- | ---: | ---: | ---: |
| LegTNT minus LegTNTCtl | −0.1246 | −0.1563 to −0.0933 | 0.0012 |
| ANKir minus ANGAL4Ctl | −0.1105 | −0.1917 to −0.0264 | 0.0198 |
| ANKir minus ANUASCtl | −0.0502 | −0.1193 to +0.0213 | 0.0867 |

The leg sensory group had a mean of 0.0485 mV compared with 0.1731 mV in controls. The 5–10 mm/s band showed a similar gap. Only one leg-control file and no ascending-pathway recordings qualified in all three speed bands. A full speed-standardized comparison is therefore unsupported. One ascending control file, ANUASCtl-05, did not qualify overall.

## What happens after an archived perturbation?

In 10 of 11 activation files, at least five events in each stance state met the speed and timing criteria. Across 779 stance and 306 swing events the early, 20–50 ms rightward response averaged 5.253°/s larger during stance [3.319, 7.016]. All 10 differences had the same sign (adjusted p = 0.00195). The pre-event control gave −0.914 [−6.553, 4.340]. The 100–200 ms difference was −2.133 [−7.726, 2.938]. A threshold-crossing definition of onset gave an early difference of 5.276°/s. The groups are observational phase strata within the stimulated recordings. Natural phase-dependent motion remains a possible explanation.

In a second contrast over two seconds, the extra leftward change in fast versus slow walking in affected records relative to controls was 9.847°/s [−1.544, 21.862], adjusted p = 0.0643. Twelve affected and ten control recordings were eligible. Omitting the zero-start record gave 10.401°/s. This analysis leaves the size of the speed interaction uncertain.

## How much of the stance difference occurs during ordinary walking?

We revisited the activation records **after** observing the initial early difference. See the [match plan](OFFSET-PLAN.md) and [frozen matches](OFFSET-MATCHES.json) from `b301c4f`. In each recording we paired events with an earlier, unstimulated interval in the same cycle, 1–4.5 s before the event. The foreleg state had to match. Time in state had to agree within 10 ms, and preceding 500 ms and 100 ms speed means within 1 and 2 mm/s. The comparison window was free of pulses. We used neither the angular velocity nor future speed to choose matches. The annotation itself may contain offline information.

858/1,115 events found matches. Nine recordings had at least five in each state, leaving 589 stance and 235 swing pairs. Mean absolute differences in the two speed measures were 0.34 and 0.63 mm/s. The average difference in capped state duration was 0.052 frames. All event and comparison columns below use these same pairs, so the original 10-recording estimate of 5.253°/s changes on this subset.

| Stance minus swing (°/s) | Event | Between events | Event minus comparison, 95% interval |
| --- | ---: | ---: | ---: |
| Before the event | 4.29 | −1.91 | +6.20 [+0.68, +12.35] |
| 20–50 ms | 8.74 | 9.27 | −0.53 [−5.28, +4.95] |
| 100–200 ms | 1.77 | 2.30 | −0.53 [−10.18, +9.88] |

The early difference after subtraction was positive in 4/9 recordings, two-sided sign p = 1. Using state one sample earlier, threshold-crossing event markers or a shorter comparison window gave −1.57, +0.13 or −0.79°/s. All intervals included zero. The pre-event mismatch warns that gait and speed alone did not balance prior turning. The controls are observational, so these data cannot establish equivalence or rule out a phase-dependent effect.

A later response was apparent in **both** states. At 100–200 ms the rightward change relative to matched walking averaged 18.82 [9.35, 27.89]°/s in stance and 19.35 [5.17, 34.06]°/s in swing. A separate check used 4,932 intervals at whole seconds before the pulses with the speed criterion applied locally. In the 10 eligible files the average late response over both phases was 22.56 [10.33, 35.86]°/s greater during events. The early phase contrast was 5.25 during events and 10.33°/s at those comparison times. Fixed offsets do not match the state histories. These controls show why the size of an average response and a phase-specific enhancement need separate tests.

### Timing depends on the response threshold

The [published study, Figure 6K](https://doi.org/10.1016/j.neuron.2022.04.008) measured the first threshold crossing of the mean response. Our 20–50 ms amplitude comparison asks a different question. In an [exploratory timing check](RESPONSE-CHECK.md) we used the first post-event sample above the baseline mean plus two baseline SDs in the rightward direction. The baseline is the preceding 100 ms of each phase-average trace. The authors report seven flies. We could not establish their exact inclusion set. The released function refers to a minimum count without setting it locally, so we retained the five-event rule.

- Eight of ten eligible recordings yielded both crossings within 500 ms. Stance crossed earlier in seven. The mean stance-minus-swing latency was −71.25 ms [−117.50, −31.25]. Counting a missing crossing at the observation limit gave −57.0 ms [−145, +43] across all ten. Capped times are sensitivity values.
- Baseline SD averaged 3.90°/s in stance and 5.63°/s in swing. Using a common threshold height within each recording, twice the square root of the average baseline variance, yielded −11.25 ms [−73.75, +52.50] on the same eight pairs. Four crossed earlier in stance. The capped difference was −6 ms.
- Between pulses the same rule also found earlier crossings in stance, with frequent non-crossings. Only three of eleven periodic-control records yielded both crossings. A crossing time can reflect rhythmic motion, baseline noise and unequal event counts. This analysis cannot assign a unique neural delay.

The JSON retains the original `activation` estimate, the separate `matched` comparison and `timing` controls, with the inclusion counts and the state-specific traces.

## Reproduce

Use the existing optional HDF5 support from `./scripts/setup.sh --with nwb`. It is already installed in the research checkout. The stride comparison needs Data2.zip (335 MB). The correction comparison reuses it and adds Data1.zip (776 MB). Omit `--offline` for the first download.

```bash
p=backend/.venv/bin/python
for cohort in stride-test correction-test; do
  "$p" scripts/fetch_recording.py --cohort "$cohort" --offline
  "$p" scripts/toolkit.py motor-study --cohort "$cohort" --out "runs/toolkit/$cohort"
done
```

The CSV files hold the direction scores or spontaneous recording estimates. The JSON includes all contrast summaries, phase curves, exclusion lists, response traces and controls. See the [data license](../data/recordings/LICENSE.md) for attribution and changes.
