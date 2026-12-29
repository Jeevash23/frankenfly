import type {Config, Job} from './types.ts';
import {jobActive} from './jobs.ts';
import {num, signed} from './lab/lab.ts';

// Validation scorecards (GET /api/scorecards): published perturbation → behavior results, scored
// per model by scripts/toolkit.py scorecard or a background job (POST /api/scorecards/run).

export type ScorecardStatus =
  'pass' | 'partial' | 'fail' | 'inconclusive' | 'not_testable' | 'blocked' | 'error';
export type ScorecardSource = {citation: string; doi: string; url: string; finding: string};
export type ScorecardTest = {
  id: string;
  title: string;
  source: ScorecardSource;
  manipulation: string;
  measure: string;
  rule: string;
  caveats: string[];
  cell_types: string[][];
  needs: string[];
};
export type ScorecardResult = {
  id: string;
  title: string;
  status: ScorecardStatus;
  source: ScorecardSource;
  rule: string;
  cell_types: string[];
  measured: ({text: string; value: number | null; unit: string} & Record<string, unknown>) | null;
  reasons: string[];
  by_construction: string | null;
  caveats: string[];
  trials?: number;
};
export type Scorecard = {
  key: string;
  version: number;
  created: string;
  engine: 'toy' | 'flygym';
  seeds: number[];
  duration_s: number;
  model: {
    neural_model: 'engineered' | 'connectome';
    circuit: string | null;
    dynamics: 'rate' | 'spiking' | null;
    readout_types: string[];
    label: string;
    // Model settings scored in place of the defaults, by the command line.
    settings?: Record<string, unknown>;
  };
  summary: Record<ScorecardStatus, number> & {scored: number; text: string};
  tests: ScorecardResult[];
  trial_count: number;
};
export type ScorecardListing = {version: number; tests: ScorecardTest[]; scorecards: Scorecard[]};
export type ScorecardRequest = {
  model: 'engineered' | 'connectome';
  circuit: string | null;
  dynamics: 'rate' | 'spiking';
  engine: 'toy' | 'flygym';
};

export const STATUS_TEXT: Record<ScorecardStatus, string> = {
  pass: 'Pass',
  partial: 'Partial',
  fail: 'Fail',
  inconclusive: 'Inconclusive',
  not_testable: 'Not testable',
  blocked: 'Blocked',
  error: 'Did not run',
};
// A symbol beside each word, so a status never reads by color alone.
export const STATUS_MARK: Record<ScorecardStatus, string> = {
  pass: '✓',
  partial: '◐',
  fail: '✗',
  inconclusive: '?',
  not_testable: '–',
  blocked: '⊘',
  error: '!',
};

// The request that scores the model the Workbench has loaded.
export function requestFor(config: Config | undefined, engine: 'toy' | 'flygym'): ScorecardRequest {
  const connectome = config?.neural_model === 'connectome';
  return {
    model: connectome ? 'connectome' : 'engineered',
    circuit: connectome ? config!.connectome_parameters.circuit : null,
    dynamics: connectome ? config!.connectome_parameters.dynamics : 'rate',
    engine,
  };
}

// The scorecard file name the server gives that request's model (scorecard.Target.key, without
// custom settings).
export function keyFor(r: ScorecardRequest): string {
  return r.model === 'engineered'
    ? `engineered-${r.engine}`
    : `connectome-${r.circuit}-${r.dynamics}-${r.engine}`;
}

// The card to show first: the requested key if it was scored, else the newest.
export function pickCard(cards: Scorecard[], key: string | null): Scorecard | null {
  return cards.find((c) => c.key === key) ?? cards[0] ?? null;
}

// The models in an order that does not change as they are scored again: the engineered model, then the
// circuits by name, each by dynamics and body.
export const inOrder = (cards: Scorecard[]): Scorecard[] =>
  [...cards].sort(
    (a, b) =>
      Number(a.model.neural_model !== 'engineered') -
        Number(b.model.neural_model !== 'engineered') ||
      (a.model.circuit ?? '').localeCompare(b.model.circuit ?? '') ||
      a.key.localeCompare(b.key),
  );

// A model's label with its custom settings named, so that two scorings of one circuit can be told apart.
function modelLabel({label, settings}: Scorecard['model']): string {
  const named = Object.entries(settings ?? {}).map(
    ([k, v]) =>
      `${k.replaceAll('_', ' ')} ${typeof v === 'object' ? JSON.stringify(v) : String(v)}`,
  );
  return named.length ? label.replace('custom settings', named.join(', ')) : label;
}

// A model's name over its column, in two lines: the circuit, then the rest.
export function columnName(card: Scorecard): [string, string] {
  const [name, ...rest] = modelLabel(card.model).split(' · ');
  return [name, [...rest, card.engine === 'toy' ? 'toy body' : 'FlyGym body'].join(', ')];
}

// What the grid shows in a cell: a mark and the measured number. A pass that follows from the
// engineered readout is drawn hollow, so that it does not read as evidence about the wiring.
export type GridMark = ScorecardStatus | 'hollow';
export function gridCell(result: ScorecardResult | undefined): {
  mark: GridMark | null;
  number: string;
} {
  if (!result) return {mark: null, number: ''};
  const mark = result.status === 'pass' && result.by_construction ? 'hollow' : result.status;
  const {value = null, unit = ''} = result.measured ?? {};
  if (value === null || !Number.isFinite(value)) return {mark, number: ''};
  return {mark, number: unit.includes('÷') ? num(value) : signed(value)};
}

// The marks a grid needs a key for: the common six, and the two rare ones where a result has them.
export function gridKey(cards: Scorecard[]): [GridMark, string][] {
  const found = new Set(cards.flatMap((c) => c.tests.map((t) => t.status)));
  return [
    ['pass', STATUS_TEXT.pass],
    ['hollow', 'Pass by construction'],
    ['partial', STATUS_TEXT.partial],
    ['fail', STATUS_TEXT.fail],
    ['not_testable', STATUS_TEXT.not_testable],
    ['blocked', STATUS_TEXT.blocked],
    ...(['inconclusive', 'error'] as const)
      .filter((s) => found.has(s))
      .map((s): [GridMark, string] => [s, STATUS_TEXT[s]]),
  ];
}

// The unit of a test's number without its note in brackets, from the first model that has one.
export function testUnit(cards: Scorecard[], id: string): string {
  for (const card of cards) {
    const unit = card.tests.find((t) => t.id === id)?.measured?.unit;
    if (unit) return unit.replace(/\s*\(.*\)$/, '');
  }
  return '';
}

// Of a model's scored tests, the passes that do not follow from the engineered readout.
export const earned = (card: Scorecard): number =>
  card.tests.filter((t) => t.status === 'pass' && !t.by_construction).length;

// Scorecard jobs that finished between two listings, so the panel reloads its cards.
export function finishedScorecards(before: Job[], after: Job[]): number {
  const settled = new Set(before.filter((j) => !jobActive(j)).map((j) => j.id));
  return after.filter((j) => j.kind === 'scorecard' && !jobActive(j) && !settled.has(j.id)).length;
}

// "fafb783-dna02 · rate · toy body".
export function cardLabel(card: Scorecard): string {
  return `${modelLabel(card.model)} · ${card.engine === 'toy' ? 'toy body' : 'FlyGym body'}`;
}

// What the result cell says: the measured number, or why there is none.
export function resultDetail(result: ScorecardResult): string {
  if (result.measured) return result.measured.text;
  return result.reasons.join('; ') || 'No measurement.';
}
