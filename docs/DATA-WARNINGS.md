# Timing and exact zeros in the steering recordings

**21 December 2026 · retrospective checks.** The nominal horizon is the difference between two time labels. A filter that uses later samples can reduce the time separating input and outcome. Truncating an already smoothed trace at the forecast time cannot undo this. Keep the original scores for reproduction. Use these checks before interpreting a prediction as prospective.

## Chen ascending-neuron screen

The [public CSVs](https://doi.org/10.7910/DVN/MR7CH8) contain processed ball measurements. The [preprocessing script](https://github.com/NeLy-EPFL/Ascending_neuron_screen_analysis_pipeline/blob/1dd7cbdc347f5484e22ff4ab1a5f4f132b397c76/scripts_for_public/01_preprocessing_of_df3d_data.py#L158-L165) passes an 81-sample boxcar to [utils2p](https://github.com/NeLy-EPFL/utils2p/blob/ead92e604f01bbf38c9543d4c4650feba930732d/utils2p/main.py#L1295-L1301). The convolution is centered, with 40 optical-flow samples on either side. Camera-frame averages contain information from outside the frame.

An isolated-motion check found 2,316 seven-frame runs among 7,391 nonzero yaw runs bounded by zeros. Seven frames at 30 Hz is about 230 ms. That is **an empirical width estimate**, not an exact impulse response or a seven-frame rule for every recording. A target labeled +100 to +200 ms can include motion from near the cutoff and as late as roughly +310 ms. The leg-only forecasts did not use yaw. The recent-yaw, quiet and onset comparisons that do use it can include some future motion.

On the 11 muscle-test flies, a persistence gain fit to other flies scored 61.07°/s RMSE with unguarded yaw and 64.74 with a guard, versus 64.56 for zero. The guarded comparison ends the history `ceil(0.12 × Hz) + 1` frames before the cutoff, five frames on a 30 Hz camera or four at 20 Hz. Recompute from raw flow with a past-only kernel when possible. A guard is an approximation when the raw clock is unavailable. The interpolated fluorescence also needs a completed-scan guard.

### How often is the target exactly zero?

Each row averages percentages over flies after pooling eligible windows within fly. The three columns distinguish exact cancellation, all yaw samples being zero and all three recorded channels (pitch, roll, yaw) being zero throughout. The first two columns agree to the displayed precision.

| Original cohort | Flies | Windows | Mean yaw zero | Every yaw zero | All three axes zero |
| --- | ---: | ---: | ---: | ---: | ---: |
| Phase | 9 | 427,286 | 33.16% | 33.16% | 32.08% |
| Phase agreement | 5 | 196,437 | 37.84% | 37.84% | 36.73% |
| Muscle | 11 | 685,131 | 41.53% | 41.53% | 40.46% |

The oft-quoted **33–42%** describes zero mean yaw. Some of those windows include forward or sideways motion. Even three zero channels establish only the absence of *measured* ball motion. The median turn rate is zero in every one of these 25 flies. That makes zero a strong constant comparator for absolute error. It does not make conditional prediction impossible.

To reproduce the table from the verified local CSVs, run `backend/.venv/bin/python scripts/check_chen_windows.py`. The script checks that duplicate regions carry the same motion, uses the original clocks and cutoffs, and prints JSON with separate fly and cohort results. It reads no forecasts.

The **Chen and Hermans DNa01 experiments** use a different [optical-flow archive](https://doi.org/10.7910/DVN/ITSOAQ). The raw integer traces show isolated one- and two-sample runs. This check found no comparable wide centered smoother there. Do not apply the ascending-screen correction just because the authors overlap.

## Collie motion pulses

Both the angular velocity and published spike rate in the [motion-pulse archive](https://doi.org/10.5281/zenodo.15474938) have centered smoothing.

- The [acquisition settings](https://github.com/wilson-lab/CollieWilson/blob/65d72773121ffe148b56b8ba4f594a7a51c51789/Data_Acquisition_Code/experiment%20routines/processExptData.m#L139-L141) and [bidirectional convolution](https://github.com/wilson-lab/CollieWilson/blob/65d72773121ffe148b56b8ba4f594a7a51c51789/Data_Acquisition_Code/support%20scripts/gaussSmooth.m#L44-L58) indicate two Gaussian windows, first on position and then on velocity. At about 667 Hz their combined effective standard deviation is roughly 48 ms, reaching about 225 ms to each side. In four archived traces, mean power from 10 to 15 Hz was about 10⁻⁷ to 10⁻⁶ of power from 0.5 to 2 Hz.
- The [published spike-rate calculation](https://github.com/wilson-lab/CollieWilson/blob/65d72773121ffe148b56b8ba4f594a7a51c51789/Data_Acquisition_Code/support%20scripts/convolveSpikeRate_input.m#L90-L98) uses a centered Gaussian with a standard deviation near 50 ms. Use spikes detected from voltage with a guard for detection latency. Treat the archived smoothed rate as a retrospective input. The historical 10 Hz threshold was also informed by these recordings.

| First yaw lag relative to target | RMSE (°/s) | MAE (°/s) | Skill relative to zero |
| --- | ---: | ---: | ---: |
| 150 ms, overlapping filters | 21.37 | 11.70 | 89.3% |
| 380 ms, guarded history | 65.82 | 37.91 | −1.3% |

These are cross-fly yaw-history filters on the same 11 flies. The 380 ms lag adds 230 ms of guard before the nominal forecast time. Skill here is one minus the squared ratio of equal-fly mean RMSEs. The 89.3% figure is contaminated by overlapping smoothing. The guard keeps the predictor from using raw motion beyond its cutoff under the stated kernel approximation. The *target* remains smoothed and can include earlier movement. For an unambiguous lead time, rebuild the outcome too.

## Other preparations and future comparisons

- In the [Rayshubskiy archive](https://elifesciences.org/articles/102230), use the original yaw channel. In the files with exact zeros, isolated motion often lasts a single sample. The audit found no analogous broad centered kernel and used a 170 ms first yaw lag for a 150 ms prediction. Peak detection can still require a few subsequent voltage samples.
- The [Howard recordings](https://doi.org/10.5281/zenodo.3497587) have a centered 300-sample boxcar. The historical analysis allowed 120 ms for motion and 250 ms for optics. A stronger motion baseline changes the interpretation even with those guards. See the [correction](SEROTONIN.md).
- Check the source transformation and clock first. If preprocessing is unknown, inspect isolated events, lag correlations and spectra. A smooth spectrum alone does not reveal the direction of a filter. Perturbing future samples tests the analysis code only if upstream processing is also repeated. Mark unresolved timing as retrospective and keep it out of a confirming causal claim.

## Duplicate 10Bα traces across leg-vibration files

**21 December 2026.** In the [Agrawal deposit](https://zenodo.org/records/4307018) the files have local IDs. Whole-file comparisons miss repeated data. The following array pairs match byte for byte by SHA-256, separately for the complete voltage samples and the complete piezo sensor samples. The names omit the shared `10Balpha_` prefix and `_vibration.mat` suffix.

| File and ID | Same two raw arrays |
| --- | --- |
| preMLA 1 | middleamp 2 |
| preMLA 2 | middleamp 4 |
| prePTX 1 | postMLA 2 |
| prePTX 2 | middleamp 10 |
| prePTX 3 | middleamp 13 |
| prePTX 4 | middleamp 14 |

All six pre-treatment records already appear elsewhere in these five files. This may follow the experimental sequence. It does not imply a labeling error. Matching labels across files cannot establish biological independence, and the two preMLA IDs and three postMLA IDs do not form three unique pairs. The [harmonic measurement](VIBRATION-RESULTS.md) used only middleamp, whose 15 voltage arrays and 15 monitor arrays were each distinct. No treatment record counted as another test.

## Plume-tracking imaging

**22 December 2026 · one development fly.** In [folder f1](https://zenodo.org/records/20751812), 17,386 of 17,395 eligible aligned yaw samples agree with a five-frame centered average. Use the native tracking increments and the camera counter. The 10 Hz neural trace interpolates between stacks taken about 3.87 times a second. In 14,357 of 18,066 rows the last contributing plane label lies *more than 150 ms after* the displayed sample. A full final slice would increase the maximum delay to about 420 ms. Treat the timing and software buffer separately. The [timing audit](PLUME-PILOT.md) shows how to check both and recover past-only measurements. These counts apply only to f1.
