// The Open loop page's form as plain data: where each brain starts, what a request holds, and what
// stops it from being sent. The server checks everything again.
import type {Probe, ConnectomeSettings, OpenLoopRequest, OpenLoopScanRequest} from '../api.gen.ts';
import {driveProblems, settingsProblem, type ScanResult} from './lab.ts';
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
  probe?: Probe | null;
  draw?: {seed: string; spread: string; probability: string} | null;
  // What a saved report brought along that the form has no field for (fromScan).
  carried?: {report: string; parameters: ConnectomeSettings} | null;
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
    probe: null,
    draw: null,
    carried: null,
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
  const p: ConnectomeSettings = {...form.carried?.parameters};
  if (form.threshold.trim()) p.synapse_threshold = Number(form.threshold);
  if (form.gain.trim()) p.global_gain = Number(form.gain);
  if (form.others) p.other_transmitters = form.others;
  if (form.dynamics) p.dynamics = form.dynamics;
  return Object.keys(p).length ? p : undefined;
}

// A saved report's settings split into those the forms have a field for and the rest.
export function splitSettings(parameters: Record<string, unknown> | undefined) {
  const {
    circuit: _circuit,
    backend: _backend,
    synapse_threshold: threshold,
    global_gain: gain,
    other_transmitters: others,
    dynamics,
    ...rest
  } = (parameters ?? {}) as ConnectomeSettings & {circuit?: string};
  return {
    fields: {
      threshold: threshold ? String(threshold) : '',
      gain: gain ? String(gain) : '',
      others: others ?? ('' as const),
      dynamics: dynamics ?? ('' as const),
    },
    rest: rest as ConnectomeSettings,
  };
}

