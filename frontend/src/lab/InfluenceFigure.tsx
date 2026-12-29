import {useMemo, useState, type KeyboardEvent, type PointerEvent} from 'react';
import type {ScanInfluence} from '../api.gen';
import {routeHash} from '../route';
import {useJson} from '../parts/useJson';
import {count, percent, relative, scanBars, signed, type ScanResult} from './lab';
import {axis, expected, nearest, outliers, placeNames, tally, tickText, walk} from './influence';
import {useWidth} from './parts';
import './influence.css';

const BOTTOM = 24;
const TOP = 6;
const R = 2.6;
// The width of a character of the axis numbers, with the room between them and the plot.
const TICK = {advance: 7.3, gap: 8};

const verb = (scan: ScanResult) =>
  (scan.mode === 'silence'
    ? 'silenced'
    : scan.mode === 'scale'
      ? `scaled ×${scan.value}`
      : `activated at ${scan.value}`) + (scan.side === 'both' ? '' : ` on the ${scan.side}`);

// Does the wiring alone predict the effect? One dot for each cell type of a scan: its influence on
// the target across, its simulated effect up. Click a dot, or walk them with the arrow keys, to read
// one and open it as an experiment of its own.
export function InfluenceFigure({report, scan}: {report: string; scan: ScanResult}) {
  const {data, error} = useJson<ScanInfluence>(
    `/api/reports/${encodeURIComponent(report)}/influence`,
  );
  return (
    <section className="scan-wiring" aria-labelledby={`wiring-${report}`}>
      <h4 id={`wiring-${report}`}>Does the wiring alone predict it?</h4>
      {error ? (
        <p className="lab-note">{error}</p>
      ) : !data ? (
        <p className="lab-note" role="status">
          Reading the wiring…
        </p>
      ) : !data.points.length ? (
        <p className="lab-note">No cell type of this scan finished, so there is nothing to draw.</p>
      ) : (
        <Scatter report={report} scan={scan} data={data} />
      )}
    </section>
  );
}

