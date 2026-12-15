import {useEffect, useState} from 'react';
import {ChevronRight, Search} from 'lucide-react';
import type {MemberPage, PartType, PartTypePage, PartsBrain} from '../api.gen';
import {HighlightMark, PickButton} from './Mark';
import {amountText, groupLabel} from './parts';
import {useHighlight} from './useHighlight';
import {useJson} from './useJson';

// The brain's own hierarchy as ruled rows: super classes (or groups), then their cell types (or
// regions), then the neurons (or nodes) of a type with their side, each with its counts. Every row
// is a button, so the whole tree is reachable by keyboard; the diamond beside a part picks it.

const PAGE = 60;
const MEMBERS = 40;

const fmt = (n: number) => n.toLocaleString('en-GB');

function sidesText(t: {left: number; right: number; other: number}) {
  return `${t.left} L ${t.right} R${t.other ? ` ${t.other} other` : ''}`;
}

function Members({brain, part}: {brain: PartsBrain; part: string}) {
  const [limit, setLimit] = useState(MEMBERS);
  const query = new URLSearchParams({
    circuit: brain.circuit,
    cell_type: part,
    limit: String(limit),
  });
  const {data, error} = useJson<MemberPage>(`/api/parts/members?${query}`);
  if (error) return <p className="lab-note error">{error}</p>;
  if (!data) return <p className="pt-loading">Reading the {brain.words.member}s…</p>;
  return (
    <ul className="pt-members" aria-label={`The ${brain.words.member}s of ${part}`}>
      {data.members.map((m) => (
        <li key={m.id}>
          <span className="pt-member-id">{m.id}</span>
          <span className="pt-member-side">{m.side}</span>
          <span className="pt-member-nt">{m.transmitter}</span>
          <span className="pt-member-amount">
            {amountText(m.amount_in, brain.relative)} in ·{' '}
            {amountText(m.amount_out, brain.relative)} out
          </span>
        </li>
      ))}
      {data.total > data.members.length && (
        <li className="pt-more-row">
          <button
            type="button"
            className="text-button"
            onClick={() => setLimit((l) => Math.min(500, l + 100))}
            disabled={limit >= 500}
          >
            {limit >= 500
              ? `The first 500 of ${fmt(data.total)} are shown`
              : `Show more (${fmt(data.members.length)} of ${fmt(data.total)})`}
          </button>
        </li>
      )}
    </ul>
  );
}

