import {useEffect, useState} from 'react';
import {request} from '../api';
import type {
  Notebook,
  ReportDetail,
  ReportPage,
  RunPage,
  ReportItem,
  Measurement,
  Observation,
} from '../api.gen';
import {routeHash} from '../route';
import {isTrace, traceProblem, type TraceResult} from './trace';
import {
  commandTitle,
  familyName,
  isNulls,
  isOpenLoop,
  manipulationWords,
  num,
  signed,
  when,
  type ScanResult,
} from './lab';
import {NullsFigure, OpenLoopFigure, ScanFigure, driveLine} from './figures';
import {GainsFigure} from './GainsFigure';
import {isGains} from './gains';
import {useDrawCsv} from './ReportView';
import './notebook.css';

type Entry = {id: string; question: string; revision: number};
type Saved = {book: Notebook; saved: string; analysis: Analysis | null};
type Row = {
  report_id: string;
  cell_type: string;
  circuit: string;
  side: string;
  start_ms: number;
  end_ms: number;
  units: string;
  baseline: number;
  manipulated: number;
  change: number;
  percent: number | null;
  peak: number;
  peak_ms: number | null;
  latency_ms: number | null;
  recovery_ms: number | null;
  integral: number;
  t_ms?: number[];
  baseline_series?: number[];
  series?: number[];
  validation?: {source: string; bias: number; rmse: number; n: number; held_out_by_user: boolean};
};
type Analysis = {
  rows: Row[];
  changed: string[];
  parameters: Record<string, unknown[]>;
  differences: Record<string, unknown[]>;
  direction: string;
  effect_range: number[];
  seed_mean_95: number[] | null;
  note: string;
};
const storage = 'digitalfly.study.draft.1';
function draft(): Notebook {
  try {
    const raw = JSON.parse(sessionStorage.getItem(storage) ?? 'null');
    if (typeof raw?.question === 'string' && Array.isArray(raw.reports)) return raw;
  } catch {}
  return {question: '', reports: []};
}
// The notebook opened or saved last in this browser, offered to a report that arrives in another tab.
const lastStorage = 'digitalfly.study.last';
function lastUsed(): string | null {
  try {
    return localStorage.getItem(lastStorage);
  } catch {
    return null;
  }
}
function remember(id: string | null | undefined) {
  try {
    if (id) localStorage.setItem(lastStorage, id);
  } catch {}
}
const FULL = 'A notebook holds up to 24 reports and runs.';
const quoted = (question: string) =>
  '“' + (question.length > 60 ? question.slice(0, 57).trimEnd() + '…' : question) + '”';
// A report brought here by "Add to notebook": whether the notebook had it already, whether there was
// other unsaved work then, and the draft as it was with the report added.
type Arrived = {id: string; already: boolean; clean: boolean; draft: string};
// Kept with the draft, so that the note and the choices it offers outlast a reload.
function keptArrival(): Arrived | null {
  try {
    const raw = JSON.parse(sessionStorage.getItem(storage + '.arrival') ?? 'null');
    return typeof raw?.id === 'string' && typeof raw.draft === 'string' ? raw : null;
  } catch {
    return null;
  }
}
const showTime = (n: number | null) => (n === null ? '—' : n + ' ms');

