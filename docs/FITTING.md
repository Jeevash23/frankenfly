# Fitting a brain

A brain's wiring is measured, but some of the model's settings are not. The gains are engineered, and many cell types have a transmitter nobody has identified, so their sign is unknown. Fitting chooses those free settings so that the model meets targets you give. Then it says how well it did, how well that holds on targets it did not see, which settings the targets pin down, and whether the measured wiring fits better than shuffled wiring fitted the same way.

A fit that looks good and means nothing is worse than no fit. So the report leads with its warnings, gives no number for a setting the targets cannot see, and says in plain words when the targets do not show that the wiring matters.

The code is `backend/src/digitalfly/fit.py` (NumPy and SciPy only). The app's page is **Fit a brain**, under Experiments. The command line is `scripts/toolkit.py fit`, and the API and the MCP server have the same fit.

## What is fitted, and what never is

| Free setting | What it is | Searched over | Default bounds |
| --- | --- | --- | --- |
| `global_gain` | How strongly every connection carries activity | a log scale | a tenth to ten times the brain's value, within 0 to 1 |
| `input_gain` | How strongly the drive reaches the driven neurons | a log scale | a tenth to ten times the brain's value, within 0 to 10 |
| `sign` of a cell type | The sign of a cell type whose every neuron has no sign under the brain's rule | −1 to +1, saved as the sign it rounds to | −1 to +1, fixed |
| `multiplier` of a cell type | The output scaling Open loop's **scale** applies, held in every run | 0 to 2 | 0 to 2 |

Nothing measured is ever fitted. Which neurons connect, how many synapses each connection has and every relative weight stay exactly as the data gives them. A cell type with any neuron whose sign is known (from its transmitter, or from the source) cannot have its sign fitted, and the refusal says how many of its neurons are signed. A gain's bounds must stay above 0, and every bound must stay within what the model allows.

Fits run rate dynamics on the CPU. Spiking runs are random and slow, so a fit on them would chase noise, and they are refused.

## Targets

A target is one open-loop run and what it should show.

- **The condition.** What is driven (cell types at a value from 0 to 1, as in Open loop) and what is manipulated (silenced, scaled or activated).
- **The observation.** The mean activity of a measured part over the end of the run. A part is a cell type (or region), one side of it, several cell types pooled under a name, or a set saved on the Parts page.
- **The relation.** The activity should equal a value, or be above or below another part in the same run, or above or below the same part in the run without the manipulations, by at least a margin.
- **The source.** A citation (with its DOI) or a note, kept with the fit and with any fitted brain saved from it.
- **Held out.** A target marked held out is not fitted. It is used to check the fit.

A target given twice (the same condition, observation and wanted value, after drive and changes are put in order and one cell type is read the same as that type pooled) is refused, by the request model, so the page, the command line, the API and agents all refuse it. A copy would add weight without adding information and hide how few targets there are. Two targets that ask about the same thing with different values are kept, since they contradict each other and the report says so.

From the command line the targets are a JSON file, a list or an object with `targets`. Parts may be written as `TYPE`, `TYPE@left` or `set:NAME`, and drive items as `TYPE=VALUE`. [examples/fit/larva-illustrative.json](../examples/fit/larva-illustrative.json) is the worked example's file.

```json
{"targets": [
  {"label": "Kenyon cells drive MBON-e1", "drive": ["sensory / olfactory=0.5"],
   "manipulations": [{"name": "KC", "mode": "silence"}], "measure": "MBON / MBON-e1",
   "relation": "below", "compare": "unmanipulated", "margin": 0.02,
   "source": "A citation with its DOI, or a note"}
]}
```

## The loss and the optimiser

Each target gives one residual in activity units, where *a* is the measured part's activity and *b* the compared activity.

- equals: *a* − value
- above: max(0, margin − (*a* − *b*))
- below: max(0, margin + (*a* − *b*))

The loss is the mean of the squared residuals over the fitted targets. Every error the report gives is its square root, the RMS error, in activity units. A relation that holds gives 0, however far it holds.

