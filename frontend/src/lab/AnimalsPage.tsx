import {useEffect, useState} from 'react';
import {ArrowRight, Download, RefreshCw} from 'lucide-react';
import type {JobAccepted, RecipeItem, RecipeList} from '../api.gen';
import type {Job} from '../types';
import {request} from '../api';
import {jobActive} from '../jobs';
import {routeHash} from '../route';
import {PageActions} from '../shell/PageHeader';
import {PlateFigure} from '../overview/PlateFigure';
import {animalKey, bytes, count, roman, splitSpecies} from './lab';
import {recipeState, type RecipeState} from './animals';
import {JobProgress, SectionHead} from './parts';
import '../overview/frontispiece.css';
import './lab.css';

const STATE_WORDS: Record<RecipeState, {mark: string; text: string}> = {
  imported: {mark: '●', text: 'Imported. Its circuit is on this computer.'},
  ready: {mark: '◐', text: 'Its files are here and checked. Not imported yet.'},
  missing: {mark: '○', text: 'Not on this computer yet.'},
  blocked: {mark: '×', text: 'Cannot be imported now.'},
  broken: {mark: '×', text: 'The recipe cannot be read.'},
};

type ImportResult = {
  name: string;
  neurons: number;
  connections: number;
  synapses: number;
  cell_types: number;
  sign_rule: string;
  body: string;
  sha256: string;
  replaced: string[];
};
const isImport = (value: unknown): value is ImportResult =>
  !!value && typeof value === 'object' && typeof (value as ImportResult).neurons === 'number';

// The import job of each recipe started here, kept for this browser tab.
const KEPT = 'digitalfly.lab.imports';
function useImports() {
  const [started, setStarted] = useState<Record<string, string>>(() => {
    try {
      return JSON.parse(sessionStorage.getItem(KEPT) ?? '{}') ?? {};
    } catch {
      return {};
    }
  });
  const remember = (recipe: string, job: string) =>
    setStarted((s) => {
      const next = {...s, [recipe]: job};
      try {
        sessionStorage.setItem(KEPT, JSON.stringify(next));
      } catch {
        // kept until the page is left
      }
      return next;
    });
  return {started, remember};
}

