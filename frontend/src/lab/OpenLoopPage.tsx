import {useEffect, useMemo, useState, type FormEvent} from 'react';
import {ArrowRight, Plus, X} from 'lucide-react';
import type {Job} from '../types';
import {routeHash} from '../route';
import {isOpenLoop, roman, type ScanResult} from './lab';
import {
  EMPTY,
  formProblem,
  openLoopRequest,
  scanRequest,
  startFor,
  type Mode,
  type OpenLoopForm,
  type Side,
} from './openloop';
import {OpenLoopFigure, ScanFigure} from './figures';
import {
  CellTypeField,
  Downloads,
  JobProgress,
  Labels,
  SectionHead,
  circuitTitle,
  useCircuits,
} from './parts';
import {BrainNotes, SIDE_WORDS, TypeList} from './formparts';
import {useExperiment} from './useExperiment';
import {SetChooser} from '../parts/SetChooser';
import {fromParts, type FocusParts} from './openloop';
import {
  ACTION_WORDS,
  VALUED,
  aboutTime,
  blankSwitch,
  isTrace,
  startWatching,
  timetableLanes,
  tracePlan,
  traceRequest,
  traceSeconds,
  type SwitchRow,
  type TraceAction,
} from './trace';
import {TraceView} from './TraceView';
import './lab.css';
import './trace.css';

const SIDES: Side[] = ['both', 'left', 'right'];
const ACTIONS: TraceAction[] = ['silence', 'scale', 'activate', 'release', 'drive', 'stop-drive'];

