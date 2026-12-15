import type {KeyboardEvent} from 'react';
import {ArrowRight} from 'lucide-react';
import type {Partner, PartDetail, PartsBrain} from '../api.gen';
import {routeHash} from '../route';
import {labelParts} from '../lab/lab';
import {useWidth} from '../lab/parts';
import {PickButton, SvgMark} from './Mark';
import {
  SIGN_WORDS,
  amountText,
  cellSign,
  groupLabel,
  shareText,
  spread,
  strokeFor,
  type Sign,
} from './parts';
import {useHighlight} from './useHighlight';

// One part close up: what it is, and its strongest inputs and outputs as a small drawing in the
// manner of the front page's poke. Inputs come from above and outputs leave below; a line's width
// follows its amount and its end gives the sign, an arrow for excitation, a bar for inhibition and
// a small ring where the circuit's rule gives no sign.

const SHOWN = 6;

function Tag({value}: {value: string}) {
  const {tag, rest} = labelParts(value);
  return (
    <>
      {tag && (
        <span className="lab-tag" data-kind={tag}>
          {tag}
        </span>
      )}
      {rest && <span className="pc-tag-rest">{rest}</span>}
    </>
  );
}

// The end of a line at (x, y), arriving downward.
function Ending({x, y, sign}: {x: number; y: number; sign: Sign}) {
  if (sign === 'inhibitory') return <path className="pc-end" d={`M${x - 7} ${y}H${x + 7}`} />;
  if (sign === 'unsigned') return <circle className="pc-end ring" cx={x} cy={y - 3} r={3.2} />;
  const arrow = <path className="pc-end" d={`M${x - 5} ${y - 7}L${x} ${y}L${x + 5} ${y - 7}`} />;
  if (sign === 'mixed')
    return (
      <>
        {arrow}
        <path className="pc-end" d={`M${x - 6} ${y + 3}H${x + 6}`} />
      </>
    );
  return arrow;
}

// "311 synapses in from 29 cell types, none out", in a line.
function inOut(detail: PartDetail, relative: boolean, words: PartsBrain['words']): string {
  const types = (n: number) =>
    `${n.toLocaleString('en-GB')} ${n === 1 ? words.part : `${words.part}s`}`;
  const incoming = detail.input_types
    ? `${amountText(detail.weight_in, relative)} ${words.amount} in from ${types(detail.input_types)}`
    : `Nothing in`;
  const outgoing = detail.output_types
    ? `${amountText(detail.weight_out, relative)} out to ${types(detail.output_types)}`
    : 'nothing out in this circuit';
  const self =
    detail.self_amount > 0 ? `, ${amountText(detail.self_amount, relative)} onto itself` : '';
  return `${incoming}, ${outgoing}${self}.`;
}

