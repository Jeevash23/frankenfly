import {useState} from 'react';
import {count} from './lab';
import {Pfl3Tradeoff} from './Pfl3Tradeoff';
import {
  spikeResult,
  steeringComparison,
  steeringResult,
  type ErrorIndex,
  type Steering,
} from './pfl3';

function signed(value: number) {
  const magnitude = Math.abs(value).toFixed(4);
  return (Number(magnitude) === 0 ? '' : value < 0 ? '−' : '+') + magnitude;
}

const controls: Record<string, string> = {
  best: 'Best control for this metric',
  motion_13: 'Matched motion and landmark',
  zero: 'No turn',
  persistence: 'Recent yaw',
  motion_00: 'Motion mean',
  motion_20: 'Motion median',
  heading_w13: 'Long heading history',
  left_0_w13: 'Left green',
  right_0_w13: 'Right green',
  red_0_w13: 'Red contrast',
  common_0_w13: 'Common green',
  stale_0_w13: 'Green 92 volumes earlier',
  reversed_long: 'Reversed correction',
};

function GainLine({value, max}: {value: number; max: number}) {
  const width = (50 * value) / max;
  return (
    <span className="change-line" aria-hidden>
      <i
        style={{
          left: 50 + Math.min(0, width) + '%',
          width: Math.abs(width) + '%',
          background: width < 0 ? 'var(--series-a)' : undefined,
        }}
      />
    </span>
  );
}

