import {useEffect, useMemo, useState, type ReactNode} from 'react';
import {Copy, ExternalLink, LoaderCircle, MoveUpRight, Search} from 'lucide-react';
import type {InterventionChange, Side, State} from '../types';
import {describeError} from '../errors';
import {withCellType, manipulationLabel} from '../interventions';
import {DRAFT_KEYS, loadDraft, readBuildDraft, saveDraft} from '../localDrafts';
import {
  QUERIES,
  buildDraft,
  compact,
  defaultForm,
  graphStart,
  formProblem,
  amountText,
  isRelative,
  keptText,
  stepTitle,
  totalText,
  units,
  manipulationBlocker,
  openLoopCircuit,
  pathExperiment,
  pathGroups,
  percent,
  queryNames,
  queryUrl,
  rowGroups,
  rowManipulation,
  rowSide,
  signText,
  type ExploreForm,
  type InCircuit,
  type NeuroglancerGroup,
  type NeuronRow,
  type Query,
  type TypeRow,
  type Weights,
} from './explore';
import {MarkedName, PickButton} from '../parts/Mark';
import {routeHash} from '../route';
import './connectome.css';

type GraphInfo = {
  key: string;
  title: string;
  available: boolean;
  reason?: string;
  neurons?: number;
  // Imported circuits of other datasets (format 3).
  species?: string;
  dataset?: string;
  release?: string;
  license?: string;
  sign_rule?: string;
  // Circuit format 4: relative weights (such as fibre densities between brain regions), not synapse counts.
  weights?: Weights;
};
type Result = {kind: Query; data: any; seconds: number};
// What the actions over the results apply to: a path by its place in the list, or a cell.
type Chosen = {path: number} | {cellType: string; side: Side; inCircuit: InCircuit; seed: string};
type Link = {url: string; neurons: number; truncated: boolean; label: string};

// The form and the last result survive switching tabs (not reloads).
let remembered: {form: ExploreForm; kind: Query; result: Result | null} = {
  form: defaultForm,
  kind: 'partners',
  result: null,
};

async function getJson(url: string, init?: RequestInit) {
  const response = await fetch(url, {...init, signal: AbortSignal.timeout(60000)});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(describeError(data.detail, response.status));
  return data;
}

// Cell types and neurons matching what is typed, for an input's datalist.
function useSuggestions(graph: string, text: string): {value: string; label: string}[] {
  const [matches, setMatches] = useState<{value: string; label: string}[]>([]);
  useEffect(() => {
    const term = text.split(',').pop()?.trim() ?? '';
    if (term.length < 2) {
      setMatches([]);
      return;
    }
    let cancelled = false;
    const timer = setTimeout(() => {
      getJson(`/api/explore/lookup?${new URLSearchParams({graph, q: term, limit: '12'})}`)
        .then((data) => {
          if (cancelled) return;
          setMatches(
            data.matches.map((m: any) =>
              m.kind === 'neuron'
                ? {value: m.id, label: `${m.cell_type} · ${m.side}`}
                : {
                    value: m.cell_type,
                    label: `${m.neurons} neurons · ${m.left} L / ${m.right} R · ${String(m.super_class).replaceAll('_', ' ')}`,
                  },
            ),
          );
        })
        .catch(() => undefined);
    }, 200);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [graph, text]);
  return matches;
}

function NameInput({
  id,
  label,
  value,
  graph,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  graph: string;
  onChange: (value: string) => void;
}) {
  const suggestions = useSuggestions(graph, value);
  const prefix = value.includes(',') ? value.slice(0, value.lastIndexOf(',') + 1) + ' ' : '';
  return (
    <label className="field-label">
      {label}
      <input
        aria-label={label}
        list={`${id}-list`}
        value={value}
        placeholder="Cell type or FlyWire root ID; several with commas"
        spellCheck={false}
        onChange={(e) => onChange(e.target.value)}
      />
      <datalist id={`${id}-list`}>
        {suggestions.map((s) => (
          <option key={s.value} value={prefix + s.value} label={s.label} />
        ))}
      </datalist>
    </label>
  );
}

function Choice<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: [T, string][];
  onChange: (value: T) => void;
}) {
  return (
    <div className="explore-choice">
      <span>{label}</span>
      <div className="segmented" role="group" aria-label={label}>
        {options.map(([v, text]) => (
          <button
            type="button"
            key={v}
            className={value === v ? 'selected' : ''}
            aria-pressed={value === v}
            onClick={() => onChange(v)}
          >
            {text}
          </button>
        ))}
      </div>
    </div>
  );
}

