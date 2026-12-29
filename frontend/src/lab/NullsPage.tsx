import {useEffect, useMemo, useState, type FormEvent} from 'react';
import {ArrowRight, Plus, X} from 'lucide-react';
import type {Job} from '../types';
import {routeHash} from '../route';
import {request} from '../api';
import type {ReportDetail} from '../api.gen';
import {
  familyName,
  effectOf,
  EFFECT_WORDS,
  isOpenLoop,
  manipulationWords,
  wiringWords,
} from './lab';
import {
  BASE_FAMILIES,
  FAMILY_KEEPS,
  MAX_WIRINGS,
  NULLS_EMPTY,
  allowedFamilies,
  halfFitted,
  hasBody,
  isUndirected,
  nullsFromResult,
  regionFamilies,
  nullsProblem,
  nullsRequest,
  nullsStart,
  wirings,
  type NullsForm,
} from './nulls';
import {drivenParts} from './openloop';
import type {Side} from './openloop';
import {CellTypeField, JobProgress, circuitTitle, useCircuits} from './parts';
import {BrainNotes, SIDE_WORDS, TypeList} from './formparts';
import {ReportView} from './ReportView';
import {useExperiment} from './useExperiment';
import {SetChooser} from '../parts/SetChooser';
import './lab.css';

const SIDES: Side[] = ['both', 'left', 'right'];
// The result the page last asked about, so a reload keeps its answer.
const ASKED = 'digitalfly.lab.nulls.from';

