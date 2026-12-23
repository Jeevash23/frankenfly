import {useEffect, useId, useMemo, useRef, useState, type KeyboardEvent} from 'react';
import {num, signed} from './lab';
import {useWidth} from './parts';
import {groupLabel} from '../parts/parts';
import {useThemeColors} from '../useThemeColors';
import {
  MERGED,
  TILE_PARTS,
  activityScale,
  cellSize,
  filmLayout,
  groupParts,
  mix,
  sampleAt,
  shareSmallGroups,
  tone,
  type FilmPart,
  type Series,
} from './trace';
import {TimeScrubber} from './TimeScrubber';
import type {TraceEventMark} from './TraceFigure';

// The film: every part painted at "now", by its activity (ink on paper) or by how it differs from
// the run without the changes (ink where it rose, blue with a fine hatch where it fell). A few
// parts are named tiles. Many are cells on a canvas, grouped by super class and then class as the
// Parts page groups them, so a whole fly circuit stays quick. The scrubber moves the same "now" as
// the traces. With the cells focused, the arrow keys move between parts, comma and full stop step
// through time and Space plays, and the line under the film reads the part out.

export type ActivityFilmProps = {
  t: number[];
  parts: FilmPart[];
  // The run painted, per part (one value per sample).
  series: Series;
  // The run it is compared with, for the change view; without it there is no change view.
  baseline?: Series | null;
  events?: TraceEventMark[];
  time: number;
  onTime: (ms: number) => void;
  // Parts drawn in the traces, marked in the film.
  chosen?: string[];
  onPick?: (key: string) => void;
  // Parts whose change was set by hand: kept off the change scale and marked apart.
  apart?: string[];
  units?: string;
  // "group" for region-level brains, "super class" otherwise.
  groupWord?: string;
};

type Mode = 'activity' | 'change';
// Room around the cells for the mark of a chosen or focused one.
const INSET = 3;

