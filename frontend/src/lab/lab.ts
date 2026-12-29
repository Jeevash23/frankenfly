// Pure helpers for the experiment pages (Open loop, Shuffled wiring, Other animals, Reports) and
// the poke on the front page: what the reports say, as plain functions the tests can check.
import type {DriveItem, ReportItem} from '../api.gen.ts';

// ---- Numbers ------------------------------------------------------------------------------------

const MINUS = '−';

// A rate or score as a reader wants it: three decimals for ordinary values, two significant digits
// for small ones, an exponent for tiny ones, and a real minus sign.
export function num(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  const a = Math.abs(value);
  let text: string;
  if (a === 0) text = '0';
  else if (a >= 100) text = a.toFixed(0);
  else if (a >= 1) text = a.toFixed(2);
  else if (a >= 0.01) text = a.toFixed(3);
  else if (a >= 1e-4) text = a.toPrecision(2);
  else text = a.toExponential(1);
  return value < 0 && text !== '0' ? `${MINUS}${text}` : text;
}

// A signed change, always with its sign: "+0.068", "−0.136".
export const signed = (value: number | null | undefined) =>
  value === null || value === undefined || !Number.isFinite(value)
    ? '—'
    : value > 0
      ? `+${num(value)}`
      : num(value);

// The change from `before` to `after` as a share of `before`; null when there was nothing before.
export function relative(before: number, after: number): number | null {
  if (!Number.isFinite(before) || !Number.isFinite(after)) return null;
  if (Math.abs(before) < 1e-12) return Math.abs(after) < 1e-12 ? 0 : null;
  return (after - before) / Math.abs(before);
}

// "−77%", "+38%", "0%", or "from zero" when there was nothing to compare with.
export function percent(share: number | null): string {
  if (share === null) return 'from zero';
  const p = Math.round(share * 100);
  if (p === 0) return Math.abs(share) < 1e-9 ? '0%' : share < 0 ? `${MINUS}<1%` : '+<1%';
  return p > 0 ? `+${p}%` : `${MINUS}${Math.abs(p)}%`;
}

// The room an axis needs beside it for its numbers (in the mono face at --text-min, with a gap of
// 8 px), so that no digit or sign is cut off at the edge.
export const axisRoom = (labels: string[], least = 44): number =>
  Math.max(least, Math.ceil(Math.max(0, ...labels.map((l) => l.length)) * 7.3) + 8);

// Whole numbers in the book's way: "1,256".
export const count = (n: number) => n.toLocaleString('en-GB');

// ---- Reports ------------------------------------------------------------------------------------

export type ReportSource = ReportItem['source'];
export const SOURCES: readonly ReportSource[] = ['app', 'agent', 'command line'];
export const SOURCE_WORDS: Record<ReportSource, string> = {
  app: 'This app',
  agent: 'An agent',
  'command line': 'Command line',
};

// What each toolkit command is called on the page.
const COMMANDS: Record<string, string> = {
  'maze-study': 'Y-maze choices',
  'leg-response': 'Descending stimulation',
  'leg-voltage': 'Repeated leg movements',
  'leg-vibration': 'Leg vibration and voltage',
  'spike-latency': 'PFL3 spike timing',
  'pfl3-steering': 'PFL3 steering at 150 ms',
  'relay-map': 'Leg nerve relay patterns',
  'odor-rank': 'Repeat odor responses',
  'open-loop': 'Open loop',
  'open-loop-gains': 'Open loop at other gains',
  'open-loop-scan': 'Open-loop scan',
  'open-loop-trace': 'Open loop over time',
  nulls: 'Shuffled wiring',
  fit: 'Fit',
  scorecard: 'Scorecard',
  trials: 'Closed-loop trials',
  ablation: 'Ablation scan',
  bias: 'Bias curve',
  partners: 'Partners',
  route: 'Route',
  influence: 'Influence',
  robustness: 'Robustness',
  compare: 'Comparison',
  sweep: 'Sweep',
  hold: 'Hold',
  readout: 'Readout table',
};
export function commandTitle(command: string | null | undefined): string {
  if (!command) return 'Report';
  return COMMANDS[command] ?? command.charAt(0).toUpperCase() + command.slice(1).replace(/-/g, ' ');
}

// The kinds of report the page can draw; the rest show their Markdown and downloads.
export type DrawnKind =
  'open-loop-gains' | 'open-loop' | 'open-loop-scan' | 'open-loop-trace' | 'nulls' | 'fit';
