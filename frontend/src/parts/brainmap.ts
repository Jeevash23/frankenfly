// Pure helpers for the brain map (BrainMap.tsx): the views of measured positions, the ground drawn
// around them, node sizes, colours for painted values, finding a node under the pointer or in a
// direction, and the words the map says. The tests check them directly.
import type {MapNode, PartsMap} from '../api.gen.ts';
import {amountText, cellSign, groupLabel, shareText, type Sign} from './parts.ts';

export type Vec3 = [number, number, number];
// A view's screen axes in the file's coordinates: right across the screen, down it, and toward the
// reader (for drawing the nearer nodes on top).
export type Frame = {right: Vec3; down: Vec3; toward: Vec3};
export type ViewKey = 'above' | 'side' | 'front' | 'xy' | 'xz' | 'yz';
export type Edges4 = {left?: string; right?: string; top?: string; bottom?: string};
export type MapView = {key: ViewKey; label: string; caption: string; frame: Frame; edges: Edges4};

const dot = (a: Vec3, b: Vec3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const scale3 = (a: Vec3, k: number): Vec3 => [a[0] * k, a[1] * k, a[2] * k];
const add3 = (a: Vec3, b: Vec3): Vec3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const norm3 = (a: Vec3): Vec3 => {
  const n = Math.hypot(a[0], a[1], a[2]);
  return n > 1e-12 ? scale3(a, 1 / n) : [0, 0, 0];
};
const neg = (a: Vec3): Vec3 => [0 - a[0], 0 - a[1], 0 - a[2]];
const AXIS: Record<string, Vec3> = {x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1]};

// ---- Views of measured positions -------------------------------------------------------------------

// The direction each anatomical word points in the file's coordinates, from how the file names its
// axes ("front to back"). Null when it does not name all three.
export function anatomy(
  axes: Record<string, string> | null | undefined,
): Record<'front' | 'back' | 'left' | 'right' | 'top' | 'bottom', Vec3> | null {
  if (!axes) return null;
  const out: Partial<Record<string, Vec3>> = {};
  for (const name of ['x', 'y', 'z']) {
    const m = (axes[name] ?? '').match(/^(\w+) to (\w+)$/);
    if (!m) return null;
    out[m[2]] = AXIS[name];
    out[m[1]] = neg(AXIS[name]);
  }
  const words = ['front', 'back', 'left', 'right', 'top', 'bottom'] as const;
  if (!words.every((w) => out[w])) return null;
  return out as Record<(typeof words)[number], Vec3>;
}

// Which anatomical word lies at each edge of the screen in a frame.
function edgeWords(frame: Frame, dirs: NonNullable<ReturnType<typeof anatomy>>): Edges4 {
  const out: Edges4 = {};
  for (const [word, d] of Object.entries(dirs)) {
    const x = dot(d, frame.right);
    const y = dot(d, frame.down);
    const name = word.charAt(0).toUpperCase() + word.slice(1);
    if (x > 0.9) out.right = name;
    else if (x < -0.9) out.left = name;
    else if (y > 0.9) out.bottom = name;
    else if (y < -0.9) out.top = name;
  }
  return out;
}

// The three standard views when the file names its axes (from above, from the left and from the
// front, as an atlas draws them), or the three planes of its coordinates when it does not.
export function views(map: Pick<PartsMap, 'positions'>): MapView[] {
  const dirs = anatomy(map.positions?.axes);
  if (dirs) {
    const frames: [ViewKey, string, string, Frame][] = [
      [
        'above',
        'From above',
        'Seen from above, front at the top. The brain’s left is on the left.',
        {right: dirs.right, down: dirs.back, toward: dirs.top},
      ],
      [
        'side',
        'From the left',
        'Seen from the left, front on the left. The left side is nearer and drawn on top.',
        {right: dirs.back, down: dirs.bottom, toward: dirs.left},
      ],
      [
        'front',
        'From the front',
        'Seen from the front, as if facing the brain. Its left is on the right.',
        {right: dirs.left, down: dirs.bottom, toward: dirs.front},
      ],
    ];
    return frames.map(([key, label, caption, frame]) => ({
      key,
      label,
      caption,
      frame,
      edges: edgeWords(frame, dirs),
    }));
  }
  const planes: [ViewKey, string, Frame][] = [
    ['xy', 'x and y', {right: AXIS.x, down: neg(AXIS.y), toward: AXIS.z}],
    ['xz', 'x and z', {right: AXIS.x, down: neg(AXIS.z), toward: neg(AXIS.y)}],
    ['yz', 'y and z', {right: AXIS.y, down: neg(AXIS.z), toward: AXIS.x}],
  ];
  return planes.map(([key, label, frame]) => {
    const [across, , up] = label.split(' ');
    return {
      key,
      label,
      caption: `The file’s own ${across} and ${up} coordinates, ${across} across and ${up} up.`,
      frame,
      edges: {right: `${across} →`, top: `${up} ↑`},
    };
  });
}

