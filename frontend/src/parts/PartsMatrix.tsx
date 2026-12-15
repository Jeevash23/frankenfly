import {useId, useMemo, useState, type KeyboardEvent} from 'react';
import type {PartsMatrix as MatrixData, Words} from '../api.gen';
import {useWidth} from '../lab/parts';
import {SvgMark} from './Mark';
import {
  SIGN_GLYPH,
  SIGN_WORDS,
  amountText,
  cellSign,
  composition,
  groupLabel,
  groupRuns,
  shareText,
  tone,
  type Sign,
} from './parts';
import {useHighlight} from './useHighlight';

// Who connects to whom between parts, drawn in ink: rows send, columns receive. A cell darkens with
// the amount (log scale), and its shape gives the sign by the circuit's rule: a square excites, a
// hatched square inhibits, a dot has no sign, a half square is mixed. Numbers appear on hover and
// focus, and in the table below. Highlighted parts carry the red diamond beside their names.

const TABLE_ROWS = 400;

type Cell = {i: number; j: number; amount: number; e: number; h: number; u: number; sign: Sign};

export function PartsMatrix({
  data,
  circuit,
  relative,
  words,
  chosen,
  onChooseRow,
  onChooseColumn,
  onChooseCell,
}: {
  data: MatrixData;
  circuit: string;
  relative: boolean;
  words: Words;
  // The part shown close up, outlined where it appears.
  chosen: string | null;
  onChooseRow: (key: string) => void;
  onChooseColumn: (key: string) => void;
  onChooseCell: (row: string, column: string) => void;
}) {
  const uid = useId().replace(/:/g, '');
  const highlight = useHighlight(circuit);
  const [box, width] = useWidth<HTMLDivElement>(820);
  const [active, setActive] = useState<{i: number; j: number} | null>(null);
  const types = data.level === 'cell_type';
  const n = data.rows.length;
  const m = data.columns.length;

  const cells = useMemo(() => {
    const out: Cell[] = data.cells.map(([i, j, amount, e, h, u]) => ({
      i,
      j,
      amount,
      e,
      h,
      u,
      sign: cellSign(e, h, u),
    }));
    return out;
  }, [data]);
  const byPlace = useMemo(() => new Map(cells.map((c) => [`${c.i} ${c.j}`, c])), [cells]);

  // Geometry: a margin for group names, the row names, then the cells; column names above.
  const groupW = types ? 20 : 0;
  const labelW = Math.round(Math.min(types ? 200 : 210, Math.max(118, width * 0.17)));
  // At least 14 px a cell, so the 12 px names never overlap. A wide matrix scrolls sideways.
  const cell = Math.max(
    14,
    Math.min(types ? 30 : 44, Math.floor((width - groupW - labelW - 16) / Math.max(1, m))),
  );
  const top = types ? 132 : 150;
  const x0 = groupW + labelW;
  const svgW = x0 + m * cell + 12;
  const svgH = top + n * cell + 8;
  // Names are cut to fit: row names to their column, column names to the slanted space above.
  const rowChars = Math.max(10, Math.floor((labelW - 22) / 6.6));
  const columnChars = Math.max(10, Math.floor((top - (types ? 40 : 22)) / 0.85 / 6.6));
  const cut = (s: string, chars: number) => (s.length > chars ? `${s.slice(0, chars - 1)}…` : s);
  const short = (s: string) => cut(s, rowChars);
  const name = (key: string) => (types ? key : groupLabel(key, words.group));
  const rowRuns = types ? groupRuns(data.rows) : [];
  const columnRuns = types ? groupRuns(data.columns) : [];
  // One group on both sides says nothing the title does not, so it is not labelled.
  const oneGroup = rowRuns.length <= 1 && columnRuns.length <= 1;
  const fits = (s: string, room: number) => cut(s, Math.max(3, Math.floor(room / 7.4)));

  // The cells change only with the data and the geometry, not with the pointer, so moving over a
  // large matrix redraws its bands and labels and leaves the cells alone.
  const cellNodes = useMemo(
    () => (
      <g
        className="pm-cells"
        key={`${data.rows.length}-${data.columns.length}-${data.block_amount}`}
      >
        {cells.map((c) => {
          const x = x0 + c.j * cell + 1;
          const y = top + c.i * cell + 1;
          const size = cell - 2;
          const t = Math.round(tone(c.amount, data.smallest, data.largest) * 100);
          const fill = `color-mix(in srgb, var(--ink-strong) ${t}%, var(--canvas))`;
          const delay = {'--d': Math.min(60, c.i + c.j)} as React.CSSProperties;
          const part = composition(c.e, c.h, c.u);
          if (part.dot)
            return (
              <circle
                key={`${c.i} ${c.j}`}
                className="pm-cell"
                cx={x + size / 2}
                cy={y + size / 2}
                r={Math.max(1.6, size / 2 - 0.5)}
                style={{...delay, fill}}
              />
            );
          // Excitatory at the top, no sign in the middle (left open), inhibitory hatched at the
          // foot, each in proportion to its share of the cell's amount.
          const hE = size * part.excitatory;
          const hU = size * part.unsigned;
          const hI = size * part.inhibitory;
          return (
            <g key={`${c.i} ${c.j}`} className="pm-cell" style={delay}>
              {hE > 0 && <rect x={x} y={y} width={size} height={hE} style={{fill}} />}
              {hI > 0 && (
                <>
                  <rect x={x} y={y + size - hI} width={size} height={hI} style={{fill}} />
                  <rect
                    x={x}
                    y={y + size - hI}
                    width={size}
                    height={hI}
                    fill={`url(#${uid}-cut)`}
                  />
                </>
              )}
              {hU > 0 && (
                <rect
                  className="pm-open"
                  x={x + 0.5}
                  y={y + 0.5}
                  width={size - 1}
                  height={size - 1}
                  style={{stroke: fill}}
                />
              )}
            </g>
          );
        })}
      </g>
    ),
    [cells, cell, x0, top, data, uid],
  );

  const describe = (i: number, j: number) => {
    const c = byPlace.get(`${i} ${j}`);
    const from = name(data.rows[i].key);
    const to = name(data.columns[j].key);
    if (!c) return {title: `${from} → ${to}`, lines: [`No connection in this circuit.`]};
    const lines = [
      `${amountText(c.amount, relative)} ${words.amount} · ${SIGN_WORDS[c.sign]}`,
      data.rows[i].total > 0
        ? `${shareText(c.amount / data.rows[i].total)} of what ${from} sends here`
        : '',
    ];
    if (c.sign === 'mixed' || (c.e > 0 && c.h > 0))
      lines.push(
        `+${amountText(c.e, relative)} · −${amountText(c.h, relative)} · no sign ${amountText(c.u, relative)}`,
      );
    return {title: `${from} → ${to}`, lines: lines.filter(Boolean)};
  };

  const at = (e: {clientX: number; clientY: number; currentTarget: Element}) => {
    const r = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - r.left - x0;
    const y = e.clientY - r.top - top;
    const i = Math.floor(y / cell);
    const j = Math.floor(x / cell);
    if (x < 0 || y < 0 || i >= n || j >= m) return null;
    return {i, j};
  };
  const keys = (e: KeyboardEvent<SVGSVGElement>) => {
    const move: Record<string, [number, number]> = {
      ArrowUp: [-1, 0],
      ArrowDown: [1, 0],
      ArrowLeft: [0, -1],
      ArrowRight: [0, 1],
    };
    if (e.key in move) {
      e.preventDefault();
      const [di, dj] = move[e.key];
      const from = active ?? {i: 0, j: 0};
      setActive(
        active
          ? {
              i: Math.min(n - 1, Math.max(0, from.i + di)),
              j: Math.min(m - 1, Math.max(0, from.j + dj)),
            }
          : from,
      );
    } else if (e.key === 'Home' || e.key === 'End') {
      e.preventDefault();
      setActive(e.key === 'Home' ? {i: 0, j: 0} : {i: n - 1, j: m - 1});
    } else if (e.key === 'Enter' && active) {
      e.preventDefault();
      onChooseCell(data.rows[active.i].key, data.columns[active.j].key);
    } else if (e.key === 'Escape') setActive(null);
  };
  const shown = active ? describe(active.i, active.j) : null;
  const tipLeft = active ? Math.min(svgW - 220, x0 + (active.j + 1) * cell + 10) : 0;
  const tipTop = active ? top + active.i * cell - 6 : 0;
  const chosenRow = types && chosen ? data.rows.findIndex((r) => r.key === chosen) : -1;
  const chosenColumn = types && chosen ? data.columns.findIndex((c) => c.key === chosen) : -1;

  if (!n || !m)
    return <p className="lab-empty-line">There are no connections between these parts.</p>;

  return (
    <figure className="pm-figure">
      <div className="pm-scroll" ref={box}>
        <div className="pm-canvas" style={{width: svgW}}>
          <svg
            className="pm-svg"
            width={svgW}
            height={svgH}
            role="group"
            aria-roledescription="matrix"
            tabIndex={0}
            aria-label={`Connection matrix, ${n} rows that send and ${m} columns that receive. Arrow keys move between cells and Enter opens one.`}
            aria-describedby={`${uid}-said`}
            onPointerMove={(e) => setActive(at(e))}
            onPointerLeave={() => setActive(null)}
            onClick={(e) => {
              const p = at(e);
              if (p) onChooseCell(data.rows[p.i].key, data.columns[p.j].key);
            }}
            onKeyDown={keys}
            onBlur={() => setActive(null)}
          >
            <defs>
              <pattern
                id={`${uid}-cut`}
                width="4"
                height="4"
                patternUnits="userSpaceOnUse"
                patternTransform="rotate(45)"
              >
                <line x1="0" y1="0" x2="0" y2="4" className="pm-cut-line" />
              </pattern>
            </defs>
            {/* The band of the active row and column, and of the part shown close up. */}
            {active && (
              <g className="pm-band" aria-hidden>
                <rect x={x0} y={top + active.i * cell} width={m * cell} height={cell} />
                <rect x={x0 + active.j * cell} y={top} width={cell} height={n * cell} />
              </g>
            )}
            <rect
              className="pm-frame"
              x={x0 - 0.5}
              y={top - 0.5}
              width={m * cell + 1}
              height={n * cell + 1}
            />
            {rowRuns.slice(1).map((r) => (
              <line
                key={`r${r.start}`}
                className="pm-group-rule"
                x1={groupW}
                x2={x0 + m * cell}
                y1={top + r.start * cell}
                y2={top + r.start * cell}
              />
            ))}
            {columnRuns.slice(1).map((r) => (
              <line
                key={`c${r.start}`}
                className="pm-group-rule"
                x1={x0 + r.start * cell}
                x2={x0 + r.start * cell}
                y1={top - 104}
                y2={top + n * cell}
              />
            ))}
            {rowRuns.map((r) =>
              !oneGroup && r.count * cell >= 44 ? (
                <text
                  key={`rg${r.start}`}
                  className="pm-group"
                  transform={`translate(${groupW - 6} ${top + (r.start + r.count / 2) * cell}) rotate(-90)`}
                  textAnchor="middle"
                >
                  {fits(groupLabel(r.group, words.group), r.count * cell - 8)}
                </text>
              ) : null,
            )}
            {columnRuns.map((r) =>
              !oneGroup && r.count * cell >= 44 ? (
                <text
                  key={`cg${r.start}`}
                  className="pm-group"
                  x={x0 + (r.start + r.count / 2) * cell}
                  y={12}
                  textAnchor="middle"
                >
                  {fits(groupLabel(r.group, words.group), r.count * cell - 8)}
                </text>
              ) : null,
            )}
            {cellNodes}
            {chosenRow >= 0 && (
              <rect
                className="pm-chosen"
                x={x0}
                y={top + chosenRow * cell}
                width={m * cell}
                height={cell}
              />
            )}
            {chosenColumn >= 0 && (
              <rect
                className="pm-chosen"
                x={x0 + chosenColumn * cell}
                y={top}
                width={cell}
                height={n * cell}
              />
            )}
            {active && (
              <rect
                className="pm-active"
                x={x0 + active.j * cell}
                y={top + active.i * cell}
                width={cell}
                height={cell}
              />
            )}
            {data.rows.map((r, i) => {
              const marked = types && highlight.has(r.key);
              const y = top + (i + 0.5) * cell;
              return (
                <g
                  key={`row ${r.key}`}
                  className={`pm-label${marked ? ' marked' : ''}${r.key === chosen ? ' chosen' : ''}${active?.i === i ? ' active' : ''}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    onChooseRow(r.key);
                  }}
                >
                  <title>{`${name(r.key)} · sends ${amountText(r.total, relative)} ${words.amount} here`}</title>
                  {marked && <SvgMark x={groupW + 9} y={y} />}
                  <text x={groupW + 18} y={y} dominantBaseline="central">
                    {short(name(r.key))}
                  </text>
                </g>
              );
            })}
            {data.columns.map((c, j) => {
              const marked = types && highlight.has(c.key);
              const x = x0 + (j + 0.5) * cell;
              return (
                <g
                  key={`column ${c.key}`}
                  className={`pm-label${marked ? ' marked' : ''}${c.key === chosen ? ' chosen' : ''}${active?.j === j ? ' active' : ''}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    onChooseColumn(c.key);
                  }}
                >
                  <title>{`${name(c.key)} · receives ${amountText(c.total, relative)} ${words.amount} here`}</title>
                  {marked && <SvgMark x={x} y={top - 9} />}
                  <text
                    transform={`translate(${x + 3} ${top - 16}) rotate(-58)`}
                    dominantBaseline="central"
                  >
                    {cut(name(c.key), columnChars)}
                  </text>
                </g>
              );
            })}
          </svg>
          {shown && active && (
            <div className="pm-tip" style={{left: Math.max(0, tipLeft), top: tipTop}} aria-hidden>
              <strong>{shown.title}</strong>
              {shown.lines.map((l) => (
                <span key={l}>{l}</span>
              ))}
            </div>
          )}
        </div>
      </div>
      <p className="visually-hidden" id={`${uid}-said`} aria-live="polite">
        {shown ? `${shown.title}. ${shown.lines.join('. ')}.` : ''}
      </p>
      <MatrixKey data={data} relative={relative} words={words} uid={uid} />
      <figcaption>
        Rows send and columns receive. Each cell sums the {words.amount} from the row’s{' '}
        {words.member}s onto the column’s, every connection in the circuit file included.{' '}
        {leftOutText(data, relative, words)}
      </figcaption>
      <details className="lab-numbers">
        <summary>The numbers</summary>
        <NumbersTable data={data} cells={cells} relative={relative} words={words} name={name} />
      </details>
    </figure>
  );
}

