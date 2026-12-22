/** Display verified PFL3 report fields. Incomplete or inconsistent inputs fall back to Markdown. */
type Pair = [number, number];
export type ErrorIndex = 0 | 1;
type Measurements = {label: string; mean: Pair; scores: Pair[]};
type Slice = {label: string; n: number; observed: number; predicted: number; gain: Pair};
type TradePoint = {method: string; label: string; rmse: number; mae: number};
export type Tradeoff = {
  frontier: TradePoint[];
  lowerRmse: number;
  lowerMae: number;
  lowerBoth: number;
};
export type Steering = {
  tradeoff: Tradeoff | null;
  methods: Map<string, Measurements>;
  flies: number[];
  best: [string, string];
  gain: Pair;
  matched: Pair;
  interval: Pair;
  both: number;
  checks: number;
  status: string;
  windows: number;
  slices: Slice[];
};
const finite = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const count = (v: unknown): v is number => finite(v) && Number.isInteger(v) && v >= 0;
const object = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === 'object' && !Array.isArray(v);
const pair = (v: unknown): v is Pair => Array.isArray(v) && v.length === 2 && v.every(finite);
const close = (v: unknown, x: number) => finite(v) && Math.abs(v - x) < 1e-8;
const scores = (v: unknown): v is Pair => pair(v) && v[0] >= v[1] && v[1] >= 0;
const turnBins = ['0–15', '15–40', '40–90', '90–180', '180+'];
const methods = [
  'bilateral',
  'motion_13',
  'zero',
  'red_0_w13',
  'common_0_w13',
  'stale_0_w13',
  'reversed_long',
  'left_0_w13',
  'right_0_w13',
];
const diagnostics = new Set([
  'bilateral',
  'bilateral_older',
  'candidate',
  'both_long',
  'bilateral_ungated',
  'linear_green',
]);
const ruleNames = [
  'coverage',
  'strongest',
  'matched',
  'interval',
  'flies',
  'sensitivity',
  'timing',
];
const idx = [0, 1] as const;

function readTradeoff(x: unknown, candidate: Pair, best: Pair): Tradeoff | null {
  if (
    !object(x) ||
    x.scope !== 'post_decision' ||
    x.total !== 1404 ||
    !count(x.lower_rmse) ||
    !count(x.lower_mae) ||
    !count(x.lower_both) ||
    x.lower_both > Math.min(x.lower_rmse, x.lower_mae) ||
    x.lower_rmse + x.lower_mae - x.lower_both > x.total ||
    x.lower_rmse > 0 !== best[0] < candidate[0] ||
    x.lower_mae > 0 !== best[1] < candidate[1] ||
    !Array.isArray(x.frontier) ||
    !x.frontier.length ||
    x.frontier.length > x.total
  )
    return null;
  const frontier: TradePoint[] = [];
  const seen = new Set<string>();
  for (const p of x.frontier) {
    const prior = frontier.at(-1);
    if (
      !object(p) ||
      typeof p.method !== 'string' ||
      !p.method ||
      seen.has(p.method) ||
      diagnostics.has(p.method) ||
      typeof p.label !== 'string' ||
      !p.label ||
      !finite(p.rmse) ||
      !finite(p.mae) ||
      p.mae < 0 ||
      p.mae > p.rmse ||
      (prior && (p.rmse <= prior.rmse || p.mae >= prior.mae))
    )
      return null;
    seen.add(p.method);
    frontier.push({method: p.method, label: p.label, rmse: p.rmse, mae: p.mae});
  }
  const inside = frontier.filter((p) => p.rmse < candidate[0] && p.mae < candidate[1]).length;
  if (
    !close(frontier[0].rmse, best[0]) ||
    !close(frontier.at(-1)!.mae, best[1]) ||
    inside > 0 !== x.lower_both > 0 ||
    inside > x.lower_both ||
    frontier.filter((p) => p.rmse < candidate[0]).length > x.lower_rmse ||
    frontier.filter((p) => p.mae < candidate[1]).length > x.lower_mae
  )
    return null;
  return {frontier, lowerRmse: x.lower_rmse, lowerMae: x.lower_mae, lowerBoth: x.lower_both};
}

