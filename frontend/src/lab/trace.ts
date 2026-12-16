// Open loop over time, as plain data: the timetable the form keeps, the request it sends, what the
// server will refuse, a time estimate, and the numbers the traces and the film draw. The drawings
// (TraceFigure, ActivityFilm) take plain arrays, so a live view can feed them too.
import type {OpenLoopTraceRequest, TraceEvent} from '../api.gen.ts';
import type {Side} from './openloop.ts';

// ---- The report -----------------------------------------------------------------------------------

export type TracePart = {
  cell_type: string;
  super_class: string;
  cell_class: string;
  neurons: number;
  left: number;
  right: number;
  driven: boolean;
  manipulated_type: boolean;
};

// Per part, one value per sample (null where the part has no neuron, or no side).
export type Series = (number | null)[][];

export type TraceData = {
  t_ms: number[];
  parts: TracePart[];
  baseline: Series;
  manipulated: Series;
  baseline_left: (Series[number] | null)[];
  baseline_right: (Series[number] | null)[];
  manipulated_left: (Series[number] | null)[];
  manipulated_right: (Series[number] | null)[];
  rounded_decimals: number | null;
};

export type TraceAction = TraceEvent['action'];

// An event as the report gives it back: checked, in time order, with what it ended or replaced.
export type ResolvedEvent = {
  event: number;
  at_ms: number;
  action: TraceAction;
  cell_type: string;
  side: Side;
  value: number | null;
  text: string;
  neurons: number;
  ends?: {cell_type: string; side: string; mode?: string; value: number | null};
  replaces?: {cell_type: string; side: string; mode?: string; value: number | null}[];
};

export type TraceResult = {
  command: 'open-loop-trace';
  circuit: string;
  species?: string | null;
  dynamics: string;
  ms: number;
  average_ms: number;
  seed: number;
  record_every_ms: number;
  samples: number;
  drive: {cell_type: string; side: string; value: number}[];
  interventions: {cell_type: string; side: string; mode: string; value: number | null}[];
  events: ResolvedEvent[];
  trace: TraceData;
  rows: {
    cell_type: string;
    neurons: number;
    left: number;
    right: number;
    baseline: number;
    manipulated: number;
    change: number;
    change_left: number | null;
    change_right: number | null;
    driven: boolean;
    manipulated_type: boolean;
  }[];
  types_measured: number;
  units: string;
  labels: Record<string, string>;
  note: string;
  fitted_state?: {text?: string};
};

export const isTrace = (s: unknown): s is TraceResult =>
  !!s &&
  typeof s === 'object' &&
  (s as {command?: string}).command === 'open-loop-trace' &&
  !!(s as TraceResult).trace &&
  Array.isArray((s as TraceResult).trace.t_ms) &&
  Array.isArray((s as TraceResult).trace.parts);

// ---- The form's timetable -------------------------------------------------------------------------

export type SwitchRow = {at: number; action: TraceAction; name: string; side: Side; value: number};

export const ACTION_WORDS: Record<TraceAction, string> = {
  silence: 'Silence',
  scale: 'Scale ×',
  activate: 'Activate',
  release: 'Release',
  drive: 'Drive at',
  'stop-drive': 'Stop driving',
};
export const VALUED: TraceAction[] = ['scale', 'activate', 'drive'];

// The switch a new row starts as, after the last one.
export function blankSwitch(rows: SwitchRow[], ms: number): SwitchRow {
  const last = rows[rows.length - 1];
  const at = last
    ? Math.min(ms - 1, last.at + Math.max(1, Math.round(ms / 5)))
    : Math.round(ms * 0.4);
  return {
    at,
    action: last ? 'release' : 'silence',
    name: last?.name ?? '',
    side: last?.side ?? 'both',
    value: 0.5,
  };
}

