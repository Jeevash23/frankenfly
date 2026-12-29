// The Live brain page as plain data: the samples a live run sends, the history the page keeps, what
// each node of the map reads, the pace, the switches waiting for the next step, what a saved report
// can keep, the form carried into Open loop, and what to try first on each brain. The drawing and the
// requests are elsewhere (LiveBrainPage.tsx, useLiveRun.ts); the tests check these directly.
import type {LiveItem, LivePart, LiveSamples, LiveSwitch, MapNode} from '../api.gen.ts';
import {EMPTY, type OpenLoopForm} from '../lab/openloop.ts';
import type {SwitchRow} from '../lab/trace.ts';

export type Side = 'both' | 'left' | 'right';
export type Mode = 'silence' | 'scale' | 'activate';
export type Run = 0 | 1; // 0: the run without the changes, 1: the run with them

// ---- Samples ----------------------------------------------------------------------------------------

export type Decoded = {t: number[]; values: Float32Array; samples: number; parts: number};

// A chunk's samples as the server sends them: float32, little-endian, base64, shaped [2 runs,
// 3 (mean, left, right), samples, parts].
export function decodeSamples(s: LiveSamples): Decoded {
  const [runs, kinds, samples, parts] = s.shape;
  if (s.encoding !== 'float32-le-base64' || runs !== 2 || kinds !== 3)
    throw new Error('These samples are not in a form this page reads.');
  const text = atob(s.data);
  const bytes = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i++) bytes[i] = text.charCodeAt(i);
  if (bytes.length !== runs * kinds * samples * parts * 4 || s.t_ms.length !== samples)
    throw new Error('These samples are damaged.');
  return {t: s.t_ms, values: new Float32Array(bytes.buffer), samples, parts};
}

const at = (d: Decoded, run: number, kind: number, sample: number, part: number) =>
  d.values[((run * 3 + kind) * d.samples + sample) * d.parts + part];

// ---- History ----------------------------------------------------------------------------------------

// Every sample's mean of each part in both runs, for the whole run (the traces and looking back), and
// each part's left and right for the last RING samples (the map, which shows the time now). Samples
// come every `every` ms, so a time's place is found by arithmetic.
export const RING = 384;
export class LiveHistory {
  readonly parts: number;
  readonly every: number;
  readonly capacity: number;
  first = 0; // the time of the first sample kept
  count = 0;
  base: Float32Array;
  with: Float32Array;
  private ring: Float32Array; // [slot][run][side 0 left, 1 right][part]
  constructor(parts: number, every: number, limitMs: number) {
    this.parts = parts;
    this.every = every;
    this.capacity = Math.floor(limitMs / every) + 1;
    this.base = new Float32Array(this.capacity * parts);
    this.with = new Float32Array(this.capacity * parts);
    this.ring = new Float32Array(RING * 4 * parts);
  }
  get last(): number {
    return this.count ? this.first + (this.count - 1) * this.every : this.first;
  }
  // Start again from a sample at `first` ms (0 after a start or a restart).
  reset(first: number) {
    this.first = first;
    this.count = 0;
  }
  // Append a chunk, which must follow the last sample. Returns false when it does not.
  append(d: Decoded): boolean {
    if (d.parts !== this.parts) return false;
    for (let s = 0; s < d.samples; s++) {
      const t = d.t[s];
      const expected = this.count ? this.last + this.every : this.first;
      if (t !== expected || this.count >= this.capacity) return false;
      const k = this.count;
      const P = this.parts;
      const slot = (k % RING) * 4 * P;
      for (let p = 0; p < P; p++) {
        this.base[k * P + p] = at(d, 0, 0, s, p);
        this.with[k * P + p] = at(d, 1, 0, s, p);
        this.ring[slot + p] = at(d, 0, 1, s, p);
        this.ring[slot + P + p] = at(d, 0, 2, s, p);
        this.ring[slot + 2 * P + p] = at(d, 1, 1, s, p);
        this.ring[slot + 3 * P + p] = at(d, 1, 2, s, p);
      }
      this.count++;
    }
    return true;
  }
  // A sample's place for a time, as a fraction, clamped to the samples kept.
  place(time: number): number {
    if (!this.count) return 0;
    return Math.min(this.count - 1, Math.max(0, (time - this.first) / this.every));
  }
  // A part's mean in one run at a time, between samples by a straight line.
  mean(run: Run, part: number, time: number): number {
    if (!this.count) return NaN;
    const x = this.place(time);
    const k = Math.floor(x);
    const f = x - k;
    const a = run ? this.with : this.base;
    const v0 = a[k * this.parts + part];
    if (f === 0 || k + 1 >= this.count) return v0;
    return v0 + (a[(k + 1) * this.parts + part] - v0) * f;
  }
  // A part's left or right in one run at a time: from the ring when the time is recent, otherwise
  // its mean (the map shows the time now, so this is rare).
  side(run: Run, side: 'left' | 'right', part: number, time: number): number {
    if (!this.count) return NaN;
    const x = this.place(time);
    const k = Math.floor(x);
    if (k < this.count - RING + 1) return this.mean(run, part, time);
    const f = x - k;
    const P = this.parts;
    const offset = (run ? 2 : 0) + (side === 'right' ? 1 : 0);
    const read = (j: number) => this.ring[(j % RING) * 4 * P + offset * P + part];
    const v0 = read(k);
    if (f === 0 || k + 1 >= this.count) return v0;
    return v0 + (read(k + 1) - v0) * f;
  }
  // Samples of a part between two times, for the traces: their times and values in both runs.
  window(part: number, from: number, to: number): {t: number[]; base: number[]; with: number[]} {
    const out = {t: [] as number[], base: [] as number[], with: [] as number[]};
    if (!this.count) return out;
    const k0 = Math.max(0, Math.floor((from - this.first) / this.every));
    const k1 = Math.min(this.count - 1, Math.ceil((to - this.first) / this.every));
    for (let k = k0; k <= k1; k++) {
      out.t.push(this.first + k * this.every);
      out.base.push(this.base[k * this.parts + part]);
      out.with.push(this.with[k * this.parts + part]);
    }
    return out;
  }
}