// A frame part of the way from one view to another (t from 0 to 1): the turn between them, taken
// the short way round, so that the drawing rotates as a solid would.
export function between(a: Frame, b: Frame, t: number): Frame {
  const A = [a.right, a.down, a.toward];
  const B = [b.right, b.down, b.toward];
  // Q = B Aᵀ turns A's axes into B's.
  const Q = [0, 1, 2].map((i) => [0, 1, 2].map((j) => dot(B[i], A[j])));
  const det =
    Q[0][0] * (Q[1][1] * Q[2][2] - Q[1][2] * Q[2][1]) -
    Q[0][1] * (Q[1][0] * Q[2][2] - Q[1][2] * Q[2][0]) +
    Q[0][2] * (Q[1][0] * Q[2][1] - Q[1][1] * Q[2][0]);
  if (det < 0) return t < 0.5 ? a : b; // a mirror is not a turn: no motion between them
  const [w, x, y, z] = quaternion(Q);
  const angle = 2 * Math.acos(Math.min(1, Math.max(-1, w)));
  const s = Math.sin(angle / 2);
  const axis = s > 1e-9 ? [x / s, y / s, z / s] : [1, 0, 0];
  const h = (angle * t) / 2;
  const R = matrix([
    Math.cos(h),
    axis[0] * Math.sin(h),
    axis[1] * Math.sin(h),
    axis[2] * Math.sin(h),
  ]);
  const row = (i: number): Vec3 =>
    norm3(add3(add3(scale3(A[0], R[i][0]), scale3(A[1], R[i][1])), scale3(A[2], R[i][2])));
  return {right: row(0), down: row(1), toward: row(2)};
}

