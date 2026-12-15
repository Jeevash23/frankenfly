// Pure helpers for Edit a brain: the operations as the page holds them, the address that keeps
// them, their sentences before the server answers, the drawing's lines and the comparison of a
// brain with its edit. The tests check them directly.
import type {Add, Cut, EditCloseUp, EditPartner, Remove, Scale, SetSign} from '../api.gen.ts';

export type Operation = Cut | Scale | Remove | SetSign | Add;
export type OpKind = Operation['op'];
export type Side = 'both' | 'left' | 'right';
export type Pairs = 'all' | 'same-side' | 'crossing';
export type PartsChoice = {types: string[]; side: Side; set?: {id: string; name: string} | null};

export const OP_WORDS: Record<OpKind, string> = {
  cut: 'Cut',
  scale: 'Scale',
  remove: 'Remove',
  sign: 'Set a sign',
  add: 'Add',
};

// What each operation does, in a line under its name in the composer.
export const OP_HINTS: Record<OpKind, string> = {
  cut: 'Remove every connection from one set of parts onto another.',
  scale: 'Multiply those connections. Synapse counts round to whole numbers and keep at least one.',
  remove: 'Remove the neurons of a part, or of one side of it, with all their connections.',
  sign: 'Make a part excitatory or inhibitory, or give it no sign.',
  add: 'Invent connections where the data has none. The least defensible edit, and labelled so.',
};

export const PAIR_WORDS: Record<Pairs, string> = {
  all: 'Every pair',
  'same-side': 'Same side only',
  crossing: 'Crossing only',
};

// A part list as the request names it: saved sets by id, cell types by name.
export function partsRequest(choice: PartsChoice): {types: string[]; side: Side; set?: string} {
  return {
    types: choice.types,
    side: choice.side,
    ...(choice.set ? {set: choice.set.id} : {}),
  };
}

const named = (p: {types?: string[]; side?: Side; set?: string | null}, sets: SetNames = {}) => {
  const names = [...(p.set ? [sets[p.set] ?? 'a saved set'] : []), ...(p.types ?? [])];
  const text =
    names.length > 3
      ? `${names.slice(0, 2).join(', ')} and ${names.length - 2} more`
      : names.join(', ');
  return (text || 'nothing yet') + (p.side && p.side !== 'both' ? ` (${p.side})` : '');
};
export type SetNames = Record<string, string>;

// An operation in a sentence, before the server has measured what it does.
export function opSentence(op: Operation, sets: SetNames = {}): string {
  const pairs = (p?: Pairs) =>
    p === 'same-side' ? ' on the same side' : p === 'crossing' ? ' crossing the midline' : '';
  switch (op.op) {
    case 'cut':
      return `Cut ${named(op.pre, sets)} onto ${named(op.post, sets)}${pairs(op.pairs)}.`;
    case 'scale':
      return `Scale ${named(op.pre, sets)} onto ${named(op.post, sets)}${pairs(op.pairs)} by ${op.factor}.`;
    case 'remove':
      return `Remove ${named(op.parts, sets)}.`;
    case 'sign':
      return `Set ${named(op.parts, sets)} to ${op.sign === 'unknown' ? 'no sign' : op.sign}.`;
    case 'add':
      return `Add ${op.amount} each from ${named(op.pre, sets)} onto ${named(op.post, sets)}${pairs(op.pairs)}. Invented.`;
  }
}

// Every part an operation names, receivers first, so the close-up opens on what the edit changes.
export function opParts(op: Operation): string[] {
  if ('parts' in op) return op.parts.types ?? [];
  return [...(op.post.types ?? []), ...(op.pre.types ?? [])];
}

// The parts a list of operations touches, in order, each once.
export function touchedParts(ops: Operation[]): string[] {
  return [...new Set(ops.flatMap(opParts))];
}

// The operations travel in the address, so an edit can be linked to before it is saved.
export function writeOps(ops: Operation[]): string {
  return JSON.stringify(ops);
}

const KINDS = new Set(['cut', 'scale', 'remove', 'sign', 'add']);
export function readOps(text: string | null): Operation[] {
  if (!text) return [];
  try {
    const value = JSON.parse(text);
    if (!Array.isArray(value)) return [];
    return value
      .filter((o) => o && typeof o === 'object' && KINDS.has(o.op))
      .slice(0, 50) as Operation[];
  } catch {
    return [];
  }
}

