import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
} from 'react';
import {Minus, Plus, RotateCcw, X} from 'lucide-react';
import type {MapNode, PartsMap} from '../api.gen';
import {useWidth} from '../lab/parts';
import {useThemeColors, withAlpha, type ThemeColors} from '../useThemeColors';
import {
  between,
  bend,
  describeNode,
  drawnHeight,
  drawnLayout,
  fitScale,
  hull,
  leftOutText,
  levelNoun,
  mapEdges,
  mapSummary,
  nodeAt,
  nodeEdges,
  nodesOfPart,
  nodeToward,
  nodeValue,
  project,
  quietLine,
  radii,
  rowName,
  rowsHeading,
  scaleBar,
  shortLabels,
  sizeBy,
  toneColor,
  unitWords,
  valueTone,
  views,
  type Frame,
  type MapEdge,
  type MapValues,
  type Spot,
  type Vec3,
} from './brainmap';
import {SIGN_WORDS, amountText, groupLabel} from './parts';
import './brainmap.css';

// A map of a whole brain as a plate: its parts at their measured positions, or a drawing of its
// wiring that says it is one, with the connections drawn quietly until a part is chosen or pointed
// at. Drawn on a canvas so that painting new values (activity over time, a live run) repaints only
// the canvas: React is not in that path. Pan with a drag, zoom with Ctrl and the wheel, a pinch or
// the buttons, and move between parts with the arrow keys.

export type BrainMapProps = {
  // The answer of GET /api/parts/map.
  map: PartsMap;
  // The part shown close up (a cell type or region), drawn in the signal red wherever it is.
  chosen?: string | null;
  // The highlighted parts (useHighlight), each marked with the app's red diamond.
  highlight?: readonly string[];
  // Numbers to paint on the nodes, by node key or part name (liveMapValues, mapValues).
  values?: MapValues | null;
  // A node was chosen (click, Enter): its part, or for a class one of its parts from the card.
  onChoose?: (part: string, node: MapNode) => void;
  // The pointer or the keyboard is on a node now, or on none.
  onHover?: (node: MapNode | null) => void;
  // CSS height in pixels; by default from the width.
  height?: number;
  // The drawing's accessible name.
  label?: string;
  // Parts with something in force by hand (a live run): what and on which sides. Changes are ringed
  // in the signal red (a slash for silenced, dashes for scaled, a second ring for activated) and a
  // driven part gets an ink wedge, on the nodes of its sides.
  marks?: ReadonlyMap<string, readonly {mode: string; side: string}[]> | null;
  // How the chosen part is drawn: filled in the signal red (the Parts page), or ringed in ink so its
  // painted value still shows (a live run, where red is kept for what is switched).
  chosenAs?: 'signal' | 'ink';
  // Switches as they land (a live run): a ring that widens once from the part, read at paint time.
  pulses?: {current: readonly {part: string; at: number}[]} | null;
  // The key's line about marks, when the page draws its own.
  marksNote?: ReactNode;
  // The chosen part's connections drawn thin and faint (a live run while it plays, where the painted
  // values matter more than the wiring).
  quietForward?: boolean;
  // The smallest node radius in pixels, so a large brain's nodes can carry a painted value.
  minRadius?: number;
  // Said in the key in place of the painted range (a difference while there is none).
  scaleNote?: string;
};

type Transform = {k: number; x: number; y: number};
const IDENTITY: Transform = {k: 1, x: 0, y: 0};
const ZOOM = {min: 0.6, max: 14};
const INTRO_MS = 950;
const DRAW_MS = 460;
const TURN_MS = 720;
const SHOWN_EDGES = 12;
const LABELS = 140;

const reducedMotion = () =>
  typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const ease = (t: number) => 1 - Math.pow(1 - Math.min(1, Math.max(0, t)), 3);

type Geometry = {
  // Each node's place before the pan and zoom, its radius at zoom 1 and, when measured, its depth.
  spots: Spot[];
  depth: number[] | null;
  // Drawn: rows and columns in the same frame. Measured: the scale and the view's edge words.
  pxPerUnit: number | null;
  gutter: number;
  top: number;
  // Drawn: the middle of the halves and the width from it to x = 1, at zoom 1.
  mid: number;
  span: number;
};