// Watching a run that already has a change: the change starts part-way and ends later, so the
// first run shows the part going off and coming back.
export function startWatching(
  changes: {name: string; side: Side; mode: 'silence' | 'scale' | 'activate'; value: number}[],
  ms: number,
): {switches: SwitchRow[]; changes: typeof changes} {
  const first = changes.find((c) => c.name.trim());
  if (!first) return {switches: [], changes};
  const on = Math.round(ms * 0.4);
  const off = Math.max(on + 1, Math.round(ms * 0.7));
  return {
    switches: [
      {at: on, action: first.mode, name: first.name, side: first.side, value: first.value},
      {
        at: Math.min(ms - 1, off),
        action: 'release',
        name: first.name,
        side: first.side,
        value: 0.5,
      },
    ],
    changes: changes.filter((c) => c !== first),
  };
}

export function eventsOf(rows: SwitchRow[]): TraceEvent[] {
  return rows.map((r) => ({
    at_ms: Math.round(r.at),
    action: r.action,
    cell_type: r.name.trim(),
    side: r.side,
    ...(VALUED.includes(r.action) ? {value: r.value} : {}),
  }));
}

// What stops a timetable from being sent, in a sentence. The server checks it all again, with the
// brain's own cell types.
export function switchProblem(rows: SwitchRow[], ms: number): string | null {
  if (rows.length > 64) return 'A run holds at most 64 switches.';
  for (const [i, r] of rows.entries()) {
    const n = i + 1;
    if (!r.name.trim()) return `Choose a cell type for switch ${n}, or remove it.`;
    if (!Number.isInteger(r.at) || r.at < 0 || r.at >= ms)
      return `Switch ${n} is at ${r.at} ms. A switch happens from 0 to ${ms - 1} ms, within the run.`;
    if (r.action === 'scale' && !(r.value >= 0 && r.value <= 2))
      return `Switch ${n} scales by ${r.value}. Scaling takes a factor from 0 to 2.`;
    if (r.action === 'drive' && !(r.value >= 0 && r.value <= 1))
      return `Switch ${n} drives at ${r.value}. A drive is from 0 to 1.`;
    if (r.action === 'activate' && !(r.value > 0))
      return `Switch ${n} activates at ${r.value}. Activation needs a value above 0.`;
  }
  return null;
}

// The timetable drawn small in the form: for each part, when it is changed (bars) and when its
// drive is set (ticks), as shares of the run. Changes given without a time hold from 0.
export type TimetableLane = {
  name: string;
  bars: {from: number; to: number; mode: string}[];
  ticks: {at: number; action: TraceAction}[];
};
export function timetableLanes(
  changes: {name: string; side: Side; mode: string}[],
  rows: SwitchRow[],
  ms: number,
): TimetableLane[] {
  const lanes = new Map<string, TimetableLane>();
  const lane = (name: string) => {
    if (!lanes.has(name)) lanes.set(name, {name, bars: [], ticks: []});
    return lanes.get(name)!;
  };
  const open = new Map<string, {from: number; mode: string}>();
  for (const c of changes)
    if (c.name.trim()) open.set(`${c.name.trim()}|${c.side}`, {from: 0, mode: c.mode});
  for (const c of changes) if (c.name.trim()) lane(c.name.trim());
  const sorted = rows
    .map((r, i) => ({...r, i}))
    .filter((r) => r.name.trim())
    .sort((a, b) => a.at - b.at || a.i - b.i);
  for (const r of sorted) {
    const name = r.name.trim();
    const key = `${name}|${r.side}`;
    const at = Math.max(0, Math.min(ms, r.at));
    if (r.action === 'drive' || r.action === 'stop-drive') {
      lane(name).ticks.push({at: at / ms, action: r.action});
      continue;
    }
    // A switch of a part ends whatever was on for it: the same side, or both sides.
    for (const [k, on] of [...open]) {
      const [n, s] = k.split('|');
      if (n === name && (s === r.side || s === 'both' || r.side === 'both')) {
        if (at > on.from) lane(name).bars.push({from: on.from / ms, to: at / ms, mode: on.mode});
        open.delete(k);
      }
    }
    if (r.action !== 'release') open.set(key, {from: at, mode: r.action});
    else lane(name);
  }
  for (const [k, on] of open) {
    const name = k.split('|')[0];
    if (ms > on.from) lane(name).bars.push({from: on.from / ms, to: 1, mode: on.mode});
  }
  return [...lanes.values()];
}

