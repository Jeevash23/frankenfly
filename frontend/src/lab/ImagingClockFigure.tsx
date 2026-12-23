import {useState} from 'react';
import {endings, imagingClock, type ClockResult} from './imagingClock';
import './imagingClock.css';

const digits = (n: number) => n.toLocaleString('en-US');

function Timing({report: d}: {report: ClockResult}) {
  const [horizon, select] = useState(d.horizon_ms);
  const row =
    d.rows.find((r) => r.horizon_ms === horizon) ??
    d.rows.find((r) => r.horizon_ms === d.horizon_ms)!;
  const target = row.horizon_ms;
  const ceiling = Math.ceil(Math.max(d.delays_ms.guarded.max, target) / 100) * 100;
  const pct = (v: number) => (100 * v) / ceiling + '%';
  const labels = {
    last_plane: 'Last plane timestamp',
    end: 'End of exposure',
    guarded: 'End + ' + d.guard_ms + ' ms buffer',
  };
  const c = d.camera;
  return (
    <figure className="lab-figure study-profile image-clock" aria-label="Image availability">
      <div className="comparison-top">
        <strong>Image availability</strong>
        <span className="lab-kicker">One fly · f1</span>
      </div>
      <div className="forecast-readings">
        <span>
          Displayed samples<strong>{digits(d.samples)}</strong>
        </span>
        <span>
          Native stacks<strong>{digits(d.stacks)}</strong>
        </span>
        <span>
          Planes per stack<strong>{d.planes}</strong>
        </span>
        <span>
          Slice interval<strong>{d.plane_ms.toFixed(2)} ms</strong>
        </span>
      </div>
      <div className="clock-controls">
        <label className="lab-field">
          <span className="lab-field-label">Forecast horizon</span>
          <select value={target} onChange={(e) => select(Number(e.target.value))}>
            {d.rows.map((q) => (
              <option key={q.horizon_ms} value={q.horizon_ms}>
                {q.horizon_ms === 0 ? 'At cutoff' : '+' + q.horizon_ms + ' ms'}
              </option>
            ))}
          </select>
        </label>
        <p role="status">
          {digits(row.last_plane)} of {digits(d.samples)} displayed samples need a plane timestamped
          after {target === 0 ? 'the cutoff' : 'the ' + target + ' ms target'}.
        </p>
      </div>
      <div className="clock-scale clock-grid">
        <span>Measured from display time</span>
        <div className="clock-ticks">
          <span>0</span>
          <span>{ceiling / 2}</span>
          <span>{ceiling} ms</span>
        </div>
        <span>Later than target</span>
      </div>
      {endings.map((k) => {
        const q = d.delays_ms[k];
        return (
          <div key={k} className="clock-track clock-grid">
            <div>
              {labels[k]}
              <small>
                {q.min.toFixed(2)}–{q.max.toFixed(2)} ms
              </small>
            </div>
            <div className="clock-ruler" aria-hidden="true">
              <span
                className="clock-extent"
                style={{left: pct(q.min), width: pct(q.max - q.min)}}
              />
              <span className="clock-median" style={{left: pct(q.median)}} />
              <span className="clock-target" style={{left: pct(target)}} />
            </div>
            <div>
              {digits(row[k])}
              <small>{((100 * row[k]) / d.samples).toFixed(1)}%</small>
            </div>
          </div>
        );
      })}
      <div className="clock-key">
        <span>
          <i />
          Range
        </span>
        <span>
          <i />
          Median
        </span>
        <span>
          <i />
          Target
        </span>
      </div>
      <p className="lab-note">
        The median last plane arrives {d.delays_ms.last_plane.median.toFixed(2)} ms after display
        time. The end estimate adds one slice interval. The {d.guard_ms} ms buffer is an assumption.
        A forecast can only use images available at the cutoff.
      </p>
      <figcaption>
        Two ways of reconstructing the original signal agree at {digits(d.checked)} stack times
        across {d.channels} channels. The camera record has {digits(c.gaps)} gaps, including{' '}
        {digits(c.resets)} tracker resets. In the aligned data, {digits(c.centered_matches)} of{' '}
        {digits(c.centered_tested)} tested rotations match a centered five-frame mean.
      </figcaption>
    </figure>
  );
}

export function ImagingClockFigure({summary}: {summary: unknown}) {
  const d = imagingClock(summary);
  return d ? <Timing key={d.horizon_ms + '-' + d.guard_ms} report={d} /> : null;
}
