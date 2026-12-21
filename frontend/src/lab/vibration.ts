/** Keep the fixed five-control decision separate from the interactive comparison. */
export const vibrationControls = {
  reference_uv: 'Largest control per recording',
  neighbor_uv: 'Neighboring frequencies',
  quiet_uv: 'Quiet intervals',
  other_uv: 'Other vibrations',
  direct_uv: 'Direct 400 Hz response scaled to distortion',
  pickup_uv: 'Gain at the drive frequency scaled to distortion',
};
export type VibrationControl = keyof typeof vibrationControls;
type SingleControl = Exclude<VibrationControl, 'reference_uv'>;
const single = (Object.keys(vibrationControls) as VibrationControl[]).filter(
  (k): k is SingleControl => k !== 'reference_uv',
);
type Row = Record<VibrationControl, number> & {
  fly: number;
  amplitude_uv: number;
  limiting: SingleControl;
  phase_lock: number;
  piece_lock: number;
};
export type Vibration = {
  rows: Row[];
  development: boolean;
  status: 'exploratory' | 'pass' | 'fail' | 'inconclusive';
  total: number;
  median: number;
  interval: [number, number];
  met: number;
  phase: number;
};
const object = (x: unknown): x is Record<string, unknown> =>
  !!x && typeof x === 'object' && !Array.isArray(x);
const number = (x: unknown): x is number => typeof x === 'number' && Number.isFinite(x);
const close = (a: unknown, b: number) => number(a) && Math.abs(a - b) < 1e-8;
const median = (values: number[]) => {
  const v = [...values].sort((a, b) => a - b);
  return (v[Math.floor((v.length - 1) / 2)] + v[Math.floor(v.length / 2)]) / 2;
};
const between = (x: unknown) => number(x) && x >= 0 && x <= 1 + 1e-10;

export function vibrationResult(s: unknown): Vibration | null {
  if (!object(s) || s.command !== 'leg-vibration' || !Array.isArray(s.rows) || !object(s.rules))
    return null;
  const development = s.phase === 'development';
  const n = development ? 5 : 10;
  if ((!development && s.phase !== 'confirmation') || s.total !== n || s.rows.length !== n)
    return null;
  const rows: Row[] = [];
  const margins: number[] = [];
  let phase = 0,
    timing = 0;
  for (const [i, r] of s.rows.entries()) {
    if (!object(r) || r.fly !== i + (development ? 1 : 6)) return null;
    if (
      typeof r.excluded === 'string' &&
      r.excluded.length &&
      !development &&
      !('amplitude_uv' in r)
    )
      continue;
    if (
      !single.every((k) => number(r[k]) && r[k] >= 0) ||
      !number(r.amplitude_uv) ||
      r.amplitude_uv < 0 ||
      !between(r.phase_lock) ||
      !between(r.piece_lock) ||
      !number(r.min_projection_uv) ||
      !number(r.weakest_second_uv) ||
      r.weakest_second_uv < 0 ||
      !number(r.rank) ||
      !Number.isInteger(r.rank) ||
      r.rank < 1 ||
      (r.repeats !== 2 && r.repeats !== 3) ||
      r.states !== 4 ** (r.repeats - 1) ||
      r.rank > r.states
    )
      return null;
    const row = r as Row;
    const high = Math.max(...single.map((k) => row[k]));
    const margin = row.amplitude_uv - high;
    if (
      !single.includes(row.limiting) ||
      !close(high, row[row.limiting]) ||
      !close(row.reference_uv, high) ||
      !close(r.margin_uv, margin)
    )
      return null;
    if (
      margin > 0 &&
      row.phase_lock >= 0.9 &&
      row.piece_lock >= 0.7 &&
      r.rank === 1 &&
      r.min_projection_uv > 0
    )
      phase++;
    if (margin > 0 && r.weakest_second_uv > high) timing++;
    rows.push(row);
    margins.push(margin);
  }
  const size = rows.length;
  const interval = s.interval_uv;
  const wins = margins.filter((x) => x > 0).length;
  if (
    !size ||
    size !== s.n ||
    wins !== s.wins ||
    phase !== s.phase_matches ||
    timing !== s.timing_matches ||
    !number(s.median_uv) ||
    !close(s.median_uv, median(margins)) ||
    !Array.isArray(interval) ||
    interval.length !== 2 ||
    !interval.every(number) ||
    interval[0] > s.median_uv ||
    interval[1] < s.median_uv ||
    !between(s.sign_p)
  )
    return null;
  const rules = s.rules;
  if (development) {
    if (s.status !== 'exploratory' || Object.keys(rules).length) return null;
  } else {
    const loo =
      size > 1
        ? Math.min(...margins.map((_, i) => median(margins.filter((_, j) => j !== i))))
        : null;
    let count = 0;
    for (let code = 0; code < 2 ** size; code++)
      if (code.toString(2).replaceAll('0', '').length >= wins) count++;
    const p = count / 2 ** size;
    if (
      !close(s.sign_p, p) ||
      (loo === null ? s.leave_one_out_min_uv !== null : !close(s.leave_one_out_min_uv, loo))
    )
      return null;
    const expected = {
      coverage: size >= 8,
      magnitude: s.median_uv >= 1,
      interval: interval[0] > 0,
      signs: p <= 0.05,
      phase: phase * 10 >= size * 7,
      timing: timing * 5 >= size * 3,
      sensitivity: loo !== null && loo > 0,
    };
    if (
      Object.keys(rules).length !== 7 ||
      !Object.entries(expected).every(([k, v]) => rules[k] === v)
    )
      return null;
    if (
      s.status !==
      (size < 8 ? 'inconclusive' : Object.values(expected).every(Boolean) ? 'passed' : 'failed')
    )
      return null;
  }
  return {
    rows,
    development,
    total: n,
    median: s.median_uv,
    interval: [interval[0], interval[1]],
    met: Object.values(rules).filter(Boolean).length,
    status: development
      ? 'exploratory'
      : s.status === 'passed'
        ? 'pass'
        : s.status === 'failed'
          ? 'fail'
          : 'inconclusive',
    phase,
  };
}

export function against(result: Vibration, control: VibrationControl) {
  const rows = result.rows.map((r) => ({
    ...r,
    control: r[control],
    margin: r.amplitude_uv - r[control],
  }));
  return {
    rows,
    wins: rows.filter((r) => r.margin > 0).length,
    median: median(rows.map((r) => r.margin)),
  };
}
