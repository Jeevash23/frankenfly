import {useId, useState} from 'react';
import {partsLine} from './highlight';
import {setLabel, setParts} from './parts';
import {useHighlight, useSets} from './useHighlight';

// Where a form takes cell types, a set can be chosen instead: the brain's current highlight or a
// saved set, expanded to its parts. A native select, so it works by keyboard everywhere; it hides
// itself when the brain has neither.
export function SetChooser({
  circuit,
  label,
  onChoose,
}: {
  circuit: string;
  // The select's name, such as "Drive a set" or "Measure a set".
  label: string;
  // Adds the parts; may answer with its own sentence, such as when a form holds fewer.
  onChoose: (parts: string[], name: string) => string | void;
}) {
  const id = useId();
  const highlight = useHighlight(circuit);
  const {sets} = useSets(circuit);
  const [said, setSaid] = useState('');
  const saved = sets ?? [];
  if (!circuit || (!highlight.parts.length && !saved.length)) return null;
  const choose = (value: string) => {
    if (value === 'highlight') {
      const parts = [...highlight.parts];
      setSaid(onChoose(parts, 'the highlight') || `Added the highlight: ${partsLine(parts)}.`);
      return;
    }
    const set = saved.find((s) => s.id === value);
    if (!set) return;
    const {parts, missing} = setParts(set);
    const answer = onChoose(parts, set.name);
    const left = missing.length
      ? ` ${partsLine(missing)} ${missing.length === 1 ? 'is' : 'are'} no longer in this brain and ${missing.length === 1 ? 'was' : 'were'} left out.`
      : '';
    setSaid(
      `${answer || `Added ${set.name}: ${parts.length} ${parts.length === 1 ? 'part' : 'parts'}.`}${left}`,
    );
  };
  return (
    <div className="set-chooser">
      <label className="set-chooser-field" htmlFor={id}>
        <span className="hl-mark-key" aria-hidden>
          <svg viewBox="0 0 10 10">
            <path d="M5 0.9 9.1 5 5 9.1 0.9 5Z" />
          </svg>
        </span>
        <span className="visually-hidden">{label}</span>
        <select
          id={id}
          value=""
          onChange={(e) => {
            choose(e.target.value);
            e.target.value = '';
          }}
        >
          <option value="">{label}…</option>
          {highlight.parts.length > 0 && (
            <option value="highlight">
              The highlight · {highlight.parts.length}{' '}
              {highlight.parts.length === 1 ? 'part' : 'parts'}
            </option>
          )}
          {saved.map((s) => (
            <option key={s.id} value={s.id} disabled={!setParts(s).parts.length}>
              {setLabel(s)}
            </option>
          ))}
        </select>
      </label>
      {said && (
        <p className="set-chooser-said" role="status">
          {said}
        </p>
      )}
    </div>
  );
}
