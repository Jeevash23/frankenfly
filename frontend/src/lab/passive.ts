// Render only internally consistent paired summaries. Keep the original Markdown otherwise.
export const unmatched = {
  unchanged: 'No voltage change',
  schedule: 'Development step mean',
  curve: 'Normalized angle curve',
  movement: 'Movement only',
  neighbor: 'Nearby responses',
  local: 'Movement and neighbors',
  history: 'Movement, baseline and neighbors',
  narrow: 'Narrow neighborhood',
  broad: 'Broad neighborhood',
  shift_left: 'Previous step',
  shift_right: 'Next step',
  shift_half: 'Half a direction shifted',
};
export const alternatives = {
  ...unmatched,
  copy: 'Copy the earlier change',
  average: 'Average with the step mean',
  recent: 'Recent voltage',
  onset: 'Onset only',
  onset_motion: 'Onset and motion',
};
type Reference = keyof typeof alternatives;
type Method = Reference | 'matched' | 'onset_repeat';
export type Metric = 'rmse' | 'mae';
const methods = [...Object.keys(alternatives), 'matched', 'onset_repeat'] as Method[];
const references = Object.keys(unmatched) as (keyof typeof unmatched)[];
type Scores = Record<Method, [number, number]>;
type Row = {fly: number; fps: number; steps: number; scores: Scores};
type Phase = 'pass' | 'fail' | 'exploratory';
export type Passive = {
  status: Phase;
  met: number;
  gain: number;
  interval: [number, number];
  best: keyof typeof unmatched;
  rows: Row[];
  pairs: number;
};
const checks = [
  'coverage',
  'minimum',
  'interval',
  'tails',
  'absolute',
  'consistency',
  'influence',
  'timing',
  'assignment',
  'simple',
  'onset',
];
const finite = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const object = (v: unknown): v is Record<string, unknown> =>
  v !== null && typeof v === 'object' && !Array.isArray(v);
const close = (a: number, b: unknown) => finite(b) && Math.abs(a - b) < 1e-9;

export function passiveResult(summary: unknown): Passive | null {
  if (!object(summary) || summary.command !== 'leg-voltage') return null;
  const {phase, status, rows, records, n, pairs, best, means, interval, rules, gain, wins} =
    summary;
  if (
    (status !== 'pass' && status !== 'fail' && status !== 'exploratory') ||
    phase !== (status === 'exploratory' ? 'development' : 'confirmation') ||
    !Array.isArray(rows) ||
    !Array.isArray(records) ||
    records.length !== rows.length ||
    n !== records.length ||
    n < 6 ||
    n > 7 ||
    !finite(pairs) ||
    !finite(gain) ||
    typeof best !== 'string' ||
    !Object.hasOwn(unmatched, best) ||
    !object(means) ||
    !Array.isArray(interval) ||
    interval.length !== 2 ||
    !interval.every(finite) ||
    interval[0] > interval[1] ||
    !object(rules) ||
    Object.keys(rules).length !== checks.length ||
    !checks.every((k) => typeof rules[k] === 'boolean')
  )
    return null;
  const met = checks.filter((k) => rules[k]).length;
  const ref = best as keyof typeof unmatched;
  if (
    (status !== 'exploratory' && (status === 'pass') !== (met === checks.length)) ||
    rules.minimum !== gain >= 0.02 ||
    rules.interval !== interval[0] > 0 ||
    !rules.coverage
  )
    return null;
  const result: Row[] = [];
  const allowed = status === 'exploratory' ? [1, 2, 3, 4, 5, 6, 7] : [8, 9, 10, 12, 13, 14, 15];
  for (const [i, r] of records.entries()) {
    const paired = rows[i];
    if (
      !object(r) ||
      !object(paired) ||
      !object(r.scores) ||
      !finite(r.fly) ||
      !allowed.includes(r.fly) ||
      paired.fly !== r.fly ||
      !finite(r.steps) ||
      !Number.isInteger(r.steps) ||
      r.steps < 18 ||
      r.steps > 22 ||
      paired.steps !== r.steps ||
      !finite(r.fps) ||
      ![50, 60, 75].includes(r.fps) ||
      paired.fps !== r.fps
    )
      return null;
    const scores = {} as Scores;
    for (const method of methods) {
      const v = r.scores[method];
      if (
        !Array.isArray(v) ||
        v.length !== 2 ||
        !v.every(finite) ||
        v[1] < 0 ||
        v[0] < 0 ||
        v[1] > v[0] + 1e-9 ||
        !close(v[0], paired[method])
      )
        return null;
      scores[method] = [v[0], v[1]];
    }
    const change = scores[ref][0] - scores.matched[0];
    if (
      !close(change, r.gain) ||
      !close(change, paired.gain) ||
      !close(scores.matched[1], paired.matched_mae)
    )
      return null;
    result.push({fly: r.fly, steps: r.steps, fps: r.fps, scores});
  }
  if (
    new Set(result.map((r) => r.fly)).size !== n ||
    result.reduce((s, r) => s + r.steps, 0) !== pairs
  )
    return null;
  function average(key: Method, m: 0 | 1) {
    return result.reduce((s, r) => s + r.scores[key][m], 0) / result.length;
  }
  for (const key of methods) {
    const pair = means[key];
    if (!object(pair) || !close(average(key, 0), pair.rmse) || !close(average(key, 1), pair.mae))
      return null;
  }
  const improved = result.filter((r) => r.scores[ref][0] > r.scores.matched[0]).length;
  if (
    !close(average(ref, 0), Math.min(...references.map((k) => average(k, 0)))) ||
    !close(average(ref, 0) - average('matched', 0), gain) ||
    improved !== wins ||
    rules.consistency !== improved * 5 >= n * 4 ||
    rules.absolute !== average('matched', 1) < Math.min(...references.map((k) => average(k, 1)))
  )
    return null;
  return {status, met, gain, best: ref, interval: [interval[0], interval[1]], rows: result, pairs};
}

export function passiveComparison(result: Passive, reference: Reference, metric: Metric) {
  const after = reference === 'onset' || reference === 'recent' || reference === 'onset_motion';
  const method = after ? 'onset_repeat' : 'matched';
  const part = metric === 'rmse' ? 0 : 1;
  const rows = result.rows.map((r) => ({
    fly: r.fly,
    fps: r.fps,
    steps: r.steps,
    candidate: r.scores[method][part],
    reference: r.scores[reference][part],
    gain: r.scores[reference][part] - r.scores[method][part],
  }));
  return {
    after,
    rows,
    wins: rows.filter((r) => r.gain > 0).length,
    candidate: rows.reduce((s, r) => s + r.candidate, 0) / rows.length,
    baseline: rows.reduce((s, r) => s + r.reference, 0) / rows.length,
  };
}