// The unit quaternion (w, x, y, z) of a rotation matrix, with w ≥ 0 (the shorter way round).
function quaternion(m: number[][]): [number, number, number, number] {
  const trace = m[0][0] + m[1][1] + m[2][2];
  let q: [number, number, number, number];
  if (trace > 0) {
    const s = Math.sqrt(trace + 1) * 2;
    q = [s / 4, (m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s];
  } else if (m[0][0] > m[1][1] && m[0][0] > m[2][2]) {
    const s = Math.sqrt(1 + m[0][0] - m[1][1] - m[2][2]) * 2;
    q = [(m[2][1] - m[1][2]) / s, s / 4, (m[0][1] + m[1][0]) / s, (m[0][2] + m[2][0]) / s];
  } else if (m[1][1] > m[2][2]) {
    const s = Math.sqrt(1 + m[1][1] - m[0][0] - m[2][2]) * 2;
    q = [(m[0][2] - m[2][0]) / s, (m[0][1] + m[1][0]) / s, s / 4, (m[1][2] + m[2][1]) / s];
  } else {
    const s = Math.sqrt(1 + m[2][2] - m[0][0] - m[1][1]) * 2;
    q = [(m[1][0] - m[0][1]) / s, (m[0][2] + m[2][0]) / s, (m[1][2] + m[2][1]) / s, s / 4];
  }
  const n = Math.hypot(...q) || 1;
  const sign = q[0] < 0 ? -1 : 1;
  return q.map((v) => (v / n) * sign) as [number, number, number, number];
}

function matrix([w, x, y, z]: number[]): number[][] {
  return [
    [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
    [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
    [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
  ];
}

// A point seen in a frame: across, down and toward the reader, from the centre.
export function project(p: Vec3, centre: Vec3, frame: Frame): Vec3 {
  const d: Vec3 = [p[0] - centre[0], p[1] - centre[1], p[2] - centre[2]];
  return [dot(d, frame.right), dot(d, frame.down), dot(d, frame.toward)];
}

// Pixels per millimetre that fit every view in a box, so that the scale stays the same when the
// view turns. Null when every node is at one point.
export function fitScale(
  points: Vec3[],
  centre: Vec3,
  frames: Frame[],
  width: number,
  height: number,
): number | null {
  let best = Infinity;
  for (const frame of frames) {
    let wide = 0;
    let tall = 0;
    for (const p of points) {
      const [x, y] = project(p, centre, frame);
      wide = Math.max(wide, Math.abs(x));
      tall = Math.max(tall, Math.abs(y));
    }
    if (wide > 1e-9) best = Math.min(best, width / 2 / wide);
    if (tall > 1e-9) best = Math.min(best, height / 2 / tall);
  }
  return Number.isFinite(best) ? best : null;
}

// A scale bar of a round length (1, 2 or 5 times a power of ten) near a wanted width in pixels.
export function scaleBar(pxPerUnit: number, wanted = 90): {length: number; px: number} {
  if (!(pxPerUnit > 0)) return {length: 0, px: 0};
  const raw = wanted / pxPerUnit;
  const power = 10 ** Math.floor(Math.log10(raw));
  const length = [1, 2, 5, 10]
    .map((m) => m * power)
    .reduce((a, b) => (Math.abs(b - raw) < Math.abs(a - raw) ? b : a));
  return {length, px: length * pxPerUnit};
}

// The convex hull of points (Andrew's monotone chain), counter-clockwise, for the soft ground drawn
// around a side's nodes. It is drawn around the nodes, not from any outline of a brain.
export function hull(points: [number, number][]): [number, number][] {
  const p = [...points].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  if (p.length < 3) return p;
  const cross = (o: number[], a: number[], b: number[]) =>
    (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const lower: [number, number][] = [];
  for (const q of p) {
    while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], q) <= 0)
      lower.pop();
    lower.push(q);
  }
  const upper: [number, number][] = [];
  for (let i = p.length - 1; i >= 0; i--) {
    const q = p[i];
    while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], q) <= 0)
      upper.pop();
    upper.push(q);
  }
  return lower.slice(0, -1).concat(upper.slice(0, -1));
}

// ---- A drawing of the wiring on the screen -------------------------------------------------------------

export const DRAWN = {gutter: 132, narrowGutter: 8, top: 40, bottom: 14, narrowWidth: 640};

// The least distance between the middles of two rows that leaves room for both their names.
const ROW_PITCH = {wide: 11, narrow: 14};

// The height of a drawing of the wiring at a width: as tall as its rows need for square places and
// for a name each, within reason, so that the drawing fills its frame instead of floating in it.
export function drawnHeight(map: Pick<PartsMap, 'drawing'>, width: number): number {
  const narrow = width < DRAWN.narrowWidth;
  const inner = width - (narrow ? DRAWN.narrowGutter : DRAWN.gutter) - 16;
  const d = map.drawing;
  if (!d) return 400;
  const slot = inner / Math.max(1, d.columns);
  const middles = d.rows.map((r) => (r.y0 + r.y1) / 2);
  const closest = Math.min(1, ...middles.slice(1).map((y, i) => y - middles[i]));
  const pitch = narrow ? ROW_PITCH.narrow : ROW_PITCH.wide;
  const want =
    Math.max(slot * Math.max(1, d.lines), pitch / Math.max(0.01, closest)) +
    DRAWN.top +
    DRAWN.bottom;
  return Math.round(Math.min(760, Math.max(narrow ? 320 : 300, want)));
}

