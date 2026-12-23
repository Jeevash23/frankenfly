/** Counts later than a target at the archived horizons, with no interpolation between counts. */
export const endings = ['last_plane', 'end', 'guarded'] as const;
type End = (typeof endings)[number];
type Span = {min: number; median: number; max: number};
export type ClockRow = {horizon_ms: number} & Record<End, number>;
export type ClockResult = {
  command: 'imaging-clock';
  phase: 'development';
  status: 'timing_check';
  fly: 'f1';
  horizon_ms: number;
  guard_ms: number;
  samples: number;
  planes: number;
  plane_ms: number;
  stacks: number;
  reconstructed: number;
  checked: number;
  max_difference: number;
  channels: number;
  camera: {
    frames: number;
    gaps: number;
    resets: number;
    consecutive: number;
    centered_tested: number;
    centered_matches: number;
  };
  delays_ms: Record<End, Span>;
  rows: ClockRow[];
};

const obj = (x: unknown): x is Record<string, unknown> =>
  !!x && typeof x === 'object' && !Array.isArray(x);
const valid = (x: unknown): x is number => typeof x === 'number' && Number.isFinite(x) && x >= 0;
const count = (x: unknown, min = 0): x is number => valid(x) && Number.isSafeInteger(x) && x >= min;
const close = (a: number, b: number) => Math.abs(a - b) < 1e-5;

export function imagingClock(summary: unknown): ClockResult | null {
  if (
    !obj(summary) ||
    summary.command !== 'imaging-clock' ||
    summary.phase !== 'development' ||
    summary.status !== 'timing_check' ||
    summary.fly !== 'f1' ||
    !count(summary.samples, 1) ||
    !count(summary.horizon_ms, 1) ||
    summary.horizon_ms > 5000 ||
    !count(summary.guard_ms) ||
    summary.guard_ms > 1000 ||
    !count(summary.planes, 1) ||
    !valid(summary.plane_ms) ||
    summary.plane_ms === 0 ||
    !count(summary.stacks, 2) ||
    !count(summary.checked, 1) ||
    !count(summary.reconstructed, 1) ||
    summary.stacks < summary.reconstructed ||
    summary.reconstructed < summary.checked ||
    !count(summary.channels, 1) ||
    !valid(summary.max_difference) ||
    summary.max_difference > 1e-7 ||
    !obj(summary.camera) ||
    !obj(summary.delays_ms) ||
    !Array.isArray(summary.rows) ||
    !summary.rows.length ||
    summary.rows.length > 100
  )
    return null;
  const c = summary.camera;
  if (
    !count(c.frames, 2) ||
    !count(c.consecutive, 1) ||
    !count(c.gaps) ||
    !count(c.resets) ||
    c.resets > c.gaps ||
    c.consecutive + c.gaps + 1 !== c.frames ||
    !count(c.centered_tested) ||
    !count(c.centered_matches) ||
    c.centered_matches > c.centered_tested ||
    c.centered_tested > summary.samples + 1
  )
    return null;
  for (const k of endings) {
    const q = summary.delays_ms[k];
    if (
      !obj(q) ||
      !valid(q.min) ||
      !valid(q.median) ||
      !valid(q.max) ||
      q.min > q.median ||
      q.median > q.max
    )
      return null;
  }
  const d = summary as unknown as ClockResult;
  for (const p of ['min', 'median', 'max'] as const) {
    if (
      !close(d.delays_ms.last_plane[p] + d.plane_ms, d.delays_ms.end[p]) ||
      !close(d.delays_ms.end[p] + d.guard_ms, d.delays_ms.guarded[p])
    )
      return null;
  }
  for (const [i, row] of d.rows.entries()) {
    if (
      !obj(row) ||
      !count(row.horizon_ms) ||
      row.horizon_ms > 5000 ||
      (i > 0 && row.horizon_ms <= d.rows[i - 1].horizon_ms)
    )
      return null;
    for (const k of endings) {
      if (!count(row[k]) || row[k] > d.samples || (i > 0 && row[k] > d.rows[i - 1][k])) return null;
      const span = d.delays_ms[k];
      if (
        (row.horizon_ms + 1e-5 < span.min && row[k] !== d.samples) ||
        (row.horizon_ms + 1e-5 >= span.max && row[k] !== 0)
      )
        return null;
    }
    if (
      row.last_plane > row.end ||
      row.end > row.guarded ||
      (d.guard_ms === 0 && row.end !== row.guarded)
    )
      return null;
  }
  return d.rows.some((r) => r.horizon_ms === d.horizon_ms) ? d : null;
}
