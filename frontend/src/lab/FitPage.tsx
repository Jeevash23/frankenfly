import {useEffect, useMemo, useState, type FormEvent} from 'react';
import {ArrowRight, Plus, X} from 'lucide-react';
import type {EditSaved} from '../api.gen';
import type {Job} from '../types';
import {request} from '../api';
import {routeHash} from '../route';
import {familyName} from './lab';
import {
  FIT_EMPTY,
  FIT_FAMILIES,
  LIMITS,
  blankTarget,
  fitCount,
  fitName,
  fitProblem,
  fitRequest,
  fitStart,
  fittable,
  holdoutMode,
  isFit,
  noChange,
  part,
  type FitForm,
  type FitResult,
  type PartRow,
  type Relation,
  type TargetRow,
} from './fit';
import type {Mode, Side} from './openloop';
import {FitErrorsFigure, FitSettingsFigure, FitTargetsFigure, FitWiringFigure} from './FitFigures';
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
import './lab.css';
import './fit.css';

const SIDES: Side[] = ['both', 'left', 'right'];
const MODES: (Mode | 'none')[] = ['none', 'silence', 'scale', 'activate'];
const MODE_WORDS: Record<Mode | 'none', string> = {
  none: 'No change',
  silence: 'Silence',
  scale: 'Scale ×',
  activate: 'Activate',
};
const HOLDOUT_WORDS = {
  chosen: 'the targets marked as held out',
  'leave-one-out': 'leave-one-out, each target fitted without itself',
  none: 'none',
};

