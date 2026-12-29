import {useState} from 'react';
import type {Job} from '../types';
import {axisRoom, count, num, percent, relative, type OpenLoopResult} from './lab';
import {
  drawnRows,
  gainAt,
  gainLabels,
  gainsRequest,
  gainsWords,
  isGains,
  type GainsResult,
  type GainsRow,
} from './gains';
import {JobProgress, useWidth} from './parts';
import {useExperiment} from './useExperiment';
import {routeHash} from '../route';
import './trace.css';
import './gains.css';

const H = 150;
const TOP = 10;
const FLOOR = H - 26;
const RIGHT = 14;

// Does the result hold at other gains? One small drawing for each measured type: its activity
// against the global gain, without the change in grey and with it in ink. The red line is the gain
// the experiment ran at.
export function GainsFigure({result, brief = false}: {result: GainsResult; brief?: boolean}) {
  const [all, setAll] = useState(false);
  const limit = brief ? 2 : all ? 24 : 6;
  const rows = drawnRows(result.rows, limit);
  const changed = result.interventions.length > 0;
  const {gains, gain} = result;
  // One left edge for every drawing, with room for the longest number.
  const left = axisRoom(rows.map((r) => num(peak(r))));
  return (
    <figure className={`lab-figure gains-figure${brief ? ' brief' : ''}`}>
      <p className="lab-legend tf-legend" aria-hidden>
        {changed && (
          <span className="legend-item">
            <span className="key-quiet" /> without the change
          </span>
        )}
        <span className="legend-item">
          <span className="key-ink" /> {changed ? 'with it' : 'activity'}
        </span>
        <span className="legend-item">
          <span className="key-now" /> the gain the experiment ran at
        </span>
      </p>
      <div className="gains-panels">
        {rows.map((r) => (
          <GainsPanel
            key={r.cell_type}
            row={r}
            gains={gains}
            gain={gain}
            changed={changed}
            left={left}
          />
        ))}
      </div>
      {!brief && result.rows.length > limit && !all && (
        <button type="button" className="text-button" onClick={() => setAll(true)}>
          Draw {Math.min(24, result.rows.length)} of {count(result.rows.length)} types
        </button>
      )}
      <figcaption>
        Mean activity over the last {result.average_ms} ms of {result.ms} ms, {result.units},
        against the global gain on a log scale. Each drawing has its own height. The gain is an
        engineered setting that no measurement fixes, and everything else is held.
      </figcaption>
      <details className="lab-numbers" hidden={brief}>
        <summary>The numbers</summary>
        <div className="lab-table-wrap" tabIndex={0} role="region" aria-label="The numbers">
          <table className="lab-table">
            <thead>
              <tr>
                <th>Cell type</th>
                <th style={{textAlign: 'right'}}>Gain</th>
                <th style={{textAlign: 'right'}}>Without</th>
                <th style={{textAlign: 'right'}}>With</th>
                <th style={{textAlign: 'right'}}>Change</th>
              </tr>
            </thead>
            <tbody>
              {rows.flatMap((r) =>
                gains.map((g, i) => (
                  <tr key={`${r.cell_type}-${g}`}>
                    <td>{r.cell_type}</td>
                    <td style={{textAlign: 'right'}}>
                      {num(g)}
                      {g === gain ? ' (its own)' : ''}
                    </td>
                    <td style={{textAlign: 'right'}}>{num(r.baseline[i])}</td>
                    <td style={{textAlign: 'right'}}>{num(r.manipulated[i])}</td>
                    <td style={{textAlign: 'right'}}>
                      {percent(relative(r.baseline[i], r.manipulated[i]))}
                    </td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

const peak = (row: GainsRow) => Math.max(...row.baseline, ...row.manipulated) || 1;

function GainsPanel({
  row,
  gains,
  gain,
  changed,
  left: LEFT,
}: {
  row: GainsRow;
  gains: number[];
  gain: number;
  changed: boolean;
  left: number;
}) {
  const [box, measured] = useWidth<HTMLDivElement>(300);
  const width = Math.max(180, Math.round(measured));
  const most = peak(row);
  const x = (g: number) => LEFT + gainAt(gains, g) * (width - LEFT - RIGHT);
  const y = (v: number) => FLOOR - (Math.max(0, v) / most) * (FLOOR - TOP);
  const path = (values: number[]) =>
    values.map((v, i) => `${i ? 'L' : 'M'}${x(gains[i]).toFixed(1)} ${y(v).toFixed(1)}`).join('');
  const own = gains.indexOf(gain);
  const line = (values: number[], kind: string) => (
    <g className={kind}>
      <path d={path(values)} />
      {values.map((v, i) => (
        <circle key={i} cx={x(gains[i])} cy={y(v)} r={2.2} />
      ))}
    </g>
  );
  return (
    <div className="gains-panel" ref={box}>
      <p>
        <strong>{row.cell_type}</strong>
        {(row.manipulated_type || row.driven) && (
          <small>{row.manipulated_type ? 'changed by hand' : 'driven'}</small>
        )}
      </p>
      <svg
        width={width}
        height={H}
        role="img"
        aria-label={`${row.cell_type} at gains from ${num(gains[0])} to ${num(gains[gains.length - 1])}. At its own gain of ${num(gain)}, ${changed ? `${num(row.baseline[own])} without the change and ${num(row.manipulated[own])} with it` : num(row.baseline[own])}.`}
      >
        {[0, most].map((v) => (
          <g key={v}>
            <line className="gains-rule" x1={LEFT} x2={width - RIGHT} y1={y(v)} y2={y(v)} />
            <text x={LEFT - 6} y={y(v) + 4} textAnchor="end">
              {num(v)}
            </text>
          </g>
        ))}
        <line className="gains-own" x1={x(gain)} x2={x(gain)} y1={TOP} y2={FLOOR + 4} />
        {changed && line(row.baseline, 'gains-without')}
        {line(row.manipulated, 'gains-with')}
        {gainLabels(gains, gain, LEFT, width - LEFT - RIGHT).map((l) => (
          <text
            key={l.gain}
            x={l.x}
            y={H - 6}
            textAnchor={l.anchor}
            className={l.gain === gain ? 'own' : undefined}
          >
            {l.text}
          </text>
        ))}
      </svg>
    </div>
  );
}

// The step after an open-loop result: its own experiment at other gains, run from here and drawn
// here. The page remembers it for each result.
export function OtherGains({
  report,
  result,
  jobs,
  jobsLoaded,
  refreshJobs,
  cancelJob,
}: {
  report: string;
  result: OpenLoopResult;
  jobs: Job[];
  jobsLoaded: boolean;
  refreshJobs: () => void;
  cancelJob: (id: string) => void;
}) {
  const run = useExperiment(`open-loop-gains.${report}`, jobs, jobsLoaded, refreshJobs);
  const body = gainsRequest(result);
  if (!body) return null;
  // A job that is done is busy until its report is read.
  const busy =
    run.sending ||
    (!!run.job &&
      (['queued', 'running'].includes(run.job.status) ||
        (run.job.status === 'done' && !run.detail && !run.readError)));
  const found = isGains(run.detail?.summary) ? run.detail.summary : null;
  return (
    <section className="other-gains" aria-labelledby={`gains-${report}`}>
      <h4 id={`gains-${report}`}>Does it hold at other gains?</h4>
      {!found && !busy && (
        <>
          <p className="lab-hint">
            The global gain is engineered, and this result used {num(body.parameters!.global_gain)}.{' '}
            {gainsWords(body.parameters!.global_gain!)}
          </p>
          <button
            type="button"
            className="secondary-button"
            onClick={() => void run.submit('/api/experiments/open-loop-gains', body)}
          >
            Try other gains
          </button>
        </>
      )}
      {(run.error || run.readError) && (
        <p className="lab-note error" role="alert">
          {run.error || run.readError}
        </p>
      )}
      {run.job && run.job.status !== 'done' && <JobProgress job={run.job} cancel={cancelJob} />}
      {found && (
        <>
          {run.detail!.result && <p className="gains-result">{run.detail!.result}</p>}
          <GainsFigure result={found} />
          <p className="lab-links">
            <a href={routeHash('reports', {id: run.detail!.id})}>Open it in Reports</a>
          </p>
        </>
      )}
    </section>
  );
}
