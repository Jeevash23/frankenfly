import {useMemo, useState} from 'react';
import {count, num, signed} from './lab';
import {MarkedName} from '../parts/Mark';
import {ActivityFilm} from './ActivityFilm';
import {TraceFigure} from './TraceFigure';
import {
  MAX_ROWS,
  defaultShown,
  peakChange,
  startTime,
  traceProblem,
  type TraceResult,
} from './trace';

// A saved open-loop trace, read: what was driven and switched, the traces of the parts that moved,
// the film of every part, and the end-of-run numbers. The page and Reports both show it this way.
// A damaged report is said in a sentence instead of drawn.

function driveWords(drive: TraceResult['drive']): string {
  if (!drive.length) return 'nothing driven from the start';
  const named = drive.map((d) => `${d.cell_type}${d.side !== 'both' ? ` (${d.side})` : ''}`);
  const values = [...new Set(drive.map((d) => d.value))];
  const list =
    named.length > 3
      ? `${named.slice(0, 2).join(', ')} and ${named.length - 2} more`
      : named.join(', ');
  return `${list} at ${values.length === 1 ? values[0] : 'their values'}`;
}

export function TraceView({result}: {result: TraceResult}) {
  const problem = useMemo(() => traceProblem(result), [result]);
  if (problem)
    return (
      <p className="lab-note error trace-damaged" role="alert">
        This trace cannot be drawn. {problem} Its files may still be read below.
      </p>
    );
  return <TraceDrawing result={result} />;
}