// A time without the rounding left by adding frames up, which can stop 155 ms at 154.9999999999998.
export const steadyMs = (time: number): number => Math.round(time * 1e6) / 1e6;
// The whole milliseconds passed, as the clock shows them.
export const wholeMs = (time: number): number => Math.floor(steadyMs(time));

// ---- What each node of the map reads ----------------------------------------------------------------

// A node reads one part (a neuron shows its cell type's mean, a cell type on a side its side's mean)
// or, for a class, the mean over the neurons of its parts on its side, weighted by their neurons.
export type Reader = {key: string; members: {index: number; weight: number; side: Side}[]};

export function mapReaders(
  nodes: Pick<MapNode, 'key' | 'part' | 'parts' | 'side'>[],
  parts: LivePart[],
): Reader[] {
  const index = new Map(parts.map((p, i) => [p.cell_type, i]));
  const sideOf = (p: LivePart, side: string): Side =>
    (side === 'left' || side === 'right') && p.sided ? side : 'both';
  return nodes.map((n) => {
    const names = n.part ? [n.part] : (n.parts ?? []);
    const members: Reader['members'] = [];
    for (const name of names) {
      const i = index.get(name);
      if (i === undefined) continue;
      const p = parts[i];
      const weight = n.side === 'left' ? p.left : n.side === 'right' ? p.right : p.neurons;
      if (n.part || weight > 0)
        members.push({index: i, weight: n.part ? 1 : weight, side: sideOf(p, n.side)});
    }
    return {key: n.key, members};
  });
}

export type Paint = 'activity' | 'difference';

// Each node's value at a time: the activity in the run with the changes, or its difference from the
// run without them.
export function paintValues(
  readers: Reader[],
  history: LiveHistory,
  time: number,
  paint: Paint,
): Map<string, number> {
  const out = new Map<string, number>();
  if (!history.count) return out;
  const read = (run: Run, m: Reader['members'][number]) =>
    m.side === 'both' ? history.mean(run, m.index, time) : history.side(run, m.side, m.index, time);
  for (const r of readers) {
    if (!r.members.length) continue;
    let sum = 0;
    let weights = 0;
    for (const m of r.members) {
      const v = paint === 'activity' ? read(1, m) : read(1, m) - read(0, m);
      if (!Number.isFinite(v)) continue;
      sum += v * m.weight;
      weights += m.weight;
    }
    if (weights > 0) out.set(r.key, sum / weights);
  }
  return out;
}