function RecipePlate({
  recipe,
  numeral,
  job,
  start,
  cancel,
  error,
}: {
  recipe: RecipeItem;
  numeral: string;
  job: Job | null;
  start: (recipe: string, fetch: boolean) => void;
  cancel: (id: string) => void;
  error: string;
}) {
  const state = recipeState(recipe);
  const words = STATE_WORDS[state];
  const [latin, detail] = splitSpecies(recipe.species ?? recipe.name);
  const animal = animalKey(recipe.species);
  const defaults = (recipe.defaults ?? {}) as {
    body?: string;
    input?: Record<string, string> | null;
    suggested_parameters?: Record<string, unknown>;
  };
  const sources = recipe.sources ?? [];
  const cited = recipe.citations ?? [];
  const download = sources.filter((s) => !s.verified).reduce((sum, s) => sum + (s.bytes ?? 0), 0);
  const active = job ? jobActive(job) : false;
  const result = job?.status === 'done' && isImport(job.result) ? job.result : null;
  const id = `recipe-${recipe.name}`;
  return (
    <article className="plate recipe-plate seen" aria-labelledby={id} data-state={state}>
      <PlateFigure animal={animal} latin={latin} />
      <div className="plate-text">
        <p className="plate-label">
          Plate {numeral} · <i>{latin}</i>
          {detail ? `, ${detail}` : ''}
        </p>
        <h3 id={id}>{recipe.title ?? recipe.name}</h3>
        <p className="recipe-state">
          <span aria-hidden>{words.mark}</span> {words.text}
        </p>
        <p className="recipe-actions">
          {state === 'imported' ? (
            <>
              <a
                className="primary-button"
                href={routeHash('openloop', {circuit: recipe.circuit ?? recipe.name})}
              >
                Run an experiment <ArrowRight size={14} aria-hidden />
              </a>
              <a
                className="plate-link"
                href={routeHash('explorer', {graph: recipe.circuit ?? recipe.name})}
              >
                Explore its wiring <ArrowRight size={13} aria-hidden />
              </a>
              <button
                type="button"
                className="text-button"
                disabled={active || !!recipe.import_blocked || !recipe.sources_ready}
                onClick={() => start(recipe.name, false)}
              >
                Import again
              </button>
            </>
          ) : state === 'ready' ? (
            <button
              type="button"
              className="primary-button"
              disabled={active}
              onClick={() => start(recipe.name, false)}
            >
              Import <ArrowRight size={14} aria-hidden />
            </button>
          ) : state === 'missing' ? (
            <button
              type="button"
              className="primary-button"
              disabled={active}
              onClick={() => start(recipe.name, true)}
            >
              <Download size={14} aria-hidden /> Download and import
              {download ? ` (${bytes(download)})` : ''}
            </button>
          ) : null}
        </p>
        {state === 'missing' && (
          <p className="lab-hint">
            Each file is checked against its recorded size and SHA-256 before anything is built. The
            download comes from the source named below.
          </p>
        )}
        {recipe.import_blocked && <p className="lab-note">{recipe.import_blocked}</p>}
        {recipe.error && <p className="lab-note error">{recipe.error}</p>}
        {error && (
          <p className="lab-note error" role="alert">
            {error}
          </p>
        )}
        {job && (active || job.status === 'failed' || job.status === 'cancelled') && (
          <JobProgress job={job} cancel={cancel} />
        )}
        {result && (
          <div className="import-report" role="status">
            <p className="lab-kicker">Import report</p>
            <dl className="plate-numbers">
              <div>
                <dt>Neurons</dt>
                <dd>{count(result.neurons)}</dd>
              </div>
              <div>
                <dt>Connections</dt>
                <dd>{count(result.connections)}</dd>
              </div>
              <div>
                <dt>Synapses</dt>
                <dd>{count(result.synapses)}</dd>
              </div>
              <div>
                <dt>Cell types</dt>
                <dd>{count(result.cell_types)}</dd>
              </div>
            </dl>
            <p className="lab-hint">
              Written as <code>{result.name}</code>, SHA-256{' '}
              <code>{result.sha256.slice(0, 12)}…</code>. Sign rule {result.sign_rule}. Body{' '}
              {result.body}.
              {result.replaced?.length
                ? ` It replaced the earlier import ${result.replaced.join(', ')}.`
                : ''}
            </p>
            {job && job.log_tail.length > 0 && (
              <details className="lab-numbers">
                <summary>The importer’s checks</summary>
                <pre className="import-log">{job.log_tail.slice(0, -1).join('\n')}</pre>
              </details>
            )}
          </div>
        )}
        <dl className="recipe-facts">
          {recipe.dataset && (
            <div>
              <dt>Source</dt>
              <dd>
                {recipe.dataset}
                {recipe.release ? `. ${recipe.release}` : ''}
              </dd>
            </div>
          )}
          {recipe.specimen && (
            <div>
              <dt>Specimen</dt>
              <dd>{recipe.specimen}</dd>
            </div>
          )}
          {recipe.coverage && (
            <div>
              <dt>Coverage</dt>
              <dd>{recipe.coverage}</dd>
            </div>
          )}
          <div>
            <dt>Licence</dt>
            <dd>
              {recipe.license ?? 'Not stated'}
              {recipe.attribution ? `. Credit ${recipe.attribution}.` : ''}
            </dd>
          </div>
          {cited.length > 0 && (
            <div>
              <dt>Cite</dt>
              <dd>
                <p className="citation">{cited[0]}</p>
                {cited.length > 1 && (
                  <details className="citations">
                    <summary>
                      {cited.length - 1} more {cited.length === 2 ? 'reference' : 'references'}
                    </summary>
                    {cited.slice(1).map((c) => (
                      <p key={c} className="citation">
                        {c}
                      </p>
                    ))}
                  </details>
                )}
              </dd>
            </div>
          )}
          <div>
            <dt>Model</dt>
            <dd>
              {defaults.body === 'none' || !defaults.body ? 'No body. ' : `Body ${defaults.body}. `}
              {defaults.input
                ? `Default input: ${Object.entries(defaults.input)
                    .map(([k, v]) => `${k.replace(/_/g, ' ')} ${v}`)
                    .join(', ')}. `
                : ''}
              {defaults.suggested_parameters && (
                <>
                  <span className="lab-tag" data-kind="engineered">
                    engineered
                  </span>
                  Suggests{' '}
                  {Object.entries(defaults.suggested_parameters)
                    .map(([k, v]) => `${k} = ${String(v)}`)
                    .join(', ')}
                  .
                </>
              )}
            </dd>
          </div>
          <div>
            <dt>Files</dt>
            <dd>
              <ul className="recipe-files">
                {sources.map((s) => (
                  <li key={s.file}>
                    <code>{s.file}</code>
                    <span>
                      {s.bytes ? `${bytes(s.bytes)} · ` : ''}
                      {s.verified
                        ? 'here, checked'
                        : s.present
                          ? 'here, does not match its record'
                          : 'not here'}
                    </span>
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        </dl>
      </div>
    </article>
  );
}

// The committed recipes for other animals' wiring, as plates: what each source is, its licence and
// citation, whether its files are on this computer, and one button to import it.
export function AnimalsPage({
  jobs,
  refreshJobs,
  cancelJob,
}: {
  jobs: Job[];
  refreshJobs: () => void;
  cancelJob: (id: string) => void;
}) {
  const [recipes, setRecipes] = useState<RecipeItem[] | null>(null);
  const [error, setError] = useState('');
  const [round, setRound] = useState(0);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const {started, remember} = useImports();
  const finished = jobs.filter((j) => j.kind === 'import' && !jobActive(j)).length;
  useEffect(() => {
    let cancelled = false;
    void request<RecipeList>('GET', '/api/connectome/recipes').then((r) => {
      if (cancelled) return;
      if (r.ok) {
        setRecipes(r.data.recipes);
        setError('');
      } else setError(r.error);
    });
    return () => {
      cancelled = true;
    };
  }, [round, finished]);
  const start = async (recipe: string, fetch: boolean) => {
    setErrors((e) => ({...e, [recipe]: ''}));
    const r = await request<JobAccepted>('POST', '/api/connectome/import', {recipe, fetch});
    if (!r.ok) return setErrors((e) => ({...e, [recipe]: r.error}));
    remember(recipe, r.data.job.id);
    refreshJobs();
  };
  const jobOf = (recipe: string) => {
    const id = started[recipe];
    return (
      (id ? jobs.find((j) => j.id === id) : undefined) ??
      jobs.find(
        (j) => j.kind === 'import' && jobActive(j) && j.label.startsWith(`Import ${recipe}`),
      ) ??
      null
    );
  };
  return (
    <div className="lab-page animals-page">
      <PageActions>
        <button type="button" className="secondary-button" onClick={() => setRound((n) => n + 1)}>
          <RefreshCw size={13} aria-hidden /> Check again
        </button>
      </PageActions>
      <SectionHead
        label="Recipes that come with the app"
        title="Other animals’ wiring, ready to import."
      >
        <p>
          A recipe names a published wiring table, where to download it and how to read it.
          Importing builds a circuit with no body that runs in open-loop experiments,
          shuffled-wiring comparisons and the explorer. Data keeps its own licence.
        </p>
      </SectionHead>
      {error && <p className="lab-note error">{error}</p>}
      {recipes === null && !error && <p className="lab-empty-line">Reading the recipes…</p>}
      {recipes && recipes.length === 0 && (
        <div className="lab-empty">
          <p className="lab-empty-title">No recipes yet.</p>
          <p>
            Recipes live in <code>data/connectomes/recipes/</code>. A wiring table of your own
            imports from the command line with <code>scripts/import_connectome.py table</code>.
          </p>
        </div>
      )}
      {recipes && recipes.length > 0 && (
        <div className="plates recipe-plates">
          {recipes.map((r, i) => (
            <RecipePlate
              key={r.name}
              recipe={r}
              numeral={roman(i + 1)}
              job={jobOf(r.name)}
              start={(name, fetch) => void start(name, fetch)}
              cancel={cancelJob}
              error={errors[r.name] ?? ''}
            />
          ))}
        </div>
      )}
      <p className="lab-note">
        Your own wiring table imports from the command line:{' '}
        <code>scripts/import_connectome.py table --name NAME --neurons FILE --edges FILE</code>. See{' '}
        <code>docs/CONNECTOMES.md</code>.
      </p>
    </div>
  );
}
