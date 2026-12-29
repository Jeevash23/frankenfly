import {useEffect, useMemo, useState} from 'react';
import {
  EFFECT_WORDS,
  count,
  drawValues,
  familyName,
  familyRows,
  firstBars,
  floorWords,
  keptWords,
  manipulationWords,
  num,
  openLoopBars,
  openingScore,
  percent,
  scanBars,
  scoreNames,
  scoreTitle,
  signed,
  smallestP,
  stackDots,
  standing,
  stripDomain,
  type NullsResult,
  type OpenLoopResult,
  type ScanBar,
  type ScanResult,
  type ScoreStats,
  wiringWords,
} from './lab';
import {useWidth} from './parts';
import {MarkedName, PickButton} from '../parts/Mark';

// The drawings of the three experiment reports, in ink and grey with one red thing: what changed
// most. Numbers sit beside the marks, and a table of the numbers follows each drawing. Bars grow
// to their value and marks arrive once; reduced motion shows them in place.

// "LC10a, LC10b and 4 more at 0.5": the drive in a line.
export function driveLine(drive: {cell_type: string; side: string; value: number}[]): string {
  if (!drive.length) return 'nothing driven';
  const named = drive.map((d) => `${d.cell_type}${d.side !== 'both' ? ` (${d.side})` : ''}`);
  const values = [...new Set(drive.map((d) => d.value))];
  const list =
    named.length > 3
      ? `${named.slice(0, 2).join(', ')} and ${named.length - 2} more`
      : named.join(', ');
  return `${list} at ${values.length === 1 ? values[0] : 'their values'}`;
}

// ---- Open loop ----------------------------------------------------------------------------------

