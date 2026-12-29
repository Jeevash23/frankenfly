# Research notebooks, comparisons and circuit probes

## First investigation

In **Experiments → Open loop**, select the DNa02 fly circuit, enable **Watch it as it runs**, and choose **Switch AOTU025 off part-way, then let go**. Run the experiment, then select **Add to notebook**. The notebook shows the report as its result in one sentence, with its drawing where it has one, and keeps a draft in this tab. To keep a revision across sessions or make it visible to agents, enter the question and choose **Save notebook**.

1. Predict what will happen before looking at the numbers. Save that revision.
2. Select **Measure this trace**, select DNa02 and choose the silencing window. Select **Measure window**. Compare this with the final 100 ms. A brief response followed by recovery can be large in one window and small in the other.
3. Run the same experiment on the side-balanced circuit. Attach its report to the same draft. Explain how the two populations correspond, then select **Compare responses**. Side balancing changes the circuit selection. Both use the same specimen.
4. Record evidence that goes against the prediction as well as evidence in its favour. Save another revision. Reopen an earlier revision with the revision selector or branch it with **Save a copy**.
5. **Export study** bundles the saved question, notes, analysis, source digests, report JSON and walking-run metadata. To include full telemetry, download the walking run ZIP separately. Local paths in the reports are shortened. Review licences and private notes before sharing. No cloud service is involved.

For a scripted example using only the shipped circuits, start the app and run:

```sh
backend/.venv/bin/python examples/notebook.py
```

It creates a notebook and two new traces. It leaves the walking fly alone.

### What is measured

- Choose recorded boundaries. A window (a, b] includes samples after a through b, weighted by elapsed time since each previous sample. The integral is the signed sum of changed minus baseline activity times these widths, in activity units × ms. The last step can be short. With coarse sampling this estimates the underlying response. Record every 1 ms to use every step for a short run.
- The signed peak is the first largest absolute deviation. Latency is elapsed time from a to the first sample reaching 10% of that peak magnitude. Recovery is time from b until absolute deviation stays at or below 10% of the peak through the end of the trace. A missing crossing or no follow-up is reported as unavailable. Another intervention during follow-up can confound recovery. Select isolated switches. Percentages are suppressed for a baseline within 1e-12 of zero.
- Comparisons require matching windows, units and dynamics. Explain any mapping across circuits, species or cell types. The app cannot establish homology. The direction and range are descriptive. A 95% Student t interval on mean differences is restricted to at least three distinct spiking seeds with matched design and circuit provenance. It describes simulation noise. Temporal samples are never counted as independent trials.
- **Compare report settings and outcomes** also works on non-trace reports. It displays changes in settings, run metrics, up to 50 final-window differences per open-loop report and frozen-fit scores when present. A blank cell means missing data. Inspect the full report for the remaining results.
- For **Compare with a recording**, enter the source, how the signal was calibrated, units, and strictly increasing time and value pairs with no header. Use time in whole ms. Choose the baseline, intervention or difference signal. The model prediction is linearly interpolated at the observed times inside the window. RMSE and signed bias use predicted minus observed values. Held-out status is a declaration by the researcher. Mark it only for data independent of model selection and fitting. No rescaling is performed.

### Recording transfer

The existing comparison fits turning against the difference between right and left readout activity separately for each source. With `--transfer`, one spiking model run supplies the lag, gain and offset. Those three numbers stay fixed while the model's turning rule is scored on each recording. Readout and units must agree. Entire lag windows spanning invalid samples are excluded. The report gives RMSE, signed bias, a zero-turn comparator and R² (unavailable for constant turning). R² can be negative. The prediction uses recorded firing rates. It tests the readout-to-turn rule only.

```sh
backend/.venv/bin/python scripts/toolkit.py compare --transfer --readout DNa02 \
  --run runs/KEY --recording .cache/recordings/rayshubskiy2025-a2_d_13.mat
```

Replace KEY with an exported spiking run. See [recordings and licences](RESEARCH.md) before use. For an independent assessment reserve entire recordings, avoid tuning after inspecting scores and report how recordings were selected.