// A round number at or above a value: 1, 2, 2.5 or 5 times a power of ten.
export function niceCeil(x: number): number {
  if (!(x > 0) || !Number.isFinite(x)) return 0;
  const power = 10 ** Math.floor(Math.log10(x));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * power >= x * (1 - 1e-9)) return m * power;
  return 10 * power;
}

// The top of the map's scale: the 98th percentile of the values' sizes, rounded up. It rises at once
// and falls only when the values have dropped below a quarter of it, so it stays still while a part
// fades and the shades can be compared over time.
export function scaleTop(values: Iterable<number>, previous: number | null, floor = 1e-6): number {
  const sizes: number[] = [];
  for (const v of values) if (Number.isFinite(v)) sizes.push(Math.abs(v));
  if (!sizes.length) return previous ?? floor;
  sizes.sort((a, b) => a - b);
  const p98 = sizes[Math.min(sizes.length - 1, Math.floor(sizes.length * 0.98))];
  const wanted = niceCeil(Math.max(p98, floor));
  if (previous === null || wanted > previous || wanted * 4 <= previous) return wanted;
  return previous;
}

// ---- Pace -------------------------------------------------------------------------------------------

export const PACES = [10, 25, 50, 100, 200];
export const DEFAULT_PACE = 50;

export const paceWords = (pace: number) =>
  `${pace >= 10 ? Math.round(pace).toLocaleString('en-GB') : pace.toFixed(1)} ms a second`;

// How many simulated ms one request asks for: about a tenth of a second of the run at this pace, a
// whole number of the run's recording interval, within what the server takes at once. Small, so a
// switch lands soon after it is made.
export function chunkMs(pace: number, every: number, maxChunk: number): number {
  const wanted = Math.round((pace * 0.1) / every) * every;
  return Math.max(every, Math.min(Math.floor(maxChunk / every) * every, wanted));
}

// How far ahead of the time shown the page keeps its samples: one chunk, and what the run moves
// while a request is answered. A switch made now lands about this far ahead of the time shown.
export function leadMs(pace: number, chunk: number, roundTripMs: number): number {
  return chunk + (pace * roundTripMs) / 1000;
}

// What is in force at a time, from what each answer said holds from its start.
export type Held = {cell_type: string; side: string; mode: string | null; value: number | null};
export type InForce = {interventions: Held[]; drive: Held[]};
export function inForceAt(snapshots: {from: number; inForce: InForce}[], time: number): InForce {
  let found = snapshots[0]?.inForce ?? {interventions: [], drive: []};
  for (const s of snapshots) if (s.from <= time + 1e-9) found = s.inForce;
  return found;
}

// The requests that run a timetable again from rest to a time: chunks within what the server takes
// at once, and each switch at its own time, so the run is the same, number for number.
export function replayPlan(
  events: {at_ms: number; action: string; cell_type: string; side: string; value: number | null}[],
  until: number,
  every: number,
  maxChunk: number,
): {steps: number; switches: LiveSwitch[]}[] {
  const most = Math.max(every, Math.floor(maxChunk / every) * every);
  const times = [...new Set(events.map((e) => e.at_ms))].sort((a, b) => a - b);
  const out: {steps: number; switches: LiveSwitch[]}[] = [];
  let t = 0;
  for (const stop of [...times.filter((x) => x > 0 && x < until), until]) {
    let first = true;
    while (t < stop) {
      const steps = Math.min(most, stop - t);
      const switches: LiveSwitch[] = first
        ? events
            .filter((e) => e.at_ms === t)
            .map((e) => ({
              action: e.action as LiveSwitch['action'],
              cell_type: e.cell_type,
              side: e.side as Side,
              ...(e.value === null ? {} : {value: e.value}),
            }))
        : [];
      out.push({steps, switches});
      first = false;
      t += steps;
    }
  }
  return out;
}

// What the run can keep here, from the requests so far: simulated ms per second of wall time,
// round trips included, smoothed.
export function keptPace(previous: number | null, steps: number, wallMs: number): number {
  const now = (steps * 1000) / Math.max(1, wallMs);
  return previous === null ? now : previous * 0.6 + now * 0.4;
}

// The pace the page plays at: the chosen one, or a little under what the brain keeps here.
export function playPace(chosen: number, kept: number | null): number {
  return kept === null ? chosen : Math.max(1, Math.min(chosen, kept * 0.9));
}

// ---- Switches ----------------------------------------------------------------------------------------

