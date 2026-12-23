import {useState} from 'react';
import {
  legNames,
  references,
  relayLoss,
  relayResult,
  shuffleNames,
  type RelayReport,
} from './relay';
import './relay.css';

function signed(value: number, digits = 4) {
  const s = Math.abs(value).toFixed(digits);
  return (Number(s) === 0 ? '' : value > 0 ? '+' : '−') + s;
}

function LegComparison({report: d}: {report: RelayReport}) {
  const [name, setName] = useState('DNa02');
  const [direction, setDirection] = useState(0);
  const [useCounts, setCounts] = useState(false);
  const i = Math.max(
    0,
    d.rows.findIndex((r) => r.name === name),
  );
  const row = d.rows[i];
  const early = d.phase === 'development';
  const side = early ? direction : 0;
  const counts = useCounts && d.review;
  const x = counts ? counts.predictions[i] : row.prediction[side];
  const y = row.profile[side];
  const scale = Math.max(
    0.001,
    ...[...row.prediction[side], ...y, ...(d.review?.predictions[i] ?? [])].map(Math.abs),
  );
  const [rmse, mae] = relayLoss(x, y);
  const from = counts ? 'Counts' : early ? (side ? 'Right' : 'Left') : 'BANC';
  const to = early ? (side ? 'Left' : 'Right') : 'MaleCNS';
  const pct = (v: number) => 50 + (46 * v) / scale;
  return (
    <>
      <div className="nulls-controls relay-switch">
        <label className="lab-field">
          <span className="lab-field-label">Descending type</span>
          <select value={row.name} onChange={(e) => setName(e.target.value)}>
            {d.rows.map((item) => (
              <option key={item.name} value={item.name}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
        {early && (
          <div className="segmented" role="group" aria-label="Mirror direction">
            {['Left to right', 'Right to left'].map((label, j) => (
              <button
                type="button"
                key={label}
                aria-pressed={side === j}
                onClick={() => setDirection(j)}
              >
                {label}
              </button>
            ))}
          </div>
        )}
        {d.review && (
          <div className="segmented" role="group" aria-label="Estimate">
            <button type="button" aria-pressed={!useCounts} onClick={() => setCounts(false)}>
              Signed estimate
            </button>
            <button type="button" aria-pressed={useCounts} onClick={() => setCounts(true)}>
              Raw counts
            </button>
          </div>
        )}
      </div>
      <p className="relay-description">
        Each point shows the signed contribution left after accounting for the leg’s share of paths
        and the type’s overall sign balance. “Same” means the side of the descending neuron. The
        center line is zero.
      </p>
      <div className="relay-pair relay-key">
        <span>Leg nerve</span>
        <span className="relay-scale" aria-hidden>
          <span>−</span>
          <span>0</span>
          <span>+</span>
        </span>
        <span>
          <b aria-hidden>◆</b> {from}
        </span>
        <span>● {to}</span>
      </div>
      {legNames.map((leg, j) => (
        <div key={leg} className="relay-pair relay-point">
          <span>{leg}</span>
          <span className="relay-axis" aria-hidden>
            <i
              className="relay-join"
              style={{
                left: pct(Math.min(x[j], y[j])) + '%',
                width: Math.abs(pct(x[j]) - pct(y[j])) + '%',
              }}
            />
            <i className="relay-target" style={{left: pct(y[j]) + '%'}} />
            <i className="relay-estimate" style={{left: pct(x[j]) + '%'}} />
          </span>
          <span>{signed(x[j])}</span>
          <span>{signed(y[j])}</span>
        </div>
      ))}
      <p className="lab-note" aria-live="polite">
        <strong>
          {row.name} · {counts ? 'Raw counts' : 'Signed relay estimate'}
        </strong>{' '}
        · RMSE {rmse.toFixed(5)} · MAE {mae.toFixed(5)}.{' '}
        {early
          ? `The two sides reached ${row.source_relays[0]} and ${row.source_relays[1]} eligible relays.`
          : `Left and right reached ${row.source_relays.join(' and ')} relays in BANC and ${row.target_relays.join(' and ')} in MaleCNS.`}{' '}
        The scale runs from {signed(-scale)} to {signed(scale)} for this selection.
      </p>
    </>
  );
}

function ReferenceTable({report: d}: {report: RelayReport}) {
  return (
    <>
      <p className="relay-description">
        Lower error is better. Each type has equal weight. The lowest reference error for each
        metric is underlined. The unscaled estimate is a separate sensitivity check.
      </p>
      <div className="relay-table">
        <div className="relay-line relay-head">
          <span>Model</span>
          <span>RMSE</span>
          <span>MAE</span>
        </div>
        {(['measured', ...references, 'raw'] as const).map((key) => {
          const row = d.methods[key];
          return (
            <div className={'relay-line' + (key === 'measured' ? ' relay-primary' : '')} key={key}>
              <span>{row.label}</span>
              {(['rmse', 'mae'] as const).map((metric, i) => (
                <span key={metric} className={key === d.best[i] ? 'relay-best' : ''}>
                  {row[metric].toFixed(5)}
                </span>
              ))}
            </div>
          );
        })}
      </div>
    </>
  );
}

function Shuffles({report: d}: {report: RelayReport}) {
  return (
    <>
      <p className="relay-description">
        Each row counts how often a shuffled estimate tied or beat the signed estimate out of{' '}
        {d.draws} draws. The last column adjusts the larger of the two probabilities across eight
        families.
      </p>
      <div className="relay-line relay-four relay-head">
        <span>Shuffle</span>
        <span>RMSE</span>
        <span>MAE</span>
        <span>Holm</span>
      </div>
      {shuffleNames.map((key) => {
        const row = d.families[key];
        return (
          <div className="relay-line relay-four" key={key}>
            <span>{row.label}</span>
            <span>{row.wins[0]}</span>
            <span>{row.wins[1]}</span>
            <span>{row.holm.toFixed(3)}</span>
          </div>
        );
      })}
      <p className="lab-note">
        {d.phase === 'development'
          ? 'The development screen uses unadjusted probabilities. Only the transfer uses Holm for its decision.'
          : 'The transfer requires all eight adjusted probabilities to be at most 0.05.'}{' '}
        The draws describe rearrangements of one graph. They cannot estimate variability among
        animals.
      </p>
    </>
  );
}

function Influence({report: d}: {report: RelayReport}) {
  const r = d.review;
  if (!r) return null;
  return (
    <>
      <p className="relay-description">
        The signed estimate lowered both errors against raw contact counts for{' '}
        <strong>
          {r.both} of {d.n} types
        </strong>
        . It lowered neither for {r.neither}. This comparison was added after the decision.
      </p>
      <div className="relay-line relay-head">
        <span>Types removed</span>
        <span>RMSE gain</span>
        <span>MAE gain</span>
      </div>
      {(
        [
          ['None', d.gain],
          ['One, worst case', r.leave_one_min],
          ['Top five', r.drop['5']],
          ['Top ten', r.drop['10']],
        ] as const
      ).map(([label, pair]) => (
        <div className="relay-line" key={label}>
          <span>{label}</span>
          <span>{signed(pair[0], 5)}</span>
          <span>{signed(pair[1], 5)}</span>
        </div>
      ))}
      <p className="lab-note">
        Positive values favor the signed estimate. For each error, the types that contributed most
        to the gain are removed first. The types can differ across columns. The original influence
        check compared with zero.
      </p>
    </>
  );
}

function RelayStudy({report: d}: {report: RelayReport}) {
  const [tab, setTab] = useState('By nerve');
  const tabs = ['By nerve', 'Errors', 'Shuffles', ...(d.review ? ['Influence'] : [])];
  const active = tabs.includes(tab) ? tab : tabs[0];
  const early = d.phase === 'development';
  const count = Object.values(d.checks).filter(Boolean).length;
  return (
    <figure className="lab-figure study-profile relay-figure" aria-label="Leg nerve relay patterns">
      <div className="comparison-top">
        <strong>Leg nerve relay patterns</strong>
        <span className="lab-kicker">
          {early ? 'Development only' : d.status === 'passed' ? 'Passed' : 'Did not pass'}
        </span>
      </div>
      <div className="forecast-readings">
        <span>
          Gain in RMSE<strong>{signed(d.gain[0], 5)}</strong>
        </span>
        <span>
          Gain in MAE<strong>{signed(d.gain[1], 5)}</strong>
        </span>
        <span>
          Checks met<strong>{count} of 7</strong>
        </span>
      </div>
      <p className="lab-note">
        {early
          ? 'The two sides of one BANC reconstruction predict each other.'
          : 'The BANC estimate was fixed before reading the MaleCNS connections.'}{' '}
        {d.both} of {d.n} types beat zero on both errors. Gains above use the best reference for
        each metric.{' '}
        {d.best[0] === d.best[1]
          ? `The strongest reference for both was ${d.methods[d.best[0]].label.toLowerCase()}.`
          : `${d.methods[d.best[0]].label} led on RMSE and ${d.methods[d.best[1]].label} on MAE.`}
      </p>
      <div className="nulls-controls">
        <div className="segmented" role="group" aria-label="Relay comparison">
          {tabs.map((label) => (
            <button
              type="button"
              key={label}
              aria-pressed={active === label}
              onClick={() => setTab(label)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      {active === 'By nerve' ? (
        <LegComparison report={d} />
      ) : active === 'Errors' ? (
        <ReferenceTable report={d} />
      ) : active === 'Influence' ? (
        <Influence report={d} />
      ) : (
        <Shuffles report={d} />
      )}
      <figcaption>
        {early
          ? 'This comparison informed the study design.'
          : 'This comparison covers one female and one male reconstruction with related annotations.'}{' '}
        The signs are inferred. These dimensionless contrasts describe anatomy and cannot establish
        muscle activation or steering performance.
      </figcaption>
    </figure>
  );
}

export function RelayFigure({summary}: {summary: unknown}) {
  const report = relayResult(summary);
  return report ? <RelayStudy key={report.phase} report={report} /> : null;
}
