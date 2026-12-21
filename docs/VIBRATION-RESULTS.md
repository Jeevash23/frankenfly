# A voltage response at twice the leg vibration frequency

**21 December 2026 · Question 25 · Failed · Test consumed.** On ten reserved 10Bα recordings, six had a 400 Hz voltage component during 200 Hz vibration larger than all five controls. The typical excess was small and uncertain. This test gives no general evidence of a repeatable doubling response across the sampled flies.

| Locked measure | Required | Result |
| --- | --- | --- |
| Coverage | ≥ 8 recordings | 10 of 10 |
| Median excess | ≥ 1 µV | +0.434 µV |
| Recording bootstrap | Lower limit > 0 | −0.331 to +1.711 µV |
| One-sided sign test | ≤ 0.05 | 6 of 10 positive, p = 0.377 |
| Consistent phase | ≥ 70% | 4 of 10 |
| Three separate seconds | ≥ 60% | 5 of 10 |
| Omit one recording | Smallest remaining median > 0 | +0.024 µV |

**Two of seven checks passed.** Development had a median excess of +2.029 µV on five earlier IDs. That group was used to choose the comparison. The ten later IDs give the only confirmation result. No threshold or model was fitted on them.

## Which controls mattered?

The measurement is the peak amplitude after aligning each bout to twice its recorded drive phase. The control column is the largest competing amplitude in that same recording. All values below are in µV except the ID. There were three 200 Hz bouts per ID.

| ID | Aligned 400 Hz | Control | Excess | Largest competing signal |
| --- | ---: | ---: | ---: | --- |
| 6 | 0.921 | 0.897 | +0.024 | Neighboring frequencies |
| 7 | 0.443 | 0.690 | −0.247 | Other vibrations |
| 8 | 0.101 | 0.730 | −0.629 | Other vibrations |
| 9 | 7.656 | 1.365 | +6.291 | Neighboring frequencies |
| 10 | 3.272 | 0.863 | +2.409 | Neighboring frequencies |
| 11 | 1.422 | 0.578 | +0.844 | Other vibrations |
| 12 | 0.455 | 0.789 | −0.334 | Other vibrations |
| 13 | 1.573 | 0.560 | +1.013 | Neighboring frequencies |
| 14 | 1.520 | 0.462 | +1.057 | Other vibrations |
| 15 | 0.541 | 0.872 | −0.331 | Neighboring frequencies |

IDs 9, 10, 11 and 14 passed the phase check. ID 6 looked consistent when averaged over entire bouts but had weak agreement among individual seconds. ID 13 cleared the amplitude controls with inconsistent phase. These are descriptions of the same test records. Selecting the strongest subset would invalidate the result.

The [study](https://elifesciences.org/articles/60299) measured the actuator with its internal sensor. The two estimates that apply measured voltage gains to the actuator harmonic were smaller than the strongest other controls in every test record. The sensor does not measure motion at the tibia directly. These estimates cannot rule out nonlinear coupling or electrical artifacts. This comparison says nothing about a walking forecast.

## Verification

[Plan](VIBRATION-PLAN.md) at `9c8563d`, [lock](VIBRATION-LOCK.json) alone at `9046863`, [completion hashes](VIBRATION-CHECKSUMS.json), [source inventory](../data/recordings/agrawal-vibration.json). An independent calculation from the saved complex measurements reproduced the margins, ranks, phase counts, sign probability, and exact bootstrap interval. It used the two central order statistics to count all 10 billion equally weighted resamples, and explicitly counted 1,024 sign patterns. It read no new voltage traces. This verifies the aggregation, with no independent remeasurement of the source recordings.

From the project root, run `backend/.venv/bin/python scripts/toolkit.py leg-vibration` to verify the existing local measurements. Add `--development` to analyze only the first five IDs. The [dataset](https://zenodo.org/records/4307018) and sealed measurements stay on this machine. The public command cannot start a confirming run.
