import {useEffect, useRef, useState, type KeyboardEvent} from 'react';
import {ClipboardCheck} from 'lucide-react';
import type {Job, State} from '../types';
import {when} from '../format';
import {request} from '../api';
import {
  cardLabel,
  columnName,
  earned,
  finishedScorecards,
  gridCell,
  gridKey,
  inOrder,
  keyFor,
  pickCard,
  requestFor,
  resultDetail,
  STATUS_TEXT,
  testUnit,
  type GridMark,
  type ScorecardListing,
} from '../scorecard';
import {jobActive} from '../jobs';

// The validation scorecard: each published perturbation → behavior result against every model scored
// so far, with the measured number. Choosing a cell gives its source, its rule and its caveats.
export function ScorecardPanel({
  state,
  jobs,
  refreshJobs,
  disabled,
  autoScore = false,
  autoScoreDone,
}: {
  state: State | null;
  jobs: Job[];
  refreshJobs: () => void;
  disabled: boolean;
  // Set by the Overview's "Run the scorecard": score the Workbench model once the cards load.
  autoScore?: boolean;
  autoScoreDone?: () => void;
}) {
  const [listing, setListing] = useState<ScorecardListing | null>(null);
  const [error, setError] = useState('');
  const [round, setRound] = useState(0);
  const [engine, setEngine] = useState<'toy' | 'flygym'>('toy');
  const [chosen, setChosen] = useState<string | null>(null);
  const [notice, setNotice] = useState('');
  const current = requestFor(state?.config, engine);
  useEffect(() => {
    let cancelled = false;
    void request<ScorecardListing>('GET', '/api/scorecards').then((r) => {
      if (cancelled) return;
      if (!r.ok) return setError(r.status === 404 ? '' : `Scorecards: ${r.error}`);
      setListing(r.data);
      setError('');
    });
    return () => {
      cancelled = true;
    };
  }, [round]);
  // Reload the cards when a scorecard job finishes.
  const previous = useRef<Job[] | null>(null);
  useEffect(() => {
    if (previous.current && finishedScorecards(previous.current, jobs)) setRound((n) => n + 1);
    previous.current = jobs;
  }, [jobs]);
  const score = async () => {
    setNotice('');
    const r = await request('POST', '/api/scorecards/run', current);
    if (!r.ok) return setNotice(r.error);
    setChosen(keyFor(current));
    setNotice(
      engine === 'toy'
        ? 'Scoring on the toy body in the background; this takes under a minute for a rate model.'
        : 'Scoring on the FlyGym body in the background; this takes several minutes.',
    );
    refreshJobs();
  };
  useEffect(() => {
    if (!autoScore || !listing || !state) return;
    autoScoreDone?.();
    const busy = jobs.some(
      (j) => j.kind === 'scorecard' && j.target === keyFor(current) && jobActive(j),
    );
    if (!disabled && !busy) void score();
  }, [autoScore, !!listing, !!state]);
  if (!listing) return <p className="microcopy">{error || 'Reading the scorecards…'}</p>;
  const running = jobs.some(
    (j) =>
      j.kind === 'scorecard' &&
      j.target === keyFor(current) &&
      ['queued', 'running'].includes(j.status),
  );
  return (
    <section className="panel scorecard-panel" aria-labelledby="scorecard-heading">
      <div className="panel-heading">
        <div>
          <h2 id="scorecard-heading">Model scores</h2>
        </div>
        <span className="subtle-label">Published perturbation → behavior results</span>
      </div>
      <div className="scorecard-body">
        <p className="microcopy">
          Each test manipulates a cell type the way a published experiment did and scores the
          behavior by a rule fixed before any model was scored. A pass shows that this model
          reproduces the result, not that it is a validated fly.
        </p>
        <div className="scorecard-controls">
          <label>
            Body
            <select
              value={engine}
              onChange={(e) => setEngine(e.target.value as 'toy' | 'flygym')}
              aria-label="Body to score on"
            >
              <option value="toy">Toy body (fast)</option>
              <option value="flygym">FlyGym body</option>
            </select>
          </label>
          <button
            className="secondary-button"
            disabled={disabled || !state || running}
            onClick={() => void score()}
          >
            <ClipboardCheck size={14} />
            {running ? 'Scoring…' : 'Score the Workbench model'}
          </button>
        </div>
        {notice && (
          <p className="microcopy" role="status">
            {notice}
          </p>
        )}
        {error && <p className="microcopy">{error}</p>}
        {listing.scorecards.length ? (
          <ScorecardGrid listing={listing} chosen={chosen ?? keyFor(current)} />
        ) : (
          <>
            <p className="scorecard-summary">
              No model has been scored yet. Score the Workbench model, or run{' '}
              <code>scripts/toolkit.py scorecard --all</code>.
            </p>
            <ul className="scorecard-tests">
              {listing.tests.map((t) => (
                <li key={t.id}>
                  {t.title}{' '}
                  <a href={t.source.url} target="_blank" rel="noreferrer">
                    {t.source.citation.split(').')[0]})
                  </a>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </section>
  );
}

// One grid for every model. A cell is chosen by a click or with the arrow keys, and explained below.
function ScorecardGrid({listing, chosen}: {listing: ScorecardListing; chosen: string}) {
  const cards = inOrder(listing.scorecards);
  const first = pickCard(listing.scorecards, chosen)!;
  const scored = (key: string) =>
    Math.max(
      0,
      listing.tests.findIndex((t) =>
        cards.find((c) => c.key === key)?.tests.some((r) => r.id === t.id && r.measured),
      ),
    );
  const [at, setAt] = useState({key: first.key, row: scored(first.key)});
  // A model that has just been scored, or loaded in the Workbench, takes the choice.
  useEffect(() => setAt({key: first.key, row: scored(first.key)}), [first.key]);
  const table = useRef<HTMLTableElement>(null);
  const card = cards.find((c) => c.key === at.key) ?? first;
  const test = listing.tests[at.row];
  const result = card.tests.find((t) => t.id === test.id);
  const onKey = (e: KeyboardEvent) => {
    const moves: Record<string, [number, number]> = {
      ArrowRight: [1, 0],
      ArrowLeft: [-1, 0],
      ArrowDown: [0, 1],
      ArrowUp: [0, -1],
    };
    const move = moves[e.key];
    if (!move) return;
    e.preventDefault();
    const column = Math.min(cards.length - 1, Math.max(0, cards.indexOf(card) + move[0]));
    const row = Math.min(listing.tests.length - 1, Math.max(0, at.row + move[1]));
    setAt({key: cards[column].key, row});
    table.current
      ?.querySelector<HTMLButtonElement>(`[data-cell="${row}:${cards[column].key}"]`)
      ?.focus();
  };
  return (
    <>
      <div className="score-grid-wrap">
        <table className="score-grid" ref={table} role="grid" aria-label="Tests by model">
          <thead>
            <tr>
              <th scope="col">Published result</th>
              {cards.map((c) => {
                const [name, rest] = columnName(c);
                return (
                  <th scope="col" key={c.key}>
                    {name}
                    <small>{rest}</small>
                    {c.version !== listing.version && <small>older tests</small>}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody onKeyDown={onKey}>
            {listing.tests.map((t, row) => (
              <tr key={t.id}>
                <th scope="row">
                  {t.title}
                  {testUnit(cards, t.id) && <small>{testUnit(cards, t.id)}</small>}
                </th>
                {cards.map((c) => {
                  const r = c.tests.find((x) => x.id === t.id);
                  const {mark, number} = gridCell(r);
                  const here = c.key === card.key && row === at.row;
                  const quiet = !!r?.by_construction || !r?.measured;
                  return (
                    <td key={c.key}>
                      <button
                        type="button"
                        className={quiet ? 'quiet' : undefined}
                        data-cell={`${row}:${c.key}`}
                        tabIndex={here ? 0 : -1}
                        aria-pressed={here}
                        aria-label={`${cardLabel(c)}: ${r ? STATUS_TEXT[r.status] : 'No result'}${r?.by_construction ? ' by construction' : ''}${number ? `, ${number}` : ''}`}
                        onClick={() => setAt({key: c.key, row})}
                      >
                        {mark && <Mark kind={mark} />}
                        {number}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">Passes that are not by construction, of the tests scored</th>
              {cards.map((c) => (
                <td key={c.key}>
                  {earned(c)} of {c.summary.scored}
                </td>
              ))}
            </tr>
          </tfoot>
        </table>
      </div>
      <p className="score-key" aria-hidden>
        {gridKey(cards).map(([kind, words]) => (
          <span key={kind}>
            <Mark kind={kind} /> {words}
          </span>
        ))}
        <span className="quiet">
          Grey numbers follow from how the model was built, not from its wiring
        </span>
      </p>
      <section className="score-detail" aria-live="polite" aria-label="The chosen result">
        <p className="lab-kicker">{cardLabel(card)}</p>
        <h3>{test.title}</h3>
        {result ? (
          <p className="score-measured">
            <strong>{STATUS_TEXT[result.status]}.</strong> {resultDetail(result)}
          </p>
        ) : (
          <p className="score-measured">This model was scored without this test.</p>
        )}
        {result?.by_construction && <p>By construction: {result.by_construction}</p>}
        <p>
          {test.source.finding}{' '}
          <a href={test.source.url} target="_blank" rel="noreferrer">
            {test.source.citation}
          </a>
        </p>
        <p>
          <strong>Rule:</strong> {(result ?? test).rule}
        </p>
        {(result ?? test).caveats.map((c) => (
          <p key={c} className="microcopy">
            {c}
          </p>
        ))}
        <p className="microcopy">
          {card.seeds.length} seeds, {card.duration_s} s trials, scored {when(card.created)}
          {card.version !== listing.version ? ' with an older version of the tests' : ''}.
        </p>
      </section>
    </>
  );
}

// A result's mark. Full is a pass, half is in part, hollow is by construction. A run that broke has a
// mark of its own, so that it is not read as a model that failed.
function Mark({kind}: {kind: GridMark}) {
  return (
    <svg className="score-mark" viewBox="0 0 12 12" width={12} height={12} aria-hidden>
      {(kind === 'pass' || kind === 'hollow' || kind === 'partial') && (
        <circle cx={6} cy={6} r={4.2} className={kind === 'pass' ? 'full' : undefined} />
      )}
      {kind === 'partial' && <path className="full" d="M6 1.8a4.2 4.2 0 0 0 0 8.4Z" />}
      {kind === 'fail' && <path d="M2.5 2.5l7 7M9.5 2.5l-7 7" />}
      {kind === 'not_testable' && <path d="M3 6h6" />}
      {kind === 'error' && <path d="M6 1.5v5.5M6 9v1.5" />}
      {kind === 'inconclusive' && <path d="M3.8 4.2a2.2 2.2 0 1 1 3.4 1.8Q6 6.8 6 7.8M6 9.4v1.4" />}
      {kind === 'blocked' && <path d="M3 9l6-6" />}
    </svg>
  );
}