export const drawnKind = (command: string | null | undefined): DrawnKind | null =>
  command === 'open-loop' ||
  command === 'open-loop-gains' ||
  command === 'open-loop-scan' ||
  command === 'open-loop-trace' ||
  command === 'nulls' ||
  command === 'fit'
    ? command
    : null;

export type ReportFilter = {
  source: ReportSource | '';
  command: string;
  circuit: string;
  // Words a report must all have, in its result, its command, its brain or its file name.
  text: string;
};
export const noFilter: ReportFilter = {source: '', command: '', circuit: '', text: ''};

export function filterReports(items: ReportItem[], filter: ReportFilter): ReportItem[] {
  const words = filter.text.toLowerCase().split(/\s+/).filter(Boolean);
  const has = (r: ReportItem) => {
    const all = [r.result, commandTitle(r.command), r.circuit, r.model, r.id]
      .join(' ')
      .toLowerCase();
    return words.every((w) => all.includes(w));
  };
  return items.filter(
    (r) =>
      (!filter.source || r.source === filter.source) &&
      (!filter.command || r.command === filter.command) &&
      (!filter.circuit || r.circuit === filter.circuit) &&
      has(r),
  );
}

// The values each filter can take, with how many reports have each, most common first.
export function facets(items: ReportItem[]): {
  sources: {value: ReportSource; count: number}[];
  commands: {value: string; count: number}[];
  circuits: {value: string; count: number}[];
} {
  const tally = (values: (string | null)[]) => {
    const counts = new Map<string, number>();
    for (const v of values) if (v) counts.set(v, (counts.get(v) ?? 0) + 1);
    return [...counts]
      .map(([value, n]) => ({value, count: n}))
      .sort((a, b) => b.count - a.count || a.value.localeCompare(b.value));
  };
  return {
    sources: SOURCES.map((value) => ({
      value,
      count: items.filter((r) => r.source === value).length,
    })),
    commands: tally(items.map((r) => r.command)),
    circuits: tally(items.map((r) => r.circuit)),
  };
}

export {when} from '../format.ts';

export const bytes = (n: number) =>
  n < 1024
    ? `${n} B`
    : n < 1 << 20
      ? `${(n / 1024).toFixed(0)} KB`
      : `${(n / (1 << 20)).toFixed(1)} MB`;

// The downloads a report offers, with what each file holds.
export const FILE_WORDS: Record<string, string> = {
  json: 'Full JSON',
  csv: 'Table (CSV)',
  md: 'Report (Markdown)',
  statistics: 'Statistics (CSV)',
  jsonl: 'Per-draw checks (JSONL)',
};

// ---- Open loop ----------------------------------------------------------------------------------

