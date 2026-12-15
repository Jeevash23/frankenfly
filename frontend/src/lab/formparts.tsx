import {useState} from 'react';
import {Plus, X} from 'lucide-react';
import type {Side} from './openloop';
import {CellTypeField, type Circuit} from './parts';
import {SetChooser} from '../parts/SetChooser';
import {HighlightMark} from '../parts/Mark';
import {useHighlight} from '../parts/useHighlight';

// What the set chooser beside a list is called, from the list's own name.
const SET_VERBS: [RegExp, string][] = [
  [/^silenced/i, 'Silence a set'],
  [/^(measured|scored)/i, 'Measure a set'],
  [/^target/i, 'Target a set'],
];
// Requests name at most 64 cell types in a list.
const LIST_LIMIT = 64;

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
  const highlight = useHighlight(circuit);
  const verb = SET_VERBS.find(([pattern]) => pattern.test(label))?.[1] ?? 'Add a set';
  const addSet = (parts: string[], name: string) => {
    const fresh = parts.filter((p) => !values.includes(p));
    const fit = fresh.slice(0, Math.max(0, LIST_LIMIT - values.length));
    onChange([...values, ...fit]);
    if (fit.length < fresh.length)
      return `Added the first ${fit.length} of ${fresh.length} new parts of ${name}. A list holds ${LIST_LIMIT}.`;
    return `Added ${fit.length} ${fit.length === 1 ? 'part' : 'parts'} of ${name}${fresh.length < parts.length ? `, ${parts.length - fresh.length} already listed` : ''}.`;
  };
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
            <li key={v} className={highlight.has(v) ? 'marked' : undefined}>
              {highlight.has(v) && <HighlightMark />}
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
      <SetChooser circuit={circuit} label={verb} onChoose={addSet} />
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
          {circuit.fitted ? ' Some were set by a fit, not measured.' : ''}
        </dd>
      </div>
      {suggested && circuit.fitted && (
        <div>
          <dt>Fitted</dt>
          <dd>
            <span className="lab-tag" data-kind="fitted">
              fitted
            </span>
            {Object.entries(suggested)
              .map(
                ([k, v]) =>
                  `${k} = ${typeof v === 'number' ? Number(v.toPrecision(4)) : String(v)}`,
              )
              .join(', ')}
            {circuit.fitted.standing?.length
              ? `, output ${circuit.fitted.standing.map((s) => `${s.name} ×${Number(s.value).toPrecision(3)}`).join(', ')}`
              : ''}
            . Chosen by a fit to targets, not measured and not validated.
          </dd>
        </div>
      )}
      {suggested && !circuit.fitted && (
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