function leftOutText(data: MatrixData, relative: boolean, words: Words): string {
  const {rows, columns, amount} = data.left_out;
  const shownShare = data.block_amount > 0 ? data.shown_amount / data.block_amount : 1;
  if (!rows && !columns) return 'Nothing is left out.';
  const parts = [
    rows ? `${rows.toLocaleString('en-GB')} ${rows === 1 ? 'row' : 'rows'}` : '',
    columns ? `${columns.toLocaleString('en-GB')} ${columns === 1 ? 'column' : 'columns'}` : '',
  ].filter(Boolean);
  return `The strongest are shown. ${parts.join(' and ')} with ${amountText(amount, relative)} ${words.amount} are left out, so the drawing holds ${shareText(shownShare)} of the ${words.amount} between these ${words.group === 'group' ? 'groups' : 'classes'}.`;
}

function MatrixKey({
  data,
  relative,
  words,
  uid,
}: {
  data: MatrixData;
  relative: boolean;
  words: Words;
  uid: string;
}) {
  const steps = [0.14, 0.35, 0.57, 0.78, 1];
  const has = {
    excitatory: data.cells.some((c) => c[3] > 0),
    inhibitory: data.cells.some((c) => c[4] > 0),
    unsigned: data.cells.some((c) => c[5] > 0 && (c[3] > 0 || c[4] > 0)),
    dot: data.cells.some((c) => c[3] === 0 && c[4] === 0),
  };
  const shapes: [boolean, string, React.ReactNode][] = [
    [
      has.excitatory,
      'excites',
      <rect key="e" x="1" y="1" width="12" height="12" className="pm-key-ink" />,
    ],
    [
      has.inhibitory,
      'inhibits',
      <g key="h">
        <rect x="1" y="1" width="12" height="12" className="pm-key-ink" />
        <rect x="1" y="1" width="12" height="12" fill={`url(#${uid}-cut)`} />
      </g>,
    ],
    [
      has.unsigned,
      'no sign by the rule',
      <rect key="u" x="1.5" y="1.5" width="11" height="11" className="pm-open pm-key-line" />,
    ],
    [
      has.dot,
      relative ? `${words.amount} only, no sign` : 'no sign at all',
      <circle key="d" cx="7" cy="7" r="6" className="pm-key-ink" />,
    ],
  ];
  return (
    <div className="pm-key" aria-label="Key">
      <div className="pm-key-tone">
        <span className="lab-kicker">{relative ? 'Weight' : 'Synapses'}</span>
        <span className="pm-key-ramp" aria-hidden>
          {steps.map((s) => (
            <i
              key={s}
              style={{
                background: `color-mix(in srgb, var(--ink-strong) ${s * 100}%, var(--canvas))`,
              }}
            />
          ))}
        </span>
        <span className="pm-key-ends">
          {amountText(data.smallest, relative)} to {amountText(data.largest, relative)}, log scale
        </span>
      </div>
      <ul className="pm-key-signs">
        {shapes
          .filter(([shown]) => shown)
          .map(([, text, shape]) => (
            <li key={text}>
              <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden>
                {shape}
              </svg>
              {text}
            </li>
          ))}
        {(has.excitatory ? 1 : 0) + (has.inhibitory ? 1 : 0) + (has.unsigned ? 1 : 0) > 1 && (
          <li>A cell is split by sign, in proportion.</li>
        )}
      </ul>
    </div>
  );
}

