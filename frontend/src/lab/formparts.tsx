import {useState} from 'react';
import {Plus, X} from 'lucide-react';
import type {Side} from './openloop';
import {CellTypeField, type Circuit} from './parts';

// Form pieces the experiment pages share: a list of cell types, and what a brain assumes.

export const SIDE_WORDS: Record<Side, string> = {both: 'Both', left: 'Left', right: 'Right'};

// A list of cell types as removable chips with a field to add one more.
export function TypeList({
  circuit,
  values,
  onChange,
  label,
  empty,
}: {
  circuit: string;
  values: string[];
  onChange: (values: string[]) => void;
  label: string;
  empty: string;
}) {
  const [draft, setDraft] = useState('');
  const add = () => {
    const name = draft.trim();
    if (name && !values.includes(name)) onChange([...values, name]);
    setDraft('');
  };
  return (
    <div className="type-list">
      {values.length ? (
        <ul className="type-chips" aria-label={label}>
          {values.map((v) => (
            <li key={v}>
              <span>{v}</span>
              <button
                type="button"
                aria-label={`Remove ${v}`}
                onClick={() => onChange(values.filter((x) => x !== v))}
              >
                <X size={12} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="lab-hint">{empty}</p>
      )}
      <div className="type-add">
        <CellTypeField
          circuit={circuit}
          value={draft}
          onChange={setDraft}
          label={`Add to ${label.toLowerCase()}`}
          hideLabel
          onEnter={add}
        />
        <button type="button" className="secondary-button" onClick={add} disabled={!draft.trim()}>
          <Plus size={13} aria-hidden /> Add
        </button>
      </div>
    </div>
  );
}

// What the page says about a brain's assumptions before anything runs: its body, its signs and its
// suggested parameters, each as a label and not as a warning.
export function BrainNotes({
  circuit,
  suggested: fromSuggested,
  others: chosen,
  bodyNote = 'A fly body exists, but this run leaves it out.',
}: {
  circuit: Circuit;
  suggested: boolean;
  others: string;
  bodyNote?: string;
}) {
  const suggested = circuit.suggested_parameters ?? null;
  const others = chosen || (fromSuggested && suggested?.other_transmitters) || 'excluded';
  const signs =
    circuit.sign_rule === 'none'
      ? others === 'excitatory'
        ? 'None in the data. Every synapse is assumed to excite.'
        : 'None in the data. Count unsigned synapses as excitatory, or nothing spreads.'
      : circuit.sign_rule === 'transmitter'
        ? 'From each neuron’s transmitter, by a fixed rule.'
        : circuit.sign_rule === 'source'
          ? 'As the data gives them.'
          : 'From predicted transmitters. Acetylcholine excites, GABA and glutamate inhibit.';
  return (
    <dl className="brain-notes">
      <div>
        <dt>Animal</dt>
        <dd>{circuit.species ?? 'Drosophila melanogaster, adult (FlyWire v783)'}</dd>
      </div>
      <div>
        <dt>Body</dt>
        <dd>
          {circuit.body === 'none' ? 'None. The run is open loop, with no behaviour.' : bodyNote}
        </dd>
      </div>
      <div>
        <dt>Signs</dt>
        <dd>
          <span className="lab-tag" data-kind="assumed">
            assumed
          </span>
          {signs}
        </dd>
      </div>
      {suggested && (
        <div>
          <dt>Suggested</dt>
          <dd>
            <span className="lab-tag" data-kind="engineered">
              engineered
            </span>
            {Object.entries(suggested)
              .map(([k, v]) => `${k} = ${String(v)}`)
              .join(', ')}
            . Starting values from its recipe, not fitted to data.
          </dd>
        </div>
      )}
    </dl>
  );
}
