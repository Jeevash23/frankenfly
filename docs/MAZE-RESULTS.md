# Y-maze transfer stopped after one cohort

**21 December 2026 · Inconclusive.** The [plan](MAZE-PLAN.md) required all three files. The [locked source fit](MAZE-LOCK.json) was evaluated once at revision `dacc1f5`. The driver wrote its start receipt at 08:48:11 UTC, completed LongYy and stopped at 08:48:15. The [failure record](MAZE-STOP.json) identifies the four saved files. There is no joint decision, pooled gain, interval or confirmation of an effect.

## What went wrong

All three extracted files passed the recorded checksums. The frozen reader required exactly one MATLAB cell array named `Turncell` or `Turncell_L` with three dimensions, a four-column final axis and at most 25 million cells. The directory check on `ShortNompCYy` did not find exactly one such array. The error does not specify which condition failed. The reader stopped **before** decoding its trajectories. It never reached the trajectories of `ShortDumbYy`. No new reader, new cutoff, replacement cohort or second run was used. The single-use attempt is consumed.

In hindsight, comparing structural metadata against the expected layouts before locking would have caught this without using choices. For future studies, predeclare which schema checks may be made and which numbers, labels and outcomes must stay unseen.

## The one completed file

These descriptive results are from the saved record-level errors. [Lebovich et al.](https://doi.org/10.5281/zenodo.13352340) recorded centroid paths in individual arenas. Of 336 rows, 275 were short or incomplete and one more had too few usable choices. The remaining 60 records contributed 20,467 completed choices, with 1,721 unusable prefixes and 36 unresolved exits excluded. None of the eligible fingerprints recurred among the fitted records. The median of the record medians was 2.58 seconds from forecast to arrival. Each record had equal weight.

| Forecast | Mean log loss in nats per choice |
| --- | ---: |
| Equal probabilities | 0.693147 |
| Position only | 0.662772 |
| Reference with past movement, geometry and earlier choices | 0.620047 |
| Updated destination counts | 0.617429 |
| Same update with another record’s count | 0.633100 |
| Ongoing directional tally at the current arm | 0.617342 |

The update improved on the reference by **0.002618 nats** on average, with 42 of 60 records improving. The median gain was 0.002250. Removing the five largest gains left 0.001614. Brier error fell from 0.215236 to 0.214142 and accuracy rose from 65.72% to 66.03%. The simpler ongoing arm tally had slightly lower loss than the proposed update. It encodes related information, as the [development work](BEHAVIOR-SCREEN.md) shows. These numbers cannot establish a memory mechanism, distinguish an arena from its occupant, or support a claim across the three cohorts.

## Local verification

Run `backend/.venv/bin/python scripts/toolkit.py maze-study` in the local checkout or open `maze21-transfer` under **Experiments → Reports**. The separate archive reader checks the lock, fit, start, saved results and failure. It summarizes only the one complete file, never invokes a joint test and rejects conflicting receipts. The locked scorer is unchanged.
