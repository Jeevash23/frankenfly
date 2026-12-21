import {useState} from 'react';
import {errorRanges, type Metric, type Wiring} from './forecast';
import {count} from './lab';
import './forecast.css';

function delta(v: number) {
  if (Math.abs(v) < 1e-10) return '0';
  const n = Math.abs(v);
  return (v < 0 ? '−' : '+') + (n < 0.0001 ? n.toExponential(2) : n.toFixed(n < 0.01 ? 5 : 3));
}
const pValue = (p: number) => Number(p.toPrecision(3)).toString();

export function ForecastFigure({data}: {data: Wiring}) {
  const groups = Object.keys(data.groups);
  const [selection, select] = useState(groups[0]);
  const [metric, setMetric] = useState<Metric>('rmse');
  const group = groups.includes(selection) ? selection : groups[0];
  const g = data.groups[group];
  const {rows, span, position} = errorRanges(g, metric);
  const missing = rows.reduce(
    (n, row) => n + (row.p === null ? 0 : data.draws_per_family - row.n),
    0,
  );
  return (
    <figure className="lab-figure forecast-figure" aria-label="Forecast wiring controls">
      <div className="nulls-controls">
        {groups.length > 1 ? (
          <label className="lab-field">
            <span className="lab-field-label">Comparison</span>
            <select value={group} onChange={(e) => select(e.target.value)}>
              {groups.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <span className="lab-kicker">{group}</span>
        )}
        <div className="segmented" role="group" aria-label="Forecast error">
          {(['rmse', 'mae'] as const).map((m) => (
            <button key={m} type="button" aria-pressed={m === metric} onClick={() => setMetric(m)}>
              {m.toUpperCase()}
            </button>
          ))}
        </div>
        <span className="lab-kicker">Exploratory</span>
      </div>
      <div aria-live="polite" className="forecast-readings">
        <span>
          Measured wiring <strong>{g.measured[metric].toFixed(4)}°/s</strong>
        </span>
        <span>
          Own pathway <strong>{g.own[metric].toFixed(4)}°/s</strong>
        </span>
        <span>
          Zero turn <strong>{g.zero[metric].toFixed(4)}°/s</strong>
        </span>
      </div>
      <p className="lab-note">
        Each dot shows the control error minus the measured error. A dot to the left favors the
        control. Bars show the middle 95% of shuffled errors.
      </p>
      <div className="forecast-plot">
        <div className="forecast-line forecast-axis" aria-hidden>
          <span>Control</span>
          <span className="forecast-scale">
            <span>{delta(-span)}</span>
            <span>0</span>
            <span>{delta(span)}</span>
          </span>
          <span>Δ °/s</span>
          <span>p</span>
        </div>
        {rows.map((r) => (
          <div key={r.name} className="forecast-line">
            <span>
              {r.name}
              <small>{r.p === null ? data.own : count(r.n) + ' draws'}</small>
            </span>
            <span className="forecast-track" aria-hidden>
              <span
                className="forecast-range"
                style={{
                  left: position(r.low) + '%',
                  width: position(r.high) - position(r.low) + '%',
                }}
              />
              <span className="forecast-point" style={{left: position(r.delta) + '%'}} />
            </span>
            <span>{delta(r.delta)}</span>
            <span>{r.p === null ? '—' : pValue(r.p)}</span>
          </div>
        ))}
      </div>
      <figcaption>
        <strong>Both errors across all shuffles · p = {pValue(g.p_joint)}.</strong>{' '}
        {g.beats_own
          ? 'Measured wiring beats the own pathway on both errors.'
          : 'Measured wiring fails to beat the own pathway on both errors.'}{' '}
        {missing > 0 && (
          <>
            {count(missing)} unsupported {missing === 1 ? 'draw' : 'draws'}. Counting each against
            measured wiring gives p = {pValue(g.p_worst)}.{' '}
          </>
        )}
        {count(g.units)} units · {count(g.windows)} windows · seed {String(data.seed)}. Ranks
        include ties. No adjustment across studies.
      </figcaption>
    </figure>
  );
}
