// The Fit a brain page as plain data: the form, what a request holds and what stops it, and how
// the honesty report is read and drawn. The server checks everything again (docs/FITTING.md).
import type {ConnectomeSettings, FitPart, FitRequest, FitTarget, FreeSetting} from '../api.gen.ts';
import {driveProblems} from './lab.ts';
import type {DriveRow, Mode, Side} from './openloop.ts';

// ---- The form -----------------------------------------------------------------------------------

export type Relation = 'equals' | 'above' | 'below';
// A part a target reads: one cell type, or several pooled under a name (a set or the highlight).
export type PartRow = {types: string[]; name: string; side: Side};
export type ChangeRow = {name: string; mode: Mode | 'none'; side: Side; value: number};
export type TargetRow = {
  label: string;
  drive: DriveRow[];
  change: ChangeRow;
  measure: PartRow;
  relation: Relation;
  value: number;
  // above and below: compare with another part, or with the same part without the change.
  compare: 'part' | 'unmanipulated';
  other: PartRow;
  margin: number;
  source: string;
  heldOut: boolean;
};
export type GainRow = {on: boolean; low: string; high: string};
export type Holdout = 'auto' | 'chosen' | 'leave-one-out' | 'none';

export type FitForm = {
  circuit: string;
  suggested: boolean;
  globalGain: GainRow;
  inputGain: GainRow;
  signs: string[];
  multipliers: string[];
  targets: TargetRow[];
  holdout: Holdout;
  starts: number;
  fitSeed: number;
  evaluations: string;
  wiring: boolean;
  families: string[];
  draws: number;
  workers: number;
  ms: number;
  averageMs: number;
  threshold: string;
  gain: string;
  others: '' | 'excluded' | 'excitatory';
  note: string;
};

// The limits the server keeps (digitalfly/fit.py LIMITS), so the form can say so before sending.
export const LIMITS = {
  free: 12,
  signs: 8,
  multipliers: 8,
  targets: 24,
  looTargets: 8,
  starts: 16,
  draws: 50,
  wirings: 100,
};
// The shuffles the wiring test offers: those that keep the most and the least.
export const FIT_FAMILIES = ['degree', 'strength', 'weights', 'erdos-renyi'] as const;

export const part = (name = ''): PartRow => ({types: name ? [name] : [], name: '', side: 'both'});
export const noChange = (): ChangeRow => ({name: '', mode: 'none', side: 'both', value: 0.5});

export function blankTarget(drive = ''): TargetRow {
  return {
    label: '',
    drive: drive ? [{cell_type: drive, side: 'both', value: 0.5}] : [],
    change: noChange(),
    measure: part(),
    relation: 'equals',
    value: 0.2,
    compare: 'part',
    other: part(),
    margin: 0,
    source: '',
    heldOut: false,
  };
}

export const FIT_EMPTY: FitForm = {
  circuit: '',
  suggested: false,
  globalGain: {on: true, low: '', high: ''},
  inputGain: {on: false, low: '', high: ''},
  signs: [],
  multipliers: [],
  targets: [],
  holdout: 'auto',
  starts: 4,
  fitSeed: 0,
  evaluations: '',
  wiring: false,
  families: ['degree'],
  draws: 19,
  workers: 2,
  ms: 300,
  averageMs: 100,
  threshold: '',
  gain: '',
  others: '',
  note: '',
};

type CircuitInfo = {
  name: string;
  species?: string | null;
  body?: string | null;
  suggested_parameters?: Record<string, unknown> | null;
  edited?: unknown;
  null_draw?: unknown;
  neurons?: number | null;
  fitted?: {standing?: unknown[]} | null;
};

// A fitted brain with fitted output multipliers: its suggested parameters carry the gains and not the multipliers,
// so starting from them would run it half fitted, which the server refuses.
export const hasFittedMultipliers = (c: CircuitInfo | undefined) => !!c?.fitted?.standing?.length;

// Brains a fit may run on: not shuffled draws, and at most 50,000 neurons (the server's limit).
export const NEURON_LIMIT = 50_000;
export const fittable = (c: CircuitInfo) => !c.null_draw && (c.neurons ?? 0) <= NEURON_LIMIT;

