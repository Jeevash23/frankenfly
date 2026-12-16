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

// An event as the report gives it back: checked, in time order, with what it ended, replaced and
// left in force, side by side, and the same in words (effect).
type Item = {cell_type: string; side: string; mode?: string; value: number | null};
export type ResolvedEvent = {
  event: number;
  at_ms: number;
  action: TraceAction;
  cell_type: string;
  side: Side;
  value: number | null;
  text: string;
  neurons: number;
  effect?: string;
  ends?: Item[] | Item;
  replaces?: Item[];
  keeps?: Item[];
};

export type TraceRow = {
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
  measured?: 'named' | 'every';
  drive: {cell_type: string; side: string; value: number}[];
  interventions: {cell_type: string; side: string; mode: string; value: number | null}[];
  events: ResolvedEvent[];
  trace: TraceData;
  rows: TraceRow[];
  types_measured: number;
  units: string;
  labels: Record<string, string>;
  note: string;
  fitted_state?: {text?: string};
};

export const isTrace = (s: unknown): s is TraceResult =>
  !!s && typeof s === 'object' && (s as {command?: string}).command === 'open-loop-trace';

const isList = Array.isArray;
const finite = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

// What is wrong with a saved trace, in a sentence, or null when it can be drawn. A damaged report
// (a missing list, a short or null series, times out of order) is said, never drawn as NaN.
export function traceProblem(s: unknown): string | null {
  if (!isTrace(s)) return 'This is not an open-loop trace.';
  const r = s as Partial<TraceResult> & {trace?: Partial<TraceData>};
  const t = r.trace;
  if (!t || typeof t !== 'object') return 'This report has no series over time.';
  if (!isList(t.t_ms) || t.t_ms.length < 2 || !t.t_ms.every(finite))
    return 'Its time axis is missing or too short to draw.';
  for (let k = 1; k < t.t_ms.length; k++)
    if (!(t.t_ms[k] > t.t_ms[k - 1])) return 'Its sample times are not in order.';
  if (!isList(t.parts) || !t.parts.length) return 'It lists no measured parts.';
  if (!t.parts.every((p) => p && typeof p === 'object' && typeof p.cell_type === 'string'))
    return 'One of its parts has no name.';
  const n = t.parts.length;
  const samples = t.t_ms.length;
  const rowOk = (row: unknown) =>
    isList(row) && row.length === samples && row.every((v) => v === null || finite(v));
  for (const key of ['baseline', 'manipulated'] as const) {
    const rows = t[key];
    if (!isList(rows) || rows.length !== n || !rows.every(rowOk))
      return `Its series ${key === 'baseline' ? 'without' : 'with'} the changes are missing or damaged.`;
  }
  for (const key of [
    'baseline_left',
    'baseline_right',
    'manipulated_left',
    'manipulated_right',
  ] as const) {
    const rows = t[key];
    if (rows === undefined) continue;
    if (!isList(rows) || rows.length !== n || !rows.every((row) => row === null || rowOk(row)))
      return 'Its series by side are damaged.';
  }
  for (const key of ['events', 'rows', 'drive', 'interventions'] as const)
    if (!isList(r[key])) return `Its list of ${key === 'events' ? 'switches' : key} is missing.`;
  if (!r.events!.every((e) => e && finite(e.at_ms) && typeof e.text === 'string'))
    return 'One of its switches is damaged.';
  if (!r.rows!.every((row) => row && typeof row.cell_type === 'string'))
    return 'Its table of end values is damaged.';
  if (!finite(r.ms) || !finite(r.average_ms) || !finite(r.record_every_ms))
    return 'Its timing is missing.';
  return null;
}

// ---- The form's timetable -------------------------------------------------------------------------

// A switch as the form keeps it. A number field left empty or not a number is NaN, never 0, and the
// form says so before anything is sent.
export type SwitchRow = {at: number; action: TraceAction; name: string; side: Side; value: number};
type ChangeLike = {name: string; side: Side; mode: string; value: number};
type DriveLike = {cell_type: string; side?: Side; value: number};

export const ACTION_WORDS: Record<TraceAction, string> = {
  silence: 'Silence',
  scale: 'Scale ×',
  activate: 'Activate',
  release: 'Release',
  drive: 'Drive at',
  'stop-drive': 'Stop driving',
};
export const VALUED: TraceAction[] = ['scale', 'activate', 'drive'];