export function BrainMap({
  map,
  chosen = null,
  highlight = [],
  values = null,
  onChoose,
  onHover,
  height,
  label,
  marks = null,
  chosenAs = 'signal',
  pulses = null,
  marksNote,
  quietForward = false,
  minRadius = 0,
  scaleNote,
}: BrainMapProps) {
  const uid = useId().replace(/:/g, '');
  const colors = useThemeColors();
  const [box, width] = useWidth<HTMLDivElement>(760);
  const W = Math.max(280, Math.round(width));
  const measured = map.layout === 'measured positions';
  const narrow = W < 640;
  const H =
    height ?? (measured ? Math.round(Math.min(620, Math.max(360, W * 0.66))) : drawnHeight(map, W));
  const canvas = useRef<HTMLCanvasElement>(null);
  const allViews = useMemo(() => views(map), [map]);
  const [viewKey, setViewKey] = useState(allViews[0]?.key ?? 'above');
  const view = allViews.find((v) => v.key === viewKey) ?? allViews[0];
  const [hover, setHover] = useState<number | null>(null);
  const [focus, setFocus] = useState<number | null>(null);
  const [opened, setOpened] = useState<number | null>(null);
  const [emphasis, setEmphasis] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const transform = useRef<Transform>(IDENTITY);
  // Animation clocks, kept out of React.
  const anim = useRef<{
    intro: number;
    focusAt: number;
    focusKey: string;
    turn: {from: Frame; to: Frame; at: number} | null;
  }>({intro: -Infinity, focusAt: -Infinity, focusKey: '', turn: null});
  const lastFrame = useRef<Frame | null>(null);
  // Where each node is on the screen now, for the pointer and the keys.
  const screen = useRef<Spot[]>([]);
  const frameRequest = useRef(0);
  const painter = useRef<() => void>(() => {});
  const schedule = () => {
    if (frameRequest.current) return;
    frameRequest.current = requestAnimationFrame(() => {
      frameRequest.current = 0;
      painter.current();
    });
  };
  const [zoomShown, setZoomShown] = useState(1);
  const edges = useMemo(() => mapEdges(map), [map]);
  const parts = useMemo(() => nodesOfPart(map), [map]);
  const labelsShort = useMemo(() => shortLabels(map), [map]);
  const undirected = map.direction === 'undirected';
  const identity = `${map.circuit}|${map.sha256}|${map.level}`;

  // The part chosen and the highlighted ones, as nodes.
  const chosenNodes = useMemo(() => (chosen ? (parts.get(chosen) ?? []) : []), [parts, chosen]);
  const marked = useMemo(() => {
    const out = new Set<number>();
    for (const p of highlight) for (const k of parts.get(p) ?? []) out.add(k);
    return out;
  }, [parts, highlight]);

  // Reset what belongs to another brain or level.
  useEffect(() => {
    setHover(null);
    setFocus(null);
    setOpened(null);
    setEmphasis(null);
    transform.current = IDENTITY;
    setZoomShown(1);
    anim.current.intro = reducedMotion() ? -Infinity : performance.now();
    schedule();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [identity]);
  useEffect(() => {
    if (!allViews.some((v) => v.key === viewKey)) setViewKey(allViews[0]?.key ?? 'above');
  }, [allViews, viewKey]);

  // Geometry at zoom 1, for the drawn layout or one view of the measured positions.
  const geometryFor = (frame: Frame | null): Geometry => {
    const nodes = map.nodes;
    if (measured && frame) {
      const points = nodes.map((n) => [n.x, n.y, n.z ?? 0] as Vec3);
      const lo = map.positions?.low ?? [0, 0, 0];
      const hi = map.positions?.high ?? [0, 0, 0];
      const centre = lo.map((v, i) => (v + hi[i]) / 2) as Vec3;
      const margin = narrow ? 34 : 56;
      const scale = fitScale(
        points,
        centre,
        allViews.map((v) => v.frame),
        W - 2 * margin,
        H - 2 * margin - 18,
      );
      const r = radii(map, 3.2, narrow ? 8 : 10);
      const spots: Spot[] = [];
      const depth: number[] = [];
      points.forEach((p, k) => {
        const [x, y, z] = project(p, centre, frame);
        spots.push({x: W / 2 + x * (scale ?? 0), y: H / 2 - 9 + y * (scale ?? 0), r: r[k]});
        depth.push(z);
      });
      return {spots, depth, pxPerUnit: scale, gutter: 0, top: 0, mid: W / 2, span: W / 2};
    }
    const {spots, gutter, top, mid, span} = drawnLayout(map, W, H);
    return {spots, depth: null, pxPerUnit: null, gutter, top, mid, span};
  };
  const settled = useMemo(
    () => geometryFor(measured ? (view?.frame ?? null) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [map, W, H, view, measured, narrow, allViews],
  );

  useEffect(() => {
    const to = view?.frame;
    if (!to) return;
    const from = lastFrame.current;
    lastFrame.current = to;
    if (from && from !== to && !reducedMotion())
      anim.current.turn = {from, to, at: performance.now()};
    schedule();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view]);

  // What the painter reads: always the latest props, without re-creating the painter.
  const live = useRef({
    map,
    settled,
    colors,
    values,
    chosenNodes,
    marked,
    hover,
    focus,
    opened,
    emphasis,
    edges,
    labelsShort,
    W,
    H,
    view,
    dragging,
    marks,
    chosenAs,
    quietForward,
    minRadius,
  });
  live.current = {
    map,
    settled,
    colors,
    values,
    chosenNodes,
    marked,
    hover,
    focus,
    opened,
    emphasis,
    edges,
    labelsShort,
    W,
    H,
    view,
    dragging,
    marks,
    chosenAs,
    quietForward,
    minRadius,
  };
  useEffect(() => () => cancelAnimationFrame(frameRequest.current), []);

  // The node (or nodes) whose connections come forward: the one pointed at, focused or opened, or
  // else the chosen part's.
  const focusNodes = (): number[] => {
    const s = live.current;
    const one = s.hover ?? s.focus ?? s.opened;
    return one !== null ? [one] : s.chosenNodes;
  };

  function paint() {
    const node = canvas.current;
    const ctx = node?.getContext('2d');
    if (!node || !ctx) return;
    const s = live.current;
    const {map: m, colors: c, W: w, H: h} = s;
    const now = performance.now();
    let again = false;
    // The view, part of the way through a turn.
    let geometry = s.settled;
    const turn = anim.current.turn;
    if (turn && s.view) {
      const t = (now - turn.at) / TURN_MS;
      if (t < 1) {
        geometry = geometryFor(between(turn.from, turn.to, ease(t)));
        again = true;
      } else anim.current.turn = null;
    }
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (node.width !== Math.round(w * dpr) || node.height !== Math.round(h * dpr)) {
      node.width = Math.round(w * dpr);
      node.height = Math.round(h * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const tf = transform.current;
    const grow = Math.sqrt(tf.k);
    const sx = (x: number) => x * tf.k + tf.x;
    const sy = (y: number) => y * tf.k + tf.y;
    const spots = geometry.spots;
    const at = spots.map((p) => ({
      x: sx(p.x),
      y: sy(p.y),
      r: Math.max(1, s.minRadius, p.r * grow),
    }));
    screen.current = at;
    const intro = (now - anim.current.intro) / INTRO_MS;
    if (intro < 1.4) again = true;
    const appear = (k: number) => {
      if (intro >= 1.4) return 1;
      const delay = (spots[k].y / h) * 0.45;
      return ease((intro - delay) / 0.55);
    };
    const edgeIn = intro >= 1.4 ? 1 : ease((intro - 0.35) / 0.65);
    const focusSet = focusNodes();
    const related = new Set<number>(focusSet);
    const forward: {e: MapEdge; out: boolean}[] = [];
    for (const f of focusSet) {
      const mine = nodeEdges(s.edges, f, undirected, SHOWN_EDGES);
      for (const e of mine.outputs) forward.push({e, out: true});
      for (const e of mine.inputs) forward.push({e, out: false});
      for (const e of mine.links) forward.push({e, out: true});
      for (const {e} of forward) {
        related.add(e.from);
        related.add(e.to);
      }
    }
    const quietDown = focusSet.length > 0 || s.emphasis !== null;
    const faded = (k: number) =>
      (s.emphasis !== null && m.nodes[k].group !== s.emphasis) ||
      (focusSet.length > 0 && s.emphasis === null && !related.has(k));

    // Row names: in the margin, or on a phone over the drawing on paper of their own, after the nodes,
    // so that no node covers a letter. Their boxes keep node names off them.
    const reserved: [number, number, number, number][] = [];
    const edgeBoxes: [number, number, number, number][] = [];
    const rowNames = (onPaper: boolean) => {
      const d = m.drawing;
      if (!d) return;
      const g = geometry;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.font = `400 10px ${MONO}`;
      const lines = rowsHeading(d).length;
      let below = onPaper ? 22 : 10 + 12 * lines;
      d.rows.forEach((row) => {
        const y = sy(g.top + ((row.y0 + row.y1) / 2) * (h - g.top - 14));
        if (y < 28 || y > h - 4) return;
        const text = rowName(row.label, d.rank, onPaper).toUpperCase();
        if (y - 5 < below) return; // too close to the row above to name
        if (!onPaper) {
          ctx.fillStyle = c.label;
          below = wrapText(ctx, text, 8, y, g.gutter - 14);
          return;
        }
        below = y + 8;
        const tw = ctx.measureText(text).width;
        ctx.globalAlpha = 1;
        ctx.fillStyle = c.canvas;
        ctx.fillRect(3, y - 7.5, tw + 10, 15);
        ctx.fillStyle = c.label;
        ctx.fillText(text, 8, y + 0.5);
        reserved.push([3, y - 7.5, tw + 13, y + 7.5]);
      });
    };

    // The ground: rows and columns of a drawing, or the soft hull and the scale of measured positions.
    ctx.font = `500 10px ${MONO}`;
    if (!measured && m.drawing) {
      const d = m.drawing;
      const g = geometry;
      const midX = sx(g.mid);
      const halfW = g.span * tf.k;
      ctx.strokeStyle = c.line;
      ctx.lineWidth = 1;
      d.rows.forEach((row, r) => {
        const y0 = sy(g.top + row.y0 * (h - g.top - 14));
        const y1 = sy(g.top + row.y1 * (h - g.top - 14));
        if (r % 2 === 1) {
          ctx.fillStyle = withAlpha(c.surface, 0.75);
          ctx.fillRect(0, y0 - 3 * tf.k, w, y1 - y0 + 6 * tf.k);
        }
        if (r > 0) {
          ctx.beginPath();
          ctx.moveTo(0, y0 - 4 * tf.k);
          ctx.lineTo(w, y0 - 4 * tf.k);
          ctx.stroke();
        }
      });
      if (d.mirrored) {
        ctx.setLineDash([2, 4]);
        ctx.strokeStyle = c.lineStrong;
        ctx.beginPath();
        ctx.moveTo(midX, g.top - 10);
        ctx.lineTo(midX, h);
        ctx.stroke();
        ctx.setLineDash([]);
      }
      // Column names along the top, on the right half (the left half mirrors it).
      ctx.textBaseline = 'alphabetic';
      ctx.fillStyle = c.label;
      const taken: [number, number][] = [];
      const header = (text: string, x: number, align: CanvasTextAlign): boolean => {
        const tw = ctx.measureText(text).width;
        const x0 = align === 'center' ? x - tw / 2 : align === 'right' ? x - tw : x;
        if (x0 < 4 || x0 + tw > w - 4) return false;
        if (taken.some(([a, b]) => x0 < b + 8 && x0 + tw > a - 8)) return false;
        taken.push([x0, x0 + tw]);
        ctx.textAlign = align;
        ctx.fillText(text, x, 14);
        return true;
      };
      if (g.gutter > 40)
        rowsHeading(d).forEach((line, i) =>
          i
            ? ctx.fillText(line.toUpperCase(), 8, 14 + 12 * i)
            : header(line.toUpperCase(), 8, 'left'),
        );
      if (d.mirrored) {
        header('LEFT', g.gutter > 40 ? g.gutter + 8 : 8, 'left');
        header('RIGHT', w - 8, 'right');
      }
      ctx.font = `400 10px ${MONO}`;
      // Column names only when there is more than one column to tell apart, over both halves (the
      // halves hold the same columns), the widest first; the middle column's name last.
      if (d.stripes.length > 1)
        for (const stripe of [...d.stripes].sort((a, b) => b.x1 - b.x0 - (a.x1 - a.x0))) {
          const centre = ((stripe.x0 + stripe.x1) / 2) * halfW;
          const text = groupLabel(stripe.group, m.words.group).toUpperCase();
          header(text, midX + centre, 'center');
          if (d.mirrored) header(text, midX - centre, 'center');
        }
      if (d.centre) header('NEITHER SIDE', midX, 'center');
      // Row names in the margin now; on a phone, over the nodes on their own paper, later.
      if (g.gutter > 40) rowNames(false);
    } else if (measured) {
      // A soft ground around each side's nodes: drawn around them, not an outline of a brain.
      const groups: Record<string, [number, number][]> = {};
      at.forEach((p, k) => (groups[m.nodes[k].side] ??= []).push([p.x, p.y]));
      ctx.fillStyle = c.surface;
      ctx.strokeStyle = c.surface;
      ctx.lineJoin = 'round';
      ctx.globalAlpha = edgeIn;
      for (const pts of Object.values(groups)) {
        const shape = hull(pts);
        if (shape.length < 3) continue;
        ctx.lineWidth = 34 * grow;
        ctx.beginPath();
        shape.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
      // The words at the edges, and a scale bar in the file's unit.
      const words = s.view?.edges ?? {};
      ctx.fillStyle = c.label;
      ctx.font = `500 10px ${MONO}`;
      ctx.textBaseline = 'middle';
      // The edge words, kept clear of strong names (edgeBoxes).
      const edge = (text: string, x: number, y: number, align: CanvasTextAlign) => {
        ctx.textAlign = align;
        ctx.fillText(text, x, y);
        const tw = ctx.measureText(text).width;
        const x0 = align === 'center' ? x - tw / 2 : align === 'right' ? x - tw : x;
        edgeBoxes.push([x0 - 2, y - 7, x0 + tw + 2, y + 7]);
      };
      if (words.top) edge(words.top.toUpperCase(), w / 2, 12, 'center');
      if (words.bottom) edge(words.bottom.toUpperCase(), w / 2, h - 34, 'center');
      if (words.left) edge(words.left.toUpperCase(), 10, h / 2 - 9, 'left');
      if (words.right) edge(words.right.toUpperCase(), w - 10, h / 2 - 9, 'right');
      if (geometry.pxPerUnit) {
        const bar = scaleBar(geometry.pxPerUnit * tf.k, narrow ? 60 : 90);
        if (bar.px > 0) {
          const y = h - 14;
          ctx.strokeStyle = c.ink;
          ctx.lineWidth = 1.2;
          ctx.beginPath();
          ctx.moveTo(14, y - 4);
          ctx.lineTo(14, y);
          ctx.lineTo(14 + bar.px, y);
          ctx.lineTo(14 + bar.px, y - 4);
          ctx.stroke();
          ctx.textAlign = 'left';
          ctx.textBaseline = 'alphabetic';
          ctx.fillStyle = c.label;
          ctx.fillText(`${bar.length} ${unitWords(m)}`, 20 + bar.px, y + 1);
        }
      }
    }

    // Quiet connections.
    if (s.edges.length && edgeIn > 0) {
      ctx.lineCap = 'round';
      for (const e of s.edges) {
        const a = at[e.from];
        const b = at[e.to];
        const look = quietLine(e.amount, m.smallest, m.largest, s.edges.length);
        ctx.globalAlpha = look.alpha * edgeIn * (quietDown ? 0.45 : 1);
        ctx.strokeStyle = c.ink;
        ctx.lineWidth = look.width;
        const q = bend(a, b);
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.quadraticCurveTo(q.x, q.y, b.x, b.y);
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
    }

    // Nodes, the far ones first when measured.
    const order = geometry.depth
      ? m.nodes.map((_, k) => k).sort((a, b) => geometry.depth![a] - geometry.depth![b])
      : m.nodes.map((_, k) => k);
    const [dLo, dHi] = geometry.depth
      ? [Math.min(...geometry.depth), Math.max(...geometry.depth)]
      : [0, 0];
    const v = s.values;
    const chosenSet = new Set(s.chosenNodes);
    for (const k of order) {
      const p = at[k];
      const n = m.nodes[k];
      const shown = appear(k);
      if (shown <= 0) continue;
      const r = p.r * (0.35 + 0.65 * shown);
      const near =
        geometry.depth && dHi - dLo > 1e-9
          ? 0.5 + (0.5 * (geometry.depth[k] - dLo)) / (dHi - dLo)
          : 1;
      // Faded nodes stay readable when they carry painted values.
      ctx.globalAlpha =
        shown * near * (faded(k) ? (v ? (s.chosenAs === 'ink' ? 0.85 : 0.55) : 0.2) : 1);
      const y = p.y + (1 - shown) * 6;
      if (chosenSet.has(k) && s.chosenAs === 'signal') {
        ctx.fillStyle = c.signal;
        disc(ctx, p.x, y, r);
      } else if (v) {
        const value = nodeValue(n, v);
        if (value === undefined) {
          // No value: an open ring in the muted ink, which keeps 3:1 against the paper in both themes.
          ctx.strokeStyle = c.muted;
          ctx.lineWidth = 1.2;
          ring(ctx, p.x, y, Math.max(1, r - 0.6));
        } else {
          ctx.fillStyle = toneColor(valueTone(value, v.scale), c, v.scale.below);
          disc(ctx, p.x, y, r);
          if (r > 3) {
            ctx.strokeStyle = withAlpha(c.ink, 0.25);
            ctx.lineWidth = 0.6;
            ring(ctx, p.x, y, r);
          }
        }
      } else signFill(ctx, c, n, p.x, y, r, m.signed);
    }
    ctx.globalAlpha = 1;

    // The connections that come forward, drawn on from their sending end.
    if (forward.length) {
      const key = `${focusSet.join(',')}|${s.map.sha256}`;
      if (anim.current.focusKey !== key) {
        anim.current.focusKey = key;
        anim.current.focusAt = reducedMotion() ? -Infinity : now;
      }
      const largest = Math.max(...forward.map((f) => f.e.amount));
      forward.forEach(({e, out}, i) => {
        const t = ease((now - anim.current.focusAt - i * 22) / DRAW_MS);
        if (t < 1) again = true;
        if (t <= 0) return;
        const a = at[e.from];
        const b = at[e.to];
        const q = bend(a, b);
        // Lighter on a live map, where the painted values are what matters.
        const width = s.quietForward
          ? 0.5 + 1.1 * Math.sqrt(e.amount / largest)
          : s.chosenAs === 'ink'
            ? 0.8 + 1.8 * Math.sqrt(e.amount / largest)
            : 1 + 3.6 * Math.sqrt(e.amount / largest);
        const inhibits = e.sign === 'inhibitory';
        ctx.strokeStyle = inhibits ? c.cobalt : out ? c.ink : c.muted;
        ctx.lineWidth = width;
        ctx.setLineDash(inhibits ? [6, 4] : e.sign === 'mixed' ? [2, 3] : []);
        ctx.globalAlpha = s.quietForward ? 0.28 : s.chosenAs === 'ink' ? 0.5 : 0.9;
        // The part of the curve drawn so far, stopping short of the receiving node.
        const end = Math.max(0, 1 - (b.r + 3) / Math.max(1, Math.hypot(b.x - a.x, b.y - a.y)));
        const u = t * end;
        const c1 = {x: a.x + (q.x - a.x) * u, y: a.y + (q.y - a.y) * u};
        const pu = {
          x: (1 - u) * (1 - u) * a.x + 2 * (1 - u) * u * q.x + u * u * b.x,
          y: (1 - u) * (1 - u) * a.y + 2 * (1 - u) * u * q.y + u * u * b.y,
        };
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.quadraticCurveTo(c1.x, c1.y, pu.x, pu.y);
        ctx.stroke();
        ctx.setLineDash([]);
        if (t >= 1 && !undirected) ending(ctx, pu, {x: pu.x - c1.x, y: pu.y - c1.y}, e.sign, width);
      });
      ctx.globalAlpha = 1;
    }

    // Rings and marks: the chosen part in red (or, where red is kept for switches, a double ink
    // ring), the pointed and focused ones in ink, the highlight's diamonds, and what is switched.
    ctx.lineWidth = 1.5;
    for (const k of s.chosenNodes) {
      const p = at[k];
      if (!p) continue;
      ctx.strokeStyle = s.chosenAs === 'signal' ? c.signal : c.ink;
      ring(ctx, p.x, p.y, p.r + 3.5);
      if (s.chosenAs === 'ink') {
        ctx.lineWidth = 0.8;
        ring(ctx, p.x, p.y, p.r + 6);
        ctx.lineWidth = 1.5;
      }
    }
    if (s.marks && s.marks.size) {
      for (const [part, list] of s.marks) {
        for (const k of parts.get(part) ?? []) {
          const p = at[k];
          if (!p || appear(k) < 1) continue;
          const node = m.nodes[k];
          const here = list.filter(
            (x) => x.side === 'both' || node.side === 'other' || x.side === node.side,
          );
          if (!here.length) continue;
          const whole = !!node.part; // a class node holds this part among others: a lighter mark
          const change = here.find((x) => x.mode !== 'drive');
          if (change) {
            ctx.strokeStyle = c.signal;
            ctx.lineWidth = whole ? 1.8 : 1.1;
            ctx.setLineDash(change.mode === 'scale' || !whole ? [3, 2] : []);
            ring(ctx, p.x, p.y, p.r + 4.5);
            ctx.setLineDash([]);
            if (change.mode === 'activate' && whole) {
              ctx.lineWidth = 1;
              ring(ctx, p.x, p.y, p.r + 8);
            }
            if (change.mode === 'silence' && whole) {
              // A slash through the ring: off.
              const d = (p.r + 4.5) * Math.SQRT1_2;
              ctx.lineWidth = 1.8;
              ctx.beginPath();
              ctx.moveTo(p.x - d, p.y + d);
              ctx.lineTo(p.x + d, p.y - d);
              ctx.stroke();
            }
          }
          if (here.some((x) => x.mode === 'drive')) {
            // An ink wedge pointing in from the left: input.
            const x0 = p.x - p.r - (change ? 9 : 5);
            ctx.fillStyle = c.ink;
            ctx.beginPath();
            ctx.moveTo(x0, p.y);
            ctx.lineTo(x0 - 6, p.y - 4);
            ctx.lineTo(x0 - 6, p.y + 4);
            ctx.closePath();
            ctx.fill();
          }
        }
      }
      ctx.lineWidth = 1.5;
    }
    // A switch as it lands: one ring that widens from the part and fades, once.
    const landing = pulses?.current ?? [];
    if (landing.length && !reducedMotion()) {
      for (const pulse of landing) {
        const e = (now - pulse.at) / 1100;
        if (e < 0 || e >= 1) continue;
        again = true;
        for (const k of parts.get(pulse.part) ?? []) {
          const p = at[k];
          if (!p) continue;
          ctx.globalAlpha = 0.7 * (1 - e) * (1 - e);
          ctx.strokeStyle = c.signal;
          ctx.lineWidth = 1.4;
          ring(ctx, p.x, p.y, p.r + 5 + 30 * ease(e));
        }
      }
      ctx.globalAlpha = 1;
    }
    if (s.opened !== null && at[s.opened]) {
      ctx.strokeStyle = c.ink;
      ctx.lineWidth = 2;
      ring(ctx, at[s.opened].x, at[s.opened].y, at[s.opened].r + 4);
    }
    if (s.hover !== null && at[s.hover] && !s.dragging) {
      ctx.strokeStyle = c.ink;
      ctx.lineWidth = 1.5;
      ring(ctx, at[s.hover].x, at[s.hover].y, at[s.hover].r + 3);
    }
    if (s.focus !== null && at[s.focus]) {
      ctx.strokeStyle = c.ink;
      ctx.lineWidth = 1.5;
      ctx.setLineDash([3, 2]);
      ring(ctx, at[s.focus].x, at[s.focus].y, at[s.focus].r + 5);
      ctx.setLineDash([]);
    }
    ctx.fillStyle = c.signal;
    for (const k of s.marked) {
      const p = at[k];
      if (!p || appear(k) < 1) continue;
      diamond(ctx, p.x + p.r + 3, p.y - p.r - 2, 4);
    }

    if (!measured && geometry.gutter <= 40) rowNames(true);

    // Names: the chosen, pointed, focused and highlighted parts first, then their partners, then
    // the largest, wherever a name fits without covering another.
    if (intro > 0.6) {
      const want: number[] = [];
      const seen = new Set<number>();
      const push = (k: number | null | undefined) => {
        if (k === null || k === undefined || seen.has(k) || !at[k]) return;
        seen.add(k);
        want.push(k);
      };
      s.chosenNodes.forEach(push);
      push(s.hover);
      push(s.focus);
      push(s.opened);
      s.marked.forEach(push);
      forward
        .slice()
        .sort((a, b) => b.e.amount - a.e.amount)
        .forEach(({e}) => {
          push(e.from);
          push(e.to);
        });
      if (!quietDown) {
        // Every name on a small map, and the strongest few on a large one.
        const quota =
          m.nodes.length <= 90 ? LABELS : Math.round(Math.min(36, Math.max(12, w / 34)));
        const byStrength = m.nodes
          .map((n, k) => [n.amount_in + n.amount_out, k] as const)
          .sort((a, b) => b[0] - a[0] || a[1] - b[1]);
        for (const [, k] of byStrength) {
          if (want.length >= quota) break;
          push(k);
        }
      }
      // A name never covers another node, the margin or the column names.
      const left = !measured && geometry.gutter > 40 ? geometry.gutter : 2;
      const covers = (bx: number[], self: number) =>
        at.some(
          (p, j) =>
            j !== self &&
            p.x + p.r > bx[0] &&
            p.x - p.r < bx[2] &&
            p.y + p.r > bx[1] &&
            p.y - p.r < bx[3],
        );
      type Box = [number, number, number, number];
      type Placed = {
        text: string;
        x: number;
        y: number;
        align: CanvasTextAlign;
        strong: boolean;
        k: number;
        bx: Box;
      };
      const isStrong = (k: number) =>
        chosenSet.has(k) || k === s.hover || k === s.focus || k === s.opened;
      // Where every name goes. `classic` is how the map has always placed them: a strong name (chosen,
      // pointed or focused) at its first place inside the drawing, over nodes and names if need be.
      // Otherwise a strong name also tries a line above or below, and takes a place that covers no
      // node, no other strong name and none of the places the classic layout gave weaker names
      // (`keep`), so that it loses no name the map used to show; failing that, the classic place.
      const layout = (classic: boolean, keep: Box[]): Placed[] => {
        const boxes: Box[] = [...reserved];
        const strongBoxes: Box[] = [];
        const named: {text: string; x: number; y: number}[] = [];
        const out: Placed[] = [];
        for (const k of want.slice(0, LABELS)) {
          const p = at[k];
          if (p.x < -20 || p.x > w + 20 || p.y < 0 || p.y > h) continue;
          const strong = isStrong(k);
          if (faded(k) && !strong) continue;
          ctx.font = strong ? `600 12px ${SANS}` : `400 10.5px ${SANS}`;
          const text = strong ? m.nodes[k].name : s.labelsShort[k];
          // The same name close by (a region's twin seen from the side) is said once.
          if (
            !strong &&
            named.some((o) => o.text === text && Math.hypot(o.x - p.x, o.y - p.y) < 70)
          )
            continue;
          const tw = ctx.measureText(text).width;
          const th = strong ? 14 : 12;
          const tries: [number, number, CanvasTextAlign][] = [
            [p.x + p.r + 5, p.y, 'left'],
            [p.x - p.r - 5, p.y, 'right'],
            [p.x, p.y - p.r - 8, 'center'],
            [p.x, p.y + p.r + 9, 'center'],
          ];
          const more: [number, number, CanvasTextAlign][] = [
            [p.x + p.r + 5, p.y - th - 2, 'left'],
            [p.x + p.r + 5, p.y + th + 2, 'left'],
            [p.x - p.r - 5, p.y - th - 2, 'right'],
            [p.x - p.r - 5, p.y + th + 2, 'right'],
            [p.x, p.y - p.r - 8 - th, 'center'],
            [p.x, p.y + p.r + 9 + th, 'center'],
            [p.x + p.r + 5, p.y - 2 * (th + 2), 'left'],
            [p.x + p.r + 5, p.y + 2 * (th + 2), 'left'],
            [p.x - p.r - 5, p.y - 2 * (th + 2), 'right'],
            [p.x - p.r - 5, p.y + 2 * (th + 2), 'right'],
            [p.x, p.y - p.r - 8 - 2 * th, 'center'],
            [p.x, p.y + p.r + 9 + 2 * th, 'center'],
          ];
          const boxOf = ([x, y, align]: [number, number, CanvasTextAlign]): Box => {
            const x0 = align === 'left' ? x : align === 'right' ? x - tw : x - tw / 2;
            return [x0 - 2, y - th / 2, x0 + tw + 2, y + th / 2];
          };
          const inside = (bx: number[]) =>
            !(bx[0] < left || bx[2] > w - 2 || bx[1] < 22 || bx[3] > h - 2);
          // Names keep a little paper between them, and never sit on a row's name.
          const clashOf = (bx: number[]) => (o: number[], pad: number) =>
            bx[0] < o[2] + pad && bx[2] > o[0] - pad && bx[1] < o[3] + 1 && bx[3] > o[1] - 1;
          const classicStrong = (t: [number, number, CanvasTextAlign]) => {
            const bx = boxOf(t);
            return inside(bx) && !reserved.some((o) => clashOf(bx)(o, 0));
          };
          let place: [number, number, CanvasTextAlign] | null = null;
          if (strong && classic) place = tries.find(classicStrong) ?? null;
          else if (strong) {
            const free = (t: [number, number, CanvasTextAlign], nodes: boolean, clear: boolean) => {
              const bx = boxOf(t);
              const clash = clashOf(bx);
              return (
                inside(bx) &&
                ![...reserved, ...strongBoxes, ...edgeBoxes].some((o) => clash(o, 2)) &&
                (!clear || !keep.some((o) => clash(o, 2))) &&
                (!nodes || !covers(bx, k))
              );
            };
            const all = [...tries, ...more];
            place =
              all.find((t) => free(t, true, true)) ??
              all.find((t) => free(t, false, true)) ??
              all.find((t) => free(t, true, false)) ??
              tries.find(classicStrong) ??
              null;
          } else
            place =
              tries.find((t) => {
                const bx = boxOf(t);
                const clash = clashOf(bx);
                return inside(bx) && !boxes.some((o) => clash(o, 4)) && !covers(bx, k);
              }) ?? null;
          if (!place) continue;
          const bx = boxOf(place);
          boxes.push(bx);
          if (strong) strongBoxes.push(bx);
          named.push({text, x: p.x, y: p.y});
          out.push({text, x: place[0], y: place[1], align: place[2], strong, k, bx});
        }
        return out;
      };
      const anyStrong = want.some(isStrong);
      const keep = anyStrong
        ? layout(true, [])
            .filter((q) => !q.strong)
            .map((q) => q.bx)
        : [];
      ctx.textBaseline = 'middle';
      for (const q of layout(false, keep)) {
        ctx.font = q.strong ? `600 12px ${SANS}` : `400 10.5px ${SANS}`;
        ctx.textAlign = q.align;
        ctx.lineWidth = 3;
        ctx.strokeStyle = withAlpha(c.canvas, 0.9);
        ctx.strokeText(q.text, q.x, q.y);
        ctx.fillStyle = chosenSet.has(q.k) ? c.ink : q.strong ? c.ink : c.muted;
        ctx.fillText(q.text, q.x, q.y);
      }
    }
    if (again) schedule();
  }

  // Repaint whenever anything the painter reads changes, and when painted values change.
  painter.current = paint;
  useEffect(() => {
    schedule();
  });
  useEffect(() => {
    if (!values) return;
    return values.subscribe(schedule);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [values]);
  useEffect(() => {
    if (typeof document === 'undefined' || !document.fonts) return;
    void document.fonts.ready.then(schedule);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ---- Pointer, wheel and keys --------------------------------------------------------------------

  const zoomAt = (x: number, y: number, factor: number) => {
    const t = transform.current;
    const k = Math.min(ZOOM.max, Math.max(ZOOM.min, t.k * factor));
    const f = k / t.k;
    transform.current = {k, x: x - (x - t.x) * f, y: y - (y - t.y) * f};
    setZoomShown(k);
    schedule();
  };
  const reset = () => {
    transform.current = IDENTITY;
    setZoomShown(1);
    schedule();
  };
  const pointers = useRef(new Map<number, {x: number; y: number}>());
  const gesture = useRef<{x: number; y: number; moved: boolean; pinch: number | null}>({
    x: 0,
    y: 0,
    moved: false,
    pinch: null,
  });
  const local = (e: {clientX: number; clientY: number}) => {
    const r = canvas.current!.getBoundingClientRect();
    return {x: e.clientX - r.left, y: e.clientY - r.top};
  };
  const hoverTo = (k: number | null) => {
    if (k === live.current.hover) return;
    setHover(k);
    onHover?.(k === null ? null : map.nodes[k]);
  };
  const choose = (k: number) => {
    const n = map.nodes[k];
    if (n.part) {
      setOpened(null);
      onChoose?.(n.part, n);
    } else setOpened((o) => (o === k ? null : k));
  };
  const down = (e: PointerEvent<HTMLCanvasElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    const p = local(e);
    pointers.current.set(e.pointerId, p);
    if (pointers.current.size === 1) gesture.current = {...p, moved: false, pinch: null};
    else {
      const [a, b] = [...pointers.current.values()];
      gesture.current.pinch = Math.hypot(a.x - b.x, a.y - b.y);
      gesture.current.moved = true;
    }
  };
  const move = (e: PointerEvent<HTMLCanvasElement>) => {
    const p = local(e);
    if (!pointers.current.has(e.pointerId)) {
      hoverTo(nodeAt(screen.current, p.x, p.y));
      return;
    }
    const last = pointers.current.get(e.pointerId)!;
    pointers.current.set(e.pointerId, p);
    if (pointers.current.size >= 2 && gesture.current.pinch) {
      const [a, b] = [...pointers.current.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y);
      zoomAt((a.x + b.x) / 2, (a.y + b.y) / 2, d / gesture.current.pinch);
      gesture.current.pinch = d;
      return;
    }
    if (!gesture.current.moved && Math.hypot(p.x - gesture.current.x, p.y - gesture.current.y) < 4)
      return;
    if (!gesture.current.moved) {
      gesture.current.moved = true;
      setDragging(true);
      hoverTo(null);
    }
    const t = transform.current;
    transform.current = {...t, x: t.x + p.x - last.x, y: t.y + p.y - last.y};
    schedule();
  };
  const up = (e: PointerEvent<HTMLCanvasElement>) => {
    const p = local(e);
    const was = pointers.current.size;
    pointers.current.delete(e.pointerId);
    if (was === 1 && !gesture.current.moved) {
      const k = nodeAt(screen.current, p.x, p.y);
      if (k !== null) {
        setFocus(null);
        choose(k);
      } else setOpened(null);
    }
    if (!pointers.current.size) setDragging(false);
  };
  useEffect(() => {
    const node = canvas.current;
    if (!node) return;
    const wheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      const r = node.getBoundingClientRect();
      zoomAt(e.clientX - r.left, e.clientY - r.top, Math.exp(-e.deltaY * 0.0022));
    };
    node.addEventListener('wheel', wheel, {passive: false});
    return () => node.removeEventListener('wheel', wheel);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  // Keep a node in view when the keyboard moves to it.
  const reveal = (k: number) => {
    const p = screen.current[k];
    if (!p) return;
    const t = transform.current;
    const pad = 40;
    let dx = 0;
    let dy = 0;
    if (p.x < pad) dx = pad - p.x;
    else if (p.x > W - pad) dx = W - pad - p.x;
    if (p.y < pad) dy = pad - p.y;
    else if (p.y > H - pad) dy = H - pad - p.y;
    if (dx || dy) transform.current = {...t, x: t.x + dx, y: t.y + dy};
  };
  const keys = (e: KeyboardEvent<HTMLCanvasElement>) => {
    const arrows = ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'];
    if (arrows.includes(e.key) && e.shiftKey) {
      e.preventDefault();
      const step = 60;
      const t = transform.current;
      const d: Record<string, [number, number]> = {
        ArrowUp: [0, step],
        ArrowDown: [0, -step],
        ArrowLeft: [step, 0],
        ArrowRight: [-step, 0],
      };
      transform.current = {...t, x: t.x + d[e.key][0], y: t.y + d[e.key][1]};
      schedule();
    } else if (arrows.includes(e.key) || e.key === 'Home' || e.key === 'End') {
      e.preventDefault();
      let next: number | null;
      if (e.key === 'Home') next = nodeToward(screen.current, null, '');
      else if (e.key === 'End') {
        next = screen.current.reduce(
          (best, s, k) =>
            best === null ||
            s.y > screen.current[best].y + 1 ||
            (Math.abs(s.y - screen.current[best].y) <= 1 && s.x > screen.current[best].x)
              ? k
              : best,
          null as number | null,
        );
      } else next = nodeToward(screen.current, focus, e.key);
      if (next !== null) {
        setFocus(next);
        reveal(next);
        onHover?.(map.nodes[next]);
        schedule();
      }
    } else if ((e.key === 'Enter' || e.key === ' ') && focus !== null) {
      e.preventDefault();
      choose(focus);
    } else if (e.key === '+' || e.key === '=') {
      e.preventDefault();
      const p = focus !== null ? screen.current[focus] : {x: W / 2, y: H / 2};
      zoomAt(p.x, p.y, 1.35);
    } else if (e.key === '-' || e.key === '_') {
      e.preventDefault();
      const p = focus !== null ? screen.current[focus] : {x: W / 2, y: H / 2};
      zoomAt(p.x, p.y, 1 / 1.35);
    } else if (e.key === '0') {
      e.preventDefault();
      reset();
    } else if (e.key === 'Escape') {
      if (focus !== null || opened !== null) e.preventDefault();
      setFocus(null);
      setOpened(null);
      onHover?.(null);
    }
  };

  // ---- What is said beside the drawing ----------------------------------------------------------------

  const said = focus ?? hover;
  const told = said !== null && map.nodes[said] ? describeNode(map, said) : null;
  // What screen readers hear: the keyboard's node, or the chosen part, never the pointer's.
  const spoken =
    focus !== null && map.nodes[focus]
      ? describeNode(map, focus)
      : chosenNodes.length
        ? {
            title: `${map.nodes[chosenNodes[0]].part ?? map.nodes[chosenNodes[0]].name} is chosen`,
            lines: [],
          }
        : null;
  const tipAt = said !== null ? screen.current[said] : null;
  const card = opened !== null ? map.nodes[opened] : null;
  const summary = mapSummary(map);
  const present = useMemo(() => {
    const signs = new Set(map.nodes.map((n) => n.sign));
    return {
      excitatory: signs.has('excitatory'),
      inhibitory: signs.has('inhibitory'),
      mixed: signs.has('mixed'),
      unsigned: signs.has('unsigned'),
      inhibitingEdges: edges.some((e) => e.sign === 'inhibitory'),
    };
  }, [map, edges]);
  const sized = sizeBy(map);

  if (!map.nodes.length) return <p className="lab-empty-line">This brain has no parts to draw.</p>;

  return (
    <figure className={`bm${measured ? ' measured' : ' drawn'}`} aria-labelledby={`${uid}-name`}>
      <div className="bm-tools">
        {measured && allViews.length > 1 && (
          <div className="segmented bm-views" role="group" aria-label="View">
            {allViews.map((v) => (
              <button
                key={v.key}
                type="button"
                aria-pressed={v.key === viewKey}
                onClick={() => setViewKey(v.key)}
              >
                {v.label}
              </button>
            ))}
          </div>
        )}
        <div className="bm-zoom" role="group" aria-label="Zoom">
          <button type="button" aria-label="Zoom out" onClick={() => zoomAt(W / 2, H / 2, 1 / 1.4)}>
            <Minus size={15} aria-hidden />
          </button>
          <span className="bm-zoom-level" aria-live="off">
            {Math.round(zoomShown * 100)}%
          </span>
          <button type="button" aria-label="Zoom in" onClick={() => zoomAt(W / 2, H / 2, 1.4)}>
            <Plus size={15} aria-hidden />
          </button>
          <button type="button" aria-label="Reset the view" onClick={reset}>
            <RotateCcw size={14} aria-hidden />
          </button>
        </div>
      </div>
      <div className="bm-frame">
        <div className="bm-stage" ref={box} style={{height: H}}>
          <canvas
            ref={canvas}
            className="bm-canvas"
            style={{width: '100%', height: H}}
            tabIndex={0}
            role="application"
            aria-roledescription="brain map"
            aria-label={`${label ?? map.title}. ${summary} Arrow keys move between parts, Enter opens one, Shift and the arrows move the map, plus and minus zoom and 0 resets it.`}
            aria-describedby={`${uid}-said`}
            onPointerDown={down}
            onPointerMove={move}
            onPointerUp={up}
            onPointerCancel={(e) => {
              pointers.current.delete(e.pointerId);
              setDragging(false);
            }}
            onPointerLeave={() => {
              if (!pointers.current.size) hoverTo(null);
            }}
            onKeyDown={keys}
            onBlur={() => setFocus(null)}
            data-dragging={dragging || undefined}
          />
          {told && tipAt && !dragging && opened === null && (
            <div
              className="bm-tip"
              style={{
                left: Math.min(Math.max(8, tipAt.x + 14), W - 250),
                top: Math.min(Math.max(8, tipAt.y + 12), H - 110),
              }}
              aria-hidden
            >
              <strong>{told.title}</strong>
              {told.lines.map((l) => (
                <span key={l}>{l}</span>
              ))}
              {said !== null && !map.nodes[said].part && <em>Choose it to see its parts.</em>}
            </div>
          )}
        </div>
        {card && (
          <section className="bm-card" aria-label={`${card.name}, its strongest parts`}>
            <button
              type="button"
              className="bm-card-close"
              aria-label="Close"
              onClick={() => setOpened(null)}
            >
              <X size={14} aria-hidden />
            </button>
            <p className="lab-kicker">Class · {groupLabel(card.group, map.words.group)}</p>
            <p className="bm-card-title">{card.name}</p>
            <p className="bm-card-line">
              {count(card.neurons, map.words.member)} in{' '}
              {count(card.parts?.length ?? 0, map.words.part)}. Choose one to see it close up. These
              are its strongest.
            </p>
            <ul>
              {(card.parts ?? []).slice(0, 8).map((p) => (
                <li key={p}>
                  <button type="button" className="text-button" onClick={() => onChoose?.(p, card)}>
                    {p}
                  </button>
                </li>
              ))}
            </ul>
            {(card.parts?.length ?? 0) > 8 && (
              <p className="bm-card-more">
                and {((card.parts?.length ?? 0) - 8).toLocaleString('en-GB')} more in the list of
                parts.
              </p>
            )}
          </section>
        )}
      </div>
      <p className="visually-hidden" id={`${uid}-said`} aria-live="polite">
        {spoken ? [spoken.title, ...spoken.lines].join('. ') + '.' : ''}
      </p>
      <figcaption className="bm-caption">
        <span id={`${uid}-name`} className="visually-hidden">
          {label ?? map.title}
        </span>
        {measured && view && <span className="bm-view-said">{view.caption} </span>}
        {measured && map.positions?.spread === 0 && (
          <span className="bm-view-said">
            Every node sits at one point in the file, so the map cannot tell them apart. The list
            below names them all.{' '}
          </span>
        )}
        {leftOutText(map)}
      </figcaption>
      <Legend
        map={map}
        values={values}
        colors={colors}
        present={present}
        sized={sized}
        emphasis={emphasis}
        setEmphasis={setEmphasis}
        marksNote={marksNote}
        scaleNote={scaleNote}
      />
      <p className="bm-hint">
        Drag to move the map. Hold Ctrl and scroll, or pinch, to zoom. With the map focused, the
        arrow keys move between {levelNoun(map)} and Enter opens one.
      </p>
      <PartList map={map} onChoose={(k) => choose(k)} />
    </figure>
  );
}

const count = (n: number, one: string) =>
  `${n.toLocaleString('en-GB')} ${n === 1 ? one : `${one}s`}`;
const SANS = '"Instrument Sans", system-ui, sans-serif';
const MONO = '"IBM Plex Mono", ui-monospace, monospace';

function disc(ctx: CanvasRenderingContext2D, x: number, y: number, r: number) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fill();
}
function ring(ctx: CanvasRenderingContext2D, x: number, y: number, r: number) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.stroke();
}
function diamond(ctx: CanvasRenderingContext2D, x: number, y: number, h: number) {
  ctx.beginPath();
  ctx.moveTo(x, y - h);
  ctx.lineTo(x + h, y);
  ctx.lineTo(x, y + h);
  ctx.lineTo(x - h, y);
  ctx.closePath();
  ctx.fill();
}

// A node's fill by its sign: an ink disc excites, a blue disc inhibits, a grey square is mixed, an
// open ring has no sign by the rule. A brain with no signs at all is drawn in grey discs.
function signFill(
  ctx: CanvasRenderingContext2D,
  c: ThemeColors,
  n: MapNode,
  x: number,
  y: number,
  r: number,
  signed: boolean,
) {
  if (!signed) {
    ctx.fillStyle = c.muted;
    disc(ctx, x, y, r);
    return;
  }
  if (n.sign === 'excitatory') {
    ctx.fillStyle = c.ink;
    disc(ctx, x, y, r);
  } else if (n.sign === 'inhibitory') {
    ctx.fillStyle = c.cobalt;
    disc(ctx, x, y, r);
  } else if (n.sign === 'mixed') {
    // A square in grey: its shape tells it from the signed discs at any size and in either theme.
    const h = r * 0.9;
    ctx.fillStyle = c.muted;
    ctx.fillRect(x - h, y - h, 2 * h, 2 * h);
  } else {
    ctx.fillStyle = c.canvas;
    disc(ctx, x, y, r);
    ctx.strokeStyle = c.muted;
    ctx.lineWidth = Math.min(1.2, Math.max(0.6, r * 0.35));
    ring(ctx, x, y, Math.max(0.6, r - 0.4));
  }
}

// The receiving end of a connection: an arrow excites, a bar inhibits, a small ring has no sign.
function ending(
  ctx: CanvasRenderingContext2D,
  p: {x: number; y: number},
  d: {x: number; y: number},
  sign: string,
  width: number,
) {
  const n = Math.hypot(d.x, d.y) || 1;
  const ux = d.x / n;
  const uy = d.y / n;
  const s = 4 + width;
  ctx.lineWidth = 1.6;
  ctx.setLineDash([]);
  if (sign === 'inhibitory') {
    ctx.beginPath();
    ctx.moveTo(p.x - uy * s, p.y + ux * s);
    ctx.lineTo(p.x + uy * s, p.y - ux * s);
    ctx.stroke();
  } else if (sign === 'unsigned') {
    ctx.beginPath();
    ctx.arc(p.x - ux * 3, p.y - uy * 3, 3, 0, Math.PI * 2);
    ctx.stroke();
  } else {
    ctx.beginPath();
    ctx.moveTo(p.x - ux * s - uy * s * 0.6, p.y - uy * s + ux * s * 0.6);
    ctx.lineTo(p.x, p.y);
    ctx.lineTo(p.x - ux * s + uy * s * 0.6, p.y - uy * s - ux * s * 0.6);
    ctx.stroke();
  }
}

// Mono text over up to two lines in a margin.
function wrapText(
  ctx: CanvasRenderingContext2D,
  text: string,
  x: number,
  y: number,
  room: number,
): number {
  const words = text.split(' ');
  const lines: string[] = [];
  let line = '';
  for (const word of words) {
    const next = line ? `${line} ${word}` : word;
    if (ctx.measureText(next).width > room && line) {
      lines.push(line);
      line = word;
    } else line = next;
  }
  if (line) lines.push(line);
  const shown = lines.slice(0, 2);
  ctx.textBaseline = 'middle';
  shown.forEach((l, i) => ctx.fillText(l, x, y + (i - (shown.length - 1) / 2) * 12));
  return y + ((shown.length - 1) / 2) * 12 + 5;
}

function Legend({
  map,
  values,
  colors,
  present,
  sized,
  emphasis,
  setEmphasis,
  marksNote,
  scaleNote,
}: {
  map: PartsMap;
  values: MapValues | null;
  colors: ThemeColors;
  present: {
    excitatory: boolean;
    inhibitory: boolean;
    mixed: boolean;
    unsigned: boolean;
    inhibitingEdges: boolean;
  };
  sized: 'neurons' | 'amount';
  emphasis: string | null;
  setEmphasis: (g: string | null) => void;
  marksNote?: ReactNode;
  scaleNote?: string;
}) {
  const words = map.words;
  const groups = map.groups.filter((g) => map.nodes.some((n) => n.group === g));
  const ramp = values ? [0, 0.2, 0.4, 0.6, 0.8, 1].map((t) => toneColor(t, colors)) : [];
  const diverging =
    values &&
    values.scale.centre !== undefined &&
    values.scale.centre !== null &&
    values.scale.low < values.scale.centre &&
    values.scale.centre < values.scale.high;
  return (
    <div className="bm-legend" aria-label="Key">
      <dl>
        <div>
          <dt>Size</dt>
          <dd>
            {sized === 'neurons'
              ? `Area follows the ${words.member}s in a node.`
              : `Area follows the ${words.amount} in and out.`}
          </dd>
        </div>
        <div>
          <dt>Fill</dt>
          <dd>
            {values ? (
              <span className="bm-ramp-row">
                <span className="bm-ramp" aria-hidden>
                  {diverging && (
                    <i style={{background: toneColor(-1, colors, values.scale.below)}} />
                  )}
                  {ramp.map((r) => (
                    <i key={r} style={{background: r}} />
                  ))}
                </span>
                {scaleNote ? (
                  <span>{scaleNote}</span>
                ) : (
                  <span>
                    {amountText(values.scale.low, !values.scale.whole)} to{' '}
                    {amountText(values.scale.high, !values.scale.whole)} {values.scale.label}
                    {values.scale.log ? ', on a log scale' : ''}
                    {diverging
                      ? `, ${values.scale.below === 'blue' ? 'blue' : 'grey'} below ${amountText(values.scale.centre!, !values.scale.whole)}`
                      : ''}
                    . An open ring has no value.
                  </span>
                )}
              </span>
            ) : !map.signed ? (
              <span>
                <Swatch kind="grey" /> Every node is grey. The data gives no signs.
              </span>
            ) : (
              <ul className="bm-signs">
                {present.excitatory && (
                  <li>
                    <Swatch kind="excitatory" /> {SIGN_WORDS.excitatory}
                  </li>
                )}
                {present.inhibitory && (
                  <li>
                    <Swatch kind="inhibitory" /> {SIGN_WORDS.inhibitory}
                  </li>
                )}
                {present.mixed && (
                  <li>
                    <Swatch kind="mixed" /> {SIGN_WORDS.mixed}
                  </li>
                )}
                {present.unsigned && (
                  <li>
                    <Swatch kind="unsigned" /> no sign by the rule
                  </li>
                )}
              </ul>
            )}
          </dd>
        </div>
        <div>
          <dt>Lines</dt>
          <dd>
            {map.direction === 'undirected'
              ? `Connections are drawn faintly, darker for more ${words.amount}. For the chosen or pointed ${words.part} they come forward.`
              : `Connections are drawn faintly, darker for more ${words.amount}. For the chosen or pointed ${words.part} they come forward, ink for what it sends and grey for what it receives, with an arrow where they excite${present.inhibitingEdges ? ', and dashed blue with a bar where they inhibit' : ''}.`}
          </dd>
        </div>
        <div>
          <dt>Marks</dt>
          <dd>
            {marksNote ?? (
              <>
                <span className="bm-chosen-dot" aria-hidden /> the {words.part} shown close up.{' '}
                <span className="bm-diamond" aria-hidden /> highlighted.
              </>
            )}
            {map.layout === 'measured positions'
              ? ' The grey ground is drawn around each side’s nodes. It is not the outline of a brain. Paler nodes lie further from you in this view.'
              : ''}
          </dd>
        </div>
        {groups.length > 1 && (
          <div>
            <dt>{words.group === 'group' ? 'Groups' : 'Super classes'}</dt>
            <dd>
              <ul className="bm-groups">
                {groups.map((g) => (
                  <li key={g}>
                    <button
                      type="button"
                      aria-pressed={emphasis === g}
                      onClick={() => setEmphasis(emphasis === g ? null : g)}
                      onMouseEnter={() => setEmphasis(g)}
                      onMouseLeave={() => setEmphasis(null)}
                    >
                      {groupLabel(g, words.group)}
                    </button>
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        )}
      </dl>
    </div>
  );
}

function Swatch({kind}: {kind: string}) {
  return <span className={`bm-swatch ${kind}`} aria-hidden />;
}

// Every node as a list, for screen readers and anyone who would rather read than point: by super
// class, each a button that opens its part. Built only when opened.
function PartList({map, onChoose}: {map: PartsMap; onChoose: (k: number) => void}) {
  const [open, setOpen] = useState(false);
  const byGroup = useMemo(() => {
    if (!open) return [];
    const out = new Map<string, number[]>();
    map.nodes.forEach((n, k) => {
      const list = out.get(n.group);
      if (list) list.push(k);
      else out.set(n.group, [k]);
    });
    return [...out.entries()];
  }, [map, open]);
  return (
    <details className="lab-numbers bm-list" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Every {levelNoun(map, false)} on the map, as a list</summary>
      {byGroup.map(([group, nodes]) => (
        <section key={group} aria-label={groupLabel(group, map.words.group)}>
          <h3 className="lab-kicker">{groupLabel(group, map.words.group)}</h3>
          <ul>
            {nodes.map((k) => {
              const n = map.nodes[k];
              return (
                <li key={n.key}>
                  <button type="button" className="text-button" onClick={() => onChoose(k)}>
                    {n.name}
                  </button>{' '}
                  <span className="bm-list-nums">
                    {n.neurons.toLocaleString('en-GB')} {map.words.member}
                    {n.neurons === 1 ? '' : 's'} · {amountText(n.amount_in, map.relative)} in ·{' '}
                    {amountText(n.amount_out, map.relative)} out
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </details>
  );
}
