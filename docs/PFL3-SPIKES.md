# Single-cell steering and the timing of a reported spike

**21 December 2026 · Question 27 · Development only.** The single-cell screen stopped. One PFL3 recording did not consistently improve a 150 ms yaw forecast beyond the fly's own motion and the landmark. The 18 electrophysiology recordings from later dates remain reserved. This decision does not concern the separate two-color recordings.

## Existing work and timing

[Mussells Pires et al.](https://doi.org/10.1038/s41586-023-07006-3) show the relationship of left–right PFL3 activity to corrective turns. [Westeinde et al.](https://doi.org/10.1038/s41586-024-07039-2) independently study the transformation from heading to steering. This screen asks about added forecast skill on different recording dates. The [2024 release](https://zenodo.org/records/10145317) and [analysis code](https://github.com/MaimonLab/Converting_allo_goal_to_ego_steering) contain the timing and detection conventions.

The 50 Hz files record angular position, including the 30 ms advance applied to ball channels. We differenced wrapped angles and left two time steps between the latest ball position and the forecast time. The target is the displacement from seven to eight samples later divided by its elapsed time. The spike rate and voltage bins begin at the listed time and cover approximately the next 20 ms. The offline event detector filters in both directions and the voltage series also removes samples around spikes. One recorded frame cannot be treated as an instantaneous current measurement.

The audit compared lag correlations before and after an extra centered mean on each of 13 early records. A filter impulse check demonstrated a nonzero future contribution to the released spike marks. We left six 20 ms steps before using a processed electrophysiology bin and checked ten steps as well. These gaps reduce dependence on future samples. They cannot make a two-pass infinite impulse response filter strictly causal. The separate finite detector below reports only when the required signal has arrived.

## Prediction on early dates

Hold out each July 2021 date in turn. Train on the other PFL3 records, group repeated dates, align by recording side and apply the same models to three PEG control records. Average errors across the ten PFL3 recordings. Recording IDs need not be distinct animals. The ridge comparison kept 205,882 windows, skipping 484 according to the timing and quality masks. Values are degrees per second. The tree screen sampled every tenth frame instead of every fifth, so compare within each section.

| Screen | Inputs | RMSE | MAE |
| --- | --- | ---: | ---: |
| Ridge | Zero | 84.9850 | 55.6463 |
| Ridge | Motion, landmark and interaction terms | 81.1752 | 53.9048 |
| Ridge | Plus spikes | 81.1753 | 53.9358 |
| Ridge | Plus voltage | 81.2550 | 53.9705 |
| Ridge | Plus both | 81.2254 | 53.9783 |
| Trees | Motion and landmark | 81.0571 | 53.4691 |
| Trees | Plus spikes | 81.0220 | 53.4560 |
| Trees | Plus voltage | 81.0719 | 53.4775 |
| Trees | Plus both | 81.0340 | 53.4647 |
| Trees | Plus activity ten seconds earlier | 81.0480 | 53.4541 |

The small tree improvement with spikes did not survive a timing comparison on both errors. Extending the ridge guard to 200 ms gave 81.1745 and 53.9328 with spikes. The separate PEG tree comparison gave 78.9177 and 52.9552 for motion, and 78.9334 and 52.9549 with spikes. There was no basis for consuming the later dates.

## What can the spike detector reproduce?

We checked two high-rate July recordings against the published marks and the binned rates. The original offline processing reproduced all 12,832 marked samples and all 85,009 rate bins. Thresholds were taken from the source configuration for each recording. The marks are algorithm outputs, with no independently adjudicated spike labels here.

For each latency, truncate a centered bandpass impulse, remove its DC response and use its coefficients as a finite causal filter. Reserve the final 5 ms to check competing peaks. Use the **report time** for any prospective readout. Subtract the delay only to compare peak locations with reference marks. A prediction and mark can match within 1 ms, with no reuse. On the first trace, cutting the filter to ±10 ms without correcting its offset produced 24,819 detections for 3,174 marks. Removing the response to a constant signal and comparing local peaks reduced the count to 3,109. Endpoint losses count against agreement.

| Report delay | July 12 F1 | July 9 F1 |
| --- | ---: | ---: |
| 15 ms | 0.8881 | 0.9081 |
| 25 ms | 0.9819 | 0.9832 |
| 45 ms | 0.9969 | 0.9980 |
| 65 ms | 1.0000 | 0.9995 |

All four prefix cuts per delay per recording reproduced exactly the calls already available. A score of 1 within the tolerance still allows timing differences at the sample level. No DNa02 detector, archived forecast or circuit was changed.

Run `backend/.venv/bin/python scripts/toolkit.py spike-latency` to check the saved local timing audit. Add `--development` to read the two original July files and their camera-rate tables with the optional HDF5 reader. See the [file identities and settings](../data/recordings/pfl3-timing.json).