const PAST: Record<string, string> = {
  silence: 'silenced',
  scale: 'scaled',
  activate: 'activated',
  drive: 'driven',
};
const target = (name: string, side: string) => (side === 'both' ? name : `${name} (${side})`);
const covers = (a: string, b: string) => a === b || a === 'both' || b === 'both';

type Held = {name: string; side: string; mode: string; value: number | null; since: number};
export type TimetableBar = {
  from: number;
  to: number;
  mode: string;
  side: string;
  value: number | null;
};

// The timetable as the server will read it: a sentence for each switch it would refuse (null for
// the ones it takes), and the bars of what is held when. Sides work as on the server. A switch for
// one side leaves the other side of a both-sides change as it was, and a both-sides switch replaces
// both. Changes and drives given in the form hold from 0 ms.
export function checkTimetable(
  changes: ChangeLike[],
  drive: DriveLike[],
  rows: SwitchRow[],
  ms: number,
): {problems: (string | null)[]; bars: Map<string, TimetableBar[]>} {
  const problems: (string | null)[] = rows.map(() => null);
  const bars = new Map<string, TimetableBar[]>();
  const close = (h: Held, side: string, at: number) => {
    if (at <= h.since) return;
    if (!bars.has(h.name)) bars.set(h.name, []);
    bars.get(h.name)!.push({from: h.since, to: at, mode: h.mode, side, value: h.value});
  };
  const manip: Held[] = changes
    .filter((c) => c.name.trim())
    .map((c) => ({
      name: c.name.trim(),
      side: c.side,
      mode: c.mode,
      value: c.mode === 'silence' ? null : c.value,
      since: 0,
    }));
  const drives: Held[] = drive
    .filter((d) => d.cell_type.trim())
    .map((d) => ({
      name: d.cell_type.trim(),
      side: d.side ?? 'both',
      mode: 'drive',
      value: d.value,
      since: 0,
    }));
  for (const h of [...manip, ...drives]) if (!bars.has(h.name)) bars.set(h.name, []);
  const order = rows
    .map((r, i) => ({r, i}))
    .sort(
      (a, b) =>
        (Number.isFinite(a.r.at) ? a.r.at : 0) - (Number.isFinite(b.r.at) ? b.r.at : 0) ||
        a.i - b.i,
    );
  for (const {r, i} of order) {
    const n = i + 1;
    const name = r.name.trim();
    if (!name) {
      problems[i] = `Choose a cell type for switch ${n}, or remove it.`;
      continue;
    }
    if (!Number.isFinite(r.at)) {
      problems[i] = `Give switch ${n} a time in ms.`;
      continue;
    }
    if (!Number.isInteger(r.at)) {
      problems[i] = `Switch ${n} is at ${r.at} ms. Times are whole milliseconds.`;
      continue;
    }
    if (r.at < 0 || r.at >= ms) {
      problems[i] =
        `Switch ${n} is at ${r.at} ms, outside the ${ms} ms run. Switches happen from 0 to ${ms - 1} ms.`;
      continue;
    }
    if (VALUED.includes(r.action)) {
      if (!Number.isFinite(r.value)) {
        problems[i] = `Give switch ${n} a value.`;
        continue;
      }
      const v = r.value;
      if (r.action === 'scale' && !(v >= 0 && v <= 2)) {
        problems[i] = `Switch ${n} scales by ${v}. Scaling takes a factor from 0 to 2.`;
        continue;
      }
      if (r.action === 'drive' && !(v >= 0 && v <= 1)) {
        problems[i] = `Switch ${n} drives at ${v}. A drive is from 0 to 1.`;
        continue;
      }
      if (r.action === 'activate' && !(v > 0)) {
        problems[i] = `Switch ${n} activates at ${v}. Activation needs a value above 0.`;
        continue;
      }
    }
    const isDrive = r.action === 'drive' || r.action === 'stop-drive';
    const items = isDrive ? drives : manip;
    const on = items.filter((h) => h.name === name && covers(h.side, r.side));
    if (on.some((h) => h.since === r.at)) {
      problems[i] =
        `Switch ${n} changes ${target(name, r.side)} at ${r.at} ms, and so does ` +
        (r.at === 0 ? 'what the form holds from the start' : 'another switch') +
        '. Keep one, or move one to another time.';
      continue;
    }
    // Take one side (or both) out of what is held: a both-sides item keeps its other side.
    const take = () => {
      for (const h of on) {
        if (r.side === 'both' || h.side === r.side) {
          close(h, h.side, r.at);
          items.splice(items.indexOf(h), 1);
        } else {
          close(h, r.side, r.at);
          h.side = r.side === 'left' ? 'right' : 'left';
        }
      }
    };
    if (r.action === 'release' || r.action === 'stop-drive') {
      if (!on.length) {
        const what = isDrive ? 'driven' : 'changed';
        const others = items.filter((h) => h.name === name);
        problems[i] = others.length
          ? `Switch ${n} lets go of ${target(name, r.side)} at ${r.at} ms, but at that time only ${others.map((h) => target(h.name, h.side)).join(' and ')} is ${what}. Choose that side.`
          : `Switch ${n} lets go of ${name} at ${r.at} ms, but ${name} is not ${what} then.`;
        continue;
      }
      take();
    } else {
      const mode = isDrive ? 'drive' : r.action;
      const value = r.action === 'silence' ? null : r.value;
      const same = on.filter((h) => h.mode === mode && h.value === value);
      const sides = new Set(
        same.flatMap((h) => (h.side === 'both' ? ['left', 'right'] : [h.side])),
      );
      const need = r.side === 'both' ? ['left', 'right'] : [r.side];
      if (same.length && same.length === on.length && need.every((s) => sides.has(s))) {
        problems[i] =
          `Switch ${n} would make ${target(name, r.side)} ${PAST[mode]}${value === null ? '' : ` at ${value}`} from ${r.at} ms, and it already is. Remove the switch.`;
        continue;
      }
      take();
      items.push({name, side: r.side, mode, value, since: r.at});
    }
  }
  for (const h of [...manip, ...drives]) close(h, h.side, ms);
  return {problems, bars};
}

