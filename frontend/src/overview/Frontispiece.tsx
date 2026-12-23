import {useEffect, useRef, useState} from 'react';
import {ArrowRight} from 'lucide-react';
import {request} from '../api';
import {routeHash} from '../route';
import meadowDay from '../art/paint-meadow.webp';
import meadowNight from '../art/night-meadow.webp';
import flyDay from '../art/fly-gouache.webp';
import flyNight from '../art/fly-gouache-night.webp';
import type {Job} from '../types';
import {PlateFigure} from './PlateFigure';
import {Poke} from './Poke';
import {plates, platesHeading, type CircuitEntry, type Plate, type RecipeEntry} from './plates';
import './frontispiece.css';

const reducedMotion = () =>
  typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

// A whole number that counts up once, the first time it is seen. Under reduced motion it is
// simply there.
function CountUp({value, seen}: {value: number; seen: boolean}) {
  const [shown, setShown] = useState(reducedMotion() ? value : 0);
  const done = useRef(false);
  useEffect(() => {
    if (!seen || done.current) return;
    done.current = true;
    if (reducedMotion()) {
      setShown(value);
      return;
    }
    const start = performance.now();
    const length = 900;
    let frame = 0;
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / length);
      setShown(Math.round(value * (1 - Math.pow(1 - t, 3))));
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [seen, value]);
  useEffect(() => {
    if (done.current) setShown(value);
  }, [value]);
  return <>{shown.toLocaleString('en-US')}</>;
}

// True once the element has come into view; it never turns false again.
function useSeen<T extends Element>(): [React.RefObject<T | null>, boolean] {
  const ref = useRef<T | null>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const element = ref.current;
    if (!element || seen) return;
    if (typeof IntersectionObserver === 'undefined') {
      setSeen(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setSeen(true);
          observer.disconnect();
        }
      },
      {threshold: 0.25},
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, [seen]);
  return [ref, seen];
}

function PlateCard({plate}: {plate: Plate}) {
  const [ref, seen] = useSeen<HTMLElement>();
  return (
    <article
      ref={ref}
      className={`plate${seen ? ' seen' : ''}${plate.present ? '' : ' absent'}`}
      aria-labelledby={`plate-${plate.key}`}
    >
      <PlateFigure animal={plate.key} latin={plate.latin} />
      <div className="plate-text">
        <p className="plate-label">
          Plate {plate.numeral} · <i>{plate.latin}</i>
          {plate.detail ? `, ${plate.detail}` : ''}
        </p>
        <h3 id={`plate-${plate.key}`}>{plate.name}</h3>
        {plate.present ? (
          <dl className="plate-numbers">
            <div>
              <dt>{plate.regions ? 'Regions' : 'Neurons'}</dt>
              <dd>
                <CountUp value={plate.neurons} seen={seen} />
              </dd>
            </div>
            <div>
              <dt>Connections</dt>
              <dd>
                <CountUp value={plate.connections} seen={seen} />
              </dd>
            </div>
            {!plate.regions && (
              <div>
                <dt>Cell types</dt>
                <dd>
                  <CountUp value={plate.cellTypes} seen={seen} />
                </dd>
              </div>
            )}
          </dl>
        ) : (
          <p className="plate-missing">
            Not on this computer yet.{' '}
            <a href={routeHash('animals')}>Import it from Other animals</a>, or run
            <code>scripts/import_connectome.py build {plate.recipe ?? plate.key} --fetch</code>
          </p>
        )}
        <p className="plate-note">{plate.note}</p>
        <p className="plate-source">
          {plate.circuits > 1 ? `${plate.circuits} circuits, the largest shown · ` : ''}
          {plate.source}
        </p>
        {plate.present && (
          <p className="plate-links">
            {plate.body ? (
              <a href={routeHash('workbench')}>
                Open the Workbench <ArrowRight size={13} aria-hidden />
              </a>
            ) : (
              <a href={routeHash('openloop', {circuit: plate.circuit ?? ''})}>
                Run an experiment <ArrowRight size={13} aria-hidden />
              </a>
            )}
            <a
              href={routeHash('explorer', plate.key === 'fly' ? {} : {graph: plate.circuit ?? ''})}
            >
              Explore its wiring <ArrowRight size={13} aria-hidden />
            </a>
            <a href={routeHash('parts', {circuit: plate.circuit ?? ''})}>
              See its map <ArrowRight size={13} aria-hidden />
            </a>
            {plate.circuit && (
              <a href={routeHash('live', {circuit: plate.circuit})}>
                Watch it live <ArrowRight size={13} aria-hidden />
              </a>
            )}
          </p>
        )}
      </div>
    </article>
  );
}

// Where each mote lives in the meadow (percent across, pixels up from the bottom), how far it
// wanders each way, and how long each sweep takes. The two sweeps have different lengths, so a
// path does not visibly repeat.
const LIFE = [
  {x: 58, y: 150, dx: 46, dy: 26, tx: 11, ty: 7, wait: 0},
  {x: 66, y: 118, dx: 34, dy: 34, tx: 13, ty: 9, wait: 1.5},
  {x: 74, y: 172, dx: 52, dy: 22, tx: 17, ty: 6, wait: 0.6},
  {x: 83, y: 136, dx: 30, dy: 30, tx: 9, ty: 12, wait: 2.4},
  {x: 44, y: 128, dx: 40, dy: 20, tx: 15, ty: 8, wait: 3.1},
  {x: 27, y: 104, dx: 36, dy: 24, tx: 19, ty: 10, wait: 0.9},
  {x: 91, y: 190, dx: 26, dy: 28, tx: 12, ty: 14, wait: 1.9},
];