// Where each node of a drawing of the wiring sits on the screen at zoom 1, and its radius. The
// smallest node keeps a good part of the largest's radius, so that a large brain reads as a plate
// of marks and not a scatter of specks.
export function drawnLayout(
  map: Pick<PartsMap, 'drawing' | 'nodes'>,
  width: number,
  height: number,
): {spots: Spot[]; gutter: number; top: number; mid: number; span: number; slot: number} {
  const narrow = width < DRAWN.narrowWidth;
  const gutter = narrow ? DRAWN.narrowGutter : DRAWN.gutter;
  const inner = width - gutter - 16;
  const d = map.drawing;
  const slot = Math.min(
    inner / Math.max(1, d?.columns ?? 1),
    (height - DRAWN.top - DRAWN.bottom) / Math.max(1, d?.lines ?? 1),
  );
  const high = Math.min(16, Math.max(2.2, slot * 0.47));
  const r = radii(map, Math.max(1.6, high * 0.42), high);
  const mid = gutter + 8 + inner / 2;
  const span = inner / 2 - slot / 2;
  const spots = map.nodes.map((n, k) => ({
    x: mid + n.x * span,
    y: DRAWN.top + n.y * (height - DRAWN.top - DRAWN.bottom),
    r: r[k],
  }));
  return {spots, gutter, top: DRAWN.top, mid, span, slot};
}

// ---- Sizes and lines ---------------------------------------------------------------------------------

// What a node's size follows: its neurons, or (when every node has as many) its amount in and out.
export function sizeBy(map: Pick<PartsMap, 'nodes'>): 'neurons' | 'amount' {
  const n = map.nodes.map((v) => v.neurons);
  return n.length && Math.min(...n) === Math.max(...n) ? 'amount' : 'neurons';
}

// Radii in pixels, by area: from `low` for the smallest to `high` for the largest.
export function radii(map: Pick<PartsMap, 'nodes'>, low: number, high: number): number[] {
  const by = sizeBy(map);
  const value = (v: MapNode) => (by === 'neurons' ? v.neurons : v.amount_in + v.amount_out);
  const largest = Math.max(1e-12, ...map.nodes.map(value));
  return map.nodes.map((v) => low + (high - low) * Math.sqrt(Math.max(0, value(v)) / largest));
}

// A quiet line's width and darkness, from its amount's share of the largest on a log scale, and
// fainter the more lines there are, so that a dense map stays a ground and not a haze.
export function quietLine(amount: number, smallest: number, largest: number, count = 200) {
  const thin = Math.min(1, Math.sqrt(200 / Math.max(1, count)));
  if (!(amount > 0) || !(largest > 0)) return {width: 0.4, alpha: 0.03 * thin};
  const lo = Math.log(Math.max(smallest, largest * 1e-6));
  const hi = Math.log(largest);
  const t = hi - lo < 1e-12 ? 1 : Math.min(1, Math.max(0, (Math.log(amount) - lo) / (hi - lo)));
  return {width: 0.4 + 1.2 * t, alpha: (0.04 + 0.16 * t * t) * (0.35 + 0.65 * thin)};
}

// A row's name as the margin shows it: a count's number alone, so that a thin row has room for it,
// under a heading that says what the rows count. Where there is no margin for a heading (a phone),
// `full` keeps the words with the number.
export function rowName(label: string, rank: string, full = false): string {
  if (rank !== 'hops' || label === 'the input') return label;
  const short = label.replace(/ from the input$/, '');
  const mean = short.startsWith('a mean of ');
  const text = mean ? short.slice(10) : short;
  if (full) return mean ? `${text}, mean` : text;
  return text.replace(/ connections?\b/, '');
}
// The heading over the row names, a line at a time. The rows count means when a node holds several
// neurons, which their labels say.
export function rowsHeading(drawing: {rank: string; rows: {label: string}[]}): string[] {
  if (drawing.rank !== 'hops') return [drawing.rank === 'trophic' ? 'Trophic level' : 'Group'];
  const mean = drawing.rows.some((r) => r.label.startsWith('a mean of '));
  return [mean ? 'Mean connections' : 'Connections', 'from the input'];
}

// A curved line between two points, bent a little to one side, as a control point.
export function bend(a: {x: number; y: number}, b: {x: number; y: number}, amount = 0.12) {
  const mx = (a.x + b.x) / 2;
  const my = (a.y + b.y) / 2;
  return {x: mx - (b.y - a.y) * amount, y: my + (b.x - a.x) * amount};
}

// ---- The connections of one node --------------------------------------------------------------------

export type MapEdge = {
  from: number;
  to: number;
  amount: number;
  excitatory: number;
  inhibitory: number;
  unsigned: number;
  sign: Sign;
};