function TypeRow({
  brain,
  type,
  chosen,
  onChoose,
  showGroup = false,
}: {
  brain: PartsBrain;
  type: PartType;
  chosen: boolean;
  onChoose: (part: string) => void;
  showGroup?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const highlight = useHighlight(brain.circuit);
  const marked = highlight.has(type.cell_type);
  return (
    <li className={`pt-type${chosen ? ' chosen' : ''}${marked ? ' marked' : ''}`}>
      <div className="pt-type-row">
        <PickButton circuit={brain.circuit} part={type.cell_type} />
        <button
          type="button"
          className="pt-type-name"
          aria-current={chosen ? 'true' : undefined}
          onClick={() => onChoose(type.cell_type)}
        >
          <span>{type.cell_type}</span>
          {showGroup && <small>{groupLabel(type.super_class, brain.words.group)}</small>}
        </button>
        <span className="pt-type-meta">
          <span className="pt-type-count">{fmt(type.neurons)}</span> · {sidesText(type)}
        </span>
        <button
          type="button"
          className="pt-open"
          aria-expanded={open}
          aria-label={`${open ? 'Hide' : 'Show'} the ${brain.words.member}s of ${type.cell_type}`}
          onClick={() => setOpen((o) => !o)}
        >
          <ChevronRight size={14} aria-hidden />
        </button>
      </div>
      {open && <Members brain={brain} part={type.cell_type} />}
    </li>
  );
}

function ClassRow({
  brain,
  group,
  open,
  toggle,
  chosen,
  onChoose,
}: {
  brain: PartsBrain;
  group: PartsBrain['classes'][number];
  open: boolean;
  toggle: () => void;
  chosen: string | null;
  onChoose: (part: string) => void;
}) {
  const [limit, setLimit] = useState(PAGE);
  const query = new URLSearchParams({
    circuit: brain.circuit,
    super_class: group.name,
    limit: String(limit),
  });
  const {data, error} = useJson<PartTypePage>(open ? `/api/parts/types?${query}` : null);
  const highlight = useHighlight(brain.circuit);
  const share = brain.neurons ? group.neurons / brain.neurons : 0;
  const marked = data?.cell_types.filter((t) => highlight.has(t.cell_type)).length ?? 0;
  return (
    <li className={`pt-class${open ? ' open' : ''}`}>
      <button type="button" className="pt-class-head" aria-expanded={open} onClick={toggle}>
        <ChevronRight size={14} aria-hidden className="pt-chevron" />
        <span className="pt-class-name">{groupLabel(group.name, brain.words.group)}</span>
        <span className="pt-share" aria-hidden>
          <span style={{transform: `scaleX(${Math.max(0.01, share)})`}} />
        </span>
        <span className="pt-class-counts" aria-hidden>
          {fmt(group.cell_types)} · {fmt(group.neurons)}
        </span>
        <span className="visually-hidden">
          , {fmt(group.cell_types)}{' '}
          {group.cell_types === 1 ? brain.words.part : `${brain.words.part}s`}, {fmt(group.neurons)}{' '}
          {brain.words.member}s
        </span>
      </button>
      {open && (
        <div className="pt-class-body">
          {error && <p className="lab-note error">{error}</p>}
          {!data && !error && <p className="pt-loading">Reading its {brain.words.part}s…</p>}
          {data && (
            <>
              {marked > 0 && (
                <p className="pt-marked-line">
                  <HighlightMark /> {marked} of those shown {marked === 1 ? 'is' : 'are'}{' '}
                  highlighted
                </p>
              )}
              <ul className="pt-types">
                {data.cell_types.map((t) => (
                  <TypeRow
                    key={t.cell_type}
                    brain={brain}
                    type={t}
                    chosen={t.cell_type === chosen}
                    onChoose={onChoose}
                  />
                ))}
              </ul>
              {data.total > data.cell_types.length && (
                <button
                  type="button"
                  className="text-button pt-more"
                  onClick={() => setLimit((l) => Math.min(500, l + PAGE * 2))}
                  disabled={limit >= 500}
                >
                  {limit >= 500
                    ? `The 500 strongest of ${fmt(data.total)} are listed. Search for the rest.`
                    : `Show more (${fmt(data.cell_types.length)} of ${fmt(data.total)}, strongest first)`}
                </button>
              )}
            </>
          )}
        </div>
      )}
    </li>
  );
}

export function PartsTree({
  brain,
  chosen,
  chosenGroup,
  onChoose,
}: {
  brain: PartsBrain;
  chosen: string | null;
  // The group of the part shown close up, opened for it.
  chosenGroup: string | null;
  onChoose: (part: string) => void;
}) {
  const [text, setText] = useState('');
  const [q, setQ] = useState('');
  const single = brain.classes.length === 1;
  const [open, setOpen] = useState<Set<string>>(
    () => new Set(single ? [brain.classes[0].name] : []),
  );
  useEffect(() => {
    const timer = setTimeout(() => setQ(text.trim()), 180);
    return () => clearTimeout(timer);
  }, [text]);
  useEffect(() => {
    if (chosenGroup !== null)
      setOpen((o) => (o.has(chosenGroup) ? o : new Set([...o, chosenGroup])));
  }, [chosenGroup]);
  const found = useJson<PartTypePage>(
    q ? `/api/parts/types?${new URLSearchParams({circuit: brain.circuit, q, limit: '80'})}` : null,
  );
  const words = brain.words;
  return (
    <section className="pt" aria-labelledby="pt-title">
      <header className="pt-head">
        <p className="lab-kicker" id="pt-title">
          The parts
        </p>
        <p className="pt-levels" aria-hidden>
          {single ? `${words.member}s` : `${words.part}s · ${words.member}s`}
        </p>
      </header>
      <label className="pt-search">
        <Search size={14} aria-hidden />
        <span className="visually-hidden">Find a {words.part}</span>
        <input
          type="search"
          value={text}
          placeholder={`Find a ${words.part} among ${fmt(brain.cell_types)}`}
          onChange={(e) => setText(e.target.value)}
          spellCheck={false}
          autoComplete="off"
        />
      </label>
      {q ? (
        <div className="pt-found" aria-live="polite">
          {found.error && <p className="lab-note error">{found.error}</p>}
          {found.data && (
            <>
              <p className="pt-found-line">
                {found.data.total
                  ? `${fmt(found.data.total)} ${found.data.total === 1 ? words.part : `${words.part}s`} contain “${q}”`
                  : `No ${words.part} contains “${q}”.`}
                {found.data.total > found.data.cell_types.length
                  ? `. The first ${found.data.cell_types.length} are listed.`
                  : ''}
              </p>
              <ul className="pt-types flat">
                {found.data.cell_types.map((t) => (
                  <TypeRow
                    key={t.cell_type}
                    brain={brain}
                    type={t}
                    chosen={t.cell_type === chosen}
                    onChoose={onChoose}
                    showGroup={!single}
                  />
                ))}
              </ul>
            </>
          )}
        </div>
      ) : (
        <ul className="pt-classes">
          {brain.classes.map((g) => (
            <ClassRow
              key={g.name}
              brain={brain}
              group={g}
              open={open.has(g.name)}
              toggle={() =>
                setOpen((o) => {
                  const next = new Set(o);
                  if (next.has(g.name)) next.delete(g.name);
                  else next.add(g.name);
                  return next;
                })
              }
              chosen={chosen}
              onChoose={onChoose}
            />
          ))}
        </ul>
      )}
      <p className="pt-foot">
        Counts are {words.member}s, as {fmt(brain.sides.left)} left, {fmt(brain.sides.right)} right
        {brain.sides.other ? ` and ${fmt(brain.sides.other)} on neither side` : ''}.{' '}
        {words.part.charAt(0).toUpperCase() + words.part.slice(1)}s are listed strongest first, by
        the {words.amount} in and out.
      </p>
    </section>
  );
}