function SteeringFigure({study}: {study: Steering}) {
  const [metric, setMetric] = useState<ErrorIndex>(0);
  const [reference, setReference] = useState('best');
  const [view, setView] = useState<'fly' | 'turn' | 'controls'>('fly');
  const bins = view === 'turn' && study.slices.length === 5;
  const trade = view === 'controls' ? study.tradeoff : null;
  const selected = steeringComparison(study, reference, metric);
  const max = Math.max(
    1e-10,
    ...(bins
      ? study.slices.map((r) => Math.abs(r.gain[metric]))
      : selected.rows.map((r) => Math.abs(r.gain))),
  );
  const title = 'PFL3 steering at 150 ms';
  const name = metric === 0 ? 'RMSE' : 'MAE';
  const dev = study.status === 'Development only';
  return (
    <figure className="lab-figure study-profile" aria-label={title}>
      <div className="comparison-top">
        <strong>{title}</strong>
        <span className="lab-kicker">{study.status}</span>
      </div>
      <div className="forecast-readings">
        <span>
          Smaller of the two gains<strong>{signed(Math.min(...study.gain))} °/s</strong>
        </span>
        <span>
          95% fly interval
          <strong>
            {signed(study.interval[0])} to {signed(study.interval[1])}
          </strong>
        </span>
        {dev ? (
          <span>
            Early flies<strong>5</strong>
          </span>
        ) : (
          <span>
            Checks met<strong>{study.checks} of 7</strong>
          </span>
        )}
      </div>
      <p className="lab-note">
        A single forecast uses the difference between the right and left green signals. The test
        takes the lowest error among 1,404 controls separately for each metric. The gains are{' '}
        {signed(study.gain[0])} RMSE and {signed(study.gain[1])} MAE in °/s.{' '}
        {dev
          ? 'These flies informed the choice of forecast.'
          : 'Changing the view leaves the locked result above unchanged.'}
      </p>
      <div className="nulls-controls">
        {!trade && (
          <div className="segmented" role="group" aria-label="Forecast error">
            {(['RMSE', 'MAE'] as const).map((m, i) => (
              <button
                type="button"
                key={m}
                aria-pressed={metric === i}
                onClick={() => setMetric(i as ErrorIndex)}
              >
                {m}
              </button>
            ))}
          </div>
        )}
        {(study.slices.length === 5 || study.tradeoff) && (
          <div className="segmented" role="group" aria-label="Group errors">
            <button type="button" aria-pressed={!bins && !trade} onClick={() => setView('fly')}>
              By fly
            </button>
            {study.slices.length === 5 && (
              <button type="button" aria-pressed={bins} onClick={() => setView('turn')}>
                By turn size
              </button>
            )}
            {study.tradeoff && (
              <button type="button" aria-pressed={!!trade} onClick={() => setView('controls')}>
                Control tradeoff
              </button>
            )}
          </div>
        )}
        {!bins && !trade && (
          <label className="lab-field">
            <span className="lab-field-label">Compare with</span>
            <select value={reference} onChange={(e) => setReference(e.target.value)}>
              {Object.entries(controls)
                .filter(([k]) => k === 'best' || study.methods.has(k))
                .map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
            </select>
          </label>
        )}
      </div>
      {trade ? (
        <Pfl3Tradeoff data={trade} forecast={study.methods.get('bilateral')!.mean} />
      ) : (
        <div aria-live="polite">
          {bins ? (
            <>
              <p className="lab-note">
                Each range uses observed future speed for diagnosis only. Magnitudes show mean
                absolute speed in °/s. The {name} gain compares the bilateral forecast with matched
                motion and landmark.
              </p>
              <div className="maze-field comparison-heading" aria-hidden>
                <span>Turn size (°/s)</span>
                <span>Observed</span>
                <span>Predicted</span>
                <span>Gain</span>
              </div>
              {study.slices.map((s) => (
                <div key={s.label} className="maze-field">
                  <span>
                    {s.label}
                    <small>{count(s.n)} windows</small>
                  </span>
                  <span>
                    <small>Observed</small>
                    {s.observed.toFixed(2)}
                  </span>
                  <span>
                    <small>Predicted</small>
                    {s.predicted.toFixed(2)}
                  </span>
                  <span>
                    <small>Gain</small>
                    {signed(s.gain[metric])}
                  </span>
                  <GainLine value={s.gain[metric]} max={max} />
                </div>
              ))}
            </>
          ) : (
            <>
              <p className="lab-note">
                <strong>{selected.label}.</strong> Mean {name} was {selected.proposed.toFixed(4)}{' '}
                °/s for the forecast and {selected.control.toFixed(4)} °/s for the control. Gain{' '}
                {signed(selected.gain)} °/s. Lower error in {selected.wins} of 5 flies.
              </p>
              <div className="odor-row comparison-heading pfl3-errors">
                <span>Fly</span>
                <span>Forecast · Control</span>
                <span>Higher · Lower error</span>
                <span>Gain (°/s)</span>
              </div>
              {selected.rows.map((r) => (
                <div key={r.fly} className="odor-row pfl3-errors">
                  <span>{r.fly}</span>
                  <span>
                    {r.measured.toFixed(3)} · {r.other.toFixed(3)}
                  </span>
                  <GainLine value={r.gain} max={max} />
                  <span>{signed(r.gain)}</span>
                </div>
              ))}
            </>
          )}
        </div>
      )}
      <figcaption>
        {trade
          ? 'The tradeoff was calculated after the decision from the same session totals. '
          : 'Right of zero favors the bilateral forecast. The bars rescale with the view. '}
        Each fly has equal weight across {count(study.windows)} windows in nine sessions. Against
        matched motion, {study.both} of 5 flies improved on both errors. This tests prediction on a
        treadmill and cannot identify a neural pathway.
      </figcaption>
    </figure>
  );
}

function SpikeFigure({rows}: {rows: NonNullable<ReturnType<typeof spikeResult>>}) {
  const [latency, setLatency] = useState(25);
  const current = rows.filter((r) => r.latency_ms === latency);
  const title = 'Spike labels and detection delay';
  return (
    <figure className="lab-figure study-profile" aria-label={title}>
      <div className="comparison-top">
        <strong>{title}</strong>
        <span className="lab-kicker">Development only</span>
      </div>
      <p className="lab-note">
        Offline processing reproduced {count(current.reduce((a, r) => a + r.reference, 0))}{' '}
        published PFL3 labels exactly. Select how long the detector can wait before it reports a
        spike. Each match allows 1 ms of timing error.
      </p>
      <div className="nulls-controls">
        <div className="segmented" role="group" aria-label="Detection delay">
          {[15, 25, 45, 65].map((t) => (
            <button
              key={t}
              type="button"
              aria-pressed={latency === t}
              onClick={() => setLatency(t)}
            >
              {t} ms
            </button>
          ))}
        </div>
      </div>
      <div aria-live="polite">
        <div className="maze-field comparison-heading" aria-hidden>
          <span>Recording</span>
          <span>Precision</span>
          <span>Recall</span>
          <span>F1</span>
        </div>
        {current.map((r) => (
          <div key={r.recording} className="maze-field">
            <span>
              {r.recording.replaceAll('_', ' ')}
              <small>
                {count(r.hits)} of {count(r.reference)} labels · {count(r.detected)} detections
              </small>
            </span>
            <span>
              <small>Precision</small>
              {r.precision.toFixed(4)}
            </span>
            <span>
              <small>Recall</small>
              {r.recall.toFixed(4)}
            </span>
            <span>
              <small>F1</small>
              {r.f1.toFixed(4)}
            </span>
          </div>
        ))}
      </div>
      <figcaption>
        Precision measures how many detections matched a label. Recall measures how many labels were
        found. F1 combines the two. The reference comes from another detector on the same voltage
        traces, so agreement cannot establish biological accuracy.
      </figcaption>
    </figure>
  );
}

export function Pfl3Figure({command, summary}: {command: string; summary: unknown}) {
  if (command === 'spike-latency') {
    const spikes = spikeResult(summary);
    return spikes ? <SpikeFigure rows={spikes} /> : null;
  }
  const study = steeringResult(summary);
  return study ? <SteeringFigure key={study.status} study={study} /> : null;
}