Each setting is searched on [0, 1] and mapped onto its bounds, gains on a log scale. The first start is the brain's own settings and the others are uniform draws from NumPy's `default_rng([fit seed, start])`. Each start runs SciPy's bounded `least_squares` (trust region reflective, two-point differences) for at most a fixed number of loss evaluations (by default 25 × (settings + 1), at most 400). The best start wins, and ties go to the earlier one. Signs are then rounded to +1 or −1, and the other settings are polished with the signs fixed. Last comes the seen check. A setting that moves no fitted target's activity across its whole range goes back to its default.

Every model run is a run of Open loop's model (`ConnectomeCircuit.configure`, then the same steps `toolkit.open_loop` takes), so a fitted gain or sign means exactly what it means everywhere else. The weight matrix with fitted signs is assembled in the same order of arithmetic as the model's, so signs of exactly ±1 give the same bits as the saved copy. Every fit checks this by running each target on the copy the editor would write, and the report says whether the activities agree exactly.

Every fit is fixed by its request and seeds. Runs and starts depend only on their own seeds, the rate model uses only serial sparse products, and the same request gives the same report with any number of worker processes or BLAS threads (a test runs it with one worker and one thread and with two workers and three threads).

**Time.** When a fit is planned, two evaluations of its targets are run on the brain and timed, and the faster gives the time of one model run. An evaluation rebuilds the model's weights before its runs, which on a large brain costs more than the runs themselves, so a measured run is honest where a formula was not (on a synthetic brain of 49,000 neurons and 2.5 million connections the old formula was about sixty times too low). The plan multiplies that by the runs it could take, the profile included, and divides by the workers. A running fit that passes its time limit (about half an hour) stops and ends as an error that says what to lower. It never ends as a cut-short result presented as a fit.

**Temporary files.** The shuffled draws and the saved-copy check are written in one folder, `digitalfly-fit-run-…` in the temporary folder, which is removed when the fit ends, fails or is cancelled (the fit unwinds on SIGTERM, which is how the app cancels a job). A folder left by a fit that was killed outright is swept away by the next fit once it is an hour old and its process has gone.

**Limits.** One fit takes at most 12 free settings (8 signs and 8 multipliers), 24 targets, 16 starts and 1,000 evaluations per start. Leave-one-out takes at most 8 targets. The wiring test takes at most 4 families, 50 draws of each and 100 in all. Brains above 50,000 neurons are refused, so the whole fly brain cannot be fitted. Before anything runs, a request is planned in full, and one that could take more than 300,000 model runs or about half an hour, at the time a run was measured to take, is refused with what to lower.

## The report

The report puts its warnings first, then four parts. Read them in this order.

**1. The error on the fitted targets and on held-out targets.** The RMS error on the targets the fit saw, with the brain's own settings and with the fitted ones. Then the same on targets it did not see. These are the targets you marked as held out, or with leave-one-out (the default for 2 to 8 targets when none is marked) each target's error when it was fitted without itself. The first number says how far the fit got. The second says whether that carries over. A fit that lowers the first and not the second has learned the targets, not anything that holds beyond them, and the report says so.

**2. How well each setting is pinned down.** Three things are reported for each setting.

- Where the starts that reached the best fit ended, from the lowest to the highest value. With one start nothing is said about agreement, and the report warns that it was not checked.
- Its profile. The setting is held at seven evenly spaced values across its bounds, and at each one the other free settings are refitted by a short bounded search from the fit. The fitted targets' error at each value says which values fit about as well as the fit (within 2% of its error), and which other settings had to move to make them fit.
- A verdict.
  - **Pinned** means no other value tried fits about as well, even with the others refitted, and the starts do not disagree.
  - **Not pinned** means another value fits as well, or the starts disagree. When other settings had to move to let it fit, the settings trade off, and the report names them in one sentence ("the global gain and the output multiplier of IN trade off. The targets pin only their combination"). Then none of them is called pinned.
  - **Not settled** means the fit did not find its best. Either its best start (or the polish) stopped at its evaluation budget, or a value in the profile fits better than the fit itself. The report says so in words and gives that verdict to every setting.
  - **Not seen** means moving the setting across its bounds changes no fitted target's activity. A setting that is not seen gets no fitted number at all, not even the spread of the starts, and keeps its default.

