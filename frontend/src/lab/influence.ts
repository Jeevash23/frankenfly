// A scan set against the wiring: each cell type's influence on the targets, a linear estimate from
// the wiring (GET /api/reports/{id}/influence), beside its simulated effect on them. Plain functions
// the tests can check. InfluenceFigure.tsx draws them.
import type {ScanInfluence, ScanPoint} from '../api.gen.ts';

// ---- Axes ---------------------------------------------------------------------------------------

export type Axis = {
  // A value's place, 0 at the low end and 1 at the high end.
  at: (value: number) => number;
  ticks: number[];
};

const nice = (raw: number): number => {
  const unit = 10 ** Math.floor(Math.log10(raw));
  return unit * ([1, 2, 5].find((m) => m * unit >= raw * 0.999) ?? 10);
};

// An axis that always holds zero, with round ticks. `log` compresses each side of zero by powers of
// ten, down to a thousandth of the largest value. Nearer to zero it is linear, so zero has a place.
export function axis(values: number[], log: boolean, wanted = 5): Axis {
  const finite = values.filter(Number.isFinite);
  const lo = Math.min(0, ...finite);
  const hi = Math.max(0, ...finite);
  const most = Math.max(-lo, hi) || 1;
  const floor = most / 1000;
  const f = (v: number) =>
    !log
      ? v
      : Math.abs(v) <= floor
        ? v / floor
        : Math.sign(v) * (1 + Math.log10(Math.abs(v) / floor));
  const pad = (f(hi) - f(lo) || 1) * 0.06;
  const low = f(lo) - pad;
  const high = f(hi) + pad;
  const at = (v: number) => (f(v) - low) / (high - low);
  const ticks: number[] = [0];
  if (log) {
    for (let p = Math.floor(Math.log10(most)); 10 ** p >= floor; p--)
      for (const s of [-1, 1]) {
        const v = s * 10 ** p;
        if (at(v) >= 0 && at(v) <= 1) ticks.push(v);
      }
  } else {
    const step = nice((hi - lo || 1) / wanted);
    for (let k = 1; k * step <= hi + pad; k++) ticks.push(k * step);
    for (let k = 1; -k * step >= lo - pad; k++) ticks.push(-k * step);
  }
  return {at, ticks: ticks.sort((a, b) => a - b)};
}

// ---- What the two say together ------------------------------------------------------------------

type Change = {mode: string; value: number | null; dynamics?: string};

// Which way an excitatory influence should move the targets under this change: −1 when it takes a
// type's output away, +1 when it adds to it. Null when that differs from type to type: a clamp below
// the highest rate lowers a type that was already more active than the clamp.
export const expected = (scan: Change): 1 | -1 | null => {
  if (scan.mode === 'silence') return -1;
  if (scan.mode === 'scale') return (scan.value ?? 1) < 1 ? -1 : 1;
  return scan.dynamics !== 'spiking' && (scan.value ?? 0) >= 1 ? 1 : null;
};

// A change this large, as a share of the targets' activity, counts as an effect in the tally.
export const EFFECT_SHARE = 0.01;

// Of the types with an effect, how many moved the targets the way their influence says. Driven types
// are left out, since changing one takes its input away too. Null where a count would mislead: the
// targets were silent, the expected way is not known, or the runs are spiking, whose chance
// differences from run to run are larger than an effect counted here.
export function tally(
  data: Pick<ScanInfluence, 'points' | 'baseline_target_activity'>,
  scan: Change,
): {moved: number; agree: number} | null {
  const least = Math.abs(data.baseline_target_activity) * EFFECT_SHARE;
  const way = expected(scan);
  if (!least || way === null || scan.dynamics === 'spiking') return null;
  const moved = data.points.filter((p) => !p.driven && Math.abs(p.change) >= least);
  return {moved: moved.length, agree: moved.filter((p) => p.influence * p.change * way > 0).length};
}

// The types in the order the arrow keys walk them: the largest effect first, and among types
// without one the largest influence.
export const walk = (points: ScanPoint[]): ScanPoint[] =>
  [...points].sort(
    (a, b) =>
      Math.abs(b.change) - Math.abs(a.change) || Math.abs(b.influence) - Math.abs(a.influence),
  );

// The types worth a name: the largest effects and the largest influences, `each` of either.
export function outliers(points: ScanPoint[], each = 5): ScanPoint[] {
  const by = (key: 'change' | 'influence') =>
    [...points]
      .sort((a, b) => Math.abs(b[key]) - Math.abs(a[key]))
      .slice(0, each)
      .filter((p) => p[key] !== 0);
  const a = by('change');
  const b = by('influence');
  // In turns, so that when room runs out both kinds have names.
  return [...new Set(Array.from({length: each}, (_, i) => [a[i], b[i]]).flat())].filter(
    (p): p is ScanPoint => !!p,
  );
}

export type Placed = {name: string; x: number; y: number; anchor: 'start' | 'middle' | 'end'};

// Names beside their dots, first come first placed, where each covers the fewest other dots: to the
// right or left, above, below or at a corner. A name that would leave the frame or cover another is
// left out. Its dot still says it when chosen.
export function placeNames(
  names: {name: string; x: number; y: number}[],
  dots: {x: number; y: number}[],
  width: number,
  height: number,
  advance = 7.2,
  line = 13,
): Placed[] {
  type Box = [number, number, number, number];
  const boxes: Box[] = [];
  const out: Placed[] = [];
  const near = 9;
  const places: [Placed['anchor'], number, number][] = [
    ['start', near, 0],
    ['end', -near, 0],
    ['middle', 0, -line],
    ['middle', 0, line],
    ['start', near, -line],
    ['end', -near, -line],
    ['start', near, line],
    ['end', -near, line],
  ];
  for (const d of names) {
    const w = d.name.length * advance;
    let best: {cover: number; box: Box; at: Placed} | null = null;
    for (const [anchor, dx, dy] of places) {
      const x = d.x + dx;
      const y = d.y + dy;
      const left = anchor === 'start' ? x : anchor === 'end' ? x - w : x - w / 2;
      const box: Box = [left, y - line / 2, left + w, y + line / 2];
      if (box[0] < 0 || box[2] > width || box[1] < 0 || box[3] > height) continue;
      if (boxes.some((b) => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1]))
        continue;
      const cover = dots.filter(
        (o) => o.x > box[0] - 3 && o.x < box[2] + 3 && o.y > box[1] && o.y < box[3],
      ).length;
      if (!best || cover < best.cover) best = {cover, box, at: {name: d.name, x, y, anchor}};
    }
    if (!best) continue;
    boxes.push(best.box);
    out.push(best.at);
  }
  return out;
}

// A tick's number, no longer than it must be: "+50", "−0.05", "0.001".
export const tickText = (v: number): string => {
  const a = Math.abs(v);
  const text =
    a !== 0 && (a < 1e-4 || a >= 1e5)
      ? a.toExponential().replace('e+', 'e')
      : String(Number(a.toPrecision(3)));
  return v < 0 ? `−${text}` : v > 0 ? `+${text}` : '0';
};

// The nearest dot to a place on the drawing, within `reach` pixels.
export function nearest(
  dots: {x: number; y: number}[],
  x: number,
  y: number,
  reach = 16,
): number | null {
  let best: number | null = null;
  let least = reach * reach;
  dots.forEach((d, i) => {
    const far = (d.x - x) ** 2 + (d.y - y) ** 2;
    if (far <= least) {
      least = far;
      best = i;
    }
  });
  return best;
}
