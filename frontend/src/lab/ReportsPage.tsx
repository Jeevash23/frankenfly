import {useEffect, useMemo, useRef, useState} from 'react';
import {Bot, RefreshCw, Search, Terminal, MousePointerClick} from 'lucide-react';
import type {ReportDetail, ReportItem, ReportPage} from '../api.gen';
import type {Job} from '../types';
import {request} from '../api';
import {routeHash} from '../route';
import {PageActions} from '../shell/PageHeader';
import {
  SOURCES,
  SOURCE_WORDS,
  commandTitle,
  facets,
  filterReports,
  noFilter,
  when,
  type ReportFilter,
  type ReportSource,
} from './lab';
import {ReportView} from './ReportView';
import './lab.css';

const LISTED = 500;
const PAGE = 40;
const SOURCE_ICON = {app: MousePointerClick, agent: Bot, 'command line': Terminal};

// The jobs that write reports; when one of them finishes, the list is read again.
const REPORTING = new Set([
  'open-loop',
  'open-loop-gains',
  'open-loop-scan',
  'open-loop-trace',
  'nulls',
  'scorecard',
]);

// Every saved toolkit report, newest first, filtered by who made it, the command and the brain.
// One opens beside the list (below it on a phone) with its drawing, labels and downloads. This is
// where a person watches what an agent did through the MCP server.
export function ReportsPage({
  jobs,
  focus,
  source = null,
}: {
  jobs: Job[];
  focus: string | null;
  source?: string | null;
}) {
  const [items, setItems] = useState<ReportItem[] | null>(null);
  const [total, setTotal] = useState(0);
  const [unreadable, setUnreadable] = useState(0);
  const [error, setError] = useState('');
  const [round, setRound] = useState(0);
  const [filter, setFilter] = useState<ReportFilter>(() => ({
    ...noFilter,
    source: SOURCES.includes(source as ReportSource) ? (source as ReportSource) : '',
  }));
  const [shown, setShown] = useState(PAGE);
  const [selected, setSelected] = useState<string | null>(focus);
  // Another report named in the address (typed, or a link followed) opens that report.
  useEffect(() => {
    if (focus) setSelected(focus);
  }, [focus]);
  const [detail, setDetail] = useState<ReportDetail | null>(null);
  const [detailError, setDetailError] = useState('');
  const finished = jobs.filter((j) => REPORTING.has(j.kind) && j.status === 'done').length;
  const opened = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    void request<ReportPage>('GET', `/api/reports?limit=${LISTED}`).then((r) => {
      if (cancelled) return;
      if (!r.ok) return setError(r.error);
      setError('');
      setItems(r.data.reports);
      setTotal(r.data.total);
      setUnreadable(r.data.unreadable);
    });
    return () => {
      cancelled = true;
    };
  }, [round, finished]);

  // The open report is kept in the address, so it survives a reload and can be linked to.
  useEffect(() => {
    const params = new URLSearchParams(selected ? {id: selected} : {});
    const hash = routeHash('reports', params);
    if (location.hash !== hash) history.replaceState(history.state, '', hash);
    if (!selected) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setDetailError('');
    void request<ReportDetail>('GET', `/api/reports/${encodeURIComponent(selected)}`).then((r) => {
      if (cancelled) return;
      if (r.ok) setDetail(r.data);
      else {
        setDetail(null);
        setDetailError(r.status === 404 ? 'This report is no longer saved.' : r.error);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [selected]);

  const all = items ?? [];
  const counts = useMemo(() => facets(all), [all]);
  const matching = useMemo(() => filterReports(all, filter), [all, filter]);
  const set = (change: Partial<ReportFilter>) => {
    setFilter((f) => ({...f, ...change}));
    setShown(PAGE);
  };
  const open = (id: string) => {
    setSelected(id);
    requestAnimationFrame(() => {
      if (window.matchMedia('(max-width: 900px)').matches)
        opened.current?.scrollIntoView({block: 'start'});
    });
  };

  return (
    <div className="lab-page reports-page">
      <PageActions>
        <button type="button" className="secondary-button" onClick={() => setRound((n) => n + 1)}>
          <RefreshCw size={13} aria-hidden /> Refresh
        </button>
      </PageActions>
      <div className="reports-filters" role="group" aria-label="Filter the reports">
        <label className="reports-search">
          <Search size={14} aria-hidden />
          <span className="visually-hidden">Search the reports</span>
          <input
            type="search"
            value={filter.text}
            placeholder="Search by cell type, brain or file"
            onChange={(e) => set({text: e.target.value})}
          />
        </label>
        <div className="segmented" role="group" aria-label="Who made it">
          <button
            type="button"
            aria-pressed={filter.source === ''}
            onClick={() => set({source: ''})}
          >
            Everyone <span className="count">{all.length}</span>
          </button>
          {counts.sources.map((s) => (
            <button
              key={s.value}
              type="button"
              aria-pressed={filter.source === s.value}
              onClick={() => set({source: s.value as ReportSource})}
            >
              {SOURCE_WORDS[s.value]} <span className="count">{s.count}</span>
            </button>
          ))}
        </div>
        <label className="lab-field inline">
          <span className="lab-field-label">Command</span>
          <select value={filter.command} onChange={(e) => set({command: e.target.value})}>
            <option value="">Every command</option>
            {counts.commands.map((c) => (
              <option key={c.value} value={c.value}>
                {commandTitle(c.value)} ({c.count})
              </option>
            ))}
          </select>
        </label>
        <label className="lab-field inline">
          <span className="lab-field-label">Brain</span>
          <select value={filter.circuit} onChange={(e) => set({circuit: e.target.value})}>
            <option value="">Every brain</option>
            {counts.circuits.map((c) => (
              <option key={c.value} value={c.value}>
                {c.value} ({c.count})
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && <p className="lab-note error">{error}</p>}
      <div className="reports-layout">
        <section className="reports-list" aria-label="Saved reports">
          <p className="lab-kicker">
            {items === null
              ? 'Reading the reports'
              : `${matching.length} of ${total > all.length ? `the newest ${all.length}` : all.length} ${all.length === 1 ? 'report' : 'reports'}`}
          </p>
          {items !== null && matching.length === 0 ? (
            <div className="lab-empty">
              <p className="lab-empty-title">
                {all.length ? 'Nothing matches these filters.' : 'No reports yet.'}
              </p>
              <p>
                {all.length
                  ? 'Try other words, or another source, command or brain.'
                  : 'Run an open-loop experiment or a shuffled-wiring comparison, or let an agent run one through the MCP server. Each saves a report here.'}
              </p>
            </div>
          ) : (
            <ol className="ruled-list">
              {matching.slice(0, shown).map((r) => {
                const Icon = SOURCE_ICON[r.source];
                return (
                  <li key={r.id}>
                    <button
                      type="button"
                      className="report-row"
                      aria-current={selected === r.id ? 'true' : undefined}
                      onClick={() => open(r.id)}
                    >
                      <span className="report-row-title">
                        {commandTitle(r.command)}
                        {(r.circuit ?? r.model) && (
                          <span className="report-row-brain">{r.circuit ?? r.model}</span>
                        )}
                      </span>
                      {r.result ? (
                        <span className="report-row-result">{r.result}</span>
                      ) : (
                        <code className="report-row-file">{r.id}</code>
                      )}
                      <span className="report-row-meta">
                        <span className="report-source" data-source={r.source}>
                          <Icon size={12} aria-hidden />
                          {SOURCE_WORDS[r.source]}
                        </span>
                        <span>{when(r.created)}</span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ol>
          )}
          {matching.length > shown && (
            <button
              type="button"
              className="text-button more"
              onClick={() => setShown((n) => n + PAGE)}
            >
              Show {Math.min(PAGE, matching.length - shown)} more
            </button>
          )}
          {unreadable > 0 && (
            <p className="lab-note">
              {unreadable} JSON {unreadable === 1 ? 'file' : 'files'} in the report folders{' '}
              {unreadable === 1 ? 'is' : 'are'} not a report and {unreadable === 1 ? 'is' : 'are'}{' '}
              left out.
            </p>
          )}
        </section>
        <div className="reports-open" ref={opened} aria-live="polite">
          {detail ? (
            <ReportView key={detail.id} detail={detail} />
          ) : detailError ? (
            <p className="lab-note error">{detailError}</p>
          ) : selected ? (
            <p className="lab-empty-line">Opening the report…</p>
          ) : (
            <div className="lab-empty quiet">
              <p className="lab-empty-title">Choose a report.</p>
              <p>
                Open-loop experiments, runs over time, scans and shuffled-wiring comparisons open as
                drawings with their numbers. Other reports open as text. Each has its files to
                download.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
