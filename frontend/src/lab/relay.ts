/** Read an anatomy receipt for display. Reject partial tables and numerically inconsistent summaries. */
export const references = [
  'own',
  'direct',
  'unsigned',
  'composition',
  'average',
  'binary',
  'counts',
  'segment_mean',
  'lineage_mean',
  'fine_mean',
] as const;
export const shuffleNames = [
  'weights',
  'degree',
  'sign',
  'target',
  'segment',
  'local_sign',
  'identity',
  'lineage',
] as const;
export const legNames = [
  'Same front',
  'Same middle',
  'Same hind',
  'Opposite front',
  'Opposite middle',
  'Opposite hind',
] as const;
const gates = [
  'coverage',
  'references',
  'shuffles',
  'margin',
  'breadth',
  'influence',
  'glutamate',
] as const;
type Pair = [number, number];
type Row = {
  name: string;
  prediction: number[][];
  profile: number[][];
  source_relays: Pair;
  target_relays: Pair;
  both: boolean;
  rmse: number;
  mae: number;
  own_rmse: number;
  own_mae: number;
};
type Method = {label: string; rmse: number; mae: number};
type Family = {
  label: string;
  mean: Pair;
  best: Pair;
  wins: Pair;
  p: Pair;
  joint: number;
  holm: number;
};
type Review = {
  scope: 'post_decision';
  reference: 'counts';
  wins: Pair;
  both: number;
  neither: number;
  leave_one_min: Pair;
  drop: {'5': Pair; '10': Pair};
  predictions: number[][];
};
export type RelayReport = {
  review?: Review;
  command: 'relay-map';
  status: 'exploratory' | 'failed' | 'passed';
  phase: 'confirmation' | 'development';
  rows: Row[];
  n: number;
  draws: number;
  legs: string[];
  supported: number;
  best: [(typeof references)[number], (typeof references)[number]];
  gain: Pair;
  joint: number;
  both: number;
  methods: Record<(typeof references)[number] | 'measured' | 'raw', Method>;
  families: Record<(typeof shuffleNames)[number], Family>;
  checks: Record<(typeof gates)[number], boolean>;
  robust: {without_four: Pair; drop_ten: Pair};
  no_glutamate: {measured: Pair; own: Pair};
};
function finite(x: unknown): x is number {
  return typeof x === 'number' && Number.isFinite(x);
}
function array(x: unknown, n: number) {
  return Array.isArray(x) && x.length === n;
}
function close(a: unknown, b: number) {
  return finite(a) && Math.abs(a - b) < 1e-9;
}
function pair(x: unknown): x is Pair {
  return Array.isArray(x) && x.length === 2 && x.every(finite);
}
function validCount(x: number) {
  return Number.isSafeInteger(x) && x >= 0;
}
function validProfile(x: number[][], n: number) {
  return (
    array(x, n) &&
    x.every(
      (a) =>
        array(a, 6) &&
        a.every((v) => finite(v) && Math.abs(v) <= 0.500000001) &&
        close(
          a.reduce((s, b) => s + b, 0),
          0,
        ),
    )
  );
}
function validFamily(f: Family, draws: number) {
  return (
    f &&
    typeof f.label === 'string' &&
    f.label.length > 0 &&
    pair(f.mean) &&
    pair(f.best) &&
    pair(f.wins) &&
    pair(f.p) &&
    f.p.every(
      (p, i) =>
        validCount(f.wins[i]) &&
        f.wins[i] <= draws &&
        f.best[i] >= 0 &&
        f.mean[i] >= f.best[i] - 1e-12 &&
        close(p, (f.wins[i] + 1) / (draws + 1)),
    ) &&
    close(f.joint, Math.max(...f.p)) &&
    finite(f.holm)
  );
}
function checkRow(row: Row, n: number) {
  if (
    !row ||
    typeof row.name !== 'string' ||
    !/^DN[a-z][0-9]{2}$/.test(row.name) ||
    !pair(row.source_relays) ||
    !row.source_relays.every((a) => validCount(a) && a >= 10) ||
    !pair(row.target_relays) ||
    !row.target_relays.every(validCount) ||
    !validProfile(row.profile, n) ||
    !validProfile(row.prediction, n)
  )
    return false;
  const target = row.profile.flat(),
    v = row.prediction.flat().map((x, i) => x - target[i]);
  const rmse = (a: number[]) => Math.sqrt(a.reduce((s, x) => s + x * x, 0) / a.length);
  const mae = (a: number[]) => a.reduce((s, x) => s + Math.abs(x), 0) / a.length;
  return (
    close(row.rmse, rmse(v)) &&
    close(row.mae, mae(v)) &&
    close(row.own_rmse, rmse(target)) &&
    close(row.own_mae, mae(target)) &&
    row.both === (row.rmse < row.own_rmse - 1e-12 && row.mae < row.own_mae - 1e-12)
  );
}
export function relayLoss(pred: number[], target: number[]): Pair {
  const d = pred.map((v, i) => v - target[i]);
  return [
    Math.sqrt(d.reduce((a, v) => a + v * v, 0) / d.length),
    d.reduce((a, v) => a + Math.abs(v), 0) / d.length,
  ];
}
function validReview(d: RelayReport, review: Review) {
  if (
    d.phase !== 'confirmation' ||
    !review ||
    review.scope !== 'post_decision' ||
    review.reference !== 'counts' ||
    !d.best.every((k) => k === 'counts') ||
    !pair(review.wins) ||
    !pair(review.leave_one_min) ||
    !pair(review.drop?.['5']) ||
    !pair(review.drop?.['10']) ||
    !validProfile(review.predictions, d.n)
  )
    return false;
  const base = review.predictions.map((a, i) => relayLoss(a, d.rows[i].profile[0]));
  const gain = base.map(([r, m], j) => [r - d.rows[j].rmse, m - d.rows[j].mae]);
  if (
    gain.filter((a) => a.every((v) => v > 1e-12)).length !== review.both ||
    gain.filter((a) => a.every((v) => v <= 1e-12)).length !== review.neither
  )
    return false;
  for (const j of [0, 1]) {
    if (gain.filter((a) => a[j] > 1e-12).length !== review.wins[j]) return false;
    const power = j === 0 ? 2 : 1;
    const delta = base.map((b, i) => [
      b[j] ** power,
      (j === 0 ? d.rows[i].rmse : d.rows[i].mae) ** power,
    ]);
    const all = delta.map((_, i) => i);
    const loss = (indices: number[], k: number) =>
      (indices.reduce((s, i) => s + delta[i][k], 0) / indices.length) ** (1 / power);
    const diff = (ids: number[]) => loss(ids, 0) - loss(ids, 1);
    const top = [...all].sort((a, b) => delta[a][0] - delta[a][1] - (delta[b][0] - delta[b][1]));
    if (
      !close(j === 0 ? d.methods.counts.rmse : d.methods.counts.mae, loss(all, 0)) ||
      !close(
        review.leave_one_min[j],
        Math.min(...all.map((i) => diff(all.filter((k) => k !== i)))),
      ) ||
      !close(review.drop['5'][j], diff(top.slice(0, -5))) ||
      !close(review.drop['10'][j], diff(top.slice(0, -10)))
    )
      return false;
  }
  return true;
}
export function relayResult(value: unknown): RelayReport | null {
  const d = value as RelayReport;
  if (
    !d ||
    d.command !== 'relay-map' ||
    (d.phase !== 'development' && d.phase !== 'confirmation') ||
    !d.checks ||
    !d.methods ||
    !d.families ||
    d.n !== 71 ||
    !array(d.rows, d.n) ||
    !array(d.best, 2) ||
    !pair(d.gain) ||
    !array(d.legs, 6) ||
    !legNames.every((k, i) => k === d.legs[i]) ||
    !pair(d.robust?.drop_ten) ||
    !pair(d.robust?.without_four) ||
    !pair(d.no_glutamate?.measured) ||
    !pair(d.no_glutamate?.own)
  )
    return null;
  const early = d.phase === 'development';
  const validMethods = ([...references, 'measured', 'raw'] as const).every((k) => {
    const r = d.methods[k];
    return (
      r &&
      typeof r.label === 'string' &&
      r.label.length > 0 &&
      finite(r.rmse) &&
      finite(r.mae) &&
      r.rmse >= 0 &&
      r.mae >= 0
    );
  });
  if (
    !validMethods ||
    d.draws !== (early ? 39 : 499) ||
    !shuffleNames.every((k) => validFamily(d.families[k], d.draws)) ||
    !d.rows.every((r) => checkRow(r, early ? 2 : 1)) ||
    new Set(d.rows.map((r) => r.name)).size !== d.n ||
    d.rows.filter((r) => r.both).length !== d.both ||
    d.rows.filter((r) => Math.min(...r.target_relays) >= 5).length !== d.supported
  )
    return null;
  const mean = (a: number[]) => a.reduce((s, v) => s + v, 0) / d.n;
  const measured = d.methods.measured,
    own = d.methods.own;
  if (
    !close(measured.rmse, Math.sqrt(mean(d.rows.map((r) => r.rmse ** 2)))) ||
    !close(measured.mae, mean(d.rows.map((r) => r.mae))) ||
    !close(own.rmse, Math.sqrt(mean(d.rows.map((r) => r.own_rmse ** 2)))) ||
    !close(own.mae, mean(d.rows.map((r) => r.own_mae))) ||
    !close(d.joint, Math.min(...d.gain))
  )
    return null;
  for (const [i, key] of (['rmse', 'mae'] as const).entries()) {
    const best = Math.min(...references.map((k) => d.methods[k][key]));
    if (
      !references.includes(d.best[i]) ||
      !close(d.methods[d.best[i]][key], best) ||
      !close(d.gain[i], best - measured[key])
    )
      return null;
  }
  let adjusted = 0;
  const ordered = shuffleNames.map((k) => d.families[k]).sort((a, b) => a.joint - b.joint);
  for (const [i, f] of ordered.entries()) {
    adjusted = Math.min(1, Math.max(adjusted, (ordered.length - i) * f.joint));
    if (!close(f.holm, adjusted)) return null;
  }
  const expect = {
    coverage: d.supported >= 60,
    references: d.joint > 1e-12,
    shuffles: ordered.every((f) => (early ? f.joint : f.holm) <= 0.05),
    margin: measured.rmse < 0.9 * own.rmse - 1e-12 && measured.mae < 0.9 * own.mae - 1e-12,
    breadth: d.both > d.n / 2,
    influence: Math.min(...d.robust.drop_ten, ...d.robust.without_four) > 1e-12,
    glutamate: d.no_glutamate.measured.every((a, i) => a < d.no_glutamate.own[i] - 1e-12),
  };
  if (
    Object.keys(d.checks).length !== gates.length ||
    !gates.every((k) => d.checks[k] === expect[k])
  )
    return null;
  if (d.review !== undefined && !validReview(d, d.review)) return null;
  const status = early ? 'exploratory' : gates.every((k) => d.checks[k]) ? 'passed' : 'failed';
  return d.status === status ? d : null;
}
