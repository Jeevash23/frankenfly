# Can voltage resolve the last fraction of a degree?

**21 December 2026 · Questions 19–22 · development only.** In the first seven recordings, recent motion alone recovered nearly all of the measured position of the passively moved tibia. Adding voltage had no reliable benefit. A separate comparison asks how much of the voltage pattern at one movement recurs on a later sweep.

## Source and scope

[Agrawal et al.](https://elifesciences.org/articles/60299) report extension tuning, little heterogeneity of the basic response, differences in amplitude and hysteresis. Figure 2 and its discussion already establish directional differences. Question 19 stops there. The [authors’ code](https://github.com/sagrawal/InterneuronAnalysis) includes a measurement of steady activity in the middle second of each hold. The [CC0 deposit](https://zenodo.org/records/4307018) includes the monitored tibia and whole-cell voltage during externally imposed motion. Our screen uses neither a walking fly nor an intact behavior loop. It cannot establish a steering, wiring or feedback advantage.

Question 20 proposed comparing opposite stimulus orders. IDs begin at one in each file. In the overlap, the nominal frame rates differ for IDs 7–10. We found no key to establish which IDs, if any, refer to the same fly. No comparison of responses across files was attempted. For questions 21 and 22 we chose one file before looking at its responses, `13Balpha_extfirst_rampandhold.mat`. It begins with the tibia extended. The first sweep therefore begins by flexing it. The deposit's fly identifier defines a recording. All inferences are restricted to recordings. Published work, GitHub and Zenodo were checked before these screens. We found no exact match to the incremental predictions here. That search cannot establish novelty.

The file SHA-256 is `a7126e84ffeab6afe1407c92e9c4f0fc7a6d83a45af0c04208f1c0a94a40d6c0`. The range fetch checked ZIP metadata, length and CRC. Before decoding traces we split IDs 1–7 for development and 8–15 for potential confirmation. A reader checks MAT headers and payload hashes while converting only the requested development cells. No two angle or voltage payloads shared a checksum. Distinct bytes alone do not identify animals. ID 11 has 85 fewer frame triggers than measured angles at 50 Hz, a 1.70 s discrepancy. Every other later record has an absolute discrepancy of at most 0.067 s. No outcome value was used to decide this.

## Signal checks

We examined the time series before making predictions. In low-range half-second angle windows the correlation of adjacent first differences was −0.518 to −0.384 across development IDs. After applying a centered three-point box average as a positive control this became −0.016 to +0.329. In quiet 50 ms voltage windows at 20 kHz the raw lag-one **level** correlation was 0.626–0.851, compared with 0.975–0.991 after the box average. Voltage differences had alternating signs. Neither check can exclude arbitrary filtering, determine causality or identify exact latency. We used the deposited samples and the supplied camera triggers. We did not apply the plotting resampling code.

We identified a staircase of 11 movements each way, repeated twice. A timing template matched peaks in signed changes of measured angle. We measured all methods on the same steps. IDs 3 and 6 had multi-second trigger gaps. ID 3 lacked two paired steps. Its large angle excursion at about 151 s happened in a different interval from the gap at about 190 s. We cannot distinguish actual deflection from tracking problems. All seven IDs contributed with equal weight.

## Question 21 · small differences in angle

We used 152 pairs of corresponding steps. The target was mean angle at 1–2 s after movement on sweep two. The prior hold is the same step on sweep one. Recent position uses 0.8–1.0 s of sweep two. A ridge regression of departures from that value used movement, step order, measured position, direction and first-sweep information. Standardization and coefficients were fitted on the other six IDs in each fold. The steady-voltage version added changes in mean voltage relative to the pre-movement level and the first sweep. The larger panel included transient changes and noise. A negative control rotated voltage by half a direction's steps. Interpolation uses a later angle as well, so it is a retrospective check.

| Input | Mean recording RMSE (°) | Mean recording MAE (°) |
| --- | ---: | ---: |
| Same step on sweep one | 0.24113 | 0.13550 |
| Recent position | 0.19247 | 0.07566 |
| Movement model | 0.18337 | 0.07104 |
| Movement plus steady voltage | 0.18271 | 0.07073 |
| Movement plus voltage dynamics | 0.18299 | 0.07182 |
| Rotated voltage panel | 0.18583 | 0.07272 |
| Interpolated position | 0.14866 | 0.04734 |

The steady version improved RMSE in four of seven IDs. Omitting ID 3 from the **summary** left errors of 0.04618° and 0.03472° for movement compared with 0.04658° and 0.03485° for the steady version. This descriptive sensitivity check reused the same predictions. The lead reversed. We stopped without using a confirmation attempt.

## Question 22 · what repeats within a recording?

We reversed the response and measured the change in membrane potential from a pre-movement window to the middle of the hold. A movement model plus the first sweep's nearby responses had 0.4141 mV mean recording RMSE. Adding the matched response reduced that to 0.3609 mV. Copying the previous response had 0.4482 mV. A half-and-half average of the matched response and the other recordings' same-step average gave 0.3865 mV and a slightly better MAE than the first combined model. These comparisons include the earlier voltage as a measured input. No coefficient was estimated on the test ID.

We examined position curves, gain scaling, kernel widths, neighboring and shifted steps, previous voltage, and several ridge penalties. An informative check supplied voltage during the first second of the new response. In one comparison the error fell from 0.2700 to 0.2568 mV with the earlier sweep. The benefit varied and was concentrated in two IDs. Knowing how much voltage has already changed is highly informative. A repeatability result before seeing the response and an incremental result after seeing its onset would be different claims. All these numbers were used to choose comparisons. None is a confirmation.
