import {useEffect, useMemo, useState, type KeyboardEvent} from 'react';
import {ArrowRight} from 'lucide-react';
import type {Job} from '../types';
import {request} from '../api';
import {routeHash} from '../route';
import {num, percent, relative, type OpenLoopResult} from '../lab/lab';
import {useWidth} from '../lab/parts';
import {useExperiment} from '../lab/useExperiment';
import {availablePathways, edgeWidth, pokeRequest, pokeSentence, type Pathway} from './poke';

type Link = {synapses: number; sign: number};
type Partners = {rows: {cell_type: string; synapses: number; sign: number}[]};

// The connections the drawing shows, from the explorer: the input's synapses onto each choice, and
// each choice's synapses onto the target, with their signs. Read once per brain.
function useLinks(pathway: Pathway | null) {
  const [links, setLinks] = useState<{
    from: Record<string, Link>;
    onto: Record<string, Link>;
  } | null>(null);
  useEffect(() => {
    setLinks(null);
    if (!pathway) return;
    let cancelled = false;
    const base = {
      graph: pathway.circuit,
      threshold: String(pathway.threshold),
      other_transmitters: pathway.others,
      limit: '500',
    };
    const from = new URLSearchParams({
      ...base,
      query: pathway.input.types.join(','),
      direction: 'downstream',
    });
    const onto = new URLSearchParams({...base, query: pathway.target.type, direction: 'upstream'});
    void Promise.all([
      request<Partners>('GET', `/api/explore/partners?${from}`),
      request<Partners>('GET', `/api/explore/partners?${onto}`),
    ]).then(([a, b]) => {
      if (cancelled) return;
      const pick = (r: typeof a) =>
        Object.fromEntries(
          (r.ok ? r.data.rows : []).map((row) => [
            row.cell_type,
            {synapses: row.synapses, sign: row.sign},
          ]),
        );
      setLinks({from: pick(a), onto: pick(b)});
    });
    return () => {
      cancelled = true;
    };
  }, [pathway]);
  return links;
}

const fmt = (n: number) => n.toLocaleString('en-GB');
const signWord = (sign: number) => (sign > 0 ? '+' : sign < 0 ? '−' : '0');