const POKES = [
  'Poked. It noticed.',
  'Poked again. Its brain can be poked below.',
  'It is a patient fly.',
];

// The front of the app: the meadow with the title in its sky, the fly, and the animals whose
// wiring is on this computer as plates. It only reads the circuit list.
export function Frontispiece({
  jobs,
  jobsLoaded,
  refreshJobs,
}: {
  jobs: Job[];
  jobsLoaded: boolean;
  refreshJobs: () => void;
}) {
  const [circuits, setCircuits] = useState<CircuitEntry[] | null>(null);
  const [recipes, setRecipes] = useState<RecipeEntry[]>([]);
  const [pokes, setPokes] = useState(0);
  const hero = useRef<HTMLElement | null>(null);
  // The scene answers the pointer: the painting drifts a little against it, and the fly turns
  // toward it. Both are set as CSS variables, at most once a frame, and not at all under reduced
  // motion.
  useEffect(() => {
    const element = hero.current;
    if (!element || reducedMotion()) return;
    let frame = 0;
    let last: PointerEvent | null = null;
    const apply = () => {
      frame = 0;
      if (!last) return;
      const box = element.getBoundingClientRect();
      const x = Math.max(-1, Math.min(1, ((last.clientX - box.left) / box.width) * 2 - 1));
      const fly = element.querySelector<HTMLElement>('.front-fly')?.getBoundingClientRect();
      // How far the pointer is to the side of the fly, in fly widths, turned into a few degrees.
      const aside = fly ? (last.clientX - (fly.left + fly.width / 2)) / fly.width : 0;
      element.style.setProperty('--drift', x.toFixed(3));
      element.style.setProperty(
        '--look',
        `${(Math.max(-1.6, Math.min(1.6, aside)) * 7).toFixed(2)}deg`,
      );
    };
    const moved = (event: PointerEvent) => {
      last = event;
      if (!frame) frame = requestAnimationFrame(apply);
    };
    const left = () => {
      element.style.setProperty('--drift', '0');
      element.style.setProperty('--look', '0deg');
    };
    element.addEventListener('pointermove', moved);
    element.addEventListener('pointerleave', left);
    return () => {
      cancelAnimationFrame(frame);
      element.removeEventListener('pointermove', moved);
      element.removeEventListener('pointerleave', left);
    };
  }, []);
  useEffect(() => {
    let cancelled = false;
    void request<{circuits: CircuitEntry[]}>('GET', '/api/connectome/circuits').then((r) => {
      if (!cancelled) setCircuits(r.ok ? r.data.circuits : []);
    });
    void request<{recipes: RecipeEntry[]}>('GET', '/api/connectome/recipes').then((r) => {
      if (!cancelled && r.ok) setRecipes(r.data.recipes);
    });
    return () => {
      cancelled = true;
    };
  }, []);
  const shown = circuits ? plates(circuits, recipes) : [];
  return (
    <div className="front">
      <section className="front-hero" aria-labelledby="front-title" ref={hero}>
        <div className="front-sky">
          <p className="front-label">
            Connectarium · a local workbench for brains built from wiring
          </p>
          <h2 id="front-title" className="front-title">
            Brains you
            <br />
            can poke.
          </h2>
          <p className="front-lede">
            Connectarium turns measured wiring diagrams into running brains. Silence a cell type,
            shuffle the wiring, and see what changes. Everything runs on this computer.
          </p>
          <p className="front-actions">
            <a className="front-primary" href={routeHash('workbench')}>
              Open the Workbench <ArrowRight size={14} aria-hidden />
            </a>
            <a className="front-secondary" href="#front-plates">
              Meet the brains
            </a>
          </p>
        </div>
        <button
          type="button"
          className="front-fly"
          key={pokes}
          data-poked={pokes > 0 ? '' : undefined}
          onClick={() => setPokes((n) => n + 1)}
          aria-label="Poke the fly"
        >
          <img className="art-day" src={flyDay} alt="" width={1024} height={1024} />
          <img className="art-night" src={flyNight} alt="" width={1024} height={1024} />
        </button>
        <p className="front-poke" aria-live="polite">
          {pokes > 0 ? POKES[Math.min(pokes, POKES.length) - 1] : ''}
        </p>
        <div className="front-painting" aria-hidden>
          <img className="art-day" src={meadowDay} alt="" width={2000} height={667} />
          <img className="art-night" src={meadowNight} alt="" width={2000} height={667} />
        </div>
        {/* Small life in the meadow: midges over the flowers by day, fireflies by night. */}
        <div className="front-life" aria-hidden>
          {LIFE.map((mote, i) => (
            <span
              key={i}
              className="mote"
              style={
                {
                  left: `${mote.x}%`,
                  bottom: `${mote.y}px`,
                  '--span-x': `${mote.dx}px`,
                  '--span-y': `${mote.dy}px`,
                  '--time-x': `${mote.tx}s`,
                  '--time-y': `${mote.ty}s`,
                  '--wait': `${mote.wait}s`,
                } as React.CSSProperties
              }
            >
              <i />
            </span>
          ))}
        </div>
      </section>

      <section className="front-plates" id="front-plates" aria-labelledby="front-plates-title">
        <p className="front-label">The brains on this computer</p>
        <h2 id="front-plates-title" className="front-heading">
          {circuits === null ? 'Reading the wiring diagrams' : platesHeading(shown)}
        </h2>
        <div className="plates">
          {shown.map((plate) => (
            <PlateCard key={plate.key} plate={plate} />
          ))}
        </div>
      </section>
      <Poke
        circuits={circuits ? circuits.filter((c) => !c.error).map((c) => c.name) : null}
        jobs={jobs}
        jobsLoaded={jobsLoaded}
        refreshJobs={refreshJobs}
      />
    </div>
  );
}
