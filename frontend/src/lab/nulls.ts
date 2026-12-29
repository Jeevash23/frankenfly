// The Shuffled wiring page's form as plain data: the families, where each brain starts, what a
// request holds and what stops it. The server checks everything again (docs/NULLS.md).
import type {ConnectomeSettings, NullsRequest} from '../api.gen.ts';
import {driveProblems, openLoopBars, settingsProblem, type OpenLoopResult} from './lab.ts';
import type {DriveRow, Mode, Side} from './openloop.ts';

export const BASE_FAMILIES = [
  'weights',
  'degree',
  'strength',
  'side',
  'super-class',
  'cell-type',
  'boundary',
  'erdos-renyi',
] as const;

// What each shuffle keeps, in a line (the full table is in docs/NULLS.md).
export const FAMILY_KEEPS: Record<string, string> = {
  weights: 'Keeps who connects to whom. Moves the synapse counts.',
  degree: 'Keeps every neuron’s number of partners. Moves the partners.',
  strength: 'As degree, and keeps every neuron’s input synapses.',
  side: 'As degree, and keeps the connections between sides.',
  'super-class': 'As degree, and keeps the connections between super classes.',
  'cell-type': 'As degree, and keeps the connections between cell types.',
  boundary: 'Keeps the connections out of the input and onto the readout.',
  'erdos-renyi': 'Keeps only the number of connections and their synapse counts.',
  'strength-sa':
    'Keeps every region’s number of partners, and its total weight closely but not exactly.',
  geometry: 'Keeps every region’s number of partners and how many connections each length has.',
};

// Shuffles for region-level brains, offered only where they apply: strength-sa needs real-valued
// (relative) weights, geometry needs each region's position. They have no by-sign version.
export const REGION_FAMILIES = ['strength-sa', 'geometry'] as const;
// The geometry null compares every pair of regions, so it stops at this many (as the server does).
export const GEOMETRY_MAX_NODES = 2000;

export const MAX_WIRINGS = 20_000;

export type NullsForm = {
  circuit: string;
  suggested: boolean;
  families: string[];
  bySign: boolean;
  draws: number;
  seed: number;
  workers: number;
  fixed: boolean;
  retuned: boolean;
  builtin: boolean;
  openScore: boolean;
  drive: DriveRow[];
  silence: string[];
  measure: string[];
  multiEdges: 'repair' | 'keep';
  threshold: string;
  gain: string;
  others: '' | 'excluded' | 'excitatory';
  dynamics: '' | 'rate' | 'spiking';
  // What an open-loop result brought along that the form has no field for (nullsFromResult).
  carried?: Carried | null;
};

export type Carried = {
  report: string;
  parameters: ConnectomeSettings;
  changes: Change[];
  ms: number;
  averageMs: number;
  seed: number;
};
type Change = {name: string; side: Side; mode: Mode; value: number | null};

export const NULLS_EMPTY: NullsForm = {
  circuit: '',
  suggested: false,
  families: ['weights', 'degree', 'strength'],
  bySign: false,
  draws: 20,
  seed: 0,
  workers: 2,
  fixed: true,
  retuned: false,
  builtin: true,
  openScore: false,
  drive: [],
  silence: [],
  measure: [],
  multiEdges: 'repair',
  threshold: '',
  gain: '',
  others: '',
  dynamics: '',
};

type CircuitInfo = {
  name: string;
  species?: string | null;
  body?: string | null;
  suggested_parameters?: Record<string, unknown> | null;
  weights?: {unit?: string; direction?: string} | null;
  positions?: {unit?: string; space?: string} | null;
  neurons?: number | null;
  fitted?: {standing?: unknown[]} | null;
};

// A fitted brain with output multipliers cannot start from its suggested parameters here: they carry the fitted
// gains and not the multipliers, which shuffled wiring cannot apply, and the server refuses that half state.
export const halfFitted = (c: CircuitInfo | undefined) => !!c?.fitted?.standing?.length;