export function steeringResult(s: unknown): Steering | null {
  if (
    !object(s) ||
    s.command !== 'pfl3-steering' ||
    !object(s.means) ||
    !object(s.checks) ||
    !object(s.parts) ||
    !object(s.excluded) ||
    Object.keys(s.excluded).length ||
    !Array.isArray(s.rows) ||
    s.n !== 5 ||
    s.sessions !== 9 ||
    !count(s.windows) ||
    s.windows < 1 ||
    s.controls !== 1404 ||
    !pair(s.gain) ||
    !pair(s.matched_gain) ||
    !pair(s.joint_interval) ||
    !Array.isArray(s.best) ||
    s.best.length !== 2 ||
    !s.best.every((k) => typeof k === 'string' && !diagnostics.has(k))
  )
    return null;
  const dev = s.phase === 'development';
  if (!dev && s.phase !== 'confirmation') return null;
  const flies = Array.from({length: 5}, (_, i) => i + (dev ? 1 : 6));
  const map = new Map<string, Measurements>();
  const totals = new Map<number, number>();
  if (s.rows.length !== Object.keys(s.means).length * 5 || s.rows.length > 105) return null;
  for (const row of s.rows) {
    if (
      !object(row) ||
      typeof row.method !== 'string' ||
      !Object.hasOwn(s.means, row.method) ||
      typeof row.label !== 'string' ||
      !row.label ||
      !count(row.fly) ||
      !flies.includes(row.fly) ||
      !count(row.windows) ||
      row.windows === 0 ||
      !finite(row.rmse) ||
      !finite(row.mae) ||
      row.mae < 0 ||
      row.mae > row.rmse
    )
      return null;
    if (totals.has(row.fly) && totals.get(row.fly) !== row.windows) return null;
    totals.set(row.fly, row.windows);
    const key = row.method,
      mean = s.means[key];
    if (!scores(mean)) return null;
    const m = map.get(key) ?? {label: row.label, mean, scores: [] as Pair[]};
    if (m.label !== row.label || row.fly !== flies[m.scores.length]) return null;
    m.scores.push([row.rmse, row.mae]);
    map.set(key, m);
  }
  if (
    ![...methods, ...s.best].every((k) => map.has(k)) ||
    [...totals.values()].reduce((a, b) => a + b, 0) !== s.windows
  )
    return null;
  for (const m of map.values()) {
    if (
      m.scores.length !== 5 ||
      idx.some((i) => !close(m.mean[i], m.scores.reduce((a, b) => a + b[i], 0) / 5))
    )
      return null;
  }
  const candidate = map.get('bilateral')!,
    matched = map.get('motion_13')!;
  for (const i of idx) {
    const best = map.get(s.best[i])!.mean[i];
    if (
      !close(s.gain[i], best - candidate.mean[i]) ||
      !close(s.matched_gain[i], matched.mean[i] - candidate.mean[i])
    )
      return null;
    if ([...map.entries()].some(([k, m]) => !diagnostics.has(k) && best > m.mean[i] + 1e-8))
      return null;
  }
  const both = candidate.scores.filter((v, j) =>
    idx.every((i) => v[i] < matched.scores[j][i]),
  ).length;
  const joint = Math.min(...s.gain);
  if (s.both !== both || !close(s.joint, joint) || s.joint_interval[0] > s.joint_interval[1])
    return null;
  const rules = s.checks;
  if (dev) {
    if (s.status !== 'exploratory' || Object.keys(rules).length) return null;
  } else {
    if (
      !Array.isArray(s.matched_interval) ||
      s.matched_interval.length !== 2 ||
      !s.matched_interval.every((v) => pair(v) && v[0] <= v[1]) ||
      !pair(s.leave_one_out_min)
    )
      return null;
    const stable = s.leave_one_out_min;
    for (const i of idx) {
      const omit = flies.map((_, j) => matched.scores[j][i] - candidate.scores[j][i]);
      if (!close(stable[i], (omit.reduce((a, b) => a + b, 0) - Math.max(...omit)) / 4)) return null;
    }
    const parts = s.parts;
    const timing =
      ['stale_0_w13', 'reversed_long'].every((k) =>
        idx.every((i) => map.get(k)!.mean[i] > candidate.mean[i]),
      ) &&
      ['first', 'second', 'steady'].every((k) => {
        const part = parts[k];
        return object(part) && pair(part.matched_gain) && Math.min(...part.matched_gain) > 0;
      });
    if (
      Object.keys(rules).length !== ruleNames.length ||
      !ruleNames.every((k) => typeof rules[k] === 'boolean') ||
      rules.sensitivity !== Math.min(...stable) > 0 ||
      rules.timing !== timing ||
      rules.interval !== s.matched_interval.every((v) => v[0] > 0) ||
      !rules.coverage ||
      rules.strongest !== joint > 0 ||
      rules.flies !== both >= 4 ||
      rules.matched !== (s.matched_gain[0] >= 0.1 && s.matched_gain[1] >= 0.05) ||
      s.status !== (Object.values(rules).every(Boolean) ? 'passed' : 'failed')
    )
      return null;
  }
  const slices: Slice[] = [];
  for (const [j, key] of ['turn_0', 'turn_15', 'turn_40', 'turn_90', 'turn_180'].entries()) {
    const p = s.parts[key];
    if (p === undefined) continue;
    if (
      !object(p) ||
      !object(p.errors) ||
      !scores(p.errors.bilateral) ||
      !scores(p.errors.motion_13) ||
      !finite(p.abs_y) ||
      !finite(p.abs_p) ||
      p.abs_y < 0 ||
      p.abs_p < 0 ||
      !pair(p.matched_gain) ||
      !count(p.n) ||
      p.n === 0
    )
      return null;
    for (const i of idx)
      if (!close(p.matched_gain[i], p.errors.motion_13[i] - p.errors.bilateral[i])) return null;
    slices.push({
      label: turnBins[j],
      n: p.n,
      observed: p.abs_y,
      predicted: p.abs_p,
      gain: p.matched_gain,
    });
  }
  if (slices.length === 5 && slices.reduce((a, b) => a + b.n, 0) !== s.windows) return null;
  return {
    tradeoff: dev
      ? null
      : readTradeoff(s.tradeoff, candidate.mean, [
          map.get(s.best[0])!.mean[0],
          map.get(s.best[1])!.mean[1],
        ]),
    methods: map,
    flies,
    best: [s.best[0], s.best[1]],
    gain: s.gain,
    matched: s.matched_gain,
    interval: s.joint_interval,
    both,
    checks: Object.values(rules).filter(Boolean).length,
    status: dev ? 'Development only' : s.status === 'passed' ? 'Passed all checks' : 'Did not pass',
    windows: s.windows,
    slices,
  };
}

