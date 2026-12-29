import {useEffect, useState, type ReactNode} from 'react';
import {ArrowRight, Pause, Play, Puzzle} from 'lucide-react';
import type {ReportPage} from '../api.gen';
import type {Job, SavedRun, State} from '../types';
import {request} from '../api';
import {fmt} from '../format';
import {jobActive, jobStatus} from '../jobs';
import {modelPhrases} from '../models';
import {commandTitle} from '../lab/lab';
import {contributionSummary, type PluginListing} from '../plugins';
import {routeHash, type RouteId} from '../route';
import {cardLabel, STATUS_MARK, STATUS_TEXT, type ScorecardListing} from '../scorecard';
import {ROUTE_ICONS} from '../shell/icons';
import {MODEL_CAVEAT, otherScores, recentJobs, runTitle, scoreChips, timeAgo} from './summary';
import {Frontispiece} from './Frontispiece';

// A saved notebook, as GET /api/notebooks lists it, the newest first.
type Saved = {id: string; revision: number; question: string; saved: string};

const SENSORS: Record<string, string> = {
  vision: 'compound-eye input',
  flyvis: 'FlyVis eyes',
  geometric: 'geometric input',
};

// Loads a read-only listing once; null until it arrives, with an error sentence if it failed.
function useListing<T>(path: string): {data: T | null; error: string} {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let cancelled = false;
    void request<T>('GET', path).then((r) => {
      if (cancelled) return;
      if (r.ok) setData(r.data);
      else setError(r.status === 404 ? 'Not available on this server.' : r.error);
    });
    return () => {
      cancelled = true;
    };
  }, [path]);
  return {data, error};
}

function Card({
  title,
  route,
  link,
  className = '',
  children,
}: {
  title: string;
  route: RouteId;
  link: string;
  className?: string;
  children: ReactNode;
}) {
  const Icon = ROUTE_ICONS[route];
  const id = `overview-${route}`;
  return (
    <section className={`panel overview-card ${className}`} aria-labelledby={id}>
      <div className="overview-card-head">
        <h2 id={id}>
          <Icon size={15} aria-hidden />
          {title}
        </h2>
        <a href={routeHash(route)} className="card-link">
          {link}
          <ArrowRight size={13} aria-hidden />
        </a>
      </div>
      <div className="overview-card-body">{children}</div>
    </section>
  );
}

