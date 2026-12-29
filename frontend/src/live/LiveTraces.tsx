import {useEffect, useId, useMemo, useRef, type KeyboardEvent, type PointerEvent} from 'react';
import {Pin, PinOff, X} from 'lucide-react';
import {num, percent, relative} from '../lab/lab';
import {useWidth} from '../lab/parts';
import {useThemeColors, withAlpha} from '../useThemeColors';
import {msWords, steadyMs} from './livebrain';
import type {LiveRun} from './useLiveRun';

// Activity against time as the run goes, one ruled row per part: the run without the changes as a
// quiet grey line and the run with them in ink, each switch as a dashed rule with its words above,
// and the time shown now as a thin ink rule at the right where the newest point sits. Drawn on canvas
// from the run's history at each animation frame, so a growing series costs no React render. Drag a
// row, or use the arrow keys, to look back; End returns to now.

export type TraceRow = {name: string; flag: string; switched: boolean; pinned: boolean};

const ROW_H = 54;
const PAD = 7;
const AXIS_H = 34;
const reducedMotion = () =>
  typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

export function LiveTraces({
  run,
  rows,
  windowMs,
  look,
  setLook,
  onPin,
  onDrop,
}: {
  run: LiveRun;
  rows: TraceRow[];
  windowMs: number;
  // The end of the window when looking back, or null to follow the time shown.
  look: number | null;
  setLook: (end: number | null) => void;
  onPin: (name: string, pinned: boolean) => void;
  onDrop: (name: string) => void;
}) {
  const uid = useId().replace(/:/g, '');
  const colors = useThemeColors();
  const [box, measured] = useWidth<HTMLDivElement>(560);
  const width = Math.max(140, Math.round(measured));
  const canvases = useRef<(HTMLCanvasElement | null)[]>([]);
  const axis = useRef<HTMLCanvasElement>(null);
  const numbers = useRef<(HTMLSpanElement | null)[]>([]);
  const index = useMemo(
    () => new Map(run.info.parts.map((p, i) => [p.cell_type, i])),
    [run.info.parts],
  );
  const scales = useRef(new Map<string, number>());
  const state = useRef({rows, windowMs, look, colors, width});
  state.current = {rows, windowMs, look, colors, width};
  const drag = useRef<{x: number; end: number} | null>(null);

  useEffect(() => {
    let frame = 0;
    let lastKey = '';
    let lastNumbers = -Infinity;
    let numbersKey = '';
    const paint = () => {
      frame = requestAnimationFrame(paint);
      const s = state.current;
      const h = run.history;
      const now = run.playhead;
      const end = s.look ?? now;
      // A window fills from the left until the run is longer than it, then scrolls.
      const span = s.windowMs > 0 ? s.windowMs : Math.max(h.last, run.every * 20);
      const from = s.windowMs > 0 ? Math.max(0, end - span) : 0;
      const to = from + span;
      const key = `${now}|${end}|${span}|${s.rows.map((r) => r.name).join(',')}|${s.width}|${run.events.length}|${h.count}|${s.colors.ink}`;
      // The last canvas paint can land inside the numeric readout throttle. Keep the
      // pending reading until it has actually reached the DOM, even when time stops.
      const t = performance.now();
      const refresh = key !== numbersKey && (now === h.last || t - lastNumbers > 180);
      if (key === lastKey && !refresh) return;
      lastKey = key;
      let moving = false;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const W = s.width;
      const x = (t: number) => ((t - from) / (to - from)) * W;
      const c = s.colors;
      // The axis above the rows: ticks in ms and each switch as a diamond with its words.
      const ax = axis.current?.getContext('2d');
      if (axis.current && ax) {
        size(axis.current, W, AXIS_H, dpr);
        ax.setTransform(dpr, 0, 0, dpr, 0, 0);
        ax.clearRect(0, 0, W, AXIS_H);
        ax.font = '400 10px "IBM Plex Mono", ui-monospace, monospace';
        ax.textBaseline = 'alphabetic';
        ax.fillStyle = c.label;
        const step = tickStep(to - from, W);
        ax.strokeStyle = c.line;
        ax.lineWidth = 1;
        for (let t = Math.ceil(Math.max(0, from) / step) * step; t <= to; t += step) {
          const px = x(t);
          ax.textAlign = px < 24 ? 'left' : px > W - 24 ? 'right' : 'center';
          ax.fillText(msWords(t), px, AXIS_H - 4);
        }
        const taken: [number, number][] = [];
        for (let i = run.events.length - 1; i >= 0; i--) {
          const e = run.events[i];
          if (e.at_ms < from || e.at_ms > to) continue;
          const px = x(e.at_ms);
          ax.fillStyle = c.ink;
          ax.beginPath();
          ax.moveTo(px, 4);
          ax.lineTo(px + 3.5, 7.5);
          ax.lineTo(px, 11);
          ax.lineTo(px - 3.5, 7.5);
          ax.closePath();
          ax.fill();
          const text = e.text;
          const tw = ax.measureText(text).width;
          const x0 = Math.min(W - tw - 2, Math.max(2, px + 6));
          if (taken.some(([a, b]) => x0 < b + 6 && x0 + tw > a - 6)) continue;
          taken.push([x0, x0 + tw]);
          ax.textAlign = 'left';
          ax.fillStyle = c.muted;
          ax.fillText(text, x0, 11 + 0.5);
        }
      }
      // Each row: the floor, the switches, the quiet line and the ink line, and the time shown now.
      s.rows.forEach((row, r) => {
        const canvas = canvases.current[r];
        const i = index.get(row.name);
        const ctx = canvas?.getContext('2d');
        if (!canvas || !ctx || i === undefined) return;
        size(canvas, W, ROW_H, dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, W, ROW_H);
        const w = h.window(i, Math.max(from, h.first), Math.min(to, h.last));
        let top = 0;
        for (let k = 0; k < w.t.length; k++) top = Math.max(top, w.base[k], w.with[k]);
        const want = top > 0 ? top * 1.12 : 1;
        const was = scales.current.get(row.name) ?? want;
        const next = reducedMotion() ? want : was + (want - was) * 0.2;
        const settled = Math.abs(next - want) < want * 1e-3;
        if (!settled) moving = true;
        scales.current.set(row.name, settled ? want : next);
        const max = scales.current.get(row.name)!;
        const y = (v: number) => PAD + (1 - Math.min(1, Math.max(0, v / max))) * (ROW_H - 2 * PAD);
        ctx.strokeStyle = c.line;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(0, ROW_H - PAD + 0.5);
        ctx.lineTo(W, ROW_H - PAD + 0.5);
        ctx.stroke();
        ctx.setLineDash([3, 3]);
        for (const e of run.events) {
          if (e.at_ms < from || e.at_ms > to) continue;
          ctx.strokeStyle = e.cell_type === row.name ? withAlpha(c.ink, 0.7) : c.lineStrong;
          ctx.beginPath();
          ctx.moveTo(Math.round(x(e.at_ms)) + 0.5, 0);
          ctx.lineTo(Math.round(x(e.at_ms)) + 0.5, ROW_H);
          ctx.stroke();
        }
        ctx.setLineDash([]);
        const line = (values: number[], stroke: string, widthPx: number) => {
          ctx.strokeStyle = stroke;
          ctx.lineWidth = widthPx;
          ctx.lineJoin = 'round';
          ctx.beginPath();
          let pen = false;
          for (let k = 0; k < w.t.length; k++) {
            const v = values[k];
            if (!Number.isFinite(v) || w.t[k] > now) {
              pen = false;
              continue;
            }
            if (pen) ctx.lineTo(x(w.t[k]), y(v));
            else ctx.moveTo(x(w.t[k]), y(v));
            pen = true;
          }
          // To the time shown, between its two samples.
          if (pen && now >= from && now <= to && now < h.last + 1e-9) {
            const v = run.history.mean(values === w.with ? 1 : 0, i, now);
            if (Number.isFinite(v)) ctx.lineTo(x(now), y(v));
          }
          ctx.stroke();
        };
        line(w.base, c.faint, 1.4);
        line(w.with, c.ink, 1.6);
        if (now >= from && now <= to) {
          const px = Math.min(W - 1, Math.max(1, x(now)));
          ctx.strokeStyle = withAlpha(c.ink, 0.35);
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(Math.round(px) + 0.5, 0);
          ctx.lineTo(Math.round(px) + 0.5, ROW_H);
          ctx.stroke();
          const v = h.mean(1, i, now);
          if (Number.isFinite(v)) {
            ctx.fillStyle = c.ink;
            ctx.beginPath();
            ctx.arc(px, y(v), 2.6, 0, Math.PI * 2);
            ctx.fill();
          }
        }
        ctx.fillStyle = c.label;
        ctx.font = '400 9.5px "IBM Plex Mono", ui-monospace, monospace';
        ctx.textAlign = 'left';
        if (top > 0) ctx.fillText(num(max / 1.12), 3, 10);
      });
      if (moving) lastKey = ''; // the scales are still easing: draw again next frame
      // The numbers beside each row, a few times a second.
      if (refresh) {
        numbersKey = key;
        lastNumbers = t;
        s.rows.forEach((row, r) => {
          const el = numbers.current[r];
          const i = index.get(row.name);
          if (!el || i === undefined) return;
          const at = Math.min(end, h.last);
          el.dataset.atMs = String(steadyMs(at));
          const b = h.mean(0, i, at);
          const v = h.mean(1, i, at);
          const share = relative(b, v);
          const text = `${num(b)} → ${num(v)} ${Number.isFinite(b) && Number.isFinite(v) ? percent(share) : ''}`;
          if (el.textContent !== text) el.textContent = text;
        });
      }
    };
    frame = requestAnimationFrame(paint);
    return () => cancelAnimationFrame(frame);
  }, [run, index]);

  // Looking back: drag a row, or the arrow keys.
  const span = windowMs > 0 ? windowMs : Math.max(run.history.last, run.every * 20);
  const clampEnd = (end: number) =>
    Math.max(Math.min(span, run.history.last), Math.min(run.playhead, end));
  const keys = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.target !== e.currentTarget) return;
    const step = span * (e.shiftKey ? 0.5 : 0.1);
    const end = look ?? run.playhead;
    const moves: Record<string, () => void> = {
      ArrowLeft: () => setLook(clampEnd(end - step)),
      ArrowRight: () => {
        const next = end + step;
        setLook(next >= run.playhead - 1e-9 ? null : clampEnd(next));
      },
      Home: () => setLook(clampEnd(span)),
      End: () => setLook(null),
    };
    if (moves[e.key]) {
      e.preventDefault();
      moves[e.key]();
    }
  };
  const down = (e: PointerEvent<HTMLDivElement>) => {
    if ((e.target as Element).closest('button')) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = {x: e.clientX, end: look ?? run.playhead};
  };
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (!drag.current) return;
    const dt = ((e.clientX - drag.current.x) / Math.max(1, width)) * span;
    const next = drag.current.end - dt;
    setLook(next >= run.playhead - 1e-9 ? null : clampEnd(next));
  };
  const up = () => {
    drag.current = null;
  };

  return (
    <div
      className="lt-body"
      tabIndex={0}
      role="group"
      aria-roledescription="traces"
      aria-label={`Activity of ${rows.length} ${rows.length === 1 ? 'part' : 'parts'} against time. Left and right look back and forward, End returns to now.`}
      aria-describedby={`${uid}-said`}
      onKeyDown={keys}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
      data-looking={look !== null || undefined}
    >
      <div className="lt-axis">
        <span />
        <canvas ref={axis} style={{width: '100%', height: AXIS_H}} aria-hidden />
        <span />
      </div>
      <ol className="lt-rows">
        {rows.map((row, r) => (
          <li
            key={row.name}
            className="lt-row"
            style={{'--i': Math.min(r, 16)} as React.CSSProperties}
          >
            <span className="lt-name">
              {row.switched && <span className="lt-switched" title="Switched by hand now" />}
              <span className="lt-part">{row.name}</span>
              {row.flag && <small>{row.flag}</small>}
            </span>
            <div className="lt-plot" ref={r === 0 ? box : undefined}>
              <canvas
                ref={(el) => {
                  canvases.current[r] = el;
                }}
                style={{width: '100%', height: ROW_H}}
                aria-hidden
              />
            </div>
            <span className="lt-numbers">
              <span
                ref={(el) => {
                  numbers.current[r] = el;
                }}
              />
            </span>
            <span className="lt-row-tools">
              <button
                type="button"
                className="icon-button"
                aria-label={row.pinned ? `Unpin ${row.name}` : `Keep ${row.name} drawn`}
                aria-pressed={row.pinned}
                title={row.pinned ? 'Unpin' : 'Keep it drawn'}
                onClick={() => onPin(row.name, !row.pinned)}
              >
                {row.pinned ? <PinOff size={13} aria-hidden /> : <Pin size={13} aria-hidden />}
              </button>
              {row.pinned && (
                <button
                  type="button"
                  className="icon-button"
                  aria-label={`Stop drawing ${row.name}`}
                  onClick={() => onDrop(row.name)}
                >
                  <X size={13} aria-hidden />
                </button>
              )}
            </span>
          </li>
        ))}
      </ol>
      <p className="visually-hidden" id={`${uid}-said`}>
        Each row shows one part’s mean activity. The grey line is the run without the changes and
        the ink line the run with them.
      </p>
    </div>
  );
}

function size(canvas: HTMLCanvasElement, w: number, h: number, dpr: number) {
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }
}

// A round step between time ticks, about every 90 pixels.
function tickStep(span: number, width: number): number {
  const raw = (span / Math.max(1, width)) * 90;
  const power = 10 ** Math.floor(Math.log10(Math.max(raw, 1e-9)));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * power >= raw) return Math.max(1, m * power);
  return 10 * power;
}