Holding one setting with the others fixed, as the first version did, calls two settings that trade off both pinned. Refitting the others costs runs, so the plan counts them (about ten evaluations per other setting at each of the seven values).

A sign is reported as the number the search found (from −1 to +1) and the sign it rounds to. One found near zero barely prefers either sign, and the report warns of it.

**3. The wiring test.** Liu (2026) shows that whether measured wiring beats its shuffled versions can depend on how each shuffle's free settings are tuned ([NULLS](NULLS.md#fixed-and-re-tuned-scoring)). The full answer is to fit every shuffle by the same procedure. The wiring test does that. It draws shuffled copies of the brain from the families you choose ([NULLS](NULLS.md) says what each keeps), and fits the same targets on each with the same starts, seeds, budget and held-out split. It then compares the measured brain's held-out error with the shuffles' held-out errors, or the fitted errors when there is no held-out check, which is a weaker test and is said to be.

The result is a one-sided empirical p with the +1 correction, (1 + shuffles that fit at least as well) ÷ (shuffles + 1). When p is above 0.05, the report says in plain words that these targets do not show that the wiring matters. With fewer than 19 shuffles p cannot reach 0.05. Then a measured brain that beats every shuffle is said to be ahead of all of them, and the test is said to be unable to show it. Draws that cannot be fitted are counted and left out. A family that cannot apply to the brain is refused before anything runs.

**4. Warnings.** Each is said in words at the top of the report and of the page. The report warns when the fit stopped at its budget before it settled, when values it tried fit better than the fit, when settings trade off, when there are fewer distinct fitted observations than free settings, when the fit ran from one start, when held-out error is no better than the defaults', when a fitted sign sits near zero or a saved sign is not pinned, when a gain or multiplier sits on its bound, when starts that fit equally well disagree, when only one start reached the best fit, when targets are not met or contradict each other, when the fit barely improves on the brain's own settings, when no held-out check was made and when the wiring test does not show that the wiring matters.

Every report keeps its labels. Fitted settings are engineered and chosen by a fit, not measured, not learned biology and not validated. Targets are what you gave, with their sources. Results describe this simulation, not the animal.

## A fitted brain

A fit can be saved as a fitted brain, a copy every experiment can run.

- It is written by the editor ([EDITS](EDITS.md)) as `edit-fit-NAME`, so everything the editor promises holds. The parent never changes, the name is held by a lock, an earlier fitted brain of that name is replaced only when asked and never while in use, and it can be deleted like any edit.
- Each fitted sign is set by the editor's `sign` operation. The neurons' transmitter becomes, for example, `unknown (set inhibitory by a fit)`, and the copy's sign rule gives it the sign. A sign the targets do not see is left as it was.
- Its title begins `FITTED, not measured`, its kind says a fit chose its free settings and that its connections are the parent's, and its wiring and sign labels begin `fitted:`.
- Its provenance holds the fit's record (`provenance.fit`), with every target and its source, the settings with their verdicts, the optimiser, the held-out split, the errors, the wiring test's verdict, the warnings and the report it came from.

**Its three run states.** A fitted brain's signs are in its file, so every run has them. Its gains and output multipliers have to be applied. Every run on a fitted brain says which state it ran in, as a field (`fitted_state`) and in words, and its `fitted` label claims only what was applied.

| State | What the run had | How it happens |
| --- | --- | --- |
| As fitted | Its fitted signs, gains and output multipliers | `fitted` in Open loop and the scan, or the suggested parameters of a fitted brain without multipliers |
| Fitted gains without the fitted multipliers | Its signs and gains | Only from Python, by calling `toolkit.open_loop` with the fitted parameters and no `standing`. Every request and command refuses it |
| Fitted signs only | Its signs, with the gains the run set | Any run that neither asks for it as fitted nor takes its suggested parameters |