// The region-level shuffles this brain can use.
export function regionFamilies(c: CircuitInfo | undefined): string[] {
  if (!c) return [];
  return REGION_FAMILIES.filter((f) =>
    f === 'strength-sa'
      ? c.weights?.unit === 'relative'
      : !!c.positions && (c.neurons ?? 0) <= GEOMETRY_MAX_NODES,
  );
}

// An undirected brain is shuffled as unordered pairs, which never makes a self-loop or a repeat.
export const isUndirected = (c: CircuitInfo | undefined) =>
  !!c && c.weights?.unit === 'relative' && c.weights?.direction === 'undirected';

// The families a form may keep when the brain changes: the base ones and the region ones it allows.
export const allowedFamilies = (form: NullsForm, c: CircuitInfo | undefined) =>
  form.families.filter(
    (f) => (BASE_FAMILIES as readonly string[]).includes(f) || regionFamilies(c).includes(f),
  );

// A brain with a body has the built-in turn scores; one without is scored by the open-loop score.
export const hasBody = (c: CircuitInfo | undefined) => !!c && c.body !== 'none';

export function nullsStart(circuit: CircuitInfo | undefined): Partial<NullsForm> {
  const blank: Partial<NullsForm> = {
    drive: [],
    silence: [],
    measure: [],
    threshold: '',
    gain: '',
    others: '',
    dynamics: '',
    retuned: false,
    carried: null,
  };
  if (!circuit) return blank;
  const body = hasBody(circuit);
  const base = {
    ...blank,
    suggested: !!circuit.suggested_parameters && !halfFitted(circuit),
    builtin: body,
    openScore: !body,
  };
  if (circuit.name.startsWith('larva-winding2023'))
    return {
      ...base,
      threshold: '1',
      gain: '0.002',
      drive: [{cell_type: 'sensory / olfactory', side: 'both', value: 0.5}],
      silence: ['KC'],
      measure: ['MBON / MBON-e1'],
    };
  return base;
}

// The most measured types a comparison takes from a result. Past it, only the one that changed most.
const CARRIED_TYPES = 8;

// The form that asks whether an open-loop result needs its wiring: the same brain, drive, changes,
// timing and settings, scored by the types it measured. Null for a result shuffled wiring cannot
// repeat (a brain run with fitted output multipliers).
export function nullsFromResult(result: OpenLoopResult, report: string): Partial<NullsForm> | null {
  const p = (result.parameters ?? {}) as ConnectomeSettings & {circuit?: string};
  if (result.standing?.length || !result.rows.length) return null;
  const {
    circuit: _circuit,
    backend: _backend,
    synapse_threshold: threshold,
    global_gain: gain,
    other_transmitters: others,
    dynamics,
    ...parameters
  } = p;
  const plain = result.rows.filter((r) => !r.driven && !r.manipulated_type);
  const {marked} = openLoopBars(result.rows);
  const measured = plain.length ? plain : result.rows;
  const changes = result.interventions.map((m) => ({
    name: m.cell_type,
    side: m.side as Side,
    mode: m.mode as Mode,
    value: m.mode === 'silence' ? null : m.value,
  }));
  const simple = (c: Change) => c.mode === 'silence' && c.side === 'both';
  return {
    circuit: result.circuit,
    suggested: false,
    builtin: false,
    openScore: true,
    drive: result.drive.map((d) => ({...d, side: d.side as Side})),
    silence: changes.filter(simple).map((c) => c.name),
    measure:
      measured.length <= CARRIED_TYPES
        ? measured.map((r) => r.cell_type)
        : [marked ?? measured[0].cell_type],
    threshold: threshold ? String(threshold) : '',
    gain: gain ? String(gain) : '',
    others: others ?? '',
    dynamics: dynamics ?? '',
    retuned: false,
    carried: {
      report,
      parameters,
      changes: changes.filter((c) => !simple(c)),
      ms: result.ms,
      averageMs: result.average_ms,
      seed: result.seed,
    },
  };
}

