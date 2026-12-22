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
  type OdorComparison,
} from './recorded';
import {count} from './lab';
import {
  alternatives,
  unmatched,
  passiveComparison,
  passiveResult,
  type Passive,
  type Metric,
} from './passive';
import {
  vibrationResult,
  vibrationControls,
  against,
  type Vibration,
  type VibrationControl,
} from './vibration';
import {Pfl3Figure} from './Pfl3Figure';
import {RelayFigure} from './RelayFigure';
import {ImagingClockFigure} from './ImagingClockFigure';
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

const odorLabels = {
  specific: 'Same odor',
  general: 'Other odors',
  optical: 'Optical controls',
  two_ranks: 'Two ranks',
};
type Reference = keyof typeof odorLabels | 'strongest';
const points = (value: number) => signed(100 * value, 3);

function OdorFigure({result}: {result: OdorComparison}) {
  const [reference, set] = useState<Reference>(result.external ? 'strongest' : 'specific');
  const labels = {...odorLabels, strongest: result.external ?? 'Strongest reference'};
  const options: Reference[] = result.external
    ? ['strongest', 'specific', 'general', 'optical', 'two_ranks']
    : ['specific', 'general', 'optical', 'two_ranks'];
  const records = result.external ? 'recordings' : 'flies';
  const rows = [...result.rows].sort((a, b) => a.date.localeCompare(b.date));
  const delta = rows.map((r) => (r[reference] ?? r.specific) - r.combined);
  const scale = Math.max(...delta.map(Math.abs), 1e-10);
  const [lo, hi] = result.interval;
  return (
    <>
      <div className="forecast-readings">
        <span>
          Primary gain<strong>{points(result.gain)}</strong>
        </span>
        <span>
          95% date interval
          <strong>
            {points(lo)} to {points(hi)}
          </strong>
        </span>
        <span>
          Checks met
          <strong>
            {result.met} of {result.total}
          </strong>
        </span>
      </div>
      <p className="lab-note">
        Rank error reduction in percentile points against{' '}
        {result.external ? 'the best of 14 references' : 'the stronger single history'}. The test
        requires at least 0.100 and an interval above zero.
        {result.status === 'exploratory' && ' These flies were used to select the model.'}
      </p>
      <div className="nulls-controls">
        <label className="lab-field">
          <span className="lab-field-label">Compare both histories with</span>
          <select value={reference} onChange={(e) => set(e.target.value as Reference)}>
            {options.map((key) => (
              <option key={key} value={key}>
                {labels[key]}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div aria-live="polite">
        <p className="lab-note">
          Both histories lowered error in {delta.filter((v) => v > 0).length} of {rows.length}{' '}
          {records} against {labels[reference].toLowerCase()}. Right of zero favors both histories.
        </p>
        <div className="odor-row comparison-heading">
          <span>{result.external ? 'Record' : 'Fly'}</span>
          <span>{result.external ? 'Odors' : 'Recorded'}</span>
          <span>Higher error · Lower error</span>
          <span>Gain</span>
        </div>
        {rows.map((row, i) => {
          const width = (50 * delta[i]) / scale;
          return (
            <div className="odor-row" key={row.fly}>
              <span>{row.fly}</span>
              <span>{result.external ? row.odors : row.date}</span>
              <span className="change-line" aria-hidden>
                <i
                  style={{
                    left: `${50 + Math.min(0, width)}%`,
                    width: `${Math.abs(width)}%`,
                    background: width < 0 ? 'var(--series-a)' : undefined,
                  }}
                />
              </span>
              <span>{points(delta[i])}</span>
            </div>
          );
        })}
      </div>
      <figcaption>
        The bars rescale for each comparison. The interval resamples {result.dates} date groups.
        Each {result.external ? 'recording' : 'fly'} has equal weight. The test result stays fixed.
        {result.external &&
          result.status !== 'exploratory' &&
          ' Recording labels do not establish distinct animals.'}
      </figcaption>
    </>
  );
}

function PassiveFigure({result}: {result: Passive}) {
  type Choice = keyof typeof alternatives;
  const [choice, setChoice] = useState<Choice>(result.best);
  const [metric, setMetric] = useState<Metric>('rmse');
  const selected = passiveComparison(result, choice, metric);
  const max = Math.max(1e-10, ...selected.rows.map((r) => Math.abs(r.gain)));
  const label = selected.after ? 'Onset with earlier sweep' : 'Matched model';
  const title = 'Repeated passive leg movements';
  return (
    <figure className="lab-figure study-profile" aria-label={title}>
      <div className="comparison-top">
        <strong>{title}</strong>
        <span className="lab-kicker">{phase[result.status]}</span>
      </div>
      <div className="forecast-readings">
        <span>
          Primary gain<strong>{signed(result.gain, 4)} mV</strong>
        </span>
        <span>
          95% recording interval
          <strong>
            {signed(result.interval[0], 4)} to {signed(result.interval[1], 4)}
          </strong>
        </span>
        <span>
          Checks met<strong>{result.met} of 11</strong>
        </span>
      </div>
      <p className="lab-note">
        The primary test requires at least 0.020 mV less RMSE than the best of 12 references (
        {unmatched[result.best].toLowerCase()}).{' '}
        {result.status === 'exploratory'
          ? 'These recordings informed the model.'
          : 'Changing the comparison preserves the original verdict.'}
      </p>
      <div className="nulls-controls">
        <label className="lab-field">
          <span className="lab-field-label">Compare voltage errors with</span>
          <select value={choice} onChange={(e) => setChoice(e.target.value as Choice)}>
            <optgroup label="Without the same step">
              {(Object.keys(unmatched) as (keyof typeof unmatched)[]).map((k) => (
                <option key={k} value={k}>
                  {alternatives[k]}
                </option>
              ))}
            </optgroup>
            <optgroup label="Same step available">
              <option value="copy">{alternatives.copy}</option>
              <option value="average">{alternatives.average}</option>
            </optgroup>
            <optgroup label="After observing onset">
              <option value="recent">{alternatives.recent}</option>
              <option value="onset">{alternatives.onset}</option>
              <option value="onset_motion">{alternatives.onset_motion}</option>
            </optgroup>
          </select>
        </label>
        <div className="segmented" role="group" aria-label="Voltage error">
          {(['rmse', 'mae'] as Metric[]).map((k) => (
            <button key={k} type="button" aria-pressed={metric === k} onClick={() => setMetric(k)}>
              {k.toUpperCase()}
            </button>
          ))}
        </div>
      </div>
      <div aria-live="polite">
        <p className="lab-note">
          {label} · {selected.candidate.toFixed(4)} mV vs {selected.baseline.toFixed(4)} mV. Lower{' '}
          {metric.toUpperCase()} in {selected.wins} of {selected.rows.length} recordings.
          {selected.after && ' Both methods can see the start of the new response.'}
        </p>
        <div className="odor-row comparison-heading">
          <span>ID</span>
          <span>Pairs · Rate</span>
          <span>Higher error · Lower error</span>
          <span>Gain (mV)</span>
        </div>
        {selected.rows.map((row) => {
          const width = (50 * row.gain) / max;
          return (
            <div className="odor-row" key={row.fly}>
              <span>{row.fly}</span>
              <span>
                {row.steps} · {row.fps} Hz
              </span>
              <span className="change-line" aria-hidden>
                <i
                  style={{
                    left: 50 + Math.min(0, width) + '%',
                    width: Math.abs(width) + '%',
                    background: width < 0 ? 'var(--series-a)' : undefined,
                  }}
                />
              </span>
              <span>{signed(row.gain, 4)}</span>
            </div>
          );
        })}
      </div>
      <figcaption>
        Right of zero favors the model with the earlier response. Each recording has equal weight
        across {result.pairs} movement pairs. The bars rescale with the comparison. The experiment
        measured voltage during passive movement.
      </figcaption>
    </figure>
  );
}

function VibrationFigure({result}: {result: Vibration}) {
  const [choice, setChoice] = useState<VibrationControl>('reference_uv');
  const selected = against(result, choice);
  const max = Math.max(1e-10, ...selected.rows.map((r) => Math.abs(r.margin)));
  const title = 'Voltage during 200 Hz leg vibration';
  return (
    <figure className="lab-figure study-profile" aria-label={title}>
      <div className="comparison-top">
        <strong>{title}</strong>
        <span className="lab-kicker">{phase[result.status]}</span>
      </div>
      <div className="forecast-readings">
        <span>
          Median above all controls<strong>{signed(result.median, 3)} µV</strong>
        </span>
        <span>
          95% recording interval
          <strong>
            {signed(result.interval[0], 3)} to {signed(result.interval[1], 3)}
          </strong>
        </span>
        {result.development ? (
          <span>
            Early recordings<strong>{result.rows.length}</strong>
          </span>
        ) : (
          <span>
            Checks met<strong>{result.met} of 7</strong>
          </span>
        )}
      </div>
      <p className="lab-note">
        Each bar compares the 400 Hz voltage signal with a possible source of interference. The
        primary test uses the largest of five controls for each recording.{' '}
        {result.development
          ? 'These recordings informed the test.'
          : 'Changing the control keeps the original result above.'}
      </p>
      <div className="nulls-controls">
        <label className="lab-field">
          <span className="lab-field-label">Compare the 400 Hz signal with</span>
          <select value={choice} onChange={(e) => setChoice(e.target.value as VibrationControl)}>
            {(Object.keys(vibrationControls) as VibrationControl[]).map((k) => (
              <option key={k} value={k}>
                {vibrationControls[k]}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div aria-live="polite">
        <p className="lab-note">
          Above this control in {selected.wins} of {result.rows.length} recordings. Median
          difference {signed(selected.median, 3)} µV.
        </p>
        <div className="odor-row comparison-heading">
          <span>ID</span>
          <span>Signal · Control (µV)</span>
          <span>Below · Above control</span>
          <span>Gap (µV)</span>
        </div>
        {selected.rows.map((row) => {
          const width = (50 * row.margin) / max;
          return (
            <div className="odor-row" key={row.fly}>
              <span>{row.fly}</span>
              <span>
                {row.amplitude_uv.toFixed(3)} · {row.control.toFixed(3)}
              </span>
              <span className="change-line" aria-hidden>
                <i
                  style={{
                    left: 50 + Math.min(0, width) + '%',
                    width: Math.abs(width) + '%',
                    background: width < 0 ? 'var(--series-a)' : undefined,
                  }}
                />
              </span>
              <span>{signed(row.margin, 3)}</span>
            </div>
          );
        })}
      </div>
      <figcaption>
        Bars rescale with the selected control. {result.phase} of {result.rows.length} recordings
        met the phase criterion across repeated vibrations.{' '}
        {result.total > result.rows.length && <>{result.total - result.rows.length} excluded. </>}
        This measurement cannot identify the source of the signal.
      </figcaption>
    </figure>
  );
}

export function RecordedFigure({command, summary}: {command: string | null; summary: unknown}) {
  if (command === 'imaging-clock') return <ImagingClockFigure summary={summary} />;
  if (command === 'relay-map') return <RelayFigure summary={summary} />;
  if (command === 'pfl3-steering' || command === 'spike-latency') {
    return <Pfl3Figure command={command} summary={summary} />;
  }
  if (command === 'leg-vibration') {
    const result = vibrationResult(summary);
    return result ? <VibrationFigure key={result.status} result={result} /> : null;
  }
  if (command === 'leg-voltage') {
    const response = passiveResult(summary);
    return response ? (
      <PassiveFigure key={response.status + response.best} result={response} />
    ) : null;
  }
  const result = asRecorded(command, summary);
  if (!result) return null;
  const maze = result.kind === 'maze';
  const scores = legComparisons(summary);
  const title = maze
    ? 'Y-maze exit forecasts'
    : result.kind === 'odor'
      ? result.external
        ? 'Odor responses across studies'
        : 'Repeat odor responses'
      : 'Right-leg response profiles';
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
      ) : result.kind === 'odor' ? (
        <OdorFigure result={result} />
      ) : (
        <LegFigure rows={result.rows} />
      )}
    </figure>
  );
}