// Moves an operation one place up or down: order matters, since each one sees the brain the ones
// before it left.
export function moved<T>(list: T[], index: number, by: -1 | 1): T[] {
  const to = index + by;
  if (to < 0 || to >= list.length) return list;
  const next = [...list];
  [next[index], next[to]] = [next[to], next[index]];
  return next;
}

// The name a saved edit takes, from the reader's words: lower case, digits, - and _ only.
export function slug(text: string): string {
  return text
    .toLowerCase()
    .replace(/^edit-/, '')
    .replace(/[^a-z0-9_-]+/g, '-')
    .replace(/-+/g, '-')
    .replace(/^[-_]+|[-_]+$/g, '')
    .slice(0, 58);
}

// What changed on a line of the close-up, which the drawing marks in red.
export type LineChange = 'cut' | 'scaled' | 'added' | 'resigned' | 'removed' | 'same';
export function lineChange(p: EditPartner): LineChange {
  if (p.removed) return 'removed';
  if (p.before > 0 && p.after === 0) return 'cut';
  if (p.before === 0 && p.after > 0) return 'added';
  if (p.before !== p.after) return 'scaled';
  if (p.sign_before !== p.sign_after) return 'resigned';
  return 'same';
}

// The partners a close-up draws: those that changed always, then the strongest, up to `room`.
export function shownPartners(list: EditPartner[], room: number): EditPartner[] {
  const changed = list.filter((p) => lineChange(p) !== 'same');
  const rest = list.filter((p) => lineChange(p) === 'same');
  return [...changed, ...rest].slice(0, room).sort((a, b) => {
    const order = list.indexOf(a) - list.indexOf(b);
    return order;
  });
}

// "731 → 0", "684 → 344", "+20".
export function changeText(p: EditPartner, amount: (v: number) => string): string {
  const kind = lineChange(p);
  if (kind === 'added') return `+${amount(p.after)}`;
  if (kind === 'same' || kind === 'resigned') return amount(p.after);
  return `${amount(p.before)} → ${amount(p.after)}`;
}

export function closeUpChanged(c: EditCloseUp): boolean {
  return (
    c.removed ||
    c.resigned ||
    c.self_before !== c.self_after ||
    [...c.inputs, ...c.outputs].some((p) => lineChange(p) !== 'same')
  );
}

// ---- The question: one open-loop experiment on the brain and on its edit -------------------------

export type CompareRow = {
  cell_type: string;
  parent: number | null;
  edit: number | null;
  difference: number | null;
  // The part is gone from the edit, or was never in the parent.
  missing: 'parent' | 'edit' | null;
};

type Row = {cell_type: string; baseline: number};

// The two answers side by side, in the order of the measured list (or by the size of the
// difference), with a part missing from one brain said rather than drawn as zero.
export function compareRows(parent: Row[], edit: Row[], order: string[] = []): CompareRow[] {
  const a = new Map(parent.map((r) => [r.cell_type, r.baseline]));
  const b = new Map(edit.map((r) => [r.cell_type, r.baseline]));
  const names = order.length ? order : [...new Set([...a.keys(), ...b.keys()])];
  const rows = names
    .filter((n) => a.has(n) || b.has(n))
    .map((n) => {
      const x = a.get(n) ?? null;
      const y = b.get(n) ?? null;
      return {
        cell_type: n,
        parent: x,
        edit: y,
        difference: x !== null && y !== null ? y - x : null,
        missing: x === null ? ('parent' as const) : y === null ? ('edit' as const) : null,
      };
    });
  if (!order.length)
    rows.sort((p, q) => Math.abs(q.difference ?? Infinity) - Math.abs(p.difference ?? Infinity));
  return rows;
}

// A difference is drawn only above floating-point noise: SAME of the larger value, and at least
// FLOOR in absolute terms (activities are rates between 0 and 1).
export const SAME = 1e-9;
export const FLOOR = 1e-12;
export function differs(row: CompareRow): boolean {
  if (row.difference === null) return row.missing !== null;
  const scale = Math.max(Math.abs(row.parent ?? 0), Math.abs(row.edit ?? 0));
  return Math.abs(row.difference) > Math.max(SAME * scale, FLOOR);
}

export function signedText(value: number | null, digits = 4): string {
  if (value === null || !Number.isFinite(value)) return '—';
  if (value === 0) return '0';
  const text = Math.abs(value) < 10 ** -digits ? value.toExponential(1) : value.toFixed(digits);
  return value > 0 ? `+${text}` : text.replace('-', '−');
}
