import type {CSSProperties, KeyboardEvent} from 'react';
import type {EditCloseUp, EditMatrix, EditPartner} from '../api.gen';
import {useWidth} from '../lab/parts';
import {amountText, spread, strokeFor, tone} from '../parts/parts';
import {changeText, lineChange, shownPartners, type LineChange} from './edit';

// The two drawings of an edit before it is saved. The close-up is one part with its strongest
// inputs above and outputs below, as on the Parts page, with every line the edit changes in red and
// its number beside it: a cut line is dashed and crossed, a scaled one keeps a faint trace of its
// old width, an invented one is dotted, a removed part is struck through. The matrix shows only the
// cells the edit touches, each grey by its amount before and outlined in red where it changes.

type Words = {part: string; parts: string; member: string; members: string; amount: string};

const signOf = (p: EditPartner) => (p.after > 0 ? p.sign_after : p.sign_before);

function Ending({x, y, sign, red}: {x: number; y: number; sign: number; red: boolean}) {
  const cls = `ed-end${red ? ' red' : ''}`;
  if (sign < 0) return <path className={cls} d={`M${x - 7} ${y}H${x + 7}`} />;
  if (sign === 0) return <circle className={`${cls} ring`} cx={x} cy={y - 3} r={3.2} />;
  return <path className={cls} d={`M${x - 5} ${y - 7}L${x} ${y}L${x + 5} ${y - 7}`} />;
}

const CHANGE_WORDS: Record<LineChange, string> = {
  cut: 'cut',
  scaled: 'scaled',
  added: 'invented',
  resigned: 'sign changed',
  removed: 'removed',
  same: 'unchanged',
};