export function ActivityFilm({
  t,
  parts,
  series,
  baseline = null,
  events = [],
  time,
  onTime,
  chosen = [],
  onPick,
  apart = [],
  units,
  groupWord = 'super class',
}: ActivityFilmProps) {
  const uid = useId().replace(/:/g, '');
  const colors = useThemeColors();
  const [box, width] = useWidth<HTMLDivElement>(720);
  const [mode, setMode] = useState<Mode>('activity');
  const [hover, setHover] = useState<number | null>(null);
  const [cursor, setCursor] = useState<number | null>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const k = sampleAt(t, time);
  const change = mode === 'change' && !!baseline;
  const tiles = parts.length <= TILE_PARTS;
  const apartSet = useMemo(() => new Set(apart), [apart.join('\u0000')]);
  const chosenSet = useMemo(() => new Set(chosen), [chosen.join('\u0000')]);

  const groups = useMemo(() => shareSmallGroups(groupParts(parts)), [parts]);
  const size = cellSize(parts.length);
  const layout = useMemo(
    () => filmLayout(groups, Math.max(200, width) - 2 * INSET, size),
    [groups, width, size],
  );
  // Reading order of the parts, for the keyboard: as the cells are laid out.
  const order = useMemo(() => layout.cells.map((c) => c.part), [layout]);
  const scale = useMemo(() => {
    let biggest = 0;
    if (baseline)
      for (let i = 0; i < series.length; i++) {
        if (apartSet.has(parts[i]?.key)) continue; // set by hand: their change would pale the rest
        for (let j = 0; j < (series[i]?.length ?? 0); j++) {
          const a = baseline[i]?.[j];
          const b = series[i]?.[j];
          if (a !== null && a !== undefined && b !== null && b !== undefined)
            biggest = Math.max(biggest, Math.abs(b - a));
        }
      }
    return {
      activity: activityScale(baseline ? [...series, ...baseline] : series),
      change: biggest > 0 ? biggest : 1,
    };
  }, [series, baseline, apartSet, parts]);

  const valueOf = (i: number) => series[i]?.[k] ?? null;
  const diffOf = (i: number) => {
    const v = series[i]?.[k] ?? null;
    const b = baseline?.[i]?.[k] ?? null;
    return v === null || b === null ? null : v - b;
  };
  // A part's paint: its tone, whether it fell, and the ink to write on it.
  const paint = (i: number) => {
    if (change) {
      const d = diffOf(i);
      if (d === null) return {fill: mix(colors.canvas, colors.ink, 0.05), fell: false, dark: false};
      const fell = d < 0;
      const shade = 0.05 + 0.95 * tone(d, scale.change);
      return {
        fill: mix(colors.canvas, fell ? colors.cobalt : colors.ink, shade),
        fell,
        dark: shade > 0.55,
      };
    }
    const v = valueOf(i);
    const shade = v === null ? 0.05 : 0.05 + 0.95 * tone(v, scale.activity);
    return {fill: mix(colors.canvas, colors.ink, shade), fell: false, dark: shade > 0.55};
  };

  useEffect(() => {
    const c = canvas.current;
    if (!c || tiles) return;
    const ratio = window.devicePixelRatio || 1;
    c.width = Math.round((layout.width + 2 * INSET) * ratio);
    c.height = Math.round((layout.height + 2 * INSET) * ratio);
    const g = c.getContext('2d');
    if (!g) return;
    g.setTransform(ratio, 0, 0, ratio, INSET * ratio, INSET * ratio);
    g.clearRect(-INSET, -INSET, layout.width + 2 * INSET, layout.height + 2 * INSET);
    const s = layout.size;
    const hatch = mix(colors.cobalt, colors.canvas, 0.45);
    for (const cell of layout.cells) {
      const i = cell.part;
      const {fill, fell, dark} = paint(i);
      g.fillStyle = fill;
      g.fillRect(cell.x, cell.y, s, s);
      if (fell && s >= 8) {
        // A fine hatch in a lighter blue says "fell" beside the colour, in both themes.
        g.save();
        g.beginPath();
        g.rect(cell.x, cell.y, s, s);
        g.clip();
        g.strokeStyle = hatch;
        g.lineWidth = 1;
        for (let d = -s; d < s; d += 4) {
          g.beginPath();
          g.moveTo(cell.x + d, cell.y + s);
          g.lineTo(cell.x + d + s, cell.y);
          g.stroke();
        }
        g.restore();
      }
      if (change && apartSet.has(parts[i].key)) {
        // Changed by hand: a dot, since its own change is off this scale.
        g.fillStyle = dark ? colors.canvas : colors.ink;
        g.beginPath();
        g.arc(cell.x + s / 2, cell.y + s / 2, Math.max(1.2, s / 6), 0, Math.PI * 2);
        g.fill();
      }
      if (chosenSet.has(parts[i].key)) {
        g.fillStyle = colors.ink;
        if (s >= 14) {
          g.strokeStyle = colors.ink;
          g.lineWidth = 1;
          g.strokeRect(cell.x - 2.5, cell.y - 2.5, s + 5, s + 5);
        } else g.fillRect(cell.x, cell.y + s + 0.5, s, 1.5);
      }
    }
    const lit = cursor ?? hover;
    if (lit !== null) {
      const cell = layout.cells.find((c) => c.part === lit);
      if (cell) {
        g.strokeStyle = colors.ink;
        g.lineWidth = 2;
        g.strokeRect(cell.x - 2, cell.y - 2, s + 4, s + 4);
      }
    }
  }, [
    layout,
    series,
    baseline,
    k,
    change,
    colors,
    scale,
    chosenSet,
    apartSet,
    hover,
    cursor,
    parts,
    tiles,
  ]);

  const cellAt = (e: {clientX: number; clientY: number; currentTarget: HTMLCanvasElement}) => {
    const r = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - r.left - INSET;
    const y = e.clientY - r.top - INSET;
    const s = layout.size;
    const found = layout.cells.find((c) => x >= c.x && x < c.x + s && y >= c.y && y < c.y + s);
    return found ? found.part : null;
  };
  const lit = cursor ?? hover;
  const readout = (i: number | null) => {
    if (i === null) return null;
    const p = parts[i];
    const v = valueOf(i);
    const d = diffOf(i);
    return {
      name: p.label ?? p.key,
      where: `${groupLabel(p.group, groupWord)}${p.subgroup ? ` · ${p.subgroup.replace(/_/g, ' ')}` : ''}`,
      value: `${num(v)}${baseline ? `, ${signed(d)} against the run without the changes` : ''}${apartSet.has(p.key) ? ', changed by hand' : ''}`,
    };
  };
  const shown = readout(lit);
  const keysOnCells = (e: KeyboardEvent<HTMLDivElement>) => {
    const by = e.shiftKey ? 10 : 1;
    const at = cursor === null ? -1 : order.indexOf(cursor);
    const go = (pos: number) => setCursor(order[Math.max(0, Math.min(order.length - 1, pos))]);
    const row = tiles ? 1 : layout.perRow;
    const moves: Record<string, () => void> = {
      ArrowRight: () => go(at + 1),
      ArrowLeft: () => go(Math.max(0, at - 1)),
      ArrowDown: () => go(at < 0 ? 0 : at + row),
      ArrowUp: () => go(at < 0 ? 0 : at - row),
      Home: () => go(0),
      End: () => go(order.length - 1),
      '.': () => onTime(t[Math.min(t.length - 1, k + by)]),
      ',': () => onTime(t[Math.max(0, k - by)]),
      Enter: () => cursor !== null && onPick?.(parts[cursor].key),
      ' ': () =>
        (
          e.currentTarget
            .closest('.activity-film')
            ?.querySelector('.scrubber-play') as HTMLButtonElement | null
        )?.click(),
    };
    if (moves[e.key]) {
      e.preventDefault();
      moves[e.key]();
    }
  };

  const merged = (l: {group: string; merged?: number}) => l.group === MERGED;
  return (
    <figure className="lab-figure activity-film">
      <div className="film-top">
        <TimeScrubber t={t} time={time} onTime={onTime} events={events} label="The film’s time" />
        {baseline && (
          <div className="segmented film-mode" role="group" aria-label="What the cells show">
            <button
              type="button"
              aria-pressed={mode === 'activity'}
              onClick={() => setMode('activity')}
            >
              Activity
            </button>
            <button
              type="button"
              aria-pressed={mode === 'change'}
              onClick={() => setMode('change')}
            >
              Difference from the run without the changes
            </button>
          </div>
        )}
      </div>
      <div
        className="film-cells"
        tabIndex={0}
        role="group"
        aria-roledescription="film"
        aria-label={`The film of ${parts.length.toLocaleString('en-GB')} parts. Arrow keys move between parts, comma and full stop step through time, Space plays, Enter draws the part in the traces.`}
        aria-describedby={`${uid}-said`}
        onKeyDown={keysOnCells}
        onBlur={() => setCursor(null)}
      >
        {tiles ? (
          <ol className="film-tiles" ref={box as unknown as React.Ref<HTMLOListElement>}>
            {order.map((i, n) => {
              const p = parts[i];
              const {fill, fell, dark} = paint(i);
              const first = n === 0 || parts[order[n - 1]].group !== p.group;
              return (
                <li
                  key={p.key}
                  className={first && groups.length > 1 ? 'film-tile-first' : undefined}
                >
                  {first && groups.length > 1 && (
                    <span className="film-tile-group">{groupLabel(p.group, groupWord)}</span>
                  )}
                  <button
                    type="button"
                    tabIndex={-1}
                    className={`film-tile${dark ? ' dark' : ''}${fell ? ' fell' : ''}${chosenSet.has(p.key) ? ' chosen' : ''}${lit === i ? ' lit' : ''}`}
                    style={{background: fill}}
                    onPointerEnter={() => setHover(i)}
                    onPointerLeave={() => setHover(null)}
                    onClick={() => onPick?.(p.key)}
                  >
                    <span className="film-tile-name">{p.label ?? p.key}</span>
                    <span className="film-tile-value">
                      {change ? signed(diffOf(i)) : num(valueOf(i))}
                      {change && apartSet.has(p.key) ? ' · by hand' : ''}
                    </span>
                  </button>
                </li>
              );
            })}
          </ol>
        ) : (
          <div className="film-canvas" ref={box} style={{height: layout.height + 2 * INSET}}>
            {layout.labels.map((l) => (
              <span
                key={l.group}
                className="film-group"
                style={{
                  top: l.y + INSET,
                  width: layout.margin ? layout.margin - 10 : '100%',
                }}
              >
                <span className="film-group-name">
                  {merged(l) ? `${l.merged} smaller groups` : groupLabel(l.group, groupWord)}
                </span>
                <small>
                  {l.count.toLocaleString('en-GB')} {l.count === 1 ? 'part' : 'parts'}
                </small>
              </span>
            ))}
            <canvas
              ref={canvas}
              style={{width: layout.width + 2 * INSET, height: layout.height + 2 * INSET}}
              onPointerMove={(e) => setHover(cellAt(e))}
              onPointerLeave={() => setHover(null)}
              onClick={(e) => {
                const part = cellAt(e);
                if (part !== null) onPick?.(parts[part].key);
              }}
              aria-hidden
            />
          </div>
        )}
      </div>
      <p className="film-readout" id={`${uid}-said`} aria-live="polite">
        <span className="film-readout-time">{t[k]} ms</span>
        {shown ? (
          <>
            <strong>{shown.name}</strong> <span>{shown.where}</span> <span>{shown.value}</span>
          </>
        ) : (
          <span>Point at a part, or focus the film and use the arrow keys, to read it here.</span>
        )}
      </p>
      <FilmKey
        change={change}
        max={change ? scale.change : scale.activity}
        units={units}
        apart={change && apart.length > 0}
      />
      <figcaption>
        Each {tiles ? 'tile' : 'cell'} is one part, painted at the time on the scrubber.{' '}
        {change
          ? 'Ink means more active than in the run without the changes. Blue with a fine hatch means less active. The deeper the colour, the larger the difference.'
          : 'Deeper ink means more active, and pale means quiet.'}{' '}
        The scale is a square root, so faint activity still shows
        {change ? '' : ', and the most active 2% are painted at full depth'}.{' '}
        {groups.length > 1
          ? groupWord === 'group'
            ? 'Regions are grouped as the Parts page groups them.'
            : 'Parts are grouped by super class and then by class, as on the Parts page.'
          : `The file gives no ${groupWord}, so the parts stand in one block${parts.some((x) => x.subgroup) ? ', by class' : ', by name'}.`}
        {onPick ? ' Click a part to draw it in the traces.' : ''}
      </figcaption>
    </figure>
  );
}