function Scatter({report, scan, data}: {report: string; scan: ScanResult; data: ScanInfluence}) {
  const [box, measured] = useWidth<HTMLDivElement>(640);
  const [log, setLog] = useState(false);
  const width = Math.max(260, Math.round(measured));
  const height = Math.round(Math.min(420, Math.max(280, width * 0.6)));
  const points = useMemo(() => walk(data.points), [data]);
  const top = useMemo(
    () => scanBars(scan.rows, scan.baseline_target_activity, 1).bars[0],
    [scan.rows, scan.baseline_target_activity],
  );
  const marked = top?.change ? points.findIndex((p) => p.cell_type === top.cell_type) : -1;
  const [chosen, setChosen] = useState<number | null>(null);
  const [over, setOver] = useState<number | null>(null);
  const target = data.target.length === 1 ? data.target[0] : `the ${data.target.length} targets`;
  const tall = height - TOP - BOTTOM;
  const y = useMemo(
    () =>
      axis(
        points.map((p) => p.change),
        log,
        5,
      ),
    [points, log],
  );
  // Room for the longest number, so that none loses its sign or a digit at the edge.
  const LEFT = Math.max(
    44,
    Math.ceil(Math.max(...y.ticks.map((t) => tickText(t).length)) * TICK.advance) + TICK.gap,
  );
  const wide = width - LEFT - 12;
  const x = useMemo(
    () =>
      axis(
        points.map((p) => p.influence),
        log,
        width < 480 ? 4 : 6,
      ),
    [points, log, width],
  );
  const dots = useMemo(
    () =>
      points.map((p) => ({
        name: p.cell_type,
        x: LEFT + x.at(p.influence) * wide,
        y: TOP + (1 - y.at(p.change)) * tall,
      })),
    [points, x, y, LEFT, wide, tall],
  );
  const names = useMemo(() => {
    const index = new Map(points.map((p, i) => [p.cell_type, i]));
    const first = outliers(points, width < 480 ? 4 : 5).map((p) => index.get(p.cell_type)!);
    const order = marked >= 0 ? [marked, ...first.filter((i) => i !== marked)] : first;
    const inside = dots.map((d) => ({...d, x: d.x - LEFT, y: d.y - TOP}));
    return placeNames(
      order.map((i) => inside[i]),
      inside,
      wide + 12,
      tall,
    );
  }, [points, dots, marked, width, LEFT, wide, tall]);
  // Every quiet dot in one path, so that a brain of thousands of types stays quick.
  const circles = (driven: boolean) =>
    points
      .map((p, i) =>
        p.driven === driven && i !== marked
          ? `M${(dots[i].x - R).toFixed(1)} ${dots[i].y.toFixed(1)}a${R} ${R} 0 1 0 ${2 * R} 0a${R} ${R} 0 1 0 ${-2 * R} 0`
          : '',
      )
      .join('');
  const plain = useMemo(() => circles(false), [dots, marked]);
  const driven = useMemo(() => circles(true), [dots, marked]);
  const shown = over ?? chosen ?? (marked >= 0 ? marked : 0);
  const p = points[shown];
  // The neurons the scan changed, which on one side are not all of the type's.
  const row = scan.rows.find((r) => r.cell_type === p.cell_type);
  const changed =
    (scan.side === 'left' || scan.side === 'right' ? row?.[scan.side] : null) ?? p.neurons;
  const place = (e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return nearest(dots, e.clientX - r.left, e.clientY - r.top);
  };
  const onKey = (e: KeyboardEvent) => {
    const step = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[e.key];
    const last = points.length - 1;
    const now = chosen ?? shown;
    const next =
      step !== undefined
        ? Math.min(last, Math.max(0, now + step))
        : e.key === 'Home'
          ? 0
          : e.key === 'End'
            ? last
            : null;
    if (e.key === 'Enter') window.location.hash = openHash(points[now].cell_type);
    else if (next === null) return;
    else {
      setOver(null);
      setChosen(next);
    }
    e.preventDefault();
  };
  const openHash = (type: string) => routeHash('openloop', {from: report, type});
  const sum = tally(data, scan);
  const way = expected(scan);
  return (
    <figure className="lab-figure influence-figure">
      <div className="influence-head">
        {sum && (
          <p>
            {sum.moved
              ? `Of the ${count(sum.moved)} types that move ${target} by 1% or more, ${count(sum.agree)} move ${data.target.length === 1 ? 'it' : 'them'} the way their influence says.`
              : `No type moves ${target} by 1% or more.`}
          </p>
        )}
        <label className="check-row">
          <input type="checkbox" checked={log} onChange={(e) => setLog(e.target.checked)} />
          <span>Log scale on both sides of zero</span>
        </label>
      </div>
      <div
        ref={box}
        className="influence-plot"
        tabIndex={0}
        role="group"
        aria-label={`${count(points.length)} cell types by their influence on ${target} and their effect on it when each is ${verb(scan)}. The arrow keys walk them from the largest effect to the smallest, and Enter opens one as an experiment.`}
        onKeyDown={onKey}
      >
        <p className="influence-axis" aria-hidden>
          Change in {target} when each type is {verb(scan)}
        </p>
        <svg
          width={width}
          height={height}
          aria-hidden
          onPointerMove={(e) => e.pointerType === 'mouse' && setOver(place(e))}
          onPointerLeave={() => setOver(null)}
          onClick={(e) => {
            const at = place(e as unknown as PointerEvent<SVGSVGElement>);
            if (at !== null) setChosen(at);
          }}
        >
          {y.ticks.map((t) => {
            const at = TOP + (1 - y.at(t)) * tall;
            return (
              <g key={t}>
                <line
                  className={t ? 'influence-grid' : 'influence-zero'}
                  x1={LEFT}
                  x2={width - 12}
                  y1={at}
                  y2={at}
                />
                <text className="influence-tick" x={LEFT - TICK.gap} y={at + 4} textAnchor="end">
                  {tickText(t)}
                </text>
              </g>
            );
          })}
          {x.ticks.map((t) => {
            const at = LEFT + x.at(t) * wide;
            return (
              <g key={t}>
                <line
                  className={t ? 'influence-mark' : 'influence-zero'}
                  x1={at}
                  x2={at}
                  y1={t ? TOP + tall : TOP}
                  y2={TOP + tall + (t ? 4 : 0)}
                />
                <text className="influence-tick" x={at} y={TOP + tall + 17} textAnchor="middle">
                  {tickText(t)}
                </text>
              </g>
            );
          })}
          <path className="influence-dots" d={plain} />
          <path className="influence-driven" d={driven} />
          {marked >= 0 && (
            <circle
              className={points[marked].driven ? 'influence-driven' : 'influence-marked'}
              cx={dots[marked].x}
              cy={dots[marked].y}
              r={R + 1.4}
            />
          )}
          {names.map((n) => (
            <text
              key={n.name}
              className={`influence-name${points[marked]?.cell_type === n.name ? ' marked' : ''}`}
              x={LEFT + n.x}
              y={TOP + n.y + 4}
              textAnchor={n.anchor}
            >
              {n.name}
            </text>
          ))}
          <circle className="influence-chosen" cx={dots[shown].x} cy={dots[shown].y} r={7} />
        </svg>
        <p className="influence-axis across" aria-hidden>
          Influence on {target}, estimated from the wiring
        </p>
      </div>
      <p className="influence-read">
        <span role="status">
          <strong>{p.cell_type}</strong>
          {p.driven && ' (driven)'} {count(changed)} {changed === 1 ? 'neuron' : 'neurons'}
          {scan.side !== 'both' && ` on the ${scan.side}`}, influence {signed(p.influence)}, change{' '}
          {signed(p.change)} ({percent(relative(data.baseline_target_activity, p.target_activity))})
        </span>
        <a href={openHash(p.cell_type)}>Open this experiment</a>
      </p>
      <figcaption>
        One dot for each of {count(points.length)} cell types. Influence is a linear estimate from
        the wiring, summed over the type’s neurons{scan.side !== 'both' && ` on the ${scan.side}`}.
        It has no unit, and it knows neither the drive nor the dynamics. A type the wiring says
        matters can have no effect because it is silent here.{' '}
        {way === null
          ? `Activating a type at ${scan.value} lowers one that was already more active, so its effect can go either way.`
          : way < 0
            ? 'Where the two agree, a dot lies at the lower right or the upper left.'
            : 'Where the two agree, a dot lies at the upper right or the lower left.'}
        {scan.dynamics === 'spiking' &&
          ' Spiking runs have chance in them and each type ran once, so a small change may be chance.'}
        {driven && ` Hollow dots are driven types${sum ? ', which the count leaves out' : ''}.`}
        {data.failed > 0 && ` ${count(data.failed)} runs failed and have no dot.`}
        {data.fitted && ' The fitted output multipliers of this brain are not in the influence.'}
        {!data.checked &&
          ' This older report does not say which circuit file it ran on, so the wiring may have changed since.'}
      </figcaption>
    </figure>
  );
}
