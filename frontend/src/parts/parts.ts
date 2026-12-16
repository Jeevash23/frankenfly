// Pure helpers for the Parts page and the sets: what the matrix draws, how amounts read, where the
// close-up puts its partners, and what a saved set expands to. The tests check them directly.
import type {PartSet} from '../api.gen.ts';

export type Sign = 'excitatory' | 'inhibitory' | 'unsigned' | 'mixed';

// The sign a connection between two parts carries: the sign of at least two thirds of its amount,
// else mixed. Unsigned means the circuit's rule gives it no sign.
export function cellSign(excitatory: number, inhibitory: number, unsigned: number): Sign {
  const total = excitatory + inhibitory + unsigned;
  if (!(total > 0)) return 'unsigned';
  if (excitatory >= (2 / 3) * total) return 'excitatory';
  if (inhibitory >= (2 / 3) * total) return 'inhibitory';
  if (unsigned >= (2 / 3) * total) return 'unsigned';
  return 'mixed';
}

// How a cell is split by sign, as shares of its height from the top: excitatory, then no sign,
// then inhibitory at the foot. A cell with no signed part at all is drawn as a dot instead.
export function composition(
  excitatory: number,
  inhibitory: number,
  unsigned: number,
): {excitatory: number; unsigned: number; inhibitory: number; dot: boolean} {
  const total = excitatory + inhibitory + unsigned;
  if (!(total > 0)) return {excitatory: 0, unsigned: 1, inhibitory: 0, dot: true};
  return {
    excitatory: excitatory / total,
    unsigned: unsigned / total,
    inhibitory: inhibitory / total,
    dot: excitatory === 0 && inhibitory === 0,
  };
}

export const SIGN_WORDS: Record<Sign, string> = {
  excitatory: 'excitatory',
  inhibitory: 'inhibitory',
  unsigned: 'no sign',
  mixed: 'mixed',
};
export const SIGN_GLYPH: Record<Sign, string> = {
  excitatory: '+',
  inhibitory: '−',
  unsigned: '·',
  mixed: '±',
};

// How dark a cell is: from 0.14 for the smallest amount to 1 for the largest, on a log scale, since
// amounts between parts span several orders of magnitude.
export function tone(value: number, smallest: number, largest: number): number {
  if (!(value > 0) || !(largest > 0)) return 0;
  const lo = Math.log(Math.max(smallest, largest * 1e-9));
  const hi = Math.log(largest);
  if (hi - lo < 1e-12) return 1;
  const t = (Math.log(value) - lo) / (hi - lo);
  return 0.14 + 0.86 * Math.min(1, Math.max(0, t));
}

const SUPERSCRIPT: Record<string, string> = {
  '-': '⁻',
  '0': '⁰',
  '1': '¹',
  '2': '²',
  '3': '³',
  '4': '⁴',
  '5': '⁵',
  '6': '⁶',
  '7': '⁷',
  '8': '⁸',
  '9': '⁹',
};

// Synapses as whole numbers ("12,345"); relative weights with three significant figures, and very
// small or large ones as "4.00×10⁻⁸".
export function amountText(value: number, relative: boolean): string {
  if (!Number.isFinite(value)) return '—';
  if (value < 0) return `−${amountText(-value, relative)}`; // a minus sign, not a hyphen
  if (!relative) return Math.round(value).toLocaleString('en-GB');
  if (value === 0) return '0';
  const a = Math.abs(value);
  if (a >= 1000 || a < 1e-3) {
    const [mantissa, exponent] = value.toExponential(2).split('e');
    const power = String(Number(exponent))
      .split('')
      .map((c) => SUPERSCRIPT[c] ?? c)
      .join('');
    return `${mantissa}×10${power}`;
  }
  return value.toPrecision(3);
}

// "55%", "<1%".
export function shareText(share: number): string {
  if (!Number.isFinite(share) || share <= 0) return '0%';
  const p = Math.round(share * 100);
  return p === 0 ? '<1%' : `${p}%`;
}