// "Open loop would drive LC10a, silence AOTU025 and measure DNa02."
function experimentText(cellTypes: string[]): string {
  const {drive, silence, measure} = pathExperiment(cellTypes);
  return silence
    ? `Open loop would drive ${drive}, silence ${silence.split('|').join(', ')} and measure ${measure}.`
    : `Open loop would drive ${drive} and measure ${measure}.`;
}

// What to do with the chosen cell or path, once, with why the Workbench cannot act on it.
function ChosenActions({
  name,
  hint,
  blocker,
  act,
  children,
}: {
  name: string;
  hint?: string;
  blocker?: string | null;
  act?: (mode: 'silence' | 'activate') => void;
  children: ReactNode;
}) {
  return (
    <div className="explore-chosen" role="group" aria-label={`Actions for ${name}`}>
      <strong>{name}</strong>
      <div className="explore-chosen-actions">
        {children}
        {act && !blocker && (
          <>
            <button type="button" className="text-button" onClick={() => act('silence')}>
              Silence in the Workbench
            </button>
            <button type="button" className="text-button" onClick={() => act('activate')}>
              Activate in the Workbench
            </button>
          </>
        )}
      </div>
      {(hint || blocker) && <p>{hint ?? `No Workbench actions. ${blocker}`}</p>}
    </div>
  );
}