export function OpenLoopPage({
  jobs,
  jobsLoaded,
  refreshJobs,
  cancelJob,
  focusCircuit,
  focusFitted = false,
  focusParts = {},
}: {
  jobs: Job[];
  jobsLoaded: boolean;
  refreshJobs: () => void;
  cancelJob: (id: string) => void;
  focusCircuit: string | null;
  // Run the asked brain as fitted (a link from Fit a brain).
  focusFitted?: boolean;
  // Parts to drive, silence or measure, from a link on the Parts page.
  focusParts?: FocusParts;
}) {
  const {circuits, error: circuitsError} = useCircuits();
  const [form, setForm] = useState<OpenLoopForm>(EMPTY);
  const [touched, setTouched] = useState(false);
  // The form was filled in from a link (the Parts page), and says so until it is changed.
  const [filled, setFilled] = useState(false);
  const one = useExperiment('open-loop', jobs, jobsLoaded, refreshJobs);
  const scan = useExperiment('open-loop-scan', jobs, jobsLoaded, refreshJobs);
  const watched = useExperiment('open-loop-trace', jobs, jobsLoaded, refreshJobs);
  const watching = form.kind === 'one' && form.watch;
  const run = form.kind === 'one' ? (form.watch ? watched : one) : scan;
  const circuit = circuits?.find((c) => c.name === form.circuit);
  const set = (change: Partial<OpenLoopForm>) => setForm((f) => ({...f, ...change}));

  // The first brain: the one asked for, else the larva when present, else the fly's DNa02 circuit.
  useEffect(() => {
    if (!circuits?.length || form.circuit) return;
    const pick =
      circuits.find((c) => c.name === focusCircuit) ??
      circuits.find((c) => c.name === 'fafb783-dna02') ??
      circuits[0];
    const start = {...startFor(pick)};
    const asked = pick.name === focusCircuit ? fromParts(start, focusParts) : null;
    const fitted = pick.name === focusCircuit && focusFitted && !!pick.fitted;
    setForm((f) => ({...f, circuit: pick.name, ...start, ...(asked ?? {}), fitted}));
    if (asked) setFilled(true);
  }, [circuits, focusCircuit, form.circuit]);

  const chooseCircuit = (name: string) => {
    const next = circuits?.find((c) => c.name === name);
    setForm((f) => ({...f, circuit: name, ...startFor(next)}));
    setTouched(false);
    setFilled(false);
  };
  // A set (or the highlight) adds a row for each of its parts, as far as the form has room.
  const room = (taken: number) => Math.max(0, 32 - taken);
  const addRows = (parts: string[], name: string, kind: 'drive' | 'changes') => {
    const have = new Set(
      kind === 'drive' ? form.drive.map((d) => d.cell_type) : form.changes.map((c) => c.name),
    );
    const fresh = parts.filter((p) => !have.has(p));
    const fit = fresh.slice(0, room(kind === 'drive' ? form.drive.length : form.changes.length));
    if (kind === 'drive')
      set({
        drive: [
          ...form.drive.filter((d) => d.cell_type.trim()),
          ...fit.map((cell_type) => ({cell_type, side: 'both' as Side, value: 0.5})),
        ],
      });
    else
      set({
        changes: [
          ...form.changes.filter((c) => c.name.trim()),
          ...fit.map((name) => ({name, side: 'both' as Side, mode: 'silence' as Mode, value: 0})),
        ],
      });
    const verb = kind === 'drive' ? 'Driving' : 'Silencing';
    if (fit.length < fresh.length)
      return `${verb} the first ${fit.length} of ${fresh.length} new parts of ${name}. A form holds 32 rows.`;
    return `${verb} ${fit.length} ${fit.length === 1 ? 'part' : 'parts'} of ${name}${fresh.length < parts.length ? `, ${parts.length - fresh.length} already listed` : ''}.`;
  };
  const problem = formProblem(form, circuit?.cell_types);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (problem) return;
    if (watching)
      await watched.submit(
        '/api/experiments/open-loop-trace',
        traceRequest(openLoopRequest(form), form.switches, form.recordEvery),
      );
    else if (form.kind === 'one')
      await one.submit('/api/experiments/open-loop', openLoopRequest(form));
    else await scan.submit('/api/experiments/open-loop-scan', scanRequest(form));
  };
  // Watching a run: a change already in the form becomes a switch on and a switch off, so the
  // first run shows the part going quiet and coming back.
  const watch = (on: boolean) => {
    if (!on || form.switches.length) return set({watch: on});
    const started = startWatching(form.changes, form.ms);
    // A switched part is drawn too, when the reader chose what to measure.
    const named = started.switches.map((r) => r.name).filter((n) => !form.measure.includes(n));
    set({
      watch: true,
      ...started,
      ...(form.measure.length && named.length
        ? {measure: [...form.measure, ...new Set(named)].slice(0, 64)}
        : {}),
    });
  };
  const setSwitch = (i: number, change: Partial<SwitchRow>) =>
    set({switches: form.switches.map((x, k) => (k === i ? {...x, ...change} : x))});
  const plan = watching
    ? tracePlan(
        form.ms,
        form.measure.length || circuit?.cell_types || 1,
        form.recordEvery.trim() ? Number(form.recordEvery) : null,
      )
    : null;
  const seconds = traceSeconds(circuit, form.ms, form.dynamics || 'rate');
  // Steps are numbered as they appear: watching adds one.
  let steps = 0;
  const step = () => roman(++steps);
  const summary = run.detail?.summary ?? null;
  const busy = run.sending || (run.job ? ['queued', 'running'].includes(run.job.status) : false);
  const scanTypes = circuit?.cell_types ? circuit.cell_types - form.target.length : null;

  const brains = useMemo(
    () =>
      [...(circuits ?? [])].sort(
        (a, b) => Number(!!a.species) - Number(!!b.species) || a.name.localeCompare(b.name),
      ),
    [circuits],
  );

  return (
    <div className="lab-page openloop-page">
      <div className="lab-split">
        <form className="lab-form" onSubmit={submit} aria-label="Open-loop experiment">
          <div className="segmented lab-kind" role="group" aria-label="What to run">
            <button
              type="button"
              aria-pressed={form.kind === 'one'}
              onClick={() => set({kind: 'one'})}
            >
              One experiment
            </button>
            <button
              type="button"
              aria-pressed={form.kind === 'scan'}
              onClick={() => set({kind: 'scan'})}
            >
              Scan every cell type
            </button>
          </div>

          <fieldset className="form-step">
            <legend>
              <span className="step-no">{step()}</span> The brain
            </legend>
            <label className="lab-field">
              <span className="visually-hidden">Brain</span>
              <select
                value={form.circuit}
                onChange={(e) => chooseCircuit(e.target.value)}
                disabled={!circuits}
              >
                {!circuits && <option value="">Reading the circuits…</option>}
                {brains.map((c) => (
                  <option key={c.name} value={c.name}>
                    {circuitTitle(c)}
                  </option>
                ))}
              </select>
            </label>
            {circuitsError && <p className="lab-note error">{circuitsError}</p>}
            {circuit && (
              <BrainNotes circuit={circuit} suggested={form.suggested} others={form.others} />
            )}
            {circuit?.fitted && (
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={form.fitted}
                  onChange={(e) => set({fitted: e.target.checked})}
                />
                <span>
                  <strong>Run it as fitted.</strong> Its fitted gains
                  {circuit.fitted.standing?.length ? ' and output multipliers, in every run' : ''}.
                  Fitted to targets, not measured.
                </span>
              </label>
            )}
            {circuit?.fitted && !form.fitted && (
              <p className="lab-note">
                Not as fitted. The run uses its fitted signs only, with the gains you set, and the
                report says so.
              </p>
            )}
            {circuit?.suggested_parameters && !circuit.fitted && (
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={form.suggested}
                  onChange={(e) => set({suggested: e.target.checked})}
                />
                <span>Start from the suggested parameters</span>
              </label>
            )}
          </fieldset>

          <fieldset className="form-step">
            <legend>
              <span className="step-no">{step()}</span> Drive
            </legend>
            <p className="lab-hint">
              Sensor-style input from 0 to 1, an engineered stand-in for a stimulus.
            </p>
            <ol className="form-rows">
              {form.drive.map((d, i) => (
                <li key={i} className="form-row drive-row">
                  <CellTypeField
                    circuit={form.circuit}
                    value={d.cell_type}
                    label={`Driven cell type ${i + 1}`}
                    hideLabel
                    onChange={(v) =>
                      set({drive: form.drive.map((x, k) => (k === i ? {...x, cell_type: v} : x))})
                    }
                  />
                  <select
                    aria-label={`Side of driven cell type ${i + 1}`}
                    value={d.side}
                    onChange={(e) =>
                      set({
                        drive: form.drive.map((x, k) =>
                          k === i ? {...x, side: e.target.value as Side} : x,
                        ),
                      })
                    }
                  >
                    {SIDES.map((s) => (
                      <option key={s} value={s}>
                        {SIDE_WORDS[s]}
                      </option>
                    ))}
                  </select>
                  <input
                    type="number"
                    aria-label={`Drive of cell type ${i + 1}, 0 to 1`}
                    min={0}
                    max={1}
                    step={0.05}
                    value={d.value}
                    onChange={(e) =>
                      set({
                        drive: form.drive.map((x, k) =>
                          k === i ? {...x, value: Number(e.target.value)} : x,
                        ),
                      })
                    }
                  />
                  <button
                    type="button"
                    className="icon-button"
                    aria-label={`Remove driven cell type ${i + 1}`}
                    onClick={() => set({drive: form.drive.filter((_, k) => k !== i)})}
                  >
                    <X size={14} aria-hidden />
                  </button>
                </li>
              ))}
            </ol>
            <button
              type="button"
              className="text-button add-row"
              disabled={form.drive.length >= 32}
              onClick={() =>
                set({drive: [...form.drive, {cell_type: '', side: 'both', value: 0.5}]})
              }
            >
              <Plus size={13} aria-hidden /> Drive a cell type
            </button>
            <SetChooser
              circuit={form.circuit}
              label="Drive a set"
              onChoose={(parts, name) => addRows(parts, name, 'drive')}
            />
          </fieldset>

          {form.kind === 'one' ? (
            <fieldset className="form-step">
              <legend>
                <span className="step-no">{step()}</span> Change
              </legend>
              <p className="lab-hint">
                Silence, scale or activate cell types. This is what the run compares against.
              </p>
              <ol className="form-rows">
                {form.changes.map((m, i) => (
                  <li key={i} className="form-row change-row">
                    <CellTypeField
                      circuit={form.circuit}
                      value={m.name}
                      label={`Changed cell type ${i + 1}`}
                      hideLabel
                      onChange={(v) =>
                        set({changes: form.changes.map((x, k) => (k === i ? {...x, name: v} : x))})
                      }
                    />
                    <select
                      aria-label={`How to change cell type ${i + 1}`}
                      value={m.mode}
                      onChange={(e) =>
                        set({
                          changes: form.changes.map((x, k) =>
                            k === i
                              ? {
                                  ...x,
                                  mode: e.target.value as Mode,
                                  value: e.target.value === 'scale' ? 0.5 : 0.8,
                                }
                              : x,
                          ),
                        })
                      }
                    >
                      <option value="silence">Silence</option>
                      <option value="scale">Scale ×</option>
                      <option value="activate">Activate</option>
                    </select>
                    {m.mode !== 'silence' ? (
                      <input
                        type="number"
                        aria-label={
                          m.mode === 'scale'
                            ? `Scale factor of cell type ${i + 1}`
                            : `Activation of cell type ${i + 1}`
                        }
                        min={0}
                        step={0.1}
                        value={m.value}
                        onChange={(e) =>
                          set({
                            changes: form.changes.map((x, k) =>
                              k === i ? {...x, value: Number(e.target.value)} : x,
                            ),
                          })
                        }
                      />
                    ) : (
                      <span className="form-row-gap" />
                    )}
                    <select
                      aria-label={`Side of changed cell type ${i + 1}`}
                      value={m.side}
                      onChange={(e) =>
                        set({
                          changes: form.changes.map((x, k) =>
                            k === i ? {...x, side: e.target.value as Side} : x,
                          ),
                        })
                      }
                    >
                      {SIDES.map((s) => (
                        <option key={s} value={s}>
                          {SIDE_WORDS[s]}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      className="icon-button"
                      aria-label={`Remove changed cell type ${i + 1}`}
                      onClick={() => set({changes: form.changes.filter((_, k) => k !== i)})}
                    >
                      <X size={14} aria-hidden />
                    </button>
                  </li>
                ))}
              </ol>
              <button
                type="button"
                className="text-button add-row"
                disabled={form.changes.length >= 32}
                onClick={() =>
                  set({
                    changes: [...form.changes, {name: '', side: 'both', mode: 'silence', value: 0}],
                  })
                }
              >
                <Plus size={13} aria-hidden /> Change a cell type
              </button>
              <SetChooser
                circuit={form.circuit}
                label="Silence a set"
                onChoose={(parts, name) => addRows(parts, name, 'changes')}
              />
            </fieldset>
          ) : (
            <fieldset className="form-step">
              <legend>
                <span className="step-no">{step()}</span> Each cell type in turn
              </legend>
              <p className="lab-hint">
                Every cell type but the targets is changed alone
                {scanTypes ? `, about ${scanTypes.toLocaleString('en-GB')} runs` : ''}.
              </p>
              <div className="form-row scan-row">
                <select
                  aria-label="How to change each cell type"
                  value={form.scanMode}
                  onChange={(e) => set({scanMode: e.target.value as Mode})}
                >
                  <option value="silence">Silence</option>
                  <option value="scale">Scale ×</option>
                  <option value="activate">Activate</option>
                </select>
                {form.scanMode !== 'silence' && (
                  <input
                    type="number"
                    aria-label={form.scanMode === 'scale' ? 'Scale factor' : 'Activation'}
                    min={0}
                    step={0.1}
                    value={form.scanValue}
                    onChange={(e) => set({scanValue: Number(e.target.value)})}
                  />
                )}
                <select
                  aria-label="Side"
                  value={form.scanSide}
                  onChange={(e) => set({scanSide: e.target.value as Side})}
                >
                  {SIDES.map((s) => (
                    <option key={s} value={s}>
                      {SIDE_WORDS[s]}
                    </option>
                  ))}
                </select>
                <label className="lab-field inline workers">
                  <span className="lab-field-label">Workers</span>
                  <select
                    value={form.workers}
                    onChange={(e) => set({workers: Number(e.target.value)})}
                  >
                    {[1, 2, 3, 4].map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            </fieldset>
          )}

          {form.kind === 'one' && (
            <fieldset className="form-step over-time" data-on={form.watch ? '' : undefined}>
              <legend>
                <span className="step-no">{step()}</span> Over time
              </legend>
              <label className="check-row watch-toggle">
                <input
                  type="checkbox"
                  checked={form.watch}
                  onChange={(e) => watch(e.target.checked)}
                />
                <span>
                  <strong>Watch it as it runs.</strong> Record every part through the run, and
                  switch parts on and off at chosen times.
                </span>
              </label>
              {form.watch && (
                <>
                  <p className="lab-hint">
                    A switch holds from its time until a later one for the same part. Changes above
                    hold from the start. The run without the changes keeps every drive and drive
                    switch, so the difference is what the changes did.
                  </p>
                  <ol className="form-rows switch-rows">
                    {form.switches.map((r, i) => (
                      <li key={i} className="form-row switch-row">
                        <span className="switch-at">
                          <span aria-hidden>At</span>
                          <input
                            type="number"
                            aria-label={`Time of switch ${i + 1}, ms`}
                            min={0}
                            step={10}
                            value={r.at}
                            onChange={(e) => setSwitch(i, {at: Math.round(Number(e.target.value))})}
                          />
                          <span aria-hidden>ms</span>
                        </span>
                        <select
                          aria-label={`What switch ${i + 1} does`}
                          value={r.action}
                          onChange={(e) => {
                            const action = e.target.value as TraceAction;
                            setSwitch(i, {
                              action,
                              value:
                                action === 'scale' ? 0.5 : action === 'activate' ? 0.8 : r.value,
                            });
                          }}
                        >
                          {ACTIONS.map((a) => (
                            <option key={a} value={a}>
                              {ACTION_WORDS[a]}
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          className="icon-button switch-remove"
                          aria-label={`Remove switch ${i + 1}`}
                          onClick={() => set({switches: form.switches.filter((_, k) => k !== i)})}
                        >
                          <X size={14} aria-hidden />
                        </button>
                        <span className="switch-type">
                          <CellTypeField
                            circuit={form.circuit}
                            value={r.name}
                            label={`Cell type of switch ${i + 1}`}
                            hideLabel
                            onChange={(v) => setSwitch(i, {name: v})}
                          />
                        </span>
                        {VALUED.includes(r.action) ? (
                          <input
                            type="number"
                            className="switch-value"
                            aria-label={`Value of switch ${i + 1}`}
                            min={0}
                            step={0.05}
                            value={r.value}
                            onChange={(e) => setSwitch(i, {value: Number(e.target.value)})}
                          />
                        ) : (
                          <span className="switch-value" />
                        )}
                        <select
                          className="switch-side"
                          aria-label={`Side of switch ${i + 1}`}
                          value={r.side}
                          onChange={(e) => setSwitch(i, {side: e.target.value as Side})}
                        >
                          {SIDES.map((x) => (
                            <option key={x} value={x}>
                              {SIDE_WORDS[x]}
                            </option>
                          ))}
                        </select>
                      </li>
                    ))}
                  </ol>
                  <button
                    type="button"
                    className="text-button add-row"
                    disabled={form.switches.length >= 64}
                    onClick={() =>
                      set({switches: [...form.switches, blankSwitch(form.switches, form.ms)]})
                    }
                  >
                    <Plus size={13} aria-hidden /> Add a switch
                  </button>
                  <Timetable form={form} />
                  <p className="lab-hint trace-estimate">
                    {plan?.problem ? (
                      <span className="over">{plan.problem}</span>
                    ) : (
                      <>
                        {aboutTime(seconds)[0].toUpperCase() + aboutTime(seconds).slice(1)} here.{' '}
                        {plan
                          ? `${plan.samples.toLocaleString('en-GB')} samples of ${(form.measure.length || circuit?.cell_types || 0).toLocaleString('en-GB')} parts, every ${plan.every} ms.`
                          : ''}
                      </>
                    )}
                  </p>
                </>
              )}
            </fieldset>
          )}

          <fieldset className="form-step">
            <legend>
              <span className="step-no">{step()}</span> {form.kind === 'one' ? 'Measure' : 'Target'}
            </legend>
            {form.kind === 'one' ? (
              <TypeList
                circuit={form.circuit}
                values={form.measure}
                onChange={(measure) => set({measure})}
                label="Measured cell types"
                empty={
                  form.watch
                    ? 'Every cell type, within the size a run over time can keep. The traces start with the parts that matter.'
                    : 'Every cell type. The report keeps the forty that change most.'
                }
              />
            ) : (
              <TypeList
                circuit={form.circuit}
                values={form.target}
                onChange={(target) => set({target})}
                label="Target cell types"
                empty="Add the cell types whose pooled activity ranks the others."
              />
            )}
          </fieldset>

          <details className="form-step form-more">
            <summary>
              <span className="step-no">{step()}</span> Timing and model
            </summary>
            <div className="form-grid">
              <label className="lab-field">
                <span className="lab-field-label">Run, ms</span>
                <input
                  type="number"
                  min={1}
                  max={10000}
                  value={form.ms}
                  onChange={(e) => set({ms: Number(e.target.value)})}
                />
              </label>
              <label className="lab-field">
                <span className="lab-field-label">Average last, ms</span>
                <input
                  type="number"
                  min={0}
                  max={10000}
                  value={form.averageMs}
                  onChange={(e) => set({averageMs: Number(e.target.value)})}
                />
              </label>
              <label className="lab-field">
                <span className="lab-field-label">Seed</span>
                <input
                  type="number"
                  min={0}
                  value={form.seed}
                  onChange={(e) => set({seed: Number(e.target.value)})}
                />
              </label>
              <label className="lab-field">
                <span className="lab-field-label">Dynamics</span>
                <select
                  value={form.dynamics}
                  onChange={(e) => set({dynamics: e.target.value as OpenLoopForm['dynamics']})}
                >
                  <option value="">Default (rate)</option>
                  <option value="rate">Rate</option>
                  <option value="spiking">Spiking</option>
                </select>
              </label>
              <label className="lab-field">
                <span className="lab-field-label">Synapse threshold</span>
                <input
                  type="number"
                  min={1}
                  placeholder="Default 5"
                  value={form.threshold}
                  onChange={(e) => set({threshold: e.target.value})}
                />
              </label>
              <label className="lab-field">
                <span className="lab-field-label">Global gain</span>
                <input
                  type="number"
                  min={0}
                  step={0.0005}
                  placeholder="Default 0.001"
                  value={form.gain}
                  onChange={(e) => set({gain: e.target.value})}
                />
              </label>
              {watching && (
                <label className="lab-field">
                  <span className="lab-field-label">Record every, ms</span>
                  <input
                    type="number"
                    min={1}
                    max={form.ms}
                    placeholder={`Automatic${plan ? `, ${plan.every}` : ''}`}
                    value={form.recordEvery}
                    onChange={(e) => set({recordEvery: e.target.value})}
                  />
                </label>
              )}
              <label className="lab-field wide">
                <span className="lab-field-label">Unsigned synapses</span>
                <select
                  value={form.others}
                  onChange={(e) => set({others: e.target.value as OpenLoopForm['others']})}
                >
                  <option value="">
                    {form.suggested && circuit?.suggested_parameters?.other_transmitters
                      ? `As suggested (${String(circuit.suggested_parameters.other_transmitters)})`
                      : 'Default (left out)'}
                  </option>
                  <option value="excluded">Left out</option>
                  <option value="excitatory">Counted as excitatory (an assumption)</option>
                </select>
              </label>
            </div>
            <p className="lab-hint">
              Every setting here is engineered. Empty fields keep the circuit’s suggestion or the
              model’s default.
            </p>
          </details>

          {filled && (
            <p className="lab-note">
              Filled in from the Parts page. Check the drive before you run it.
            </p>
          )}
          {touched && problem && <p className="lab-note error">{problem}</p>}
          {run.error && (
            <p className="lab-note error" role="alert">
              {run.error}
            </p>
          )}
          <div className="form-actions">
            <button type="submit" className="primary-button" disabled={busy || !form.circuit}>
              {form.kind === 'one'
                ? form.watch
                  ? 'Run it and watch'
                  : 'Run the experiment'
                : 'Run the scan'}
              <ArrowRight size={14} aria-hidden />
            </button>
          </div>
        </form>

        <section className="lab-answer" aria-label="The answer" aria-live="polite">
          {run.job && run.job.status !== 'done' && <JobProgress job={run.job} cancel={cancelJob} />}
          {run.readError && <p className="lab-note error">{run.readError}</p>}
          {run.detail && summary ? (
            <>
              <SectionHead
                label={`${run.detail.circuit ?? ''} · ${run.detail.command === 'open-loop' ? 'open loop' : run.detail.command === 'open-loop-trace' ? 'over time' : 'scan'}`}
                title={
                  form.kind === 'one'
                    ? watching
                      ? 'What happened over time'
                      : 'What changed'
                    : 'What matters most to the target'
                }
              />
              {run.job?.result && (run.job.result as {complete?: boolean}).complete === false && (
                <p className="lab-note">Some runs failed. The report lists them.</p>
              )}
              {typeof (summary as {fitted_state?: {text?: string}}).fitted_state?.text ===
                'string' && (
                <p className="lab-note fit-state">
                  {(summary as {fitted_state: {text: string}}).fitted_state.text}
                </p>
              )}
              {form.kind === 'one' && isOpenLoop(summary) && <OpenLoopFigure result={summary} />}
              {watching && isTrace(summary) && <TraceView key={run.detail.id} result={summary} />}
              {form.kind === 'scan' && Array.isArray(summary.rows) && (
                <ScanFigure result={summary as unknown as ScanResult} />
              )}
              <Labels
                labels={summary.labels as Record<string, string>}
                note={
                  typeof summary.note === 'string'
                    ? summary.note.split('. ').slice(-1)[0]
                    : undefined
                }
              />
              <Downloads downloads={run.detail.downloads} label="this experiment" />
              <p className="lab-links">
                <a href={routeHash('reports', {id: run.detail.id})}>
                  Open it in Reports <ArrowRight size={13} aria-hidden />
                </a>
              </p>
            </>
          ) : (
            !run.job && (
              <div className="lab-empty quiet">
                <p className="lab-empty-title">The answer appears here.</p>
                <p>
                  {watching
                    ? 'Each run is made twice from rest, with and without the changes, under the same drive, switches of drive and seed. Every part is recorded as it runs. The parts that matter are drawn against time, and a film shows them all.'
                    : form.kind === 'one'
                      ? 'Each run is made twice from rest, with and without the change, under the same drive and seed. The difference is drawn with the numbers beside it.'
                      : 'The scan changes each cell type alone and ranks them by how much the targets move. On a large brain it takes a minute or two.'}
                </p>
              </div>
            )
          )}
        </section>
      </div>
    </div>
  );
}

// The run's switches drawn small, before it runs: a lane for each part, a bar while it is changed
// (ink silenced, grey scaled, blue activated) and a tick where its drive is set or stopped.
function Timetable({form}: {form: OpenLoopForm}) {
  const lanes = timetableLanes(form.changes, form.switches, form.ms);
  if (!lanes.length) return null;
  return (
    <figure className="timetable" aria-label="The switches over the run">
      {lanes.map((lane) => (
        <div className="timetable-lane" key={lane.name}>
          <span className="timetable-name" title={lane.name}>
            {lane.name}
          </span>
          <span className="timetable-track">
            {lane.bars.map((b, i) => (
              <i
                key={i}
                className="timetable-bar"
                data-mode={b.mode}
                style={{
                  left: `${b.from * 100}%`,
                  width: `${Math.max(0.6, (b.to - b.from) * 100)}%`,
                }}
                title={`${b.mode} from ${Math.round(b.from * form.ms)} to ${Math.round(b.to * form.ms)} ms`}
              />
            ))}
            {lane.ticks.map((tick, i) => (
              <i
                key={`t${i}`}
                className="timetable-tick"
                data-action={tick.action}
                style={{left: `${tick.at * 100}%`}}
                title={`${tick.action === 'drive' ? 'drive set' : 'drive stopped'} at ${Math.round(tick.at * form.ms)} ms`}
              />
            ))}
          </span>
        </div>
      ))}
      <figcaption className="timetable-axis" aria-hidden>
        <span>0</span>
        <span>{form.ms} ms</span>
      </figcaption>
    </figure>
  );
}