// The landing page: the live simulation in a line, then the latest results, notebooks, runs,
// scorecards, jobs and plugins. It only reads; every change happens on the pages it links.
export function Overview({
  state,
  connected,
  jobs,
  jobsLoaded,
  refreshJobs,
  toggleRun,
  canToggleRun,
}: {
  state: State | null;
  connected: boolean;
  jobs: Job[];
  jobsLoaded: boolean;
  refreshJobs: () => void;
  toggleRun: () => void;
  canToggleRun: boolean;
}) {
  const runs = useListing<{runs: SavedRun[]}>('/api/runs?limit=6&include_empty=false');
  const scorecards = useListing<ScorecardListing>('/api/scorecards');
  const plugins = useListing<PluginListing>('/api/plugins');
  const reports = useListing<ReportPage>('/api/reports?limit=5');
  const notebooks = useListing<{notebooks: Saved[]}>('/api/notebooks');
  const config = state?.config;
  const status = !connected ? 'connecting' : (state?.status ?? 'initializing');
  const running = status === 'running';
  const shownJobs = recentJobs(jobs, 5);
  const circuit =
    config?.neural_model === 'connectome'
      ? `${config.connectome_parameters.circuit} · ${config.connectome_parameters.dynamics}`
      : null;
  return (
    <div className="overview">
      <Frontispiece jobs={jobs} jobsLoaded={jobsLoaded} refreshJobs={refreshJobs} />
      <p className="front-label">On the bench</p>
      <p className="caveat-line">
        <span className="caveat-mark" aria-hidden>
          ⁂
        </span>
        {MODEL_CAVEAT}
      </p>
      <section className="sim-line" aria-labelledby="overview-workbench">
        <h2 id="overview-workbench">Simulation</h2>
        <span className={`status-pill ${status}`}>
          <i aria-hidden />
          {status.toUpperCase()}
        </span>
        <p>
          {config?.engine === 'flygym' ? 'FlyGym body' : 'Toy body'},{' '}
          {circuit ?? modelPhrases[config?.neural_model ?? 'engineered']},{' '}
          {SENSORS[config?.sensor_model ?? 'geometric']}
          {state?.sample?.t ? `, ${fmt(state.sample.t, 2)} s simulated` : ''}
        </p>
        <button
          type="button"
          className="secondary-button"
          disabled={!canToggleRun}
          onClick={toggleRun}
        >
          {running ? <Pause size={13} /> : <Play size={13} />}
          {running ? 'Pause' : 'Run'}
        </button>
        <a href={routeHash('workbench')} className="card-link">
          Open the Workbench
          <ArrowRight size={13} aria-hidden />
        </a>
      </section>
      <div className="overview-grid">
        <div className="overview-col">
          <Card title="Reports" route="reports" link="All reports" className="o-reports">
            {reports.data ? (
              reports.data.reports.length ? (
                <ul className="result-list">
                  {reports.data.reports.map((r) => (
                    <li key={r.id}>
                      <a href={routeHash('reports', {id: r.id})}>
                        <span className="result-line">{r.result ?? r.id}</span>
                        <small>
                          {commandTitle(r.command)}
                          {(r.circuit ?? r.model) && ` · ${r.circuit ?? r.model}`} ·{' '}
                          {timeAgo(r.created)}
                        </small>
                      </a>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="empty-line">
                  No reports yet. Silence a cell type in{' '}
                  <a href={routeHash('openloop')}>Open loop</a>, and its result is kept here.
                </p>
              )
            ) : (
              <p className="empty-line">{reports.error || 'Loading…'}</p>
            )}
          </Card>
          <Card title="Recent runs" route="library" link="Run library" className="o-runs">
            {runs.data ? (
              runs.data.runs.length ? (
                <table className="data-table compact-table">
                  <thead>
                    <tr>
                      <th scope="col">Run</th>
                      <th scope="col">Saved</th>
                      <th scope="col">Duration</th>
                      <th scope="col">Path</th>
                    </tr>
                  </thead>
                  <tbody>
                    {runs.data.runs.map((run) => (
                      <tr key={run.key}>
                        <td>
                          <span className="run-name">{runTitle(run)}</span>
                          <small className="mono">{run.run_id.slice(-8)}</small>
                        </td>
                        <td>{timeAgo(run.created_utc)}</td>
                        <td>{fmt(run.metrics.duration_s, 1)} s</td>
                        <td>{fmt(run.metrics.path_length_mm, 1)} mm</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="empty-line">
                  No saved runs yet. Export a run on the Workbench, or run a comparison.
                </p>
              )
            ) : (
              <p className="empty-line">{runs.error || 'Loading…'}</p>
            )}
          </Card>
          <Card title="Scorecards" route="scorecard" link="Open the scorecard" className="o-scores">
            {scorecards.data ? (
              scorecards.data.scorecards.length ? (
                <ul className="score-list">
                  {scorecards.data.scorecards.map((card) => (
                    <li key={card.key}>
                      <span className="score-model">
                        {cardLabel(card)}
                        <small>{timeAgo(card.created)}</small>
                      </span>
                      <span className="score-chips">
                        {scoreChips(card).map(({status, count}) => (
                          <span key={status} className={`score-chip ${count ? status : 'zero'}`}>
                            {STATUS_MARK[status]} {count} {STATUS_TEXT[status].toLowerCase()}
                          </span>
                        ))}
                        {otherScores(card) > 0 && (
                          <span
                            className="score-chip zero"
                            title="Inconclusive, not testable on this model, blocked or did not run"
                          >
                            {otherScores(card)} not scored
                          </span>
                        )}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="empty-line">
                  No model has been scored yet. {scorecards.data.tests.length} published tests are
                  ready; use Run the scorecard.
                </p>
              )
            ) : (
              <p className="empty-line">{scorecards.error || 'Loading…'}</p>
            )}
          </Card>
        </div>
        <div className="overview-col">
          <Card title="Notebooks" route="notebook" link="Open the notebook" className="o-notebooks">
            {notebooks.data ? (
              notebooks.data.notebooks.length ? (
                <ul className="mini-list">
                  {notebooks.data.notebooks.slice(0, 4).map((n) => (
                    <li key={n.id}>
                      <a className="mini-label" href={routeHash('notebook', {open: n.id})}>
                        {n.question}
                        <small>
                          Revision {n.revision} · {timeAgo(n.saved)}
                        </small>
                      </a>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="empty-line">
                  No notebooks yet. A notebook keeps a question with the reports that answer it.
                </p>
              )
            ) : (
              <p className="empty-line">{notebooks.error || 'Loading…'}</p>
            )}
          </Card>
          <Card title="Jobs" route="jobs" link="All jobs" className="o-jobs">
            {shownJobs.length ? (
              <ul className="mini-list">
                {shownJobs.map((job) => (
                  <li key={job.id} className={`job-mini ${job.status}`}>
                    <span className={`status-dot ${jobActive(job) ? 'active' : job.status}`} />
                    <span className="mini-label">
                      {job.label}
                      <small>{jobStatus(job)}</small>
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="empty-line">
                No background jobs. Circuit builds, replay checks and scorecards appear here.
              </p>
            )}
          </Card>
          <Card title="Plugins" route="plugins" link="Plugins" className="o-plugins">
            {plugins.data ? (
              plugins.data.plugins.length ? (
                <ul className="mini-list">
                  {plugins.data.plugins.map((plugin) => (
                    <li key={`${plugin.name}-${plugin.entry_point}`}>
                      <Puzzle size={13} aria-hidden />
                      <span className="mini-label">
                        {plugin.title}
                        <small>
                          {plugin.status === 'ok'
                            ? contributionSummary(plugin)
                            : `not loaded: ${plugin.status}`}
                        </small>
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="empty-line">
                  {plugins.data.enabled
                    ? 'No plugins installed. See docs/PLUGINS.md to add sensors, metrics or tests.'
                    : 'Plugins are turned off (DIGITALFLY_PLUGINS=0).'}
                </p>
              )
            ) : (
              <p className="empty-line">{plugins.error || 'Loading…'}</p>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