// The worked example's free signs (docs/FITTING.md): cell types with no known transmitter.
export const LARVA_SIGNS = [
  'PN / mPN / olfactory 2nd_order PN / gustatory-external 2nd_order PN',
  'PN / mPN / mPN iACT bilateral LOWER / Multiglomerular PN 2 / olfactory 2nd_order PN',
  'MBON / MBON-d3',
];

// Where each brain starts: a small example that runs, so the first fit says something. The larva
// example is the worked example of docs/FITTING.md, with its targets labelled as they are there.
export function fitStart(circuit: CircuitInfo | undefined): Partial<FitForm> {
  const blank: Partial<FitForm> = {
    signs: [],
    multipliers: [],
    targets: [],
    threshold: '',
    gain: '',
    others: '',
    globalGain: {on: true, low: '', high: ''},
    inputGain: {on: false, low: '', high: ''},
  };
  if (!circuit) return blank;
  const suggested = !!circuit.suggested_parameters;
  if (circuit.name.startsWith('larva-winding2023')) {
    const odour = 'sensory / olfactory';
    const illustrative = 'Illustrative: not checked against a paper.';
    return {
      ...blank,
      suggested,
      threshold: '1',
      gain: '0.002',
      globalGain: {on: true, low: '0.0005', high: '0.05'},
      signs: circuit.name.endsWith('-signed') ? LARVA_SIGNS : [],
      targets: [
        {
          ...blankTarget(odour),
          label: 'Odour drives the Kenyon cells',
          measure: part('KC'),
          value: 0.01,
          source: 'Illustrative: a level chosen for the example, not a measured value.',
        },
        {
          ...blankTarget(odour),
          label: 'Kenyon cells drive MBON-e1',
          change: {name: 'KC', mode: 'silence', side: 'both', value: 0},
          measure: part('MBON / MBON-e1'),
          relation: 'below',
          compare: 'unmanipulated',
          margin: 0.02,
          source: illustrative,
        },
        {
          ...blankTarget(odour),
          label: 'Odour reaches MBON-m1',
          measure: part('MBON / MBON-m1 / CN-62'),
          relation: 'above',
          other: part('MBON / MBON-a1'),
          margin: 0.01,
          source: illustrative,
        },
        {
          ...blankTarget(odour),
          label: 'MBON-c1 stays below the Kenyon cells',
          measure: part('MBON / MBON-c1 / CN-59'),
          relation: 'below',
          other: part('KC'),
          source: illustrative,
        },
      ],
    };
  }
  if (!circuit.species && circuit.name.startsWith('fafb783-') && circuit.body !== 'none')
    return {
      ...blank,
      targets: [
        {
          ...blankTarget('LC10a'),
          label: 'Small-object input reaches DNa02',
          measure: part('DNa02'),
          relation: 'equals',
          value: 0.1,
          source: 'Illustrative: an example of the form, not checked against a paper.',
        },
      ],
    };
  return {...blank, suggested: suggested && !hasFittedMultipliers(circuit)};
}

// ---- The request --------------------------------------------------------------------------------

function partOf(row: PartRow): FitPart {
  const types = row.types.map((t) => t.trim()).filter(Boolean);
  return types.length === 1 && !row.name
    ? {type: types[0], side: row.side}
    : {types, name: row.name || null, side: row.side};
}

function bound(text: string): number | null {
  return text.trim() ? Number(text) : null;
}

export function freeSettings(form: FitForm): FreeSetting[] {
  const out: FreeSetting[] = [];
  for (const [kind, row] of [
    ['global_gain', form.globalGain],
    ['input_gain', form.inputGain],
  ] as const)
    if (row.on) out.push({kind, low: bound(row.low), high: bound(row.high)});
  for (const name of form.signs) out.push({kind: 'sign', part: name});
  for (const name of form.multipliers) out.push({kind: 'multiplier', part: name});
  return out;
}