// The first sentence that stops a timetable from being sent, or null.
export function switchProblem(
  rows: SwitchRow[],
  ms: number,
  changes: ChangeLike[] = [],
  drive: DriveLike[] = [],
): string | null {
  if (rows.length > 64) return 'A run holds at most 64 switches.';
  return checkTimetable(changes, drive, rows, ms).problems.find((p) => p !== null) ?? null;
}

// A new switch row the server will take as it is: for a part already named, release it when it is
// changed then and silence it otherwise (or scale it, where neither fits), at the first free time
// after the last switch, and never one that makes an earlier row wrong. Without a
// part to name, a row with an empty name, which the form asks to fill in.
export function blankSwitch(
  rows: SwitchRow[],
  ms: number,
  changes: ChangeLike[] = [],
  drive: DriveLike[] = [],
): SwitchRow {
  const names = [
    ...[...rows].reverse().map((r) => r.name.trim()),
    ...changes.map((c) => c.name.trim()),
    ...drive.map((d) => d.cell_type.trim()),
  ].filter((n, i, all) => n && all.indexOf(n) === i);
  const valid = rows.filter((r) => Number.isFinite(r.at));
  const last = valid.length ? Math.max(...valid.map((r) => r.at)) : Math.round(ms * 0.4) - 1;
  const stepBy = Math.max(1, Math.round(ms / 10));
  const times: number[] = [];
  for (let t = Math.min(ms - 1, last + stepBy); t < ms && times.length < 40; t++) times.push(t);
  for (let t = Math.min(ms - 1, last); t >= 0 && times.length < 80; t--) times.push(t);
  // A row is acceptable when it is taken and no row that was taken before stops being taken.
  const before = checkTimetable(changes, drive, rows, ms).problems;
  const ok = (row: SwitchRow) => {
    const after = checkTimetable(changes, drive, [...rows, row], ms).problems;
    return after[rows.length] === null && before.every((b, i) => b !== null || after[i] === null);
  };
  for (const name of names)
    for (const at of times)
      for (const action of ['release', 'silence', 'scale'] as TraceAction[]) {
        const row = {at, action, name, side: 'both' as Side, value: 0.5};
        if (ok(row)) return row;
      }
  return {at: times[0] ?? 0, action: 'silence', name: '', side: 'both', value: 0.5};
}

// The labelled example: the first change starts part-way and ends later, so the first run shows a
// part going quiet and coming back. Used only when the reader presses its button.
export function exampleSwitches(
  changes: (ChangeLike & {mode: 'silence' | 'scale' | 'activate'})[],
  ms: number,
): {switches: SwitchRow[]; changes: typeof changes} | null {
  const first = changes.find((c) => c.name.trim());
  if (!first) return null;
  const on = Math.round(ms * 0.4);
  const off = Math.min(ms - 1, Math.max(on + 1, Math.round(ms * 0.7)));
  return {
    switches: [
      {at: on, action: first.mode, name: first.name, side: first.side, value: first.value},
      {at: off, action: 'release', name: first.name, side: first.side, value: 0.5},
    ],
    changes: changes.filter((c) => c !== first),
  };
}