export const ACTION_WORDS: Record<LiveSwitch['action'], string> = {
  silence: 'Silence',
  scale: 'Scale',
  activate: 'Activate',
  release: 'Release',
  drive: 'Drive',
  'stop-drive': 'Stop driving',
};

const target = (name: string, side: string) => (side === 'both' ? name : `${name} (${side})`);

// What an item in force does, as a past participle: "silenced", "scaled ×0.5", "driven at 0.3".
export function itemWords(item: Pick<LiveItem, 'mode' | 'value'>, spiking = false): string {
  if (item.mode === 'silence') return 'silenced';
  if (item.mode === 'scale') return `scaled ×${num(item.value)}`;
  if (item.mode === 'activate') return `activated at ${num(item.value)}${spiking ? ' Hz' : ''}`;
  return `driven at ${num(item.value)}`;
}
const num = (v: number | null | undefined) =>
  v === null || v === undefined ? '' : String(Number(v.toPrecision(4)));

// A switch in words, as the trace says it: "silence AOTU025 (left)".
export function switchText(s: LiveSwitch, spiking = false): string {
  const t = target(s.cell_type, s.side ?? 'both');
  if (s.action === 'scale') return `scale ${t} ×${num(s.value)}`;
  if (s.action === 'activate') return `activate ${t} at ${num(s.value)}${spiking ? ' Hz' : ''}`;
  if (s.action === 'drive') return `drive ${t} at ${num(s.value)}`;
  if (s.action === 'stop-drive') return `stop driving ${t}`;
  return `${s.action} ${t}`;
}

const overlaps = (a: string, b: string) => a === b || a === 'both' || b === 'both';
const isDrive = (s: LiveSwitch) => s.action === 'drive' || s.action === 'stop-drive';

// Items in force after a switch, as the server resolves it: a switch for one side of a both-sides
// item keeps the other side, a switch for both sides replaces either side. Null with a sentence when
// the server would refuse it.
export function applySwitch(
  items: Held[],
  s: LiveSwitch,
  sided: (part: string) => boolean = () => true,
): {items: Held[]; problem: string | null} {
  const side = s.side ?? 'both';
  const on = items.filter((m) => m.cell_type === s.cell_type && overlaps(m.side, side));
  const drives = isDrive(s);
  if (s.action === 'release' || s.action === 'stop-drive') {
    if (!on.length)
      return {
        items,
        problem: `${target(s.cell_type, side)} is not ${drives ? 'driven' : 'changed'} now.`,
      };
  } else {
    const mode = drives ? null : s.action;
    const value = s.action === 'silence' ? null : (s.value ?? null);
    const same = on.filter((m) => m.mode === mode && m.value === value);
    const covered = new Set(
      same.flatMap((m) => (m.side === 'both' ? ['left', 'right'] : [m.side])),
    );
    const need = side === 'both' ? (sided(s.cell_type) ? ['left', 'right'] : ['both']) : [side];
    const all = need.every(
      (x) => covered.has(x) || (x === 'both' && same.some((m) => m.side === 'both')),
    );
    if (same.length && same.length === on.length && all)
      return {
        items,
        problem: `${target(s.cell_type, side)} is already ${itemWords({mode: mode ?? 'drive', value}, false)}.`,
      };
  }
  const next: Held[] = [];
  for (const m of items) {
    if (!on.includes(m)) next.push(m);
    else if (side !== 'both' && m.side === 'both')
      next.push({...m, side: side === 'left' ? 'right' : 'left'}); // the other side stays as it was
  }
  if (s.action !== 'release' && s.action !== 'stop-drive')
    next.push({
      cell_type: s.cell_type,
      side,
      mode: drives ? null : s.action,
      value: s.action === 'silence' ? null : (s.value ?? null),
    });
  return {items: next, problem: null};
}

// The switches waiting for the next step, with one more: a later switch of the same part and side
// replaces a waiting one, so a run never makes two switches of one part at one time.
export function addPending(pending: LiveSwitch[], s: LiveSwitch): LiveSwitch[] {
  const side = s.side ?? 'both';
  const kept = pending.filter(
    (p) =>
      !(
        p.cell_type === s.cell_type &&
        isDrive(p) === isDrive(s) &&
        overlaps(p.side ?? 'both', side)
      ),
  );
  return [...kept, s];
}

