import {Fragment, useEffect, useId, useState, type ReactNode} from 'react';
import {ArrowRight, Download, Square} from 'lucide-react';
import type {CellTypePage} from '../api.gen';
import type {Job} from '../types';
import {request} from '../api';
import {jobActive} from '../jobs';
import {routeHash} from '../route';
import {FILE_WORDS, isOpenLoop, labelParts, lastWords} from './lab';
import {nullsFromResult} from './nulls';
import {parseMarkdown, type Inline} from './markdown';

// The pieces the experiment pages share: section heads, a job's progress, the honesty labels, a
// report's downloads, its Markdown, and the circuit and cell-type lists for the forms.

export function SectionHead({
  label,
  title,
  id,
  children,
}: {
  label: string;
  title: ReactNode;
  id?: string;
  children?: ReactNode;
}) {
  return (
    <header className="lab-head">
      <p className="lab-kicker">{label}</p>
      <h2 className="lab-title" id={id}>
        {title}
      </h2>
      {children}
    </header>
  );
}

// A job's progress: a line that fills as it goes (and breathes slowly while it cannot say how far
// it is), its state in a word, its last line of output, and a way to cancel it.
// Minutes and seconds since a time: "0:42", "12:05".
export function elapsed(since: string | null | undefined, now: number): string | null {
  const start = since ? Date.parse(since) : NaN;
  if (!Number.isFinite(start)) return null;
  const s = Math.max(0, Math.floor((now - start) / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

export function JobProgress({job, cancel}: {job: Job; cancel?: (id: string) => void}) {
  const active = jobActive(job);
  const share = job.progress ?? null;
  // A running job says how long it has run, every second, so a long one never looks stuck.
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (job.status !== 'running') return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [job.status]);
  const ran = job.status === 'running' ? elapsed(job.started, now) : null;
  const words =
    job.status === 'queued'
      ? 'Waiting for the job before it'
      : job.status === 'running'
        ? `Running${share !== null && share > 0 ? ` · ${Math.round(share * 100)}%` : ''}${ran ? ` · ${ran}` : ''}`
        : job.status === 'done'
          ? 'Done'
          : job.status === 'cancelled'
            ? 'Cancelled'
            : 'Failed';
  const line =
    job.status === 'failed' ? (job.error ?? lastWords(job.log_tail)) : lastWords(job.log_tail);
  return (
    <div className="lab-progress" data-status={job.status} role="status" aria-live="polite">
      <div className="lab-progress-top">
        <span className="lab-progress-state">{words}</span>
        {active && cancel && (
          <button
            type="button"
            className="text-button"
            onClick={() => cancel(job.id)}
            aria-label={`Cancel ${job.label}`}
          >
            <Square size={11} aria-hidden /> Cancel
          </button>
        )}
      </div>
      <div
        className="lab-progress-track"
        data-indeterminate={active && !(share && share > 0) ? '' : undefined}
        role="progressbar"
        aria-label={job.label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={share !== null ? Math.round(share * 100) : undefined}
      >
        <span style={{transform: `scaleX(${job.status === 'done' ? 1 : (share ?? 0)})`}} />
      </div>
      {line && (
        <p className={`lab-progress-line${job.status === 'failed' ? ' failed' : ''}`}>{line}</p>
      )}
    </div>
  );
}

// What every result is made of, said plainly: data-derived structure, assumed signs, engineered
// dynamics and input. These never hide behind a toggle.
export function Labels({labels, note}: {labels?: Record<string, string> | null; note?: string}) {
  const entries = Object.entries(labels ?? {}).filter(([k]) => k !== 'result');
  return (
    <div className="lab-labels">
      {entries.length > 0 && (
        <dl>
          {entries.map(([key, value]) => {
            const {tag, rest} = labelParts(value);
            return (
              <div key={key}>
                <dt>{key.replace(/_/g, ' ')}</dt>
                <dd>
                  {tag && (
                    <span className="lab-tag" data-kind={tag}>
                      {tag}
                    </span>
                  )}
                  {rest && <span>{rest}</span>}
                </dd>
              </div>
            );
          })}
        </dl>
      )}
      <p className="lab-caveat">
        <span aria-hidden>⁂</span> {note ?? 'Results describe this simulation, not the animal.'}
      </p>
    </div>
  );
}

// What to do with a finished report, in one row: the next test (an open-loop result against
// shuffled wiring), the notebook, and its files.
export function ReportActions({
  id,
  downloads,
  label,
  summary,
}: {
  id: string;
  downloads: Record<string, string>;
  label: string;
  summary: unknown;
}) {
  return (
    <div className="report-actions">
      {isOpenLoop(summary) && nullsFromResult(summary, id) && (
        <a className="primary-button" href={routeHash('nulls', {from: id})}>
          Test it against shuffled wiring <ArrowRight size={14} aria-hidden />
        </a>
      )}
      <a className="secondary-button" href={routeHash('notebook', {attach: id})}>
        Add to notebook
      </a>
      <Downloads downloads={downloads} label={label} />
    </div>
  );
}

export function Downloads({downloads, label}: {downloads: Record<string, string>; label: string}) {
  const kinds = Object.keys(downloads);
  if (!kinds.length) return null;
  return (
    <ul className="lab-downloads" aria-label={`Downloads of ${label}`}>
      {kinds.map((kind) => (
        <li key={kind}>
          <a href={downloads[kind]} download>
            <Download size={13} aria-hidden />
            {FILE_WORDS[kind] ?? kind}
          </a>
        </li>
      ))}
    </ul>
  );
}

function InlineText({parts}: {parts: Inline[]}) {
  return (
    <>
      {parts.map((p, i) =>
        p.code ? (
          <code key={i}>{p.text}</code>
        ) : p.strong ? (
          <strong key={i}>{p.text}</strong>
        ) : p.em ? (
          <em key={i}>{p.text}</em>
        ) : (
          <Fragment key={i}>{p.text}</Fragment>
        ),
      )}
    </>
  );
}

// A report's Markdown, as text: headings, paragraphs, lists, code and ruled tables.
export function MarkdownView({source}: {source: string}) {
  const blocks = parseMarkdown(source);
  return (
    <div className="lab-markdown">
      {blocks.map((b, i) => {
        if (b.kind === 'heading') {
          const Tag = b.level <= 2 ? 'h3' : 'h4';
          return (
            <Tag key={i}>
              <InlineText parts={b.text} />
            </Tag>
          );
        }
        if (b.kind === 'paragraph')
          return (
            <p key={i}>
              <InlineText parts={b.text} />
            </p>
          );
        if (b.kind === 'code') return <pre key={i}>{b.text}</pre>;
        if (b.kind === 'list') {
          const List = b.ordered ? 'ol' : 'ul';
          return (
            <List key={i}>
              {b.items.map((item, k) => (
                <li key={k}>
                  <InlineText parts={item} />
                </li>
              ))}
            </List>
          );
        }
        return (
          <div className="lab-table-wrap" key={i} tabIndex={0} role="region" aria-label="Table">
            <table className="lab-table">
              <thead>
                <tr>
                  {b.head.map((h, k) => (
                    <th key={k} style={{textAlign: b.align[k]}}>
                      <InlineText parts={h} />
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {b.rows.map((r, k) => (
                  <tr key={k}>
                    {r.map((c, n) => (
                      <td key={n} style={{textAlign: b.align[n]}}>
                        <InlineText parts={c} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      })}
    </div>
  );
}

// The width of an element, for drawings that lay out in pixels. The ref is a callback, so an
// element that appears after the first render is measured too.
export function useWidth<T extends HTMLElement>(
  fallback = 640,
): [(element: T | null) => void, number] {
  const [element, setElement] = useState<T | null>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    if (!element) return;
    setWidth(element.getBoundingClientRect().width || fallback);
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width;
      if (w) setWidth(w);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [element, fallback]);
  return [setElement, width];
}

// ---- Circuits and cell types --------------------------------------------------------------------

export type Circuit = {
  name: string;
  title?: string;
  neurons?: number;
  connections?: number;
  cell_types?: number;
  species?: string | null;
  body?: string | null;
  dataset?: string | null;
  license?: string | null;
  committed?: boolean;
  sign_rule?: string | null;
  default_input?: unknown;
  suggested_parameters?: Record<string, unknown> | null;
  suggested_label?: string | null;
  readout_types?: string[];
  edited?: {
    parent?: string | null;
    root?: string | null;
    operations?: number;
    text?: string[];
  } | null;
  null_draw?: {parent?: string | null; family?: string | null; seed?: number | null} | null;
  // A fitted brain (digitalfly.fit): its fitted parameters and output multipliers.
  fitted?: {
    parameters?: Record<string, unknown>;
    standing?: {name: string; value: number}[];
    wiring?: string | null;
  } | null;
  error?: string;
};

export function useCircuits(reload = 0): {circuits: Circuit[] | null; error: string} {
  const [circuits, setCircuits] = useState<Circuit[] | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let cancelled = false;
    void request<{circuits: Circuit[]}>('GET', '/api/connectome/circuits').then((r) => {
      if (cancelled) return;
      if (r.ok) setCircuits(r.data.circuits.filter((c) => !c.error));
      else setError(r.error);
    });
    return () => {
      cancelled = true;
    };
  }, [reload]);
  return {circuits, error};
}

// "Drosophila larva brain (Winding et al. 2023)", or the name for the fly's own circuits. Copies
// that are not measured wiring say what they are copies of.
export const circuitTitle = (c: Circuit) =>
  c.fitted
    ? `${c.name} · fitted copy of ${c.edited?.parent ?? 'another brain'}, not measured`
    : c.edited
      ? `${c.name} · edited copy of ${c.edited.parent ?? 'another brain'}, not measured`
      : c.null_draw
        ? `${c.name} · shuffled copy of ${c.null_draw.parent ?? 'another brain'}`
        : c.title && c.title !== c.name
          ? `${c.name} · ${c.title}`
          : c.name;

// Cell-type suggestions for a field, from the circuit's own list, as the reader types.
function useCellTypeSuggestions(circuit: string, query: string) {
  const [names, setNames] = useState<string[]>([]);
  useEffect(() => {
    if (!circuit) return;
    let cancelled = false;
    const timer = setTimeout(() => {
      const params = new URLSearchParams({circuit, q: query.trim(), limit: '60'});
      void request<CellTypePage>('GET', `/api/connectome/cell-types?${params}`).then((r) => {
        if (!cancelled && r.ok) setNames(r.data.cell_types.map((t) => t.cell_type));
      });
    }, 160);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [circuit, query]);
  return names;
}

// A text field for one cell type, with the circuit's types as suggestions.
export function CellTypeField({
  circuit,
  value,
  onChange,
  label,
  placeholder = 'Cell type',
  hideLabel = false,
  onEnter,
}: {
  circuit: string;
  value: string;
  onChange: (value: string) => void;
  label: string;
  placeholder?: string;
  hideLabel?: boolean;
  onEnter?: () => void;
}) {
  const list = useId();
  const names = useCellTypeSuggestions(circuit, value);
  return (
    <label className={`lab-field${hideLabel ? ' bare' : ''}`}>
      <span className={hideLabel ? 'visually-hidden' : 'lab-field-label'}>{label}</span>
      <input
        value={value}
        list={list}
        placeholder={placeholder}
        autoComplete="off"
        spellCheck={false}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && onEnter) {
            e.preventDefault();
            onEnter();
          }
        }}
      />
      <datalist id={list}>
        {names.map((n) => (
          <option key={n} value={n} />
        ))}
      </datalist>
    </label>
  );
}
