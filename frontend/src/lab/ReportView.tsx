import {useEffect, useState} from 'react';
import type {ReportDetail} from '../api.gen';
import {
  SOURCE_WORDS,
  bytes,
  commandTitle,
  count,
  drawnKind,
  isNulls,
  parseCsv,
  when,
  type OpenLoopResult,
  type ScanResult,
} from './lab';
import {NullsFigure, OpenLoopFigure, ScanFigure} from './figures';
import {GainsFigure} from './GainsFigure';
import {isGains} from './gains';
import {InfluenceFigure} from './InfluenceFigure';
import {Labels, MarkdownView, ReportActions} from './parts';
import {FitDrawing} from './FitFigures';
import {isFit} from './fit';
import {ForecastFigure} from './ForecastFigure';
import {RecordedFigure} from './RecordedFigure';
import {asWiring} from './forecast';
import {isTrace} from './trace';
import {TraceView} from './TraceView';
import {ErrorBoundary} from '../shell/ErrorBoundary';
import './fit.css';
import './trace.css';

// The per-draw scores of a shuffled-wiring report, read from its CSV when it is small enough to
// read in the page; larger ones show the spread from the statistics instead.
const CSV_LIMIT = 6 << 20;
export function useDrawCsv(detail: ReportDetail): Record<string, string>[] | null {
  const [rows, setRows] = useState<Record<string, string>[] | null>(null);
  const url =
    detail.command === 'nulls' && detail.files.includes('csv') ? detail.downloads.csv : null;
  useEffect(() => {
    setRows(null);
    if (!url) return;
    let cancelled = false;
    const controller = new AbortController();
    void (async () => {
      try {
        const response = await fetch(url, {signal: controller.signal});
        const size = Number(response.headers.get('content-length') ?? 0);
        if (!response.ok || size > CSV_LIMIT) return;
        const text = await response.text();
        if (!cancelled && text.length <= CSV_LIMIT) setRows(parseCsv(text));
      } catch {
        // the strip falls back to the statistics
      }
    })();
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [url]);
  return rows;
}

// One saved report: what it is and who made it, its drawing when the page knows the kind, the
// labels that say what each part is, its downloads and its full Markdown.
export function ReportView({detail, compact = false}: {detail: ReportDetail; compact?: boolean}) {
  const kind = drawnKind(detail.command);
  const summary = detail.summary as Record<string, unknown> | null;
  const csv = useDrawCsv(detail);
  const wiring = asWiring(detail.command, summary?.wiring);
  const labels = (summary?.labels as Record<string, string> | undefined) ?? null;
  // A fit's note is the question it was made for, not a caveat: its caveat is the usual one.
  const note = kind !== 'fit' && typeof summary?.note === 'string' ? summary.note : undefined;
  const truncated = Object.entries(detail.truncated ?? {});
  return (
    <article className="report-view" aria-labelledby={`report-${detail.id}`}>
      {!compact && (
        <header className="report-view-head">
          <p className="lab-kicker">
            {SOURCE_WORDS[detail.source]} · {when(detail.created)}
          </p>
          <h3 id={`report-${detail.id}`}>
            {commandTitle(detail.command)}
            {detail.circuit && <span> on {detail.circuit}</span>}
            {!detail.circuit && detail.model && <span> for {detail.model}</span>}
          </h3>
          <p className="report-id">
            <code>{detail.id}</code> · {bytes(detail.bytes)}
          </p>
        </header>
      )}
      {compact && (
        <h3 id={`report-${detail.id}`} className="visually-hidden">
          {commandTitle(detail.command)}
        </h3>
      )}
      {detail.result && <p className="report-result">{detail.result}</p>}
      {detail.error && <p className="lab-note error">{detail.error}</p>}
      {typeof (summary?.fitted_state as {text?: unknown} | undefined)?.text === 'string' && (
        <p className="lab-note fit-state">{(summary!.fitted_state as {text: string}).text}</p>
      )}
      {summary && kind === 'open-loop' && Array.isArray(summary.rows) && (
        <OpenLoopFigure result={summary as unknown as OpenLoopResult} />
      )}
      {isGains(summary) && <GainsFigure result={summary} />}
      {summary && kind === 'open-loop-scan' && Array.isArray(summary.rows) && (
        <>
          <ScanFigure result={summary as unknown as ScanResult} />
          <InfluenceFigure
            key={detail.id}
            report={detail.id}
            scan={summary as unknown as ScanResult}
          />
        </>
      )}
      {summary && kind === 'open-loop-trace' && isTrace(summary) && (
        <ErrorBoundary name="trace drawing">
          <TraceView result={summary} />
        </ErrorBoundary>
      )}
      {summary && kind === 'nulls' && isNulls(summary) && (
        <NullsFigure result={summary} csv={csv} circuit={detail.circuit} />
      )}
      {wiring && <ForecastFigure key={detail.id} data={wiring} />}
      <RecordedFigure key={`study-${detail.id}`} command={detail.command} summary={summary} />
      {summary && kind === 'fit' && isFit(summary) && <FitDrawing result={summary} />}
      {kind !== 'nulls' && (labels || note) && <Labels labels={labels} note={note} />}
      {kind === 'nulls' && (
        <Labels
          labels={null}
          note="The draws are engineered rewirings of data-derived neurons. Results describe this simulation, not the animal."
        />
      )}
      {truncated.length > 0 && (
        <p className="lab-note">
          Left out here, in the downloads:{' '}
          {truncated.map(([key, n]) => (n >= 0 ? `${count(n)} ${key}` : `the ${key}`)).join(', ')}.
        </p>
      )}
      <ReportActions
        id={detail.id}
        downloads={detail.downloads}
        label={commandTitle(detail.command)}
        summary={summary}
      />
      {detail.markdown ? (
        <details className="report-markdown" open={!kind && !wiring}>
          <summary>The full report</summary>
          <MarkdownView source={detail.markdown} />
        </details>
      ) : (
        !kind && <p className="lab-note">This report has no Markdown. Its files are above.</p>
      )}
    </article>
  );
}