export function mapEdges(map: Pick<PartsMap, 'edges'>): MapEdge[] {
  return map.edges.map(([from, to, amount, e, h, u]) => ({
    from,
    to,
    amount,
    excitatory: e,
    inhibitory: h,
    unsigned: u,
    sign: cellSign(e, h, u),
  }));
}

// A node's drawn connections, strongest first: what it receives and what it sends (for an
// undirected brain, every connection it has, as "links").
export function nodeEdges(
  edges: MapEdge[],
  node: number,
  undirected: boolean,
  limit = 12,
): {inputs: MapEdge[]; outputs: MapEdge[]; links: MapEdge[]} {
  const by = (a: MapEdge, b: MapEdge) => b.amount - a.amount || a.from - b.from || a.to - b.to;
  if (undirected)
    return {
      inputs: [],
      outputs: [],
      links: edges
        .filter((e) => e.from === node || e.to === node)
        .sort(by)
        .slice(0, limit),
    };
  return {
    inputs: edges
      .filter((e) => e.to === node)
      .sort(by)
      .slice(0, limit),
    outputs: edges
      .filter((e) => e.from === node)
      .sort(by)
      .slice(0, limit),
    links: [],
  };
}

// Every node that holds a part: one or two at the neuron and cell-type levels, its class's at the
// class level.
export function nodesOfPart(map: Pick<PartsMap, 'nodes'>): Map<string, number[]> {
  const out = new Map<string, number[]>();
  map.nodes.forEach((n, k) => {
    for (const p of n.parts ?? (n.part ? [n.part] : [])) {
      const list = out.get(p);
      if (list) list.push(k);
      else out.set(p, [k]);
    }
  });
  return out;
}

// ---- Finding nodes ------------------------------------------------------------------------------------

export type Spot = {x: number; y: number; r: number};

// The node under a point: the nearest whose disc (with a margin for small ones) holds it.
export function nodeAt(spots: Spot[], x: number, y: number, margin = 5): number | null {
  let best: number | null = null;
  let bestD = Infinity;
  spots.forEach((s, k) => {
    const d = Math.hypot(s.x - x, s.y - y);
    if (d <= Math.max(s.r + 2, margin + s.r * 0.5) && d < bestD) {
      best = k;
      bestD = d;
    }
  });
  return best;
}

// The next node in an arrow's direction: the nearest within a cone of 60 degrees each way, nearer
// the straight line counting more. The first node (top left) when there is none yet.
export function nodeToward(spots: Spot[], current: number | null, key: string): number | null {
  if (!spots.length) return null;
  if (current === null || !spots[current]) {
    let first = 0;
    spots.forEach((s, k) => {
      const f = spots[first];
      if (s.y < f.y - 1 || (Math.abs(s.y - f.y) <= 1 && s.x < f.x)) first = k;
    });
    return first;
  }
  const dir: Record<string, [number, number]> = {
    ArrowUp: [0, -1],
    ArrowDown: [0, 1],
    ArrowLeft: [-1, 0],
    ArrowRight: [1, 0],
  };
  const d = dir[key];
  if (!d) return null;
  const here = spots[current];
  let best: number | null = null;
  let bestScore = Infinity;
  spots.forEach((s, k) => {
    if (k === current) return;
    const dx = s.x - here.x;
    const dy = s.y - here.y;
    const dist = Math.hypot(dx, dy);
    if (dist < 0.5) return;
    const cos = (dx * d[0] + dy * d[1]) / dist;
    if (cos < 0.5) return;
    const score = dist * (1 + 2.5 * (1 - cos));
    if (score < bestScore) {
      bestScore = score;
      best = k;
    }
  });
  return best;
}

// ---- Painted values -------------------------------------------------------------------------------------

// What painted numbers mean: their range and a label in their own unit ("synapses in"). With a
// centre inside the range, values below it are painted in grey and above it in ochre, each stronger
// further out. With log, the tone follows the logarithm of the value, and 0 is the foot of the scale.
export type MapScale = {
  low: number;
  high: number;
  label: string;
  centre?: number | null;
  log?: boolean;
  // The smallest value above 0, where a log scale starts to rise (by default the low end, or 1).
  floor?: number;
  // The values are whole numbers (synapse counts), said without decimals.
  whole?: boolean;
  // Below the centre: grey (the default), or the blue that means "less active" (a live run's
  // difference from the run without the changes).
  below?: 'grey' | 'blue';
};

