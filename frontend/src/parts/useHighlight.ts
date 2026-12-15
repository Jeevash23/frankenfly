import {useCallback, useEffect, useMemo, useState, useSyncExternalStore} from 'react';
import type {PartSet, PartSetList} from '../api.gen';
import {request} from '../api';
import {
  addedParts,
  readHighlight,
  removedParts,
  subscribeHighlight,
  toggledPart,
  writeHighlight,
} from './highlight';

export type Highlight = {
  parts: readonly string[];
  has: (part: string) => boolean;
  toggle: (part: string) => void;
  add: (parts: readonly string[]) => void;
  remove: (parts: readonly string[]) => void;
  replace: (parts: readonly string[]) => void;
};

// One brain's highlight, shared by every page that shows it and kept across reloads.
export function useHighlight(circuit: string | null | undefined): Highlight {
  const parts = useSyncExternalStore(subscribeHighlight, () => readHighlight(circuit));
  const set = useMemo(() => new Set(parts), [parts]);
  const change = useCallback(
    (next: (list: readonly string[]) => readonly string[]) => {
      if (circuit) writeHighlight(circuit, next(readHighlight(circuit)));
    },
    [circuit],
  );
  return useMemo(
    () => ({
      parts,
      has: (part: string) => set.has(part),
      toggle: (part: string) => change((list) => toggledPart(list, part)),
      add: (more: readonly string[]) => change((list) => addedParts(list, more)),
      remove: (less: readonly string[]) => change((list) => removedParts(list, less)),
      replace: (next: readonly string[]) => change(() => next),
    }),
    [parts, set, change],
  );
}

// Saved sets change in one place (the Parts page) and are read in others (the forms, the
// palette): a counter they all follow.
let setsVersion = 0;
const setsListeners = new Set<() => void>();
export function setsChanged() {
  setsVersion++;
  for (const listener of setsListeners) listener();
}
const subscribeSets = (listener: () => void) => {
  setsListeners.add(listener);
  return () => setsListeners.delete(listener);
};

// The saved sets of one brain (or of every brain, with null), read again whenever one changes.
export function useSets(circuit: string | null | undefined, all = false) {
  const version = useSyncExternalStore(subscribeSets, () => setsVersion);
  const [sets, setSets] = useState<PartSet[] | null>(null);
  const [writable, setWritable] = useState(true);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!circuit && !all) {
      setSets([]);
      return;
    }
    let cancelled = false;
    const query = circuit ? `?${new URLSearchParams({circuit})}` : '';
    void request<PartSetList>('GET', `/api/sets${query}`).then((r) => {
      if (cancelled) return;
      if (r.ok) {
        setSets(r.data.sets);
        setWritable(r.data.writable);
        setError('');
      } else {
        setSets([]);
        setError(r.error);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [circuit, all, version]);
  return {sets, writable, error};
}
