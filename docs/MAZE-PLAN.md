# Predicting a later exit from a Y maze

**21 December 2026 · design for question 9, before any confirmation outcome access.**

## Decision to test

Do counts of earlier visits to the two possible destinations, updated through ten decisions ago, improve forecasts of the next completed arm change beyond the first 80 choices, recent behavior, and the path so far? The aim is prediction on other recordings from the same study. An animal stays in one arena. A positive result could reflect the animal, its arena, the tracker or their interaction. It cannot identify memory, a specific cell type or the effects of a mutation.

The primary measure is the difference in binary log loss, in nats per eligible choice, **reference minus updated**. Compute means over choices within a record, then over records within a file, then equally over three files. Larger is better. All fits and normalization use only the short Canton-S development file. No coefficient, cutoff or calibration is learned on confirmation data. Past observable behavior is an input to both frozen forecasts.

## Recordings

[Lebovich et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC11398310/) collected centroid paths in Y mazes. The [archive](https://doi.org/10.5281/zenodo.13352340) contains separate MATLAB members. We used the public descriptions, paper and ZIP directory to choose files. Only size, integrity and license checks are allowed on the confirmation members before locking. The archive's file names and the SHA-256 hashes of extracted files go in the [manifest](../data/recordings/maze-downloads.json).

| File suffix after `Turndata_` | Role |
| --- | --- |
| `ShortYy.mat` | Fit and explore, Canton-S in the short maze |
| `ShortABM_WF_00500.mat` and `ShortABM_NoWF.mat` | Exploratory checks on simulated walkers, outside the primary analysis |
| `LongYy.mat` | Confirmation, longer maze in the same line |
| `ShortNompCYy.mat` | Confirmation, different line in short mazes |
| `ShortDumbYy.mat` | Confirmation, second different line in short mazes |

These three tests of transfer form one joint decision. All three must contribute at least 20 eligible, nonduplicate records. Each file must show a positive mean log loss gain. The equally weighted gain must be at least **0.001 nats** and its two-sided 95% percentile interval from 20,000 paired record resamples, stratified by file, must lie entirely above zero. All conditions are necessary. Other metrics, strata and controls cannot rescue a miss. If eligibility or integrity prevents a valid decision, record that explicitly. No replacement cohort or re-fit.
