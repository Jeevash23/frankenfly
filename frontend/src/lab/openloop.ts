// The Open loop page's form as plain data: where each brain starts, what a request holds, and what
// stops it from being sent. The server checks everything again.
import type {ConnectomeSettings, OpenLoopRequest, OpenLoopScanRequest} from '../api.gen.ts';
import {driveProblems} from './lab.ts';
import {switchProblem, tracePlan, type SwitchRow} from './trace.ts';

// The circuit fields the form reads (a subset of the circuit list's entries).
type CircuitInfo = {
  name: string;
  species?: string | null;
  suggested_parameters?: Record<string, unknown> | null;
  fitted?: unknown;
  edited?: {parent?: string | null} | null;
};

export type Side = 'both' | 'left' | 'right';
export type Mode = 'silence' | 'scale' | 'activate';
export type DriveRow = {cell_type: string; side: Side; value: number};
export type ChangeRow = {name: string; side: Side; mode: Mode; value: number};

export type OpenLoopForm = {
  kind: 'one' | 'scan';
  circuit: string;
  suggested: boolean;
  // A fitted brain run as fitted: its fitted gains and output multipliers (docs/FITTING.md).
  fitted: boolean;
  drive: DriveRow[];
  changes: ChangeRow[];
  measure: string[];
  target: string[];
  scanMode: Mode;
  scanValue: number;
  scanSide: Side;
  workers: number;
  ms: number;
  averageMs: number;
  seed: number;
  // Empty: the circuit's suggestion or the model's default.
  threshold: string;
  gain: string;
  others: '' | 'excluded' | 'excitatory';
  dynamics: '' | 'rate' | 'spiking';
  // Watch the run over time (open-loop-trace), with switches at chosen times.
  watch: boolean;
  switches: SwitchRow[];
  // Empty: the server's choice, about 250 samples a run.
  recordEvery: string;
};

const FLY_DRIVE = ['LC10a', 'LC10b', 'LC10c', 'LC10d', 'LC10e', 'LC10f'];

// Where each brain starts: a small, working example, so the first run says something. The fly's
// small-object pathway (LC10 to DNa02) and the larva's smell pathway (olfactory neurons to a
// mushroom-body output neuron), with the larva's settings from docs/CONNECTOMES.md.
export function startFor(circuit: CircuitInfo | undefined): Partial<OpenLoopForm> {
  const blank = {
    drive: [],
    changes: [],
    measure: [],
    target: [],
    threshold: '',
    gain: '',
    others: '',
    dynamics: '',
    fitted: false,
    switches: [],
    recordEvery: '',
  } as Partial<OpenLoopForm>;
  if (!circuit) return blank;
  const suggested = !!circuit.suggested_parameters;
  if (
    !circuit.species &&
    circuit.name.startsWith('fafb783-') &&
    circuit.name !== 'fafb783-whole-brain'
  )
    return {
      ...blank,
      suggested: false,
      drive: FLY_DRIVE.map((cell_type) => ({cell_type, side: 'both', value: 0.5})),
      changes: [{name: 'AOTU025', side: 'both', mode: 'silence', value: 0}],
      measure: ['DNa02', 'AOTU019', 'CB0359'],
      target: ['DNa02'],
    };
  if (circuit.name.startsWith('larva-winding2023'))
    return {
      ...blank,
      suggested,
      threshold: '1',
      gain: '0.002',
      drive: [{cell_type: 'sensory / olfactory', side: 'both', value: 0.5}],
      changes: [{name: 'KC', side: 'both', mode: 'silence', value: 0}],
      measure: ['MBON / MBON-e1', 'LN'],
      target: ['MBON / MBON-e1'],
    };
  // A fitted brain starts as fitted: its fitted gains are its suggested parameters, with its multipliers.
  if (circuit.fitted) {
    const parent = circuit.edited?.parent;
    const example = parent ? startFor({name: parent, species: circuit.species}) : blank;
    return {...example, threshold: '', gain: '', others: '', suggested: false, fitted: true};
  }
  return {...blank, suggested};
}

export const EMPTY: OpenLoopForm = {
  kind: 'one',
  circuit: '',
  suggested: false,
  fitted: false,
  drive: [],
  changes: [],
  measure: [],
  target: [],
  scanMode: 'silence',
  scanValue: 0.5,
  scanSide: 'both',
  workers: 2,
  ms: 500,
  averageMs: 100,
  seed: 0,
  threshold: '',
  gain: '',
  others: '',
  dynamics: '',
  watch: false,
  switches: [],
  recordEvery: '',
};

// The parameters a request sets: only what the reader filled in.
export function chosenParameters(form: OpenLoopForm): ConnectomeSettings | undefined {
  const p: ConnectomeSettings = {};
  if (form.threshold.trim()) p.synapse_threshold = Number(form.threshold);
  if (form.gain.trim()) p.global_gain = Number(form.gain);
  if (form.others) p.other_transmitters = form.others;
  if (form.dynamics) p.dynamics = form.dynamics;
  return Object.keys(p).length ? p : undefined;
}

