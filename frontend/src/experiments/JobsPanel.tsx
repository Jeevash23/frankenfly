import {
  ArrowRight,
  ClipboardCheck,
  Crosshair,
  Hammer,
  PawPrint,
  ShieldCheck,
  Shuffle,
  Square,
} from 'lucide-react';
import {routeHash} from '../route';
import {reportResult} from '../lab/lab';
import type {Job} from '../types';
import {jobActive, jobStatus} from '../jobs';

const SHOWN = 50;

// Circuit builds, replay checks and scorecards running in their own processes, newest first.
export function JobsPanel({jobs, cancel}: {jobs: Job[]; cancel: (id: string) => void}) {
  if (!jobs.length)
    return (
      <section className="panel empty-research" aria-label="Background jobs">
        <h3>No background jobs.</h3>
        <p>
          Circuit builds, imports, experiments, replay checks and scorecards run in their own
          processes and are listed here while they run and after they finish.
        </p>
      </section>
    );
  const shown = jobs.slice(0, SHOWN);
  return (
    <section className="panel jobs-panel" aria-label="Background jobs">
      <div className="panel-heading">
        <div>
          <h2>Background jobs</h2>
        </div>
        <span className="subtle-label">Each in its own process</span>
      </div>
      <ul>
        {shown.map((job) => (
          <li key={job.id} className={`job-row ${job.status}`}>
            {(() => {
              const Icon = ICONS[job.kind] ?? ShieldCheck;
              return <Icon size={14} aria-hidden />;
            })()}
            <span className="job-label">
              {job.label}
              <small>
                {jobStatus(job)}
                {job.status === 'done' && job.kind === 'replay' && isVerdict(job.result)
                  ? job.result.ok
                    ? ' · replay matches'
                    : ' · replay differs'
                  : ''}
              </small>
            </span>
            {job.status === 'running' && job.progress !== null && (
              <progress max={1} value={job.progress} aria-label={`${job.label} progress`} />
            )}
            {job.status === 'done' && reportResult(job.result) && (
              <a
                className="text-button"
                href={routeHash('reports', {id: reportResult(job.result)!.report})}
              >
                Report <ArrowRight size={12} aria-hidden />
              </a>
            )}
            {jobActive(job) && (
              <button
                className="text-button"
                aria-label={`Cancel ${job.label}`}
                onClick={() => cancel(job.id)}
              >
                <Square size={11} />
                Cancel
              </button>
            )}
          </li>
        ))}
      </ul>
      {jobs.length > SHOWN && (
        <p className="microcopy jobs-more">{jobs.length - SHOWN} older jobs are not shown.</p>
      )}
    </section>
  );
}

const ICONS: Partial<Record<Job['kind'], typeof Hammer>> = {
  build: Hammer,
  scorecard: ClipboardCheck,
  'open-loop': Crosshair,
  'open-loop-gains': Crosshair,
  'open-loop-scan': Crosshair,
  'open-loop-trace': Crosshair,
  nulls: Shuffle,
  import: PawPrint,
};

const isVerdict = (value: unknown): value is {ok: boolean} =>
  typeof value === 'object' && value !== null && 'ok' in value;
