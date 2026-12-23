// Read a saved forecast defensively. Incomplete and older reports keep their original Markdown.
const families = ['weights', 'degree', 'sign', 'target'] as const;
type Family = (typeof families)[number];
export type Metric = 'rmse' | 'mae';
type Pair = Record<Metric, number>;
type Summary = {
  mean: number;
  n: number;
  p_lower: number;
  quantiles: {'0.025': number; '0.975': number};
};
export type Group = {
  units: number;
  windows: number;
  measured: Pair;
  own: Pair;
  zero: Pair;
  p_joint: number;
  p_worst: number;
  beats_own: boolean;
  families: Record<Family, Record<Metric, Summary>>;
};
export type Wiring = {
  groups: Record<string, Group>;
  draws_per_family: number;
  seed: number;
  own: string;
};
const map = (x: unknown): x is Record<string, unknown> =>
  !!x && typeof x === 'object' && !Array.isArray(x);
const numeric = (x: unknown): x is number => typeof x === 'number' && Number.isFinite(x) && x >= 0;
const positiveInt = (x: unknown): x is number => numeric(x) && Number.isSafeInteger(x) && x > 0;
const probability = (x: unknown): x is number => numeric(x) && x <= 1;
const validPair = (x: unknown) => map(x) && numeric(x.rmse) && numeric(x.mae);
function validSummary(x: unknown, n: number) {
  if (!map(x) || !positiveInt(x.n) || x.n > n || !numeric(x.mean) || !probability(x.p_lower))
    return false;
  const q = x.quantiles;
  return map(q) && numeric(q['0.025']) && numeric(q['0.975']) && q['0.975'] >= q['0.025'];
}
function validGroup(g: unknown, n: number) {
  if (
    !map(g) ||
    !positiveInt(g.units) ||
    !positiveInt(g.windows) ||
    !probability(g.p_joint) ||
    !probability(g.p_worst) ||
    g.p_worst < g.p_joint ||
    typeof g.beats_own !== 'boolean' ||
    !validPair(g.measured) ||
    !validPair(g.own) ||
    !validPair(g.zero)
  )
    return false;
  const stats = g.families;
  return (
    map(stats) &&
    families.every((k) => {
      const f = stats[k];
      return map(f) && validSummary(f.rmse, n) && validSummary(f.mae, n);
    })
  );
}
export function asWiring(command: string | null, w: unknown): Wiring | null {
  if (
    !command ||
    !['motor-study', 'single-transfer', 'cord-transfer'].includes(command) ||
    !map(w) ||
    !map(w.groups) ||
    w.version !== 1 ||
    w.exploratory !== true ||
    typeof w.own !== 'string' ||
    !numeric(w.seed) ||
    !Number.isSafeInteger(w.seed)
  )
    return null;
  const n = w.draws_per_family;
  const values = Object.values(w.groups);
  if (!positiveInt(n) || !values.length || !values.every((g) => validGroup(g, n))) return null;
  return w as Wiring;
}

const names = {
  weights: 'Permuted weights',
  degree: 'Preserved degrees',
  sign: 'Shuffled signs',
  target: 'Shuffled targets',
};
export function errorRanges(g: Group, metric: Metric) {
  const measured = g.measured[metric];
  const own = g.own[metric] - measured;
  const rows = [
    {name: 'Own pathway', delta: own, low: own, high: own, p: null, n: 1},
    ...families.map((key) => {
      const stats = g.families[key][metric];
      return {
        name: names[key],
        delta: stats.mean - measured,
        low: stats.quantiles['0.025'] - measured,
        high: stats.quantiles['0.975'] - measured,
        p: stats.p_lower,
        n: stats.n,
      };
    }),
  ];
  const span = Math.max(
    1e-9,
    ...rows.flatMap((r) => [Math.abs(r.low), Math.abs(r.high), Math.abs(r.delta)]),
  );
  // A symmetric domain keeps measured wiring centered for every metric and group.
  const position = (v: number) => 50 + (46 * v) / span;
  return {rows, span, position};
}
