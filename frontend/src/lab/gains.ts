// The same open-loop experiment at other global gains (POST /api/experiments/open-loop-gains), as
// plain functions the tests can check. GainsFigure.tsx draws them.
import type {ConnectomeSettings, OpenLoopGainsRequest} from '../api.gen.ts';
import type {Intervention, OpenLoopResult} from './lab.ts';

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
