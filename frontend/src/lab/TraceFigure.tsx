import {memo, useId, useMemo, useState, type KeyboardEvent, type PointerEvent} from 'react';
import {Plus, X} from 'lucide-react';
import {num, percent, relative} from './lab';
import {useWidth} from './parts';
import {MAX_ROWS, numberPair, sampleAt, seriesMax, type Series} from './trace';

// Activity against time, one ruled row per part: the run without the changes as a quiet grey line,
// the run with them in ink, the switches as dashed lines with a diamond above, and "now" as one red
// hairline through the whole stack. Plain props, so a report, the page and a live view can all use
// it. Click or drag a row to move "now", hover a row for its value. With the rows focused, the
// arrow keys step through time and up and down move between parts.

export type TraceEventMark = {at_ms: number; text: string};

export type TraceFigureProps = {
  // The time of each sample, in ms, ascending.
  t: number[];
  // Every part's name, in the order of the series.
  names: string[];
  // The run drawn in ink, per part (one value per sample, null where there is none).
  series: Series;
  // The run drawn as the quiet line (without the changes), when there is one.
  baseline?: Series | null;
  events?: TraceEventMark[];
  // "Now", in ms; null draws no cursor.
  time: number | null;
  onTime?: (ms: number) => void;
  // The parts drawn, by name, and a way to change them; without onShown the list is fixed.
  shown: string[];
  onShown?: (names: string[]) => void;
  // A few words under a part's name ("driven", "changed by hand").
  flags?: Record<string, string>;
  // The part that moved most, whose name is set in bold.
  marked?: string | null;
  units?: string;
  // What the two lines are called in the legend.
  words?: {ink: string; quiet: string};
  // How many measured parts are not drawn because they did not move.
  quiet?: number;
};

const ROW_H = 46;
const PAD = 6;

function pathOf(
  row: (number | null)[] | null | undefined,
  x: (k: number) => number,
  y: (v: number) => number,
) {
  if (!row) return '';
  let d = '';
  let pen = false;
  for (let k = 0; k < row.length; k++) {
    const v = row[k];
    if (v === null || v === undefined || !Number.isFinite(v)) {
      pen = false;
      continue;
    }
    d += `${pen ? 'L' : 'M'}${x(k).toFixed(1)} ${y(v).toFixed(1)}`;
    pen = true;
  }
  return d;
}

// One part's lines never change with "now", so they are kept while the cursor moves.
const RowLines = memo(function RowLines({
  t,
  base,
  ink,
  width,
  max,
}: {
  t: number[];
  base: (number | null)[] | null;
  ink: (number | null)[];
  width: number;
  max: number;
}) {
  const t0 = t[0] ?? 0;
  const span = (t[t.length - 1] ?? 1) - t0 || 1;
  const x = (k: number) => ((t[k] - t0) / span) * width;
  const y = (v: number) => PAD + (1 - Math.min(1, Math.max(0, v / max))) * (ROW_H - 2 * PAD);
  return (
    <>
      <line className="tf-floor" x1={0} x2={width} y1={ROW_H - PAD} y2={ROW_H - PAD} />
      {base && <path className="tf-quiet" d={pathOf(base, x, y)} />}
      <path className="tf-ink" d={pathOf(ink, x, y)} pathLength={1} />
    </>
  );
});