export function targetOf(t: TargetRow): FitTarget {
  const change = t.change.mode === 'none' || !t.change.name.trim() ? [] : [t.change];
  return {
    label: t.label.trim() || null,
    drive: t.drive.map((d) => ({cell_type: d.cell_type.trim(), side: d.side, value: d.value})),
    manipulations: change.map((m) => ({
      name: m.name.trim(),
      side: m.side,
      mode: m.mode as Mode,
      ...(m.mode === 'silence' ? {} : {value: m.value}),
    })),
    measure: partOf(t.measure),
    relation: t.relation,
    value: t.relation === 'equals' ? t.value : null,
    compare:
      t.relation === 'equals'
        ? null
        : t.compare === 'unmanipulated'
          ? 'unmanipulated'
          : partOf(t.other),
    margin: t.relation === 'equals' ? 0 : t.margin,
    source: t.source.trim() || null,
    held_out: t.heldOut,
  };
}

export function chosenParameters(form: FitForm): ConnectomeSettings | undefined {
  const p: ConnectomeSettings = {};
  if (form.threshold.trim()) p.synapse_threshold = Number(form.threshold);
  if (form.gain.trim()) p.global_gain = Number(form.gain);
  if (form.others) p.other_transmitters = form.others;
  return Object.keys(p).length ? p : undefined;
}

export function fitRequest(form: FitForm): FitRequest {
  return {
    circuit: form.circuit,
    suggested: form.suggested,
    parameters: chosenParameters(form),
    free: freeSettings(form),
    targets: form.targets.map(targetOf),
    holdout: form.holdout,
    starts: form.starts,
    fit_seed: form.fitSeed,
    evaluations: form.evaluations.trim() ? Number(form.evaluations) : null,
    wiring: form.wiring ? {families: form.families as never, draws: form.draws, seed: 0} : null,
    workers: form.workers,
    ms: form.ms,
    average_ms: form.averageMs,
    note: form.note.trim() || null,
  };
}

// The held-out check the server will make for this form (the rule of FitRequest.holdout).
export function holdoutMode(form: FitForm): Exclude<Holdout, 'auto'> {
  if (form.holdout !== 'auto') return form.holdout;
  if (form.targets.some((t) => t.heldOut)) return 'chosen';
  const n = form.targets.length;
  return n >= 2 && n <= LIMITS.looTargets ? 'leave-one-out' : 'none';
}

// What stops the form from being sent, in a sentence.
export function fitProblem(form: FitForm): string | null {
  if (!form.circuit) return 'Choose a brain.';
  const free = freeSettings(form);
  if (!free.length) return 'Free at least one setting for the fit to choose.';
  if (free.length > LIMITS.free) return `At most ${LIMITS.free} free settings in one fit.`;
  if (form.signs.length > LIMITS.signs || form.multipliers.length > LIMITS.multipliers)
    return `At most ${LIMITS.signs} signs and ${LIMITS.multipliers} multipliers.`;
  for (const [name, row] of [
    ['global gain', form.globalGain],
    ['input gain', form.inputGain],
  ] as const) {
    if (!row.on) continue;
    const low = bound(row.low);
    const high = bound(row.high);
    if ((low !== null && !(low > 0)) || (high !== null && !(high > 0)))
      return `The ${name}'s bounds are numbers above 0.`;
    if (low !== null && high !== null && !(low < high))
      return `The ${name}'s lower bound must be below its upper bound.`;
  }
  if (!form.targets.length) return 'Add at least one target.';
  if (form.targets.length > LIMITS.targets) return `At most ${LIMITS.targets} targets in one fit.`;
  for (const [i, t] of form.targets.entries()) {
    const n = i + 1;
    if (!t.measure.types.some((x) => x.trim()))
      return `Target ${n} measures nothing. Choose a part.`;
    const drive = driveProblems(t.drive);
    if (drive) return `Target ${n}: ${drive}`;
    if (t.change.mode !== 'none' && !t.change.name.trim())
      return `Target ${n} changes a cell type it does not name. Name it, or choose no change.`;
    if (t.relation === 'equals' && !(t.value >= 0 && t.value <= 2))
      return `Target ${n} wants a value from 0 to 2.`;
    if (t.relation !== 'equals') {
      if (t.compare === 'unmanipulated' && t.change.mode === 'none')
        return `Target ${n} compares with the run without the change, so it needs a change.`;
      if (t.compare === 'part' && !t.other.types.some((x) => x.trim()))
        return `Target ${n} compares with a part it does not name.`;
      if (!(t.margin >= 0 && t.margin <= 1)) return `Target ${n}'s margin is from 0 to 1.`;
    }
  }
  const held = form.targets.filter((t) => t.heldOut).length;
  if (held && held === form.targets.length)
    return 'Every target is held out, so nothing is left to fit. Fit at least one.';
  if (form.holdout === 'chosen' && !held) return 'Mark at least one target as held out.';
  if (form.holdout === 'leave-one-out' && (form.targets.length < 2 || held))
    return 'Leave-one-out needs at least two targets and none marked as held out.';
  if (form.holdout === 'leave-one-out' && form.targets.length > LIMITS.looTargets)
    return `Leave-one-out takes at most ${LIMITS.looTargets} targets. Mark some as held out instead.`;
  if (form.wiring) {
    if (!form.families.length) return 'Choose at least one kind of shuffle for the wiring test.';
    if (!(form.draws >= 1 && form.draws <= LIMITS.draws))
      return `Draw from 1 to ${LIMITS.draws} shuffles of each kind.`;
    if (form.draws * form.families.length > LIMITS.wirings)
      return `At most ${LIMITS.wirings} shuffles in one wiring test.`;
  }
  if (!(form.averageMs <= form.ms)) return 'The averaging window cannot be longer than the run.';
  return null;
}

