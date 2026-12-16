import {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import type {PartDetail, PartsBrain, PartsMap, PartsMatrix as MatrixData} from '../api.gen';
import {animalKey, labelParts} from '../lab/lab';
import {circuitTitle, useCircuits, type Circuit} from '../lab/parts';
import {PlateFigure} from '../overview/PlateFigure';
import {plates} from '../overview/plates';
import {BrainMap} from './BrainMap';
import {levelNoun, mapValues, offeredLevels, type MapValues} from './brainmap';
import {HighlightPanel} from './HighlightPanel';
import {PartCloseUp} from './PartCloseUp';
import {PartsMatrix} from './PartsMatrix';
import {PartsTree} from './PartsTree';
import {
  groupLabel,
  mapQuery,
  matrixQuery,
  readView,
  viewParams,
  type MapLevel,
  type PartsView,
} from './parts';
import {useHighlight} from './useHighlight';
import {useJson} from './useJson';
import {routeHash} from '../route';
import '../lab/lab.css';
import './parts.css';

// A brain opened by its parts: its own hierarchy on the left, one part close up and the
// connections between parts on the right, with what the brain is and what is assumed said first.
// The address holds the brain, the part and the matrix's groups, so every view can be linked to.

const LIMITS = [24, 40, 80, 150];
const SMALL_BRAIN = 48;

const reducedMotion = () =>
  typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

// A number that counts up once when its brain is first shown.
function CountUp({value}: {value: number}) {
  const [shown, setShown] = useState(value);
  const last = useRef<number | null>(null);
  useEffect(() => {
    if (last.current === value) return;
    last.current = value;
    if (reducedMotion()) return setShown(value);
    const start = performance.now();
    let frame = 0;
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / 800);
      setShown(Math.round(value * (1 - Math.pow(1 - t, 3))));
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [value]);
  return <>{shown.toLocaleString('en-GB')}</>;
}

function defaultCircuit(circuits: Circuit[] | null, running: string | null): string | null {
  if (!circuits?.length) return null;
  return (
    circuits.find((c) => c.name === running)?.name ??
    circuits.find((c) => c.name === 'fafb783-dna02')?.name ??
    circuits[0].name
  );
}

function BrainPlate({
  brain,
  circuits,
  circuit,
  choose,
}: {
  brain: PartsBrain | null;
  circuits: Circuit[];
  circuit: string;
  choose: (name: string) => void;
}) {
  const shelf = useMemo(() => plates(circuits).filter((p) => p.present), [circuits]);
  const current = circuits.find((c) => c.name === circuit);
  const animal = animalKey(current?.species);
  const plate = shelf.find((p) => p.key === animal);
  const same = circuits
    .filter((c) => animalKey(c.species) === animal)
    .sort((a, b) => (b.neurons ?? 0) - (a.neurons ?? 0));
  const words = brain?.words;
  return (
    <section className="pp-plate" aria-label="The brain">
      <div className="pp-plate-figure">
        <PlateFigure animal={animal} latin={plate?.latin ?? animal} />
      </div>
      <div className="pp-plate-text">
        {shelf.length > 1 && (
          <div className="segmented pp-animals" role="group" aria-label="Animal">
            {shelf.map((p) => (
              <button
                key={p.key}
                type="button"
                aria-pressed={p.key === animal}
                onClick={() => p.circuit && choose(p.circuit)}
              >
                {p.name.replace(/^The /, '').replace(/^./, (c) => c.toUpperCase())}
              </button>
            ))}
          </div>
        )}
        <p className="lab-kicker pp-plate-kicker">
          {plate ? `Plate ${plate.numeral} · ` : ''}
          <em>{plate?.latin ?? current?.species ?? 'Drosophila melanogaster'}</em>
          {plate?.detail ? `, ${plate.detail}` : ''}
        </p>
        <h2 className="pp-plate-title">
          {current?.edited || current?.null_draw
            ? circuit
            : (plate?.name ?? circuitTitle(current ?? {name: circuit}))}
        </h2>
        {current?.edited && (
          <div className="pp-edited">
            <p>
              An edited copy of{' '}
              <a href={routeHash('parts', {circuit: current.edited.parent ?? ''})}>
                {current.edited.parent}
              </a>
              , a what-if and not measured wiring.{' '}
              <a href={routeHash('edit', {edit: circuit, parent: current.edited.parent ?? ''})}>
                Edit a brain
              </a>
            </p>
            {current.edited.text?.length ? (
              <ol>
                {current.edited.text.map((t, i) => (
                  <li key={i}>{t}</li>
                ))}
              </ol>
            ) : null}
          </div>
        )}
        {current?.null_draw && (
          <p className="pp-edited">
            A shuffled copy of {current.null_draw.parent}, not measured wiring.
          </p>
        )}
        <label className="lab-field pp-circuit">
          <span className="lab-field-label">Wiring diagram</span>
          <select value={circuit} onChange={(e) => choose(e.target.value)}>
            {(same.length ? same : circuits).map((c) => (
              <option key={c.name} value={c.name}>
                {c.name} · {(c.neurons ?? 0).toLocaleString('en-GB')}{' '}
                {c.species === 'Homo sapiens' ? 'regions' : 'neurons'}
                {c.edited ? ' · edited, not measured' : c.null_draw ? ' · shuffled copy' : ''}
              </option>
            ))}
          </select>
        </label>
        {brain && words && (
          <dl className="pp-numbers">
            <div>
              <dt>{words.member === 'node' ? 'Nodes' : 'Neurons'}</dt>
              <dd>
                <CountUp value={brain.neurons} />
              </dd>
            </div>
            <div>
              <dt>Connections</dt>
              <dd>
                <CountUp value={brain.connections} />
              </dd>
            </div>
            <div>
              <dt>{words.part === 'region' ? 'Regions' : 'Cell types'}</dt>
              <dd>
                <CountUp value={brain.cell_types} />
              </dd>
            </div>
            {brain.classes.length > 1 && (
              <div>
                <dt>{words.group === 'group' ? 'Groups' : 'Super classes'}</dt>
                <dd>
                  <CountUp value={brain.classes.length} />
                </dd>
              </div>
            )}
          </dl>
        )}
      </div>
      {brain && <BrainLabels brain={brain} />}
    </section>
  );
}

// Where the wiring and signs come from, in the app's label style, never behind a toggle.
function BrainLabels({brain}: {brain: PartsBrain}) {
  const rows: [string, string][] = [
    ['Wiring', brain.labels.structure],
    ['Weights', brain.labels.weights],
    ['Parts', brain.labels.parts],
    ['Transmitters', brain.labels.transmitters],
    ['Signs', brain.labels.signs],
  ];
  const cut =
    brain.build_threshold === null
      ? 'Every connection of the source is kept. Its weights are relative, so there is no threshold.'
      : `The file keeps connections of at least ${brain.build_threshold} ${brain.build_threshold === 1 ? 'synapse' : 'synapses'}, and every one of them counts here.`;
  return (
    <div className="pp-labels lab-labels">
      <dl>
        {rows.map(([key, value]) => {
          const {tag, rest} = labelParts(value);
          return (
            <div key={key}>
              <dt>{key}</dt>
              <dd>
                {tag && (
                  <span className="lab-tag" data-kind={tag}>
                    {tag}
                  </span>
                )}
                {rest && <span>{rest}</span>}
              </dd>
            </div>
          );
        })}
      </dl>
      <p className="pp-rule">
        {brain.sign_rule} {cut}
        {brain.relative && brain.weight_quantity
          ? ` Each weight is ${brain.weight_quantity}, not a synapse count.`
          : ''}
      </p>
      <p className="pp-source">
        {brain.dataset}
        {brain.license ? ` · ${brain.license}` : ''}
      </p>
    </div>
  );
}

function MatrixSection({
  brain,
  view,
  chosen,
  go,
  onSettled,
}: {
  brain: PartsBrain;
  view: PartsView;
  // The part shown close up, when it exists in this brain.
  chosen: string | null;
  go: (change: Partial<PartsView>) => void;
  onSettled: () => void;
}) {
  // A small brain shows every part at once; a larger one its strongest forty.
  const [limit, setLimit] = useState(brain.cell_types <= 80 ? 80 : 40);
  const words = brain.words;
  const single = brain.classes.length <= 1;
  const focused = {...view, part: view.level === 'cell_type' ? chosen : null};
  const {data, error, loading} = useJson<MatrixData>(
    `/api/parts/matrix?${matrixQuery(brain.circuit, focused, limit)}`,
  );
  useEffect(() => {
    if (data || error) onSettled();
  }, [data, error, onSettled]);
  const groupWords = words.group === 'group' ? 'groups' : 'super classes';
  const name = (g: string) => groupLabel(g, words.group);
  // Within a sentence a group keeps the case it has in the data ("visual projection").
  const inline = (g: string) => (g ? g.replace(/_/g, ' ') : `no ${words.group}`);
  const side = (list: string[]) =>
    !list.length
      ? `every ${words.group}`
      : list.length === 1
        ? inline(list[0])
        : `${list.length} ${groupWords}`;
  const title =
    view.level === 'super_class'
      ? `Between ${groupWords}`
      : !view.rows.length && !view.columns.length
        ? `Between every ${words.part}`
        : view.rows.join('|') === view.columns.join('|')
          ? `Within ${side(view.rows)}`
          : `From ${side(view.rows)} onto ${side(view.columns)}`;
  const options = brain.classes.map((c) => c.name);
  return (
    <section className="pm" aria-labelledby="pm-title">
      <header className="pm-head">
        <p className="lab-kicker">Who connects to whom</p>
        <h2 className="lab-title" id="pm-title">
          {title}
        </h2>
      </header>
      <div className="pm-controls">
        {!single && (
          <div className="segmented" role="group" aria-label="Level">
            <button
              type="button"
              aria-pressed={view.level === 'super_class'}
              onClick={() => go({level: 'super_class', explicit: true, rows: [], columns: []})}
            >
              {words.group === 'group' ? 'Groups' : 'Super classes'}
            </button>
            <button
              type="button"
              aria-pressed={view.level === 'cell_type'}
              onClick={() => go({level: 'cell_type', explicit: true})}
            >
              {words.part === 'region' ? 'Regions' : 'Cell types'}
            </button>
          </div>
        )}
        {view.level === 'cell_type' && !single && (
          <>
            <label className="lab-field inline">
              <span className="lab-field-label">From</span>
              <select
                value={view.rows.length === 1 ? view.rows[0] : '*'}
                onChange={(e) =>
                  go({rows: e.target.value === '*' ? [] : [e.target.value], explicit: true})
                }
              >
                <option value="*">Every {words.group}</option>
                {options.map((o) => (
                  <option key={o} value={o}>
                    {name(o)}
                  </option>
                ))}
              </select>
            </label>
            <label className="lab-field inline">
              <span className="lab-field-label">Onto</span>
              <select
                value={view.columns.length === 1 ? view.columns[0] : '*'}
                onChange={(e) =>
                  go({columns: e.target.value === '*' ? [] : [e.target.value], explicit: true})
                }
              >
                <option value="*">Every {words.group}</option>
                {options.map((o) => (
                  <option key={o} value={o}>
                    {name(o)}
                  </option>
                ))}
              </select>
            </label>
          </>
        )}
        {(view.level === 'cell_type' || brain.classes.length > 24) && (
          <label className="lab-field inline">
            <span className="lab-field-label">Show at most</span>
            <select value={limit} onChange={(e) => setLimit(Number(e.target.value))}>
              {LIMITS.map((l) => (
                <option key={l} value={l}>
                  {l}
                </option>
              ))}
            </select>
          </label>
        )}
        {loading && (
          <span className="pm-loading" role="status">
            Drawing…
          </span>
        )}
      </div>
      {error && <p className="lab-note error">{error}</p>}
      {data && (
        <PartsMatrix
          data={data}
          circuit={brain.circuit}
          relative={brain.relative}
          words={words}
          chosen={chosen}
          onChooseRow={(key) =>
            data.level === 'cell_type'
              ? go({part: key})
              : go({level: 'cell_type', explicit: true, rows: [key], columns: [key]})
          }
          onChooseColumn={(key) =>
            data.level === 'cell_type'
              ? go({part: key})
              : go({level: 'cell_type', explicit: true, rows: [key], columns: [key]})
          }
          onChooseCell={(row, column) =>
            data.level === 'cell_type'
              ? go({part: row})
              : go({level: 'cell_type', explicit: true, rows: [row], columns: [column]})
          }
        />
      )}
    </section>
  );
}

const LEVEL_WORDS: Record<string, (b: PartsBrain) => string> = {
  neuron: (b) => (b.words.member === 'node' ? 'Nodes' : 'Neurons'),
  cell_type: (b) => (b.words.part === 'region' ? 'Regions' : 'Cell types'),
  class: () => 'Classes',
};

type Shade = 'sign' | 'in' | 'out';

// The whole brain as a map: its parts where they lie, or a drawing of its wiring that says so.
function MapSection({
  brain,
  view,
  chosen,
  go,
  onChoose,
  onSettled,
}: {
  brain: PartsBrain;
  view: PartsView;
  chosen: string | null;
  go: (change: Partial<PartsView>) => void;
  onChoose: (part: string) => void;
  onSettled: () => void;
}) {
  const {data, error, loading} = useJson<PartsMap>(
    `/api/parts/map?${mapQuery(brain.circuit, view.map)}`,
  );
  const map = data && data.circuit === brain.circuit ? data : null;
  useEffect(() => {
    if (map || error) onSettled();
  }, [map, error, onSettled]);
  const highlight = useHighlight(brain.circuit);
  const [shade, setShade] = useState<Shade>('sign');
  const values = useMemo<MapValues | null>(() => {
    if (!map || shade === 'sign') return null;
    // The amounts themselves, 0 included: 0 is the foot of the scale, not a missing value.
    const table: Record<string, number> = {};
    for (const n of map.nodes) table[n.key] = shade === 'in' ? n.amount_in : n.amount_out;
    const all = Object.values(table);
    const above = all.filter((v) => v > 0);
    return mapValues(table, {
      low: Math.min(...all, 0),
      high: all.length ? Math.max(...all) : 1,
      floor: above.length ? Math.min(...above) : 1,
      log: true,
      whole: !brain.relative,
      label: `${brain.words.amount} ${shade === 'in' ? 'in' : 'out'}`,
    });
  }, [map, shade, brain.words.amount]);
  const levels = map ? offeredLevels(map) : [];
  const measured = map?.layout === 'measured positions';
  return (
    <section className="pmap" aria-labelledby="pmap-title">
      <header className="pm-head">
        <p className="lab-kicker">The whole brain</p>
        <h2 className="lab-title" id="pmap-title">
          {map
            ? measured
              ? `Its ${levelNoun(map)} where they lie`
              : `Its ${levelNoun(map)}, drawn by their wiring`
            : 'A map of its parts'}
        </h2>
        {map && (
          <p className="pmap-honest">
            <span className="lab-tag" data-kind={measured ? 'data-derived' : 'engineered'}>
              {measured ? 'data-derived' : 'engineered'}
            </span>{' '}
            <strong>
              {measured ? 'Measured positions.' : 'A drawing of the wiring, not anatomy.'}
            </strong>{' '}
            {map.layout_text.replace(
              /^The file holds no positions, so this is a drawing of the wiring, not anatomy\. /,
              '',
            )}
          </p>
        )}
        {map?.positions?.unit_assumed && map.positions.unit_text && (
          <p className="pmap-honest pmap-unit">
            <span className="lab-tag" data-kind="assumed">
              assumed
            </span>{' '}
            <strong>The unit.</strong> In the file’s own words, “{map.positions.unit_text}”
          </p>
        )}
        {map?.fell_back && <p className="lab-note pmap-fell">{map.level_text}</p>}
      </header>
      <div className="pm-controls">
        {levels.length > 1 && (
          <div className="segmented" role="group" aria-label="Map level">
            {levels.map((l) => (
              <button
                key={l.level}
                type="button"
                aria-pressed={map?.level === l.level}
                title={`${l.nodes.toLocaleString('en-GB')} nodes, ${l.text}`}
                disabled={!l.available}
                onClick={() => go({map: l.level as MapLevel})}
              >
                {LEVEL_WORDS[l.level](brain)}
              </button>
            ))}
          </div>
        )}
        <label className="lab-field inline">
          <span className="lab-field-label">Shade by</span>
          <select value={shade} onChange={(e) => setShade(e.target.value as Shade)}>
            <option value="sign">{map && !map.signed ? 'Nothing' : 'Sign'}</option>
            <option value="in">{brain.relative ? 'Weight' : 'Synapses'} in</option>
            <option value="out">{brain.relative ? 'Weight' : 'Synapses'} out</option>
          </select>
        </label>
        {loading && (
          <span className="pm-loading" role="status">
            Drawing…
          </span>
        )}
      </div>
      {error && <p className="lab-note error">{error}</p>}
      {map && (
        <>
          <BrainMap
            map={map}
            chosen={chosen}
            highlight={highlight.parts}
            values={values}
            onChoose={(part) => onChoose(part)}
            label={`Map of ${map.title}`}
          />
          {measured && map.positions?.text && (
            <details className="pmap-source">
              <summary>Where the positions come from</summary>
              <p>{map.positions.text}</p>
              <p>
                {map.positions.axes_text} The file names its coordinate space as{' '}
                {map.positions.space}.
              </p>
            </details>
          )}
          <p className="pmap-level">
            {map.fell_back ? '' : `${map.level_text} `}
            {levels
              .filter((l) => !l.available)
              .map((l) => `${l.text.charAt(0).toUpperCase()}${l.text.slice(1)}.`)
              .join(' ')}
          </p>
        </>
      )}
    </section>
  );
}

// The whole brain, as a map or as the grid of who connects to whom.
function WholeBrain({
  brain,
  view,
  chosen,
  go,
  onChoose,
  onSettled,
}: {
  brain: PartsBrain;
  view: PartsView;
  chosen: string | null;
  go: (change: Partial<PartsView>) => void;
  onChoose: (part: string) => void;
  // The view above the close-up has drawn, so the page below it no longer moves.
  onSettled: () => void;
}) {
  return (
    <div className="pp-whole" id="pp-whole" tabIndex={-1}>
      <div className="segmented pp-switch" role="group" aria-label="View of the whole brain">
        <button type="button" aria-pressed={view.view === 'map'} onClick={() => go({view: 'map'})}>
          Map
        </button>
        <button
          type="button"
          aria-pressed={view.view === 'grid'}
          onClick={() => go({view: 'grid'})}
        >
          Grid
        </button>
      </div>
      {view.view === 'map' ? (
        <MapSection
          brain={brain}
          view={view}
          chosen={chosen}
          go={go}
          onChoose={onChoose}
          onSettled={onSettled}
        />
      ) : (
        <MatrixSection brain={brain} view={view} chosen={chosen} go={go} onSettled={onSettled} />
      )}
    </div>
  );
}

export function PartsPage({
  params,
  navigate,
  running,
}: {
  params: URLSearchParams;
  navigate: (params: Record<string, string>) => void;
  // The circuit the Live circuit runs now, if any.
  running: string | null;
}) {
  const {circuits, error: circuitsError} = useCircuits();
  const asked = readView(params);
  const circuit = asked.circuit ?? defaultCircuit(circuits, running);
  const brainAnswer = useJson<PartsBrain>(
    circuit ? `/api/parts?${new URLSearchParams({circuit})}` : null,
  );
  const brain = brainAnswer.data?.circuit === circuit ? brainAnswer.data : null;
  // A small brain opens on its parts, a large one on its classes, unless the address says.
  const small = !!brain && (brain.classes.length <= 1 || brain.cell_types <= SMALL_BRAIN);
  const view: PartsView = {
    ...asked,
    circuit,
    level: asked.explicit ? asked.level : small ? 'cell_type' : 'super_class',
  };
  const detailAnswer = useJson<PartDetail>(
    circuit && view.part
      ? `/api/parts/type?${new URLSearchParams({circuit, cell_type: view.part})}`
      : null,
  );
  const detail =
    detailAnswer.data && detailAnswer.data.circuit === circuit ? detailAnswer.data : null;
  const go = (change: Partial<PartsView>) => navigate(viewParams({...view, ...change}));
  const choose = (part: string) => go({part});
  // Choosing a part from far down the page brings its close-up into view.
  const closeUp = useRef<HTMLDivElement>(null);
  // An address that names a part brings its close-up into view once it is read, as links did before
  // the map came above it.
  const wanted = useRef(!!asked.part);
  const [settled, setSettled] = useState(false);
  const onSettled = useCallback(() => setSettled(true), []);
  useEffect(() => {
    if (!wanted.current || !detail || !settled) return;
    wanted.current = false;
    closeUp.current?.scrollIntoView({
      behavior: reducedMotion() ? 'auto' : 'smooth',
      block: 'nearest',
    });
  }, [detail, settled]);
  const chooseAndShow = (part: string) => {
    wanted.current = true;
    choose(part);
  };
  const runningHere = !!running && running === circuit;

  if (circuitsError) return <p className="lab-note error">{circuitsError}</p>;
  if (!circuits || !circuit) return <p className="pp-reading">Reading the brains…</p>;
  if (!circuits.some((c) => c.name === circuit))
    return (
      <p className="lab-note error">
        There is no brain named {circuit} on this computer.{' '}
        <a href="#/connectome/parts">Open the first one</a>.
      </p>
    );
  return (
    <div className="parts-page">
      <a
        className="skip-link pp-skip"
        href="#pp-whole"
        onClick={(e) => {
          e.preventDefault();
          const target =
            document.querySelector<HTMLElement>('.pp-whole .bm-canvas, .pp-whole .pm-svg') ??
            document.querySelector<HTMLElement>('.pp-whole');
          target?.focus();
          target?.scrollIntoView({block: 'center', behavior: reducedMotion() ? 'auto' : 'smooth'});
        }}
      >
        Skip to the {view.view === 'map' ? 'map' : 'grid'}
      </a>
      <BrainPlate
        brain={brain}
        circuits={circuits}
        circuit={circuit}
        choose={(name) => navigate({circuit: name})}
      />
      {brainAnswer.error && <p className="lab-note error">{brainAnswer.error}</p>}
      {!brain && !brainAnswer.error && (
        <p className="pp-reading" role="status">
          Reading {circuit}. The largest brain takes a moment the first time.
        </p>
      )}
      {brain && (
        <div className="pp-split">
          <aside className="pp-side">
            <HighlightPanel brain={brain} onChoose={chooseAndShow} />
            <PartsTree
              brain={brain}
              chosen={detail?.cell_type ?? null}
              chosenGroup={detail?.super_class ?? null}
              onChoose={chooseAndShow}
            />
          </aside>
          <div className="pp-main">
            <WholeBrain
              brain={brain}
              view={view}
              chosen={detail?.cell_type ?? null}
              go={go}
              onChoose={chooseAndShow}
              onSettled={onSettled}
            />
            <div ref={closeUp} className="pp-closeup">
              {view.part && detailAnswer.error && (
                <p className="lab-note error">{detailAnswer.error}</p>
              )}
              {detail ? (
                <PartCloseUp
                  key={detail.cell_type}
                  detail={detail}
                  brain={brain}
                  running={runningHere}
                  onChoose={chooseAndShow}
                  onShowGroup={(g) =>
                    go({level: 'cell_type', explicit: true, rows: [g], columns: [g], view: 'grid'})
                  }
                />
              ) : (
                !view.part && (
                  <div className="lab-empty quiet pp-intro">
                    <p className="lab-empty-title">Choose a {brain.words.part}.</p>
                    <p>
                      Choose one on the map or the grid above, or open a{' '}
                      {brain.classes.length > 1 ? brain.words.group : 'list'} on the left, to see
                      one {brain.words.part} close up with its strongest inputs and outputs. The
                      diamond beside a name highlights it across the app.
                    </p>
                  </div>
                )
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