export function TraceFigure({
  t,
  names,
  series,
  baseline = null,
  events = [],
  time,
  onTime,
  shown,
  onShown,
  flags = {},
  marked = null,
  units,
  words = {ink: 'with the changes', quiet: 'without the changes'},
  quiet = 0,
}: TraceFigureProps) {
  const uid = useId().replace(/:/g, '');
  const [box, measured] = useWidth<HTMLDivElement>(560);
  const [draft, setDraft] = useState('');
  const [shared, setShared] = useState(false);
  const [focus, setFocus] = useState(0);
  const [hover, setHover] = useState<{row: number; k: number; x: number} | null>(null);
  const index = useMemo(() => new Map(names.map((n, i) => [n, i])), [names]);
  const rows = shown.filter((n) => index.has(n)).slice(0, MAX_ROWS);
  const width = Math.max(120, Math.round(measured));
  const t0 = t[0] ?? 0;
  const span = (t[t.length - 1] ?? 1) - t0 || 1;
  const xOf = (ms: number) => ((ms - t0) / span) * width;
  const now = time === null ? null : sampleAt(t, time);
  const sharedMax = useMemo(
    () =>
      seriesMax(rows.flatMap((n) => [series[index.get(n)!], baseline?.[index.get(n)!] ?? null])),
    [rows.join('\u0000'), series, baseline],
  );
  const scaleOf = (i: number) =>
    shared ? sharedMax : seriesMax([series[i], baseline?.[i] ?? null]);
  const at = (e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const ms = t0 + ((e.clientX - r.left) / Math.max(1, r.width)) * span;
    return {k: sampleAt(t, ms), x: e.clientX - r.left};
  };
  const add = (name: string) => {
    const n = name.trim();
    if (onShown && index.has(n) && !shown.includes(n)) onShown([...shown, n]);
    setDraft('');
  };
  const step = (by: number) => {
    if (!onTime || !t.length) return;
    const k = Math.min(t.length - 1, Math.max(0, (now ?? t.length - 1) + by));
    onTime(t[k]);
  };
  const keys = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.target !== e.currentTarget) return;
    const moves: Record<string, () => void> = {
      ArrowLeft: () => step(e.shiftKey ? -10 : -1),
      ArrowRight: () => step(e.shiftKey ? 10 : 1),
      ArrowUp: () => setFocus((f) => Math.max(0, f - 1)),
      ArrowDown: () => setFocus((f) => Math.min(rows.length - 1, f + 1)),
      Home: () => onTime?.(t[0]),
      End: () => onTime?.(t[t.length - 1]),
    };
    if (moves[e.key]) {
      e.preventDefault();
      moves[e.key]();
    }
  };
  const focused = rows[Math.min(focus, rows.length - 1)];
  const said = (name: string | undefined, k: number | null) => {
    if (!name || k === null) return '';
    const i = index.get(name)!;
    const v = series[i]?.[k] ?? null;
    const b = baseline?.[i]?.[k] ?? null;
    const [bt, vt] = numberPair(b, v, num);
    return `${name} at ${t[k]} ms: ${vt} ${words.ink}${baseline ? `, ${bt} ${words.quiet}` : ''}.`;
  };
  // "Now" as one hairline, kept a pixel inside the edges so it is never cut in half.
  const nowX = now === null ? null : Math.min(width - 1, Math.max(1, xOf(t[now])));

  return (
    <figure className="lab-figure trace-figure">
      <div className="tf-controls">
        {onShown && (
          <div className="tf-add">
            <label className="lab-field bare">
              <span className="visually-hidden">Add a part to the traces</span>
              <input
                value={draft}
                list={`${uid}-names`}
                placeholder={`Add a part, ${names.length.toLocaleString('en-GB')} measured`}
                autoComplete="off"
                spellCheck={false}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    add(draft);
                  }
                }}
              />
              <datalist id={`${uid}-names`}>
                {names
                  .filter((n) => !shown.includes(n))
                  .filter((n) => !draft || n.toLowerCase().includes(draft.toLowerCase()))
                  .slice(0, 80)
                  .map((n) => (
                    <option key={n} value={n} />
                  ))}
              </datalist>
            </label>
            <button
              type="button"
              className="secondary-button"
              disabled={!index.has(draft.trim()) || shown.includes(draft.trim())}
              onClick={() => add(draft)}
            >
              <Plus size={13} aria-hidden /> Draw it
            </button>
          </div>
        )}
        <label className="check-row tf-shared">
          <input type="checkbox" checked={shared} onChange={(e) => setShared(e.target.checked)} />
          <span>One scale for every row</span>
        </label>
      </div>
      <p className="lab-legend tf-legend" aria-hidden>
        {baseline && (
          <span className="legend-item">
            <span className="key-quiet" /> {words.quiet}
          </span>
        )}
        <span className="legend-item">
          <span className="key-ink" /> {words.ink}
        </span>
        {events.length > 0 && (
          <span className="legend-item">
            <span className="key-switch" /> a switch
          </span>
        )}
        {time !== null && (
          <span className="legend-item">
            <span className="key-now" /> now
          </span>
        )}
      </p>
      <div
        className="tf-body"
        tabIndex={0}
        role="group"
        aria-roledescription="traces"
        aria-label={`Activity over time of ${rows.length} ${rows.length === 1 ? 'part' : 'parts'}. Left and right step through time, up and down move between parts.`}
        aria-describedby={`${uid}-said`}
        onKeyDown={keys}
      >
        <div className="tf-events" aria-hidden ref={box}>
          {events.map((e, i) => (
            <button
              type="button"
              key={`${e.at_ms}-${i}`}
              className="tf-event"
              style={{left: `${(xOf(e.at_ms) / width) * 100}%`}}
              title={`${e.at_ms} ms, ${e.text}`}
              tabIndex={-1}
              onClick={() => onTime?.(e.at_ms)}
            >
              <span>{e.at_ms} ms</span>
            </button>
          ))}
        </div>
        <ol className="tf-rows">
          {rows.map((name, r) => {
            const i = index.get(name)!;
            const max = scaleOf(i);
            const k = hover?.row === r ? hover.k : now;
            const v = k === null ? null : (series[i]?.[k] ?? null);
            const b = k === null || !baseline ? null : (baseline[i]?.[k] ?? null);
            const share = v !== null && b !== null ? relative(b, v) : null;
            const [bt, vt] = numberPair(b, v, num);
            return (
              <li
                key={name}
                className={`tf-row${name === marked ? ' marked' : ''}${r === focus ? ' focused' : ''}`}
                style={{'--i': Math.min(r, 24)} as React.CSSProperties}
              >
                <span className="tf-name">
                  <span>{name}</span>
                  {flags[name] && <small>{flags[name]}</small>}
                  {name === marked && !flags[name] && <small>moved most</small>}
                </span>
                <span className="tf-numbers">
                  {k !== null && hover?.row === r && <em>{t[k]} ms</em>}
                  {baseline ? (
                    <>
                      <span>
                        {bt} → {vt}
                      </span>
                      <strong>{percent(share)}</strong>
                    </>
                  ) : (
                    <strong>{vt}</strong>
                  )}
                </span>
                {onShown ? (
                  <button
                    type="button"
                    className="icon-button tf-remove"
                    aria-label={`Stop drawing ${name}`}
                    onClick={() => onShown(shown.filter((n) => n !== name))}
                  >
                    <X size={13} aria-hidden />
                  </button>
                ) : (
                  <span />
                )}
                <div className="tf-plot">
                  <svg
                    width={width}
                    height={ROW_H}
                    role="img"
                    aria-label={said(name, now)}
                    onPointerMove={(e) => {
                      setHover({row: r, ...at(e)});
                      if (e.buttons === 1) onTime?.(t[at(e).k]);
                    }}
                    onPointerLeave={() => setHover(null)}
                    onPointerDown={(e) => {
                      e.currentTarget.setPointerCapture?.(e.pointerId);
                      onTime?.(t[at(e).k]);
                    }}
                    onPointerUp={(e) => e.currentTarget.releasePointerCapture?.(e.pointerId)}
                  >
                    {events.map((e, n) => (
                      <line
                        key={n}
                        className="tf-switch"
                        x1={xOf(e.at_ms)}
                        x2={xOf(e.at_ms)}
                        y1={0}
                        y2={ROW_H}
                      />
                    ))}
                    <RowLines
                      t={t}
                      base={baseline?.[i] ?? null}
                      ink={series[i] ?? []}
                      width={width}
                      max={max}
                    />
                    {hover?.row === r && (
                      <line className="tf-hover" x1={hover.x} x2={hover.x} y1={0} y2={ROW_H} />
                    )}
                    <text className="tf-max" x={4} y={10}>
                      {num(max)}
                    </text>
                  </svg>
                </div>
              </li>
            );
          })}
        </ol>
        <div className="tf-ticks" aria-hidden>
          {[0, 0.25, 0.5, 0.75, 1].map((f) => (
            <span key={f} style={{left: `${f * 100}%`}}>
              {Math.round(t0 + f * span)} ms
            </span>
          ))}
        </div>
        {nowX !== null && (
          <span className="tf-nowline" aria-hidden style={{left: `${(nowX / width) * 100}%`}} />
        )}
      </div>
      <p className="visually-hidden" id={`${uid}-said`} aria-live="polite">
        {said(focused, now)}
      </p>
      {!rows.length && (
        <p className="lab-empty-line">No part is drawn. Add one above, or pick one in the film.</p>
      )}
      {quiet > 0 && (
        <p className="lab-hint">
          {quiet.toLocaleString('en-GB')} more measured {quiet === 1 ? 'part' : 'parts'} did not
          move and {quiet === 1 ? 'is' : 'are'} not drawn. Add one by name to see it.
        </p>
      )}
      {shown.length > MAX_ROWS && (
        <p className="lab-hint">
          The first {MAX_ROWS} of {shown.length} chosen parts are drawn.
        </p>
      )}
      <figcaption>
        Mean activity of each part{units ? `, ${units}` : ''}, one sample every{' '}
        {t.length > 1 ? `${t[1] - t[0]} ms` : 'step'}. Each row has its own scale, with its top
        value at its left, unless one scale is chosen.{' '}
        {events.length ? 'The dashed lines, and the diamonds above them, mark the switches. ' : ''}
        Click or drag a row to move the red line, or step with the arrow keys.
      </figcaption>
    </figure>
  );
}