export type OpenLoopRow = {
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

export type Intervention = {
  cell_type: string;
  side: string;
  mode: string;
  value: number | null;
  neurons?: number;
  effect?: string;
};

export type OpenLoopResult = {
  circuit: string;
  species?: string | null;
  body?: string | null;
  dynamics: string;
  ms: number;
  average_ms: number;
  seed: number;
  drive: {cell_type: string; side: string; value: number}[];
  interventions: Intervention[];
  types_measured: number;
  rows: OpenLoopRow[];
  units: string;
  labels: Record<string, string>;
  signs: Record<string, string>;
  counts?: Record<string, number>;
  note: string;
  parameters?: Record<string, unknown>;
  // The output multipliers of a brain run as fitted.
  standing?: unknown[];
};

export const isOpenLoop = (s: unknown): s is OpenLoopResult =>
  !!s &&
  typeof s === 'object' &&
  Array.isArray((s as OpenLoopResult).rows) &&
  (s as {command?: string}).command === 'open-loop';

// The rows of an open-loop drawing: each measured type's bar lengths on one shared scale, and its
// relative change. The row that changed most (not the manipulated or driven ones, whose change is
// set by the manipulation itself) is the one the page marks.
export function openLoopBars(rows: OpenLoopRow[]): {
  scale: number;
  marked: string | null;
  bars: (OpenLoopRow & {without: number; with: number; share: number | null})[];
} {
  const scale = Math.max(1e-12, ...rows.flatMap((r) => [r.baseline, r.manipulated].map(Math.abs)));
  const plain = rows.filter((r) => !r.manipulated_type && !r.driven);
  const top = plain.reduce<OpenLoopRow | null>(
    (best, r) => (!best || Math.abs(r.change) > Math.abs(best.change) ? r : best),
    null,
  );
  return {
    scale,
    marked: top && Math.abs(top.change) > 0 ? top.cell_type : null,
    bars: rows.map((r) => ({
      ...r,
      without: Math.abs(r.baseline) / scale,
      with: Math.abs(r.manipulated) / scale,
      share: relative(r.baseline, r.manipulated),
    })),
  };
}

// The first `limit` rows, with the marked one in the last place when it comes later.
export function firstBars<T extends {cell_type: string}>(
  bars: T[],
  marked: string | null,
  limit: number,
): T[] {
  const first = bars.slice(0, limit);
  const mark = bars.find((b) => b.cell_type === marked);
  return mark && !first.includes(mark) ? [...first.slice(0, -1), mark] : first;
}

// "silenced", "scaled ×0.5", "activated at 0.8": what a manipulation did, in a word or two.
export function manipulationWords(m: {mode: string; value: number | null; side?: string}): string {
  const side = m.side && m.side !== 'both' ? ` (${m.side})` : '';
  if (m.mode === 'silence') return `silenced${side}`;
  if (m.mode === 'scale') return `scaled ×${m.value ?? 1}${side}`;
  return `activated at ${m.value ?? 0}${side}`;
}

export type ScanRow = {
  cell_type: string;
  neurons: number;
  left: number;
  right: number;
  target_activity: number;
  change: number;
  error: string | null;
  driven: boolean;
};

export type ScanResult = {
  circuit: string;
  dynamics: string;
  target: string[];
  baseline_target_activity: number;
  drive: {cell_type: string; side: string; value: number}[];
  mode: string;
  side: string;
  value: number | null;
  ms: number;
  average_ms: number;
  seed?: number;
  parameters?: Record<string, unknown>;
  standing?: unknown[];
  types_scanned: number;
  errors: number;
  rows: ScanRow[];
  labels: Record<string, string>;
  signs: Record<string, string>;
  note: string;
};

// The strongest effects of a scan, largest change first, each as a share of the largest one (for
// a diverging bar). Driven types come apart from the ranking: changing one also takes its input
// away, so its effect is partly set by the drive. Failed rows are left out and counted.
export const isScan = (s: unknown): s is ScanResult =>
  !!s &&
  typeof s === 'object' &&
  Array.isArray((s as ScanResult).rows) &&
  (s as {command?: string}).command === 'open-loop-scan';

export type ScanBar = ScanRow & {extent: number; share: number | null};
export function scanBars(
  rows: ScanRow[],
  baseline: number,
  limit = 20,
): {largest: number; failed: number; bars: ScanBar[]; driven: ScanBar[]} {
  const ok = rows.filter((r) => !r.error && Number.isFinite(r.change));
  const sorted = [...ok].sort((a, b) => Math.abs(b.change) - Math.abs(a.change));
  const ranked = sorted.filter((r) => !r.driven).slice(0, limit);
  const driven = sorted.filter((r) => r.driven);
  const largest = Math.max(1e-12, ...[...ranked, ...driven].map((r) => Math.abs(r.change)));
  const bar = (r: ScanRow) => ({
    ...r,
    extent: r.change / largest,
    share: relative(baseline, baseline + r.change),
  });
  return {
    largest,
    failed: rows.length - ok.length,
    bars: ranked.map(bar),
    driven: driven.map(bar),
  };
}

// "data-derived (FlyWire v783)" → its kind and the rest, for a label chip and its words.
export function labelParts(value: string): {tag: string | null; rest: string} {
  const m = value.match(
    /^(data-derived|assumed|engineered|published model|edited|invented|fitted)(?:\s*\((.*)\)|\s*:\s*(.*)|\s*)$/s,
  );
  if (!m) return {tag: null, rest: value};
  return {tag: m[1], rest: (m[2] ?? m[3] ?? '').trim()};
}

// The JSON a job returns once its toolkit command finished.
export type ReportResult = {report: string; complete: boolean; message?: string};
export const reportResult = (value: unknown): ReportResult | null =>
  value && typeof value === 'object' && typeof (value as ReportResult).report === 'string'
    ? (value as ReportResult)
    : null;

// The last line of a job's log that says something, for its progress line.
export function lastWords(log: string[]): string {
  for (let i = log.length - 1; i >= 0; i--) {
    const line = log[i].trim();
    if (line) return line.length > 160 ? `${line.slice(0, 157)}…` : line;
  }
  return '';
}

// ---- Drive and measure lists, as the forms keep them --------------------------------------------

// The drive list without empty rows; each side of a type once ("both" covers left and right).
export function driveProblems(drive: DriveItem[]): string | null {
  for (let k = 0; k < drive.length; k++) {
    const d = drive[k];
    if (!d.cell_type.trim())
      return 'Choose a cell type for every drive row, or remove the empty one.';
    if (!(d.value >= 0 && d.value <= 1)) return `Drive ${d.cell_type} with a value from 0 to 1.`;
    const side = d.side ?? 'both';
    if (
      drive
        .slice(0, k)
        .some(
          (o) =>
            o.cell_type === d.cell_type &&
            ((o.side ?? 'both') === side || side === 'both' || (o.side ?? 'both') === 'both'),
        )
    )
      return `${d.cell_type} is driven twice. Drive each side of a cell type once.`;
  }
  return null;
}

// What stops the model settings a form names from being sent, or null. An empty field keeps the default.
export function settingsProblem(form: {threshold: string; gain: string}): string | null {
  const threshold = Number(form.threshold);
  if (form.threshold.trim() && !(Number.isInteger(threshold) && threshold >= 1))
    return 'The synapse threshold is a whole number of 1 or more.';
  if (form.gain.trim() && !(Number(form.gain) > 0)) return 'The global gain is a number above 0.';
  return null;
}

// ---- Shuffled wiring ----------------------------------------------------------------------------

export type ScoreStats = {
  real: number | null;
  n: number;
  mean: number | null;
  sd: number | null;
  quantiles: Record<string, number | null>;
  percentile: number | null;
  effect_size: number | null;
  p_two_sided: number | null;
  min: number | null;
  max: number | null;
};

export type FamilyComparison = {
  family: string;
  mode: string;
  description: string;
  draws: number;
  errors: number;
  draws_with_violations: number;
  violated: Record<string, number>;
  claims: string[];
  pairs_retained_mean?: number | null;
  strength_change?: {in?: {median_of_medians?: number; largest?: number}};
  scores: Record<string, ScoreStats>;
};

export type NullsResult = {
  command: 'nulls';
  parameters?: Record<string, unknown>;
  families: string[];
  draws: number;
  modes: string[];
  errors: number;
  comparison: {real: {scores: Record<string, number | null>}; families: FamilyComparison[]};
  first_draw_preservation?: Record<string, {ok: boolean; violations: string[]}>;
  // An edited brain (a what-if): its comparison never calls it the measured wiring.
  edited?: {parent?: string | null; root?: string | null} | null;
};

// What a shuffled-wiring comparison calls the wiring it tests: the measured wiring, or an edited brain.
export function wiringWords(edited: boolean) {
  return edited
    ? {
        the: 'the edited brain',
        title: 'Edited brain',
        short: 'Edited',
        value: 'the edited brain’s value',
      }
    : {
        the: 'the measured wiring',
        title: 'Measured wiring',
        short: 'Measured',
        value: 'the measured value',
      };
}

export const isNulls = (s: unknown): s is NullsResult =>
  !!s &&
  typeof s === 'object' &&
  (s as NullsResult).command === 'nulls' &&
  !!(s as NullsResult).comparison &&
  Array.isArray((s as NullsResult).comparison.families);

// Which effect a family measures (Bertamini et al. 2026): the weights null keeps who connects to
// whom and moves the synapse counts (weight placement); degree and strength move the partners
// (wiring). The two are reported apart and never added.
export type Effect = 'placement' | 'wiring' | 'other';
export function effectOf(family: string): Effect {
  const base = family.replace(/-sign$/, '');
  if (base === 'weights') return 'placement';
  if (base === 'degree' || base === 'strength') return 'wiring';
  return 'other';
}
export const EFFECT_WORDS: Record<Effect, {title: string; text: string}> = {
  wiring: {
    title: 'The wiring effect',
    text: 'Partners move. Each connection keeps its own synapse count, so this asks whether who connects to whom matters.',
  },
  placement: {
    title: 'The weight-placement effect',
    text: 'Who connects to whom stays. The synapse counts move between connections, so this asks whether where the strong connections sit matters.',
  },
  other: {
    title: 'Other shuffles',
    text: 'Each keeps a different part of the wiring, listed beside it.',
  },
};

// Family names as a person reads them.
export const FAMILY_WORDS: Record<string, string> = {
  weights: 'Weights',
  degree: 'Degree',
  strength: 'Strength',
  side: 'Side',
  'super-class': 'Super class',
  'cell-type': 'Cell type',
  boundary: 'Boundary',
  'erdos-renyi': 'Erdős–Rényi',
  'strength-sa': 'Strength, annealed',
  geometry: 'Geometry',
};
export const familyName = (family: string) => {
  const sign = family.endsWith('-sign');
  const base = family.replace(/-sign$/, '');
  return `${FAMILY_WORDS[base] ?? base}${sign ? ', by sign' : ''}`;
};

// What a family keeps, from its claims, in a few words.
const CLAIM_WORDS: Record<string, string> = {
  same_pairs: 'who connects to whom',
  out_degree: 'degrees',
  out_strength: 'output synapses',
  in_strength: 'input synapses',
  weights: 'synapse counts',
  type_blocks: 'cell-type blocks',
  super_class_blocks: 'super-class blocks',
  side_blocks: 'side blocks',
  sign_in_degree: 'inputs by sign',
  boundary_connections: 'input and readout connections',
};
export function keptWords(claims: string[]): string[] {
  const words: string[] = [];
  for (const claim of claims) {
    const word = CLAIM_WORDS[claim];
    if (word && !words.includes(word)) words.push(word);
  }
  return words;
}

// The score names of a comparison, in report order, open-loop scores first.
export function scoreNames(result: NullsResult): string[] {
  const names = Object.keys(result.comparison.real.scores ?? {});
  return [
    ...names.filter((n) => n.startsWith('open_loop.')),
    ...names.filter((n) => !n.startsWith('open_loop.')),
  ];
}

// The score a comparison opens on: the change an experiment made, where there is one, since that is
// what it asks about (placings in backend/src/digitalfly/data/headline.py).
export const openingScore = (names: string[]): string =>
  names.find((n) => n.startsWith('open_loop.change.')) ?? names[0] ?? '';

// "open_loop.activity.MBON / MBON-e1" → "Activity of MBON / MBON-e1"; built-in names read as words.
export function scoreTitle(name: string): string {
  const open = name.match(/^open_loop\.(activity|change)\.(.+)$/);
  if (open) return open[1] === 'activity' ? `Activity of ${open[2]}` : `Change in ${open[2]}`;
  const words: Record<string, string> = {
    turn_target_right: 'Turn toward a target on the right',
    turn_target_left: 'Turn toward a target on the left',
    equal_input_turn: 'Turn with equal input (side bias)',
    abs_equal_input_turn: 'Size of the side bias',
    steering_contrast: 'Steering contrast',
    toward_right: 'Turns toward the right target',
    toward_left: 'Turns toward the left target',
    toward_both: 'Turns toward both targets',
    mirror_asymmetry: 'Mirror asymmetry',
    readout_activity_equal: 'Readout activity with equal input',
  };
  return words[name] ?? name.replace(/_/g, ' ');
}

// The rows for one score and mode, grouped by effect: wiring, then weight placement, then others.
export function familyRows(
  result: NullsResult,
  score: string,
  mode: string,
): {effect: Effect; rows: (FamilyComparison & {stats: ScoreStats | null})[]}[] {
  const rows = result.comparison.families
    .filter((f) => f.mode === mode)
    .map((f) => ({...f, stats: f.scores?.[score] ?? null}));
  return (['wiring', 'placement', 'other'] as const)
    .map((effect) => ({effect, rows: rows.filter((r) => effectOf(r.family) === effect)}))
    .filter((g) => g.rows.length);
}

// Plain-words reading of where the measured value sits among its draws.
export function standing(stats: ScoreStats | null): string {
  if (!stats || stats.real === null || stats.percentile === null) return 'No score.';
  const p = stats.percentile;
  if (stats.n === 0) return 'No draws scored.';
  if (p >= 97.5) return 'Above every or nearly every draw.';
  if (p <= 2.5) return 'Below every or nearly every draw.';
  if (p > 95) return 'Near the upper edge of the draws.';
  if (p < 5) return 'Near the lower edge of the draws.';
  return 'Among the draws.';
}

// The smallest p a number of draws can give, two-sided with the +1 correction (docs/NULLS.md).
export const smallestP = (draws: number) => 2 / (draws + 1);

// What to add when a value is beyond every draw: its p is the smallest there is, and says as much
// about the number of draws as about the value. Null for any other place.
export function floorWords(stats: ScoreStats | null): string | null {
  if (!stats || stats.p_two_sided === null || stats.n < 1) return null;
  if (stats.p_two_sided > smallestP(stats.n) + 1e-9) return null;
  return `With ${count(stats.n)} ${stats.n === 1 ? 'draw' : 'draws'} p can go no lower.`;
}

// A small CSV reader (quoted fields, doubled quotes, CRLF), for the per-draw scores.
export function parseCsv(text: string): Record<string, string>[] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = '';
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"') {
        if (text[i + 1] === '"') {
          field += '"';
          i++;
        } else quoted = false;
      } else field += c;
    } else if (c === '"') quoted = true;
    else if (c === ',') {
      row.push(field);
      field = '';
    } else if (c === '\n' || c === '\r') {
      if (c === '\r' && text[i + 1] === '\n') i++;
      row.push(field);
      rows.push(row);
      row = [];
      field = '';
    } else field += c;
  }
  if (field || row.length) {
    row.push(field);
    rows.push(row);
  }
  const [header, ...body] = rows.filter((r) => r.length > 1 || r[0]);
  if (!header) return [];
  return body.map((r) => Object.fromEntries(header.map((h, i) => [h, r[i] ?? ''])));
}