// Ask whether a result needs this wiring: score the measured brain against shuffled copies that
// keep some of it, and see where it sits among them.
export function NullsPage({
  jobs,
  jobsLoaded,
  refreshJobs,
  cancelJob,
  focusCircuit,
  from = null,
}: {
  jobs: Job[];
  jobsLoaded: boolean;
  refreshJobs: () => void;
  cancelJob: (id: string) => void;
  focusCircuit: string | null;
  // An open-loop report to fill the form from, by a link on its result.
  from?: string | null;
}) {
  const {circuits, error: circuitsError} = useCircuits();
  const [form, setForm] = useState<NullsForm>(NULLS_EMPTY);
  const [touched, setTouched] = useState(false);
  const run = useExperiment('nulls', jobs, jobsLoaded, refreshJobs);
  const circuit = circuits?.find((c) => c.name === form.circuit);
  const body = hasBody(circuit);
  const jobRuns = !!run.job && ['queued', 'running'].includes(run.job.status);
  const set = (change: Partial<NullsForm>) => setForm((f) => ({...f, ...change}));

  // A link from an open-loop result asks about that result: the form takes everything it ran with,
  // and the answer to an earlier question makes room.
  const [linkError, setLinkError] = useState('');
  useEffect(() => {
    if (!from || !circuits?.length) return;
    let cancelled = false;
    void request<ReportDetail>('GET', `/api/reports/${encodeURIComponent(from)}`).then((r) => {
      if (cancelled) return;
      const next =
        r.ok && isOpenLoop(r.data.summary) ? nullsFromResult(r.data.summary, from) : null;
      if (!next || !circuits.some((c) => c.name === next.circuit))
        return setLinkError('The result this link came from cannot be compared here.');
      setLinkError('');
      setForm({...NULLS_EMPTY, ...next});
      if (sessionStorage.getItem(ASKED) !== from && !jobRuns) run.clear();
      sessionStorage.setItem(ASKED, from);
    });
    return () => {
      cancelled = true;
    };
  }, [from, circuits]);

  useEffect(() => {
    if (!circuits?.length || form.circuit || (from && !linkError)) return;
    const pick =
      circuits.find((c) => c.name === focusCircuit) ??
      circuits.find((c) => c.name === 'fafb783-dna02') ??
      circuits[0];
    setForm((f) => ({...f, circuit: pick.name, ...nullsStart(pick)}));
  }, [circuits, focusCircuit, form.circuit, from, linkError]);

  const brains = useMemo(
    () =>
      [...(circuits ?? [])].sort(
        (a, b) => Number(!!a.species) - Number(!!b.species) || a.name.localeCompare(b.name),
      ),
    [circuits],
  );
  const problem = nullsProblem(form, body, circuit);
  const kinds = [...BASE_FAMILIES, ...regionFamilies(circuit)];
  const undirected = isUndirected(circuit);
  const count = wirings(form);
  const busy = run.sending || jobRuns;
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (problem) return;
    await run.submit('/api/experiments/nulls', nullsRequest(form, body));
  };
  const toggleFamily = (family: string, on: boolean) =>
    set({families: on ? [...form.families, family] : form.families.filter((f) => f !== family)});

  return (
    <div className="lab-page nulls-page">
      <div className="lab-split">
        {/* noValidate: the page checks the fields itself. The browser would refuse a gain that is off its
            step without a word, because the field is inside the closed model settings. */}
        <form
          noValidate
          className="lab-form"
          onSubmit={submit}
          aria-label="Shuffled-wiring comparison"
        >
          <fieldset className="form-step">
            <legend>
              <span className="step-no">I</span> The brain
            </legend>
            <label className="lab-field">
              <span className="visually-hidden">Brain</span>
              <select
                value={form.circuit}
                disabled={!circuits}
                onChange={(e) => {
                  const next = circuits?.find((c) => c.name === e.target.value);
                  setForm((f) => ({
                    ...f,
                    circuit: e.target.value,
                    ...nullsStart(next),
                    families: allowedFamilies(f, next),
                    multiEdges: isUndirected(next) ? 'repair' : f.multiEdges,
                  }));
                  setTouched(false);
                }}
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
            {linkError && <p className="lab-note error">{linkError}</p>}
            {form.carried && (
              <p className="lab-note">
                Filled in from{' '}
                <a href={routeHash('reports', {id: form.carried.report})}>an open-loop result</a>,
                with its brain, drive, changes, timing and settings. Run it to see whether the
                result needs this wiring.
              </p>
            )}
            {circuit && (
              <BrainNotes
                circuit={circuit}
                suggested={form.suggested}
                others={form.others}
                bodyNote="A fly body exists. The turn scores read its steering readout, held open loop."
              />
            )}
            {halfFitted(circuit) && (
              <p className="lab-note">
                This brain is fitted with output multipliers, which shuffled wiring cannot apply.
                Its wirings here run with its fitted signs only, and the report says so.
              </p>
            )}
            {circuit?.suggested_parameters && !halfFitted(circuit) && (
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
              <span className="step-no">II</span> Kinds of shuffle
            </legend>
            <ul className="family-list">
              {kinds.map((f) => (
                <li key={f}>
                  <label className="check-row family">
                    <input
                      type="checkbox"
                      checked={form.families.includes(f)}
                      onChange={(e) => toggleFamily(f, e.target.checked)}
                    />
                    <span>
                      <strong>{familyName(f)}</strong>
                      <small className="family-effect">
                        {effectOf(f) === 'other'
                          ? ''
                          : EFFECT_WORDS[effectOf(f)].title.replace(/^The /, '')}
                      </small>
                      <small>{FAMILY_KEEPS[f]}</small>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
            <label className="check-row">
              <input
                type="checkbox"
                checked={form.bySign}
                onChange={(e) => set({bySign: e.target.checked})}
              />
              <span>
                Also each kind by sign, keeping every neuron’s inputs of each sign
                {kinds.length > BASE_FAMILIES.length ? ' (not the region shuffles)' : ''}
              </span>
            </label>
          </fieldset>

          <fieldset className="form-step">
            <legend>
              <span className="step-no">III</span> Draws and scoring
            </legend>
            <div className="form-grid">
              <label className="lab-field">
                <span className="lab-field-label">Draws of each</span>
                <input
                  type="number"
                  min={1}
                  max={1000}
                  value={form.draws}
                  onChange={(e) => set({draws: Math.round(Number(e.target.value))})}
                />
              </label>
              <label className="lab-field">
                <span className="lab-field-label">First seed</span>
                <input
                  type="number"
                  min={0}
                  value={form.seed}
                  onChange={(e) => set({seed: Number(e.target.value)})}
                />
              </label>
              <label className="lab-field">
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
            <div className="check-group" role="group" aria-label="Scoring modes">
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={form.fixed}
                  onChange={(e) => set({fixed: e.target.checked})}
                />
                <span>
                  <strong>Fixed.</strong> Every wiring runs with the same parameters.
                </span>
              </label>
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={form.retuned}
                  disabled={!body}
                  onChange={(e) => set({retuned: e.target.checked})}
                />
                <span>
                  <strong>Re-tuned.</strong> Each draw’s gain is set to the measured operating point
                  (engineered, rate dynamics{body ? '' : ', needs a body'}).
                </span>
              </label>
            </div>
            <p className={`lab-hint wirings${count > MAX_WIRINGS ? ' over' : ''}`}>
              {count.toLocaleString('en-GB')} wirings to score, plus{' '}
              {circuit?.edited ? 'the edited brain itself' : 'the measured one'}.
            </p>
          </fieldset>

          <fieldset className="form-step">
            <legend>
              <span className="step-no">IV</span> The score
            </legend>
            {body ? (
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={form.builtin}
                  onChange={(e) => set({builtin: e.target.checked})}
                />
                <span>
                  <strong>The turn scores.</strong> Turns toward targets on each side and the side
                  bias, from the bias curve.
                </span>
              </label>
            ) : (
              <p className="lab-hint">
                This brain has no body, so it has no turn. It is scored by the activity of the cell
                types you measure below.
              </p>
            )}
            {body && (
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={form.openScore}
                  onChange={(e) => set({openScore: e.target.checked})}
                />
                <span>
                  <strong>An open-loop score.</strong> The activity of chosen cell types under a
                  drive.
                </span>
              </label>
            )}
            {form.openScore && (
              <div className="open-score">
                <p className="lab-field-label">Drive</p>
                <ol className="form-rows">
                  {form.drive.map((d, i) => (
                    <li key={i} className="form-row drive-row">
                      <CellTypeField
                        circuit={form.circuit}
                        value={d.cell_type}
                        label={`Score drive ${i + 1}`}
                        hideLabel
                        onChange={(v) =>
                          set({
                            drive: form.drive.map((x, k) => (k === i ? {...x, cell_type: v} : x)),
                          })
                        }
                      />
                      <select
                        aria-label={`Side of score drive ${i + 1}`}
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
                        aria-label={`Value of score drive ${i + 1}, 0 to 1`}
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
                        aria-label={`Remove score drive ${i + 1}`}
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
                  onClick={() =>
                    set({drive: [...form.drive, {cell_type: '', side: 'both', value: 0.5}]})
                  }
                >
                  <Plus size={13} aria-hidden /> Drive a cell type
                </button>
                <SetChooser
                  circuit={form.circuit}
                  label="Drive a set"
                  onChoose={(parts) => set({drive: drivenParts(form.drive, parts)})}
                />
                <p className="lab-field-label">Silence, optional</p>
                <TypeList
                  circuit={form.circuit}
                  values={form.silence}
                  onChange={(silence) => set({silence})}
                  label="Silenced cell types"
                  empty="Nothing silenced. The score is the activity alone."
                />
                {!!form.carried?.changes.length && (
                  <p className="lab-hint">
                    Also held, as in the result:{' '}
                    {form.carried.changes
                      .map((c) => `${c.name} ${manipulationWords(c)}`)
                      .join(', ')}
                    .
                  </p>
                )}
                <p className="lab-field-label">Measure</p>
                <TypeList
                  circuit={form.circuit}
                  values={form.measure}
                  onChange={(measure) => set({measure})}
                  label="Scored cell types"
                  empty="Add the cell types whose activity is the score."
                />
              </div>
            )}
          </fieldset>

          <details className="form-step form-more">
            <summary>
              <span className="step-no">V</span> Model and repairs
            </summary>
            <div className="form-grid">
              <label className="lab-field">
                <span className="lab-field-label">Dynamics</span>
                <select
                  value={form.dynamics}
                  onChange={(e) => set({dynamics: e.target.value as NullsForm['dynamics']})}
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
              <label className="lab-field wide">
                <span className="lab-field-label">Unsigned synapses</span>
                <select
                  value={form.others}
                  onChange={(e) => set({others: e.target.value as NullsForm['others']})}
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
              <label className="lab-field wide">
                <span className="lab-field-label">Self-loops and repeated pairs</span>
                <select
                  value={form.multiEdges}
                  onChange={(e) => set({multiEdges: e.target.value as NullsForm['multiEdges']})}
                >
                  <option value="repair">Repaired by swaps that keep every count (default)</option>
                  <option value="keep" disabled={undirected}>
                    {undirected
                      ? 'Kept as drawn (none arise in an undirected brain)'
                      : 'Kept as drawn'}
                  </option>
                </select>
              </label>
            </div>
          </details>

          {touched && problem && <p className="lab-note error">{problem}</p>}
          {run.error && (
            <p className="lab-note error" role="alert">
              {run.error}
            </p>
          )}
          <div className="form-actions">
            <button type="submit" className="primary-button" disabled={busy || !form.circuit}>
              Run the comparison <ArrowRight size={14} aria-hidden />
            </button>
          </div>
        </form>

        <section className="lab-answer" aria-label="The answer" aria-live="polite">
          {run.job && run.job.status !== 'done' && <JobProgress job={run.job} cancel={cancelJob} />}
          {run.readError && <p className="lab-note error">{run.readError}</p>}
          {run.detail ? (
            <>
              <header className="lab-head">
                <p className="lab-kicker">{run.detail.circuit} · shuffled wiring</p>
                <h2 className="lab-title">
                  Where{' '}
                  {wiringWords(!!(run.detail.summary as {edited?: unknown} | null)?.edited).the}{' '}
                  sits
                </h2>
              </header>
              <ReportView detail={run.detail} compact />
              <p className="lab-links">
                <a href={routeHash('reports', {id: run.detail.id})}>
                  Open it in Reports <ArrowRight size={13} aria-hidden />
                </a>
              </p>
            </>
          ) : (
            !run.job && (
              <div className="lab-empty quiet">
                <p className="lab-empty-title">The comparison appears here.</p>
                <p>
                  Each kind of shuffle keeps part of the measured wiring and moves the rest. If the
                  measured brain sits among its shuffles, what was moved made little difference to
                  the score. The wiring effect and the weight-placement effect are shown apart.
                </p>
              </div>
            )
          )}
        </section>
      </div>
    </div>
  );
}