// Fit a brain: choose the free settings and the targets, run the fit as a job, and read the
// honesty report drawn. Then save it as a fitted brain and run an experiment on it.
export function FitPage({
  jobs,
  jobsLoaded,
  refreshJobs,
  cancelJob,
  focusCircuit,
}: {
  jobs: Job[];
  jobsLoaded: boolean;
  refreshJobs: () => void;
  cancelJob: (id: string) => void;
  focusCircuit: string | null;
}) {
  const [reload, setReload] = useState(0);
  const {circuits, error: circuitsError} = useCircuits(reload);
  const [form, setForm] = useState<FitForm>(FIT_EMPTY);
  const [touched, setTouched] = useState(false);
  const run = useExperiment('fit', jobs, jobsLoaded, refreshJobs);
  const brains = useMemo(
    () =>
      [...(circuits ?? [])]
        .filter(fittable)
        .sort((a, b) => Number(!!a.species) - Number(!!b.species) || a.name.localeCompare(b.name)),
    [circuits],
  );
  const circuit = brains.find((c) => c.name === form.circuit);
  const set = (change: Partial<FitForm>) => setForm((f) => ({...f, ...change}));

  useEffect(() => {
    if (!brains.length || form.circuit) return;
    const pick =
      brains.find((c) => c.name === focusCircuit) ??
      brains.find((c) => c.name === 'larva-winding2023-signed') ??
      brains.find((c) => c.name === 'fafb783-dna02') ??
      brains[0];
    setForm((f) => ({...f, circuit: pick.name, ...fitStart(pick)}));
  }, [brains, focusCircuit, form.circuit]);

  const chooseCircuit = (name: string) => {
    setForm((f) => ({...f, circuit: name, ...fitStart(brains.find((c) => c.name === name))}));
    setTouched(false);
  };
  const setTarget = (i: number, change: Partial<TargetRow>) =>
    set({targets: form.targets.map((t, k) => (k === i ? {...t, ...change} : t))});
  const problem = fitProblem(form);
  const busy = run.sending || (run.job ? ['queued', 'running'].includes(run.job.status) : false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (problem) return;
    await run.submit('/api/experiments/fit', fitRequest(form));
  };
  const summary = run.detail?.summary;
  const result = isFit(summary) ? (summary as FitResult) : null;
  const fits = fitCount(form);

  return (
    <div className="lab-page fit-page">
      <form className="fit-form" onSubmit={submit} aria-label="Fit a brain">
        <div className="fit-form-top">
          <fieldset className="form-step">
            <legend>
              <span className="step-no">I</span> The brain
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
            {circuit?.suggested_parameters && (
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={form.suggested}
                  onChange={(e) => set({suggested: e.target.checked})}
                />
                <span>Start from the suggested parameters</span>
              </label>
            )}
            <div className="form-grid">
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
                <span className="lab-field-label">Global gain to start</span>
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
                  onChange={(e) => set({others: e.target.value as FitForm['others']})}
                >
                  <option value="">Default (left out)</option>
                  <option value="excluded">Left out</option>
                  <option value="excitatory">Counted as excitatory (an assumption)</option>
                </select>
              </label>
            </div>
          </fieldset>

          <fieldset className="form-step">
            <legend>
              <span className="step-no">II</span> What the fit may choose
            </legend>
            <p className="fit-not-fitted">
              Nothing measured is ever fitted. Which neurons connect, how many synapses and every
              weight stay as they are. Only these settings move, within their bounds.
            </p>
            {(['globalGain', 'inputGain'] as const).map((key) => {
              const row = form[key];
              const name = key === 'globalGain' ? 'Global gain' : 'Input gain';
              return (
                <div className="fit-free-row" key={key}>
                  <label className="check-row">
                    <input
                      type="checkbox"
                      checked={row.on}
                      onChange={(e) => set({[key]: {...row, on: e.target.checked}})}
                    />
                    <span>
                      <strong>{name}</strong>
                      <small>
                        {key === 'globalGain'
                          ? 'How strongly every connection carries activity.'
                          : 'How strongly the drive reaches the driven neurons.'}
                      </small>
                    </span>
                  </label>
                  {row.on && (
                    <span className="fit-bounds">
                      <input
                        type="number"
                        aria-label={`${name}, lowest`}
                        placeholder="÷ 10"
                        step="any"
                        value={row.low}
                        onChange={(e) => set({[key]: {...row, low: e.target.value}})}
                      />
                      <span aria-hidden>to</span>
                      <input
                        type="number"
                        aria-label={`${name}, highest`}
                        placeholder="× 10"
                        step="any"
                        value={row.high}
                        onChange={(e) => set({[key]: {...row, high: e.target.value}})}
                      />
                    </span>
                  )}
                </div>
              );
            })}
            <p className="lab-field-label">Signs to fit</p>
            <TypeList
              circuit={form.circuit}
              values={form.signs}
              onChange={(signs) => set({signs})}
              label="Signs to fit"
              empty="No sign is free. Only a cell type whose every neuron has no sign can be fitted, searched from −1 to +1 and saved as the sign it rounds to."
            />
            <p className="lab-field-label">Output multipliers</p>
            <TypeList
              circuit={form.circuit}
              values={form.multipliers}
              onChange={(multipliers) => set({multipliers})}
              label="Output multipliers"
              empty="No multiplier is free. A multiplier scales a cell type’s output from 0 to 2, as Open loop’s scaling does."
            />
          </fieldset>
        </div>

        <fieldset className="form-step fit-targets-step">
          <legend>
            <span className="step-no">III</span> Targets
          </legend>
          <p className="lab-hint">
            Each target is an open-loop run and what it should show. Give a source for each, a
            citation or a note, and it is kept with the fit. Mark some as held out to check the fit
            on targets it did not see.
          </p>
          <div className="fit-target-head" aria-hidden>
            <span>#</span>
            <span>Condition</span>
            <span>Measure</span>
            <span>Want</span>
            <span>Source</span>
            <span />
          </div>
          <ol className="fit-target-rows">
            {form.targets.map((t, i) => (
              <TargetEditor
                key={i}
                index={i}
                target={t}
                circuit={form.circuit}
                change={(c) => setTarget(i, c)}
                remove={() => set({targets: form.targets.filter((_, k) => k !== i)})}
              />
            ))}
          </ol>
          {!form.targets.length && <p className="lab-hint">No target yet. Add one to fit.</p>}
          <button
            type="button"
            className="text-button add-row"
            disabled={form.targets.length >= LIMITS.targets}
            onClick={() =>
              set({
                targets: [
                  ...form.targets,
                  blankTarget(form.targets[form.targets.length - 1]?.drive[0]?.cell_type ?? ''),
                ],
              })
            }
          >
            <Plus size={13} aria-hidden /> Add a target
          </button>
        </fieldset>

        <fieldset className="form-step">
          <legend>
            <span className="step-no">IV</span> How it is checked
          </legend>
          <div className="form-grid">
            <label className="lab-field wide">
              <span className="lab-field-label">Held-out check</span>
              <select
                value={form.holdout}
                onChange={(e) => set({holdout: e.target.value as FitForm['holdout']})}
              >
                <option value="auto">
                  Automatic ({HOLDOUT_WORDS[holdoutMode({...form, holdout: 'auto'})]})
                </option>
                <option value="chosen">The targets marked as held out</option>
                <option value="leave-one-out">Leave-one-out</option>
                <option value="none">None</option>
              </select>
            </label>
            <label className="lab-field">
              <span className="lab-field-label">Starts</span>
              <input
                type="number"
                min={1}
                max={LIMITS.starts}
                value={form.starts}
                onChange={(e) => set({starts: Math.round(Number(e.target.value))})}
              />
            </label>
            <label className="lab-field">
              <span className="lab-field-label">Seed of the starts</span>
              <input
                type="number"
                min={0}
                value={form.fitSeed}
                onChange={(e) => set({fitSeed: Math.round(Number(e.target.value))})}
              />
            </label>
            <label className="lab-field">
              <span className="lab-field-label">Workers</span>
              <select value={form.workers} onChange={(e) => set({workers: Number(e.target.value)})}>
                {[1, 2, 3, 4].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label className="check-row">
            <input
              type="checkbox"
              checked={form.wiring}
              onChange={(e) => set({wiring: e.target.checked})}
            />
            <span>
              <strong>The wiring test.</strong> Fit the same targets on shuffled copies of the
              brain, the same way, and see whether the measured wiring fits better.
            </span>
          </label>
          {form.wiring && (
            <div className="fit-wiring-choice">
              <ul className="family-list">
                {FIT_FAMILIES.map((f) => (
                  <li key={f}>
                    <label className="check-row">
                      <input
                        type="checkbox"
                        checked={form.families.includes(f)}
                        onChange={(e) =>
                          set({
                            families: e.target.checked
                              ? [...form.families, f]
                              : form.families.filter((x) => x !== f),
                          })
                        }
                      />
                      <span>{familyName(f)}</span>
                    </label>
                  </li>
                ))}
              </ul>
              <label className="lab-field">
                <span className="lab-field-label">Shuffles of each</span>
                <input
                  type="number"
                  min={1}
                  max={LIMITS.draws}
                  value={form.draws}
                  onChange={(e) => set({draws: Math.round(Number(e.target.value))})}
                />
              </label>
              {form.draws * form.families.length < 19 && (
                <p className="lab-hint">
                  Fewer than 19 shuffles cannot reach p ≤ 0.05, so the test can only say it cannot
                  tell.
                </p>
              )}
            </div>
          )}
          <details className="fit-more">
            <summary>Runs and budget</summary>
            <div className="form-grid">
              <label className="lab-field">
                <span className="lab-field-label">Run (ms)</span>
                <input
                  type="number"
                  min={1}
                  max={2000}
                  value={form.ms}
                  onChange={(e) => set({ms: Math.round(Number(e.target.value))})}
                />
              </label>
              <label className="lab-field">
                <span className="lab-field-label">Averaged (ms)</span>
                <input
                  type="number"
                  min={0}
                  value={form.averageMs}
                  onChange={(e) => set({averageMs: Math.round(Number(e.target.value))})}
                />
              </label>
              <label className="lab-field">
                <span className="lab-field-label">Evaluations per start</span>
                <input
                  type="number"
                  min={10}
                  max={1000}
                  placeholder="Automatic"
                  value={form.evaluations}
                  onChange={(e) => set({evaluations: e.target.value})}
                />
              </label>
            </div>
            <label className="lab-field">
              <span className="lab-field-label">What the fit is for, in a sentence</span>
              <input
                value={form.note}
                maxLength={300}
                placeholder="Optional, kept with the fit"
                onChange={(e) => set({note: e.target.value})}
              />
            </label>
          </details>
          <p className="lab-hint">
            {fits.toLocaleString('en-GB')} {fits === 1 ? 'fit' : 'fits'} of {form.starts}{' '}
            {form.starts === 1 ? 'start' : 'starts'} each. The server refuses a request that could
            run for more than about half an hour, and says what to lower.
          </p>
        </fieldset>

        {touched && problem && <p className="lab-note error">{problem}</p>}
        {run.error && (
          <p className="lab-note error" role="alert">
            {run.error}
          </p>
        )}
        <div className="form-actions">
          <button type="submit" className="primary-button" disabled={busy || !form.circuit}>
            Fit the brain <ArrowRight size={14} aria-hidden />
          </button>
        </div>
      </form>

      <section className="fit-answer" aria-label="The answer" aria-live="polite">
        {run.job && run.job.status !== 'done' && <JobProgress job={run.job} cancel={cancelJob} />}
        {run.readError && <p className="lab-note error">{run.readError}</p>}
        {run.detail && result ? (
          <FitAnswer
            result={result}
            reportId={run.detail.id}
            downloads={run.detail.downloads}
            saved={() => setReload((n) => n + 1)}
          />
        ) : run.detail ? (
          <p className="lab-note">This report cannot be drawn here. Open it in Reports.</p>
        ) : (
          !run.job && (
            <div className="lab-empty quiet">
              <p className="lab-empty-title">The fit appears here.</p>
              <p>
                It says how far the fit got on the targets it saw, how well that holds on targets it
                did not see, which settings the targets pin down and which they do not see at all,
                and whether the measured wiring fits better than shuffled wiring fitted the same
                way.
              </p>
            </div>
          )
        )}
      </section>
    </div>
  );
}

// ---- One target, in its row of the table ----------------------------------------------------------

function PartField({
  circuit,
  value,
  onChange,
  label,
}: {
  circuit: string;
  value: PartRow;
  onChange: (value: PartRow) => void;
  label: string;
}) {
  const pooled = value.types.length > 1 || !!value.name;
  return (
    <span className="fit-part">
      {pooled ? (
        <span className="fit-pooled">
          <span title={value.types.join(', ')}>
            {value.name || `${value.types.length} parts`}{' '}
            <small>
              {value.types.length} {value.types.length === 1 ? 'part' : 'parts'}, pooled
            </small>
          </span>
          <button type="button" aria-label={`Clear ${label}`} onClick={() => onChange(part())}>
            <X size={12} aria-hidden />
          </button>
        </span>
      ) : (
        <CellTypeField
          circuit={circuit}
          value={value.types[0] ?? ''}
          label={label}
          hideLabel
          onChange={(v) => onChange({...value, types: v ? [v] : []})}
        />
      )}
      <select
        aria-label={`Side of ${label.toLowerCase()}`}
        value={value.side}
        onChange={(e) => onChange({...value, side: e.target.value as Side})}
      >
        {SIDES.map((s) => (
          <option key={s} value={s}>
            {SIDE_WORDS[s]}
          </option>
        ))}
      </select>
      <SetChooser
        circuit={circuit}
        label={`Use a set for ${label.toLowerCase()}`}
        onChoose={(parts, name) => {
          onChange({types: parts.slice(0, 64), name: name.replace(/^the /, ''), side: value.side});
          return `${label} is ${name}, ${parts.length} parts pooled.`;
        }}
      />
    </span>
  );
}

function TargetEditor({
  index,
  target: t,
  circuit,
  change,
  remove,
}: {
  index: number;
  target: TargetRow;
  circuit: string;
  change: (c: Partial<TargetRow>) => void;
  remove: () => void;
}) {
  const n = index + 1;
  const drive = t.drive[0] ?? {cell_type: '', side: 'both' as Side, value: 0.5};
  return (
    <li className="fit-target" data-held={t.heldOut ? '' : undefined}>
      <span className="fit-target-no">
        <span>{n}</span>
        <label className="check-row fit-held">
          <input
            type="checkbox"
            checked={t.heldOut}
            onChange={(e) => change({heldOut: e.target.checked})}
          />
          <span>held out</span>
        </label>
      </span>
      <span className="fit-cell">
        <span className="fit-cell-label">Drive</span>
        <span className="fit-inline">
          <CellTypeField
            circuit={circuit}
            value={drive.cell_type}
            label={`Target ${n} drive`}
            hideLabel
            placeholder="Nothing driven"
            onChange={(v) =>
              change({
                drive:
                  v || t.drive.length > 1 ? [{...drive, cell_type: v}, ...t.drive.slice(1)] : [],
              })
            }
          />
          <input
            type="number"
            aria-label={`Target ${n} drive value, 0 to 1`}
            min={0}
            max={1}
            step={0.05}
            value={drive.value}
            onChange={(e) =>
              change({drive: [{...drive, value: Number(e.target.value)}, ...t.drive.slice(1)]})
            }
          />
        </span>
        {t.drive.length > 1 && (
          <small className="fit-more-drive">and {t.drive.length - 1} more driven</small>
        )}
        <span className="fit-cell-label">Change</span>
        <span className="fit-inline">
          <select
            aria-label={`Target ${n} change`}
            value={t.change.mode}
            onChange={(e) =>
              change({
                change:
                  e.target.value === 'none'
                    ? noChange()
                    : {
                        ...t.change,
                        mode: e.target.value as Mode,
                        value:
                          e.target.value === 'scale'
                            ? 0.5
                            : e.target.value === 'activate'
                              ? 0.5
                              : 0,
                      },
                ...(e.target.value === 'none' && t.compare === 'unmanipulated'
                  ? {compare: 'part'}
                  : {}),
              })
            }
          >
            {MODES.map((m) => (
              <option key={m} value={m}>
                {MODE_WORDS[m]}
              </option>
            ))}
          </select>
          {t.change.mode !== 'none' && (
            <CellTypeField
              circuit={circuit}
              value={t.change.name}
              label={`Target ${n} changed cell type`}
              hideLabel
              onChange={(v) => change({change: {...t.change, name: v}})}
            />
          )}
          {(t.change.mode === 'scale' || t.change.mode === 'activate') && (
            <input
              type="number"
              aria-label={`Target ${n} change value`}
              min={0}
              max={t.change.mode === 'scale' ? 2 : 1}
              step={0.05}
              value={t.change.value}
              onChange={(e) => change({change: {...t.change, value: Number(e.target.value)}})}
            />
          )}
        </span>
      </span>
      <span className="fit-cell">
        <span className="fit-cell-label">Measure</span>
        <PartField
          circuit={circuit}
          value={t.measure}
          label={`Target ${n} measure`}
          onChange={(measure) => change({measure})}
        />
      </span>
      <span className="fit-cell">
        <span className="fit-cell-label">Want</span>
        <span className="fit-inline">
          <select
            aria-label={`Target ${n} relation`}
            value={t.relation}
            onChange={(e) => change({relation: e.target.value as Relation})}
          >
            <option value="equals">to equal</option>
            <option value="above">to be above</option>
            <option value="below">to be below</option>
          </select>
          {t.relation === 'equals' ? (
            <input
              type="number"
              aria-label={`Target ${n} wanted value`}
              min={0}
              max={2}
              step={0.01}
              value={t.value}
              onChange={(e) => change({value: Number(e.target.value)})}
            />
          ) : (
            <select
              aria-label={`Target ${n} compared with`}
              value={t.compare}
              onChange={(e) => change({compare: e.target.value as TargetRow['compare']})}
            >
              <option value="part">another part</option>
              <option value="unmanipulated" disabled={t.change.mode === 'none'}>
                itself without the change
              </option>
            </select>
          )}
        </span>
        {t.relation !== 'equals' && t.compare === 'part' && (
          <PartField
            circuit={circuit}
            value={t.other}
            label={`Target ${n} compared part`}
            onChange={(other) => change({other})}
          />
        )}
        {t.relation !== 'equals' && (
          <label className="fit-inline fit-margin">
            <span>by at least</span>
            <input
              type="number"
              aria-label={`Target ${n} margin`}
              min={0}
              max={1}
              step={0.005}
              value={t.margin}
              onChange={(e) => change({margin: Number(e.target.value)})}
            />
          </label>
        )}
      </span>
      <span className="fit-cell">
        <span className="fit-cell-label">Source</span>
        <input
          aria-label={`Target ${n} name`}
          placeholder="A short name"
          maxLength={120}
          value={t.label}
          onChange={(e) => change({label: e.target.value})}
        />
        <textarea
          aria-label={`Target ${n} source`}
          placeholder="A citation with its DOI, or a note"
          maxLength={300}
          rows={2}
          value={t.source}
          onChange={(e) => change({source: e.target.value})}
        />
      </span>
      <button
        type="button"
        className="icon-button fit-remove"
        aria-label={`Remove target ${n}`}
        onClick={remove}
      >
        <X size={14} aria-hidden />
      </button>
    </li>
  );
}

// ---- The answer ---------------------------------------------------------------------------------

function FitAnswer({
  result,
  reportId,
  downloads,
  saved,
}: {
  result: FitResult;
  reportId: string;
  downloads: Record<string, string>;
  saved: () => void;
}) {
  const [name, setName] = useState(() => fitName(`${result.circuit}-fit`));
  const [replace, setReplace] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState<EditSaved | null>(null);
  useEffect(() => {
    setDone(null);
    setError('');
  }, [reportId]);
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setSending(true);
    setError('');
    const r = await request<EditSaved>('POST', '/api/fits', {report: reportId, name, replace});
    setSending(false);
    if (!r.ok) {
      setError(r.error);
      return;
    }
    setDone(r.data);
    saved();
  };
  const nothingPinned = result.settings.every((s) => s.verdict !== 'pinned');
  return (
    <>
      <SectionHead label={`${result.circuit} · a fit`} title="How well it fits">
        {result.note && <p className="lab-hint">{result.note}</p>}
      </SectionHead>
      {result.warnings.length > 0 && (
        <ul className="fit-warnings" aria-label="Warnings">
          {result.warnings.map((w, i) => (
            <li key={i} className={i === 0 ? 'first' : undefined}>
              {w}
            </li>
          ))}
        </ul>
      )}
      <section className="fit-section" aria-labelledby="fit-targets">
        <h3 id="fit-targets">The targets</h3>
        <FitTargetsFigure result={result} />
      </section>
      <section className="fit-section" aria-labelledby="fit-errors">
        <h3 id="fit-errors">The error, before and after</h3>
        <FitErrorsFigure result={result} />
      </section>
      <section className="fit-section" aria-labelledby="fit-settings">
        <h3 id="fit-settings">The settings</h3>
        <FitSettingsFigure result={result} />
      </section>
      <section className="fit-section" aria-labelledby="fit-wiring">
        <h3 id="fit-wiring">The wiring test</h3>
        {result.wiring_test ? (
          <FitWiringFigure result={result} />
        ) : (
          <p className="lab-hint">
            No wiring test was asked for, so nothing here says whether this brain’s wiring fits
            these targets better than shuffled wiring would.
          </p>
        )}
      </section>
      <p className="fit-not-fitted">{result.not_fitted}</p>
      <Labels labels={result.labels} />
      <Downloads downloads={downloads} label="the fit" />

      <form className="fit-save" onSubmit={save} aria-label="Save the fitted brain">
        <h3>Save it as a fitted brain</h3>
        <p className="lab-hint">
          A copy of {result.circuit} with the fitted signs set, its title saying it is fitted and
          not measured, and the targets, sources, errors and wiring test in its record. Its gains
          and multipliers go with it, so Open loop can run it as fitted in one choice.
          {nothingPinned ? ' No setting is pinned down, so the copy would record a guess.' : ''}
        </p>
        <label className="lab-field fit-name-field">
          <span className="lab-field-label">Name</span>
          <span className="fit-name-input">
            <span aria-hidden>edit-fit-</span>
            <input
              value={name}
              maxLength={54}
              required
              pattern="[a-z0-9][a-z0-9_-]*"
              onChange={(e) => setName(fitName(e.target.value))}
            />
          </span>
        </label>
        <label className="check-row">
          <input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} />
          <span>Replace an earlier fitted brain of this name</span>
        </label>
        {error && (
          <p className="lab-note error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          <button type="submit" className="secondary-button" disabled={sending || !name}>
            Save the fitted brain
          </button>
        </div>
        {done && (
          <div className="fit-saved" role="status">
            <p>
              Saved <code>{done.name}</code>. {done.title}
            </p>
            <p className="lab-links">
              <a href={routeHash('openloop', {circuit: done.name, fitted: '1'})}>
                Run an experiment on it, as fitted <ArrowRight size={13} aria-hidden />
              </a>
            </p>
          </div>
        )}
      </form>
      <p className="lab-links">
        <a href={routeHash('reports', {id: reportId})}>
          Open it in Reports <ArrowRight size={13} aria-hidden />
        </a>
      </p>
    </>
  );
}
