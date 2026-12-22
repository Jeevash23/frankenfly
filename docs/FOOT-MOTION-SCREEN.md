# Can joint positions improve a short foot forecast?

**22 December 2026 UTC · exploration stopped.** In seven flies the current directions of the tibia and femur improved a quadratic regression for predicting the next movement of a foot. A stronger nonlinear model using the recent movement of the six feet alone was more accurate. The five flies recorded on the later date remain unused.

## What the recording can answer

[Haustein et al.](https://doi.org/10.3389/fbioe.2024.1357598) tracked body-relative landmarks at 400 Hz in a selection of roughly straight walks. The [archive](https://doi.org/10.7910/DVN/BBNPYX) includes neither a separate yaw measurement nor simultaneous neural activity. We evaluated signed movement of the tarsus along the body x-axis. These errors describe tracking coordinates. They cannot establish sensory feedback, muscle force or a turning mechanism.

The twelve [December 17, 2020 bouts](../data/recordings/haustein-downloads.json) contain 3,549 frames from seven flies. All 36 leg landmarks were present. We checked frame numbering, missing samples, exact linear interpolation, second differences and shared movement of the coordinate frame. We found no clear three-frame centered average. Processing by the upstream tracking algorithm could still affect small time differences.

At each cutoff, predictors can use all six foot trajectories through that frame, with recent delays, gait phase and a previous matching period. The target for lead L is the x-position at L + 10 ms minus that at L − 10 ms. The 15 ms target therefore starts 5 ms after cutoff. Fit separate models for the three pairs of legs, mirror left and right, and leave all trials of one fly out together. Average the per-leg RMSE and MAE within a trial, then trials within a fly, then the seven flies equally. Repeated windows are not independent animals. We used the same seven folds to choose and challenge the models.

## The gain changes with lead and reference

The first screen adds knee and ankle positions to a quadratic model. All five leads use the same 1,821 time points per leg. Positive gains favor the extra landmarks. Units are micrometres.

| Lead | Feet RMSE | Feet MAE | RMSE gain | MAE gain | Flies improving both |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 15 ms | 202.438 | 149.574 | +4.311 | +3.480 | 7 |
| 30 ms | 243.911 | 178.685 | +3.354 | +2.502 | 4 |
| 50 ms | 288.239 | 215.555 | −0.529 | −0.869 | 1 |
| 80 ms | 321.762 | 241.240 | −2.128 | −1.501 | 2 |
| 150 ms | 373.040 | 288.734 | −0.998 | −0.860 | 3 |

At 30 ms, using all 2,397 available time points, adding proximal positions to extremely randomized trees reduced RMSE by 0.503 µm and increased MAE by 0.600 µm. Boosted trees gained 2.313 µm and 0.393 µm, but their 218.074 and 151.254 µm errors were still worse than the best foot-only model at 216.926 and 150.729 µm. This ended question 34.

## Removing apparent changes in segment length

For question 36 we subtracted adjacent landmarks, normalized each resulting axis and used the orientations of the two segments of the same leg. This removes common translation and changing measured lengths. All rows below use the same 2,469 cutoff times per leg at 15 ms. The first two columns of errors use only movement of the feet.

| Model | Feet RMSE | Feet MAE | With axes RMSE | With axes MAE | Flies improving both |
| --- | ---: | ---: | ---: | ---: | ---: |
| Quadratic ridge | 196.331 | 141.579 | 191.040 | 138.124 | 7 |
| Extremely randomized trees | 179.007 | 124.622 | 183.158 | 127.350 | 3 |
| Gradient boosting | 184.372 | 128.362 | 187.271 | 130.593 | 1 |

Even in the regression, 10 ms older geometry did slightly better on absolute error at 138.108 µm. We also compared longer delays, the opposite leg, an adjacent leg, extra foot features and unnormalized positions. With the stronger tree reference none improved both errors. The opposite leg helped the boosted model slightly but still lost to the best foot-only model. A separate calculation checked the per-leg losses, seven fly averages and gain counts for all model pairs.

[Inter-leg coordination](https://doi.org/10.7554/eLife.46409), [limb trajectory prediction](https://elifesciences.org/articles/99005) and [joint encoding](https://pmc.ncbi.nlm.nih.gov/articles/PMC6481666/) motivated these comparisons. The result limits this specific prediction task. It does not show that joint signals are unimportant to a moving fly.