export function steeringComparison(study: Steering, reference: string, metric: ErrorIndex) {
  const candidate = study.methods.get('bilateral')!;
  const key = reference === 'best' ? study.best[metric] : reference;
  const other = study.methods.get(key)!;
  const rows = study.flies.map((fly, i) => ({
    fly,
    measured: candidate.scores[i][metric],
    other: other.scores[i][metric],
    gain: other.scores[i][metric] - candidate.scores[i][metric],
  }));
  return {
    label: other.label,
    rows,
    wins: rows.filter((r) => r.gain > 0).length,
    gain: other.mean[metric] - candidate.mean[metric],
    proposed: candidate.mean[metric],
    control: other.mean[metric],
  };
}

type SpikeRow = {
  recording: string;
  latency_ms: number;
  hits: number;
  reference: number;
  detected: number;
  precision: number;
  recall: number;
  f1: number;
};
export function spikeResult(s: unknown): SpikeRow[] | null {
  if (
    !object(s) ||
    s.command !== 'spike-latency' ||
    s.phase !== 'development' ||
    s.status !== 'exploratory' ||
    s.tolerance_ms !== 1 ||
    !Array.isArray(s.rows) ||
    s.rows.length !== 8 ||
    !Array.isArray(s.checks) ||
    s.checks.length !== 2
  )
    return null;
  const names = ['2021_07_12_0008', '2021_07_09_0003'];
  const rows: SpikeRow[] = [];
  for (const [i, r] of s.rows.entries()) {
    const j = Math.floor(i / 4),
      ref = s.checks[j];
    if (
      !object(r) ||
      r.recording !== names[j] ||
      r.latency_ms !== [15, 25, 45, 65][i % 4] ||
      !count(r.hits) ||
      !count(r.exact) ||
      r.exact > r.hits ||
      !count(r.reference) ||
      !count(r.detected) ||
      !r.reference ||
      !r.detected ||
      r.hits > Math.min(r.reference, r.detected) ||
      r.prefix_checks !== 4 ||
      !close(r.f1, (2 * r.hits) / (r.reference + r.detected)) ||
      !close(r.precision, r.hits / r.detected) ||
      !close(r.recall, r.hits / r.reference) ||
      !object(ref) ||
      ref.recording !== r.recording ||
      !object(ref.offline) ||
      ref.offline.reference !== r.reference ||
      ref.offline.exact !== r.reference ||
      ref.offline.detected !== r.reference ||
      ref.bins !== ref.matched_bins ||
      !count(ref.bins) ||
      ref.bins === 0
    )
      return null;
    rows.push(r as SpikeRow);
  }
  return rows;
}