function Findings({result}: {result: Analysis}) {
  const high = Math.max(
    ...result.rows.map((r) => Math.max(...(r.series ?? []), ...(r.baseline_series ?? []))),
    1e-12,
  );
  return (
    <section className="findings" aria-label="Measured responses">
      <p className="lab-kicker">
        {result.rows.length > 1 ? 'Across reports · ' + result.direction : 'Measured response'}
      </p>
      {result.rows.length > 1 && (
        <>
          <p>
            Changes range from {signed(result.effect_range[0])} to {signed(result.effect_range[1])}.{' '}
            {result.seed_mean_95
              ? '95% interval for the mean across seeds, ' +
                result.seed_mean_95.map(num).join(' to ') +
                '.'
              : 'No seed interval for this selection.'}
          </p>
          <details>
            <summary>What changed · {result.changed.join(', ') || 'No design changes'}</summary>
            {Object.entries({...result.parameters, ...result.differences}).map(([k, v]) => (
              <p key={k}>
                <b>{k}</b> {v.map((x) => JSON.stringify(x)).join(' → ')}
              </p>
            ))}
          </details>
        </>
      )}
      <div className="book-figures">
        {result.rows.map((r, i) => {
          const points = (values: number[]) =>
            values
              .map((v, k) =>
                [
                  (400 * (r.t_ms![k] - r.start_ms)) / (r.end_ms - r.start_ms),
                  96 - (90 * v) / high,
                ].join(','),
              )
              .join(' ');
          return (
            <figure key={i}>
              <figcaption>
                <span className="lab-kicker">
                  {i + 1} · {r.circuit} · {r.side}
                </span>
                <h3 className="lab-title">{r.cell_type}</h3>
                <a href={routeHash('reports', {id: r.report_id})}>{r.report_id}</a>
              </figcaption>
              <p>
                {r.start_ms}–{r.end_ms} ms · {r.units}
              </p>
              {r.series && r.baseline_series && (
                <>
                  <svg
                    viewBox="0 0 400 100"
                    role="img"
                    aria-label={'Baseline versus changed response, shared range 0 to ' + num(high)}
                  >
                    <path
                      d="M0 96H400 M0 51H400 M0 6H400"
                      stroke="var(--line-strong)"
                      strokeWidth=".6"
                    />
                    <polyline
                      points={points(r.series)}
                      fill="none"
                      stroke="var(--signal)"
                      strokeWidth="2.5"
                    />
                    <polyline
                      points={points(r.baseline_series)}
                      fill="none"
                      stroke="currentColor"
                      strokeDasharray="5 4"
                      strokeWidth="1.6"
                    />
                  </svg>
                  <div className="book-line">
                    <span>┄ Baseline</span>
                    <span style={{color: 'var(--signal)'}}>━ Intervention</span>
                    <span>0–{num(high)}</span>
                  </div>
                </>
              )}
              <dl>
                {[
                  ['Mean without', num(r.baseline)],
                  ['Mean with', num(r.manipulated)],
                  [
                    'Mean difference',
                    signed(r.change) + (r.percent == null ? '' : ' (' + signed(r.percent) + '%)'),
                  ],
                  [
                    'Signed peak',
                    signed(r.peak) + (r.peak_ms == null ? '' : ' at ' + showTime(r.peak_ms)),
                  ],
                  ['Latency', showTime(r.latency_ms)],
                  ['Recovery after window', showTime(r.recovery_ms)],
                  ['Integral', signed(r.integral) + ' × ms'],
                ].map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>{v}</dd>
                  </div>
                ))}
              </dl>
              {r.validation && (
                <p className="lab-note">
                  {r.validation.source} ·{' '}
                  {r.validation.held_out_by_user ? 'Marked held out' : 'Exploratory'} ·{' '}
                  {r.validation.n} samples. RMSE {num(r.validation.rmse)}, bias{' '}
                  {signed(r.validation.bias)}.
                </p>
              )}
            </figure>
          );
        })}
      </div>
      <p className="lab-hint">
        Means use the sample at the end of each interval. Latency is time from the start of the
        window to 10% of the largest absolute change. Recovery requires staying within 10% through
        the remaining trace. A dash means unavailable.
      </p>
      <p className="lab-note">{result.note}</p>
    </section>
  );
}