// A source of numbers to paint on the map, by node key or part name. BrainMap subscribes to it and
// repaints its canvas when it changes, without React.
export type MapValues = {
  readonly scale: MapScale;
  get: (key: string) => number | undefined;
  version: () => number;
  subscribe: (listener: () => void) => () => void;
};
export type LiveMapValues = MapValues & {
  set: (values: Record<string, number> | ReadonlyMap<string, number>, scale?: MapScale) => void;
};

// Values that can be replaced many times a second: set() swaps them and tells the map to repaint.
export function liveMapValues(
  scale: MapScale,
  initial: Record<string, number> | ReadonlyMap<string, number> = {},
): LiveMapValues {
  let table: ReadonlyMap<string, number> = toMap(initial);
  let current = scale;
  let count = 0;
  const listeners = new Set<() => void>();
  return {
    get scale() {
      return current;
    },
    get: (key) => table.get(key),
    version: () => count,
    subscribe: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    set: (values, next) => {
      table = toMap(values);
      if (next) current = next;
      count++;
      for (const listener of listeners) listener();
    },
  };
}

// Values that do not change.
export function mapValues(
  values: Record<string, number> | ReadonlyMap<string, number>,
  scale: MapScale,
): MapValues {
  const live = liveMapValues(scale, values);
  return {scale, get: live.get, version: live.version, subscribe: live.subscribe};
}

function toMap(values: Record<string, number> | ReadonlyMap<string, number>) {
  return values instanceof Map ? values : new Map(Object.entries(values));
}

// A node's value: by its key, else by its part, else (a class) the mean of its parts that have one.
export function nodeValue(node: MapNode, source: Pick<MapValues, 'get'>): number | undefined {
  const own = source.get(node.key);
  if (own !== undefined && Number.isFinite(own)) return own;
  if (node.part) {
    const v = source.get(node.part);
    return v !== undefined && Number.isFinite(v) ? v : undefined;
  }
  if (!node.parts) return undefined;
  let sum = 0;
  let n = 0;
  for (const p of node.parts) {
    const v = source.get(p);
    if (v !== undefined && Number.isFinite(v)) {
      sum += v;
      n++;
    }
  }
  return n ? sum / n : undefined;
}

// Where a value lies on its scale: 0 to 1, or −1 to 1 around a centre inside the range.
export function valueTone(value: number, scale: MapScale): number {
  const {low, high} = scale;
  const centre = scale.centre;
  if (centre !== undefined && centre !== null && low < centre && centre < high) {
    return value >= centre
      ? Math.min(1, (value - centre) / (high - centre))
      : -Math.min(1, (centre - value) / (centre - low));
  }
  if (!(high > low)) return 0.5; // every value the same: the middle of the scale, not its darkest end
  if (scale.log) {
    // log(1 + v / floor): 0 at 0, rising from the smallest value above 0, so that 0 is a value too.
    const floor = scale.floor && scale.floor > 0 ? scale.floor : low > 0 ? low : 1;
    const at = (v: number) => Math.log1p(Math.max(0, v - Math.max(0, low)) / floor);
    return Math.min(1, Math.max(0, at(value) / at(high)));
  }
  return Math.min(1, Math.max(0, (value - low) / (high - low)));
}

const rgb = (hex: string): [number, number, number] => {
  const m = hex.trim().match(/^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})/i);
  return m ? [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)] : [128, 128, 128];
};
const mixRgb = (a: string, b: string, t: number) => {
  const x = rgb(a);
  const y = rgb(b);
  return x.map((v, i) => Math.round(v + (y[i] - v) * t)) as [number, number, number];
};
const css = (c: [number, number, number]) => `rgb(${c[0]},${c[1]},${c[2]})`;

