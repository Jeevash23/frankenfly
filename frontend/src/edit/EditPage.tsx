import {useCallback, useEffect, useMemo, useRef, useState, type FormEvent} from 'react';
import {ArrowDown, ArrowRight, ArrowUp, Plus, X} from 'lucide-react';
import type {EditItem, EditList, EditReport, EditSaved} from '../api.gen';
import type {Job} from '../types';
import {request} from '../api';
import {routeHash} from '../route';
import {
  CellTypeField,
  Labels,
  SectionHead,
  circuitTitle,
  useCircuits,
  type Circuit,
} from '../lab/parts';
import {SIDE_WORDS} from '../lab/formparts';
import {amountText} from '../parts/parts';
import {partsLine} from '../parts/highlight';
import {useHighlight, useSets} from '../parts/useHighlight';
import {CloseUpFigure, MatrixFigure} from './EditFigures';
import {Compare} from './Compare';
import {
  OP_HINTS,
  OP_WORDS,
  PAIR_WORDS,
  closeUpChanged,
  moved,
  opSentence,
  partsRequest,
  readOps,
  slug,
  touchedParts,
  writeOps,
  type OpKind,
  type Operation,
  type Pairs,
  type PartsChoice,
  type Side,
} from './edit';
import '../lab/lab.css';
import '../parts/parts.css';
import './edit.css';

// Edit a brain: choose a brain, list the changes in order, see what they change before anything
// is written, save the copy under a name, then ask the question it was made for by running one
// open-loop experiment on the brain and on its edit. An edited brain is a what-if, never data.

const SIDES: Side[] = ['both', 'left', 'right'];
const KINDS: OpKind[] = ['cut', 'scale', 'remove', 'sign', 'add'];
const EMPTY_PARTS: PartsChoice = {types: [], side: 'both', set: null};

const reducedMotion = () =>
  typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function defaultParent(circuits: Circuit[]): string | null {
  const measured = circuits.filter((c) => !c.edited && !c.null_draw);
  return (
    measured.find((c) => c.name === 'fafb783-dna02')?.name ??
    measured[0]?.name ??
    circuits[0]?.name ??
    null
  );
}

