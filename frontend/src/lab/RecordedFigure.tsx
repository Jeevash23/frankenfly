import {useState} from 'react';
import {
  asRecorded,
  legs,
  legComparisons,
  mazeChange,
  type MazeMetric,
  type MazeRow,
  type LegMode,
  type LegRow,
} from './recorded';
import {count} from './lab';
import './recorded.css';

const mazeNames: Record<MazeMetric, string> = {
  loss: 'Log loss',
  brier: 'Brier score',
  accuracy: 'Accuracy',
};
const legNames: Record<LegMode, string> = {
  change: 'Observed change',
  signed: 'Signed wiring',
  unsigned: 'Unsigned reach',
  direct: 'Direct only',
};
const phase = {
  exploratory: 'Development only',
  pass: 'Passed all checks',
  fail: 'Did not pass',
  inconclusive: 'Inconclusive',
};
const signed = (v: number, digits: number) => {
  const s = Math.abs(v).toFixed(digits);
  return (Number(s) === 0 ? '' : v < 0 ? '−' : '+') + s;
};

function MazeFigure({rows, partial}: {rows: MazeRow[]; partial: boolean}) {
  const [metric, set] = useState<MazeMetric>('loss');
  const changes = rows.map((row) => ({...row, ...mazeChange(row, metric)}));
  const max = Math.max(...changes.map((x) => Math.abs(x.gain)), 1e-10);
  const accuracy = metric === 'accuracy';
  const format = (value: number) => (accuracy ? (100 * value).toFixed(2) + '%' : value.toFixed(5));
  return (
    <>
      {partial && (
        <p className="lab-note">
          <strong>Stopped after {rows.length} of 3 files.</strong> These scores describe the
          completed records only. There is no combined result.
        </p>
      )}
      <div className="nulls-controls">
        <div className="segmented" role="group" aria-label="Maze outcome">
          {(Object.keys(mazeNames) as MazeMetric[]).map((key) => (
            <button key={key} type="button" aria-pressed={metric === key} onClick={() => set(key)}>
              {mazeNames[key]}
            </button>
          ))}
        </div>
      </div>
      <p className="lab-note">
        A bar to the right favors updated visit counts.{' '}
        {metric === 'loss'
          ? 'Log loss in nats per choice is the primary measure.'
          : accuracy
            ? 'Accuracy change is in percentage points.'
            : 'Lower Brier scores mean smaller probability errors.'}
      </p>
      <div className="maze-grid" aria-live="polite">
        <div className="maze-field comparison-heading" aria-hidden>
          <span>Recording</span>
          <span>Reference</span>
          <span>Updated</span>
          <span>Gain</span>
        </div>
        {changes.map((row) => (
          <div className="maze-field" key={row.cohort}>
            <span>
              {row.cohort}
              <small>
                {count(row.records)} records · {count(row.choices)} choices
              </small>
            </span>
            <span>
              <small>Reference</small>
              {format(row.reference)}
            </span>
            <span>
              <small>Updated</small>
              {format(row.updated)}
            </span>
            <span>
              <small>Gain</small>
              {accuracy ? signed(row.gain * 100, 3) + ' pp' : signed(row.gain, 6)}
            </span>
            <span className="change-line" aria-hidden>
              <i
                style={{
                  width: `${(50 * Math.abs(row.gain)) / max}%`,
                  left: `${50 + Math.min(0, (50 * row.gain) / max)}%`,
                }}
              />
            </span>
          </div>
        ))}
      </div>
      <figcaption>
        Each record gets equal weight within its file. The transfer requires three complete files.
        The full report gives the comparison with the simpler arm tally.
      </figcaption>
    </>
  );
}

function LegFigure({rows}: {rows: LegRow[]}) {
  const [mode, set] = useState<LegMode>('change');
  const change = mode === 'change';
  const maximum = change
    ? Math.max(0.01, ...rows.flatMap((row) => legs.map((l) => Math.abs(row[`change_${l}`]))))
    : 1;
  return (
    <>
      <div className="nulls-controls">
        <label className="lab-field">
          <span className="lab-field-label">Right leg measure</span>
          <select value={mode} onChange={(e) => set(e.target.value as LegMode)}>
            {(Object.keys(legNames) as LegMode[]).map((key) => (
              <option key={key} value={key}>
                {legNames[key]}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="lab-note">
        {change
          ? 'Change in speed during stimulation, divided by total speed across all three legs before and during stimulation. The center marks zero and the largest absolute change sets the scale.'
          : 'Share of the predicted drive to the three right legs. Each row totals 100% before rounding. Observed changes appear below each share.'}
      </p>
      <div aria-live="polite">
        <div className="leg-field comparison-heading">
          <span>Line</span>
          <span>Front</span>
          <span>Middle</span>
          <span>Hind</span>
        </div>
        {rows.map((row) => (
          <div key={row.line} className="leg-field">
            <span>
              {row.line}
              <small>
                {count(row.flies)} {row.flies === 1 ? 'fly' : 'flies'}
              </small>
            </span>
            {legs.map((leg) => {
              const value = row[`${mode}_${leg}`];
              const fraction = ((change ? 50 : 100) * value) / maximum;
              return (
                <span key={leg}>
                  <span className="visually-hidden">{leg.replace('_', ' ')} </span>
                  {change ? signed(100 * value, 1) : (100 * value).toFixed(1)}%
                  <span className={change ? 'change-line' : 'change-line share'} aria-hidden>
                    <i
                      style={{
                        left: `${(change ? 50 : 0) + Math.min(0, fraction)}%`,
                        width: `${Math.abs(fraction)}%`,
                      }}
                    />
                  </span>
                  {!change && <small>Observed {signed(100 * row[`change_${leg}`], 1)}%</small>}
                </span>
              );
            })}
          </div>
        ))}
      </div>
      <figcaption>
        Use the three columns to compare the relative pattern within each line. The full report
        compares patterns across lines after subtracting common line and leg effects.
      </figcaption>
    </>
  );
}

export function RecordedFigure({command, summary}: {command: string | null; summary: unknown}) {
  const result = asRecorded(command, summary);
  if (!result) return null;
  const maze = result.kind === 'maze';
  const scores = legComparisons(summary);
  const title = maze ? 'Y-maze exit forecasts' : 'Right-leg response profiles';
  return (
    <figure className="lab-figure study-profile" aria-label={title}>
      <div className="comparison-top">
        <strong>{title}</strong>
        <span className="lab-kicker">{phase[result.status]}</span>
      </div>
      {scores.length > 0 && (
        <>
          <div className="forecast-readings">
            {scores.map(({label, value}) => (
              <span key={label}>
                {label}
                <strong>{value.toFixed(3)}</strong>
              </span>
            ))}
          </div>
          <p className="lab-note">
            Similarity to the recorded pattern ranges from −1 to 1. Higher is closer. The grooming
            prior favors the front leg for aDN1 alone.
          </p>
        </>
      )}
      {result.kind === 'maze' ? (
        <MazeFigure rows={result.rows} partial={result.status === 'inconclusive'} />
      ) : (
        <LegFigure rows={result.rows} />
      )}
    </figure>
  );
}