// What would be in force after the waiting switches and these, and the first reason the server would
// refuse them: a switch that changes nothing, too many changes at once, or no switches left.
export function checkSwitches(
  inForce: {interventions: Held[]; drive: Held[]},
  pending: LiveSwitch[],
  more: LiveSwitch[],
  used: number,
  limits: {switches: number; atOnce: number; driveItems?: number},
  sided?: (part: string) => boolean,
): {pending: LiveSwitch[]; problem: string | null; interventions: Held[]; drive: Held[]} {
  let next = pending;
  for (const s of more) {
    // Letting go of a switch that only waits for the next step cancels it, unless the part is also in
    // force already, which the release then ends too.
    if (s.action === 'release' || s.action === 'stop-drive') {
      const side = s.side ?? 'both';
      const waiting = next.filter(
        (p) =>
          p.cell_type === s.cell_type &&
          isDrive(p) === isDrive(s) &&
          p.action !== s.action &&
          overlaps(p.side ?? 'both', side),
      );
      const held = (isDrive(s) ? inForce.drive : inForce.interventions).some(
        (m) => m.cell_type === s.cell_type && overlaps(m.side, side),
      );
      if (waiting.length && !held) {
        next = next.filter((p) => !waiting.includes(p));
        continue;
      }
    }
    next = addPending(next, s);
  }
  let interventions = inForce.interventions;
  let drive = inForce.drive;
  for (const s of next) {
    const r = applySwitch(isDrive(s) ? drive : interventions, s, sided);
    if (r.problem) return {pending, problem: r.problem, interventions, drive};
    if (isDrive(s)) drive = r.items;
    else interventions = r.items;
  }
  const left = limits.switches - used;
  if (next.length > left)
    return {
      pending,
      problem:
        left <= 0
          ? `This run has used its ${limits.switches} switches. Save it, or start again from rest with them kept.`
          : `This run has ${left} ${left === 1 ? 'switch' : 'switches'} left, and this needs ${next.length}.`,
      interventions,
      drive,
    };
  if (interventions.length > limits.atOnce)
    return {
      pending,
      problem: `At most ${limits.atOnce} changes hold at once, and this makes ${interventions.length}. Release some first.`,
      interventions,
      drive,
    };
  if (drive.length > (limits.driveItems ?? 32))
    return {
      pending,
      problem: `At most ${limits.driveItems ?? 32} parts are driven at once. Stop driving one first.`,
      interventions,
      drive,
    };
  return {pending: next, problem: null, interventions, drive};
}

// The map's marks: for each part with something in force, what and on which sides. Changes by hand
// are drawn in the signal red, drives in ink.
export type Mark = {mode: string; side: string};
export function marksOf(inForce: {interventions: Held[]; drive: Held[]}): Map<string, Mark[]> {
  const out = new Map<string, Mark[]>();
  const add = (name: string, mark: Mark) => out.set(name, [...(out.get(name) ?? []), mark]);
  for (const m of inForce.interventions)
    add(m.cell_type, {mode: m.mode ?? 'silence', side: m.side});
  for (const d of inForce.drive) add(d.cell_type, {mode: 'drive', side: d.side});
  return out;
}

// ---- Moved most -----------------------------------------------------------------------------------

// The parts whose difference from the run without the changes moved most between two times (the
// last switch and now), leaving out the ones driven or changed by hand, largest first.
export function movedMost(
  history: LiveHistory,
  since: number,
  now: number,
  skip: Set<number>,
  limit = 6,
): number[] {
  if (!history.count) return [];
  const scores: [number, number][] = [];
  let largest = 0;
  for (let p = 0; p < history.parts; p++) {
    const v = Math.abs(history.mean(1, p, now));
    if (v > largest) largest = v;
  }
  const floor = largest * 1e-4;
  for (let p = 0; p < history.parts; p++) {
    if (skip.has(p)) continue;
    const before = history.mean(1, p, since) - history.mean(0, p, since);
    const after = history.mean(1, p, now) - history.mean(0, p, now);
    const moved = Math.abs(after - before);
    if (moved > floor) scores.push([moved, p]);
  }
  scores.sort((a, b) => b[0] - a[0] || a[1] - b[1]);
  return scores.slice(0, limit).map(([, p]) => p);
}

// ---- Saving -------------------------------------------------------------------------------------