// ---- Size and time, before it runs ----------------------------------------------------------------

// As the server's trace_plan: about 250 samples a run, at most 50,000 numbers (samples × parts).
export const TRACE_LIMITS = {cells: 50_000, samples: 1000, defaultSamples: 250, minSamples: 20};
const INTERVALS = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10_000];
const samplesOf = (ms: number, every: number) =>
  1 + Math.floor(ms / every) + (ms % every !== 0 ? 1 : 0);

export function tracePlan(
  ms: number,
  parts: number,
  every: number | null = null,
): {every: number; samples: number; problem: string | null} {
  const cap = TRACE_LIMITS.cells;
  if (every === null) {
    const least = Math.min(TRACE_LIMITS.minSamples, ms + 1);
    const pick = INTERVALS.find(
      (r) =>
        r <= Math.max(ms, 1) &&
        Math.floor(ms / r) <= TRACE_LIMITS.defaultSamples &&
        samplesOf(ms, r) * parts <= cap,
    );
    if (pick === undefined || samplesOf(ms, pick) < least)
      return {
        every: pick ?? ms,
        samples: samplesOf(ms, pick ?? ms),
        problem: `Measure fewer parts. ${parts.toLocaleString('en-GB')} parts is too many to watch over time, and at most ${Math.floor(cap / least).toLocaleString('en-GB')} fit.`,
      };
    return {every: pick, samples: samplesOf(ms, pick), problem: null};
  }
  const samples = samplesOf(ms, every);
  if (!(every >= 1 && every <= ms)) return {every, samples, problem: `Record every 1 to ${ms} ms.`};
  if (samples * parts > cap)
    return {
      every,
      samples,
      problem: `That is ${(samples * parts).toLocaleString('en-GB')} numbers, over the cap of ${cap.toLocaleString('en-GB')}. Record less often or measure fewer parts.`,
    };
  if (samples > TRACE_LIMITS.samples)
    return {
      every,
      samples,
      problem: `That is ${samples.toLocaleString('en-GB')} samples, over the cap of ${TRACE_LIMITS.samples.toLocaleString('en-GB')}. Record less often.`,
    };
  return {every, samples, problem: null};
}

// Seconds a trace takes here, roughly: two runs (with and without the changes), each step costing a
// little per connection. Measured on the reference laptop in December 2026, generous on purpose.
export function traceSeconds(
  circuit: {neurons?: number; connections?: number} | undefined,
  ms: number,
  dynamics: string,
): number | null {
  if (!circuit?.connections || !circuit.neurons) return null;
  const spiking = dynamics === 'spiking';
  const perStep = (spiking ? 0.15 : 0.04) + circuit.connections * (spiking ? 4.4e-6 : 3.6e-6);
  const load = 1 + circuit.neurons * 2e-5;
  return load + (2 * ms * perStep) / 1000;
}

export function aboutTime(seconds: number | null): string {
  if (seconds === null) return 'a moment';
  if (seconds < 5) return 'a few seconds';
  if (seconds < 50) return `about ${Math.round(seconds / 5) * 5} seconds`;
  const minutes = Math.round(seconds / 60);
  return minutes <= 1 ? 'about a minute' : `about ${minutes} minutes`;
}

export function traceRequest(
  base: Omit<OpenLoopTraceRequest, 'events' | 'record_every_ms'>,
  rows: SwitchRow[],
  every: string,
): OpenLoopTraceRequest {
  return {
    ...base,
    events: eventsOf(rows),
    ...(every.trim() ? {record_every_ms: Math.round(Number(every))} : {}),
  };
}