// The colour of a tone: ochre, from a pale wash to a deep brown on paper (and the other way round on
// the dark theme), so that it cannot be read as a sign (ink and blue) or as the chosen part (red).
// Lightness changes the same way all along, so colour-blind readers see the order. Negative tones
// run in grey, or in blue for "less active" when asked.
const OCHRE = {
  light: ['#ecdcb4', '#c18a2c', '#4a2f07'],
  dark: ['#4d3c1c', '#c99436', '#f6e6bd'],
};
export function toneColor(
  tone: number,
  colors: {surface: string; muted: string; canvas?: string; cobalt?: string},
  below: 'grey' | 'blue' = 'grey',
): string {
  if (tone < 0) {
    const t = Math.min(1, -tone);
    return css(
      mixRgb(colors.surface, below === 'blue' && colors.cobalt ? colors.cobalt : colors.muted, t),
    );
  }
  const dark = colors.canvas ? rgb(colors.canvas).reduce((a, b) => a + b, 0) < 240 : false;
  const [ochreLo, mid, hi] = OCHRE[dark ? 'dark' : 'light'];
  // With blue below the centre, the centre itself is the plain ground, so no change reads as none.
  const lo = below === 'blue' ? colors.surface : ochreLo;
  const t = Math.min(1, Math.max(0, tone));
  return css(t <= 0.5 ? mixRgb(lo, mid, t / 0.5) : mixRgb(mid, hi, (t - 0.5) / 0.5));
}

// ---- Words ----------------------------------------------------------------------------------------------

const fmt = (n: number) => n.toLocaleString('en-GB');
const plural = (n: number, one: string, many = `${one}s`) => `${fmt(n)} ${n === 1 ? one : many}`;

export function levelNoun(
  map: Pick<PartsMap, 'level' | 'words' | 'relative'> & {nodes?: PartsMap['nodes']},
  many = true,
): string {
  // A region-level brain's node is a region in one hemisphere, so it is spoken of as a region; so is
  // a class that holds one region (the human cortex's classes are its regions).
  const regions = map.relative && map.words.part === 'region';
  if (map.level === 'neuron' && regions) return many ? 'regions' : 'region';
  if (map.level === 'class' && map.nodes?.length && map.nodes.every((n) => n.parts?.length === 1))
    return many ? `${map.words.part}s` : map.words.part;
  if (map.level === 'neuron') return many ? `${map.words.member}s` : map.words.member;
  if (map.level === 'cell_type') return many ? `${map.words.part}s` : map.words.part;
  return many ? 'classes' : 'class';
}

// The map in a sentence or two, for screen readers and the caption.
export function mapSummary(map: PartsMap): string {
  const nodes = plural(map.nodes.length, 'node');
  const per =
    map.level === 'neuron'
      ? `one per ${map.words.member}`
      : map.level === 'cell_type'
        ? `one per ${map.words.part} and side`
        : 'one per class and side';
  const how =
    map.layout === 'measured positions'
      ? `at the positions the file records, in ${unitWords(map)}`
      : `in a drawing of the wiring, not anatomy, in ${plural(map.drawing?.rows.length ?? 0, 'row')}`;
  return `A map of ${nodes}, ${per}, ${how}. ${plural(map.edges_shown, 'connection')} of ${fmt(map.edges_total)} between them ${map.edges_shown === 1 ? 'is' : 'are'} drawn.`;
}

// Which connections are drawn, and what the cap left out, built from what the server says it did
// (per_node, per_node_kept), so that it is true of the drawing.
export function leftOutText(
  map: Pick<
    PartsMap,
    | 'words'
    | 'direction'
    | 'left_out'
    | 'amount_total'
    | 'amount_shown'
    | 'edges_shown'
    | 'edges_total'
    | 'per_node'
    | 'per_node_kept'
    | 'relative'
  >,
): string {
  const amount = map.words.amount;
  const undirected = map.direction === 'undirected';
  const each = undirected ? ' Each pair of regions is drawn once, with its weight.' : '';
  if (!map.left_out.edges) return `Every connection between nodes is drawn.${each}`;
  const share = map.amount_total > 0 ? map.amount_shown / map.amount_total : 1;
  const ends = undirected ? 'links' : 'connections in and out';
  const which =
    map.per_node === 0
      ? `The ${fmt(map.edges_shown)} strongest of ${fmt(map.edges_total)} connections are drawn. Not even each node’s strongest fits under this cap, so some nodes show none.`
      : `Each node’s ${map.per_node === 1 ? 'strongest' : `${map.per_node} strongest`} ${ends} are drawn (${plural(map.per_node_kept, 'connection')}), then the strongest of the rest, ${fmt(map.edges_shown)} of ${fmt(map.edges_total)} in all.`;
  return (
    `${which} They hold ${shareText(share)} of the ${amount} between nodes, and ` +
    `${plural(map.left_out.edges, 'weaker one', 'weaker ones')} with ${amountText(map.left_out.amount, map.relative)} ${amount} ${map.left_out.edges === 1 ? 'is' : 'are'} left out.${each}`
  );
}

