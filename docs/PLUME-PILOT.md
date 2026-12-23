# A steering forecast can expire before its image is ready

**22 December 2026 UTC · one development fly · no confirmation attempted.** Adding the relative direction of FC2 and EPG activity did not improve both steering errors against a competitive movement predictor. Correcting for how far the fly turned between imaging and prediction improved RMSE slightly and worsened MAE. Five other imaging flies are still unused.

[Siliciano et al.](https://doi.org/10.1038/s41586-026-10827-7) already showed that the FC2 phase can change before a return to the odor boundary. [Mussells Pires et al.](https://doi.org/10.1038/s41586-023-07006-3) describe steering based on the difference between a goal direction and a heading signal. Our question was whether current, usable neural measurements improve a numerical forecast beyond the same animal's recent movement. The published [navigation model](https://github.com/rutalaboratory/Edge-Tracking-Model) predicts trajectories on a different time scale. Its whole-trajectory state estimates and crossing windows are unsuitable as past-only inputs. We included crossing history and direction as behavioral references.

## What was available at prediction time?

Only folder f1 in [the 2026 navigation archive](https://zenodo.org/records/20751812) was used. Two [verified HDF5 members](../data/recordings/plume-clock.json) contain individual ball frames, exposure times, experiment logs and the aligned signals. No pickle file or object block was read.

The 10 Hz imaging table interpolates between the centers of four-plane stacks. Slice labels are 64.66 ms apart. An entire stack takes 258.64 ms, or about 3.87 stacks per second. The last plane label comes 96.99 ms after the center. A displayed value between two centers needs data from the later stack. There are 18,066 finite display rows and one empty terminal row.

| When to count the final image | Minimum delay | Median | Maximum | Rows later than +150 ms |
| --- | ---: | ---: | ---: | ---: |
| Last contributing plane label | 96.99 ms | 226.27 ms | 355.55 ms | 14,357 |
| Allow one full interval for that plane | 161.65 ms | 290.93 ms | 420.21 ms | 18,066 |
| Add a 75 ms guard | 236.65 ms | 365.93 ms | 495.21 ms | 18,066 |

The second row assumes a slice timestamp marks its start. The third adds a chosen margin for timing uncertainty. Neither is a measured computer processing delay. Even the first row shows that using the displayed value as available at its own timestamp would be unsafe. An input has to be ready by the cutoff, even when it would finish before the future target.

We recovered each native stack value from two samples on the preceding straight segment. A separate calculation from the following segment checked 6,976 shared knots across 48 channels. The maximum discrepancy was below 2 × 10⁻¹². The tool checks interior samples as well. Only the earlier segment enters the reconstructed signal. A trailing normalization of one plus ΔF/F removes an unknown multiplicative scale from the original session baseline. Multiplying columns by different constants and trimming future data left earlier features unchanged. Image registration and clock drift remain potential sources of error. This computational check cannot establish live availability.

The aligned yaw table has a separate issue. For 17,386 of 17,395 usable integer-centered rows, its yaw matches the average of five camera samples spanning two frames before and after the center. We used only native FicTrac increments. They match the change in heading with reversed sign on all 107,998 consecutive pairs in the aligned full-rate record. There are 137 gaps, including three tracker resets. We excluded gaps from the two seconds of movement history through the end of each target. Older pre-existing crossing memories and delayed controls can extend further back. We used the pulse and camera clock with an offset estimated at the beginning of the record.

## What happened at 150 ms?

The outcome is signed heading velocity from the ninth future camera increment, ending about 150 ms after cutoff. There were 22,835 overlapping windows sampled at stride four after 120 s. The last allowed stack center was typically 366 ms old. We held out six contiguous blocks in turn, omitting nine seconds on either side from the fit. These are correlated periods of **one fly**. Other periods, including later ones, can train the development model. This is neither an online learning experiment nor an estimate for new animals.

| Predictors | RMSE (°/s) | MAE (°/s) |
| --- | ---: | ---: |
| Zero turn | 142.379 | 87.424 |
| Recent motion, ridge | 139.455 | 87.814 |
| Motion, heading, odor and previous crossings, ridge | 138.424 | 88.171 |
| Same ridge plus the sine of FC2 minus EPG phase | 138.430 | 88.194 |
| Same ridge plus paired regional histories and relative phase | 138.572 | 89.290 |
| Nonlinear motion, including rotation since imaging | 136.275 | 84.528 |
| Nonlinear motion with the boundary history | 136.110 | 84.498 |
| Previous row plus a direction correction of up to 5°/s | 136.052 | 84.626 |

The two nonlinear rows combine 40% of a boosted mean prediction and 60% of a boosted median prediction. Both individual forecasts and four mixtures were inspected. The 40% mixture illustrates the tradeoff. It does not minimize either error. We also checked each area separately, the lower fan-shaped region, amplitude alone, older stacks, reversed and reflected angles, the same movement since the last image without neural data and a further 200 ms offset. In the last row, adding the measured change of reference frame to the relative neural angle lowered squared error in five of six blocks but raised absolute error in all six. Across the candidate gains, no useful gain beat the strongest movement controls on both measures.

Longer targets were mean angular velocities over future intervals. For the same paired ridge comparison the results were as follows.

| Future interval | Windows | Behavior RMSE / MAE | With both populations |
| --- | ---: | ---: | ---: |
| 400–600 ms | 22,445 | 103.011 / 65.203 | 103.491 / 66.640 |
| 0.5–1.5 s | 21,663 | 42.592 / 29.848 | 42.966 / 30.325 |
| 1–3 s | 20,432 | 25.999 / 18.818 | 26.200 / 18.949 |

The result sets a limit on these predictors. It does not refute a role for FC2 or EPG neurons in navigation. The data do not include measured leg motion, descending spikes or a test of the ventral nerve cord. A second script checked every target against raw rotation, all timing guards and the recorded phase gains.

## Check the clock locally

Run `backend/.venv/bin/python scripts/toolkit.py imaging-clock` with the two installed f1 files and the optional h5py dependency. The command reads only the fixed manifest and files. It needs no network. In **Experiments → Reports** search for `clock22-pilot`. Select a horizon to see the counts at that time. The agent can call `run_toolkit` with `imaging-clock`. The optional `--horizon-ms` and `--guard-ms` switches change only the timing calculation.

The original public data are available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See [attribution and derived measures](ATTRIBUTION.md). The timing check does not repeat the model fits or inspect f2–f6.