From Python a run can also have its signs and multipliers with gains of its own, and it says so in the same way.

Starting a fitted brain that has output multipliers from its suggested parameters would run it half fitted, so Open loop, the scan, Shuffled wiring and a new fit on top of it refuse that with a sentence that says what to do. Shuffled wiring and a new fit cannot apply multipliers, so on such a brain they run with its fitted signs only and say so. The pages do not offer the half state.

**An edit or a shuffle of a fitted brain is not a fitted brain.** Its wiring is no longer the wiring the fit was made on, so the fit's numbers do not describe it.
- The copy drops the fit record. It is not listed as a fit, and running it as fitted is refused with a sentence.
- Its record says its parent was fitted, with the parent's name, SHA-256 and report (`edit.fitted_parent`, or `null_draw.fitted_parent` for a draw), and its chain marks that step `fitted`.
- The fitted gains and multipliers are not carried over. Its suggested parameters go back to what the brain suggested before it was fitted (none when the fit's record does not keep them), and the record says so in words.
- None of the parent's errors or wiring test is shown as its own.
- The signs the fit set stay, since they are in the file, and its sign label says they were set by a fit on the wiring of a fitted brain before it.

**Names.** Names that start with `edit-fit-` are kept for fitted brains. The editor refuses them, a fit replaces only an earlier fitted brain, and an edit of a fitted brain gets a default name that starts with `of-`.

**How the gains travel with it.** The fitted gains become the copy's suggested parameters, labelled fitted, so every page and command that starts from a brain's suggested parameters starts from them. Output multipliers are not parameters, so the copy carries them as standing output scaling in its fit record, and "the brain as fitted" applies them in every run, the run without the manipulations included. Open loop and the scan take them with `fitted` (`--fitted` from the command line, `"fitted": true` in a request, **Run it as fitted** on the page, ticked when you arrive from the fit). Nothing else changes. No existing circuit has a fit record, an open-loop run without `fitted` or standing multipliers takes exactly the path it took before, and no default changed.

## From the command line

```sh
backend/.venv/bin/python scripts/toolkit.py fit --set circuit=larva-winding2023-signed --set synapse_threshold=1 \
  --set global_gain=0.002 --free global_gain=0.0005:0.05 --free "sign:MBON / MBON-d3" \
  --targets examples/fit/larva-illustrative.json --holdout leave-one-out --wiring degree --draws 19 --workers 2
backend/.venv/bin/python scripts/toolkit.py fit ... --save my-fit           # also save it as edit-fit-my-fit
backend/.venv/bin/python scripts/toolkit.py fit --from-report app:20261216T001500-abc123-fit --save my-fit
backend/.venv/bin/python scripts/toolkit.py open-loop --set circuit=edit-fit-my-fit --fitted --drive "sensory / olfactory=0.5"
```

`--free` takes `global_gain`, `input_gain`, `sign:TYPE` or `multiplier:TYPE`, each with `=LOW:HIGH` bounds if wanted. `--request JSON` takes the whole request as the API does. The report is printed and saved under `runs/toolkit/` as Markdown, JSON and a CSV of the targets.

## Through the API and agents

| Request | What it does |
| --- | --- |
| `POST /api/experiments/fit` | Plans the fit in full, refuses what cannot run (422) and queues the rest as a job of kind `fit`, with progress and cancel. Its report id comes back at once |
| `GET /api/reports/{id}` | The report, as for every experiment |
| `POST /api/fits` | Saves a fit report as a fitted brain (`{report, name, replace}`). Answers 201 |
| `GET /api/fits` | The fitted brains on this computer, each with its fit |
| `DELETE /api/edits/{name}` | Deletes a fitted brain, as any edit |

Fits run one at a time, and a second waits in the queue. The MCP server has `start_fit` (targets inline, never as file paths), `save_fit` and `list_fits`, and `get_report` reads the report. The fit command is not among the toolkit commands `run_toolkit` runs, since its targets come from a file.

## A worked example

The example fits the signed larva (`larva-winding2023-signed`), whose sign rule leaves most cell types without a sign. It is also the page's starting example for the larva, with a smaller set of free signs.

**Its targets are illustrative.** Each is shaped like a result a paper could report, but none was checked against a paper, and each says so in its source. They are in [examples/fit/larva-illustrative.json](../examples/fit/larva-illustrative.json). All four drive the olfactory sensory neurons at 0.5.

1. The Kenyon cells' activity should be 0.01.
2. Silencing the Kenyon cells should lower MBON-e1 by at least 0.02.
3. MBON-m1 should be above MBON-a1 by at least 0.01.
4. MBON-c1 should be below the Kenyon cells.

**Free settings.** The global gain (from 0.0005 to 0.05, starting at 0.002), and the signs of two multiglomerular projection-neuron types and of MBON-d3, none of which has a known transmitter in the circuit's table. The synapse threshold is 1 and unsigned synapses are left out, as the circuit's rule says.

```sh
backend/.venv/bin/python scripts/toolkit.py fit --set circuit=larva-winding2023-signed --set synapse_threshold=1 \
  --set global_gain=0.002 --free global_gain=0.0005:0.05 \
  --free "sign:PN / mPN / olfactory 2nd_order PN / gustatory-external 2nd_order PN" \
  --free "sign:PN / mPN / mPN iACT bilateral LOWER / Multiglomerular PN 2 / olfactory 2nd_order PN" \
  --free "sign:MBON / MBON-d3" --targets examples/fit/larva-illustrative.json --ms 300 --average-ms 100 \
  --holdout leave-one-out --wiring degree --draws 19 --workers 2 --out runs/toolkit/fit-larva-worked-example
```

It made 47,154 model runs in 232 s on two workers, at commit 4946d7be (`runs/toolkit/fit-larva-worked-example.json`). The numbers below are from that file.

- **The fit.** The error on the four targets went from 0.0105 with the brain's own settings to 0.0088. No target was met exactly. The global gain is pinned at 0.00242 and the first projection-neuron type's sign at +1, each with the other settings refitted at every value tried. The second type's sign is saved as −1 but is not pinned, since −1 to −0.67 fit about as well. MBON-d3's sign is not pinned at all, since every value from −1 to +1 fits as well. The report warns that saving either of those two signs is a guess. The editor's copy gave the fitted activities exactly.
- **The held-out check.** Leave-one-out gave an error of 0.496, against 0.0105 with the defaults, so the fit does not carry over. Almost all of it is the first target. Fitted without it, nothing holds the gain down, the Kenyon cells run to near 1 and that target misses by 0.99. The other three miss by 0.016, 0.014 and 0.047 when left out.
- **The wiring test.** All 19 degree-preserving shuffles, fitted the same way, fit the held-out targets at least as well as the measured wiring (their errors run from 0.0105 to 0.307), p = 1. The report says in its first line that these targets do not show that the wiring matters.

In plain words, four illustrative targets are too few to say anything about this brain. They pin two settings only because one of them fixes the overall level, and what the fit learns does not hold on the target it leaves out. Real targets with real sources, more of them than free settings and a held-out set chosen before the fit, are what would make a fit like this worth reading.

## What a fit cannot tell you

A fit can tell you that, in this model, some values of the free settings make the brain meet your targets, and how much those values are pinned down by the targets. With a held-out check it says whether that carries over to targets it did not see, and with the wiring test it says whether the measured wiring fits better than shuffled wiring given the same freedom.

It cannot tell you that a fitted sign is the neuron's real sign, or that a fitted gain is a property of the animal. A fitted setting is a number that makes this model meet these targets. Other models, other targets or other free settings could make other numbers fit as well. A sign fitted from activity also takes on whatever the model gets wrong elsewhere, such as missing neuromodulation or a threshold that leaves out weak connections. A target met is not a result reproduced, because the targets were what the fit was asked to meet. A fit to few targets, with many free settings, can meet them without the measured wiring mattering at all, which is what the wiring test is for. Results describe this simulation, not the animal.
