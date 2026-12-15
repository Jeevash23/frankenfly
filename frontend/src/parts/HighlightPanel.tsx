import {useState, type FormEvent} from 'react';
import {X} from 'lucide-react';
import type {PartSet, PartsBrain} from '../api.gen';
import {request} from '../api';
import {HighlightMark} from './Mark';
import {setNameProblem, setParts} from './parts';
import {setsChanged, useHighlight, useSets} from './useHighlight';

// The reader's highlight in this brain, and the sets saved from it: save the highlight under a
// name, bring a set back as the highlight, rename it, update it, delete it. The smallest set of
// actions that keeps a highlight; experiments read the same sets.

function SetRow({
  set,
  sets,
  highlighted,
  restore,
}: {
  set: PartSet;
  sets: PartSet[];
  highlighted: readonly string[];
  restore: (parts: string[]) => void;
}) {
  const [mode, setMode] = useState<'view' | 'rename' | 'delete'>('view');
  const [name, setName] = useState(set.name);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const {parts, missing} = setParts(set);
  const same =
    highlighted.length === set.parts.length && highlighted.every((p) => set.parts.includes(p));
  const send = async (method: 'PUT' | 'DELETE', body?: object) => {
    setBusy(true);
    setError('');
    const r = await request(method, `/api/sets/${set.id}`, body);
    setBusy(false);
    if (!r.ok) return setError(r.error);
    setMode('view');
    setsChanged();
  };
  const problem = mode === 'rename' ? setNameProblem(name, sets, set.id) : null;
  return (
    <li className="hp-set">
      {mode === 'rename' ? (
        <form
          className="hp-rename"
          onSubmit={(e) => {
            e.preventDefault();
            if (!problem) void send('PUT', {name});
          }}
        >
          <label className="lab-field">
            <span className="visually-hidden">New name for {set.name}</span>
            <input
              value={name}
              maxLength={60}
              autoFocus
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <button type="submit" className="secondary-button" disabled={busy || !!problem}>
            Rename
          </button>
          <button type="button" className="text-button" onClick={() => setMode('view')}>
            Cancel
          </button>
          {problem && name.trim() && <p className="hp-hint">{problem}</p>}
        </form>
      ) : (
        <div className="hp-set-head">
          <button
            type="button"
            className="hp-set-name"
            onClick={() => restore(parts)}
            title="Make this set the highlight"
          >
            {set.name}
          </button>
          <span className="hp-set-count">
            {parts.length} {parts.length === 1 ? 'part' : 'parts'}
          </span>
        </div>
      )}
      {set.status.changed && (
        <p className="hp-changed">
          {!set.status.circuit_exists
            ? 'Its brain is no longer on this computer.'
            : missing.length
              ? `The circuit has changed since it was saved. ${missing.join(', ')} ${missing.length === 1 ? 'is' : 'are'} no longer in it and will be left out.`
              : 'The circuit has changed since it was saved. Every part is still in it.'}
        </p>
      )}
      {mode === 'delete' ? (
        <p className="hp-actions">
          <span>Delete {set.name}?</span>
          <button
            type="button"
            className="text-button danger"
            disabled={busy}
            onClick={() => void send('DELETE')}
          >
            Delete
          </button>
          <button type="button" className="text-button" onClick={() => setMode('view')}>
            Keep it
          </button>
        </p>
      ) : (
        mode === 'view' && (
          <p className="hp-actions">
            <button type="button" className="text-button" onClick={() => restore(parts)}>
              Highlight these
            </button>
            <button
              type="button"
              className="text-button"
              disabled={busy || !highlighted.length || same}
              title={
                !highlighted.length
                  ? 'Highlight some parts first'
                  : same
                    ? 'The set holds the highlight already'
                    : undefined
              }
              onClick={() => void send('PUT', {parts: highlighted})}
            >
              Update with the highlight
            </button>
            <button type="button" className="text-button" onClick={() => setMode('rename')}>
              Rename
            </button>
            <button type="button" className="text-button" onClick={() => setMode('delete')}>
              Delete
            </button>
          </p>
        )
      )}
      {error && (
        <p className="lab-note error" role="alert">
          {error}
        </p>
      )}
    </li>
  );
}

export function HighlightPanel({
  brain,
  onChoose,
}: {
  brain: PartsBrain;
  onChoose: (part: string) => void;
}) {
  const circuit = brain.circuit;
  const highlight = useHighlight(circuit);
  const {sets, writable, error: listError} = useSets(circuit);
  const [saving, setSaving] = useState(false);
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const saved = sets ?? [];
  const problem = setNameProblem(name, saved);
  const words = brain.words;
  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (problem || busy) return;
    setBusy(true);
    setError('');
    const r = await request('POST', '/api/sets', {
      circuit,
      name,
      parts: [...highlight.parts],
    });
    setBusy(false);
    if (!r.ok) return setError(r.error);
    setSaving(false);
    setName('');
    setsChanged();
  };
  return (
    <section className="hp" aria-labelledby="hp-title">
      <header className="hp-head">
        <p className="lab-kicker" id="hp-title">
          <HighlightMark /> Highlighted
        </p>
        {highlight.parts.length > 0 && (
          <span className="hp-count">
            {highlight.parts.length} {highlight.parts.length === 1 ? words.part : `${words.part}s`}
          </span>
        )}
      </header>
      {highlight.parts.length ? (
        <>
          <ul className="hp-chips" aria-label="Highlighted parts">
            {highlight.parts.map((p) => (
              <li key={p}>
                <button type="button" className="hp-chip-name" onClick={() => onChoose(p)}>
                  {p}
                </button>
                <button
                  type="button"
                  className="hp-chip-x"
                  aria-label={`Remove ${p} from the highlight`}
                  onClick={() => highlight.remove([p])}
                >
                  <X size={12} aria-hidden />
                </button>
              </li>
            ))}
          </ul>
          {saving ? (
            <form className="hp-save" onSubmit={save}>
              <label className="lab-field">
                <span className="lab-field-label">Name of the set</span>
                <input
                  value={name}
                  maxLength={60}
                  autoFocus
                  placeholder="Such as steering inputs"
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
              <div className="hp-save-actions">
                <button type="submit" className="primary-button" disabled={busy || !!problem}>
                  Save the set
                </button>
                <button type="button" className="text-button" onClick={() => setSaving(false)}>
                  Cancel
                </button>
              </div>
              {problem && name.trim() && <p className="hp-hint">{problem}</p>}
            </form>
          ) : (
            <p className="hp-actions">
              <button
                type="button"
                className="text-button"
                disabled={!writable}
                title={writable ? undefined : 'configs/local/ cannot be written on this computer'}
                onClick={() => setSaving(true)}
              >
                Save as a set
              </button>
              <button type="button" className="text-button" onClick={() => highlight.replace([])}>
                Clear the highlight
              </button>
            </p>
          )}
        </>
      ) : (
        <p className="hp-empty">
          Pick a {words.part} with the diamond beside it. It stays marked in red on every page, and
          experiments can drive, silence or measure it.
        </p>
      )}
      {error && (
        <p className="lab-note error" role="alert">
          {error}
        </p>
      )}
      {listError && <p className="lab-note error">{listError}</p>}
      {saved.length > 0 && (
        <div className="hp-sets">
          <p className="lab-kicker">Saved sets in this brain</p>
          <ul>
            {saved.map((s) => (
              <SetRow
                key={s.id}
                set={s}
                sets={saved}
                highlighted={highlight.parts}
                restore={(parts) => highlight.replace(parts)}
              />
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
