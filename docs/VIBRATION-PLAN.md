# A phase-aligned 400 Hz signal during 200 Hz leg vibration

**Question 25 · 21 December 2026 · written before decoding the ten test recordings.** The primary measurement is the median across recording IDs of the 400 Hz voltage amplitude above the largest of five controls. Each ID contributes once. This is a measurement during imposed vibration. It cannot locate a neural generator, establish a mechanism, predict future motion or resolve unmeasured nonlinear electrical or mechanical artifacts.

## Prior work and selection

[Agrawal et al.](https://elifesciences.org/articles/60299) characterized responses of 10Bα cells to both directions of movement, tuning to vibration and the change in mean voltage during the first 500 ms. [Azevedo and Wilson](https://pmc.ncbi.nlm.nih.gov/articles/PMC5771506/) studied frequency doubling in a different fly sensory system. We checked publications, [the authors’ code](https://github.com/sagrawal/InterneuronAnalysis), GitHub and [Zenodo](https://zenodo.org/records/4307018). The searches did not identify this particular second-harmonic test. They do not establish novelty.

Use only `10Balpha_middleamp_vibration.mat` in the 2020 CC0 electrophysiology deposit. The [inventory](../data/recordings/agrawal-vibration.json) records the source range, checksums, IDs and sample sizes. Before inspecting the responses, allocate IDs 1–5 to development and 6–15 to the single test. The MAT reader checks the raw file and cell hashes. Only requested IDs become numerical arrays. The release identifies a fly for each ID. These IDs are from one experiment and one laboratory.

Development compared voltage and monitor amplitudes, phases, three subwindows, neighbors and quiet windows at 200, 400, 800, 1200, 1600 and 2000 Hz and the first four harmonics. 1200 Hz and its multiples were visible during quiet periods and overlap 60 Hz harmonics. Only 200 Hz had convincing repeated second-harmonic voltage above the noise floor. The 400 Hz test frequency is 20 Hz from the nearest 60 Hz harmonic. The monitor also had a small 400 Hz component. The choice of frequency, windows, thresholds and controls was informed by these five records. Follow-up comparisons with other cell groups or antagonist treatments have no role in this decision.

## Measurement

1. Both voltage and piezo must be finite, simultaneous at 20 kHz and at least 100 s long. Before measuring phase, divide each signal into 25 ms blocks. In the quietest quartile by peak-to-peak range, compare the lag-one correlation of increments to that after a centered three-sample mean. Require negative native correlations for both signals, as observed in development. This diagnostic checks compatibility with the recorded bandwidth. It cannot exclude all upstream filtering.
2. Identify each bout from the internal actuator sensor alone. In nonoverlapping 100 ms blocks choose the largest of the six carrier amplitudes if above 0.001 sensor units. Ignore runs shorter than 0.5 s. Require two or three runs of 3.8–4.2 s per frequency, centers separated by at least 10 s, with at least 7.5 s to both record edges. Extra, incomplete or ambiguous bouts make a record ineligible. Validate the 200 Hz monitor in every one-second piece and the matched 400 Hz monitor, using 0.001 as the lower limit. Reject a quiet control containing 200 Hz at or above that limit.
3. For a window of length T, subtract its mean, take a periodic Hann window and report twice the complex Fourier coefficient at the exact bin divided by the sum of the weights. The central 3 s exclude both transitions. Convert voltage from mV to peak µV. Preserve the sensor's recorded scale. For each 200 Hz bout align the 400 Hz voltage by subtracting twice the phase of its own 200 Hz sensor coefficient. Take the magnitude of the mean complex number across bouts within that ID. Do not pool phases across IDs.
4. Subtract the largest of the controls below. A positive margin means the phase-aligned amplitude cleared **all** controls. Record signed margins, phase consistency (magnitude of the mean unit phasor), split-window amplitudes and aligned projections. Compare the true phase with all combinations of additional quarter turns of the second and any third repeat, keeping the first fixed. Ties within 10⁻¹² count against first place. This is a phase consistency check, not an independent p-value.

| Control | Peak amplitude in µV |
| --- | --- |
| Nearby bins | 95th percentile at 400 ± 3, 5, 8, 12 and 15 Hz over all 200 Hz bouts |
| Quiet time | 95th percentile at 400 Hz in windows centered 6 s before and after each 200 Hz bout center |
| Other vibrations | 95th percentile at 400 Hz during the four carriers above 400 Hz |
| Linear transfer | Five times the largest 400 Hz sensor component during 200 Hz drive, times the largest voltage-to-monitor amplitude ratio during direct 400 Hz drive |
| Pickup | Same upper sensor estimate, times the largest voltage-to-monitor ratio at the 200 Hz fundamental |

For the final two controls, take the largest observed ratio over repeats independently of the largest distortion. The fivefold allowance tests sensitivity to a larger gain than measured. It is a heuristic. The internal sensor measures the actuator, with no independent high-frequency measurement of the actual tibia. Nonlinear pickup and recording-specific effects remain possible. The apparatus could generate harmonics outside these controls.

## Decision

All seven checks must hold in one scoring pass. Fewer than eight eligible IDs makes the test inconclusive. Otherwise failure of any check means the comparison failed. Report individual exclusions. Use the exact recording bootstrap by weighting each sorted resample by its multinomial multiplicity. The interval uses the first resampled median at or above each cumulative probability. The one-sided sign test treats independent ID-level wins under a 50% null, counting ties as losses. It assumes independence of recording IDs. These are analytical criteria with no known behavioral threshold.

| Check | Locked rule |
| --- | --- |
| Coverage | At least eight eligible IDs |
| Magnitude | Median margin ≥ 1 µV, about half the development median |
| Interval | Lower 2.5% quantile of the median above zero, with the upper 97.5% also reported |
| Signs | Exact one-sided binomial probability ≤ 0.05 |
| Phase | At least 70% have positive margin, phase consistency ≥ 0.9 across bouts and ≥ 0.7 across individual seconds, unique top phase rank and each projection onto the other repeat(s) positive |
| Timing | At least 60% have a positive margin and the coherent amplitude for each of the three individual seconds exceeds the same control floor |
| Sensitivity | Median margin remains positive when any one ID is omitted |

In development the five margins were +3.263, −0.338, +1.286, +2.029 and +3.042 µV. Four met the phase and timing checks. The exploratory median was +2.029 µV and its interval included zero. There is no training step. The locked comparison uses no fitted thresholds or coefficients from the ten later IDs.

## Execution

Commit the plan and code on a clean local research branch. Run `scripts/confirm_vibration.py lock` with one BLAS thread, then commit only the new lock. The scorer checks the revision, inputs and environment and writes an exclusive start receipt before converting test samples. It saves one record per ID with aligned complex values, contamination estimates and diagnostics, then a single decision and checksum inventory. Any failure after starting consumes the test. The public `scripts/toolkit.py leg-vibration` command verifies the sealed result. Its `--development` mode reads only the first five IDs.