// ---- Reading the series ---------------------------------------------------------------------------

// The sample nearest a time (binary search over the sorted time axis).
export function sampleAt(t: number[], time: number): number {
  if (!t.length) return 0;
  let lo = 0;
  let hi = t.length - 1;
  if (time <= t[lo]) return lo;
  if (time >= t[hi]) return hi;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (t[mid] <= time) lo = mid;
    else hi = mid;
  }
  return time - t[lo] <= t[hi] - time ? lo : hi;
}

// How much each part moved away from its baseline, at its largest, over the whole run.
export function peakChange(baseline: Series, manipulated: Series): number[] {
  return manipulated.map((row, i) => {
    let peak = 0;
    for (let k = 0; k < row.length; k++) {
      const a = baseline[i]?.[k];
      const b = row[k];
      if (a === null || a === undefined || b === null) continue;
      peak = Math.max(peak, Math.abs(b - a));
    }
    return peak;
  });
}

// The parts drawn first: the driven, the changed by hand, then those that moved most, never more
// than `limit`. A short measure list is drawn whole.
export function defaultShown(trace: TraceData, limit = 8): string[] {
  const parts = trace.parts;
  if (parts.length <= limit) return parts.map((p) => p.cell_type);
  const peaks = peakChange(trace.baseline, trace.manipulated);
  const order = parts
    .map((p, i) => ({p, peak: peaks[i]}))
    .sort((a, b) => b.peak - a.peak || a.p.cell_type.localeCompare(b.p.cell_type));
  const picked: string[] = [];
  const add = (name: string, room: number) => {
    if (picked.length < room && !picked.includes(name)) picked.push(name);
  };
  // The driven and the changed take at most half the room; what moved most fills the rest.
  const half = Math.ceil(limit / 2);
  for (const p of parts) if (p.driven) add(p.cell_type, half);
  for (const p of parts) if (p.manipulated_type) add(p.cell_type, half);
  for (const o of order) if (o.peak > 0) add(o.p.cell_type, limit);
  for (const o of order) add(o.p.cell_type, limit);
  return picked;
}

// The largest value a set of rows reaches, for a shared scale; never 0.
export function seriesMax(rows: (Series[number] | null | undefined)[]): number {
  let max = 0;
  for (const row of rows) if (row) for (const v of row) if (v !== null && v > max) max = v;
  return max > 0 ? max : 1;
}

// The film's activity scale: the 98th percentile of every value, so one strongly driven part does
// not leave the rest pale. Values above it are painted at full depth.
export function activityScale(rows: (Series[number] | null | undefined)[]): number {
  const values: number[] = [];
  for (const row of rows) if (row) for (const v of row) if (v !== null && v > 0) values.push(v);
  if (!values.length) return 1;
  values.sort((a, b) => a - b);
  return values[Math.min(values.length - 1, Math.floor(values.length * 0.98))];
}

// ---- The film's layout ----------------------------------------------------------------------------

export type FilmPart = {
  key: string;
  label?: string;
  group: string;
  subgroup?: string;
  neurons?: number;
};
export type FilmGroup = {group: string; parts: number[]; runs: {subgroup: string; count: number}[]};

