import {useState, type CSSProperties, type FormEvent} from 'react';
import {ArrowRight, Plus, X} from 'lucide-react';
import type {Job} from '../types';
import {routeHash} from '../route';
import {
  CellTypeField,
  JobProgress,
  Labels,
  SectionHead,
  useWidth,
  type Circuit,
} from '../lab/parts';
import {SIDE_WORDS, TypeList} from '../lab/formparts';
import {isOpenLoop, type OpenLoopResult} from '../lab/lab';
import {startFor, type DriveRow} from '../lab/openloop';
import {useExperiment} from '../lab/useExperiment';
import {compareRows, differs, signedText, type CompareRow, type Side} from './edit';

// The question an edit was made for: the same open-loop experiment, the same drive, settings and
// seed, run once on the brain and once on its edit. The two answers sit side by side and the
// difference is the one red thing.

const SIDES: Side[] = ['both', 'left', 'right'];

function CompareFigure({rows, units}: {rows: CompareRow[]; units: string}) {
  const [box, width] = useWidth<HTMLDivElement>(560);
  const W = Math.max(300, width);
  const nameW = Math.min(170, W * 0.3);
  const diffW = 96;
  const barW = Math.max(60, W - nameW - diffW - 16);
  const largest = Math.max(1e-12, ...rows.flatMap((r) => [r.parent ?? 0, r.edit ?? 0]));
  const rowH = 34;
  const H = rows.length * rowH + 26;
  const x = (v: number | null) => (v === null ? 0 : (barW * Math.max(0, v)) / largest);
  return (
    <div className="ed-cmp" ref={box}>
      <svg
        width={W}
        height={H}
        role="img"
        aria-label="Mean activity in the brain and in its edit, part by part"
      >
        <text className="ed-cmp-head" x={nameW} y={12}>
          the brain
        </text>
        <text className="ed-cmp-head edit" x={nameW} y={24}>
          its edit
        </text>
        <text className="ed-cmp-head" x={W - 4} y={18} textAnchor="end">
          difference
        </text>
        {rows.map((r, i) => {
          const y = 32 + i * rowH;
          const red = differs(r);
          const clip = r.cell_type.length > 22 ? `${r.cell_type.slice(0, 21)}…` : r.cell_type;
          return (
            <g
              key={r.cell_type}
              className={`ed-cmp-row${red ? ' differs' : ''}`}
              style={{'--k': i} as CSSProperties}
            >
              <title>{`${r.cell_type}: ${signedText(r.parent).replace('+', '')} in the brain, ${signedText(r.edit).replace('+', '')} in its edit`}</title>
              <text className="ed-cmp-name" x={nameW - 10} y={y + 12} textAnchor="end">
                {clip}
              </text>
              <rect className="ed-cmp-track" x={nameW} y={y} width={barW} height={9} />
              <rect className="ed-cmp-bar parent" x={nameW} y={y} width={x(r.parent)} height={9} />
              <rect className="ed-cmp-track" x={nameW} y={y + 12} width={barW} height={9} />
              <rect
                className={`ed-cmp-bar edit${red ? ' red' : ''}`}
                x={nameW}
                y={y + 12}
                width={x(r.edit)}
                height={9}
              />
              <text
                className={`ed-cmp-diff${red ? ' red' : ''}`}
                x={W - 4}
                y={y + 15}
                textAnchor="end"
              >
                {r.missing === 'edit'
                  ? 'removed'
                  : r.missing === 'parent'
                    ? 'new'
                    : red
                      ? signedText(r.difference)
                      : 'same'}
              </text>
            </g>
          );
        })}
      </svg>
      <p className="ed-caption">
        Mean activity over the last part of the run ({units}). The upper bar is the brain, the lower
        its edit. A part the edit removed is said, never drawn as zero.
      </p>
      <details className="ed-numbers">
        <summary>The numbers</summary>
        <table>
          <thead>
            <tr>
              <th scope="col">Part</th>
              <th scope="col">Brain</th>
              <th scope="col">Edit</th>
              <th scope="col">Difference</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.cell_type}>
                <td>{r.cell_type}</td>
                <td>{r.parent === null ? '—' : r.parent.toFixed(5)}</td>
                <td>{r.edit === null ? '—' : r.edit.toFixed(5)}</td>
                <td className={differs(r) ? 'red' : undefined}>{signedText(r.difference, 5)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}

export function Compare({
  parent,
  edit,
  parentInfo,
  touched,
  removed,
  jobs,
  jobsLoaded,
  refreshJobs,
  cancelJob,
}: {
  parent: string;
  edit: string;
  parentInfo: Circuit | undefined;
  // The parts the edit names, which the comparison measures first.
  touched: string[];
  // Parts the edit removed whole, which cannot be measured in it.
  removed: string[];
  jobs: Job[];
  jobsLoaded: boolean;
  refreshJobs: () => void;
  cancelJob: (id: string) => void;
}) {
  const start = startFor(parentInfo);
  const [drive, setDrive] = useState<DriveRow[]>(start.drive ?? []);
  const [measure, setMeasure] = useState<string[]>(
    touched.filter((t) => !removed.includes(t)).slice(0, 32),
  );
  const [suggested, setSuggested] = useState(!!parentInfo?.suggested_parameters);
  const [ms, setMs] = useState(500);
  const [seed, setSeed] = useState(0);
  const [problem, setProblem] = useState('');
  const a = useExperiment(`edit-compare:${edit}:parent`, jobs, jobsLoaded, refreshJobs);
  const b = useExperiment(`edit-compare:${edit}:edit`, jobs, jobsLoaded, refreshJobs);
  const busy =
    a.sending ||
    b.sending ||
    [a.job, b.job].some((j) => j && ['queued', 'running'].includes(j.status));
  const body = (circuit: string) => ({
    circuit,
    suggested,
    drive: drive.map((d) => ({cell_type: d.cell_type.trim(), side: d.side, value: d.value})),
    manipulations: [],
    measure,
    ms,
    average_ms: Math.min(100, ms),
    seed,
  });
  const run = async (e: FormEvent) => {
    e.preventDefault();
    if (drive.some((d) => !d.cell_type.trim()))
      return setProblem('Choose a cell type for every drive, or remove the empty one.');
    if (!drive.length)
      return setProblem('Drive at least one part, or nothing will be active to compare.');
    setProblem('');
    if (await a.submit('/api/experiments/open-loop', body(parent)))
      await b.submit('/api/experiments/open-loop', body(edit));
  };
  const one = a.detail?.summary;
  const two = b.detail?.summary;
  const ready = isOpenLoop(one) && isOpenLoop(two);
  const rows = ready
    ? compareRows(
        (one as OpenLoopResult).rows,
        (two as OpenLoopResult).rows,
        measure.length ? measure : [],
      ).slice(0, 40)
    : [];
  const changedCount = rows.filter(differs).length;
  return (
    <section className="ed-question" aria-labelledby="ed-question-title">
      <SectionHead label={`${parent} and ${edit}`} title="Ask the question" id="ed-question-title">
        <p className="lab-hint">
          One open-loop experiment, run on the brain and on its edit with the same drive, settings
          and seed. Nothing is silenced in either run, so any difference comes from the edit.
        </p>
      </SectionHead>
      <div className="ed-question-split">
        <form className="ed-question-form" onSubmit={run} aria-label="The question">
          <p className="lab-field-label">Drive</p>
          <ol className="form-rows">
            {drive.map((d, i) => (
              <li key={i} className="form-row drive-row">
                <CellTypeField
                  circuit={parent}
                  value={d.cell_type}
                  label={`Driven part ${i + 1}`}
                  hideLabel
                  onChange={(v) =>
                    setDrive(drive.map((x, k) => (k === i ? {...x, cell_type: v} : x)))
                  }
                />
                <select
                  aria-label={`Side of driven part ${i + 1}`}
                  value={d.side}
                  onChange={(e) =>
                    setDrive(
                      drive.map((x, k) => (k === i ? {...x, side: e.target.value as Side} : x)),
                    )
                  }
                >
                  {SIDES.map((s) => (
                    <option key={s} value={s}>
                      {SIDE_WORDS[s]}
                    </option>
                  ))}
                </select>
                <input
                  type="number"
                  aria-label={`Drive of part ${i + 1}, 0 to 1`}
                  min={0}
                  max={1}
                  step={0.05}
                  value={d.value}
                  onChange={(e) =>
                    setDrive(
                      drive.map((x, k) => (k === i ? {...x, value: Number(e.target.value)} : x)),
                    )
                  }
                />
                <button
                  type="button"
                  className="icon-button"
                  aria-label={`Remove driven part ${i + 1}`}
                  onClick={() => setDrive(drive.filter((_, k) => k !== i))}
                >
                  <X size={14} aria-hidden />
                </button>
              </li>
            ))}
          </ol>
          <button
            type="button"
            className="text-button add-row"
            disabled={drive.length >= 32}
            onClick={() => setDrive([...drive, {cell_type: '', side: 'both', value: 0.5}])}
          >
            <Plus size={13} aria-hidden /> Drive a part
          </button>
          <p className="lab-field-label ed-measure-label">Measure</p>
          <TypeList
            circuit={edit}
            values={measure}
            onChange={setMeasure}
            label="Measured cell types"
            empty="Every part. The comparison shows the forty most active."
          />
          <div className="ed-row">
            <label className="lab-field inline">
              <span className="lab-field-label">Run, ms</span>
              <input
                type="number"
                min={1}
                max={10000}
                value={ms}
                onChange={(e) => setMs(Number(e.target.value))}
              />
            </label>
            <label className="lab-field inline">
              <span className="lab-field-label">Seed</span>
              <input
                type="number"
                min={0}
                value={seed}
                onChange={(e) => setSeed(Number(e.target.value))}
              />
            </label>
          </div>
          {parentInfo?.suggested_parameters && (
            <label className="check-row">
              <input
                type="checkbox"
                checked={suggested}
                onChange={(e) => setSuggested(e.target.checked)}
              />
              <span>Start both from the brain’s suggested parameters</span>
            </label>
          )}
          {problem && <p className="lab-note error">{problem}</p>}
          {(a.error || b.error) && (
            <p className="lab-note error" role="alert">
              {a.error || b.error}
            </p>
          )}
          <div className="form-actions">
            <button type="submit" className="primary-button" disabled={busy}>
              Run on both <ArrowRight size={14} aria-hidden />
            </button>
          </div>
        </form>
        <div className="ed-question-answer" aria-live="polite">
          {a.job && a.job.status !== 'done' && <JobProgress job={a.job} cancel={cancelJob} />}
          {b.job && b.job.status !== 'done' && <JobProgress job={b.job} cancel={cancelJob} />}
          {(a.readError || b.readError) && (
            <p className="lab-note error">{a.readError || b.readError}</p>
          )}
          {ready ? (
            <>
              <p className="ed-verdict">
                {changedCount
                  ? `${changedCount} of ${rows.length} measured ${rows.length === 1 ? 'part differs' : 'parts differ'} between the brain and its edit.`
                  : `No measured part differs between the brain and its edit in this experiment.`}
              </p>
              <CompareFigure rows={rows} units={(two as OpenLoopResult).units} />
              <Labels
                labels={(two as OpenLoopResult).labels}
                note="The edit is a what-if, not measured wiring. These results describe this simulation, not the animal."
              />
              <p className="lab-links">
                <a href={routeHash('reports', {id: a.detail!.id})}>
                  The brain’s report <ArrowRight size={13} aria-hidden />
                </a>{' '}
                <a href={routeHash('reports', {id: b.detail!.id})}>
                  The edit’s report <ArrowRight size={13} aria-hidden />
                </a>
              </p>
            </>
          ) : (
            !a.job && (
              <div className="lab-empty quiet">
                <p className="lab-empty-title">The two answers appear here.</p>
                <p>
                  Each run starts from rest. The difference between them is drawn in red, with its
                  number.
                </p>
              </div>
            )
          )}
        </div>
      </div>
    </section>
  );
}