export function CloseUpFigure({
  closeUp,
  relative,
  words,
  version,
  onPartner,
}: {
  closeUp: EditCloseUp;
  relative: boolean;
  words: Words;
  // Changes when a new preview arrives, so changed lines draw themselves again.
  version: number;
  onPartner?: (part: string, direction: 'in' | 'out') => void;
}) {
  const [box, width] = useWidth<HTMLDivElement>(560);
  const W = Math.max(300, width);
  const narrow = W < 520;
  const room = narrow ? 4 : 6;
  const inputs = shownPartners(closeUp.inputs, room);
  const outputs = shownPartners(closeUp.outputs, room);
  const largest = Math.max(
    1e-12,
    ...[...inputs, ...outputs].map((p) => Math.max(p.before, p.after)),
  );
  const H = 392;
  const cx = W / 2;
  const cy = H / 2;
  const inY = 50;
  const outY = H - 56;
  const margin = narrow ? 44 : 70;
  const xsIn = spread(inputs.length, W, margin);
  const xsOut = spread(outputs.length, W, margin);
  const amount = (v: number) => amountText(v, relative);
  const fit = (s: string, n: number) => {
    const span = n > 1 ? (W - 2 * margin) / (n - 1) : W / 2;
    const chars = Math.max(5, Math.floor(Math.min(span - 8, 2 * margin) / 8.4));
    return s.length > chars ? `${s.slice(0, chars - 1)}…` : s;
  };
  const key = (part: string, direction: 'in' | 'out') => (e: KeyboardEvent) => {
    if (onPartner && (e.key === 'Enter' || e.key === ' ')) {
      e.preventDefault();
      onPartner(part, direction);
    }
  };
  const line = (p: EditPartner, d: string, endX: number, endY: number, i: number) => {
    const kind = lineChange(p);
    const red = kind !== 'same';
    const before = strokeFor(p.before, largest);
    const after = strokeFor(p.after, largest);
    return (
      <g key={`line-${d}`} className={`ed-line ed-${kind}`}>
        {(kind === 'cut' || kind === 'scaled' || kind === 'removed') && (
          <path className="ed-trace" d={d} strokeWidth={before} />
        )}
        {kind === 'cut' || kind === 'removed' ? (
          <path className="ed-gone" d={d} pathLength={1} />
        ) : (
          <path
            className={`ed-path${red ? ' red draw' : ''}`}
            d={d}
            pathLength={1}
            strokeWidth={after}
            style={{'--k': i} as CSSProperties}
          />
        )}
        {kind !== 'cut' && kind !== 'removed' && (
          <Ending
            x={endX}
            y={endY}
            sign={signOf(p)}
            red={kind === 'resigned' || kind === 'added'}
          />
        )}
      </g>
    );
  };
  const label = (p: EditPartner, x: number, y: number) => {
    const kind = lineChange(p);
    return (
      <text className={`ed-count${kind !== 'same' ? ' red' : ''}`} x={x} y={y} textAnchor="middle">
        {kind === 'removed' ? 'removed' : changeText(p, amount)}
        {kind === 'added' && !narrow ? ' invented' : ''}
        {kind === 'resigned'
          ? ` · ${p.sign_after < 0 ? '−' : p.sign_after > 0 ? '+' : 'no sign'}`
          : ''}
      </text>
    );
  };
  const node = (p: EditPartner, x: number, y: number, where: 'above' | 'below', n: number) => {
    const kind = lineChange(p);
    const direction = where === 'above' ? 'in' : 'out';
    return (
      <g
        key={`node-${where}-${p.cell_type}`}
        className={`ed-node partner${kind !== 'same' ? ' changed' : ''}${p.removed ? ' removed' : ''}`}
        role={onPartner ? 'button' : undefined}
        tabIndex={onPartner ? 0 : undefined}
        aria-label={`${p.cell_type}, ${where === 'above' ? 'input' : 'output'}: ${CHANGE_WORDS[kind]}, ${changeText(p, amount)} ${words.amount}${onPartner ? '. Choose to edit this connection' : ''}`}
        onClick={onPartner ? () => onPartner(p.cell_type, direction) : undefined}
        onKeyDown={key(p.cell_type, direction)}
      >
        <title>{p.cell_type}</title>
        <circle cx={x} cy={y} r={13} />
        <circle cx={x} cy={y} r={22} className="ed-hit" />
        {p.removed && <path className="ed-strike" d={`M${x - 11} ${y + 11}L${x + 11} ${y - 11}`} />}
        <text x={x} y={where === 'above' ? y - 22 : y + 30} textAnchor="middle" className="ed-name">
          {fit(p.cell_type, n)}
        </text>
      </g>
    );
  };
  const cutMark = (p: EditPartner, x: number, y: number) =>
    lineChange(p) === 'cut' ? (
      <g key={`cross-${p.cell_type}-${y}`} className="ed-cross">
        <path d={`M${x - 6} ${y - 6}L${x + 6} ${y + 6}M${x + 6} ${y - 6}L${x - 6} ${y + 6}`} />
      </g>
    ) : null;
  const selfChanged = closeUp.self_before !== closeUp.self_after;
  return (
    <div className="ed-closeup" ref={box}>
      <svg
        width={W}
        height={H}
        key={version}
        role="group"
        aria-label={`${closeUp.cell_type} before and after the edit: inputs above, outputs below, changes in red`}
      >
        {inputs.map((p, i) => {
          const endY = cy - 32;
          const d = `M${xsIn[i]} ${inY + 14} C${xsIn[i]} ${inY + 80} ${cx} ${endY - 70} ${cx} ${endY}`;
          return line(p, d, cx, endY + 2, i);
        })}
        {outputs.map((p, i) => {
          const endY = outY - 16;
          const d = `M${cx} ${cy + 28} C${cx} ${cy + 92} ${xsOut[i]} ${endY - 70} ${xsOut[i]} ${endY}`;
          return line(p, d, xsOut[i], endY + 2, i + inputs.length);
        })}
        {inputs.map((p, i) => cutMark(p, (xsIn[i] + cx) / 2, (inY + cy) / 2 - 4))}
        {outputs.map((p, i) => cutMark(p, (xsOut[i] + cx) / 2, (cy + outY) / 2 + 6))}
        {(closeUp.self_before > 0 || closeUp.self_after > 0) && (
          <g className={`ed-self${selfChanged ? ' red' : ''}`}>
            <path
              className={closeUp.self_after > 0 ? 'ed-path' : 'ed-gone'}
              pathLength={1}
              d={`M${cx + 22} ${cy - 14} C${cx + 66} ${cy - 40} ${cx + 66} ${cy + 40} ${cx + 22} ${cy + 14}`}
              strokeWidth={1.4}
            />
            {!narrow && (
              <text className={`ed-count${selfChanged ? ' red' : ''}`} x={cx + 68} y={cy + 4}>
                onto itself{' '}
                {selfChanged
                  ? `${amount(closeUp.self_before)} → ${amount(closeUp.self_after)}`
                  : amount(closeUp.self_after)}
              </text>
            )}
          </g>
        )}
        {inputs.map((p, i) => label(p, xsIn[i], inY + 34))}
        {outputs.map((p, i) => label(p, xsOut[i], outY - 25))}
        {inputs.map((p, i) => node(p, xsIn[i], inY, 'above', inputs.length))}
        {outputs.map((p, i) => node(p, xsOut[i], outY, 'below', outputs.length))}
        <g
          className={`ed-node centre${closeUp.removed ? ' removed' : ''}${closeUp.resigned ? ' resigned' : ''}`}
        >
          <circle cx={cx} cy={cy} r={26} />
          {closeUp.removed && (
            <path className="ed-strike" d={`M${cx - 22} ${cy + 22}L${cx + 22} ${cy - 22}`} />
          )}
          <text
            x={narrow ? cx : cx - 36}
            y={narrow ? cy + 46 : cy + 5}
            textAnchor={narrow ? 'middle' : 'end'}
            className="ed-centre-name"
          >
            {narrow && closeUp.cell_type.length > 14
              ? `${closeUp.cell_type.slice(0, 13)}…`
              : closeUp.cell_type}
          </text>
          {(closeUp.resigned || closeUp.neurons_after !== closeUp.neurons_before) && !narrow && (
            <text x={cx - 36} y={cy + 26} textAnchor="end" className="ed-count red">
              {closeUp.neurons_after !== closeUp.neurons_before
                ? `${closeUp.neurons_before} → ${closeUp.neurons_after} ${words.members}`
                : ''}
              {closeUp.resigned && closeUp.sign_before !== closeUp.sign_after
                ? `${closeUp.neurons_after !== closeUp.neurons_before ? ' · ' : ''}${closeUp.sign_before} → ${closeUp.sign_after}`
                : ''}
            </text>
          )}
        </g>
        {!inputs.length && (
          <text className="ed-none" x={cx} y={inY + 4} textAnchor="middle">
            no inputs
          </text>
        )}
        {!outputs.length && (
          <text className="ed-none" x={cx} y={outY + 4} textAnchor="middle">
            no outputs
          </text>
        )}
      </svg>
    </div>
  );
}

