// The animals whose wiring is on this computer, as plates from a natural history book. They follow
// the circuit list by species, so a newly imported animal appears by itself.
import {animalKey, roman, splitSpecies} from '../lab/lab.ts';

export type CircuitEntry = {
  name: string;
  title?: string | null;
  neurons?: number | null;
  connections?: number | null;
  cell_types?: number | null;
  license?: string | null;
  species?: string | null;
  body?: string | null;
  dataset?: string | null;
  sign_rule?: string | null;
  // Region-level circuits (format 4) say that their weights are relative, not synapse counts.
  weights?: {unit?: string | null} | null;
  committed?: boolean;
  error?: string;
  // An edited brain (a what-if) and a shuffled-wiring draw are copies, never another measured animal.
  edited?: {parent?: string | null} | null;
  null_draw?: {parent?: string | null} | null;
};

// A committed recipe that is not imported yet, so its animal can be shown as still to come.
export type RecipeEntry = {
  name: string;
  circuit: string | null;
  species?: string | null;
  imported?: boolean;
  dataset?: string | null;
  license?: string | null;
  title?: string | null;
};

export type Plate = {
  key: string;
  numeral: string;
  latin: string;
  detail: string;
  name: string;
  present: boolean;
  circuits: number;
  // The largest circuit of the animal, whose numbers the plate shows.
  circuit: string | null;
  neurons: number;
  connections: number;
  cellTypes: number;
  // Its nodes are brain regions and its weights relative, so the plate counts regions, not neurons.
  regions: boolean;
  body: boolean;
  note: string;
  source: string;
  // The recipe that imports it, when it is not here yet.
  recipe: string | null;
};

// What the book says about the animals it knows; any other animal is described from its file.
const KNOWN: Record<string, {latin: string; detail: string; name: string; source?: string}> = {
  fly: {
    latin: 'Drosophila melanogaster',
    detail: 'adult female',
    name: 'The adult fly',
    source: 'FlyWire FAFB v783 · CC BY-NC 4.0',
  },
  larva: {latin: 'Drosophila melanogaster', detail: 'first-instar larva', name: 'The larva'},
  worm: {latin: 'Caenorhabditis elegans', detail: 'hermaphrodite', name: 'The worm'},
  human: {
    latin: 'Homo sapiens',
    detail: 'adult cortex, by region',
    name: 'The human cortex',
    source: 'Shafiei et al. 2020 · CC BY 4.0',
  },
};
const ORDER = ['fly', 'larva', 'worm', 'human'];

const LARVA_RECIPE = 'larva-winding2023';

