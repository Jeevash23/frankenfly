import {useEffect, useId, useMemo, useRef, useState, type KeyboardEvent} from 'react';
import {num, signed} from './lab';
import {useWidth} from './parts';
import {groupLabel} from '../parts/parts';
import {useThemeColors} from '../useThemeColors';
import {
  cellSize,
  filmLayout,
  groupParts,
  mix,
  sampleAt,
  activityScale,
  tone,
  type FilmPart,
  type Series,
} from './trace';
import {TimeScrubber} from './TimeScrubber';
import type {TraceEventMark} from './TraceFigure';

// The film: every part as a cell, grouped by super class and then class as the Parts page groups
// them, painted by its activity at "now" (ink on paper), or by its change against the baseline
// (ink where it rose, hatched cobalt where it fell). Drawn on a canvas, so a whole fly circuit
// stays quick. The scrubber above it moves the same "now" as the traces. Space plays and the arrow
// keys step; hovering a cell gives its numbers, and clicking one draws it in the traces.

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
  // Parts outlined in the film (those drawn in the traces).
  chosen?: string[];
  onPick?: (key: string) => void;
  units?: string;
  // "group" for region-level brains, "super class" otherwise.
  groupWord?: string;
};

type Mode = 'activity' | 'change';
// Room around the cells for the outline of a chosen or hovered one.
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
  units,
  groupWord = 'super class',
}: ActivityFilmProps) {
  const uid = useId().replace(/:/g, '');
  const colors = useThemeColors();
  const [box, width] = useWidth<HTMLDivElement>(720);
  const [mode, setMode] = useState<Mode>('activity');
  const [hover, setHover] = useState<number | null>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const k = sampleAt(t, time);
  const change = mode === 'change' && !!baseline;

  const groups = useMemo(() => groupParts(parts), [parts]);
  const size = cellSize(parts.length);
  const layout = useMemo(
    () => filmLayout(groups, Math.max(200, width) - 2 * INSET, size),
    [groups, width, size],
  );
  const scale = useMemo(() => {
    if (!baseline) return {activity: activityScale(series), change: 1};
    let biggest = 0;
    for (let i = 0; i < series.length; i++)
      for (let j = 0; j < (series[i]?.length ?? 0); j++) {
        const a = baseline[i]?.[j];
        const b = series[i]?.[j];
        if (a !== null && a !== undefined && b !== null && b !== undefined)
          biggest = Math.max(biggest, Math.abs(b - a));
      }
    return {activity: activityScale([...series, ...baseline]), change: biggest > 0 ? biggest : 1};
  }, [series, baseline]);
  const chosenSet = useMemo(() => new Set(chosen), [chosen.join('\u0000')]);

  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const ratio = window.devicePixelRatio || 1;
    c.width = Math.round((layout.width + 2 * INSET) * ratio);
    c.height = Math.round((layout.height + 2 * INSET) * ratio);
    const g = c.getContext('2d');
    if (!g) return;
    g.setTransform(ratio, 0, 0, ratio, INSET * ratio, INSET * ratio);
    g.clearRect(-INSET, -INSET, layout.width + 2 * INSET, layout.height + 2 * INSET);
    const s = layout.size;
    const empty = mix(colors.canvas, colors.ink, 0.05);
    for (const cell of layout.cells) {
      const i = cell.part;
      const v = series[i]?.[k] ?? null;
      let fill = empty;
      let fell = false;
      if (change) {
        const b = baseline![i]?.[k] ?? null;
        if (v !== null && b !== null) {
          const d = v - b;
          fell = d < 0;
          const shade = tone(d, scale.change);
          fill = mix(colors.canvas, fell ? colors.cobalt : colors.ink, 0.05 + 0.95 * shade);
        }
      } else if (v !== null)
        fill = mix(colors.canvas, colors.ink, 0.05 + 0.95 * tone(v, scale.activity));
      g.fillStyle = fill;
      g.fillRect(cell.x, cell.y, s, s);
      if (fell && s >= 8) {
        // Hatching says "fell" without the colour, as the Parts matrix hatches what inhibits.
        g.save();
        g.beginPath();
        g.rect(cell.x, cell.y, s, s);
        g.clip();
        g.strokeStyle = colors.canvas;
        g.globalAlpha = 0.55;
        g.lineWidth = 1;
        for (let d = -s; d < s; d += 4) {
          g.beginPath();
          g.moveTo(cell.x + d, cell.y + s);
          g.lineTo(cell.x + d + s, cell.y);
          g.stroke();
        }
        g.restore();
      }
      if (chosenSet.has(parts[i].key)) {
        // Drawn in the traces: an outline round a large cell, a rule under a small one.
        g.fillStyle = colors.ink;
        if (s >= 14) {
          g.strokeStyle = colors.ink;
          g.lineWidth = 1;
          g.strokeRect(cell.x - 2.5, cell.y - 2.5, s + 5, s + 5);
        } else g.fillRect(cell.x, cell.y + s + 0.5, s, 1.5);
      }
    }
    if (hover !== null) {
      const cell = layout.cells.find((c) => c.part === hover);
      if (cell) {
        g.strokeStyle = colors.ink;
        g.lineWidth = 2;
        g.strokeRect(cell.x - 2, cell.y - 2, s + 4, s + 4);
      }
    }
  }, [layout, series, baseline, k, change, colors, scale, chosenSet, hover, parts]);

  const cellAt = (e: {clientX: number; clientY: number; currentTarget: HTMLCanvasElement}) => {
    const r = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - r.left - INSET;
    const y = e.clientY - r.top - INSET;
    const s = layout.size;
    const found = layout.cells.find((c) => x >= c.x && x < c.x + s && y >= c.y && y < c.y + s);
    return found ? found.part : null;
  };
  const shown = hover !== null ? parts[hover] : null;
  const shownCell = hover !== null ? layout.cells.find((c) => c.part === hover) : null;
  const value = hover !== null ? (series[hover]?.[k] ?? null) : null;
  const before = hover !== null && baseline ? (baseline[hover]?.[k] ?? null) : null;
  const keys = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.target !== e.currentTarget) return;
    const by = e.shiftKey ? 10 : 1;
    if (e.key === ' ') {
      e.preventDefault();
      (e.currentTarget.querySelector('.scrubber-play') as HTMLButtonElement | null)?.click();
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      onTime(t[Math.max(0, k - by)]);
    } else if (e.key === 'ArrowRight') {
      e.preventDefault();
      onTime(t[Math.min(t.length - 1, k + by)]);
    }
  };

  return (
    <figure className="lab-figure activity-film">
      <div
        className="film-stage"
        tabIndex={0}
        role="group"
        aria-roledescription="film"
        aria-label={`The film of ${parts.length.toLocaleString('en-GB')} parts. Space plays, the arrow keys step.`}
        aria-describedby={`${uid}-said`}
        onKeyDown={keys}
      >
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
                Change against the baseline
              </button>
            </div>
          )}
        </div>
        <div className="film-canvas" ref={box} style={{height: layout.height + 2 * INSET}}>
          {layout.labels.map((l) => (
            <span
              key={l.group}
              className="film-group"
              style={{
                top: l.y + INSET,
                maxWidth: width < 520 ? '100%' : (layout.cells[0]?.x ?? 140),
              }}
            >
              {groupLabel(l.group, groupWord)} <small>{l.count.toLocaleString('en-GB')}</small>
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
          {shown && shownCell && (
            <div
              className="film-tip"
              style={{
                left: Math.max(
                  0,
                  Math.min(layout.width - 210, shownCell.x + layout.size + 8 + INSET),
                ),
                top: shownCell.y - 4 + INSET,
              }}
              aria-hidden
            >
              <strong>{shown.label ?? shown.key}</strong>
              <span>
                {groupLabel(shown.group, groupWord)}
                {shown.subgroup ? ` · ${shown.subgroup.replace(/_/g, ' ')}` : ''}
              </span>
              <span>
                {t[k]} ms · {num(value)}
                {baseline
                  ? ` (${signed(value !== null && before !== null ? value - before : null)})`
                  : ''}
              </span>
              {onPick && <span className="film-tip-hint">Click to draw it</span>}
            </div>
          )}
        </div>
      </div>
      <p className="visually-hidden" id={`${uid}-said`} aria-live="polite">
        {shown
          ? `${shown.label ?? shown.key} at ${t[k]} ms: ${num(value)}${baseline ? `, change ${signed(value !== null && before !== null ? value - before : null)}` : ''}.`
          : ''}
      </p>
      <FilmKey change={change} max={change ? scale.change : scale.activity} units={units} />
      <figcaption>
        Each cell is one part, painted at the time on the scrubber.{' '}
        {change
          ? 'Ink means it is more active than without the change, hatched blue less. Deeper is further.'
          : 'Deeper ink means more active. Pale cells are quiet.'}{' '}
        The scale is a square root, so faint activity still shows.{' '}
        {groups.length > 1
          ? `Parts are grouped by ${groupWord} and then by class.`
          : `The file gives no ${groupWord}, so the parts stand in one block${parts.some((x) => x.subgroup) ? ', by class' : ', by name'}.`}
        {onPick ? ' Click a cell to draw it in the traces.' : ''}
      </figcaption>
    </figure>
  );
}

function FilmKey({change, max, units}: {change: boolean; max: number; units?: string}) {
  const steps = [0, 0.25, 0.5, 0.75, 1];
  return (
    <div className="film-key" aria-label="Key">
      {change ? (
        <>
          <span className="lab-kicker">Change</span>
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
            {signed(-max)} fell · 0 · {signed(max)} rose
          </span>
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
