import {useEffect, useRef, useState, type KeyboardEvent} from 'react';
import {Pause, Play, SkipBack} from 'lucide-react';
import {sampleAt} from './trace';
import type {TraceEventMark} from './TraceFigure';

// The film's time: play and pause, a track to drag with the switches marked on it, and "now" as a
// red playhead. Space plays, the arrow keys step a sample (with Shift, ten). Nothing plays by itself.
// Under reduced motion playing moves in steps instead of gliding, the speed setting their pace.

export const reducedMotion = () =>
  typeof window !== 'undefined' &&
  typeof window.matchMedia === 'function' &&
  window.matchMedia('(prefers-reduced-motion: reduce)').matches;

const SPEEDS = [
  {label: 'Slow', seconds: 16},
  {label: 'Steady', seconds: 8},
  {label: 'Quick', seconds: 4},
];

export type TimeScrubberProps = {
  t: number[];
  time: number;
  onTime: (ms: number) => void;
  events?: TraceEventMark[];
  label?: string;
};

export function TimeScrubber({t, time, onTime, events = [], label = 'Time'}: TimeScrubberProps) {
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const k = sampleAt(t, time);
  const t0 = t[0] ?? 0;
  const t1 = t[t.length - 1] ?? 1;
  const span = t1 - t0 || 1;
  const clock = useRef({time, last: 0});
  clock.current.time = time;
  const handler = useRef(onTime);
  handler.current = onTime;

  useEffect(() => {
    if (!playing) return;
    const calm = reducedMotion();
    const runFor = SPEEDS[speed].seconds * 1000;
    let frame = 0;
    let timer = 0;
    const onTime = (ms: number) => handler.current(ms);
    if (clock.current.time >= t1) {
      clock.current.time = t0;
      onTime(t0);
    }
    if (calm) {
      // One step at a time, the chosen speed setting how far apart.
      timer = window.setInterval(() => {
        const at = sampleAt(t, clock.current.time);
        if (at >= t.length - 1) {
          setPlaying(false);
          return;
        }
        onTime(t[Math.min(t.length - 1, at + Math.max(1, Math.round(t.length / 40)))]);
      }, SPEEDS[speed].seconds * 32); // slow, steady or quick: half a second down to an eighth
      return () => window.clearInterval(timer);
    }
    clock.current.last = performance.now();
    const tick = (stamp: number) => {
      const dt = stamp - clock.current.last;
      clock.current.last = stamp;
      const next = Math.min(t1, clock.current.time + (dt / runFor) * span);
      clock.current.time = next;
      onTime(next);
      if (next >= t1) {
        setPlaying(false);
        return;
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, speed, t, t0, t1, span]);

  const step = (by: number) => {
    setPlaying(false);
    onTime(t[Math.min(t.length - 1, Math.max(0, k + by))]);
  };
  const keys = (e: KeyboardEvent<HTMLElement>) => {
    if (e.key === ' ' || e.key === 'k') {
      e.preventDefault();
      setPlaying((p) => !p);
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') {
      e.preventDefault();
      step(e.shiftKey ? -10 : -1);
    } else if (e.key === 'ArrowRight' || e.key === 'ArrowUp') {
      e.preventDefault();
      step(e.shiftKey ? 10 : 1);
    } else if (e.key === 'Home') {
      e.preventDefault();
      step(-t.length);
    } else if (e.key === 'End') {
      e.preventDefault();
      step(t.length);
    }
  };
  const share = (ms: number) => ((ms - t0) / span) * 100;

  return (
    <div className="scrubber" data-playing={playing ? '' : undefined}>
      <button
        type="button"
        className="scrubber-play"
        aria-label={playing ? 'Pause' : 'Play'}
        aria-pressed={playing}
        onClick={() => setPlaying((p) => !p)}
        onKeyDown={keys}
      >
        {playing ? <Pause size={15} aria-hidden /> : <Play size={15} aria-hidden />}
      </button>
      <button
        type="button"
        className="icon-button scrubber-back"
        aria-label="Back to the start"
        onClick={() => step(-t.length)}
      >
        <SkipBack size={14} aria-hidden />
      </button>
      <div className="scrubber-track">
        <div className="scrubber-rail" aria-hidden>
          <span
            className="scrubber-done"
            style={{transform: `scaleX(${share(t[k] ?? t0) / 100})`}}
          />
          {events.map((e, i) => (
            <i key={i} className="scrubber-switch" style={{left: `${share(e.at_ms)}%`}} />
          ))}
          <span
            className="scrubber-head"
            style={{left: `clamp(1px, ${share(t[k] ?? t0)}%, calc(100% - 1px))`}}
          />
        </div>
        <input
          type="range"
          min={0}
          max={Math.max(0, t.length - 1)}
          step={1}
          value={k}
          aria-label={label}
          aria-valuetext={`${t[k] ?? 0} ms of ${t1} ms`}
          onChange={(e) => {
            setPlaying(false);
            onTime(t[Number(e.target.value)]);
          }}
          onKeyDown={(e) => {
            if (e.key === ' ' || e.key === 'k') keys(e);
          }}
        />
      </div>
      <output className="scrubber-time" aria-live="off">
        <strong>{t[k] ?? 0}</strong> <span>of {t1} ms</span>
      </output>
      <label className="lab-field inline scrubber-speed">
        <span className="visually-hidden">Playing speed</span>
        <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
          {SPEEDS.map((s, i) => (
            <option key={s.label} value={i}>
              {s.label}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}