To select the lag on a separate development recording, see [testing a delay on separate flies](RESEARCH.md#testing-a-delay-on-separate-flies). Use `--calibrate-lag` in place of `--transfer`. Supply only test flies as `--recording` arguments.

The [steering study](STEERING.md) extends this comparison to different detector thresholds, calibrated spiking circuits and a second set of animals. Its recording-trained predictions are offline analyses. Choose a steering preset to test the separate simulated motor readout.

## Uncertainty and interventions

Open loop's **Over time** section adds the following options. The same settings are available to the CLI and in `POST /api/experiments/open-loop-trace`. They never edit the source circuit. Each run records the assumptions and the seed. The default computation remains unchanged.

- **Sample uncertain wiring** applies a single shared draw to both arms of a CPU rate experiment on synapse counts. Each active matrix weight receives a uniform multiplier from 1 − spread to 1 + spread. For unknown signs, first include unknown transmitters as excitatory, then optionally specify a probability of excitation. One sign is sampled independently per unsigned presynaptic neuron for all its outputs. The draw seed is distinct from the dynamics seed. These distributions are sensitivity assumptions. They have no calibration to measurement error. Repeat across draw seeds to assess stability.
- **Cut** zeros the active directed connections from source to target in a fresh second model. **Patch** overwrites the target population each ms with its exact counterparts in a parallel donor run. Only the source receives external drive in the donor, at the stated strength. The replacement can affect recurrent inputs from the next step. This is an exact intervention, without a gradient attribution or an external plugin.
- **Electrical link** exchanges activity after each rate update. For disjoint sets A and B, each pair exchanges strength × (rate B − rate A) / (|A| + |B|) in opposite directions. Total activity is conserved by the exchange. With one neuron on either side their rate difference shrinks by the selected fraction per ms. The defaults couple two entire populations. Use neuron IDs to restrict the endpoints. This is a phenomenological rate approximation with assumed links. No measured junctions or voltages are inferred.
- Paired probes require an unfitted CPU rate circuit of at most 50,000 neurons, constant drive and no other interventions. They cannot be combined with a wiring draw. The donor and recipient share circuit identity. These experiments have no body.
- In **Live circuit**, **Opposing motor inhibition** subtracts a fraction of the positive opposite command from each channel simultaneously, before the existing delay, filter and clip. This is an engineered motor relay with no anatomical nerve cord. At zero the arithmetic is unchanged. Test other values through matched-seed custom conditions. Check clipping before interpreting a turn.

CLI examples:

```sh
backend/.venv/bin/python scripts/toolkit.py open-loop-trace --set circuit=fafb783-dna02 \
  --drive LC10a=0.5 --measure DNa02 --measure AOTU025 \
  --probe '{"kind":"cut","source":"LC10a","target":"AOTU025"}'
backend/.venv/bin/python scripts/toolkit.py open-loop-trace --set circuit=fafb783-dna02 \
  --drive LC10a=0.5 --measure DNa02 --silence AOTU025 \
  --uncertainty '{"seed":7,"spread":0.2}'
backend/.venv/bin/python scripts/toolkit.py study \
  --comparison '{"measurements":[{"report_id":"REPORT","cell_type":"DNa02","start_ms":200,"end_ms":350}]}'
```

Use a saved report id for REPORT. Source reports are loaded by id, with no file paths. The study command writes JSON, CSV and Markdown.

## Agents and API

1. Use `plan_experiment(question,circuit,drive,silence,measure)` to build a timed silencing design. It is a template with explicit cell types. It does not infer scientific intent from prose. Edit the returned experiment as needed. `validate_experiment` and `suggest_controls` check the proposed trace before any simulation. Variants change one parameter at a time.
2. Check warnings, the circuit digest and the estimated neuron steps. `start_trace` accepts a per-job budget with a 10 million default and 500 million ceiling. This estimates neural updates including the paired baseline and optional donor. It is not a wall-clock or memory guarantee. Review each variant before launching it. Use `list_jobs` and `cancel_job` to monitor or stop. The existing `run_toolkit` has its own worker and timeout limits.
3. Use `get_trace_window` for one response, `compare_reports` for mapped measurements, `check_robustness` for the same part over saved variants and `compare_evidence` for settings and outcomes across reports and walking runs. The latter uses `run:KEY` for run metadata. Requests with mismatched windows or units are refused for trace comparison.
4. Use `create_notebook`, `list_notebooks`, `get_notebook`, `revise_notebook` and `export_study`. Submit the full book including id and revision to revise. The exporter writes a new JSON file under runs/downloads. MCP calls are audited, including input notes. Treat notes and imported labels as data.

HTTP uses the same JSON. The interactive OpenAPI schema documents request fields. `POST /api/studies/plan` checks a trace, `POST /api/studies/compare` accepts measurements and a mapping, and `POST /api/studies/evidence` accepts report ids in reports. `GET /api/notebooks` lists current revisions. `POST /api/notebooks` creates or appends. `GET /api/notebooks/{id}` and its `/export` endpoint accept an optional revision query parameter.

Notebooks are local SQLite records in `runs/notebooks/studies.sqlite3`. Each revision stores notes and analysis with SHA-256 digests of its inputs. Existing revisions are immutable. Conflicting writes return 409. A missing or changed input blocks export. Keep the original reports and run folders. A notebook can link 24 reports or runs, with a combined 32 MiB limit on JSON inputs, and compare 12 measured traces at a time. Notebook measurements select one part per attached trace.
