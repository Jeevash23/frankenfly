# Exploration ledger

Started 21 December 2026 at revision `cecd22b`. One numbered entry per new scientific idea, including feasibility stops. Reproductions, software tests and changes to existing documentation are listed separately and do not count as new ideas. Each entry names the data already seen, the hard comparison, the status and any new confirmation data. A claim needs a written decision rule, a lock and one score on previously untouched recordings. Stop a line after two failed confirmations.

## Current update

**21 December · study design.** One new idea, one design stop, zero confirming runs. [Pugliese](PUGLIESE-DESIGN.md) has seven flies and 348 trials but only one eligible pathway. No movement scores were examined.

**21 December · tool controls.** Zero new scientific ideas and zero confirmations. The default 99-draw benchmark reproduced 22/22 historical primary scores. Zero of 22 met the joint criterion. Larger 499-draw replays check resolution with the same initial draws. See [forecast controls](FORECAST-CONTROLS.md).

**21 December · record corrected.** Zero new ideas, zero new confirming runs. Rechecking 22 historical comparisons supports a negative benchmark result. No wiring-specific advantage survived. A stronger motion-only comparison removed the Howard calcium lead. DNa02 added to motion on RMSE in 20/22 specified flies, a replication of a published relationship. See the [reassessment](FORECAST-AUDIT.md) and [timing checks](DATA-WARNINGS.md).

## Ideas

| Number | Question and data | Strongest comparison and novelty | Outcome and untouched confirmation |
| ---: | --- | --- | --- |
| 1 | Can pathway wiring predict which legs and joints respond first? Pugliese DNg100, metadata only. | Weight, degree, sign, target and own pathway planned. Authors report leg phase. Three simulation audits distinguish rhythms, recruitment and coordination. | Stopped before locking. All 348 trials use one line. DNb08 was off the ball. No confirmation. |

## Reproduction work

- **A1** · Recomputed the 22-cohort wiring ranks from saved draws, reran the kernel checks and the three early phase and muscle scorers. No cohort passed all shuffle families. The real and shuffled graphs can produce distinct filters. Changes in error are small and inconsistent.
- **A2** · Reran the quiet-window comparison on the Howard feature table. Green helped 0/5 flies when the model included recent yaw and planar movement.
- **A3** · Reran the cross-fly filter and timing checks. Collie history gives a spuriously good score without a guard. The guarded DNa02 comparisons favor the simple linear filter over the cord on RMSE.
- **A4** · Reran the Gattuso sign comparison. Moderate minus fast agreement was 4.77 and 3.61 percentage points. Near-rest heading is noisy.
- **A5** · Counted all three motion channels directly in the 25 original Chen CSVs. Exact zero mean yaw occupied 33.16–41.53% of windows. All three axes read zero in 32.08–40.46%. These percentages use equal fly weights.

- **B1** · Generated controls from the original recordings for all 28 graph-based command variants, with 47 group tables. The smallest joint rank probability in the fixed primary set was 0.09574 before adjustment. New filters including guarded DNa02 plus yaw improved RMSE over yaw alone in 20/22 of the specified flies, with mixed MAE results. Old cohorts only.
- **B2** · Repeated the default overground forecast through the agent API, checked its file against the direct run and verified the Notebook outcomes. In separate paired rate and spiking tests the four original circuit files produced the same 10,802 numerical output rows as `main`.

Previous experiments have already examined all original cohorts. All such data, even those originally held out, are exploratory from this point forward.