// As the trace's plan: a report keeps at most 50,000 numbers (samples × parts) and 1,000 samples.
const CELLS = 50_000;
const SAMPLES = 1000;
const INTERVALS = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10_000];
const samplesOf = (ms: number, every: number) =>
  1 + Math.floor(ms / every) + (ms % every !== 0 ? 1 : 0);

// The interval a saved report of `parts` parts records at, as the server chooses it (live.save_interval):
// the finest of the trace's intervals that is a whole number of the run's own and fits both caps,
// keeping at least 20 samples (or every one the run has). Null when none does.
export function saveInterval(now: number, every: number, parts: number): number | null {
  const least = Math.min(20, Math.floor(now / every) + 1);
  for (const r of INTERVALS) {
    if (r % every || r > now) continue;
    const n = samplesOf(now, r);
    if (n * parts <= CELLS && n <= SAMPLES && n >= least) return r;
  }
  return null;
}

// What saving keeps: every part when that still leaves at least 100 samples (or the same interval as
// a short list would get), otherwise up to 64 chosen parts, in the order given.
export function savePlan(
  now: number,
  every: number,
  parts: number,
  chosen: string[],
): {measure: string[]; every: number; samples: number; parts: number} | null {
  if (now < every) return null;
  const list = [...new Set(chosen)].slice(0, 64);
  const all = saveInterval(now, every, parts);
  const few = list.length ? saveInterval(now, every, list.length) : null;
  if (all !== null && (few === null || all === few || samplesOf(now, all) >= 100))
    return {measure: [], every: all, samples: samplesOf(now, all), parts};
  if (few !== null)
    return {measure: list, every: few, samples: samplesOf(now, few), parts: list.length};
  return null;
}

// ---- Into Open loop ----------------------------------------------------------------------------------

export type LiveForm = {
  circuit: string;
  suggested: boolean;
  fitted: boolean;
  threshold: string;
  gain: string;
  others: '' | 'excluded' | 'excitatory';
  dynamics: '' | 'rate' | 'spiking';
  seed: number;
};

export const LIVE_FORM: LiveForm = {
  circuit: '',
  suggested: false,
  fitted: false,
  threshold: '',
  gain: '',
  others: '',
  dynamics: '',
  seed: 0,
};

// The live run as the Open loop page's form, watched over time: the brain and its settings, the drive
// and changes it started with, every switch at its time, the run so far and the parts to measure.
export function openLoopForm(
  form: LiveForm,
  start: {drive: Held[]; interventions: Held[]},
  events: {at_ms: number; action: string; cell_type: string; side: string; value: number | null}[],
  now: number,
  measure: string[],
): OpenLoopForm {
  const side = (s: string): Side => (s === 'left' || s === 'right' ? s : 'both');
  return {
    ...EMPTY,
    kind: 'one',
    circuit: form.circuit,
    suggested: form.suggested,
    fitted: form.fitted,
    threshold: form.threshold,
    gain: form.gain,
    others: form.others,
    dynamics: form.dynamics,
    seed: form.seed,
    drive: start.drive.map((d) => ({
      cell_type: d.cell_type,
      side: side(d.side),
      value: d.value ?? 0,
    })),
    changes: start.interventions.map((m) => ({
      name: m.cell_type,
      side: side(m.side),
      mode: (m.mode ?? 'silence') as Mode,
      value: m.value ?? 0,
    })),
    measure: [...new Set(measure)].slice(0, 64),
    ms: Math.max(1, Math.min(10_000, now)),
    averageMs: Math.min(100, Math.max(1, now)),
    watch: true,
    switches: events.slice(0, 64).map((e): SwitchRow => ({
      at: e.at_ms,
      action: e.action as SwitchRow['action'],
      name: e.cell_type,
      side: side(e.side),
      value: e.value ?? 0.5,
    })),
    recordEvery: '',
  };
}

// ---- What to try first -------------------------------------------------------------------------------

export type Example = {
  drive: {cell_type: string; side: Side; value: number}[];
  silence: string | null;
  watch: string[];
  settings: Partial<LiveForm>;
  // What the invitation says is driven, in a few words, and whether it is many ("are driven").
  driven: string;
  plural?: boolean;
};

type CircuitLike = {
  name: string;
  species?: string | null;
  suggested_parameters?: Record<string, unknown> | null;
  fitted?: unknown;
  edited?: {parent?: string | null} | null;
};