// Parts for one side of an operation: cell types by name, or a saved set, or the highlight.
function PartsPicker({
  circuit,
  label,
  value,
  onChange,
  words,
}: {
  circuit: string;
  label: string;
  value: PartsChoice;
  onChange: (value: PartsChoice) => void;
  words: {part: string; parts: string};
}) {
  const [draft, setDraft] = useState('');
  const highlight = useHighlight(circuit);
  const {sets} = useSets(circuit);
  const add = () => {
    const name = draft.trim();
    if (name && !value.types.includes(name)) onChange({...value, types: [...value.types, name]});
    setDraft('');
  };
  const chooseSet = (id: string) => {
    if (id === 'highlight')
      onChange({...value, types: [...new Set([...value.types, ...highlight.parts])]});
    else {
      const set = sets?.find((s) => s.id === id);
      if (set) onChange({...value, set: {id: set.id, name: set.name}});
    }
  };
  return (
    <div className="ed-picker" role="group" aria-label={label}>
      <span className="lab-field-label">{label}</span>
      {(value.types.length > 0 || value.set) && (
        <ul className="type-chips">
          {value.set && (
            <li className="marked">
              <span className="ed-set-key" aria-hidden>
                ◆
              </span>
              <span>Set · {value.set.name}</span>
              <button
                type="button"
                aria-label={`Leave out the set ${value.set.name}`}
                onClick={() => onChange({...value, set: null})}
              >
                <X size={12} aria-hidden />
              </button>
            </li>
          )}
          {value.types.map((t) => (
            <li key={t}>
              <span>{t}</span>
              <button
                type="button"
                aria-label={`Leave out ${t}`}
                onClick={() => onChange({...value, types: value.types.filter((x) => x !== t)})}
              >
                <X size={12} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="ed-picker-row">
        <CellTypeField
          circuit={circuit}
          value={draft}
          onChange={setDraft}
          label={`${label}: a ${words.part}`}
          hideLabel
          placeholder={`A ${words.part}`}
          onEnter={add}
        />
        <button
          type="button"
          className="icon-button"
          aria-label={`Add to ${label}`}
          onClick={add}
          disabled={!draft.trim()}
        >
          <Plus size={14} aria-hidden />
        </button>
        <select
          aria-label={`Side of ${label}`}
          value={value.side}
          onChange={(e) => onChange({...value, side: e.target.value as Side})}
        >
          {SIDES.map((s) => (
            <option key={s} value={s}>
              {SIDE_WORDS[s]}
            </option>
          ))}
        </select>
      </div>
      {(highlight.parts.length > 0 || (sets?.length ?? 0) > 0) && (
        <select
          className="ed-set-select"
          aria-label={`${label}: a saved set or the highlight`}
          value=""
          onChange={(e) => {
            chooseSet(e.target.value);
            e.target.value = '';
          }}
        >
          <option value="">Or a saved set…</option>
          {highlight.parts.length > 0 && (
            <option value="highlight">The highlight · {partsLine([...highlight.parts])}</option>
          )}
          {(sets ?? []).map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} · {s.parts.length} {s.parts.length === 1 ? 'part' : 'parts'}
            </option>
          ))}
        </select>
      )}
    </div>
  );
}

type Draft = {
  kind: OpKind;
  pre: PartsChoice;
  post: PartsChoice;
  parts: PartsChoice;
  pairs: Pairs;
  factor: number;
  sign: 'excitatory' | 'inhibitory' | 'unknown';
  amount: number;
};
const EMPTY_DRAFT: Draft = {
  kind: 'cut',
  pre: EMPTY_PARTS,
  post: EMPTY_PARTS,
  parts: EMPTY_PARTS,
  pairs: 'all',
  factor: 0.5,
  sign: 'inhibitory',
  amount: 5,
};

function draftOperation(d: Draft): Operation | string {
  const named = (p: PartsChoice) => p.types.length > 0 || !!p.set;
  if (d.kind === 'remove' || d.kind === 'sign') {
    if (!named(d.parts)) return 'Name the part to change.';
    return d.kind === 'remove'
      ? {op: 'remove', parts: partsRequest(d.parts)}
      : {op: 'sign', parts: partsRequest(d.parts), sign: d.sign};
  }
  if (!named(d.pre)) return 'Name the parts the connections come from.';
  if (!named(d.post)) return 'Name the parts they go onto.';
  const base = {pre: partsRequest(d.pre), post: partsRequest(d.post), pairs: d.pairs};
  if (d.kind === 'cut') return {op: 'cut', ...base};
  if (d.kind === 'scale') {
    if (!(d.factor > 0) || d.factor === 1) return 'Scale by a factor above 0 other than 1.';
    return {op: 'scale', ...base, factor: d.factor};
  }
  if (!(d.amount > 0)) return 'Add a positive amount per connection.';
  return {op: 'add', ...base, amount: d.amount};
}

function Composer({
  circuit,
  relative,
  words,
  draft,
  setDraft,
  onAdd,
  busy,
  error,
}: {
  circuit: string;
  relative: boolean;
  words: {part: string; parts: string; amount: string};
  draft: Draft;
  setDraft: (d: Draft) => void;
  onAdd: (op: Operation) => void;
  busy: boolean;
  error: string;
}) {
  const [problem, setProblem] = useState('');
  const set = (change: Partial<Draft>) => {
    setProblem('');
    setDraft({...draft, ...change});
  };
  const add = () => {
    const op = draftOperation(draft);
    if (typeof op === 'string') return setProblem(op);
    onAdd(op);
  };
  const between = draft.kind !== 'remove' && draft.kind !== 'sign';
  return (
    <div className={`ed-composer kind-${draft.kind}`}>
      <div className="segmented ed-kinds" role="group" aria-label="Kind of edit">
        {KINDS.map((k) => (
          <button
            key={k}
            type="button"
            aria-pressed={draft.kind === k}
            onClick={() => set({kind: k})}
          >
            {OP_WORDS[k]}
          </button>
        ))}
      </div>
      <p className="lab-hint">{OP_HINTS[draft.kind]}</p>
      {between ? (
        <>
          <PartsPicker
            circuit={circuit}
            label="From"
            value={draft.pre}
            onChange={(pre) => set({pre})}
            words={words}
          />
          <PartsPicker
            circuit={circuit}
            label="Onto"
            value={draft.post}
            onChange={(post) => set({post})}
            words={words}
          />
          <div className="ed-row">
            <label className="lab-field inline">
              <span className="lab-field-label">Pairs</span>
              <select value={draft.pairs} onChange={(e) => set({pairs: e.target.value as Pairs})}>
                {(Object.keys(PAIR_WORDS) as Pairs[]).map((p) => (
                  <option key={p} value={p}>
                    {PAIR_WORDS[p]}
                  </option>
                ))}
              </select>
            </label>
            {draft.kind === 'scale' && (
              <label className="lab-field inline">
                <span className="lab-field-label">Factor ×</span>
                <input
                  type="number"
                  min={0}
                  step={0.1}
                  value={draft.factor}
                  onChange={(e) => set({factor: Number(e.target.value)})}
                />
              </label>
            )}
            {draft.kind === 'add' && (
              <label className="lab-field inline">
                <span className="lab-field-label">
                  {relative ? 'Weight each' : 'Synapses each'}
                </span>
                <input
                  type="number"
                  min={relative ? 0 : 1}
                  step={relative ? 0.001 : 1}
                  value={draft.amount}
                  onChange={(e) => set({amount: Number(e.target.value)})}
                />
              </label>
            )}
          </div>
        </>
      ) : (
        <>
          <PartsPicker
            circuit={circuit}
            label={draft.kind === 'remove' ? 'Remove' : 'Set the sign of'}
            value={draft.parts}
            onChange={(parts) => set({parts})}
            words={words}
          />
          {draft.kind === 'sign' && (
            <div className="segmented ed-signs" role="group" aria-label="The new sign">
              {(['excitatory', 'inhibitory', 'unknown'] as const).map((s) => (
                <button
                  key={s}
                  type="button"
                  aria-pressed={draft.sign === s}
                  onClick={() => set({sign: s})}
                >
                  {s === 'unknown' ? 'No sign' : s.charAt(0).toUpperCase() + s.slice(1)}
                </button>
              ))}
            </div>
          )}
        </>
      )}
      {(problem || error) && (
        <p className="lab-note error" role="alert">
          {problem || error}
        </p>
      )}
      <button type="button" className="secondary-button ed-add" onClick={add} disabled={busy}>
        <Plus size={13} aria-hidden /> {busy ? 'Checking…' : 'Add this edit'}
      </button>
    </div>
  );
}

function Numbers({report}: {report: EditReport}) {
  const t = report.totals as Record<string, Record<string, number>>;
  const relative = !!report.parent.relative;
  const w = report.words;
  const rows: [string, number, number, (v: number) => string][] = [
    [w.members, t.neurons.before, t.neurons.after, (v) => v.toLocaleString('en-GB')],
    ['connections', t.connections.before, t.connections.after, (v) => v.toLocaleString('en-GB')],
    [w.amount, t.amount.before, t.amount.after, (v) => amountText(v, relative)],
  ];
  return (
    <dl className="ed-totals">
      {rows.map(([name, before, after, text]) => {
        const change = after - before;
        return (
          <div key={name}>
            <dt>{name}</dt>
            <dd>
              <span className="ed-before-number">{text(before)}</span>
              <span className="ed-arrow" aria-label="becomes">
                →
              </span>
              <strong>{text(after)}</strong>
              {change !== 0 && (
                <span className="ed-change">
                  {change > 0 ? '+' : '−'}
                  {text(Math.abs(change))}
                </span>
              )}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

function SignTable({report}: {report: EditReport}) {
  const relative = !!report.parent.relative;
  const words = ['excitatory', 'inhibitory', 'unsigned'] as const;
  return (
    <table className="ed-signs-table">
      <caption>Sign classes, by the sign of the sending {report.words.member}</caption>
      <thead>
        <tr>
          <th scope="col">Sign</th>
          <th scope="col">{report.words.members}</th>
          <th scope="col">{report.words.amount} sent</th>
        </tr>
      </thead>
      <tbody>
        {words.map((s) => {
          const b = report.signs.before[s];
          const a = report.signs.after[s];
          const changed = b.neurons !== a.neurons || b.amount !== a.amount;
          return (
            <tr key={s} className={changed ? 'changed' : undefined}>
              <th scope="row">{s === 'unsigned' ? 'no sign' : s}</th>
              <td>
                {b.neurons.toLocaleString('en-GB')}
                {b.neurons !== a.neurons ? ` → ${a.neurons.toLocaleString('en-GB')}` : ''}
              </td>
              <td>
                {amountText(b.amount, relative)}
                {b.amount !== a.amount ? ` → ${amountText(a.amount, relative)}` : ''}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function Preview({
  report,
  stale,
  version,
  focus,
  setFocus,
  onPartner,
}: {
  report: EditReport;
  stale: boolean;
  version: number;
  focus: string | null;
  setFocus: (part: string) => void;
  onPartner: (part: string, direction: 'in' | 'out') => void;
}) {
  const relative = !!report.parent.relative;
  const touched = touchedParts(report.operations as unknown as Operation[]);
  const closeUp = report.close_up;
  const lost = (key: 'lost_inputs' | 'lost_outputs', what: string) => {
    const item = report[key];
    if (!item.count) return null;
    const more =
      item.count > item.names.length ? ` and ${item.count - item.names.length} more` : '';
    return (
      <p className="ed-lost">
        {item.count.toLocaleString('en-GB')}{' '}
        {item.count === 1 ? report.words.part : report.words.parts} {what}: {item.names.join(', ')}
        {more}.
      </p>
    );
  };
  return (
    <div className={`ed-preview${stale ? ' stale' : ''}`}>
      <Numbers report={report} />
      {closeUp && (
        <section className="ed-figure" aria-labelledby="ed-closeup-title">
          <header className="ed-figure-head">
            <p className="lab-kicker">One part close up</p>
            <h3 id="ed-closeup-title" className="ed-figure-title">
              {closeUp.cell_type}
              {!closeUpChanged(closeUp) ? ', unchanged' : ''}
            </h3>
            {touched.length > 1 && (
              <label className="lab-field inline">
                <span className="lab-field-label">Show</span>
                <select
                  value={focus ?? closeUp.cell_type}
                  onChange={(e) => setFocus(e.target.value)}
                >
                  {touched.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </header>
          <CloseUpFigure
            closeUp={closeUp}
            relative={relative}
            words={report.words as never}
            version={version}
            onPartner={onPartner}
          />
          <p className="ed-caption">
            Inputs above, outputs below, the strongest and every one the edit changes. Red is the
            edit. A dashed line with a cross is cut, a faint wide trace is the old strength of a
            scaled line, a red ending is a new sign. Choose a partner to edit its connection.
          </p>
        </section>
      )}
      {report.matrix.cells.length > 0 && (
        <section className="ed-figure" aria-labelledby="ed-matrix-title">
          <header className="ed-figure-head">
            <p className="lab-kicker">Who connects to whom</p>
            <h3 id="ed-matrix-title" className="ed-figure-title">
              The cells it touches
            </h3>
          </header>
          <MatrixFigure
            matrix={report.matrix}
            relative={relative}
            words={report.words as never}
            version={version}
          />
        </section>
      )}
      <section className="ed-figure ed-report" aria-label="What each edit changes">
        <p className="lab-kicker">Edit by edit</p>
        <ol className="ed-steps">
          {report.operations.map((o) => (
            <li key={o.number} data-op={o.op}>
              <span className="ed-step-no">{o.number}</span>
              <span>{o.text}</span>
            </li>
          ))}
        </ol>
        {lost('lost_inputs', 'lost every input')}
        {lost('lost_outputs', 'lost every output')}
        <SignTable report={report} />
        <p className="ed-body-line">{String(report.body.text ?? '')}</p>
        {report.format.text ? <p className="ed-body-line">{String(report.format.text)}</p> : null}
        {report.warnings.map((w) => (
          <p key={w} className="lab-note">
            {w}
          </p>
        ))}
        <Labels
          labels={report.labels}
          note="An edited brain is a what-if, not measured wiring. Results on it describe this simulation of a changed brain, not the animal."
        />
      </section>
    </div>
  );
}

function EditedList({
  items,
  error,
  onAsk,
  onDeleted,
  asking,
}: {
  items: EditItem[] | null;
  error: string;
  onAsk: (item: EditItem) => void;
  onDeleted: (name: string) => void;
  asking: string | null;
}) {
  const [confirm, setConfirm] = useState<string | null>(null);
  const [problem, setProblem] = useState('');
  const remove = async (name: string) => {
    const r = await request('DELETE', `/api/edits/${encodeURIComponent(name)}`);
    setConfirm(null);
    if (!r.ok) setProblem(r.error);
    else {
      setProblem('');
      onDeleted(name);
    }
  };
  return (
    <section className="ed-list" aria-labelledby="ed-list-title">
      <SectionHead label="On this computer" title="Edited brains" id="ed-list-title">
        <p className="lab-hint">
          Each is a copy with its changes written into it. Deleting one never touches the brain it
          was made from.
        </p>
      </SectionHead>
      {error && <p className="lab-note error">{error}</p>}
      {problem && (
        <p className="lab-note error" role="alert">
          {problem}
        </p>
      )}
      {items && !items.length && (
        <p className="ed-empty">
          None yet. A saved edit appears here with its parent and its changes.
        </p>
      )}
      <ul className="ed-items" hidden={!items?.length}>
        {(items ?? []).map((item) => (
          <li key={item.name} className={asking === item.name ? 'asking' : undefined}>
            <div className="ed-item-head">
              <h3 className="ed-item-name">{item.name}</h3>
              <p className="ed-item-parent">
                <span className="lab-tag" data-kind="edited">
                  edited
                </span>{' '}
                copy of {item.parent}
                {item.parent_changed ? ', whose file has changed since' : ''}
                {!item.parent_exists ? ', which is no longer on this computer' : ''}
                {item.chain.length > 1
                  ? ` · an edit of an edit, ${item.chain.length} steps from ${item.chain[0].name}`
                  : ''}
              </p>
            </div>
            {item.note && <p className="ed-item-note">“{item.note}”</p>}
            <ol className="ed-item-ops">
              {item.text.map((t, i) => (
                <li key={i}>{t}</li>
              ))}
            </ol>
            <p className="ed-item-facts">
              {item.neurons?.toLocaleString('en-GB')} {item.neurons === 1 ? 'neuron' : 'neurons'} ·{' '}
              {item.connections?.toLocaleString('en-GB')} connections ·{' '}
              {item.body === 'fly' ? 'keeps the fly body' : 'no body, open loop only'}
              {item.invented_connections
                ? ` · ${item.invented_connections.toLocaleString('en-GB')} invented connections`
                : ''}
            </p>
            <div className="ed-item-actions">
              <button type="button" className="text-button" onClick={() => onAsk(item)}>
                Ask the question <ArrowRight size={13} aria-hidden />
              </button>
              <a href={routeHash('parts', {circuit: item.name})}>Open in Parts</a>
              <a href={routeHash('openloop', {circuit: item.name})}>Open loop</a>
              <a href={routeHash('nulls', {circuit: item.name})}>Shuffled wiring</a>
              {confirm === item.name ? (
                <span className="ed-confirm">
                  Delete {item.name} for good?{' '}
                  <button
                    type="button"
                    className="text-button danger"
                    onClick={() => void remove(item.name)}
                  >
                    Delete
                  </button>{' '}
                  <button type="button" className="text-button" onClick={() => setConfirm(null)}>
                    Keep it
                  </button>
                </span>
              ) : (
                <button type="button" className="text-button" onClick={() => setConfirm(item.name)}>
                  Delete
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function EditPage({
  params,
  jobs,
  jobsLoaded,
  refreshJobs,
  cancelJob,
}: {
  params: URLSearchParams;
  jobs: Job[];
  jobsLoaded: boolean;
  refreshJobs: () => void;
  cancelJob: (id: string) => void;
}) {
  const [reload, setReload] = useState(0);
  const {circuits, error: circuitsError} = useCircuits(reload);
  const [parent, setParent] = useState<string | null>(params.get('parent'));
  const [ops, setOps] = useState<Operation[]>(() => readOps(params.get('ops')));
  const [focus, setFocus] = useState<string | null>(params.get('focus'));
  const [asking, setAsking] = useState<string | null>(params.get('edit'));
  // From a part's close-up on the Parts page, the new edit starts with that part as the receiver.
  const [draft, setDraft] = useState<Draft>(() => {
    const part = params.get('focus');
    return part && !params.get('ops')
      ? {...EMPTY_DRAFT, post: {types: [part], side: 'both', set: null}}
      : EMPTY_DRAFT;
  });
  const [report, setReport] = useState<EditReport | null>(null);
  const [version, setVersion] = useState(0);
  const [listError, setListError] = useState('');
  const [checking, setChecking] = useState(false);
  const [composerError, setComposerError] = useState('');
  const [name, setName] = useState('');
  const [note, setNote] = useState('');
  const [replace, setReplace] = useState<boolean | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState('');
  const [saved, setSaved] = useState<EditSaved | null>(null);
  const [edits, setEdits] = useState<EditItem[] | null>(null);
  const [editsError, setEditsError] = useState('');
  const compareRef = useRef<HTMLDivElement>(null);
  const {sets} = useSets(parent);

  useEffect(() => {
    if (!parent && circuits?.length) setParent(defaultParent(circuits));
  }, [circuits, parent]);

  // The address keeps the brain, the operations and the part shown close up.
  useEffect(() => {
    if (!parent) return;
    const next: Record<string, string> = {parent};
    if (ops.length) next.ops = writeOps(ops);
    if (focus) next.focus = focus;
    if (asking) next.edit = asking;
    const hash = routeHash('edit', next);
    if (location.hash !== hash) history.replaceState(history.state, '', hash);
  }, [parent, ops, focus, asking]);

  const loadEdits = useCallback(() => {
    void request<EditList>('GET', '/api/edits').then((r) => {
      if (r.ok) {
        setEdits(r.data.edits);
        setEditsError('');
      } else setEditsError(r.error);
    });
  }, []);
  useEffect(loadEdits, [loadEdits]);

  const preview = useCallback(
    async (list: Operation[], part: string | null) => {
      if (!parent || !list.length) return {ok: true as const, data: null};
      const r = await request<EditReport>('POST', '/api/edits/preview', {
        parent,
        operations: list,
        ...(part ? {focus: part} : {}),
      });
      return r.ok ? {ok: true as const, data: r.data} : {ok: false as const, error: r.error};
    },
    [parent],
  );

  // Whenever the list or the part in focus changes, the preview follows (a moment later).
  const opsKey = writeOps(ops);
  useEffect(() => {
    if (!parent) return;
    if (!ops.length) {
      setReport(null);
      setListError('');
      return;
    }
    let cancelled = false;
    const timer = setTimeout(() => {
      void preview(ops, focus).then((r) => {
        if (cancelled) return;
        if (r.ok) {
          setReport(r.data);
          setListError('');
          setVersion((v) => v + 1);
        } else if (focus && /draw close up/.test(r.error)) setFocus(null);
        else setListError(r.error);
      });
    }, 220);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [parent, opsKey, focus, preview]);

  const circuit = circuits?.find((c) => c.name === parent);
  const relative = circuit?.species === 'Homo sapiens' || !!report?.parent.relative;
  const words = (report?.words as
    {part: string; parts: string; member: string; members: string; amount: string} | undefined) ?? {
    part: relative ? 'region' : 'cell type',
    parts: relative ? 'regions' : 'cell types',
    member: relative ? 'node' : 'neuron',
    members: relative ? 'nodes' : 'neurons',
    amount: relative ? 'weight' : 'synapses',
  };
  const setNames = Object.fromEntries((sets ?? []).map((s) => [s.id, s.name]));

  const addOperation = async (op: Operation) => {
    setChecking(true);
    const r = await preview([...ops, op], focus);
    setChecking(false);
    if (!r.ok) return setComposerError(r.error);
    setComposerError('');
    setOps([...ops, op]);
    setDraft({...EMPTY_DRAFT, kind: draft.kind});
    setSaved(null);
  };
  const changeOps = (next: Operation[]) => {
    setOps(next);
    setSaved(null);
    setReplace(null);
  };
  const chooseParent = (value: string) => {
    setParent(value);
    setOps([]);
    setFocus(null);
    setReport(null);
    setSaved(null);
    setComposerError('');
    setListError('');
    setDraft(EMPTY_DRAFT);
  };
  const onPartner = (part: string, direction: 'in' | 'out') => {
    const centre = report?.close_up?.cell_type;
    if (!centre) return;
    const one = (t: string): PartsChoice => ({types: [t], side: 'both', set: null});
    setDraft({
      ...EMPTY_DRAFT,
      kind: draft.kind === 'remove' || draft.kind === 'sign' ? 'cut' : draft.kind,
      pre: one(direction === 'in' ? part : centre),
      post: one(direction === 'in' ? centre : part),
    });
    setComposerError('');
    document.getElementById('ed-composer')?.scrollIntoView({
      behavior: reducedMotion() ? 'auto' : 'smooth',
      block: 'center',
    });
  };

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!parent || !ops.length) return;
    setSaving(true);
    setSaveError('');
    const chosen = slug(name) || undefined;
    const r = await request<EditSaved>('POST', '/api/edits', {
      parent,
      operations: ops,
      ...(chosen ? {name: chosen} : {}),
      ...(note.trim() ? {note: note.trim()} : {}),
      replace: !!replace,
    });
    setSaving(false);
    if (!r.ok) {
      setSaveError(r.error);
      if (r.status === 409 && /exists already/.test(r.error)) setReplace(false);
      return;
    }
    setSaved(r.data);
    setReplace(null);
    setAsking(r.data.name);
    setReload((n) => n + 1);
    loadEdits();
    setTimeout(
      () =>
        compareRef.current?.scrollIntoView({
          behavior: reducedMotion() ? 'auto' : 'smooth',
          block: 'start',
        }),
      60,
    );
  };

  const askItem = (item: EditItem) => {
    setAsking(item.name);
    compareRef.current?.scrollIntoView({
      behavior: reducedMotion() ? 'auto' : 'smooth',
      block: 'start',
    });
  };
  const askingItem = edits?.find((e) => e.name === asking) ?? null;
  const askingParent = askingItem?.parent ?? (saved ? parent : null);

  const parents = useMemo(() => {
    const usable = (circuits ?? []).filter((c) => !c.null_draw);
    return {
      measured: usable.filter((c) => !c.edited),
      edited: usable.filter((c) => c.edited),
    };
  }, [circuits]);

  if (circuitsError) return <p className="lab-note error">{circuitsError}</p>;
  if (!circuits || !parent) return <p className="pp-reading">Reading the brains…</p>;
  const suggestion = report ? report.name.replace(/^edit-/, '') : '';

  return (
    <div className="lab-page edit-page">
      <div className="lab-split ed-split">
        <div className="lab-form ed-form">
          <fieldset className="form-step">
            <legend>
              <span className="step-no">I</span> The brain
            </legend>
            <label className="lab-field">
              <span className="visually-hidden">Brain to edit</span>
              <select value={parent} onChange={(e) => chooseParent(e.target.value)}>
                <optgroup label="Measured wiring">
                  {parents.measured.map((c) => (
                    <option key={c.name} value={c.name}>
                      {circuitTitle(c)}
                    </option>
                  ))}
                </optgroup>
                {parents.edited.length > 0 && (
                  <optgroup label="Edited brains (an edit of an edit)">
                    {parents.edited.map((c) => (
                      <option key={c.name} value={c.name}>
                        {circuitTitle(c)}
                      </option>
                    ))}
                  </optgroup>
                )}
              </select>
            </label>
            {circuit && (
              <p className="lab-hint">
                {(circuit.neurons ?? 0).toLocaleString('en-GB')} {words.members},{' '}
                {(circuit.connections ?? 0).toLocaleString('en-GB')} connections,{' '}
                {(circuit.cell_types ?? 0).toLocaleString('en-GB')} {words.parts}.{' '}
                <a href={routeHash('parts', {circuit: circuit.name})}>Its parts</a>
                {circuit.edited ? `. Already an edited copy of ${circuit.edited.parent}.` : '.'}
              </p>
            )}
          </fieldset>

          <fieldset className="form-step">
            <legend>
              <span className="step-no">II</span> The edits, in order
            </legend>
            {ops.length > 0 ? (
              <ol className="ed-ops">
                {ops.map((op, i) => (
                  <li key={`${i}-${writeOps([op])}`} data-op={op.op}>
                    <span className="ed-step-no">{i + 1}</span>
                    <span className="ed-op-text">
                      {report?.operations[i]?.text ?? opSentence(op, setNames)}
                    </span>
                    <span className="ed-op-tools">
                      <button
                        type="button"
                        className="icon-button"
                        aria-label={`Move edit ${i + 1} up`}
                        disabled={i === 0}
                        onClick={() => changeOps(moved(ops, i, -1))}
                      >
                        <ArrowUp size={13} aria-hidden />
                      </button>
                      <button
                        type="button"
                        className="icon-button"
                        aria-label={`Move edit ${i + 1} down`}
                        disabled={i === ops.length - 1}
                        onClick={() => changeOps(moved(ops, i, 1))}
                      >
                        <ArrowDown size={13} aria-hidden />
                      </button>
                      <button
                        type="button"
                        className="icon-button"
                        aria-label={`Remove edit ${i + 1}`}
                        onClick={() => changeOps(ops.filter((_, k) => k !== i))}
                      >
                        <X size={13} aria-hidden />
                      </button>
                    </span>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="ed-empty">
                No edits yet. Each one sees the brain the ones before it left, so their order
                matters.
              </p>
            )}
            {listError && (
              <p className="lab-note error" role="alert">
                {listError}
              </p>
            )}
            <div id="ed-composer">
              <Composer
                circuit={parent}
                relative={relative}
                words={words}
                draft={draft}
                setDraft={(d) => {
                  setDraft(d);
                  setComposerError('');
                }}
                onAdd={(op) => void addOperation(op)}
                busy={checking}
                error={composerError}
              />
            </div>
          </fieldset>

          <form className="form-step ed-save" onSubmit={save} aria-label="Save the edited brain">
            <p className="ed-legend">
              <span className="step-no">III</span> Save it
            </p>
            <label className="lab-field">
              <span className="lab-field-label">Name</span>
              <span className="ed-name-field">
                <span className="ed-prefix" aria-hidden>
                  edit-
                </span>
                <input
                  value={name}
                  placeholder={suggestion}
                  maxLength={64}
                  spellCheck={false}
                  onChange={(e) => {
                    setName(e.target.value);
                    setReplace(null);
                  }}
                />
              </span>
            </label>
            {name && slug(name) !== name && (
              <p className="lab-hint">It will be saved as edit-{slug(name) || suggestion}.</p>
            )}
            <label className="lab-field">
              <span className="lab-field-label">The question it asks</span>
              <input
                value={note}
                maxLength={300}
                placeholder={`What does this change do${report?.close_up ? ` to ${report.close_up.cell_type}` : ''}?`}
                onChange={(e) => setNote(e.target.value)}
              />
            </label>
            {replace !== null && (
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={replace}
                  onChange={(e) => setReplace(e.target.checked)}
                />
                <span>Replace the earlier edit of this name</span>
              </label>
            )}
            {saveError && (
              <p className="lab-note error" role="alert">
                {saveError}
              </p>
            )}
            {saved && (
              <p className="ed-saved" role="status">
                Saved as <strong>{saved.name}</strong>. Every experiment can now run on it.
              </p>
            )}
            <div className="form-actions">
              <button
                type="submit"
                className="primary-button"
                disabled={saving || !ops.length || !!listError || !report}
              >
                {saving ? 'Saving…' : 'Save the edited brain'}
                <ArrowRight size={14} aria-hidden />
              </button>
            </div>
          </form>
        </div>

        <section className="lab-answer ed-answer" aria-label="What will change" aria-live="polite">
          {report ? (
            <>
              <SectionHead
                label={`${parent} · ${report.operations.length} ${report.operations.length === 1 ? 'edit' : 'edits'}`}
                title="What will change"
              />
              <Preview
                report={report}
                stale={!!listError}
                version={version}
                focus={focus}
                setFocus={setFocus}
                onPartner={onPartner}
              />
            </>
          ) : (
            <div className="lab-empty quiet">
              <p className="lab-empty-title">What will change appears here.</p>
              <p>
                Add an edit on the left. Before anything is saved you see its numbers, the part it
                changes close up and the cells of the matrix it touches, with the change in red.
              </p>
            </div>
          )}
        </section>
      </div>

      <div ref={compareRef} className="ed-compare-anchor">
        {asking && askingParent ? (
          <Compare
            key={asking}
            parent={askingParent}
            edit={asking}
            parentInfo={circuits.find((c) => c.name === askingParent)}
            touched={
              askingItem
                ? touchedParts(askingItem.operations as unknown as Operation[])
                : touchedParts(ops)
            }
            removed={
              askingItem?.parts_removed ??
              (saved?.report.totals.parts?.removed as string[] | undefined) ??
              []
            }
            jobs={jobs}
            jobsLoaded={jobsLoaded}
            refreshJobs={refreshJobs}
            cancelJob={cancelJob}
          />
        ) : (
          <section className="ed-question quiet" aria-label="Ask the question">
            <SectionHead label="Then" title="Ask the question" />
            <p className="lab-hint">
              Save an edit, or choose one below, to run the same open-loop experiment on the brain
              and on its edit and see the two answers side by side.
            </p>
          </section>
        )}
      </div>

      <EditedList
        items={edits}
        error={editsError}
        asking={asking}
        onAsk={askItem}
        onDeleted={(gone) => {
          loadEdits();
          setReload((n) => n + 1);
          if (asking === gone) setAsking(null);
          if (saved?.name === gone) setSaved(null);
        }}
      />
    </div>
  );
}