// "50 mm", or "50 mm, assumed" when the file says its unit is assumed.
export function unitWords(map: Pick<PartsMap, 'positions'>): string {
  const unit = map.positions?.unit ?? 'mm';
  return map.positions?.unit_assumed ? `${unit}, assumed by the file` : unit;
}

// A node's name and numbers, as hover, focus and screen readers give them.
export function describeNode(map: PartsMap, k: number): {title: string; lines: string[]} {
  const n = map.nodes[k];
  const amount = map.words.amount;
  const relative = map.relative;
  const group = groupLabel(n.group, map.words.group);
  const kind =
    map.level === 'class'
      ? `${plural(n.parts?.length ?? 0, map.words.part)} · ${group}`
      : n.cell_class && n.cell_class !== n.part
        ? `${group} · ${n.cell_class.replace(/_/g, ' ')}`
        : group;
  const members = plural(n.neurons, map.words.member);
  const sign = n.sign === 'unsigned' ? (map.signed ? 'no sign by the rule' : '') : n.sign;
  const transmitter = n.transmitter && n.transmitter !== 'unknown' ? n.transmitter : '';
  const lines = [
    kind,
    [members, transmitter, sign].filter(Boolean).join(', '),
    `${amountText(n.amount_in, relative)} ${amount} in, ${amountText(n.amount_out, relative)} out` +
      (n.self_amount > 0 ? `, ${amountText(n.self_amount, relative)} within` : ''),
  ];
  const row = n.row !== null && map.drawing ? map.drawing.rows[n.row]?.label : null;
  if (row) lines.push(row.charAt(0).toUpperCase() + row.slice(1));
  if (n.unreached > 0 && n.unreached < n.neurons)
    lines.push(
      `${plural(n.unreached, map.words.member)} of ${fmt(n.neurons)} not reached from the input`,
    );
  if (map.layout === 'measured positions')
    lines.push(`At ${[n.x, n.y, n.z ?? 0].map((v) => v.toFixed(1)).join(', ')} ${unitWords(map)}`);
  return {title: n.name, lines: lines.filter(Boolean)};
}

// Short names for labels in the drawing: the cell class when every part has its own short one (the
// human cortex's region abbreviations), else the part's name, else the class's.
export function shortLabels(map: Pick<PartsMap, 'nodes' | 'level'>): string[] {
  const byPart = new Map<string, string>();
  const used = new Map<string, string>();
  let aliases = map.level !== 'class' && map.nodes.length > 0;
  for (const n of map.nodes) {
    if (!aliases) break;
    const c = n.cell_class;
    const p = n.part ?? '';
    if (
      !c ||
      c.length > 6 ||
      (byPart.has(p) && byPart.get(p) !== c) ||
      (used.has(c) && used.get(c) !== p)
    )
      aliases = false;
    byPart.set(p, c);
    used.set(c, p);
  }
  // A class is named as the server names it (with its super class where a class name repeats).
  return map.nodes.map((n) =>
    aliases
      ? n.cell_class
      : (n.part ?? n.name.replace(/, (left|right|neither side)$/, '')).replace(/_/g, ' '),
  );
}

// The levels worth showing, finest first: those with at least 4 nodes that differ from a finer
// available one (the human cortex's three levels hold the same 68 nodes, so one is shown). A level
// too large for the brain is kept, so the switch can show it unavailable and say why.
export function offeredLevels(map: Pick<PartsMap, 'levels'>): PartsMap['levels'] {
  const out: PartsMap['levels'] = [];
  for (const level of map.levels) {
    if (level.nodes < 4) continue;
    if (level.available && out.some((o) => o.available && o.nodes === level.nodes)) continue;
    out.push(level);
  }
  return out.some((l) => l.available) ? out : [];
}