// Where each brain starts: a drive that reaches something, a part worth silencing and the parts to
// watch, from the guides' walk-throughs (docs/CONNECTOMES.md). Edited and fitted brains start as
// their parent does, a fitted one as fitted.
export function exampleFor(circuit: CircuitLike | undefined): Example {
  const none: Example = {drive: [], silence: null, watch: [], settings: {}, driven: ''};
  if (!circuit) return none;
  const suggested = !!circuit.suggested_parameters;
  const parent = circuit.edited?.parent;
  if (parent && parent !== circuit.name) {
    const base = exampleFor({name: parent, species: circuit.species, suggested_parameters: null});
    return {
      ...base,
      settings: circuit.fitted
        ? {fitted: true, suggested: false}
        : {...base.settings, suggested: suggested && !!base.settings.suggested},
    };
  }
  const n = circuit.name;
  if (n.startsWith('fafb783-'))
    return {
      drive: ['LC10a', 'LC10b', 'LC10c', 'LC10d', 'LC10e', 'LC10f'].map((cell_type) => ({
        cell_type,
        side: 'both',
        value: 0.5,
      })),
      silence: 'AOTU025',
      watch: ['DNa02', 'AOTU019'],
      settings: {suggested: false},
      driven: 'the small-object input LC10',
      plural: false,
    };
  if (n.startsWith('larva-winding2023'))
    return {
      drive: [{cell_type: 'sensory / olfactory', side: 'both', value: 0.5}],
      silence: 'KC',
      watch: ['MBON / MBON-e1', 'LN'],
      settings: {suggested, threshold: '1', gain: '0.002'},
      driven: 'the olfactory sensory neurons',
      plural: true,
    };
  if (n.startsWith('celegans-'))
    return {
      drive: [{cell_type: 'ASH', side: 'both', value: 0.5}],
      silence: 'AIB',
      watch: ['AVA', 'AIA'],
      settings: {suggested: false, threshold: '1', gain: '0.01'},
      driven: 'the nociceptor ASH',
    };
  if (n.startsWith('human-'))
    return {
      drive: [{cell_type: 'pericalcarine', side: 'both', value: 0.5}],
      silence: 'cuneus',
      watch: ['precuneus', 'lingual'],
      settings: {suggested: true},
      driven: 'pericalcarine, where vision enters the cortex,',
    };
  return {...none, settings: {suggested}};
}

// An example keeps only the parts the brain has.
export function keepKnownExample(example: Example, known: Set<string>): Example {
  const drive = example.drive.filter((d) => known.has(d.cell_type));
  return {
    ...example,
    drive,
    silence: example.silence && known.has(example.silence) ? example.silence : null,
    watch: example.watch.filter((w) => known.has(w)),
    driven: drive.length ? example.driven : '',
  };
}

// The invitation's first sentence: what is driven, said so it reads.
export function drivenSentence(example: Pick<Example, 'driven' | 'plural'>, value = 0.5): string {
  if (!example.driven) return '';
  const words = example.driven.charAt(0).toUpperCase() + example.driven.slice(1);
  return `${words} ${example.plural ? 'are' : 'is'} driven at ${value}.`;
}

// A switch made but not yet reached by the time shown: "silences KC from 349 ms".
export function waitingWords(text: string, at: number): string {
  const said = text
    .replace(/^stop driving /, 'stops driving ')
    .replace(/^(silence|scale|activate|release|drive) /, (_, verb: string) => `${verb}s `);
  return `${said} from ${msWords(at)}`;
}

// ---- Words ---------------------------------------------------------------------------------------------

export const msWords = (ms: number) => `${Math.round(ms).toLocaleString('en-GB')} ms`;

// The newest readings of some parts in a sentence, for a screen reader asked for them.
export function readingsSentence(
  time: number,
  rows: {name: string; with: number; without: number}[],
): string {
  if (!rows.length) return `At ${msWords(time)}. No part is drawn.`;
  const said = rows
    .slice(0, 6)
    .map((r) => `${r.name} ${fmt(r.with)}, ${fmt(r.without)} without the changes`)
    .join('. ');
  return `At ${msWords(time)}. ${said}.`;
}
const fmt = (v: number) =>
  !Number.isFinite(v)
    ? 'no value'
    : Math.abs(v) < 1e-3 && v !== 0
      ? v.toExponential(2)
      : v.toPrecision(3);