// Every draw's value of one score, per "family mode", from the comparison's CSV.
export function drawValues(rows: Record<string, string>[], score: string): Map<string, number[]> {
  const column = `score.${score}`;
  const out = new Map<string, number[]>();
  for (const r of rows) {
    if (r.family === 'real' || r.error) continue;
    const v = Number(r[column]);
    if (r[column] === '' || !Number.isFinite(v)) continue;
    const key = `${r.family} ${r.mode}`;
    if (!out.has(key)) out.set(key, []);
    out.get(key)!.push(v);
  }
  return out;
}

// One shared axis for every family of a score: the measured value and every draw (or the range the
// statistics give), padded a little, never zero-wide. The padding never goes below zero when no
// value does, so an activity has no negative axis.
export function stripDomain(values: number[]): [number, number] {
  const finite = values.filter(Number.isFinite);
  if (!finite.length) return [0, 1];
  let lo = Math.min(...finite);
  let hi = Math.max(...finite);
  const floor = lo >= 0 ? 0 : -Infinity;
  const pad = hi - lo < 1e-12 ? Math.abs(hi) * 0.1 || 1 : (hi - lo) * 0.06;
  lo = Math.max(floor, lo - pad);
  hi += pad;
  return [lo, hi];
}

// Vertical places for dots on a strip, so equal values stack instead of hiding each other:
// a dot goes in the first lane (0, 1, -1, 2, -2, ...) that keeps it `gap` from its neighbours.
export function stackDots(xs: number[], gap: number, lanes = 7): number[] {
  const order = xs.map((x, i) => [x, i] as const).sort((a, b) => a[0] - b[0]);
  const placed: {x: number; lane: number}[] = [];
  const out = new Array<number>(xs.length).fill(0);
  const sequence = [0];
  for (let k = 1; sequence.length < lanes; k++) sequence.push(k, -k);
  for (const [x, i] of order) {
    const near = placed.filter((p) => Math.abs(p.x - x) < gap);
    const lane = sequence.find((l) => !near.some((p) => p.lane === l)) ?? 0;
    placed.push({x, lane});
    out[i] = lane;
  }
  return out;
}

