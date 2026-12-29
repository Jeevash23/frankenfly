// The same open-loop experiment at other global gains (POST /api/experiments/open-loop-gains), as
// plain functions the tests can check. GainsFigure.tsx draws them.
import type {ConnectomeSettings, OpenLoopGainsRequest} from '../api.gen.ts';
import {num, type Intervention, type OpenLoopResult} from './lab.ts';

export type GainsRow = {
  cell_type: string;
  neurons: number;
  driven: boolean;
  manipulated_type: boolean;
  // Mean activity at each gain, in the order of `gains`.
  baseline: number[];
  manipulated: number[];
};
export type GainsResult = {
  command: 'open-loop-gains';
  circuit: string;
  gain: number;
  gains: number[];
  drive: {cell_type: string; side: string; value: number}[];
  interventions: Intervention[];
  rows: GainsRow[];
  types_measured: number;
  ms: number;
  average_ms: number;
  units: string;
};

// A gains report the drawing can trust: rising gains with its own among them, and a value at each.
export function isGains(s: unknown): s is GainsResult {
  const r = s as GainsResult;
  return (
    !!s &&
    typeof s === 'object' &&
    r.command === 'open-loop-gains' &&
    Array.isArray(r.gains) &&
    r.gains.length > 1 &&
    r.gains.every((g, i) => g > 0 && (i === 0 || g > r.gains[i - 1])) &&
    r.gains.includes(r.gain) &&
    Array.isArray(r.interventions) &&
    Array.isArray(r.drive) &&
    Array.isArray(r.rows) &&
    r.rows.every((row) =>
      [row.baseline, row.manipulated].every(
        (v) => Array.isArray(v) && v.length === r.gains.length && v.every(Number.isFinite),
      ),
    )
  );
}

// A gain's place on the log axis, 0 at the lowest and 1 at the highest.
export const gainAt = (gains: number[], gain: number): number =>
  Math.log(gain / gains[0]) / Math.log(gains[gains.length - 1] / gains[0]);

// The gains a run takes when none are named (toolkit.gain_values): a quarter of its own to four times
// it in steps of √2, up to the largest the model takes.
const LARGEST = 1;
export const defaultGains = (own: number): number[] =>
  Array.from({length: 9}, (_, i) => own * 2 ** ((i - 4) / 2)).filter((g) => g <= LARGEST);

// What the button will run, in words. A brain whose gain is near 1 has less room above it.
export function gainsWords(own: number): string {
  const gains = defaultGains(own);
  const top =
    gains.length === 9
      ? 'four times it'
      : gains[gains.length - 1] === own
        ? 'its own'
        : num(gains[gains.length - 1]);
  return (
    `This runs the same experiment at ${gains.length} gains, from a quarter of that to ${top}.` +
    (gains.length === 9 ? '' : ` The model takes no gain above ${LARGEST}.`)
  );
}

// Where the numbers under the gain axis go: the experiment's own gain always, an end only where it
// does not touch it. `advance` is the width of a character.
export type GainLabel = {gain: number; text: string; x: number; anchor: 'start' | 'middle' | 'end'};
export function gainLabels(
  gains: number[],
  own: number,
  left: number,
  wide: number,
  advance = 7.3,
): GainLabel[] {
  const last = gains[gains.length - 1];
  const label = (gain: number): GainLabel => ({
    gain,
    text: num(gain),
    x: left + gainAt(gains, gain) * wide,
    anchor: gain === gains[0] ? 'start' : gain === last ? 'end' : 'middle',
  });
  const span = (l: GainLabel): [number, number] => {
    const w = l.text.length * advance;
    const from = l.anchor === 'start' ? l.x : l.anchor === 'end' ? l.x - w : l.x - w / 2;
    return [from, from + w];
  };
  const middle = label(own);
  // An own gain close to an end is kept inside the frame.
  const [from, to] = span(middle);
  if (from < left) Object.assign(middle, {x: left, anchor: 'start'});
  if (to > left + wide) Object.assign(middle, {x: left + wide, anchor: 'end'});
  const [a, b] = span(middle);
  const ends = [gains[0], last].filter((g) => g !== own).map(label);
  return [...ends.filter((e) => span(e)[1] + advance < a || span(e)[0] - advance > b), middle];
}

// The types a drawing shows: findings first, then those set by hand, at most `limit`.
export const drawnRows = (rows: GainsRow[], limit: number): GainsRow[] =>
  [...rows]
    .sort((a, b) => Number(a.driven || a.manipulated_type) - Number(b.driven || b.manipulated_type))
    .slice(0, limit);

// How many types a gains run takes from a result: those that changed most, which come first in it.
const TAKEN = 12;

// The request that runs a result's own experiment at other gains, everything else as it ran. Null
// for a result without a global gain to change: spiking dynamics, or a brain run as fitted.
export function gainsRequest(result: OpenLoopResult): OpenLoopGainsRequest | null {
  const {circuit: _circuit, ...parameters} = (result.parameters ?? {}) as ConnectomeSettings & {
    circuit?: string;
  };
  const fitted = (result as {fitted_state?: unknown}).fitted_state;
  if (result.dynamics !== 'rate' || result.standing?.length || fitted) return null;
  if (!(Number(parameters.global_gain) > 0) || !result.rows.length) return null;
  type Side = 'both' | 'left' | 'right';
  return {
    circuit: result.circuit,
    suggested: false,
    parameters,
    drive: result.drive.map((d) => ({...d, side: d.side as Side})),
    manipulations: result.interventions.map((m) => ({
      name: m.cell_type,
      side: m.side as Side,
      mode: m.mode as 'silence' | 'scale' | 'activate',
      ...(m.mode === 'silence' || m.value === null ? {} : {value: m.value}),
    })),
    measure: result.rows.slice(0, TAKEN).map((r) => r.cell_type),
    ms: result.ms,
    average_ms: result.average_ms,
    seed: result.seed,
  };
}
