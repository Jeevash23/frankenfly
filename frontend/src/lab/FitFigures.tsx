import {useEffect, useMemo, useState} from 'react';
import {num, signed, stackDots, stripDomain} from './lab';
import {
  VERDICT_WORDS,
  activityDomain,
  settingPosition,
  targetMarks,
  wiringValues,
  type FitResult,
  type FitSettingResult,
  type FitTargetResult,
} from './fit';
import {useWidth} from './parts';

// The drawings of a fit's honesty report, in ink and grey with one red thing: the error that
// remains. Each target sits on a line of activity with what was wanted, the brain before the fit
// in grey and after it in ink. Settings sit on their bounds, and the wiring test is a strip of
// shuffles with the measured brain's mark. Marks arrive once; reduced motion shows them in place.

// True after the first frame, so marks can travel from where they were to where they are.
function useArrived() {
  const [arrived, setArrived] = useState(false);
  useEffect(() => {
    const frame = requestAnimationFrame(() => setArrived(true));
    return () => cancelAnimationFrame(frame);
  }, []);
  return arrived;
}

const percentOf = (v: number, domain: [number, number]) =>
  `${(Math.min(Math.max((v - domain[0]) / (domain[1] - domain[0] || 1), 0), 1) * 100).toFixed(3)}%`;

// ---- Targets ------------------------------------------------------------------------------------

function TargetTrack({
  t,
  domain,
  arrived,
}: {
  t: FitTargetResult;
  domain: [number, number];
  arrived: boolean;
}) {
  const m = targetMarks(t);
  const at = (v: number) => percentOf(v, domain);
  return (
    <span className="fit-track" aria-hidden>
      <span className="fit-axis" />
      {m.allowed && m.compared !== null && (
        <span
          className="fit-allowed"
          style={
            m.allowed === 'above'
              ? {left: at(m.wanted), right: 0}
              : {left: 0, width: at(Math.max(m.wanted, domain[0]))}
          }
        />
      )}
      {m.compared !== null && <span className="fit-compared" style={{left: at(m.compared)}} />}
      {m.allowed === null && <span className="fit-wanted" style={{left: at(m.wanted)}} />}
      {m.gap && (
        <span
          className="fit-gap"
          style={{left: at(m.gap[0]), width: `calc(${at(m.gap[1])} - ${at(m.gap[0])})`}}
        />
      )}
      <span className="fit-before" style={{left: at(m.before)}} />
      <span className="fit-after" style={{left: at(arrived ? m.after : m.before)}} />
    </span>
  );
}

function wantedWords(t: FitTargetResult): string {
  if (t.relation === 'equals') return `wanted ${num(t.value)}`;
  const other = t.compare === 'unmanipulated' ? 'without the change' : num(t.fitted.b);
  return `${t.relation} ${other}${t.margin ? ` by ${num(t.margin)}` : ''}`;
}