export function eventsOf(rows: SwitchRow[]): TraceEvent[] {
  return rows.map((r) => ({
    at_ms: r.at,
    action: r.action,
    cell_type: r.name.trim(),
    side: r.side,
    ...(VALUED.includes(r.action) ? {value: r.value} : {}),
  }));
}

// The timetable drawn small in the form: a lane for each part, its bars while it is changed or
// driven, as shares of the run.
export type TimetableLane = {name: string; bars: TimetableBar[]};
export function timetableLanes(
  changes: ChangeLike[],
  drive: DriveLike[],
  rows: SwitchRow[],
  ms: number,
): TimetableLane[] {
  const {bars} = checkTimetable(changes, drive, rows, ms);
  return [...bars].map(([name, list]) => ({
    name,
    bars: list.map((b) => ({...b, from: b.from / ms, to: b.to / ms})),
  }));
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
    const usable = INTERVALS.filter(
      (r) => r <= Math.max(ms, 1) && Math.floor(ms / r) <= TRACE_LIMITS.defaultSamples,
    );
    const pick = usable.find((r) => samplesOf(ms, r) * parts <= cap);
    if (pick === undefined || samplesOf(ms, pick) < least) {
      // The most parts that still get `least` samples, counting the ones at 0 ms and at the end.
      const most = Math.max(
        0,
        ...usable
          .filter((r) => samplesOf(ms, r) >= least)
          .map((r) => Math.floor(cap / samplesOf(ms, r))),
      );
      return {
        every: pick ?? ms,
        samples: samplesOf(ms, pick ?? ms),
        problem: `Measure fewer parts. A ${ms} ms run watched over time takes at most ${most.toLocaleString('en-GB')} parts, and this one has ${parts.toLocaleString('en-GB')}.`,
      };
    }
    return {every: pick, samples: samplesOf(ms, pick), problem: null};
  }
  const samples = samplesOf(ms, every);
  if (!(Number.isInteger(every) && every >= 1 && every <= ms))
    return {every, samples, problem: `Record every whole number of ms from 1 to ${ms}.`};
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