function TraceDrawing({result}: {result: TraceResult}) {
  const trace = result.trace;
  const t = trace.t_ms;
  const names = useMemo(() => trace.parts.map((p) => p.cell_type), [trace]);
  const [time, setTime] = useState(() => startTime(trace, result.events));
  const start = useMemo(() => defaultShown(trace, result.measured ?? 'every'), [trace]);
  const [shown, setShown] = useState(start.shown);
  const peaks = useMemo(() => peakChange(trace.baseline, trace.manipulated), [trace]);
  // The part that moved most, among those not driven or changed by hand: their change is set by it.
  const marked = useMemo(() => {
    let best = -1;
    trace.parts.forEach((p, i) => {
      if (p.driven || p.manipulated_type) return;
      if (peaks[i] > 0 && (best < 0 || peaks[i] > peaks[best])) best = i;
    });
    return best >= 0 ? trace.parts[best].cell_type : null;
  }, [trace, peaks]);
  const flags = useMemo(
    () =>
      Object.fromEntries(
        trace.parts
          .filter((p) => p.driven || p.manipulated_type)
          .map((p) => [p.cell_type, p.manipulated_type ? 'changed by hand' : 'driven']),
      ),
    [trace],
  );
  const byHand = useMemo(
    () => trace.parts.filter((p) => p.manipulated_type).map((p) => p.cell_type),
    [trace],
  );
  const events = result.events.map((e) => ({at_ms: e.at_ms, text: e.text}));
  const filmParts = useMemo(
    () =>
      trace.parts.map((p) => ({
        key: p.cell_type,
        group: p.super_class ?? '',
        subgroup: p.cell_class ?? '',
        neurons: p.neurons,
      })),
    [trace],
  );
  const relative = !!result.labels?.weights;
  const fromStart = result.interventions.map(
    (m) =>
      `${m.cell_type}${m.side !== 'both' ? ` (${m.side})` : ''} ${m.mode === 'silence' ? 'silenced' : m.mode === 'scale' ? `scaled ×${m.value}` : `activated at ${m.value}`}`,
  );
  const drawn = shown.slice(0, MAX_ROWS);
  return (
    <div className="trace-view">
      <p className="lab-sentence">
        <span className="lab-kicker">Drive</span> {driveWords(result.drive)}
        <span className="lab-arrow" aria-hidden>
          →
        </span>
        <span className="lab-kicker">From the start</span>{' '}
        {fromStart.length ? fromStart.join(', ') : 'nothing changed'}
        <span className="lab-arrow" aria-hidden>
          →
        </span>
        <span className="lab-kicker">Switches</span> {result.events.length || 'none'}
        <span className="lab-arrow" aria-hidden>
          →
        </span>
        <span className="lab-kicker">Recorded</span> {count(result.types_measured)}{' '}
        {result.types_measured === 1 ? 'part' : 'parts'}, every {result.record_every_ms} ms
      </p>
      {result.events.length > 0 && (
        <ol className="trace-timetable" aria-label="The switches">
          {result.events.map((e) => (
            <li key={`${e.event}-${e.at_ms}`}>
              <button
                type="button"
                onClick={() => setTime(e.at_ms)}
                aria-label={`Go to ${e.at_ms} ms, ${e.text}`}
              >
                <span className="trace-at">{e.at_ms} ms</span>
                <span className="trace-what">
                  {e.text.charAt(0).toUpperCase() + e.text.slice(1)}
                  {e.effect && <small>{e.effect}</small>}
                </span>
                <span className="trace-more">
                  {count(e.neurons)}{' '}
                  {relative
                    ? e.neurons === 1
                      ? 'node'
                      : 'nodes'
                    : e.neurons === 1
                      ? 'neuron'
                      : 'neurons'}
                </span>
              </button>
            </li>
          ))}
        </ol>
      )}
      <section className="trace-section" aria-label="Traces">
        <h4 className="trace-subhead">Parts over time</h4>
        <TraceFigure
          t={t}
          names={names}
          series={trace.manipulated}
          baseline={trace.baseline}
          events={events}
          time={time}
          onTime={setTime}
          shown={shown}
          onShown={setShown}
          flags={flags}
          marked={marked}
          units={result.units}
          quiet={start.quiet}
        />
      </section>
      <section className="trace-section" aria-label="The film">
        <h4 className="trace-subhead">Every part, as it runs</h4>
        <ActivityFilm
          t={t}
          parts={filmParts}
          series={trace.manipulated}
          baseline={trace.baseline}
          events={events}
          time={time}
          onTime={setTime}
          chosen={drawn}
          apart={byHand}
          onPick={(key) => setShown((s) => (s.includes(key) ? s : [...s, key]))}
          units={result.units}
          groupWord={relative ? 'group' : 'super class'}
        />
      </section>
      <details className="lab-numbers">
        <summary>The numbers at the end</summary>
        <p className="lab-hint">
          Mean activity over the last {result.average_ms} ms of {result.ms} ms, {result.units}, as
          an ordinary open-loop run reports it. Every sample is in the CSV.
        </p>
        <div
          className="lab-table-wrap"
          tabIndex={0}
          role="region"
          aria-label="The numbers at the end"
        >
          <table className="lab-table">
            <thead>
              <tr>
                <th>Part</th>
                <th style={{textAlign: 'right'}}>Neurons (L/R)</th>
                <th style={{textAlign: 'right'}}>Without the changes</th>
                <th style={{textAlign: 'right'}}>With them</th>
                <th style={{textAlign: 'right'}}>Difference</th>
                <th style={{textAlign: 'right'}}>Left</th>
                <th style={{textAlign: 'right'}}>Right</th>
              </tr>
            </thead>
            <tbody>
              {result.rows.slice(0, 200).map((r) => (
                <tr key={r.cell_type}>
                  <td>
                    <MarkedName circuit={result.circuit} part={r.cell_type} />
                    {r.manipulated_type ? ' (changed by hand)' : r.driven ? ' (driven)' : ''}
                  </td>
                  <td style={{textAlign: 'right'}}>
                    {r.neurons} ({r.left}/{r.right})
                  </td>
                  <td style={{textAlign: 'right'}}>{num(r.baseline)}</td>
                  <td style={{textAlign: 'right'}}>{num(r.manipulated)}</td>
                  <td style={{textAlign: 'right'}}>{signed(r.change)}</td>
                  <td style={{textAlign: 'right'}}>{signed(r.change_left)}</td>
                  <td style={{textAlign: 'right'}}>{signed(r.change_right)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {result.rows.length > 200 && (
            <p className="lab-hint">
              The 200 that changed most of {count(result.rows.length)}. All are in the JSON.
            </p>
          )}
        </div>
      </details>
    </div>
  );
}