export function ExplorePanel({
  state,
  intervene,
  disabled,
  openBuild,
  openWorkbench,
  focus = null,
  focusGraph = null,
  focusDone,
}: {
  state: State | null;
  intervene: (change: InterventionChange) => Promise<unknown>;
  disabled: boolean;
  openBuild: () => void;
  openWorkbench: () => void;
  // A cell type to look up (from the command palette or the Overview): its partners are queried
  // once the graphs are listed, then focusDone clears it.
  focus?: string | null;
  // A graph to open on (from a plate or the Other animals page), with its own starting query.
  focusGraph?: string | null;
  focusDone?: () => void;
}) {
  const [graphs, setGraphs] = useState<GraphInfo[] | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const [form, setFormState] = useState<ExploreForm>(remembered.form);
  const [kind, setKindState] = useState<Query>(remembered.kind);
  const [result, setResultState] = useState<Result | null>(remembered.result);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [link, setLink] = useState<Link | null>(null);
  const [linking, setLinking] = useState<string | null>(null);
  const set = (change: Partial<ExploreForm>) =>
    setFormState((f) => (remembered.form = {...f, ...change}));
  const setKind = (k: Query) => {
    remembered.kind = k;
    setKindState(k);
  };
  const setResult = (r: Result | null) => {
    remembered.result = r;
    setResultState(r);
    setChosen(null);
  };
  const dynamics = state?.config.connectome_parameters.dynamics ?? 'rate';
  const graph = graphs?.find((g) => g.key === form.graph);
  const relativeGraph = isRelative(graph);
  const problem = formProblem(kind, form, relativeGraph);

  useEffect(() => {
    let cancelled = false;
    getJson('/api/explore/graphs')
      .then((data) => {
        if (cancelled) return;
        setGraphs(data.graphs);
        setRunning(data.running);
        const current = data.graphs.find((g: GraphInfo) => g.key === remembered.form.graph);
        if (!current?.available) {
          const fallback = data.graphs.find(
            (g: GraphInfo) => g.available && (g.key === 'brain' || g.key === data.running),
          );
          if (fallback) set({graph: fallback.key});
        }
      })
      .catch((e) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [state?.config.connectome_parameters.circuit, state?.config.neural_model]);

  // Another graph starts on its own cell types and threshold, not on the fly's DNa02.
  const chooseGraph = async (key: string, list: GraphInfo[] | null = graphs) => {
    const g = list?.find((x) => x.key === key);
    if (!g) return set({graph: key});
    let types: string[] = [];
    if (g.dataset && !/^(larva|celegans)-/.test(g.key)) {
      try {
        const page = await getJson(
          `/api/connectome/cell-types?${new URLSearchParams({circuit: g.key, limit: '2'})}`,
        );
        types = page.cell_types.map((t: {cell_type: string}) => t.cell_type);
      } catch {
        // the fields stay empty and say so
      }
    }
    const fly = (k: string) => k === 'brain' || !list?.find((x) => x.key === k)?.dataset;
    // Between FlyWire graphs the query carries over; to or from another animal it starts afresh.
    if (fly(key) && fly(remembered.form.graph)) set({graph: key});
    else {
      set({graph: key, ...graphStart(g, types)});
      setResult(null);
    }
  };

  const run = async (k: Query = kind, f: ExploreForm = form) => {
    if (formProblem(k, f, isRelative(graphs?.find((g) => g.key === f.graph))) || loading) return;
    setLoading(true);
    setError(null);
    setNotice(null);
    setLink(null);
    const started = performance.now();
    try {
      const data = await getJson(queryUrl(k, f));
      setResult({kind: k, data, seconds: (performance.now() - started) / 1000});
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The query failed.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!focusGraph || !graphs) return;
    focusDone?.();
    const g = graphs.find((x) => x.key === focusGraph && x.available);
    if (!g) return;
    // A part from the Parts page: its partners in its own brain, at once.
    if (focus) {
      const next = {...remembered.form, graph: g.key, ...graphStart(g, [focus]), query: focus};
      setFormState((remembered.form = next));
      setKind('partners');
      setResult(null);
      void run('partners', next);
    } else void chooseGraph(focusGraph);
  }, [focusGraph, !!graphs]);

  useEffect(() => {
    if (!focus || !graphs || focusGraph) return;
    focusDone?.();
    const next = {...remembered.form, query: focus};
    setFormState((remembered.form = next));
    setKind('partners');
    void run('partners', next);
  }, [focus, !!graphs]);

  const act = async (cellType: string, side: Side, mode: 'silence' | 'activate') => {
    const entry = rowManipulation(cellType, side, mode, dynamics);
    const done = await intervene((current) => withCellType(current, entry));
    if (done)
      setNotice(
        `${manipulationLabel(entry, dynamics)} in the running circuit (${state?.config.connectome_parameters.circuit}).`,
      );
  };
  const build = (seeds: string[]) => {
    const previous = loadDraft(DRAFT_KEYS.build, readBuildDraft)?.request;
    saveDraft(DRAFT_KEYS.build, buildDraft(seeds, previous));
    openBuild();
  };
  const neuroglancer = async (
    label: string,
    body: {groups?: NeuroglancerGroup[]; circuit?: string},
  ) => {
    setLinking(label);
    setError(null);
    try {
      const data = await getJson('/api/explore/neuroglancer', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({graph: form.graph, title: `Connectarium · ${label}`, ...body}),
      });
      setLink({url: data.url, neurons: data.neurons, truncated: data.truncated, label});
      window.open(data.url, '_blank', 'noopener,noreferrer');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not make the Neuroglancer link.');
    } finally {
      setLinking(null);
    }
  };

  // One set of actions, for the cell or the path chosen in the results.
  const [chosen, setChosen] = useState<Chosen | null>(null);
  const openCircuit = openLoopCircuit(
    form.graph,
    (graphs ?? []).filter((g) => g.available).map((g) => g.key),
  );
  const data = result?.data;
  const rows: (TypeRow | NeuronRow)[] = result && result.kind !== 'paths' ? data.rows : [];
  const byNeuron = result?.kind !== 'paths' && data?.group === 'neuron';
  // Relative weights (circuit format 4): weights and nodes, never synapses, in every result.
  const words = units(isRelative(data));
  const graphTitle = useMemo(
    () => graphs?.find((g) => g.key === data?.graph)?.title ?? data?.graph,
    [graphs, data],
  );

  // Until something is chosen, the first path or row is.
  const paths: any[] = result?.kind === 'paths' ? data.paths : [];
  const first: any = rows[0];
  const choice: Chosen | null =
    chosen ??
    (paths.length
      ? {path: 0}
      : first
        ? {
            cellType: first.cell_type,
            side: rowSide(first),
            inCircuit: first.in_running_circuit,
            seed: byNeuron ? first.id : first.cell_type,
          }
        : null);
  const cell = choice && !('path' in choice) ? choice : null;
  const path = choice && 'path' in choice ? paths[choice.path] : null;
  const isChosen = (seed: string) => cell?.seed === seed;

  const actions = (
    <>
      {cell && (
        <ChosenActions
          name={cell.side === 'both' ? cell.cellType : `${cell.cellType} (${cell.side})`}
          blocker={
            disabled
              ? 'Not connected to the simulation.'
              : manipulationBlocker(state, cell.cellType, cell.side, cell.inCircuit)
          }
          act={(mode) => void act(cell.cellType, cell.side, mode)}
        >
          <a
            className="secondary-button"
            href={routeHash('openloop', {circuit: openCircuit, silence: cell.cellType})}
            title={`On ${openCircuit}`}
          >
            {cell.side === 'both' ? 'Silence it in Open loop' : 'Silence both sides in Open loop'}
          </a>
          <button type="button" className="secondary-button" onClick={() => build([cell.seed])}>
            Build a circuit around it
          </button>
        </ChosenActions>
      )}
      {path && choice && 'path' in choice && (
        <ChosenActions name={`Path ${choice.path + 1}`} hint={experimentText(path.cell_types)}>
          <a
            className="secondary-button"
            href={routeHash('openloop', {
              circuit: openCircuit,
              ...pathExperiment(path.cell_types),
            })}
            title={`On ${openCircuit}`}
          >
            Test it in Open loop
          </a>
          <button
            type="button"
            className="secondary-button"
            onClick={() =>
              build(path.neurons ? path.neurons.map((n: any) => n.id) : path.cell_types)
            }
          >
            Build a circuit around it
          </button>
          {!graph?.dataset && (
            <button
              type="button"
              className="text-button"
              disabled={!!linking}
              onClick={() =>
                void neuroglancer(`path ${choice.path + 1}`, {groups: pathGroups(path)})
              }
            >
              <ExternalLink size={12} /> Neuroglancer
            </button>
          )}
        </ChosenActions>
      )}
    </>
  );

  return (
    <div className="explore-layout">
      <section className="panel explore-panel">
        <div className="panel-heading">
          <div>
            <h2>Query</h2>
          </div>
          <span className="mini-badge">
            {graph?.dataset ? 'IMPORTED · LOCAL' : 'FLYWIRE V783 · LOCAL'}
          </span>
        </div>
        <form
          className="explore-form"
          onSubmit={(e) => {
            e.preventDefault();
            void run();
          }}
        >
          <div className="explore-row explore-graph">
            <label className="field-label">
              Graph
              <select
                aria-label="Graph"
                value={form.graph}
                onChange={(e) => void chooseGraph(e.target.value)}
              >
                {(graphs ?? [{key: form.graph, title: form.graph, available: true}]).map((g) => (
                  <option key={g.key} value={g.key} disabled={!g.available}>
                    {g.key === 'brain' ? g.title : g.key}
                    {g.key === running ? ' (running)' : ''}
                    {g.neurons
                      ? ` · ${g.neurons.toLocaleString()} ${units(isRelative(g)).nodes}`
                      : ''}
                    {!g.available ? ' · not prepared' : ''}
                  </option>
                ))}
              </select>
            </label>
            <label className="field-label">
              {relativeGraph ? 'Threshold (none: relative weights)' : 'Synapse threshold'}
              <input
                aria-label="Synapse threshold"
                type="number"
                min={1}
                max={relativeGraph ? 1 : 1000}
                disabled={relativeGraph && form.threshold === 1}
                title={
                  relativeGraph
                    ? 'This graph has relative weights, not synapse counts. Every connection is kept.'
                    : undefined
                }
                value={form.threshold}
                onChange={(e) => set({threshold: Number(e.target.value)})}
              />
            </label>
            <label className="field-label">
              Rows
              <input
                aria-label="Rows"
                type="number"
                min={1}
                max={500}
                value={form.limit}
                onChange={(e) => set({limit: Number(e.target.value)})}
              />
            </label>
          </div>
          {graphs && graph && !graph.available && graph.reason && (
            <p className="microcopy" role="status">
              {graph.reason}
            </p>
          )}
          <div className="segmented explore-kinds" role="tablist" aria-label="Query">
            {QUERIES.map((q) => (
              <button
                type="button"
                role="tab"
                key={q}
                aria-selected={kind === q}
                className={kind === q ? 'selected' : ''}
                onClick={() => setKind(q)}
              >
                {queryNames[q]}
              </button>
            ))}
          </div>
          {kind === 'paths' ? (
            <>
              <div className="explore-row">
                <NameInput
                  id="explore-source"
                  label="From"
                  value={form.source}
                  graph={form.graph}
                  onChange={(source) => set({source})}
                />
                <NameInput
                  id="explore-target"
                  label="To"
                  value={form.target}
                  graph={form.graph}
                  onChange={(target) => set({target})}
                />
              </div>
              <div className="explore-row">
                <Choice
                  label="Rank by"
                  value={form.mode}
                  options={[
                    ['strongest', 'Strongest'],
                    ['shortest', 'Fewest steps'],
                  ]}
                  onChange={(mode) => set({mode})}
                />
                <Choice
                  label="Between"
                  value={form.level}
                  options={[
                    ['cell_type', 'Cell types'],
                    ['neuron', 'Neurons'],
                  ]}
                  onChange={(level) => set({level})}
                />
                <label className="field-label">
                  At most steps
                  <input
                    aria-label="At most steps"
                    type="number"
                    min={1}
                    max={20}
                    value={form.maxHops}
                    onChange={(e) => set({maxHops: Number(e.target.value)})}
                  />
                </label>
              </div>
            </>
          ) : (
            <>
              <NameInput
                id="explore-query"
                label="Cell types or neurons"
                value={form.query}
                graph={form.graph}
                onChange={(query) => set({query})}
              />
              <div className="explore-row">
                {kind === 'partners' ? (
                  <Choice
                    label="Partners"
                    value={form.direction}
                    options={[
                      ['upstream', 'Upstream (inputs)'],
                      ['downstream', 'Downstream (outputs)'],
                    ]}
                    onChange={(direction) => set({direction})}
                  />
                ) : (
                  <Choice
                    label="Influence"
                    value={form.influenceDirection}
                    options={[
                      ['onto', 'Onto the query'],
                      ['from', 'From the query'],
                    ]}
                    onChange={(influenceDirection) => set({influenceDirection})}
                  />
                )}
                <Choice
                  label="Rows by"
                  value={form.group}
                  options={[
                    ['cell_type', 'Cell type'],
                    ['neuron', 'Neuron'],
                  ]}
                  onChange={(group) => set({group})}
                />
                <Choice
                  label="Query side"
                  value={form.side}
                  options={[
                    ['both', 'Both'],
                    ['left', 'Left'],
                    ['right', 'Right'],
                  ]}
                  onChange={(side) => set({side})}
                />
              </div>
              {kind === 'influence' && (
                <label className="check-label">
                  <input
                    type="checkbox"
                    checked={form.signed}
                    onChange={(e) => set({signed: e.target.checked})}
                  />
                  <span>
                    Signed by predicted transmitter
                    <small>
                      Acetylcholine excites; GABA and glutamate inhibit; other transmitters are left
                      out. Unticked, every connection counts as excitatory.
                    </small>
                  </span>
                </label>
              )}
            </>
          )}
          {problem && (
            <p className="microcopy" role="status">
              {problem}
            </p>
          )}
          <div className="explore-buttons">
            <button className="primary-button" disabled={!!problem || loading || !graph?.available}>
              {loading ? <LoaderCircle size={15} className="spin" /> : <Search size={15} />}
              {loading ? 'Searching…' : `Find ${queryNames[kind].toLowerCase()}`}
            </button>
            {running && (
              <button
                type="button"
                className="text-button"
                disabled={!!linking}
                onClick={() => void neuroglancer(`circuit ${running}`, {circuit: running})}
              >
                <ExternalLink size={12} /> Running circuit in Neuroglancer
              </button>
            )}
          </div>
        </form>
        <p className="panel-copy">
          {kind === 'partners'
            ? 'Who connects to the query, and how much of its input or output each partner carries.'
            : kind === 'paths'
              ? 'Strongest: the path whose steps carry the largest product of input fractions. Fewest steps: the shortest path, ties broken by strength. Further rows are the best path through each other connection.'
              : relativeGraph
                ? 'A linear steady state after the BANC influence calculator: the relative weights, rescaled so the largest real eigenvalue is 0.99, with constant input to the stimulated regions. An approximation of reach through the graph, not a simulation.'
                : 'A linear steady state after the BANC influence calculator: signed synapse counts, rescaled so the largest real eigenvalue is 0.99, with constant input to the stimulated neurons. An approximation of polysynaptic reach, not a simulation.'}{' '}
          {graph?.dataset ? (
            <>
              Signs follow the circuit file&apos;s own rule
              {graph.sign_rule === 'none' ? ' (the source gives none)' : ''}; each result states it.{' '}
              {graph.dataset} ({graph.species}), {graph.license}: cite its source. No Neuroglancer
              links.
            </>
          ) : (
            <>
              Signs are assumed from predicted transmitters. FlyWire v783 data, CC BY-NC 4.0: credit
              the FlyWire Consortium.
            </>
          )}
        </p>
      </section>

      <section className="panel explore-results" aria-live="polite">
        <div className="panel-heading">
          <div>
            <h2>{result ? queryNames[result.kind] : 'Results'}</h2>
          </div>
          <span className="subtle-label">
            {result
              ? `${graphTitle} · ${keptText(data)} · ${result.seconds.toFixed(2)} s`
              : 'Run a query'}
          </span>
        </div>
        {error && (
          <p className="form-error explore-message" role="alert">
            {error}
          </p>
        )}
        {notice && (
          <p className="explore-message explore-notice" role="status">
            {notice}{' '}
            <button type="button" className="text-button" onClick={openWorkbench}>
              Open the Workbench <MoveUpRight size={12} />
            </button>
          </p>
        )}
        {link && (
          <p className="explore-message" role="status">
            Neuroglancer link for {link.label}: {link.neurons.toLocaleString()} neurons
            {link.truncated ? ' (the first ones only)' : ''}.{' '}
            <a href={link.url} target="_blank" rel="noopener noreferrer" className="text-button">
              Open <ExternalLink size={12} />
            </a>{' '}
            <button
              type="button"
              className="text-button"
              onClick={() => void navigator.clipboard?.writeText(link.url)}
            >
              Copy <Copy size={12} />
            </button>
          </p>
        )}
        {!result && !error && (
          <p className="panel-copy">
            Pick a graph and a query. The whole brain loads once, in a few seconds. Later queries
            take under two seconds. Choose a cell or a path in the results to silence it, run it or
            build a circuit around it.
          </p>
        )}
        {result && result.kind !== 'paths' && (
          <>
            <p className="panel-copy explore-summary">
              {result.kind === 'partners'
                ? `${data.direction === 'upstream' ? 'Inputs to' : 'Outputs of'} ${data.query.join(', ')} (${data.query_neurons.count} ${words.nodes}${data.side !== 'both' ? `, ${data.side} side` : ''}): ${totalText(data)} from ${data.groups.toLocaleString()} ${data.group === 'neuron' ? words.nodes : 'cell types'}.`
                : `${data.direction === 'from' ? 'What stimulating' : 'What reaches'} ${data.query.join(', ')} (${data.query_neurons} ${words.nodes}): ${data.neurons_reached.toLocaleString()} ${words.nodes} with nonzero influence. λ = ${compact(data.model.lambda)}, ${data.model.solver}, residual ${data.model.relative_residual.toExponential(1)}.`}{' '}
              <button
                type="button"
                className="text-button"
                disabled={!!linking || !rows.length}
                onClick={() =>
                  void neuroglancer(`${data.query.join(', ')} and ${result.kind}`, {
                    groups: [
                      {
                        label: data.query.join(', '),
                        cell_type: data.query.join(', '),
                        side: data.side,
                      },
                      ...rowGroups(rows),
                    ],
                  })
                }
              >
                <ExternalLink size={12} /> Query and rows in Neuroglancer
              </button>
            </p>
            {actions}
            <div className="explore-table-wrap">
              <table className="circuit-table explore-table">
                <thead>
                  <tr>
                    <th>{byNeuron ? (words.node === 'node' ? 'Node' : 'Neuron') : 'Cell type'}</th>
                    {result.kind === 'partners' ? (
                      <>
                        <th>{words.amount}</th>
                        <th>Share</th>
                      </>
                    ) : (
                      <>
                        <th>Influence</th>
                        <th>{byNeuron ? 'log₁₀' : 'Left / right'}</th>
                      </>
                    )}
                    <th>Sign</th>
                    <th>In running circuit</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row: any) => {
                    const side = rowSide(row);
                    const seed = byNeuron ? row.id : row.cell_type;
                    const inCircuit: InCircuit = row.in_running_circuit;
                    return (
                      <tr key={seed} data-chosen={isChosen(seed) || undefined}>
                        <td className="explore-part">
                          <PickButton
                            circuit={form.graph}
                            part={row.cell_type}
                            label={byNeuron ? `${row.cell_type}, the type of ${row.id}` : undefined}
                          />
                          <button
                            type="button"
                            className="explore-name"
                            aria-pressed={isChosen(seed)}
                            onClick={() =>
                              setChosen({cellType: row.cell_type, side, inCircuit, seed})
                            }
                          >
                            {row.cell_type}
                          </button>
                          <small>
                            {byNeuron
                              ? `${row.id} · ${row.side} · ${row.transmitter}`
                              : result.kind === 'partners'
                                ? `${row.partners} of ${row.type_neurons} ${words.nodes} (${row.left} L / ${row.right} R) · ${row.transmitter}`
                                : `${row.reached} of ${row.neurons} ${words.nodes} reached · ${String(row.super_class).replaceAll('_', ' ')}`}
                          </small>
                        </td>
                        {result.kind === 'partners' ? (
                          <>
                            <td>{amountText(row)}</td>
                            <td>{percent(row.fraction)}</td>
                          </>
                        ) : (
                          <>
                            <td>{compact(row.influence)}</td>
                            <td>
                              {byNeuron
                                ? row.log10.toFixed(2)
                                : `${compact(row.left)} / ${compact(row.right)}`}
                            </td>
                          </>
                        )}
                        <td>{signText(row.sign)}</td>
                        <td>
                          {inCircuit
                            ? `${inCircuit.neurons} (${inCircuit.left} L / ${inCircuit.right} R)`
                            : '—'}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
        {result && result.kind === 'paths' && (
          <>
            <p className="panel-copy explore-summary">
              {data.paths.length
                ? `${data.mode === 'strongest' ? 'Strongest' : 'Shortest'} paths from ${data.source.join(', ')} to ${data.target.join(', ')}, between ${data.level === 'neuron' ? words.nodes : 'cell types'}. Each arrow has the sign and the ${words.amount.toLowerCase()} of its step.`
                : `No path from ${data.source.join(', ')} to ${data.target.join(', ')} within ${data.max_hops} steps.`}
            </p>
            {actions}
            <ol className="explore-paths">
              {data.paths.map((p: any, k: number) => (
                <li
                  key={k}
                  data-chosen={(choice && 'path' in choice && choice.path === k) || undefined}
                >
                  <button
                    type="button"
                    className="explore-rank"
                    aria-pressed={!!choice && 'path' in choice && choice.path === k}
                    aria-label={`Choose path ${k + 1}, ${p.cell_types.join(' to ')}`}
                    onClick={() => setChosen({path: k})}
                  >
                    {k + 1}
                  </button>
                  <div className="explore-path-steps">
                    {p.cell_types.map((t: string, i: number) => {
                      const neuron = p.neurons?.[i];
                      const seed = neuron ? neuron.id : t;
                      return (
                        <span key={i} className="explore-step">
                          {i > 0 && (
                            <span className="explore-arrow" title={stepTitle(p.edges[i - 1])}>
                              {signText(p.edges[i - 1].sign)}
                              {amountText(p.edges[i - 1])}
                            </span>
                          )}
                          <button
                            type="button"
                            className="explore-name"
                            aria-pressed={isChosen(seed)}
                            onClick={() =>
                              setChosen({
                                cellType: t,
                                side: neuron ? rowSide(neuron) : 'both',
                                inCircuit: p.in_running_circuit[i],
                                seed,
                              })
                            }
                          >
                            <MarkedName circuit={form.graph} part={t} />
                            {neuron && <small>{neuron.side}</small>}
                          </button>
                        </span>
                      );
                    })}
                  </div>
                  <span className="explore-path-meta">
                    strength {compact(p.strength)}, net sign {signText(p.net_sign)}
                  </span>
                </li>
              ))}
            </ol>
          </>
        )}
        {result && <p className="microcopy explore-rule">{data.rule}</p>}
      </section>
    </div>
  );
}
