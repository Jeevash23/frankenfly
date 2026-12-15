// The highlight: the parts (cell types, or regions) a reader has picked in one brain. It is kept
// per circuit in this browser's storage, so it follows the reader from page to page and survives a
// reload. Pure helpers first, then a small store that pages subscribe to (useHighlight.ts).

export const HIGHLIGHT_KEY = 'digitalfly.highlight';
export const MAX_PARTS = 500;
export const MAX_BRAINS = 40;
const PART_LENGTH = 120;

export type Highlights = Readonly<Record<string, readonly string[]>>;

const isPart = (p: unknown): p is string =>
  typeof p === 'string' && p.length > 0 && p.length <= PART_LENGTH;

// What storage holds, checked: anything malformed is dropped, never trusted.
export function parseHighlights(text: string | null | undefined): Highlights {
  if (!text) return {};
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return {};
  }
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return {};
  const out: Record<string, string[]> = {};
  for (const [circuit, parts] of Object.entries(raw).slice(-MAX_BRAINS)) {
    if (!/^[a-z0-9][a-z0-9._-]{0,63}$/.test(circuit) || !Array.isArray(parts)) continue;
    const kept = [...new Set(parts.filter(isPart))].slice(0, MAX_PARTS);
    if (kept.length) out[circuit] = kept;
  }
  return out;
}

export function toggledPart(list: readonly string[], part: string): string[] {
  return list.includes(part) ? list.filter((p) => p !== part) : addedParts(list, [part]);
}

export function addedParts(list: readonly string[], parts: readonly string[]): string[] {
  return [...new Set([...list, ...parts.filter(isPart)])].slice(0, MAX_PARTS);
}

export function removedParts(list: readonly string[], parts: readonly string[]): string[] {
  const gone = new Set(parts);
  return list.filter((p) => !gone.has(p));
}

// The highlights with one brain's parts replaced. The brain moves to the end (the most recent), an
// empty highlight is dropped, and only the last MAX_BRAINS brains are kept.
export function withHighlight(
  all: Highlights,
  circuit: string,
  parts: readonly string[],
): Highlights {
  const rest = Object.entries(all).filter(([c]) => c !== circuit);
  const next = parts.length ? [...rest, [circuit, [...parts]] as const] : rest;
  return Object.fromEntries(next.slice(-MAX_BRAINS));
}

// "AOTU025, AOTU019 and 3 more".
export function partsLine(parts: readonly string[], shown = 3): string {
  if (!parts.length) return 'nothing';
  if (parts.length <= shown + 1)
    return parts.length === 1
      ? parts[0]
      : `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}`;
  return `${parts.slice(0, shown).join(', ')} and ${parts.length - shown} more`;
}

// ---- The store ------------------------------------------------------------------------------------

const EMPTY: readonly string[] = Object.freeze([]);
let state: Highlights | null = null;
const listeners = new Set<() => void>();

function storage(): Storage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage;
  } catch {
    return null;
  }
}

function current(): Highlights {
  if (state === null) state = parseHighlights(storage()?.getItem(HIGHLIGHT_KEY));
  return state;
}

export function readHighlight(circuit: string | null | undefined): readonly string[] {
  if (!circuit) return EMPTY;
  return current()[circuit] ?? EMPTY;
}

export function writeHighlight(circuit: string, parts: readonly string[]) {
  state = withHighlight(current(), circuit, parts);
  try {
    storage()?.setItem(HIGHLIGHT_KEY, JSON.stringify(state));
  } catch {
    // Storage full or blocked: the highlight still holds for this visit.
  }
  for (const listener of listeners) listener();
}

export function subscribeHighlight(listener: () => void): () => void {
  listeners.add(listener);
  // Another tab of the app changed it.
  const changed = (e: StorageEvent) => {
    if (e.key !== HIGHLIGHT_KEY) return;
    state = parseHighlights(e.newValue);
    listener();
  };
  if (typeof window !== 'undefined') window.addEventListener('storage', changed);
  return () => {
    listeners.delete(listener);
    if (typeof window !== 'undefined') window.removeEventListener('storage', changed);
  };
}