// The cells of the matrix the edit touches. Rows send and columns receive.
export function MatrixFigure({
  matrix,
  relative,
  words,
  version,
}: {
  matrix: EditMatrix;
  relative: boolean;
  words: Words;
  version: number;
}) {
  const [box, width] = useWidth<HTMLDivElement>(560);
  const rows = matrix.rows;
  const columns = matrix.columns;
  const labelW = Math.min(150, Math.max(90, width * 0.24));
  const headH = 104;
  const cell = Math.max(
    18,
    Math.min(40, Math.floor((width - labelW - 24) / Math.max(1, columns.length))),
  );
  const W = labelW + cell * columns.length + 24;
  const H = headH + cell * rows.length + 4;
  const values = matrix.cells.flatMap((c) => [c.before, c.after]).filter((v) => v > 0);
  const largest = Math.max(1e-12, ...values);
  const smallest = values.length ? Math.min(...values) : largest;
  const amount = (v: number) => amountText(v, relative);
  const clip = (s: string, chars: number) => (s.length > chars ? `${s.slice(0, chars - 1)}…` : s);
  const changed = matrix.cells.filter((c) => c.changed);
  return (
    <div className="ed-matrix" ref={box}>
      <svg
        width={W}
        height={H}
        key={version}
        role="img"
        aria-label={`The ${rows.length} by ${columns.length} cells of the matrix this edit touches; ${changed.length} change`}
      >
        {columns.map((c, j) => {
          const x = labelW + j * cell + cell / 2;
          return (
            <text
              key={`c-${c.key}`}
              className={`ed-axis${c.removed ? ' removed' : ''}${c.resigned ? ' resigned' : ''}`}
              transform={`translate(${x + 4} ${headH - 8}) rotate(-50)`}
            >
              <title>{c.key}</title>
              {clip(c.key, 16)}
            </text>
          );
        })}
        {rows.map((r, i) => (
          <text
            key={`r-${r.key}`}
            className={`ed-axis${r.removed ? ' removed' : ''}${r.resigned ? ' resigned' : ''}`}
            x={labelW - 10}
            y={headH + i * cell + cell / 2 + 4}
            textAnchor="end"
          >
            <title>{r.key}</title>
            {clip(r.key, Math.floor(labelW / 7.2))}
          </text>
        ))}
        <rect
          className="ed-frame"
          x={labelW}
          y={headH}
          width={cell * columns.length}
          height={cell * rows.length}
        />
        {matrix.cells.map((c, k) => {
          const x = labelW + c.column * cell;
          const y = headH + c.row * cell;
          const t = tone(c.before, smallest, largest);
          const kind =
            c.before > 0 && c.after === 0
              ? 'cut'
              : c.before === 0 && c.after > 0
                ? 'added'
                : c.before !== c.after
                  ? 'scaled'
                  : c.sign_before !== c.sign_after
                    ? 'resigned'
                    : 'same';
          const inner =
            c.after > 0
              ? Math.max(
                  3,
                  (cell - 6) * Math.sqrt(Math.min(1, c.after / Math.max(c.before, c.after))),
                )
              : 0;
          const row = rows[c.row]?.key ?? '';
          const column = columns[c.column]?.key ?? '';
          return (
            <g
              key={`${c.row}-${c.column}`}
              className={`ed-cell ed-${kind}`}
              style={{'--k': k} as CSSProperties}
            >
              <title>{`${row} onto ${column}: ${c.changed ? `${amount(c.before)} → ${amount(c.after)}` : amount(c.after)} ${words.amount}`}</title>
              {c.before > 0 && (
                <rect
                  className="ed-before"
                  x={x + 1}
                  y={y + 1}
                  width={cell - 2}
                  height={cell - 2}
                  style={{opacity: kind === 'same' || kind === 'resigned' ? t : t * 0.35}}
                />
              )}
              {(kind === 'scaled' || kind === 'added') && inner > 0 && (
                <rect
                  className="ed-after"
                  x={x + (cell - inner) / 2}
                  y={y + (cell - inner) / 2}
                  width={inner}
                  height={inner}
                />
              )}
              {kind !== 'same' && (
                <rect
                  className="ed-outline"
                  x={x + 1.5}
                  y={y + 1.5}
                  width={cell - 3}
                  height={cell - 3}
                />
              )}
              {kind === 'cut' && (
                <path
                  className="ed-slash"
                  d={`M${x + 4} ${y + cell - 4}L${x + cell - 4} ${y + 4}`}
                />
              )}
            </g>
          );
        })}
      </svg>
      <p className="ed-key">
        <span className="ed-key-swatch before" aria-hidden /> {words.amount} before, stronger for
        more
        <span className="ed-key-swatch outline" aria-hidden /> changed by the edit
        <span className="ed-key-swatch slash" aria-hidden /> cut
      </p>
      <p className="ed-caption">
        Rows send and columns receive. Only the {words.parts} the edit names are shown, with the
        strongest partners of any it removes or re-signs. A red square inside a cell is its new
        size.
      </p>
      {changed.length > 0 && (
        <details className="ed-numbers">
          <summary>The numbers</summary>
          <table>
            <thead>
              <tr>
                <th scope="col">From</th>
                <th scope="col">Onto</th>
                <th scope="col">Before</th>
                <th scope="col">After</th>
              </tr>
            </thead>
            <tbody>
              {changed.map((c) => (
                <tr key={`${c.row}-${c.column}`}>
                  <td>{rows[c.row]?.key}</td>
                  <td>{columns[c.column]?.key}</td>
                  <td>{amount(c.before)}</td>
                  <td className="red">
                    {amount(c.after)}
                    {c.sign_before !== c.sign_after && c.after > 0
                      ? ` (${c.sign_after < 0 ? 'inhibits' : c.sign_after > 0 ? 'excites' : 'no sign'})`
                      : ''}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </div>
  );
}
