// The small experiment on the front page: a short pathway in a brain that is on this computer, one
// cell type of it silenced at a time, and the model's own answer. Each pathway is one the docs
// walk through, so its first answer says something; nothing here is computed in the page.
import type {ConnectomeSettings, OpenLoopRequest} from '../api.gen.ts';

export type Choice = {type: string; label: string; note: string};
export type Pathway = {
  key: string;
  circuit: string;
  name: string;
  input: {types: string[]; label: string; value: number};
  target: {type: string; label: string; note: string};
  choices: Choice[];
  suggested: boolean;
  parameters?: ConnectomeSettings;
  // The explorer's settings that match the model, for the drawing's connection counts.
  threshold: number;
  others: 'excluded' | 'excitatory';
  assumptions: {kind: 'assumed' | 'engineered' | 'data-derived'; text: string}[];
};

const LC10 = ['LC10a', 'LC10b', 'LC10c', 'LC10d', 'LC10e', 'LC10f'];

export const PATHWAYS: readonly Pathway[] = [
  {
    key: 'fly',
    circuit: 'fafb783-dna02',
    name: 'Adult fly',
    input: {types: LC10, label: 'LC10', value: 0.5},
    target: {type: 'DNa02', label: 'DNa02', note: 'a descending neuron that steers'},
    choices: [
      {type: 'AOTU025', label: 'AOTU025', note: 'acetylcholine'},
      {type: 'AOTU019', label: 'AOTU019', note: 'GABA'},
      {type: 'CB0359', label: 'CB0359', note: 'acetylcholine'},
      {type: 'PS049', label: 'PS049', note: 'GABA, its largest input'},
    ],
    suggested: false,
    threshold: 5,
    others: 'excluded',
    assumptions: [
      {
        kind: 'data-derived',
        text: 'Wiring from FlyWire v783, a 3,000-neuron circuit around DNa02.',
      },
      {kind: 'assumed', text: 'Signs come from predicted transmitters.'},
      {kind: 'engineered', text: 'Rate dynamics, and the six LC10 visual types driven at 0.5.'},
    ],
  },
  {
    key: 'larva',
    circuit: 'larva-winding2023',
    name: 'Larva',
    input: {types: ['sensory / olfactory'], label: 'Smell', value: 0.5},
    target: {type: 'MBON / MBON-e1', label: 'MBON-e1', note: 'a mushroom-body output neuron'},
    choices: [
      {type: 'KC', label: 'Kenyon cells', note: 'the mushroom body'},
      {type: 'LN', label: 'Local neurons', note: 'unspecified'},
      {
        type: 'PN / 22c PN / uPN / olfactory 2nd_order PN',
        label: 'PN 22c',
        note: 'one projection neuron',
      },
      {type: 'LN / APL', label: 'APL', note: 'one large local neuron'},
    ],
    suggested: true,
    parameters: {synapse_threshold: 1, global_gain: 0.002},
    threshold: 1,
    others: 'excitatory',
    assumptions: [
      {kind: 'data-derived', text: 'Wiring from Winding et al. 2023, every synapse of the brain.'},
      {kind: 'assumed', text: 'The data has no signs, so every synapse is assumed to excite.'},
      {
        kind: 'engineered',
        text: 'Rate dynamics at gain 0.002, and the olfactory neurons driven at 0.5.',
      },
    ],
  },
];

// The pathways whose brain is on this computer, in the order above.
export const availablePathways = (circuits: string[]) =>
  PATHWAYS.filter((p) => circuits.includes(p.circuit));

export function pokeRequest(pathway: Pathway, silenced: string): OpenLoopRequest {
  return {
    circuit: pathway.circuit,
    suggested: pathway.suggested,
    ...(pathway.parameters ? {parameters: pathway.parameters} : {}),
    drive: pathway.input.types.map((cell_type) => ({
      cell_type,
      side: 'both',
      value: pathway.input.value,
    })),
    manipulations: [{name: silenced, mode: 'silence'}],
    measure: [pathway.target.type, silenced],
  };
}

// The answer in a sentence: "DNa02 fell by 77%, from 0.178 to 0.042."
export function pokeSentence(
  target: string,
  before: number,
  after: number,
  format: (v: number) => string,
): string {
  if (Math.abs(before) < 1e-12)
    return Math.abs(after) < 1e-12
      ? `${target} stayed silent.`
      : `${target} rose from nothing to ${format(after)}.`;
  const share = (after - before) / Math.abs(before);
  const p = Math.round(Math.abs(share) * 100);
  if (p === 0) return `${target} hardly moved, ${format(before)} to ${format(after)}.`;
  return `${target} ${share < 0 ? 'fell' : 'rose'} by ${p}%, from ${format(before)} to ${format(after)}.`;
}

// Edge widths from synapse counts: thin for a handful, never wider than 5 px.
export const edgeWidth = (synapses: number) =>
  synapses > 0 ? Math.min(5, 0.8 + Math.log10(synapses) * 1.2) : 1;