// ---- Animals ------------------------------------------------------------------------------------

// The animal a circuit belongs to, as a short key the art is filed under: FlyWire's adult fly
// circuits carry no species; the rest say theirs.
export function animalKey(species: string | null | undefined): string {
  if (!species) return 'fly';
  if (/larva/i.test(species)) return 'larva';
  if (/elegans/i.test(species)) return 'worm';
  if (/drosophila/i.test(species)) return 'fly';
  if (/homo sapiens/i.test(species)) return 'human';
  const words = species
    .replace(/\(.*?\)/g, '')
    .trim()
    .toLowerCase()
    .split(/\s+/)
    .slice(0, 2);
  return words.join('-').replace(/[^a-z-]/g, '') || 'animal';
}

// "Caenorhabditis elegans (hermaphrodite, young adult)" → ["Caenorhabditis elegans", "hermaphrodite, young adult"].
export function splitSpecies(species: string): [string, string] {
  const m = species.match(/^([^(,]+?)\s*(?:\((.*)\)|,\s*(.*))?$/);
  if (!m) return [species, ''];
  return [m[1].trim(), (m[2] ?? m[3] ?? '').trim()];
}

const ROMAN: [number, string][] = [
  [10, 'X'],
  [9, 'IX'],
  [5, 'V'],
  [4, 'IV'],
  [1, 'I'],
];
export function roman(n: number): string {
  let out = '';
  for (const [value, letters] of ROMAN)
    while (n >= value) {
      out += letters;
      n -= value;
    }
  return out;
}