function ObservationFields({
  item,
  change,
  units,
}: {
  item: Measurement;
  change: (m: Measurement) => void;
  units: string;
}) {
  const obs = item.observation;
  const [csv, setCsv] = useState(
    () => obs?.times.map((t, i) => t + ', ' + obs.values[i]).join('\n') ?? '',
  );
  const update = (patch: Partial<Observation>) =>
    change({...item, observation: {source: '', times: [], values: [], units, ...obs, ...patch}});
  return (
    <details>
      <summary>
        {obs ? 'Observation · ' + (obs.source || 'Add a source') : 'Compare with a recording'}
      </summary>
      <label className="lab-field">
        Source and calibration
        <input
          value={obs?.source ?? ''}
          maxLength={210}
          onChange={(e) => update({source: e.target.value})}
        />
      </label>
      <div className="book-line">
        <label className="lab-field">
          Signal
          <select
            value={obs?.series ?? 'change'}
            onChange={(e) => update({series: e.target.value as Observation['series']})}
          >
            <option value="change">Difference</option>
            <option value="baseline">Baseline</option>
            <option value="manipulated">With intervention</option>
          </select>
        </label>
        <label className="lab-field">
          Recording units
          <input value={obs?.units ?? units} onChange={(e) => update({units: e.target.value})} />
        </label>
      </div>
      <label className="lab-field">
        Time in ms, value · one pair per line
        <textarea
          rows={4}
          value={csv}
          onChange={(e) => {
            const text = e.target.value;
            setCsv(text);
            const pairs = text
              .trim()
              .split(/\r?\n/)
              .map((s) => s.trim().split(/\s*,\s*|\s+/));
            const valid = pairs.every(
              (p) => p.length === 2 && p.every((n) => n !== '' && Number.isFinite(Number(n))),
            );
            update({
              times: valid ? pairs.map((p) => Number(p[0])) : [],
              values: valid ? pairs.map((p) => Number(p[1])) : [],
            });
          }}
        />
      </label>
      <p className="lab-hint">
        Use an independently calibrated series in {units}. Predictions are interpolated at
        observation times. The app cannot verify calibration or independence.
      </p>
      {obs && (
        <>
          <label className="check-row">
            <input
              type="checkbox"
              checked={obs.held_out ?? false}
              onChange={(e) => update({held_out: e.target.checked})}
            />
            Kept separate from fitting
          </label>
          <button
            className="secondary-button"
            onClick={() => {
              setCsv('');
              change({...item, observation: null});
            }}
          >
            Clear observation
          </button>
        </>
      )}
    </details>
  );
}

