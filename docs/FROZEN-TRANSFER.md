# Frozen transfer plan

2026-12-19. Exploratory re-use of Collie DNa02 motion-pulse files. Earlier aggregate errors and adapted results are already known. No searching across new target scores. No target fitting, target normalization, target voltage threshold tuning, training on observed yaw or choosing sign, gain or lag from target performance.

Primary: BANC v888 dynamic cord only. Use the published single ipsilateral DNa02 rate in Hz. At 100 Hz subtract its causal one-second exponential baseline, initialized at the first sample. Other channel changes are unknown and set to zero. Project side differences symmetrically onto the six descending cell inputs. Signed, leaky 20 ms relay and motor states (including recurrent contacts), 120 ms transport, approx. 160 ms total from previous preset. Normalize output to unit steady differential gain of DNa02 before adaptation. Assume one degree per spike and soften large excursions with 25 deg/s times tanh(x/25). No training, no test-set statistics, reset each trial.

Secondary: static control, same causal baseline, 160 ms delay, same gain and saturation. Recurrence ablation. Wrong trial control (roll predictions by one trial). Compare to zero and yaw 200 ms earlier. Also test conventional simulation-trained unilateral ridge transfer from both new 30 s FlyGym seeds (3,4; jump seed 11), same method as previous reports. No tuning from these results.

Score the same 11 flies and all 316 trials at 100 Hz after first 500 ms in each trial, RMSE averaged equally per fly, paired bootstrap on 11 flies (5000 resamples, seed 42). Compute offline predictions without yaw before opening target yaw. The supplied rates are smoothed, not an online forecasting test.
