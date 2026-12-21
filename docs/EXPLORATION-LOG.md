# Exploration ledger

Started 21 December 2026 at revision `cecd22b`. One numbered entry per new scientific idea, including feasibility stops. Reproductions, software tests and changes to existing documentation are listed separately and do not count as new ideas. Each entry names the data already seen, the hard comparison, the status and any new confirmation data. A claim needs a written decision rule, a lock and one score on previously untouched recordings. Stop a line after two failed confirmations.

## Current update

**21 December · arm history.** Nine questions so far. Early visits helped slightly in the short maze. A distinct effect of very recent visits did not hold up against the full history. The remaining question is whether updating counts over time adds to a strong fixed estimate. No new confirmations.

**21 December · behavior screens.** Six ideas so far, five dropped or stopped and one open. No new confirmation. Precise bristle spot location did not beat the simple leg baseline on RMSE. In the short maze, timing and repetition gave little beyond recent motion, while the specific arm’s history was promising. These are exploratory results. See the screening notes for the sampling units and limitations.

**21 December · expanded replay and first leads.** Four ideas logged. Two stops and two open feasibility checks. No new confirming tests. All 22 primary scores reproduced at 499 draws per family. None passed the joint wiring test. Of 31 individual replays and one comparison report added to the local app, all opened with their expected metadata.

**21 December · study design.** One new idea, one design stop, zero confirming runs. [Pugliese](PUGLIESE-DESIGN.md) has seven flies and 348 trials but only one eligible pathway. No movement scores were examined.

**21 December · tool controls.** Zero new scientific ideas and zero confirmations. The default 99-draw benchmark reproduced 22/22 historical primary scores. Zero of 22 met the joint criterion. Larger 499-draw replays check resolution with the same initial draws. See [forecast controls](FORECAST-CONTROLS.md).

**21 December · record corrected.** Zero new ideas, zero new confirming runs. Rechecking 22 historical comparisons supports a negative benchmark result. No wiring-specific advantage survived. A stronger motion-only comparison removed the Howard calcium lead. DNa02 added to motion on RMSE in 20/22 specified flies, a replication of a published relationship. See the [reassessment](FORECAST-AUDIT.md) and [timing checks](DATA-WARNINGS.md).

## Ideas

| Number | Question and data | Strongest comparison and novelty | Outcome and untouched confirmation |
| ---: | --- | --- | --- |
| 1 | Can pathway wiring predict which legs and joints respond first? Pugliese DNg100, metadata only. | Weight, degree, sign, target and own pathway planned. Authors report leg phase. Three simulation audits distinguish rhythms, recruitment and coordination. | Stopped before locking. All 348 trials use one line. DNb08 was off the ball. No confirmation. |
| 2 | Do swing and stance alter steering after leg stimulation? DeAngelis, bristle and Gr5a. | [Published supplement 3 to Fig. 3](https://doi.org/10.7554/eLife.54183) includes controls and phase bias. | Prior-work stop. The authors already compared these states. No new score. |
| 3 | Does location along a stimulated bristle-bearing leg carry information beyond leg identity and motion? | [Author analysis](https://github.com/ClarkLabCode/FlyLimbOptoCode), single-leg and history controls. Looked up Zenodo, GitHub and citing papers. | Stopped. 491 events in five sessions. Adding the spot to leg + foot + history reduced RMSE in 3/5, but remained worse than leg alone. See [screening notes](BEHAVIOR-SCREEN.md). |
| 4 | Does the interval between decisions predict the next turn direction in a Y maze? | [Lebovich et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC11398310/), prior choice, own motion, arm and trajectory geometry. Searched Zenodo and GitHub. | Stopped. In ShortYy, elapsed time helped modestly on average but added little to rich kinematics. The completed trip time is unavailable at forecast time. |
| 5 | Is bias-adjusted repetition useful beyond fly, arm and motion history? ShortYy. | [Published switching measure](https://doi.org/10.3389/fnbeh.2022.836626) and trajectory readout. | Stopped. The added switch term lowered held-out log loss in only 47/101 fly records. |
| 6 | Does the fly’s arm-specific history help beyond global bias, recent choices and motion? ShortYy. | Position, visit counts, path and arena controls. Checked GitHub, Zenodo, [TPI](https://pmc.ncbi.nlm.nih.gov/articles/PMC11398310/) and [handedness](https://pmc.ncbi.nlm.nih.gov/articles/PMC4450378/). | Stopped as a separate explanation. Exploratory loss fell 0.0094 nats per choice. The net turn count by starting arm is recoverable from visits, departures and handedness. The identity held for all 87 eligible warm-ups. |
| 7 | Does the first block of 80 arrival counts predict later exits after a 20-choice gap? ShortYy. | Richer geometry, grouped folds, early turns from the same arm, removing the most influential records. | Small exploratory gain of 0.00210 nats, down to 0.00061 after excluding the five best records. A direct early arm tally did slightly better. Retain both as comparators. |
| 8 | Is there a special effect of recent visits once long-run behavior is known? ShortYy. | Searched [spontaneous alternation](https://www.sciencedirect.com/science/article/abs/pii/S1074742717300886), free movement sequences, Zenodo and GitHub. Compared 5 to 80 recent arrivals, gaps, the entire history and a wall-following simulator. | Stopped. Once ongoing arm and visit counts were included, the last 40 arrivals helped in 43/87. Adding several windows together gained 0.00014 nats, less than one exploratory standard error. |
| 9 | Does a count of destinations updated through ten decisions ago add to early arm bias, geometry, past motion and recent choices? | Both early counts and an individual’s early bias at the current arm, simple published movement cues, temporal gap, between-record controls and simulations. | Open. Use only ShortYy and simulations for development. Candidate confirmation files are still unopened. |

## Reproduction work

- **A1** · Recomputed the 22-cohort wiring ranks from saved draws, reran the kernel checks and the three early phase and muscle scorers. No cohort passed all shuffle families. The real and shuffled graphs can produce distinct filters. Changes in error are small and inconsistent.
- **A2** · Reran the quiet-window comparison on the Howard feature table. Green helped 0/5 flies when the model included recent yaw and planar movement.
- **A3** · Reran the cross-fly filter and timing checks. Collie history gives a spuriously good score without a guard. The guarded DNa02 comparisons favor the simple linear filter over the cord on RMSE.
- **A4** · Reran the Gattuso sign comparison. Moderate minus fast agreement was 4.77 and 3.61 percentage points. Near-rest heading is noisy.
- **A5** · Counted all three motion channels directly in the 25 original Chen CSVs. Exact zero mean yaw occupied 33.16–41.53% of windows. All three axes read zero in 32.08–40.46%. These percentages use equal fly weights.

- **B1** · Generated controls from the original recordings for all 28 graph-based command variants, with 47 group tables. The smallest joint rank probability in the fixed primary set was 0.09574 before adjustment. New filters including guarded DNa02 plus yaw improved RMSE over yaw alone in 20/22 of the specified flies, with mixed MAE results. Old cohorts only.
- **B2** · Repeated the default overground forecast through the agent API, checked its file against the direct run and verified the Notebook outcomes. In separate paired rate and spiking tests the four original circuit files produced the same 10,802 numerical output rows as `main`.

- **B3** · The [499-draw comparison](FORECAST-BENCHMARK.md) reproduced all 22 primary scores. Seven beat own on both metrics. No joint rank reached 0.05 before adjustment. The synchronized 99-draw report was repeated to include the additional static row. Its primary draws matched exactly.

Previous experiments have already examined all original cohorts. All such data, even those originally held out, are exploratory from this point forward.