export function FitTargetsFigure({result}: {result: FitResult}) {
  const domain = useMemo(() => activityDomain(result.targets), [result.targets]);
  const arrived = useArrived();
  const loo = result.holdout.mode === 'leave-one-out';
  return (
    <figure className="lab-figure fit-figure">
      <p className="lab-legend" aria-hidden>
        <span className="key-wanted" /> wanted
        <span className="key-before" /> before the fit
        <span className="key-after" /> after it
        <span className="key-signal" /> the error that remains
      </p>
      <ol className="fit-rows">
        {result.targets.map((t, i) => {
          const m = targetMarks(t);
          return (
            <li
              key={t.number}
              className={m.met ? 'met' : 'unmet'}
              data-role={t.role}
              style={{'--i': Math.min(i, 24)} as React.CSSProperties}
            >
              <span className="fit-name">
                <span className="fit-no">{t.number}</span>
                <span>
                  <strong>{t.label ?? t.text}</strong>
                  {t.label && <small>{t.text}</small>}
                  {t.role === 'held out' && <em className="fit-role">held out</em>}
                </span>
              </span>
              <TargetTrack t={t} domain={domain} arrived={arrived} />
              <span className="fit-numbers">
                <span>
                  {num(t.default.a)} → <b>{num(t.fitted.a)}</b>
                </span>
                <small>{wantedWords(t)}</small>
                <small className={m.met ? 'met' : 'off'}>
                  {m.met ? 'met' : `off by ${num(Math.abs(t.fitted.residual))}`}
                  {loo && t.left_out ? ` · left out ${num(Math.abs(t.left_out.residual))}` : ''}
                </small>
              </span>
            </li>
          );
        })}
      </ol>
      <p className="fit-scale" aria-hidden>
        <span>{num(domain[0])}</span>
        <span>mean activity</span>
        <span>{num(domain[1])}</span>
      </p>
      <figcaption>
        Mean activity of each measured part over the last {result.average_ms} ms of {result.ms} ms.
        A ring is a wanted value. A shaded band is the side of the compared activity a target asks
        for. Grey is the brain before the fit, ink after it, and red is how far the fit still is
        from what was wanted.
        {loo
          ? ' “Left out” is the error on a target when the fit did not see it.'
          : result.holdout.mode === 'chosen'
            ? ' Held-out targets were not fitted, so their red is the error the fit carries to them.'
            : ''}
      </figcaption>
      <details className="lab-numbers">
        <summary>The numbers</summary>
        <div className="lab-table-wrap" tabIndex={0} role="region" aria-label="The numbers">
          <table className="lab-table">
            <thead>
              <tr>
                <th>Target</th>
                <th>Role</th>
                <th style={{textAlign: 'right'}}>Before</th>
                <th style={{textAlign: 'right'}}>After</th>
                <th style={{textAlign: 'right'}}>Residual</th>
                {loo && <th style={{textAlign: 'right'}}>Left out</th>}
              </tr>
            </thead>
            <tbody>
              {result.targets.map((t) => (
                <tr key={t.number}>
                  <td>
                    {t.number}. {t.text}
                  </td>
                  <td>{t.role}</td>
                  <td style={{textAlign: 'right'}}>{num(t.default.a)}</td>
                  <td style={{textAlign: 'right'}}>{num(t.fitted.a)}</td>
                  <td style={{textAlign: 'right'}}>{signed(t.fitted.residual)}</td>
                  {loo && (
                    <td style={{textAlign: 'right'}}>{signed(t.left_out?.residual ?? null)}</td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}

// ---- Errors -------------------------------------------------------------------------------------

export function FitErrorsFigure({result}: {result: FitResult}) {
  const e = result.errors;
  const rows = [
    {
      name: `The ${result.holdout.fitted_targets.length} fitted ${result.holdout.fitted_targets.length === 1 ? 'target' : 'targets'}`,
      before: e.fitted.defaults,
      after: e.fitted.fit,
    },
    ...(e.held_out && e.held_out.fitted !== null
      ? [
          {
            name:
              result.holdout.mode === 'leave-one-out'
                ? 'Each target, left out of its fit'
                : `The ${result.holdout.held_out_targets.length} held-out ${result.holdout.held_out_targets.length === 1 ? 'target' : 'targets'}`,
            before: e.held_out.defaults,
            after: e.held_out.fitted,
          },
        ]
      : []),
  ];
  const top = Math.max(1e-9, ...rows.flatMap((r) => [r.before ?? 0, r.after ?? 0]));
  return (
    <figure className="lab-figure fit-errors">
      <ol>
        {rows.map((r) => (
          <li key={r.name}>
            <span className="fit-errors-name">{r.name}</span>
            <span className="fit-errors-bars" aria-hidden>
              <span
                className="bar-before"
                style={{transform: `scaleX(${(r.before ?? 0) / top})`}}
              />
              <span className="bar-after" style={{transform: `scaleX(${(r.after ?? 0) / top})`}} />
            </span>
            <span className="fit-errors-numbers">
              <span>{num(r.before)}</span>
              <b>{num(r.after)}</b>
            </span>
          </li>
        ))}
      </ol>
      <figcaption>
        Root-mean-square error in activity units, with the brain’s own settings (grey) and with the
        fitted ones (red, what remains).
        {e.held_out === null ? ' No held-out check was made.' : ''}
      </figcaption>
    </figure>
  );
}

// ---- Settings -----------------------------------------------------------------------------------

function SettingTrack({s, arrived}: {s: FitSettingResult; arrived: boolean}) {
  const at = (v: number) => `${(settingPosition(s, v) * 100).toFixed(3)}%`;
  const unseen = s.verdict === 'unseen';
  return (
    <span className={`fit-setting-track${unseen ? ' unseen' : ''}`} aria-hidden>
      <span className="fit-axis" />
      {!unseen && s.as_well && (
        <span
          className="fit-as-well"
          style={{
            left: at(s.as_well[0]),
            width: `calc(${at(s.as_well[1])} - ${at(s.as_well[0])})`,
          }}
        />
      )}
      {!unseen && s.starts.min !== null && s.starts.max !== null && (
        <span
          className="fit-spread"
          style={{
            left: at(s.starts.min),
            width: `calc(${at(s.starts.max)} - ${at(s.starts.min)})`,
          }}
        />
      )}
      <span className="fit-default" style={{left: at(s.default)}} />
      {!unseen && s.kind === 'sign' && typeof s.continuous === 'number' && (
        <span className="fit-searched" style={{left: at(s.continuous)}} />
      )}
      {!unseen && s.fitted !== null && (
        <span className="fit-value" style={{left: at(arrived ? s.fitted : s.default)}} />
      )}
    </span>
  );
}

const settingNumber = (s: FitSettingResult) =>
  s.fitted === null
    ? 'not seen'
    : s.kind === 'sign'
      ? `${(s.sign ?? 0) > 0 ? '+1' : '−1'} (searched ${signed(s.continuous ?? null)})`
      : num(s.fitted);

export function FitSettingsFigure({result}: {result: FitResult}) {
  const arrived = useArrived();
  return (
    <figure className="lab-figure fit-settings">
      <p className="lab-legend" aria-hidden>
        <span className="key-default" /> the brain’s own value
        <span className="key-spread" /> where the best starts ended
        <span className="key-value" /> fitted
      </p>
      <ol className="fit-setting-rows">
        {result.settings.map((s) => (
          <li key={s.label} data-verdict={s.verdict}>
            <span className="fit-setting-name">
              <strong>{s.label}</strong>
              <span className="lab-tag" data-kind={s.verdict === 'pinned' ? 'fitted' : 'assumed'}>
                {VERDICT_WORDS[s.verdict]}
              </span>
            </span>
            <span className="fit-setting-plot">
              <SettingTrack s={s} arrived={arrived} />
              <span className="fit-setting-ends" aria-hidden>
                <span>{s.kind === 'sign' ? '−1' : num(s.low)}</span>
                {s.scale === 'log' && <span>log scale</span>}
                <span>{s.kind === 'sign' ? '+1' : num(s.high)}</span>
              </span>
            </span>
            <span className="fit-setting-number">
              <b>{settingNumber(s)}</b>
              <small>
                was {s.kind === 'sign' ? signed(s.default) : num(s.default)}
                {s.verdict !== 'unseen'
                  ? ` · ${s.starts.reaching_best} of ${s.starts.of} starts at the best`
                  : ''}
              </small>
            </span>
            <p className="fit-setting-text">{s.text}</p>
          </li>
        ))}
      </ol>
      <figcaption>
        Each setting on its bounds, gains on a log scale as they were searched. The pale band is
        every value that fits about as well as the fitted one. A setting the targets do not see has
        no fitted value and keeps its own. A sign is searched from −1 to +1 and saved as the sign it
        rounds to.
      </figcaption>
    </figure>
  );
}

// ---- The wiring test ----------------------------------------------------------------------------

const STRIP_H = 50;

export function FitWiringFigure({result}: {result: FitResult}) {
  const w = result.wiring_test;
  const [box, measured] = useWidth<HTMLDivElement>(420);
  const arrived = useArrived();
  const values = useMemo(() => (w ? wiringValues(w) : []), [w]);
  // Errors are never below zero, so the axis starts there at the lowest.
  const domain = useMemo((): [number, number] => {
    const [lo, hi] = stripDomain([...values, ...(w?.measured !== null && w ? [w.measured] : [])]);
    return [Math.max(0, lo), hi];
  }, [values, w]);
  if (!w) return null;
  const width = Math.max(160, measured);
  const pad = 10;
  const x = (v: number) =>
    pad + ((v - domain[0]) / (domain[1] - domain[0] || 1)) * (width - 2 * pad);
  const lanes = stackDots(values.map(x), 5.2);
  const mid = STRIP_H / 2 + 4;
  const sorted = [...values].sort((a, b) => a - b);
  const median = sorted.length ? sorted[Math.floor(sorted.length / 2)] : null;
  const at = w.measured === null ? null : arrived || median === null ? x(w.measured) : x(median);
  return (
    <figure className="lab-figure fit-wiring">
      <p
        className={`fit-verdict${w.verdict.shows_wiring === false ? ' no' : ''}`}
        data-shows={String(w.verdict.shows_wiring)}
      >
        {w.verdict.text}
      </p>
      <p className="lab-legend" aria-hidden>
        <span className="key-dot" /> a shuffled wiring, fitted the same way
        <span className="key-measured" /> the{' '}
        {result.labels.structure?.startsWith('edited') ||
        result.labels.structure?.startsWith('fitted')
          ? 'brain fitted'
          : 'measured wiring'}
      </p>
      <div ref={box} className="null-strip-box">
        <svg
          className="null-strip"
          width={width}
          height={STRIP_H + 8}
          role="img"
          aria-label={`${w.compared} of ${values.length} shuffled wirings and of the brain`}
        >
          <line className="strip-base" x1={pad} x2={width - pad} y1={mid} y2={mid} />
          {values.map((v, i) => (
            <circle
              key={i}
              className="strip-dot"
              cx={x(v)}
              cy={mid - lanes[i] * 5}
              r={2.3}
              style={{'--i': i % 40} as React.CSSProperties}
            />
          ))}
          {at !== null && (
            <g className="strip-measured" style={{transform: `translateX(${at}px)`}}>
              <line x1={0} x2={0} y1={8} y2={STRIP_H} />
              <path d="M0 -5 L5 0 L0 5 L-5 0 Z" transform={`translate(0 ${mid})`} />
            </g>
          )}
        </svg>
        <span className="strip-ends" aria-hidden>
          <span>{num(domain[0])}</span>
          <span>{w.compared}, lower is better</span>
          <span>{num(domain[1])}</span>
        </span>
      </div>
      <figcaption>
        The same targets fitted on {values.length} shuffled{' '}
        {values.length === 1 ? 'wiring' : 'wirings'} ({w.families.join(', ')}), by the same
        procedure, starts and budget. The red mark is the brain’s own {w.compared} (
        {num(w.measured)}
        ).{w.failed ? ` ${w.failed} shuffles could not be fitted and are left out.` : ''}
      </figcaption>
    </figure>
  );
}

// ---- The whole drawing --------------------------------------------------------------------------

// A fit's report drawn: its warnings first, in words, then the targets, the error, the settings and
// the wiring test. The Fit a brain page and Reports both show it.
export function FitDrawing({result}: {result: FitResult}) {
  return (
    <>
      {result.warnings.length > 0 && (
        <ul className="fit-warnings" aria-label="Warnings">
          {result.warnings.map((w, i) => (
            <li key={i} className={i === 0 ? 'first' : undefined}>
              {w}
            </li>
          ))}
        </ul>
      )}
      <section className="fit-section" aria-labelledby="fit-targets">
        <h3 id="fit-targets">The targets</h3>
        <FitTargetsFigure result={result} />
      </section>
      <section className="fit-section" aria-labelledby="fit-errors">
        <h3 id="fit-errors">The error, before and after</h3>
        <FitErrorsFigure result={result} />
      </section>
      <section className="fit-section" aria-labelledby="fit-settings">
        <h3 id="fit-settings">The settings</h3>
        <FitSettingsFigure result={result} />
      </section>
      <section className="fit-section" aria-labelledby="fit-wiring">
        <h3 id="fit-wiring">The wiring test</h3>
        {result.wiring_test ? (
          <FitWiringFigure result={result} />
        ) : (
          <p className="lab-hint">
            No wiring test was asked for, so nothing here says whether this brain’s wiring fits
            these targets better than shuffled wiring would.
          </p>
        )}
      </section>
      <p className="fit-not-fitted">{result.not_fitted}</p>
    </>
  );
}