// How long, in words: "under 5 seconds", "about 25 seconds", "about 3 minutes".
export function aboutTime(seconds: number | null): string | null {
  if (seconds === null) return null;
  if (seconds < 5) return 'under 5 seconds';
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
    ...(every.trim() ? {record_every_ms: Number(every)} : {}),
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

// Which parts moved at all: a peak change above a millionth of the largest value in the run, so
// rounding never counts as movement.
export function movedParts(trace: TraceData): boolean[] {
  const peaks = peakChange(trace.baseline, trace.manipulated);
  const floor = seriesMax([...trace.baseline, ...trace.manipulated]) * 1e-6;
  return peaks.map((p) => p > floor);
}

// The parts drawn first, and how many others stay quiet. Only parts that are driven, changed by
// hand, named in the measure list or that moved are drawn. The driven and the changed take at most
// half the room, and what moved most fills the rest. Parts named in a short measure list are all
// drawn.
export function defaultShown(
  trace: TraceData,
  measured: 'named' | 'every' = 'every',
  limit = 8,
): {shown: string[]; quiet: number} {
  const parts = trace.parts;
  const peaks = peakChange(trace.baseline, trace.manipulated);
  const moved = movedParts(trace);
  const named = measured === 'named' && parts.length <= MAX_ROWS;
  const room = named ? parts.length : limit;
  const picked: string[] = [];
  const add = (name: string, most: number) => {
    if (picked.length < most && !picked.includes(name)) picked.push(name);
  };
  const half = named ? room : Math.ceil(room / 2);
  for (const p of parts) if (p.driven) add(p.cell_type, half);
  for (const p of parts) if (p.manipulated_type) add(p.cell_type, half);
  const order = parts
    .map((p, i) => ({p, i}))
    .sort((a, b) => peaks[b.i] - peaks[a.i] || a.p.cell_type.localeCompare(b.p.cell_type));
  for (const {p, i} of order) if (moved[i]) add(p.cell_type, room);
  if (named) for (const p of parts) add(p.cell_type, room);
  const quiet = parts.filter((p, i) => !moved[i] && !picked.includes(p.cell_type)).length;
  return {shown: picked, quiet};
}

// The most rows the traces draw at once.
export const MAX_ROWS = 40;

// Where "now" starts: the moment the parts that were not driven or changed by hand differ most from
// the run without the changes, or the first switch when nothing differs, or the end.
export function startTime(trace: TraceData, events: {at_ms: number}[]): number {
  const t = trace.t_ms;
  let best = -1;
  let bestK = -1;
  trace.parts.forEach((p, i) => {
    if (p.driven || p.manipulated_type) return;
    const a = trace.baseline[i];
    const b = trace.manipulated[i];
    for (let k = 0; k < t.length; k++) {
      if (a[k] === null || b[k] === null) continue;
      const d = Math.abs((b[k] as number) - (a[k] as number));
      if (d > best) {
        best = d;
        bestK = k;
      }
    }
  });
  const floor = seriesMax([...trace.baseline, ...trace.manipulated]) * 1e-6;
  if (best > floor && bestK >= 0) return t[bestK];
  const first = [...events].sort((x, y) => x.at_ms - y.at_ms)[0];
  return first ? first.at_ms : t[t.length - 1];
}

// Two numbers shown side by side with enough digits that they differ when they do: "0.0044 →
// 0.0040" rather than "0.0044 → 0.0044" beside a change of −9%.
export function numberPair(
  a: number | null,
  b: number | null,
  num: (v: number | null) => string,
): [string, string] {
  let x = num(a);
  let y = num(b);
  if (a === null || b === null || a === b || x !== y) return [x, y];
  const show = (v: number, p: number) => {
    const text = Math.abs(v) < 1e-4 && v !== 0 ? v.toExponential(p - 1) : v.toPrecision(p);
    return text.replace('-', '−');
  };
  for (let p = 3; p <= 12 && x === y; p++) {
    x = show(a, p);
    y = show(b, p);
  }
  return [x, y];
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

// Groups of at most two parts share one row when there are many groups, so a film of a fly circuit
// is not half empty rows. The shared row's label says how many groups it holds, and each cell's own
// group is in its readout.
export const MERGED = '\u0000smaller';
export function shareSmallGroups(groups: FilmGroup[]): FilmGroup[] {
  if (groups.length <= 4) return groups;
  const small = groups.filter((g) => g.parts.length <= 2);
  if (small.length < 2) return groups;
  return [
    ...groups.filter((g) => g.parts.length > 2),
    {
      group: MERGED,
      parts: small.flatMap((g) => g.parts),
      runs: small.map((g) => ({subgroup: g.group, count: g.parts.length})),
      merged: small.length,
    } as FilmGroup,
  ];
}

// Where each cell sits: groups one after another, each with its name and count in a margin wide
// enough for the longest name (or above it on a narrow screen), its cells wrapped in rows, a small
// gap between classes.
export type FilmLayout = {
  cells: {part: number; x: number; y: number}[];
  labels: {group: string; x: number; y: number; count: number; merged?: number}[];
  size: number;
  width: number;
  height: number;
  margin: number;
  perRow: number;
};
export function filmLayout(groups: FilmGroup[], width: number, size: number): FilmLayout {
  // One group says nothing the title does not, so it has no name and no margin.
  const single = groups.length <= 1;
  const narrow = width < 520 || single;
  const longest = Math.max(8, ...groups.map((g) => (g.group === MERGED ? 14 : g.group.length)));
  const margin = narrow
    ? 0
    : Math.round(Math.min(200, width * 0.3, Math.max(100, longest * 8.4 + 18)));
  const gap = Math.max(2, Math.round(size / 6));
  // A name may take two lines and its count a third, so a short group keeps that much height.
  const labelHeight = narrow ? 0 : 42;
  const step = size + gap;
  const room = Math.max(step, width - margin);
  const perRow = Math.max(1, Math.floor((room + gap) / step));
  const cells: FilmLayout['cells'] = [];
  const labels: FilmLayout['labels'] = [];
  let y = 0;
  for (const g of groups) {
    const merged = (g as FilmGroup & {merged?: number}).merged;
    if (!single) {
      labels.push({group: g.group, x: 0, y, count: g.parts.length, ...(merged ? {merged} : {})});
      if (narrow) y += 20;
    }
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
  return {
    cells,
    labels,
    size,
    width,
    height: Math.max(step, y - Math.max(10, size)),
    margin,
    perRow,
  };
}

// The film draws a few parts as named tiles instead of cells.
export const TILE_PARTS = 24;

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