type Evidence = {
  ids: string[];
  kinds: string[];
  results: (string | null)[];
  changed: Record<string, unknown[]>;
  outcomes: Record<string, unknown[]>;
  note: string;
};
// What the reports call their settings, as a reader would.
const SETTING_WORDS: Record<string, string> = {
  average_ms: 'Averaged over the last, ms',
  circuit: 'Brain',
  drive: 'Driven',
  events: 'Switches',
  families: 'Kinds of shuffle',
  initial_config: 'Starting configuration',
  interventions: 'Changed',
  modes: 'Scoring',
  ms: 'Run, ms',
};
const settingName = (key: string) => {
  const words = SETTING_WORDS[key] ?? key.replaceAll('_', ' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
};
// A setting's or an outcome's value in words where it is one the app has words for.
function EvidenceValue({name, value}: {name: string; value: unknown}) {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'number') return num(value);
  if (typeof value === 'string') return value;
  if (Array.isArray(value)) {
    if (!value.length) return 'None';
    if (name === 'drive') return driveLine(value);
    if (name === 'interventions')
      return value.map((m) => `${m.cell_type} ${manipulationWords(m)}`).join(', ');
    if (name === 'events') return value.map((e) => `${e.text} at ${e.at_ms} ms`).join(', ');
    if (value.every((v) => typeof v === 'string'))
      return value.map((v) => (name === 'families' ? familyName(v) : v)).join(', ');
  }
  return (
    <details>
      <summary>Details</summary>
      {JSON.stringify(value)}
    </details>
  );
}
function EvidenceTable({ids}: {ids: string[]}) {
  const [view, setView] = useState<Evidence | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function load() {
    setBusy(true);
    setError('');
    const r = await request<Evidence>('POST', '/api/studies/evidence', {reports: ids});
    if (r.ok) setView(r.data);
    else {
      setView(null);
      setError(r.error);
    }
    setBusy(false);
  }
  return (
    <section>
      <button
        type="button"
        className="secondary-button"
        disabled={busy}
        onClick={() => void load()}
      >
        Compare report settings and outcomes
      </button>
      {error && (
        <p className="lab-note error" role="alert">
          {error}
        </p>
      )}
      {view && (
        <>
          <p className="lab-note">{view.note}</p>
          <div className="lab-table-wrap" role="region" tabIndex={0} aria-label="Evidence table">
            <table className="evidence-table">
              <thead>
                <tr>
                  <th>Setting or outcome</th>
                  {view.ids.map((id, i) => (
                    <th key={id}>
                      {id.startsWith('run:') ? 'Walking run' : commandTitle(view.kinds[i])}
                      <small>{id}</small>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {view.results.some(Boolean) && (
                  <tr className="evidence-result">
                    <th scope="row">Result</th>
                    {view.results.map((line, i) => (
                      <td key={i}>{line ?? '—'}</td>
                    ))}
                  </tr>
                )}
                {Object.entries({...view.changed, ...view.outcomes}).map(([k, v]) => (
                  <tr key={k}>
                    <th scope="row">{settingName(k)}</th>
                    {v.map((x, i) => (
                      <td key={i}>
                        <EvidenceValue name={k} value={x} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!Object.keys(view.changed).length && !Object.keys(view.outcomes).length && (
            <p>
              No differing settings or supported measures. Open the individual reports for the full
              evidence.
            </p>
          )}
        </>
      )}
    </section>
  );
}

function RunAttachment({id, remove}: {id: string; remove: () => void}) {
  return (
    <section className="attachment">
      <div className="book-line">
        <span>Walking run · {id.slice(4)}</span>
        <button className="secondary-button" onClick={remove}>
          Detach
        </button>
      </div>
      <a href={'/api/exports/' + encodeURIComponent(id.slice(4)) + '.zip'} download>
        Download run ZIP
      </a>
    </section>
  );
}

// The report's own drawing, without the words the notebook already gives. A run over time is drawn
// once it is measured, and other kinds open in Reports.
function AttachmentFigure({report}: {report: ReportDetail}) {
  const s = report.summary as unknown;
  const csv = useDrawCsv(report);
  if (isOpenLoop(s)) return <OpenLoopFigure result={s} brief />;
  if (isGains(s)) return <GainsFigure result={s} brief />;
  if (isNulls(s)) return <NullsFigure result={s} csv={csv} circuit={report.circuit} brief />;
  if (report.command === 'open-loop-scan' && Array.isArray(report.summary?.rows))
    return <ScanFigure result={s as ScanResult} brief />;
  return null;
}

function Attachment({
  id,
  item,
  change,
  remove,
  period,
}: {
  id: string;
  item?: Measurement;
  change: (m?: Measurement) => void;
  remove: () => void;
  period: (a: number, z: number) => void;
}) {
  const [report, setReport] = useState<ReportDetail | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    void request<ReportDetail>('GET', '/api/reports/' + encodeURIComponent(id)).then((r) => {
      if (active) {
        if (r.ok) setReport(r.data);
        else setError(r.error);
      }
    });
    return () => {
      active = false;
    };
  }, [id]);
  const s = report?.summary;
  const t: TraceResult | null = isTrace(s) && !traceProblem(s) ? s : null;
  const times = t
    ? [...new Set([0, ...t.events.map((e) => e.at_ms), t.ms])].sort((a, b) => a - b)
    : [];
  return (
    <section className="attachment">
      <div className="attachment-head">
        <p className="lab-kicker">
          {report ? (
            <>
              {commandTitle(report.command)} · {report.circuit ?? report.model}
            </>
          ) : (
            'Report'
          )}
        </p>
        <button className="secondary-button" onClick={remove}>
          Detach
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {report?.result && <p className="attachment-result">{report.result}</p>}
      {report && <AttachmentFigure report={report} />}
      <p className="attachment-source">
        {report && <span>{when(report.created)}</span>}
        <a href={routeHash('reports', {id})}>{id}</a>
      </p>
      {isTrace(s) && !t && <p className="lab-note">{traceProblem(s)}</p>}
      {t && (
        <>
          <label className="check-row">
            <input
              type="checkbox"
              checked={!!item}
              onChange={(e) =>
                change(
                  e.target.checked
                    ? {report_id: id, cell_type: t.trace.parts[0].cell_type}
                    : undefined,
                )
              }
            />
            Measure this trace
          </label>
          {item && (
            <>
              <div className="book-line">
                <label className="lab-field">
                  Measured part
                  <select
                    value={item.cell_type}
                    onChange={(e) => change({...item, cell_type: e.target.value, side: 'both'})}
                  >
                    {t.trace.parts.map((p) => (
                      <option key={p.cell_type}>{p.cell_type}</option>
                    ))}
                  </select>
                </label>
                <label className="lab-field">
                  Side
                  <select
                    value={item.side ?? 'both'}
                    onChange={(e) => change({...item, side: e.target.value as Measurement['side']})}
                  >
                    {['both', 'left', 'right'].map((v) => (
                      <option key={v}>{v}</option>
                    ))}
                  </select>
                </label>
              </div>
              <p className="lab-hint">
                0–{t.ms} ms · every {t.record_every_ms} ms · {t.units}. Apply a window to all
                selected traces.
              </p>
              <div className="book-line">
                {times.slice(1).map((end, i) => (
                  <button
                    key={end}
                    className="secondary-button"
                    onClick={() => period(times[i], end)}
                  >
                    {times[i]}–{end} ms
                  </button>
                ))}
                {t.average_ms < t.ms && (
                  <button
                    className="secondary-button"
                    onClick={() => period(t.ms - t.average_ms, t.ms)}
                  >
                    Final {t.average_ms} ms
                  </button>
                )}
              </div>
              {t.labels?.uncertainty && <p className="lab-note">{t.labels.uncertainty}</p>}
              {t.labels?.probe && <p className="lab-note">{t.labels.probe}</p>}
              <ObservationFields item={item} change={change} units={t.units} />
            </>
          )}
        </>
      )}
    </section>
  );
}

export function NotebookPage({
  attach,
  focus = null,
}: {
  attach: string | null;
  // A saved notebook to open, from a link.
  focus?: string | null;
}) {
  const [book, setBook] = useState<Notebook>(draft);
  const [runs, setRuns] = useState<RunPage['runs']>([]);
  const [items, setItems] = useState<ReportItem[]>([]);
  const [list, setList] = useState<Entry[]>([]);
  const [result, setResult] = useState<Analysis | null>(null);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(() => {
    try {
      return !!sessionStorage.getItem(storage + '.dirty');
    } catch {
      return false;
    }
  });
  const [arrival, setArrival] = useState<Arrived | null>(keptArrival);
  const ids = book.reports ?? [],
    measures = book.comparison?.measurements ?? [];
  const arrived = arrival && ids.includes(arrival.id) ? arrival : null;
  const refresh = async () => {
    const [a, b, c] = await Promise.all([
      request<{notebooks: Entry[]}>('GET', '/api/notebooks'),
      request<ReportPage>('GET', '/api/reports?limit=200'),
      request<RunPage>('GET', '/api/runs?limit=100'),
    ]);
    if (c.ok) setRuns(c.data.runs);
    else setError(c.error);
    if (a.ok) setList(a.data.notebooks);
    else setError(a.error);
    if (b.ok) setItems(b.data.reports);
    else setError(b.error);
  };
  useEffect(() => {
    void refresh();
  }, []);
  useEffect(() => {
    try {
      sessionStorage.setItem(storage, JSON.stringify(book));
      sessionStorage.setItem(storage + '.dirty', dirty ? '1' : '');
      sessionStorage.setItem(storage + '.arrival', JSON.stringify(arrival));
    } catch {}
  }, [book, dirty, arrival]);
  const update = (patch: Partial<Notebook>) => {
    setBook((b) => ({...b, ...patch}));
    setDirty(true);
    setError('');
    setMessage('');
    if ('comparison' in patch || 'reports' in patch) setResult(null);
  };
  const add = (id: string) => {
    if (id && !ids.includes(id)) {
      if (ids.length >= 24) return setError(FULL);
      update({reports: [...ids, id]});
    }
  };
  // Opens a notebook with an arriving report in it, or leaves everything as it is when it is full.
  const arrive = (target: Notebook, analysis: Analysis | null, id: string, clean: boolean) => {
    const had = target.reports ?? [];
    const already = had.includes(id);
    if (!already && had.length >= 24) {
      setError(FULL);
      return false;
    }
    const next = already ? target : {...target, reports: [...had, id]};
    setBook(next);
    setResult(already ? analysis : null);
    setDirty(!clean || !already);
    setArrival({id, already, clean, draft: JSON.stringify(next)});
    return true;
  };
  useEffect(() => {
    if (attach) {
      arrive(book, result, attach, !dirty);
      history.replaceState(history.state, '', routeHash('notebook'));
    }
  }, [attach]);
  const comparison = (m: Measurement[]) =>
    m.length ? {...book.comparison, measurements: m} : null;
  const period = (a: number, z: number | null) =>
    update({comparison: comparison(measures.map((m) => ({...m, start_ms: a, end_ms: z})))});
  const open = async (id: string, rev?: number) => {
    // A report that has just arrived goes along to another notebook. It is no reason to ask by itself.
    const carried = arrived && !(id && id === book.id) ? arrived : null;
    const untouched = carried?.clean && JSON.stringify(book) === carried.draft;
    const question = carried
      ? 'Leave this draft and discard its other unsaved changes? The new report comes along.'
      : 'Leave this draft and discard unsaved changes?';
    if (dirty && !untouched && !window.confirm(question)) return;
    setError('');
    setMessage('');
    setBusy(true);
    const show = (next: Notebook, analysis: Analysis | null) => {
      if (carried) return arrive(next, analysis, carried.id, true);
      setBook(next);
      setResult(analysis);
      setDirty(false);
      setArrival(null);
      return true;
    };
    if (!id) show({question: '', reports: []}, null);
    else {
      const r = await request<Saved>(
        'GET',
        '/api/notebooks/' + id + (rev ? '?revision=' + rev : ''),
      );
      if (!r.ok) setError(r.error);
      else if (show(r.data.book, r.data.analysis)) {
        remember(r.data.book.id);
        setMessage('Opened revision ' + r.data.book.revision);
      }
    }
    setBusy(false);
  };
  useEffect(() => {
    if (!focus) return;
    if (focus !== book.id) void open(focus);
    history.replaceState(history.state, '', routeHash('notebook'));
  }, [focus]);
  const submit = async (save: boolean, copy = false) => {
    setBusy(true);
    setError('');
    setMessage('');
    if (save) {
      const r = await request<Saved>(
        'POST',
        '/api/notebooks',
        copy ? {...book, id: null, revision: 0} : book,
      );
      if (r.ok) {
        setBook(r.data.book);
        setDirty(false);
        setArrival(null);
        remember(r.data.book.id);
        setResult(r.data.analysis);
        setMessage('Saved revision ' + r.data.book.revision);
        void refresh();
      } else setError(r.error);
    } else {
      const r = await request<Analysis>('POST', '/api/studies/compare', book.comparison);
      if (r.ok) setResult(r.data);
      else {
        setResult(null);
        setError(r.error);
      }
    }
    setBusy(false);
  };
  const notes = (
    key: 'hypothesis' | 'prediction' | 'controls' | 'evidence' | 'conclusion' | 'unresolved',
    label: string,
  ) => (
    <label className="lab-field">
      <span className="lab-field-label">{label}</span>
      <textarea
        rows={2}
        maxLength={5000}
        value={book[key] ?? ''}
        onChange={(e) => update({[key]: e.target.value})}
      />
    </label>
  );
  const latest = list.find((e) => e.id === book.id)?.revision ?? book.revision ?? 0;
  const last = list.find((e) => e.id === lastUsed()) ?? list[0];
  return (
    <div className="lab-page study-page">
      <fieldset disabled={busy}>
        <div className="book-line book-tools">
          <select
            aria-label="Open notebook"
            value={book.id ?? ''}
            onChange={(e) => void open(e.target.value)}
          >
            <option value="">New investigation</option>
            {list.map((e) => (
              <option value={e.id} key={e.id}>
                {e.question}
              </option>
            ))}
          </select>
          <button className="secondary-button" onClick={() => void open('')}>
            New
          </button>
          <button className="secondary-button" onClick={() => void refresh()}>
            Refresh list
          </button>
          {book.id && (
            <>
              <button className="secondary-button" onClick={() => void open(book.id!)}>
                Reopen latest
              </button>
              <label>
                Revision{' '}
                <select
                  aria-label="Revision"
                  value={book.revision}
                  onChange={(e) => void open(book.id!, +e.target.value)}
                >
                  {Array.from({length: latest}, (_, i) => (
                    <option key={i}>{i + 1}</option>
                  ))}
                </select>
              </label>
            </>
          )}
        </div>
        {arrived && (
          <div className="book-line lab-note" role="group" aria-label="The report you added">
            <span role="status">
              {arrived.id.startsWith('run:') ? 'The run' : 'The report'}{' '}
              {arrived.already ? 'was already in ' : 'was added to '}
              {book.question.trim() ? quoted(book.question.trim()) : 'a new notebook'}.
              {!arrived.already && ' Save the notebook to keep it there.'}
            </span>
            {last && last.id !== book.id && (
              <button className="secondary-button" onClick={() => void open(last.id)}>
                Add it to {quoted(last.question)} instead
              </button>
            )}
            {(book.id || book.question.trim()) && (
              <button className="secondary-button" onClick={() => void open('')}>
                Start a new notebook with it
              </button>
            )}
          </div>
        )}
        <label className="lab-field">
          <span className="lab-kicker">Research question</span>
          <textarea
            className="book-question"
            placeholder="What would you like to find out?"
            rows={2}
            value={book.question}
            maxLength={500}
            onChange={(e) => update({question: e.target.value})}
          />
        </label>
        <div className="book-grid">
          <div className="book-notes">
            {notes('hypothesis', 'Hypothesis')}
            {notes('prediction', 'Predicted response')}
            {notes('controls', 'Controls and assumptions')}
          </div>
          <div>
            <p className="lab-kicker">Evidence from saved reports</p>
            <div className="book-line">
              <select aria-label="Attach a report" value="" onChange={(e) => add(e.target.value)}>
                <option value="">Choose a recent report or run…</option>
                {runs
                  .filter((r) => !ids.includes('run:' + r.key))
                  .map((r) => (
                    <option key={r.key} value={'run:' + r.key}>
                      Walk · {r.condition ?? r.config.neural_model} · {r.key}
                    </option>
                  ))}
                {items
                  .filter((t) => !ids.includes(t.id))
                  .map((t) => (
                    <option value={t.id} key={t.id}>
                      {t.circuit ?? t.model} · {commandTitle(t.command)} · {t.id}
                    </option>
                  ))}
              </select>
              <a href={routeHash('openloop')}>Run an experiment ↗</a>
              <a href={routeHash('reports')}>All reports ↗</a>
            </div>
            {ids.map((id) =>
              id.startsWith('run:') ? (
                <RunAttachment
                  key={id}
                  id={id}
                  remove={() => update({reports: ids.filter((k) => k !== id)})}
                />
              ) : (
                <Attachment
                  key={id + ':' + book.id + ':' + book.revision}
                  id={id}
                  item={measures.find((m) => m.report_id === id)}
                  period={period}
                  remove={() =>
                    update({
                      reports: ids.filter((k) => k !== id),
                      comparison: comparison(measures.filter((m) => m.report_id !== id)),
                    })
                  }
                  change={(m) =>
                    update({
                      comparison: comparison(
                        m
                          ? measures.some((x) => x.report_id === id)
                            ? measures.map((x) => (x.report_id === id ? m : x))
                            : [
                                ...measures,
                                {
                                  ...m,
                                  start_ms: measures[0]?.start_ms,
                                  end_ms: measures[0]?.end_ms,
                                },
                              ]
                          : measures.filter((x) => x.report_id !== id),
                      ),
                    })
                  }
                />
              ),
            )}
          </div>
        </div>
        {ids.length > 0 && <EvidenceTable key={JSON.stringify(ids)} ids={ids} />}
        {measures.length > 0 && (
          <>
            <div className="book-line">
              <label className="lab-field">
                From (ms)
                <input
                  type="number"
                  min={0}
                  value={measures[0].start_ms ?? 0}
                  onChange={(e) => period(+e.target.value, measures[0].end_ms ?? null)}
                />
              </label>
              <label className="lab-field">
                To (ms)
                <input
                  type="number"
                  min={1}
                  placeholder="End"
                  value={measures[0].end_ms ?? ''}
                  onChange={(e) =>
                    period(measures[0].start_ms ?? 0, e.target.value ? +e.target.value : null)
                  }
                />
              </label>
              <button className="primary-button" onClick={() => void submit(false)}>
                {measures.length === 1 ? 'Measure window' : 'Compare responses'}
              </button>
            </div>
            {measures.length > 1 && (
              <label className="lab-field">
                How do the selected parts correspond across brains?
                <input
                  value={book.comparison?.mapping ?? ''}
                  onChange={(e) =>
                    update({comparison: {measurements: measures, mapping: e.target.value}})
                  }
                />
              </label>
            )}
          </>
        )}
        {error && (
          <p className="lab-note error" role="alert">
            {error}
          </p>
        )}
        {result && <Findings result={result} />}
        <div className="book-grid">
          <div>{notes('evidence', 'Evidence for and against')}</div>
          <div>
            {notes('conclusion', 'Conclusion')}
            {notes('unresolved', 'Open questions')}
          </div>
        </div>
        <div className="book-line">
          <button
            className="primary-button"
            disabled={!book.question.trim() || (!!book.id && latest !== book.revision)}
            onClick={() => void submit(true)}
          >
            Save notebook
          </button>
          {book.id && (
            <button className="secondary-button" onClick={() => void submit(true, true)}>
              Save a copy
            </button>
          )}
          <span role="status">
            {busy ? 'Working…' : dirty ? 'Unsaved draft in this tab' : message}
          </span>
          {book.id && !dirty && (
            <a href={'/api/notebooks/' + book.id + '/export?revision=' + book.revision} download>
              Export study ↓
            </a>
          )}
        </div>
        <p className="lab-hint">
          Saved revisions stay on this computer. Exports include the linked JSON reports and run
          metadata, with local paths shortened. Download telemetry separately. Review notes and data
          licenses before sharing.
        </p>
      </fieldset>
    </div>
  );
}