// One line of a scan as an experiment of its own: the same brain, drive, settings and timing, that
// cell type changed as the scan changed it, and the scan's targets measured.
export function fromScan(scan: ScanResult, type: string, report: string): Partial<OpenLoopForm> {
  const {fields, rest} = splitSettings(scan.parameters);
  return {
    ...startFor(undefined),
    kind: 'one',
    watch: false,
    circuit: scan.circuit,
    suggested: false,
    fitted: !!scan.standing?.length,
    drive: scan.drive.map((d) => ({...d, side: d.side as Side})),
    changes: [
      {name: type, side: scan.side as Side, mode: scan.mode as Mode, value: scan.value ?? 0},
    ],
    measure: scan.target,
    target: scan.target,
    ...fields,
    ms: scan.ms,
    averageMs: scan.average_ms,
    seed: scan.seed ?? 0,
    carried: {report, parameters: rest},
  };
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
// watched over time also needs a timetable the server takes and a size under the cap, for which the
// brain's number of cell types is needed when nothing is chosen to measure. An empty or invalid
// number field is NaN in the form and is said here, never sent as 0.
export function formProblem(form: OpenLoopForm, cellTypes?: number): string | null {
  if (!form.circuit) return 'Choose a brain.';
  if (!Number.isInteger(form.ms) || form.ms < 1 || form.ms > 10000)
    return 'Give the run a whole number of ms from 1 to 10,000.';
  if (!Number.isInteger(form.averageMs) || form.averageMs < 0)
    return 'Give the averaging window a whole number of ms.';
  if (!Number.isInteger(form.seed) || form.seed < 0) return 'Give the seed as a whole number.';
  const drive = driveProblems(form.drive);
  if (drive) return drive;
  if (form.kind === 'one') {
    if (form.changes.some((m) => !m.name.trim()))
      return 'Choose a cell type for every change, or remove the empty one.';
    const valued = form.changes.filter((m) => m.mode !== 'silence');
    const empty = valued.find((m) => !Number.isFinite(m.value));
    if (empty) return `Give the change of ${empty.name} a value.`;
    const wide = valued.find((m) => m.value < 0 || m.value > 500);
    if (wide) return `Give the change of ${wide.name} a value from 0 to 500.`;
    if (form.watch) {
      if (form.draw) {
        const {seed, spread, probability} = form.draw;
        if (form.probe || form.dynamics === 'spiking')
          return 'Use one wiring draw in a rate model without a paired probe.';
        if (!seed.trim() || !Number.isInteger(+seed) || +seed < 0 || +seed > 2147483647)
          return 'Choose a whole draw seed between 0 and 2147483647.';
        if (
          !spread.trim() ||
          !(+spread >= 0 && +spread <= 1) ||
          !(+probability >= 0 && +probability <= 1)
        )
          return 'Spread and probability must be between zero and one.';
        if (probability.trim() && form.others !== 'excitatory')
          return 'Set unknown transmitters to excitatory so every unsigned connection enters the draw.';
      }
      if (form.probe) {
        if (
          form.changes.length ||
          form.switches.length ||
          form.fitted ||
          form.dynamics === 'spiking'
        )
          return 'A paired probe needs a rate model without fitting, changes or switches. Remove other changes or choose no probe.';
        if (!form.probe.source.trim() || !form.probe.target.trim())
          return 'Choose both parts for the paired probe.';
        if (!(Number(form.probe.strength) > 0 && Number(form.probe.strength) <= 1))
          return 'Choose a strength above zero and at most one.';
      }
      const switches = switchProblem(form.switches, form.ms, form.changes, form.drive);
      if (switches) return switches;
      const every = form.recordEvery.trim() ? Number(form.recordEvery) : null;
      if (every !== null && !Number.isInteger(every)) return 'Record every whole number of ms.';
      const parts = form.measure.length || cellTypes;
      const plan = parts ? tracePlan(form.ms, parts, every) : null;
      if (plan?.problem) return plan.problem;
    }
  } else {
    if (!form.target.length) return 'Add at least one target cell type to rank the others by.';
    if (form.scanMode !== 'silence' && !Number.isFinite(form.scanValue))
      return 'Give the scan a value to scale or activate by.';
    if (form.scanMode !== 'silence' && (form.scanValue < 0 || form.scanValue > 500))
      return 'Give the scan a value from 0 to 500.';
  }
  if (!(form.averageMs <= form.ms)) return 'The averaging window cannot be longer than the run.';
  return settingsProblem(form);
}

// A starting example keeps only the parts the chosen brain has, so its first run is never refused
// for a name it lacks (the steering circuit has no LC10d or LC10e). A form default only.
export function keepKnown(start: Partial<OpenLoopForm>, known: Set<string>): Partial<OpenLoopForm> {
  return {
    ...start,
    ...(start.drive ? {drive: start.drive.filter((d) => known.has(d.cell_type))} : {}),
    ...(start.changes ? {changes: start.changes.filter((c) => known.has(c.name))} : {}),
    ...(start.measure ? {measure: start.measure.filter((m) => known.has(m))} : {}),
    ...(start.target ? {target: start.target.filter((m) => known.has(m))} : {}),
  };
}

// The names a starting example uses, to look up in the brain before it is shown.
export const exampleNames = (start: Partial<OpenLoopForm>): string[] => [
  ...new Set([
    ...(start.drive ?? []).map((d) => d.cell_type),
    ...(start.changes ?? []).map((c) => c.name),
    ...(start.measure ?? []),
    ...(start.target ?? []),
  ]),
];

// The form kept as a draft in this browser (localDrafts.ts), read back with every field checked.
// A draft that cannot be read is ignored. NaN fields come back empty, as JSON has no NaN.
export const OPEN_LOOP_DRAFT = 'digitalfly.draft.open-loop.v1';
const SIDE_SET = ['both', 'left', 'right'];
const ACTION_SET = ['silence', 'scale', 'activate', 'release', 'drive', 'stop-drive'];
const num = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : NaN);
// A field the draft does not have takes its default; one saved empty (JSON null) stays empty.
const numOr = (v: unknown, d: number) => (v === undefined ? d : num(v));
const str = (v: unknown, limit = 200) => (typeof v === 'string' && v.length <= limit ? v : '');
function readProbe(value: unknown): Probe | null {
  if (!value || typeof value !== 'object') return null;
  const p = value as Probe;
  if (!['gap', 'cut', 'patch'].includes(p.kind)) return null;
  return {
    kind: p.kind,
    source: str(p.source),
    target: str(p.target),
    strength: numOr(p.strength, 0.1),
    source_id: str(p.source_id) || null,
    target_id: str(p.target_id) || null,
  };
}
export function readOpenLoopDraft(value: unknown): OpenLoopForm | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  const v = value as Record<string, unknown>;
  const list = (x: unknown, limit: number) => (Array.isArray(x) ? x.slice(0, limit) : []);
  const obj = (x: unknown) => (x && typeof x === 'object' ? (x as Record<string, unknown>) : {});
  const side = (x: unknown) => (SIDE_SET.includes(x as string) ? (x as Side) : 'both');
  const mode = (x: unknown): Mode =>
    ['silence', 'scale', 'activate'].includes(x as string) ? (x as Mode) : 'silence';
  const circuit = str(v.circuit, 80);
  if (!circuit) return null;
  return {
    ...EMPTY,
    ...(v.draw !== undefined
      ? {
          draw: v.draw
            ? {
                seed: str(obj(v.draw).seed),
                spread: str(obj(v.draw).spread),
                probability: str(obj(v.draw).probability),
              }
            : null,
        }
      : {}),
    ...(v.probe !== undefined ? {probe: readProbe(v.probe)} : {}),
    ...(str(obj(v.carried).report)
      ? {
          carried: {
            report: str(obj(v.carried).report),
            parameters: obj(obj(v.carried).parameters) as ConnectomeSettings,
          },
        }
      : {}),
    kind: v.kind === 'scan' ? 'scan' : 'one',
    circuit,
    suggested: v.suggested === true,
    fitted: v.fitted === true,
    drive: list(v.drive, 32).map((d) => ({
      cell_type: str(obj(d).cell_type),
      side: side(obj(d).side),
      value: num(obj(d).value),
    })),
    changes: list(v.changes, 32).map((c) => ({
      name: str(obj(c).name),
      side: side(obj(c).side),
      mode: mode(obj(c).mode),
      value: num(obj(c).value),
    })),
    measure: list(v.measure, 64)
      .map((m) => str(m))
      .filter(Boolean),
    target: list(v.target, 64)
      .map((m) => str(m))
      .filter(Boolean),
    scanMode: mode(v.scanMode),
    scanValue: numOr(v.scanValue, EMPTY.scanValue),
    scanSide: side(v.scanSide),
    workers: [1, 2, 3, 4].includes(v.workers as number) ? (v.workers as number) : 2,
    ms: numOr(v.ms, EMPTY.ms),
    averageMs: numOr(v.averageMs, EMPTY.averageMs),
    seed: numOr(v.seed, EMPTY.seed),
    threshold: str(v.threshold, 20),
    gain: str(v.gain, 20),
    others: (['', 'excluded', 'excitatory'].includes(v.others as string)
      ? v.others
      : '') as OpenLoopForm['others'],
    dynamics: (['', 'rate', 'spiking'].includes(v.dynamics as string)
      ? v.dynamics
      : '') as OpenLoopForm['dynamics'],
    watch: v.watch === true,
    switches: list(v.switches, 64).map((r) => ({
      at: num(obj(r).at),
      action: (ACTION_SET.includes(obj(r).action as string)
        ? obj(r).action
        : 'silence') as SwitchRow['action'],
      name: str(obj(r).name),
      side: side(obj(r).side),
      value: num(obj(r).value),
    })),
    recordEvery: str(v.recordEvery, 10),
  };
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