export function nullsFamilies(form: NullsForm): string[] {
  return form.families.flatMap((f) =>
    form.bySign && !(REGION_FAMILIES as readonly string[]).includes(f) ? [f, `${f}-sign`] : [f],
  );
}

export function nullsModes(form: NullsForm): ('fixed' | 'retuned')[] {
  return [
    ...(form.fixed ? (['fixed'] as const) : []),
    ...(form.retuned ? (['retuned'] as const) : []),
  ];
}

// How many wirings the comparison scores: every draw of every family in every mode.
export const wirings = (form: NullsForm) =>
  form.draws * nullsFamilies(form).length * nullsModes(form).length;

export function nullsRequest(form: NullsForm, body: boolean): NullsRequest {
  const carried = form.carried;
  const parameters: NonNullable<NullsRequest['parameters']> = {...carried?.parameters};
  if (form.threshold.trim()) parameters.synapse_threshold = Number(form.threshold);
  if (form.gain.trim()) parameters.global_gain = Number(form.gain);
  if (form.others) parameters.other_transmitters = form.others;
  if (form.dynamics) parameters.dynamics = form.dynamics;
  return {
    circuit: form.circuit,
    suggested: form.suggested,
    parameters: Object.keys(parameters).length ? parameters : undefined,
    families: nullsFamilies(form) as NullsRequest['families'],
    draws: form.draws,
    seed: form.seed,
    modes: nullsModes(form),
    multi_edges: form.multiEdges,
    builtin: body ? form.builtin : false,
    open_loop: form.openScore
      ? {
          drive: form.drive.map((d) => ({
            cell_type: d.cell_type.trim(),
            side: d.side,
            value: d.value,
          })),
          manipulations: [
            ...form.silence.map((name) => ({name, mode: 'silence' as const})),
            ...(carried?.changes ?? []).map(({value, ...m}) => ({
              ...m,
              ...(value === null ? {} : {value}),
            })),
          ],
          measure: form.measure,
          ...(carried ? {ms: carried.ms, average_ms: carried.averageMs, seed: carried.seed} : {}),
        }
      : null,
    workers: form.workers,
  };
}

export function nullsProblem(form: NullsForm, body: boolean, circuit?: CircuitInfo): string | null {
  if (!form.circuit) return 'Choose a brain.';
  if (!form.families.length) return 'Choose at least one kind of shuffle.';
  if (circuit && allowedFamilies(form, circuit).length !== form.families.length)
    return 'This brain cannot use every chosen shuffle. Strength, annealed needs real-valued weights and geometry needs region positions.';
  if (isUndirected(circuit) && form.multiEdges === 'keep')
    return 'This brain is undirected, so its shuffles never make self-loops or repeated pairs. Choose repaired.';
  if (!(form.draws >= 1 && form.draws <= 1000 && Number.isInteger(form.draws)))
    return 'Draw from 1 to 1,000 wirings of each kind.';
  if (!nullsModes(form).length) return 'Choose fixed scoring, re-tuned scoring, or both.';
  if (wirings(form) > MAX_WIRINGS)
    return `At most ${MAX_WIRINGS.toLocaleString('en-GB')} wirings in one comparison. Fewer draws or kinds.`;
  if (!body && form.retuned)
    return 'Re-tuning matches a readout, and this brain has no body or readout. Use fixed scoring.';
  if (form.retuned && form.dynamics === 'spiking')
    return 'Re-tuning sets the gain of rate dynamics. Use fixed scoring with spiking dynamics.';
  if (!body && !form.openScore)
    return 'A brain without a body is scored by the open-loop score. Measure at least one cell type.';
  if (!(body && form.builtin) && !form.openScore) return 'Choose at least one score.';
  if (form.openScore) {
    if (!form.measure.length) return 'Measure at least one cell type for the open-loop score.';
    const drive = driveProblems(form.drive);
    if (drive) return drive;
  }
  return settingsProblem(form);
}
