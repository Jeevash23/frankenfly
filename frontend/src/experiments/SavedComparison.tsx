import {ArrowRight} from 'lucide-react';
import type {Command, SavedRun} from '../types';
import {fmt} from '../format';
import {conditionName} from '../models';
import {scaleBar} from '../parts/brainmap';
import {mapFrame, targetPlaces} from '../plot';

const MAP = {width: 480, height: 360, pad: 34};

// Red is the target's.
const lineColors = ['var(--ink-strong)', 'var(--cobalt)', 'var(--ink-soft)', 'var(--ink-strong)'];
// Each overlaid run also gets its own line style, so runs never differ by color alone.
const lineDashes = [undefined, '7 4', '2 3', '9 3 2 3'];

export const runTitle = (run: Pick<SavedRun, 'trial' | 'config'>) =>
  run.trial
    ? conditionName(run.trial.condition) + (run.trial.cell_type ? ` (${run.trial.cell_type})` : '')
    : (run.config.protocol?.name ?? 'Workbench run');

// The selected saved runs: their paths overlaid, and their measured outcomes side by side.
export function SavedComparison({
  details,
  command,
  disabled,
  onLoaded,
}: {
  details: SavedRun[];
  command: Command;
  disabled: boolean;
  onLoaded: () => void;
}) {
  if (!details.length) return null;
  const targets = targetPlaces(details.map((d) => d.config));
  const {scale, at} = mapFrame(
    [
      ...details.flatMap((d) => (d.trajectory ?? []).map((p): [number, number] => [p[1], p[2]])),
      ...targets.map((t): [number, number] => [t.x, t.y]),
    ],
    MAP.width,
    MAP.height,
    MAP.pad,
  );
  const [startX, startY] = at(0, 0);
  const bar = scaleBar(scale, 80);
  return (
    <div className="saved-comparison">
      <section className="panel trajectory-panel">
        <div className="panel-heading">
          <div>
            <h2>Recorded trajectories</h2>
          </div>
        </div>
        <svg
          viewBox={`0 0 ${MAP.width} ${MAP.height}`}
          role="img"
          aria-label={`Paths of the selected runs seen from above, with ${targets.length === 1 ? 'the target' : `the target at its ${targets.length} places`}`}
        >
          {targets.map((t) => {
            const [x, y] = at(t.x, t.y);
            return (
              <g key={`${t.x},${t.y}`} className="path-target" transform={`translate(${x},${y})`}>
                <circle r="8" />
                <circle r="2" />
              </g>
            );
          })}
          {details.map((run, i) => {
            const points = (run.trajectory ?? []).map((p) => at(p[1], p[2]));
            const end = points[points.length - 1];
            return (
              <g key={run.key} stroke={lineColors[i]} fill="none" strokeWidth="2">
                <polyline
                  points={points.map((p) => p.map((v) => v.toFixed(1)).join(',')).join(' ')}
                  strokeDasharray={lineDashes[i]}
                />
                {end && <circle cx={end[0]} cy={end[1]} r="4.5" fill="var(--canvas)" />}
              </g>
            );
          })}
          <circle cx={startX} cy={startY} r="4" fill="var(--ink-strong)" />
          {targets.map((t) => {
            const [x, y] = at(t.x, t.y);
            return (
              <text key={`${t.x},${t.y}`} x={x + 13} y={y + 4} className="path-label">
                target, from {t.times.map((s) => `${s} s`).join(' and ')}
              </text>
            );
          })}
          <g transform={`translate(${MAP.width - bar.px - 10},${MAP.height - 12})`}>
            <path d={`M0 -4V0H${bar.px}V-4`} fill="none" stroke="var(--ink-soft)" />
            <text x={bar.px / 2} y="-8" textAnchor="middle">
              {bar.length} mm
            </text>
          </g>
        </svg>
        <p className="microcopy path-key">
          Seen from above. A filled dot is the start at (0, 0), and an open dot is where a path
          ends.
        </p>
      </section>
      <section className="comparison-outcomes">
        <h3>Measured outcomes</h3>
        {details.map((run, i) => (
          <div className="outcome" key={run.key}>
            <div>
              <svg width="24" height="8" aria-hidden="true">
                <path
                  d="M1 4H23"
                  stroke={lineColors[i]}
                  strokeWidth="2"
                  strokeDasharray={lineDashes[i]}
                />
              </svg>
              <strong>{runTitle(run)}</strong>
              <span>
                seed {run.config.seed}
                {run.trial?.partial ? ' · partial' : ''}
              </span>
            </div>
            <dl>
              <div>
                <dt>Path</dt>
                <dd>{fmt(run.metrics.path_length_mm)} mm</dd>
              </div>
              <div>
                <dt>Net turn</dt>
                <dd>{fmt(run.metrics.net_turn_deg, 1)}°</dd>
              </div>
              <div>
                <dt>Final target distance</dt>
                <dd>{fmt(run.metrics.target_distance_mm)} mm</dd>
              </div>
            </dl>
            <button
              className="text-button"
              disabled={disabled}
              onClick={async () => {
                const result = await command('reset', run.config);
                if (result) onLoaded();
              }}
            >
              Restore starting configuration <ArrowRight size={12} />
            </button>
          </div>
        ))}
        <p className="microcopy">
          These are descriptive results from the selected runs. Different settings, sensors,
          durations, or target schedules change what a comparison means.
        </p>
      </section>
    </div>
  );
}
