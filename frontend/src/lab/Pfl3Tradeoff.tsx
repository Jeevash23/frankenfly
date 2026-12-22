import {useState} from 'react';
import type {Tradeoff} from './pfl3';
import './pfl3.css';

function axis(values: number[]) {
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const pad = Math.max((hi - lo) * 0.07, 0.0001);
  const a = lo - pad;
  const b = hi + pad;
  return {
    first: a.toFixed(3),
    last: b.toFixed(3),
    position: (v: number) => (100 * (v - a)) / (b - a),
  };
}

export function Pfl3Tradeoff({data, forecast}: {data: Tradeoff; forecast: [number, number]}) {
  const {frontier, lowerRmse, lowerMae, lowerBoth} = data;
  const [setting, select] = useState(0);
  const active = frontier[setting] ?? frontier[0];
  const x = axis([forecast[0], ...frontier.map((p) => p.rmse)]);
  const y = axis([forecast[1], ...frontier.map((p) => p.mae)]);
  const left = (v: number) => x.position(v) + '%';
  const top = (v: number) => 100 - y.position(v) + '%';
  const dots = frontier.map((p) => ({x: left(p.rmse), y: top(p.mae), key: p.method}));
  return (
    <section className="pfl3-compare" aria-label="Control tradeoff">
      <p className="lab-note">
        Among the control settings, {lowerRmse} had lower RMSE, {lowerMae} had lower MAE and{' '}
        <strong>{lowerBoth} had both at once</strong>. The chart shows the best available MAE as the
        allowed RMSE increases. Lower left is better.
      </p>
      <div className="pfl3-legend">
        <span>MAE (°/s)</span>
        <span>◆ Bilateral</span>
        <span>● Control</span>
      </div>
      <div className="pfl3-plot">
        <span className="pfl3-high">{y.last}</span>
        <span className="pfl3-low">{y.first}</span>
        <svg
          role="img"
          aria-label={`Error tradeoff across ${frontier.length} settings. The dashed lines cross at the bilateral forecast.`}
        >
          <line
            x1={left(forecast[0])}
            x2={left(forecast[0])}
            y1="0"
            y2="100%"
            stroke="var(--series-b)"
            strokeDasharray="3 4"
            opacity=".65"
          />
          <line
            y1={top(forecast[1])}
            y2={top(forecast[1])}
            x1="0"
            x2="100%"
            stroke="var(--series-b)"
            strokeDasharray="3 4"
            opacity=".65"
          />
          {dots.map(({x, y, key}, j) =>
            j > 0 ? (
              <line
                key={key}
                x1={dots[j - 1].x}
                y1={dots[j - 1].y}
                x2={x}
                y2={y}
                stroke="var(--series-a)"
                opacity=".45"
              />
            ) : null,
          )}
          {dots.map(({x, y, key}, j) => (
            <circle
              key={key}
              cx={x}
              cy={y}
              r={j === setting ? 5 : 3.2}
              fill="var(--series-a)"
              stroke="var(--paper)"
              strokeWidth="1"
            />
          ))}
          <circle
            cx={left(active.rmse)}
            cy={top(active.mae)}
            r="8"
            fill="none"
            stroke="var(--series-a)"
            strokeWidth="1.3"
          />
          <svg x={left(forecast[0])} y={top(forecast[1])} width="1" height="1" overflow="visible">
            <path
              d="M0 -7 L7 0 L0 7 L-7 0 Z"
              fill="var(--series-b)"
              stroke="var(--paper)"
              strokeWidth="1.5"
            />
          </svg>
        </svg>
      </div>
      <div className="pfl3-bottom">
        <span>{x.first}</span>
        <span>RMSE (°/s)</span>
        <span>{x.last}</span>
      </div>
      <label className="pfl3-slider">
        <span>
          Control {setting + 1} of {frontier.length}
        </span>
        <input
          type="range"
          min="0"
          max={frontier.length - 1}
          step="1"
          value={setting}
          onChange={(e) => select(Number(e.target.value))}
          aria-label="Control setting"
          aria-valuetext={active.label}
          disabled={frontier.length === 1}
        />
      </label>
      <div className="maze-field comparison-heading">
        <span>Forecast</span>
        <span>RMSE (°/s)</span>
        <span>MAE (°/s)</span>
      </div>
      <div aria-live="polite">
        <div className="maze-field">
          <span>{active.label}</span>
          <span>
            <small>RMSE (°/s)</small>
            {active.rmse.toFixed(4)}
          </span>
          <span>
            <small>MAE (°/s)</small>
            {active.mae.toFixed(4)}
          </span>
        </div>
        <div className="maze-field">
          <span>Bilateral forecast</span>
          <span>
            <small>RMSE (°/s)</small>
            {forecast[0].toFixed(4)}
          </span>
          <span>
            <small>MAE (°/s)</small>
            {forecast[1].toFixed(4)}
          </span>
        </div>
      </div>
      <p className="lab-note">
        The percentage shows the weight given to the motion model trained to minimize absolute
        error. The slider selects saved estimates.
      </p>
    </section>
  );
}