// A super class as a reader sees it, in sentence case: "Central brain intrinsic", or a word for
// none. Names that carry capitals of their own ("PN", "DN-VNC") keep them.
export function groupLabel(name: string, group = 'super class'): string {
  if (!name) return `No ${group} given`;
  const words = name.replace(/_/g, ' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
}

// Runs of the same group along an axis, for the group labels and the rules between them.
export function groupRuns(
  axis: {group: string}[],
): {group: string; start: number; count: number}[] {
  const runs: {group: string; start: number; count: number}[] = [];
  axis.forEach((item, i) => {
    const last = runs[runs.length - 1];
    if (last && last.group === item.group) last.count++;
    else runs.push({group: item.group, start: i, count: 1});
  });
  return runs;
}

// Places along a line for n marks, evenly, inside a margin.
export function spread(n: number, width: number, margin = 40): number[] {
  if (n <= 0) return [];
  if (n === 1) return [width / 2];
  const step = (width - 2 * margin) / (n - 1);
  return Array.from({length: n}, (_, i) => margin + i * step);
}

// Line width for a connection, from 1 to 9 px by the square root of its share of the largest.
export function strokeFor(amount: number, largest: number): number {
  if (!(amount > 0) || !(largest > 0)) return 1;
  return 1 + 8 * Math.sqrt(Math.min(1, amount / largest));
}

// ---- The page's address ---------------------------------------------------------------------------

export type PartsView = {
  circuit: string | null;
  part: string | null;
  // The groups whose cell types the matrix shows: rows send, columns receive. Empty means every
  // group. Only read at the cell-type level.
  rows: string[];
  columns: string[];
  level: 'super_class' | 'cell_type';
  // Whether the address chose the level; if not, the page picks one for the brain.
  explicit: boolean;
  // The view of the whole brain: its map, or the grid of who connects to whom. An address that
  // names the grid's level or groups opens the grid.
  view: 'map' | 'grid';
  // The map's level: auto picks one for the brain's size.
  map: MapLevel;
};

export type MapLevel = 'auto' | 'neuron' | 'cell_type' | 'class';
const MAP_LEVELS: readonly string[] = ['auto', 'neuron', 'cell_type', 'class'];

// In the address, groups are joined by "|", and "*" means every group (an empty name is a real
// group in some brains: the neurons the data gives no class).
const ALL = '*';

export function readView(params: URLSearchParams): PartsView {
  const list = (key: string): string[] => {
    const value = params.get(key);
    if (value === null || value === ALL) return [];
    return value
      .split('|')
      .map((s) => s.trim())
      .slice(0, 60);
  };
  const rows = list('rows');
  const level = params.get('level');
  const explicit = level === 'cell_type' || level === 'super_class' || params.has('rows');
  const view = params.get('view');
  const map = params.get('map') ?? 'auto';
  return {
    circuit: params.get('circuit') || null,
    part: params.get('part') || null,
    rows,
    columns: params.has('columns') ? list('columns') : rows,
    level:
      level === 'cell_type' || (level !== 'super_class' && params.has('rows'))
        ? 'cell_type'
        : 'super_class',
    explicit,
    view: view === 'grid' || view === 'map' ? view : explicit ? 'grid' : 'map',
    map: (MAP_LEVELS.includes(map) ? map : 'auto') as MapLevel,
  };
}

export function viewParams(view: PartsView): Record<string, string> {
  const out: Record<string, string> = {};
  if (view.circuit) out.circuit = view.circuit;
  if (view.part) out.part = view.part;
  if (view.explicit) out.level = view.level;
  if (view.level === 'cell_type') {
    if (view.rows.length) out.rows = view.rows.join('|');
    if (view.columns.join('|') !== view.rows.join('|'))
      out.columns = view.columns.length ? view.columns.join('|') : ALL;
  }
  // The view is written only when the rest of the address would open the other one.
  if (view.view !== (view.explicit ? 'grid' : 'map')) out.view = view.view;
  if (view.map !== 'auto') out.map = view.map;
  return out;
}

// The map's request. A level too large for the brain falls back to the automatic one, which the
// answer says, so that an old or hand-made link never ends at a refusal.
export function mapQuery(circuit: string, level: MapLevel): string {
  return new URLSearchParams({circuit, level, fallback: 'true'}).toString();
}

export function matrixQuery(circuit: string, view: PartsView, limit: number): string {
  const q = new URLSearchParams({circuit, level: view.level, limit: String(limit)});
  if (view.level === 'cell_type') {
    for (const r of view.rows) q.append('rows', r);
    for (const c of view.columns) q.append('columns', c);
    if (view.part) q.set('focus', view.part);
  }
  return q.toString();
}

// ---- Saved sets -----------------------------------------------------------------------------------

// The parts a set gives an experiment: those its circuit still has.
export function setParts(set: Pick<PartSet, 'parts' | 'status'>): {
  parts: string[];
  missing: string[];
} {
  const missing = new Set(set.status.missing);
  return {
    parts: set.parts.filter((p) => !missing.has(p)),
    missing: set.parts.filter((p) => missing.has(p)),
  };
}

// "Mushroom body outputs · 12 parts, 2 no longer in the brain".
export function setLabel(set: Pick<PartSet, 'name' | 'parts' | 'status'>): string {
  const {parts, missing} = setParts(set);
  const n = `${parts.length} ${parts.length === 1 ? 'part' : 'parts'}`;
  return `${set.name} · ${n}${missing.length ? `, ${missing.length} no longer in the brain` : ''}`;
}

// What stops a name from being saved, in a sentence (the server checks again).
export function setNameProblem(
  name: string,
  sets: Pick<PartSet, 'id' | 'name'>[],
  except: string | null = null,
): string | null {
  const tidy = name.split(/\s+/).filter(Boolean).join(' ');
  if (!tidy) return 'Give the set a name.';
  if (tidy.length > 60) return 'A name is at most 60 characters.';
  // eslint-disable-next-line no-control-regex
  if (/[\x00-\x1f\x7f/\\<>]/.test(tidy)) return 'A name cannot hold slashes or angle brackets.';
  if (sets.some((s) => s.id !== except && s.name.toLowerCase() === tidy.toLowerCase()))
    return 'This brain already has a set of that name.';
  return null;
}