// How many fits the request makes: one, one per left-out target, and as many again per shuffle.
export function fitCount(form: FitForm): number {
  const folds = holdoutMode(form) === 'leave-one-out' ? form.targets.length : 0;
  const shuffles = form.wiring ? form.draws * form.families.length : 0;
  return (1 + folds) * (1 + shuffles);
}

// ---- The report ---------------------------------------------------------------------------------

export type Observed = {a: number; b: number | null; residual: number};
export type FitTargetResult = {
  number: number;
  label: string | null;
  source: string | null;
  text: string;
  role: 'fitted' | 'held out';
  relation: Relation;
  value: number | null;
  margin: number;
  compare: unknown;
  measure: {types: string[]; side?: string; name?: string; set?: {name: string}};
  default: Observed;
  fitted: Observed;
  left_out?: {residual: number};
};
export type FitSettingResult = {
  kind: 'global_gain' | 'input_gain' | 'sign' | 'multiplier';
  part: string | null;
  label: string;
  low: number;
  high: number;
  scale: 'log' | 'linear';
  default: number;
  fitted: number | null;
  continuous?: number;
  sign?: number;
  verdict: 'pinned' | 'unpinned' | 'unseen' | 'unsettled';
  text: string;
  as_well?: [number, number] | null;
  on_bound?: boolean;
  starts: {reaching_best: number; of: number; min: number | null; max: number | null};
};
export type WiringVerdict = {
  text: string;
  shows_wiring: boolean | null;
  p?: number;
  as_well?: number;
  shuffles?: number;
};
export type FitWiring = {
  families: string[];
  draws: number;
  compared: string;
  measured: number | null;
  failed: number;
  verdict: WiringVerdict;
  rows: {
    family: string;
    draw: number;
    fitted_rms?: number | null;
    held_out_rms?: number | null;
    error?: string | null;
  }[];
};
export type FitResult = {
  command: 'fit';
  circuit: string;
  species?: string;
  note?: string | null;
  not_fitted: string;
  loss: string;
  holdout: {mode: string; fitted_targets: number[]; held_out_targets: number[]};
  settings: FitSettingResult[];
  targets: FitTargetResult[];
  errors: {
    fitted: {defaults: number | null; fit: number | null};
    held_out: {fitted: number | null; defaults: number | null; error?: string} | null;
  };
  wiring_test: FitWiring | null;
  warnings: string[];
  labels: Record<string, string>;
  check?: {largest_difference: number | null; text: string} | null;
  runs: number;
  ms: number;
  average_ms: number;
  optimiser: {starts: number; evaluations_per_start: number};
  operations: unknown[];
  standing: unknown[];
};