function FilmKey({
  change,
  max,
  units,
  apart,
}: {
  change: boolean;
  max: number;
  units?: string;
  apart: boolean;
}) {
  const steps = [0, 0.25, 0.5, 0.75, 1];
  return (
    <div className="film-key" aria-label="Key">
      {change ? (
        <>
          <span className="lab-kicker">Difference</span>
          <span className="film-ramp diverging" aria-hidden>
            {[...steps].reverse().map((s) => (
              <i
                key={`f${s}`}
                data-fell=""
                style={{'--k': `${5 + 95 * Math.sqrt(s)}%`} as React.CSSProperties}
              />
            ))}
            {steps.slice(1).map((s) => (
              <i
                key={`r${s}`}
                style={{'--k': `${5 + 95 * Math.sqrt(s)}%`} as React.CSSProperties}
              />
            ))}
          </span>
          <span className="film-key-ends">
            {signed(-max)} less active · 0 · {signed(max)} more active
          </span>
          {apart && <span className="film-key-ends">• changed by hand, off this scale</span>}
        </>
      ) : (
        <>
          <span className="lab-kicker">Activity</span>
          <span className="film-ramp" aria-hidden>
            {steps.map((s) => (
              <i key={s} style={{'--k': `${5 + 95 * Math.sqrt(s)}%`} as React.CSSProperties} />
            ))}
          </span>
          <span className="film-key-ends">
            0 to {num(max)} and above
            {units ? `, ${units}` : ''}
          </span>
        </>
      )}
    </div>
  );
}