// The small poke under the plates: choose a brain, silence one cell type of a short pathway, and
// the model answers. It uses the same open-loop job as the Open loop page.
export function Poke({
  circuits,
  jobs,
  jobsLoaded,
  refreshJobs,
}: {
  circuits: string[] | null;
  jobs: Job[];
  jobsLoaded: boolean;
  refreshJobs: () => void;
}) {
  const pathways = useMemo(() => availablePathways(circuits ?? []), [circuits]);
  const [key, setKey] = useState<string | null>(null);
  const pathway = pathways.find((p) => p.key === key) ?? pathways[0] ?? null;
  const [silenced, setSilenced] = useState<string | null>(null);
  const run = useExperiment('poke', jobs, jobsLoaded, refreshJobs);
  const links = useLinks(pathway);
  const [box, width] = useWidth<HTMLDivElement>(640);
  // Answers already given, by brain and cell type, so a second click is instant.
  const [answers, setAnswers] = useState<Record<string, OpenLoopResult>>({});
  const summary = run.detail?.summary as unknown as OpenLoopResult | undefined;
  useEffect(() => {
    if (!summary || summary.circuit === undefined) return;
    const silencedType = summary.interventions?.[0]?.cell_type;
    if (silencedType) setAnswers((a) => ({...a, [`${summary.circuit}|${silencedType}`]: summary}));
  }, [summary]);

  if (!circuits || !pathway) return null;
  const answer = silenced ? answers[`${pathway.circuit}|${silenced}`] : undefined;
  const waiting =
    !!silenced &&
    !answer &&
    (run.sending || (!!run.job && ['queued', 'running'].includes(run.job.status)));
  const failed = !!silenced && !answer && !waiting && (run.error || run.job?.status === 'failed');
  const poke = (type: string) => {
    setSilenced(type);
    if (answers[`${pathway.circuit}|${type}`]) return;
    void run.submit('/api/experiments/open-loop', pokeRequest(pathway, type));
  };
  const keys = (type: string) => (e: KeyboardEvent) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      poke(type);
    }
  };

  // The drawing: the input at the top, the choices in a row, the target at the foot.
  const W = Math.max(300, width);
  // On a phone the notes under the nodes would run into each other; they stay in the labels.
  const narrow = W < 520;
  const H = 372;
  const inX = W / 2;
  const inY = 36;
  const rowY = 168;
  const outY = 334;
  const n = pathway.choices.length;
  const xs = pathway.choices.map((_, i) => ((i + 0.5) * W) / n);
  const target = answer?.rows.find((r) => r.cell_type === pathway.target.type);
  const self = answer?.rows.find((r) => r.cell_type === silenced);

  return (
    <section className="poke" aria-labelledby="poke-title">
      <p className="front-label">Poke a brain</p>
      <h2 id="poke-title" className="front-heading">
        Silence one cell type, and ask the model.
      </h2>
      {pathways.length > 1 && (
        <div className="segmented poke-brains" role="group" aria-label="Brain">
          {pathways.map((p) => (
            <button
              key={p.key}
              type="button"
              aria-pressed={p.key === pathway.key}
              onClick={() => {
                setKey(p.key);
                setSilenced(null);
              }}
            >
              {p.name}
            </button>
          ))}
        </div>
      )}
      <div className="poke-layout">
        <div className="poke-drawing" ref={box} data-waiting={waiting ? '' : undefined}>
          <svg
            width={W}
            height={H}
            role="group"
            aria-label={`Pathway from ${pathway.input.label} to ${pathway.target.label}`}
          >
            {pathway.choices.map((c, i) => {
              const a = links?.from[c.type];
              const b = links?.onto[c.type];
              const off = silenced === c.type;
              return (
                <g key={c.type} className={`poke-edges${off ? ' off' : ''}`}>
                  <path
                    className={`poke-edge${a ? '' : ' none'}`}
                    d={`M${inX} ${inY + 18} C${inX} ${inY + 80} ${xs[i]} ${rowY - 80} ${xs[i]} ${rowY - 18}`}
                    strokeWidth={edgeWidth(a?.synapses ?? 0)}
                  />
                  <path
                    className={`poke-edge${b ? '' : ' none'}`}
                    d={`M${xs[i]} ${rowY + 62} C${xs[i]} ${rowY + 112} ${inX} ${outY - 72} ${inX} ${outY - 20}`}
                    strokeWidth={edgeWidth(b?.synapses ?? 0)}
                  />
                  {links && (
                    <>
                      <text className="poke-count" x={xs[i] + 7} y={rowY - 30}>
                        {a ? `${signWord(a.sign)} ${fmt(a.synapses)}` : 'none'}
                      </text>
                      <text className="poke-count" x={xs[i] + 7} y={rowY + 80}>
                        {b ? `${signWord(b.sign)} ${fmt(b.synapses)}` : 'no direct link'}
                      </text>
                    </>
                  )}
                </g>
              );
            })}
            <g className="poke-node input">
              <circle cx={inX} cy={inY} r={17} />
              <text x={inX + 26} y={inY - 2} className="poke-name">
                {pathway.input.label}
              </text>
              <text x={inX + 26} y={inY + 14} className="poke-note">
                driven at {pathway.input.value}
              </text>
            </g>
            {pathway.choices.map((c, i) => {
              const off = silenced === c.type;
              return (
                <g
                  key={c.type}
                  className={`poke-node choice${off ? ' off' : ''}`}
                  role="button"
                  tabIndex={0}
                  aria-pressed={off}
                  aria-label={`Silence ${c.label}, ${c.note}`}
                  onClick={() => poke(c.type)}
                  onKeyDown={keys(c.type)}
                >
                  <circle cx={xs[i]} cy={rowY} r={17} />
                  {off && (
                    <path
                      className="poke-cross"
                      d={`M${xs[i] - 7} ${rowY - 7}L${xs[i] + 7} ${rowY + 7}M${xs[i] + 7} ${rowY - 7}L${xs[i] - 7} ${rowY + 7}`}
                    />
                  )}
                  <circle cx={xs[i]} cy={rowY} r={26} className="poke-hit" />
                  <text x={xs[i]} y={rowY + 36} textAnchor="middle" className="poke-name">
                    {c.label}
                  </text>
                  <text x={xs[i]} y={rowY + 52} textAnchor="middle" className="poke-note">
                    {off ? 'silenced' : narrow ? '' : c.note}
                  </text>
                </g>
              );
            })}
            <g className={`poke-node target${answer ? ' answered' : ''}`}>
              <circle cx={inX} cy={outY} r={19} />
              <text x={inX + 28} y={outY - 2} className="poke-name">
                {pathway.target.label}
              </text>
              {!narrow && (
                <text x={inX + 28} y={outY + 14} className="poke-note">
                  {pathway.target.note}
                </text>
              )}
            </g>
          </svg>
          <p className="poke-key">
            Line width follows synapse count. Signs are <span>+</span> excites and{' '}
            <span>{'−'}</span> inhibits.
          </p>
        </div>
        <div className="poke-answer" aria-live="polite">
          {!silenced && (
            <p className="poke-prompt">
              Choose one of the four cell types in the middle. The model runs twice, with it and
              without it, and says what happened to {pathway.target.label}.
            </p>
          )}
          {waiting && (
            <p className="poke-prompt waiting">
              <span className="poke-dot" aria-hidden /> Asking the model…
            </p>
          )}
          {failed && (
            <p className="lab-note error">{run.error || run.job?.error || 'The run failed.'}</p>
          )}
          {answer && target && (
            <div className="poke-result" key={`${pathway.circuit}|${silenced}`}>
              <p className="poke-sentence">
                {pokeSentence(pathway.target.label, target.baseline, target.manipulated, num)}
              </p>
              <div className="poke-bars" aria-hidden>
                {(() => {
                  const scale = Math.max(target.baseline, target.manipulated, 1e-12);
                  const lo = Math.min(target.baseline, target.manipulated) / scale;
                  const hi = Math.max(target.baseline, target.manipulated) / scale;
                  return (
                    <>
                      <span
                        className="bar-without"
                        style={{transform: `scaleX(${target.baseline / scale})`}}
                      />
                      <span
                        className="bar-with"
                        style={{transform: `scaleX(${target.manipulated / scale})`}}
                      />
                      <span
                        className="bar-change"
                        style={{left: `${lo * 100}%`, width: `${Math.max(0.6, (hi - lo) * 100)}%`}}
                      />
                    </>
                  );
                })()}
              </div>
              <dl className="poke-numbers">
                <div>
                  <dt>Without</dt>
                  <dd>{num(target.baseline)}</dd>
                </div>
                <div>
                  <dt>
                    With {silenced && pathway.choices.find((c) => c.type === silenced)?.label}{' '}
                    silenced
                  </dt>
                  <dd>{num(target.manipulated)}</dd>
                </div>
                <div>
                  <dt>Change</dt>
                  <dd className="signal">
                    {percent(relative(target.baseline, target.manipulated))}
                  </dd>
                </div>
              </dl>
              {self && (
                <p className="poke-small">
                  The silenced type itself went from {num(self.baseline)} to {num(self.manipulated)}
                  . Mean activity over the last {answer.average_ms} ms of {answer.ms} ms,{' '}
                  {answer.units}.
                </p>
              )}
            </div>
          )}
          <ul className="poke-assumed">
            {pathway.assumptions.map((a) => (
              <li key={a.text}>
                <span className="lab-tag" data-kind={a.kind}>
                  {a.kind}
                </span>
                {a.text}
              </li>
            ))}
          </ul>
          <p className="lab-caveat">
            <span aria-hidden>⁂</span>Results describe this simulation, not the animal.
          </p>
          <p className="plate-links">
            <a href={routeHash('openloop', {circuit: pathway.circuit})}>
              Drive, silence and measure anything in Open loop <ArrowRight size={13} aria-hidden />
            </a>
          </p>
        </div>
      </div>
    </section>
  );
}