export const isFit = (s: unknown): s is FitResult =>
  !!s &&
  typeof s === 'object' &&
  (s as {command?: unknown}).command === 'fit' &&
  Array.isArray((s as {settings?: unknown}).settings) &&
  Array.isArray((s as {targets?: unknown}).targets);

// One target drawn on a line of activity: the wanted value (or the compared part's activity, with
// the side the target wants), the defaults in grey, the fit in ink, and the error that remains as
// a red segment from the fit to where it should be.
export type TargetMarks = {
  // Where the fit should be: a value, or the edge of the allowed side of the compared activity.
  wanted: number;
  // above or below: the compared activity, and which side of it is allowed.
  compared: number | null;
  allowed: 'above' | 'below' | null;
  before: number;
  after: number;
  // The red segment, from the fit to the nearest acceptable value; none when the target is met.
  gap: [number, number] | null;
  met: boolean;
};

const TOLERANCE = 1e-6;

export function targetMarks(t: FitTargetResult, observed: Observed = t.fitted): TargetMarks {
  const after = observed.a;
  const before = t.default.a;
  if (t.relation === 'equals') {
    const wanted = t.value ?? 0;
    const met = Math.abs(after - wanted) <= TOLERANCE;
    return {
      wanted,
      compared: null,
      allowed: null,
      before,
      after,
      gap: met ? null : [Math.min(after, wanted), Math.max(after, wanted)],
      met,
    };
  }
  const compared = observed.b ?? 0;
  const edge = t.relation === 'above' ? compared + t.margin : compared - t.margin;
  const met = Math.abs(observed.residual) <= TOLERANCE;
  return {
    wanted: edge,
    compared,
    allowed: t.relation,
    before,
    after,
    gap: met ? null : [Math.min(after, edge), Math.max(after, edge)],
    met,
  };
}

// The span a set of targets is drawn on: from 0 to a little past the largest value, at least 0.1.
export function activityDomain(targets: FitTargetResult[]): [number, number] {
  let hi = 0.1;
  for (const t of targets) {
    for (const v of [t.default.a, t.fitted.a, t.default.b, t.fitted.b, t.value])
      if (typeof v === 'number' && Number.isFinite(v)) hi = Math.max(hi, v);
    if (t.margin) hi = Math.max(hi, (t.fitted.b ?? 0) + t.margin);
  }
  return [0, hi * 1.08];
}

// A setting's place on its bounds, from 0 to 1 (gains on a log scale, as the fit searched them).
export function settingPosition(
  s: Pick<FitSettingResult, 'low' | 'high' | 'scale'>,
  value: number,
) {
  if (!Number.isFinite(value)) return 0;
  if (s.scale === 'log') {
    const v = Math.min(Math.max(value, s.low), s.high);
    return (Math.log(v) - Math.log(s.low)) / (Math.log(s.high) - Math.log(s.low) || 1);
  }
  return Math.min(1, Math.max(0, (value - s.low) / (s.high - s.low || 1)));
}

export const VERDICT_WORDS: Record<FitSettingResult['verdict'], string> = {
  unsettled: 'not settled',
  pinned: 'pinned',
  unpinned: 'not pinned',
  unseen: 'not seen',
};

// The wiring test's values: the measured brain's error and each shuffle's, on the error compared.
export function wiringValues(w: FitWiring): number[] {
  const key = w.compared === 'held-out error' ? 'held_out_rms' : 'fitted_rms';
  return w.rows
    .filter((r) => !r.error)
    .map((r) => r[key])
    .filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
}

// The name a fitted brain is saved under, from a name the reader types.
export function fitName(text: string): string {
  return text
    .toLowerCase()
    .replace(/^edit-/, '')
    .replace(/^fit-/, '')
    .replace(/[^a-z0-9_-]+/g, '-')
    .replace(/^[-_]+/, '')
    .slice(0, 50);
}