// Parts grouped as the Parts page groups them: by super class, the largest first and the unnamed
// last, then by class within each, then by name. Indices point into the given list.
export function groupParts(parts: FilmPart[]): FilmGroup[] {
  const size = new Map<string, number>();
  for (const p of parts) size.set(p.group, (size.get(p.group) ?? 0) + (p.neurons ?? 1));
  const groups = [...size.keys()].sort(
    (a, b) =>
      Number(a === '') - Number(b === '') ||
      (size.get(b) ?? 0) - (size.get(a) ?? 0) ||
      a.localeCompare(b),
  );
  return groups.map((group) => {
    const members = parts
      .map((p, i) => ({p, i}))
      .filter(({p}) => p.group === group)
      .sort(
        (a, b) =>
          Number(!a.p.subgroup) - Number(!b.p.subgroup) ||
          (a.p.subgroup ?? '').localeCompare(b.p.subgroup ?? '') ||
          a.p.key.localeCompare(b.p.key),
      );
    const runs: {subgroup: string; count: number}[] = [];
    for (const {p} of members) {
      const last = runs[runs.length - 1];
      const sub = p.subgroup ?? '';
      if (last && last.subgroup === sub) last.count++;
      else runs.push({subgroup: sub, count: 1});
    }
    return {group, parts: members.map((m) => m.i), runs};
  });
}

// A cell's size in the film for this many parts: large for a few, small for many.
export function cellSize(parts: number): number {
  if (parts <= 40) return 26;
  if (parts <= 120) return 20;
  if (parts <= 400) return 14;
  if (parts <= 1200) return 10;
  return 8;
}

// Where each cell sits: groups one after another, each with its name in a margin (or above it on a
// narrow screen), its cells wrapped in rows, a small gap between classes.
export type FilmLayout = {
  cells: {part: number; x: number; y: number}[];
  labels: {group: string; x: number; y: number; count: number}[];
  size: number;
  width: number;
  height: number;
};
export function filmLayout(groups: FilmGroup[], width: number, size: number): FilmLayout {
  // One group says nothing the title does not, so it has no name and no margin.
  const single = groups.length <= 1;
  const narrow = width < 520 || single;
  const margin = narrow ? 0 : Math.min(170, Math.max(110, width * 0.18));
  const gap = Math.max(2, Math.round(size / 6));
  // A group's name takes up to two lines beside it, so a short group keeps that much height.
  const labelHeight = narrow ? 0 : 30;
  const step = size + gap;
  const room = Math.max(step, width - margin);
  const perRow = Math.max(1, Math.floor((room + gap) / step));
  const cells: FilmLayout['cells'] = [];
  const labels: FilmLayout['labels'] = [];
  let y = 0;
  for (const g of groups) {
    if (single) {
      // no label
    } else if (narrow) {
      labels.push({group: g.group, x: 0, y, count: g.parts.length});
      y += 18;
    } else labels.push({group: g.group, x: 0, y, count: g.parts.length});
    let col = 0;
    let row = 0;
    let k = 0;
    for (const run of g.runs) {
      // A class starts on a fresh half-step when there is room, so classes read as runs.
      if (k > 0 && col > 0 && col + Math.min(run.count, 2) <= perRow) col += 0.5;
      for (let j = 0; j < run.count; j++) {
        if (col + 1 > perRow + 1e-9) {
          col = 0;
          row++;
        }
        cells.push({part: g.parts[k], x: margin + col * step, y: y + row * step});
        col++;
        k++;
      }
    }
    y += Math.max((row + 1) * step, labelHeight) + Math.max(10, size);
  }
  return {cells, labels, size, width, height: Math.max(step, y - Math.max(10, size))};
}

// ---- Colour, read by every eye -------------------------------------------------------------------

// A value's tone from 0 to 1 on a square-root scale, so faint activity still shows beside strong.
export function tone(value: number | null | undefined, max: number): number {
  if (value === null || value === undefined || !(max > 0)) return 0;
  return Math.sqrt(Math.min(1, Math.max(0, Math.abs(value) / max)));
}

const rgb = (hex: string): [number, number, number] => {
  const m = hex.trim().match(/^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})/i);
  return m ? [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)] : [128, 128, 128];
};

// Between two theme colours, as an rgb() string for a canvas.
export function mix(from: string, to: string, t: number): string {
  const a = rgb(from);
  const b = rgb(to);
  const k = Math.max(0, Math.min(1, t));
  return `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * k)).join(',')})`;
}