export function PartCloseUp({
  detail,
  brain,
  running,
  onChoose,
  onShowGroup,
}: {
  detail: PartDetail;
  brain: PartsBrain;
  // The circuit is the one the Live circuit runs now.
  running: boolean;
  onChoose: (part: string) => void;
  onShowGroup: (group: string) => void;
}) {
  const circuit = brain.circuit;
  const highlight = useHighlight(circuit);
  const words = brain.words;
  const relative = brain.relative;
  const [box, width] = useWidth<HTMLDivElement>(560);
  const W = Math.max(300, width);
  const narrow = W < 520;
  const shown = narrow ? 4 : SHOWN;
  const inputs = detail.inputs.filter((p) => p.cell_type !== detail.cell_type).slice(0, shown);
  const outputs = detail.outputs.filter((p) => p.cell_type !== detail.cell_type).slice(0, shown);
  const largest = Math.max(1e-12, ...[...inputs, ...outputs].map((p) => p.amount));
  const H = 372;
  const cx = W / 2;
  const cy = H / 2;
  const inY = 46;
  const outY = H - 52;
  const xsIn = spread(inputs.length, W, narrow ? 44 : 70);
  const xsOut = spread(outputs.length, W, narrow ? 44 : 70);
  // Names are cut to the room between neighbours; the full name is in the node's label.
  const room = (n: number) => (n > 1 ? (W - 2 * (narrow ? 44 : 70)) / (n - 1) : W / 2);
  const fit = (s: string, n: number) => {
    // A name at the edge has only its margin on the outer side.
    const chars = Math.max(5, Math.floor(Math.min(room(n), 2 * (narrow ? 44 : 70)) / 7.6));
    return s.length > chars ? `${s.slice(0, chars - 1)}…` : s;
  };
  const cut = (s: string) => (narrow && s.length > 14 ? `${s.slice(0, 13)}…` : s);
  const choose = (part: string) => (e: KeyboardEvent) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      onChoose(part);
    }
  };
  const glyph = (p: Partner) => {
    const s = cellSign(p.excitatory, p.inhibitory, p.unsigned);
    return s === 'excitatory' ? '+' : s === 'inhibitory' ? '−' : s === 'mixed' ? '±' : '';
  };
  const partnerNode = (p: Partner, x: number, y: number, label: 'above' | 'below', k: number) => {
    const marked = highlight.has(p.cell_type);
    return (
      <g
        key={`${label}-${p.cell_type}`}
        className="pc-node partner"
        role="button"
        tabIndex={0}
        aria-label={`Open ${p.cell_type}${marked ? ', highlighted' : ''}: ${amountText(p.amount, relative)} ${words.amount}, ${SIGN_WORDS[cellSign(p.excitatory, p.inhibitory, p.unsigned)]}`}
        onClick={() => onChoose(p.cell_type)}
        onKeyDown={choose(p.cell_type)}
        style={{'--k': k} as React.CSSProperties}
      >
        <title>{p.cell_type}</title>
        <circle cx={x} cy={y} r={13} />
        <circle cx={x} cy={y} r={22} className="pc-hit" />
        {marked && <SvgMark x={x + 15} y={y - 13} />}
        <text x={x} y={label === 'above' ? y - 22 : y + 30} textAnchor="middle" className="pc-name">
          {fit(p.cell_type, label === 'above' ? inputs.length : outputs.length)}
        </text>
      </g>
    );
  };
  const centreMarked = highlight.has(detail.cell_type);
  const sideWords =
    detail.other > 0
      ? `${detail.left} left, ${detail.right} right, ${detail.other} on neither side`
      : `${detail.left} left, ${detail.right} right`;

  return (
    <section className="pc" aria-labelledby="pc-title">
      <div className="pc-text">
        <p className="lab-kicker">
          {words.part} · {groupLabel(detail.super_class, words.group)}
        </p>
        <div className="pc-title-row">
          <h2 id="pc-title" className="pc-title" tabIndex={-1}>
            {detail.cell_type}
          </h2>
          <PickButton circuit={circuit} part={detail.cell_type} className="large" />
          {centreMarked && <span className="pc-marked">highlighted</span>}
        </div>
        <dl className="pc-facts">
          <div>
            <dt>{words.member === 'node' ? 'Nodes' : 'Neurons'}</dt>
            <dd>
              <strong>{detail.neurons.toLocaleString('en-GB')}</strong> · {sideWords}
            </dd>
          </div>
          <div>
            <dt>Transmitter</dt>
            <dd>
              {detail.transmitters.every((t) => t.name === 'unknown' || !t.name)
                ? 'None in the data'
                : detail.transmitters
                    .slice(0, 4)
                    .map((t) => `${t.name} ${t.neurons}`)
                    .join(', ')}
              {detail.transmitters.length > 4 ? ` and ${detail.transmitters.length - 4} more` : ''}
              <span className="pc-label">
                <Tag value={brain.labels.transmitters} />
              </span>
            </dd>
          </div>
          <div>
            <dt>Sign</dt>
            <dd>
              {detail.sign === 'unsigned' ? 'none by the circuit’s rule' : detail.sign}
              <span className="pc-label">
                <Tag value={brain.labels.signs} />
              </span>
            </dd>
          </div>
          <div>
            <dt>In and out</dt>
            <dd>{inOut(detail, relative, words)}</dd>
          </div>
          {detail.cell_classes.length > 0 && !relative && (
            <div>
              <dt>Cell class</dt>
              <dd>{detail.cell_classes.map((c) => c.replace(/_/g, ' ')).join(', ')}</dd>
            </div>
          )}
        </dl>
        <ul className="pc-links">
          <li>
            <a href={routeHash('explorer', {type: detail.cell_type, graph: circuit})}>
              Explore its wiring <ArrowRight size={13} aria-hidden />
            </a>
          </li>
          <li>
            <a href={routeHash('openloop', {circuit, drive: detail.cell_type})}>
              Drive it in Open loop <ArrowRight size={13} aria-hidden />
            </a>
          </li>
          <li>
            <a href={routeHash('openloop', {circuit, silence: detail.cell_type})}>
              Silence it in Open loop <ArrowRight size={13} aria-hidden />
            </a>
          </li>
          <li>
            <a
              href={routeHash('edit', {
                parent: circuit,
                focus: detail.cell_type,
              })}
            >
              Edit it in a copy of this brain <ArrowRight size={13} aria-hidden />
            </a>
          </li>
          {running && (
            <li>
              <a href={routeHash('circuit', {type: detail.cell_type})}>
                See it in the Live circuit <ArrowRight size={13} aria-hidden />
              </a>
            </li>
          )}
          <li>
            <button
              type="button"
              className="text-button"
              onClick={() => onShowGroup(detail.super_class)}
            >
              Its {words.group} in the matrix <ArrowRight size={13} aria-hidden />
            </button>
          </li>
        </ul>
      </div>
      <div className="pc-drawing" ref={box}>
        <svg
          width={W}
          height={H}
          role="group"
          aria-label={`${detail.cell_type}, its strongest inputs above and outputs below`}
          key={detail.cell_type}
        >
          {inputs.map((p, i) => {
            const sign = cellSign(p.excitatory, p.inhibitory, p.unsigned);
            const endY = cy - 30;
            return (
              <g key={`in-${p.cell_type}`} className={`pc-edge-group sign-${sign}`}>
                <path
                  className="pc-edge"
                  pathLength={1}
                  d={`M${xsIn[i]} ${inY + 14} C${xsIn[i]} ${inY + 80} ${cx} ${endY - 70} ${cx} ${endY}`}
                  strokeWidth={strokeFor(p.amount, largest)}
                  style={{'--k': i} as React.CSSProperties}
                />
                <Ending x={cx} y={endY + 2} sign={sign} />
                <text className="pc-count" x={xsIn[i]} y={inY + 32} textAnchor="middle">
                  {`${glyph(p)} ${amountText(p.amount, relative)}`.trim()}
                  {!narrow && ` · ${shareText(p.share)}`}
                </text>
              </g>
            );
          })}
          {outputs.map((p, i) => {
            const sign = cellSign(p.excitatory, p.inhibitory, p.unsigned);
            const endY = outY - 16;
            return (
              <g key={`out-${p.cell_type}`} className={`pc-edge-group sign-${sign}`}>
                <path
                  className="pc-edge"
                  pathLength={1}
                  d={`M${cx} ${cy + 26} C${cx} ${cy + 90} ${xsOut[i]} ${endY - 70} ${xsOut[i]} ${endY}`}
                  strokeWidth={strokeFor(p.amount, largest)}
                  style={{'--k': i + inputs.length} as React.CSSProperties}
                />
                <Ending x={xsOut[i]} y={endY + 2} sign={sign} />
                <text className="pc-count" x={xsOut[i]} y={outY - 23} textAnchor="middle">
                  {`${glyph(p)} ${amountText(p.amount, relative)}`.trim()}
                  {!narrow && ` · ${shareText(p.share)}`}
                </text>
              </g>
            );
          })}
          {detail.self_amount > 0 && (
            <g className="pc-self">
              <path
                className="pc-edge"
                pathLength={1}
                d={`M${cx + 20} ${cy - 14} C${cx + 64} ${cy - 40} ${cx + 64} ${cy + 40} ${cx + 20} ${cy + 14}`}
                strokeWidth={1.4}
              />
              {!narrow && (
                <text className="pc-count" x={cx + 66} y={cy + 4}>
                  onto itself {amountText(detail.self_amount, relative)}
                </text>
              )}
            </g>
          )}
          {inputs.map((p, i) => partnerNode(p, xsIn[i], inY, 'above', i))}
          {outputs.map((p, i) => partnerNode(p, xsOut[i], outY, 'below', i + inputs.length))}
          <g className={`pc-node centre${centreMarked ? ' marked' : ''}`}>
            <circle cx={cx} cy={cy} r={24} />
            {centreMarked && <SvgMark x={cx + 27} y={cy - 22} size={11} />}
            <text
              x={narrow ? cx : cx - 34}
              y={narrow ? cy + 44 : cy + 5}
              textAnchor={narrow ? 'middle' : 'end'}
              className="pc-centre-name"
            >
              {cut(detail.cell_type)}
            </text>
          </g>
          {!inputs.length && (
            <text className="pc-none" x={cx} y={inY + 4} textAnchor="middle">
              no inputs in this circuit
            </text>
          )}
          {!outputs.length && (
            <text className="pc-none" x={cx} y={outY + 4} textAnchor="middle">
              no outputs in this circuit
            </text>
          )}
        </svg>
        <p className="pc-key">
          {inputs.length
            ? `The ${inputs.length} strongest of ${detail.input_types.toLocaleString('en-GB')} inputs above. `
            : ''}
          {outputs.length
            ? `The ${outputs.length} strongest of ${detail.output_types.toLocaleString('en-GB')} outputs below. `
            : ''}{' '}
          Line width follows {words.amount}. An arrow excites, a bar inhibits and a ring has no
          sign. Choose one to open it.
        </p>
      </div>
    </section>
  );
}