// "Winding et al. 2023 · CC BY 4.0", from the dataset's citation in brackets and the licence.
export function sourceLine(
  dataset: string | null | undefined,
  license: string | null | undefined,
): string {
  const cited = dataset?.match(/\(([^()]*\d{4}[^()]*)\)/)?.[1] ?? dataset ?? '';
  const licence =
    license?.match(/^CC[^:(]*?\d\.\d/)?.[0] ?? license?.split(/[:(]/)[0]?.trim() ?? '';
  return [cited, licence].filter(Boolean).join(' · ');
}

function note(
  key: string,
  body: boolean,
  signRule: string | null | undefined,
  regions = false,
): string {
  if (body) return 'It has a body. As DigitalFly it walks, turns and sees in the Workbench.';
  if (regions)
    return 'No body. Its nodes are brain regions and its weights are fibre densities, not synapse counts. They carry no signs, so every connection is assumed to excite. It runs in open-loop experiments and the explorer.';
  const signs =
    signRule === 'none'
      ? ' Its wiring carries no signs, so every synapse is assumed to excite.'
      : signRule === 'transmitter'
        ? ' Its signs are assumed from each neuron’s transmitter.'
        : signRule === 'source'
          ? ' Its signs come with the data.'
          : key === 'larva'
            ? ' Its wiring carries no signs, so every synapse is assumed to excite.'
            : '';
  return `No body yet. It runs in open-loop experiments and the explorer.${signs}`;
}

// Measured wiring only: an edited brain or a shuffled-wiring draw is never an animal's plate or
// counted as another wiring diagram.
export const measured = (c: CircuitEntry) => !c.edited && !c.null_draw;

export function plates(circuits: CircuitEntry[], recipes: RecipeEntry[] = []): Plate[] {
  const usable = circuits.filter((c) => !c.error && c.neurons && measured(c));
  const groups = new Map<string, CircuitEntry[]>();
  for (const c of usable) {
    const key = animalKey(c.species);
    groups.set(key, [...(groups.get(key) ?? []), c]);
  }
  const plates: Plate[] = [];
  const add = (key: string, members: CircuitEntry[], recipe: RecipeEntry | null) => {
    const largest = members.reduce<CircuitEntry | null>(
      // The largest; of equal ones the plainest name (the recipe's own circuit, not a variant).
      (best, c) =>
        !best ||
        (c.neurons ?? 0) > (best.neurons ?? 0) ||
        ((c.neurons ?? 0) === (best.neurons ?? 0) && c.name.length < best.name.length)
          ? c
          : best,
      null,
    );
    const known = KNOWN[key];
    const species = largest?.species ?? recipe?.species ?? null;
    const [latin, detail] = known ? [known.latin, known.detail] : splitSpecies(species ?? key);
    const body = key === 'fly' || members.some((c) => c.body && c.body !== 'none');
    const regions = largest?.weights?.unit === 'relative';
    plates.push({
      key,
      numeral: '',
      latin,
      detail,
      name: known?.name ?? latin,
      present: members.length > 0,
      circuits: members.length,
      circuit: largest?.name ?? null,
      neurons: largest?.neurons ?? 0,
      connections: largest?.connections ?? 0,
      cellTypes: largest?.cell_types ?? 0,
      regions,
      body,
      note: note(key, body, largest?.sign_rule, regions),
      source:
        known?.source ??
        (sourceLine(largest?.dataset ?? recipe?.dataset, largest?.license ?? recipe?.license) ||
          (key === 'larva' ? 'Winding et al. 2023 · CC BY 4.0' : '')),
      recipe: members.length ? null : (recipe?.name ?? null),
    });
  };
  // The fly is always shown, and so is the larva, whose recipe comes with the app.
  const missing = recipes.filter(
    (r) => !r.imported && !(r.circuit && usable.some((c) => c.name === r.circuit)),
  );
  const keys = [
    ...new Set([
      ...ORDER.slice(0, 2),
      ...groups.keys(),
      ...missing.map((r) => animalKey(r.species)),
    ]),
  ];
  keys.sort((a, b) => {
    const ia = ORDER.indexOf(a);
    const ib = ORDER.indexOf(b);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b);
  });
  for (const key of keys) {
    const members = groups.get(key) ?? [];
    const recipe =
      missing.find((r) => animalKey(r.species) === key) ??
      (key === 'larva' && !members.length ? {name: LARVA_RECIPE, circuit: LARVA_RECIPE} : null);
    add(key, members, recipe);
  }
  return plates.map((p, i) => ({...p, numeral: roman(i + 1)}));
}

const WORDS = [
  'no',
  'one',
  'two',
  'three',
  'four',
  'five',
  'six',
  'seven',
  'eight',
  'nine',
  'ten',
  'eleven',
  'twelve',
];
// Small counts are written out, as in a book.
export const inWords = (n: number) => WORDS[n] ?? n.toLocaleString('en-GB');

// "Two animals, six wiring diagrams."
export function platesHeading(shown: Plate[]): string {
  const animals = shown.filter((p) => p.present).length;
  const diagrams = shown.reduce((sum, p) => sum + p.circuits, 0);
  const lead =
    animals === 0
      ? 'No animals yet'
      : `${inWords(animals)} ${animals === 1 ? 'animal' : 'animals'}`;
  return `${lead.charAt(0).toUpperCase()}${lead.slice(1)}, ${inWords(diagrams)} wiring ${diagrams === 1 ? 'diagram' : 'diagrams'}.`;
}