export function openLoopRequest(form: OpenLoopForm): OpenLoopRequest {
  return {
    circuit: form.circuit,
    suggested: form.suggested,
    ...(form.fitted ? {fitted: true} : {}),
    parameters: chosenParameters(form),
    drive: form.drive.map((d) => ({cell_type: d.cell_type.trim(), side: d.side, value: d.value})),
    manipulations: form.changes.map((m) => ({
      name: m.name.trim(),
      side: m.side,
      mode: m.mode,
      ...(m.mode === 'silence' ? {} : {value: m.value}),
    })),
    measure: form.measure,
    ms: form.ms,
    average_ms: form.averageMs,
    seed: form.seed,
  };
}

export function scanRequest(form: OpenLoopForm): OpenLoopScanRequest {
  return {
    circuit: form.circuit,
    suggested: form.suggested,
    ...(form.fitted ? {fitted: true} : {}),
    parameters: chosenParameters(form),
    drive: form.drive.map((d) => ({cell_type: d.cell_type.trim(), side: d.side, value: d.value})),
    target: form.target,
    mode: form.scanMode,
    value: form.scanMode === 'silence' ? null : form.scanValue,
    side: form.scanSide,
    workers: form.workers,
    ms: form.ms,
    average_ms: form.averageMs,
    seed: form.seed,
  };
}

// What stops the form from being sent, in a sentence; the server checks everything again. A run
// watched over time also needs its switches in the run and its size under the cap, for which the
// brain's number of cell types is needed when nothing is chosen to measure.
export function formProblem(form: OpenLoopForm, cellTypes?: number): string | null {
  if (!form.circuit) return 'Choose a brain.';
  const drive = driveProblems(form.drive);
  if (drive) return drive;
  if (form.kind === 'one') {
    if (form.changes.some((m) => !m.name.trim()))
      return 'Choose a cell type for every change, or remove the empty one.';
    if (form.watch) {
      const switches = switchProblem(form.switches, form.ms);
      if (switches) return switches;
      const every = form.recordEvery.trim() ? Number(form.recordEvery) : null;
      if (every !== null && !Number.isInteger(every)) return 'Record every whole number of ms.';
      const parts = form.measure.length || cellTypes;
      const plan = parts ? tracePlan(form.ms, parts, every) : null;
      if (plan?.problem) return plan.problem;
    }
  } else if (!form.target.length) return 'Add at least one target cell type to rank the others by.';
  if (!(form.averageMs <= form.ms)) return 'The averaging window cannot be longer than the run.';
  if (form.threshold.trim() && !(Number(form.threshold) >= 1))
    return 'The synapse threshold is a whole number of 1 or more.';
  if (form.gain.trim() && !(Number(form.gain) > 0)) return 'The global gain is a number above 0.';
  return null;
}

// Parts named in the page's address (from the Parts page): "drive", "silence" and "measure", each
// one cell type or several joined by "|".
export type FocusParts = {
  drive?: string | null;
  silence?: string | null;
  measure?: string | null;
};

const named = (value: string | null | undefined) =>
  (value ?? '')
    .split('|')
    .map((s) => s.trim())
    .filter(Boolean)
    .slice(0, 32);

// The form a link asks for, on top of where the brain starts: driving parts replaces the drive and
// drops the example's change; silencing parts keeps the example's drive, which a change needs;
// measured parts replace the measure list. Null when the link names nothing.
export function fromParts(
  start: Partial<OpenLoopForm>,
  focus: FocusParts,
): Partial<OpenLoopForm> | null {
  const drive = named(focus.drive);
  const silence = named(focus.silence);
  const measure = named(focus.measure);
  if (!drive.length && !silence.length && !measure.length) return null;
  const out: Partial<OpenLoopForm> = {kind: 'one'};
  if (drive.length) {
    out.drive = drive.map((cell_type) => ({cell_type, side: 'both', value: 0.5}));
    out.changes = [];
    out.measure = [];
  }
  if (silence.length) {
    out.changes = silence.map((name) => ({name, side: 'both', mode: 'silence', value: 0}));
    out.measure = (start.measure ?? []).filter((m) => !silence.includes(m));
  }
  if (measure.length) out.measure = measure;
  return out;
}

// A drive list with a set's parts added at 0.5 on both sides, each once, at most 32 rows.
export function drivenParts(drive: DriveRow[], parts: string[]): DriveRow[] {
  const kept = drive.filter((d) => d.cell_type.trim());
  const fresh = parts.filter((p) => !kept.some((d) => d.cell_type === p));
  return [
    ...kept,
    ...fresh.map((cell_type) => ({cell_type, side: 'both' as Side, value: 0.5})),
  ].slice(0, 32);
}