// `brief` is the drawing alone, for a page that already says the result in words (the notebook):
// the first rows, the marked one always among them.
const BRIEF = 6;
export function OpenLoopFigure({result, brief = false}: {result: OpenLoopResult; brief?: boolean}) {
  const drawn = useMemo(() => openLoopBars(result.rows), [result.rows]);
  const {marked} = drawn;
  const bars = brief ? firstBars(drawn.bars, marked, BRIEF) : drawn.bars;
  const manipulated = result.interventions.map((m) => `${m.cell_type} ${manipulationWords(m)}`);
  const hasChange = result.interventions.length > 0;
  return (
    <figure className={`lab-figure open-figure${brief ? ' brief' : ''}`}>
      <p className="lab-sentence" hidden={brief}>
        <span className="lab-kicker">Drive</span> {driveLine(result.drive)}
        <span className="lab-arrow" aria-hidden>
          →
        </span>
        <span className="lab-kicker">Change</span>{' '}
        {manipulated.length ? manipulated.join(', ') : 'nothing'}
        <span className="lab-arrow" aria-hidden>
          →
        </span>
        <span className="lab-kicker">Measure</span> {count(result.types_measured)}{' '}
        {result.types_measured === 1 ? 'cell type' : 'cell types'}
      </p>
      {hasChange && (
        <p className="lab-legend" aria-hidden>
          <span className="key-without" /> without the change
          <span className="key-with" /> with it
          <span className="key-signal" /> the largest change
        </p>
      )}
      <ol className="open-rows">
        {bars.map((b, i) => {
          const isMarked = b.cell_type === marked;
          const lo = Math.min(b.without, b.with);
          const hi = Math.max(b.without, b.with);
          return (
            <li
              key={b.cell_type}
              className={isMarked ? 'marked' : undefined}
              style={{'--i': Math.min(i, 24)} as React.CSSProperties}
            >
              <span className="open-name">
                <PickButton circuit={result.circuit} part={b.cell_type} />
                {b.cell_type}
                {(b.manipulated_type || b.driven) && (
                  <small>{b.manipulated_type ? 'changed by hand' : 'driven'}</small>
                )}
              </span>
              <span className="open-track" aria-hidden>
                <span className="bar-without" style={{transform: `scaleX(${b.without})`}} />
                {hasChange && (
                  <span className="bar-with" style={{transform: `scaleX(${b.with})`}} />
                )}
                {isMarked && (
                  <span
                    className="bar-change"
                    style={{left: `${lo * 100}%`, width: `${Math.max(0.4, (hi - lo) * 100)}%`}}
                  />
                )}
              </span>
              <span className="open-numbers">
                {hasChange ? (
                  <>
                    <span>
                      {num(b.baseline)} → {num(b.manipulated)}
                    </span>
                    <strong>{percent(b.share)}</strong>
                  </>
                ) : (
                  <span>{num(b.baseline)}</span>
                )}
              </span>
            </li>
          );
        })}
      </ol>
      <figcaption>
        Mean activity over the last {result.average_ms} ms of {result.ms} ms, {result.units}.{' '}
        {brief
          ? bars.length < result.rows.length &&
            `${bars.length} of ${result.rows.length} types drawn.`
          : hasChange && marked
            ? `The red segment is the largest change among the types that were not driven or changed by hand.`
            : hasChange
              ? 'No measured type changed.'
              : 'Nothing was changed, so the rows give activity alone.'}
      </figcaption>
      <details className="lab-numbers" hidden={brief}>
        <summary>The numbers</summary>
        <div className="lab-table-wrap" tabIndex={0} role="region" aria-label="The numbers">
          <table className="lab-table">
            <thead>
              <tr>
                <th>Cell type</th>
                <th style={{textAlign: 'right'}}>Neurons (L/R)</th>
                <th style={{textAlign: 'right'}}>Without</th>
                <th style={{textAlign: 'right'}}>With</th>
                <th style={{textAlign: 'right'}}>Change</th>
                <th style={{textAlign: 'right'}}>Left</th>
                <th style={{textAlign: 'right'}}>Right</th>
              </tr>
            </thead>
            <tbody>
              {result.rows.map((r) => (
                <tr key={r.cell_type}>
                  <td>
                    <MarkedName circuit={result.circuit} part={r.cell_type} />
                    {r.manipulated_type ? ' (changed by hand)' : r.driven ? ' (driven)' : ''}
                  </td>
                  <td style={{textAlign: 'right'}}>
                    {r.neurons} ({r.left}/{r.right})
                  </td>
                  <td style={{textAlign: 'right'}}>{num(r.baseline)}</td>
                  <td style={{textAlign: 'right'}}>{num(r.manipulated)}</td>
                  <td style={{textAlign: 'right'}}>{signed(r.change)}</td>
                  <td style={{textAlign: 'right'}}>{signed(r.change_left)}</td>
                  <td style={{textAlign: 'right'}}>{signed(r.change_right)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

// ---- Scan ---------------------------------------------------------------------------------------

// One type's effect on the target: a bar from the middle, with its change beside it.
function ScanBarRow({
  bar,
  circuit,
  rank,
  marked = false,
}: {
  bar: ScanBar;
  circuit: string;
  rank?: number;
  marked?: boolean;
}) {
  return (
    <li
      className={marked ? 'marked' : undefined}
      style={{'--i': Math.min((rank ?? 1) - 1, 24)} as React.CSSProperties}
    >
      <span className="scan-rank">{rank}</span>
      <span className="scan-name">
        <PickButton circuit={circuit} part={bar.cell_type} />
        {bar.cell_type}
      </span>
      <span className="scan-track" aria-hidden>
        <span
          className={bar.extent < 0 ? 'bar-down' : 'bar-up'}
          style={{transform: `scaleX(${Math.abs(bar.extent)})`}}
        />
      </span>
      <span className="open-numbers">
        <span>{signed(bar.change)}</span>
        <strong>{percent(bar.share)}</strong>
      </span>
    </li>
  );
}

export function ScanFigure({result, brief = false}: {result: ScanResult; brief?: boolean}) {
  const {bars, driven, failed} = useMemo(
    () => scanBars(result.rows, result.baseline_target_activity, brief ? BRIEF : 24),
    [result.rows, result.baseline_target_activity, brief],
  );
  const verb =
    result.mode === 'silence'
      ? 'silenced'
      : result.mode === 'scale'
        ? `scaled ×${result.value}`
        : `activated at ${result.value}`;
  return (
    <figure className={`lab-figure scan-figure${brief ? ' brief' : ''}`}>
      <p className="lab-sentence" hidden={brief}>
        <span className="lab-kicker">Drive</span> {driveLine(result.drive)}
        <span className="lab-arrow" aria-hidden>
          →
        </span>
        <span className="lab-kicker">Each type</span> {verb}
        {result.side !== 'both' ? ` (${result.side})` : ''} in turn
        <span className="lab-arrow" aria-hidden>
          →
        </span>
        <span className="lab-kicker">Target</span> {result.target.join(', ')} at{' '}
        {num(result.baseline_target_activity)}
      </p>
      <div className="scan-axis" aria-hidden>
        <span>target falls</span>
        <span>target rises</span>
      </div>
      <ol className="scan-rows">
        {bars.map((b, i) => (
          <ScanBarRow
            key={b.cell_type}
            bar={b}
            circuit={result.circuit}
            rank={i + 1}
            marked={i === 0 && b.change !== 0}
          />
        ))}
      </ol>
      {driven.length > 0 && !brief && (
        <>
          <p className="lab-kicker scan-apart">Driven, so not ranked</p>
          <ol className="scan-rows">
            {driven.map((b) => (
              <ScanBarRow key={b.cell_type} bar={b} circuit={result.circuit} />
            ))}
          </ol>
        </>
      )}
      <figcaption>
        The {bars.length} largest effects among {count(result.types_scanned)} cell types scanned, by
        the change in the targets’ pooled mean activity. The largest is marked in red.
        {driven.length && !brief
          ? ` Changing a driven type also takes away its input, so its effect is partly set by the drive.`
          : ''}
        {failed
          ? ` ${failed} ${failed === 1 ? 'run' : 'runs'} failed and ${failed === 1 ? 'is' : 'are'} listed in the report.`
          : ''}
      </figcaption>
      <details className="lab-numbers">
        <summary>The numbers</summary>
        <div className="lab-table-wrap" tabIndex={0} role="region" aria-label="The numbers">
          <table className="lab-table">
            <thead>
              <tr>
                <th style={{textAlign: 'right'}}>Rank</th>
                <th>Cell type</th>
                <th style={{textAlign: 'right'}}>Neurons</th>
                <th style={{textAlign: 'right'}}>Target activity</th>
                <th style={{textAlign: 'right'}}>Change</th>
              </tr>
            </thead>
            <tbody>
              {[...bars, ...driven].map((r, i) => (
                <tr key={r.cell_type}>
                  <td style={{textAlign: 'right'}}>{r.driven ? '—' : i + 1}</td>
                  <td>
                    <MarkedName circuit={result.circuit} part={r.cell_type} />
                    {r.driven ? ' (driven)' : ''}
                  </td>
                  <td style={{textAlign: 'right'}}>{r.neurons}</td>
                  <td style={{textAlign: 'right'}}>{num(r.target_activity)}</td>
                  <td style={{textAlign: 'right'}}>{signed(r.change)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

// ---- Shuffled wiring ----------------------------------------------------------------------------

const STRIP_H = 54;

// One family's draws on the shared axis: grey dots for the draws (or, without them, the spread the
// statistics give), and the measured circuit as a red mark that arrives from the middle of its
// draws.
function NullStrip({
  values,
  stats,
  domain,
  label,
  axis = false,
}: {
  values: number[] | null;
  stats: ScoreStats;
  domain: [number, number];
  label: string;
  axis?: boolean;
}) {
  const [box, measured] = useWidth<HTMLDivElement>(420);
  const width = Math.max(160, measured);
  const pad = 10;
  const x = (v: number) =>
    pad + ((v - domain[0]) / (domain[1] - domain[0] || 1)) * (width - 2 * pad);
  const mid = STRIP_H / 2 + 4;
  const lanes = useMemo(
    () => (values ? stackDots(values.map(x), 5.2) : []),
    [values, width, domain[0], domain[1]],
  );
  const q = stats.quantiles ?? {};
  const median = q['0.5'] ?? stats.mean ?? 0;
  const real = stats.real;
  const [arrived, setArrived] = useState(false);
  useEffect(() => {
    const frame = requestAnimationFrame(() => setArrived(true));
    return () => cancelAnimationFrame(frame);
  }, []);
  const at = real === null ? null : arrived ? x(real) : x(median);
  const lo = q['0.025'];
  const hi = q['0.975'];
  return (
    <div ref={box} className="null-strip-box">
      <svg className="null-strip" width={width} height={STRIP_H + 8} role="img" aria-label={label}>
        <line className="strip-base" x1={pad} x2={width - pad} y1={mid} y2={mid} />
        {lo !== null && lo !== undefined && hi !== null && hi !== undefined && (
          <line className="strip-range" x1={x(lo)} x2={x(hi)} y1={mid} y2={mid} />
        )}
        {values ? (
          values.map((v, i) => (
            <circle
              key={i}
              className="strip-dot"
              cx={x(v)}
              cy={mid - lanes[i] * 5}
              r={2.3}
              style={{'--i': i % 40} as React.CSSProperties}
            />
          ))
        ) : (
          <>
            {q['0.25'] !== null &&
              q['0.25'] !== undefined &&
              q['0.75'] !== null &&
              q['0.75'] !== undefined && (
                <rect
                  className="strip-box"
                  x={x(q['0.25'])}
                  width={Math.max(1, x(q['0.75']) - x(q['0.25']))}
                  y={mid - 6}
                  height={12}
                />
              )}
          </>
        )}
        <line className="strip-median" x1={x(median)} x2={x(median)} y1={mid - 9} y2={mid + 9} />
        {at !== null && (
          <g className="strip-measured" style={{transform: `translateX(${at}px)`}}>
            <line x1={0} x2={0} y1={8} y2={STRIP_H} />
            <path d="M0 -5 L5 0 L0 5 L-5 0 Z" transform={`translate(0 ${mid})`} />
          </g>
        )}
      </svg>
      {axis && (
        <span className="strip-ends" aria-hidden>
          <span>{num(domain[0])}</span>
          <span>{num(domain[1])}</span>
        </span>
      )}
    </div>
  );
}

// The cell type an open-loop score measures, if it names one.
const scorePart = (score: string) =>
  score.match(/^open_loop\.(?:activity|change)\.(.+)$/)?.[1] ?? null;

function pText(p: number | null | undefined) {
  if (p === null || p === undefined) return '—';
  return p < 0.001 ? '<0.001' : p.toFixed(3);
}

export function NullsFigure({
  result,
  csv,
  circuit = null,
  brief = false,
}: {
  result: NullsResult;
  csv: Record<string, string>[] | null;
  // The strips of the first score alone, as in OpenLoopFigure.
  brief?: boolean;
  // The brain it was run on, so a scored cell type can be highlighted.
  circuit?: string | null;
}) {
  const names = useMemo(() => scoreNames(result), [result]);
  const ours = wiringWords(!!result.edited);
  const [score, setScore] = useState(openingScore(names));
  const [mode, setMode] = useState(result.modes?.[0] ?? 'fixed');
  const groups = useMemo(() => familyRows(result, score, mode), [result, score, mode]);
  const draws = useMemo(() => (csv ? drawValues(csv, score) : null), [csv, score]);
  const [shared, setShared] = useState(true);
  // Every value a row draws: the measured one and its draws (or the range its statistics give).
  const rowValues = (r: {family: string; mode: string; stats: ScoreStats | null}) => {
    const s = r.stats;
    if (!s) return [];
    const out: number[] = s.real !== null ? [s.real] : [];
    const v = draws?.get(`${r.family} ${r.mode}`);
    if (v?.length) out.push(...v);
    else for (const k of ['min', 'max'] as const) if (s[k] !== null) out.push(s[k] as number);
    return out;
  };
  const domain = useMemo(
    () => stripDomain(groups.flatMap((g) => g.rows.flatMap(rowValues))),
    [groups, draws],
  );
  const real = result.comparison.real.scores?.[score];
  if (!names.length)
    return <p className="lab-empty-line">This comparison has no scores to draw.</p>;
  return (
    <figure className={`lab-figure nulls-figure${brief ? ' brief' : ''}`}>
      <div className="nulls-controls" hidden={brief}>
        <label className="lab-field">
          <span className="lab-field-label">Score</span>
          <select value={score} onChange={(e) => setScore(e.target.value)}>
            {names.map((n) => (
              <option key={n} value={n}>
                {scoreTitle(n)}
              </option>
            ))}
          </select>
        </label>
        {result.modes.length > 1 && (
          <div className="segmented" role="group" aria-label="Scoring mode">
            {result.modes.map((m) => (
              <button key={m} type="button" aria-pressed={mode === m} onClick={() => setMode(m)}>
                {m === 'fixed' ? 'Fixed' : 'Re-tuned'}
              </button>
            ))}
          </div>
        )}
        <label className="check-row nulls-shared">
          <input type="checkbox" checked={shared} onChange={(e) => setShared(e.target.checked)} />
          <span>One axis for every kind</span>
        </label>
        {circuit && scorePart(score) && (
          <p className="nulls-pick">
            <PickButton circuit={circuit} part={scorePart(score)!} />
            <span>{scorePart(score)}</span>
          </p>
        )}
        <p className="nulls-real">
          <span className="lab-kicker">{ours.title}</span>
          <strong>{num(real ?? null)}</strong>
        </p>
      </div>
      <p className="lab-legend" aria-hidden>
        <span className="key-dot" /> a shuffled draw
        <span className="key-range" /> middle 95% of draws
        <span className="key-measured" /> {ours.the}
      </p>
      <div className="nulls-groups">
        {groups.map((g) => (
          <section key={g.effect} className="nulls-group" aria-label={EFFECT_WORDS[g.effect].title}>
            <header hidden={brief}>
              <h4>{EFFECT_WORDS[g.effect].title}</h4>
              <p>{EFFECT_WORDS[g.effect].text}</p>
            </header>
            {g.rows.map((r) => {
              const s = r.stats;
              const values = draws?.get(`${r.family} ${r.mode}`) ?? null;
              const kept = keptWords(r.claims);
              return (
                <div className="nulls-row" key={`${r.family}-${r.mode}`}>
                  <div className="nulls-name">
                    <strong>{familyName(r.family)}</strong>
                    <small hidden={brief}>
                      {kept.length ? `Keeps ${kept.join(', ')}` : r.description}
                    </small>
                    <small
                      className={r.draws_with_violations ? 'broke' : undefined}
                      hidden={brief && !r.draws_with_violations}
                    >
                      {r.draws_with_violations
                        ? `${r.draws_with_violations} of ${r.draws} draws broke a claim`
                        : `Every draw kept its claims`}
                      {r.errors ? ` · ${r.errors} failed` : ''}
                    </small>
                  </div>
                  <div className="nulls-plot">
                    {s ? (
                      <NullStrip
                        values={values}
                        stats={s}
                        domain={shared ? domain : stripDomain(rowValues(r))}
                        axis={!shared}
                        label={`${familyName(r.family)}: measured ${num(s.real)}, draws ${num(s.quantiles?.['0.025'])} to ${num(s.quantiles?.['0.975'])}`}
                      />
                    ) : (
                      <p className="lab-empty-line">Not scored.</p>
                    )}
                  </div>
                  {s && (
                    <dl className="nulls-numbers">
                      <div>
                        <dt>Percentile</dt>
                        <dd>{s.percentile === null ? '—' : s.percentile.toFixed(0)}</dd>
                      </div>
                      <div>
                        <dt>p</dt>
                        <dd>{pText(s.p_two_sided)}</dd>
                      </div>
                      <div>
                        <dt>Effect</dt>
                        <dd
                          title={`${ours.short} minus the null mean, in null standard deviations`}
                        >
                          {s.effect_size === null ? '—' : signed(s.effect_size)}
                        </dd>
                      </div>
                      <div className="nulls-standing">
                        <dd>
                          {standing(s)} {floorWords(s)}
                        </dd>
                      </div>
                    </dl>
                  )}
                </div>
              );
            })}
          </section>
        ))}
      </div>
      <div className="null-axis" aria-hidden hidden={!shared}>
        <span className="null-axis-scale">
          <span>{num(domain[0])}</span>
          <span>{scoreTitle(score)}</span>
          <span>{num(domain[1])}</span>
        </span>
      </div>
      <figcaption hidden={brief}>
        Each family shuffles {ours.the} {result.draws} times and keeps some of it. The effect is{' '}
        {ours.value} minus the mean of the draws, in standard deviations of the draws. The wiring
        and weight-placement effects are shown apart and never added. p is two-sided, with the +1
        correction, so with {result.draws} draws the smallest possible p is{' '}
        {smallestP(result.draws) < 0.001
          ? num(smallestP(result.draws))
          : smallestP(result.draws).toFixed(3)}
        .
        {csv
          ? ''
          : ' The per-draw values were not read, so each family shows its middle half as a box.'}
      </figcaption>
      <details className="lab-numbers" hidden={brief}>
        <summary>The numbers</summary>
        <div className="lab-table-wrap" tabIndex={0} role="region" aria-label="The numbers">
          <table className="lab-table">
            <thead>
              <tr>
                <th>Family</th>
                <th style={{textAlign: 'right'}}>Draws</th>
                <th style={{textAlign: 'right'}}>{ours.short}</th>
                <th style={{textAlign: 'right'}}>Null mean</th>
                <th style={{textAlign: 'right'}}>2.5%</th>
                <th style={{textAlign: 'right'}}>97.5%</th>
                <th style={{textAlign: 'right'}}>Percentile</th>
                <th style={{textAlign: 'right'}}>p</th>
                <th style={{textAlign: 'right'}}>Broke a claim</th>
              </tr>
            </thead>
            <tbody>
              {groups.flatMap((g) =>
                g.rows.map((r) => (
                  <tr key={`${r.family}-${r.mode}`}>
                    <td>{familyName(r.family)}</td>
                    <td style={{textAlign: 'right'}}>{r.draws}</td>
                    <td style={{textAlign: 'right'}}>{num(r.stats?.real)}</td>
                    <td style={{textAlign: 'right'}}>{num(r.stats?.mean)}</td>
                    <td style={{textAlign: 'right'}}>{num(r.stats?.quantiles?.['0.025'])}</td>
                    <td style={{textAlign: 'right'}}>{num(r.stats?.quantiles?.['0.975'])}</td>
                    <td style={{textAlign: 'right'}}>{r.stats?.percentile?.toFixed(0) ?? '—'}</td>
                    <td style={{textAlign: 'right'}}>{pText(r.stats?.p_two_sided)}</td>
                    <td style={{textAlign: 'right'}}>{r.draws_with_violations}</td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