function NumbersTable({
  data,
  cells,
  relative,
  words,
  name,
}: {
  data: MatrixData;
  cells: Cell[];
  relative: boolean;
  words: Words;
  name: (key: string) => string;
}) {
  const sorted = [...cells].sort((a, b) => b.amount - a.amount).slice(0, TABLE_ROWS);
  return (
    <div className="lab-table-wrap" tabIndex={0} role="region" aria-label="The numbers">
      <table className="lab-table">
        <thead>
          <tr>
            <th>From</th>
            <th>Onto</th>
            <th style={{textAlign: 'right'}}>{relative ? 'Weight' : 'Synapses'}</th>
            <th style={{textAlign: 'right'}}>Excitatory</th>
            <th style={{textAlign: 'right'}}>Inhibitory</th>
            <th style={{textAlign: 'right'}}>No sign</th>
            <th>Sign</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((c) => (
            <tr key={`${c.i} ${c.j}`}>
              <td>{name(data.rows[c.i].key)}</td>
              <td>{name(data.columns[c.j].key)}</td>
              <td style={{textAlign: 'right'}}>{amountText(c.amount, relative)}</td>
              <td style={{textAlign: 'right'}}>{amountText(c.e, relative)}</td>
              <td style={{textAlign: 'right'}}>{amountText(c.h, relative)}</td>
              <td style={{textAlign: 'right'}}>{amountText(c.u, relative)}</td>
              <td>
                {SIGN_GLYPH[c.sign]} {SIGN_WORDS[c.sign]}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {cells.length > TABLE_ROWS && (
        <p className="lab-hint">
          The {TABLE_ROWS} largest of {cells.length.toLocaleString('en-GB')} cells, in{' '}
          {words.amount}.
        </p>
      )}
    </div>
  );
}
