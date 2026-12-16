import {useEffect, useMemo, useRef, useState, type ReactNode} from 'react';
import {ArrowRight, Pause, Play, RotateCcw, StepForward, X} from 'lucide-react';
import type {CellTypePage, LiveItem, LiveSwitch, PartsMap} from '../api.gen';
import type {Job} from '../types';
import {request} from '../api';
import {routeHash} from '../route';
import {saveDraft} from '../localDrafts';
import {OPEN_LOOP_DRAFT} from '../lab/openloop';
import {JobProgress, Labels, circuitTitle, useCircuits, type Circuit} from '../lab/parts';
import {BrainNotes} from '../lab/formparts';
import {useExperiment} from '../lab/useExperiment';
import {num} from '../lab/lab';
import {BrainMap} from '../parts/BrainMap';
import {liveMapValues, type MapScale} from '../parts/brainmap';
import {groupLabel, mapQuery} from '../parts/parts';
import {useJson} from '../parts/useJson';
import {SetChooser} from '../parts/SetChooser';
import {
  ACTION_WORDS,
  LIVE_FORM,
  exampleFor,
  itemWords,
  keepKnownExample,
  mapReaders,
  marksOf,
  movedMost,
  msWords,
  openLoopForm,
  paceWords,
  paintValues,
  readingsSentence,
  savePlan,
  scaleTop,
  switchText,
  type Example,
  type LiveForm,
  type Mode,
  type Paint,
  type Side,
} from './livebrain';
import {
  attachRun,
  currentRun,
  setRun,
  startRun,
  storedRun,
  useCurrentRun,
  type LiveRun,
} from './useLiveRun';
import {LiveTraces, type TraceRow} from './LiveTraces';
import '../lab/lab.css';
import '../lab/trace.css';
import './live.css';

// A brain run live, with no body: two runs from rest (with and without the changes) stepped a chunk
// at a time while the reader watches, switching parts off and on from the map, a list or a saved set.
// The map is painted at each animation frame from the newest samples; React draws only what changes
// in words. Red marks what is switched by hand now, and nothing else.

const WINDOWS = [250, 500, 1000, 2500, 0];
const SIDES: Side[] = ['both', 'left', 'right'];

export function LiveBrainPage({
  jobs,
  jobsLoaded,
  refreshJobs,
  cancelJob,
  focusCircuit,
}: {
  jobs: Job[];
  jobsLoaded: boolean;
  refreshJobs: () => void;
  cancelJob: (id: string) => void;
  focusCircuit: string | null;
}) {
  const {circuits, error: circuitsError} = useCircuits();
  const run = useCurrentRun();
  const [form, setForm] = useState<LiveForm>(() => run?.form ?? storedRun()?.form ?? LIVE_FORM);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState('');
  const [switching, setSwitching] = useState<string | null>(null); // a brain chosen while a run has gone on
  const [example, setExample] = useState<Example | null>(null);
  const circuit = circuits?.find((c) => c.name === form.circuit);
  const saveJob = useExperiment('live-save', jobs, jobsLoaded, refreshJobs);

  // ---- Starting a run

  const begin = async (next: LiveForm, brain: Circuit | undefined) => {
    setStarting(true);
    setStartError('');
    const base = exampleFor(brain);
    const names = [
      ...new Set([...base.drive.map((d) => d.cell_type), base.silence ?? '', ...base.watch]),
    ].filter(Boolean);
    const found = await Promise.all(
      names.map((n) =>
        request<CellTypePage>(
          'GET',
          `/api/connectome/cell-types?${new URLSearchParams({circuit: next.circuit, q: n, limit: '20'})}`,
        ).then((r) => (r.ok && r.data.cell_types.some((t) => t.cell_type === n) ? n : null)),
      ),
    );
    const ex = keepKnownExample(base, new Set(found.filter((n): n is string => !!n)));
    const answer = await startRun(next, ex);
    setStarting(false);
    if ('error' in answer) {
      setStartError(answer.error);
      setRun(null);
      return;
    }
    setExample(ex);
    setRun(answer.run);
  };
  const choose = (name: string, settings?: Partial<LiveForm>) => {
    const brain = circuits?.find((c) => c.name === name);
    const ex = exampleFor(brain);
    const next: LiveForm = {...LIVE_FORM, ...ex.settings, ...(settings ?? {}), circuit: name};
    setForm(next);
    setSwitching(null);
    void begin(next, brain);
  };

  // The first brain: the run this tab already has, the one before a reload, the one asked for, or
  // the fly's DNa02 circuit.
  const first = useRef(false);
  useEffect(() => {
    if (first.current || !circuits?.length) return;
    first.current = true;
    if (run && run.live && (!focusCircuit || run.info.circuit === focusCircuit)) {
      setForm(run.form);
      setExample(exampleFor(circuits.find((c) => c.name === run.info.circuit)));
      return;
    }
    const stored = storedRun();
    if (stored && (!focusCircuit || stored.form.circuit === focusCircuit)) {
      void attachRun(stored.id, stored.form).then((r) => {
        if ('run' in r) {
          setForm(stored.form);
          setExample(exampleFor(circuits.find((c) => c.name === stored.form.circuit)));
          setRun(r.run);
        } else choose(stored.form.circuit, stored.form);
      });
      return;
    }
    const pick =
      circuits.find((c) => c.name === focusCircuit) ??
      circuits.find((c) => c.name === 'fafb783-dna02') ??
      circuits[0];
    choose(pick.name);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [circuits]);

  // Leaving the page pauses the run; it waits here, kept alive for a while.
  useEffect(() => () => currentPause(), []);

  // ---- The map and what it paints

  const mapUrl = run ? `/api/parts/map?${mapQuery(run.info.circuit, 'auto')}` : null;
  const {data: map, error: mapError} = useJson<PartsMap>(mapUrl);
  const readers = useMemo(
    () =>
      map && run && map.circuit === run.info.circuit ? mapReaders(map.nodes, run.info.parts) : null,
    [map, run],
  );
  const [paint, setPaint] = useState<Paint>('activity');
  const [top, setTop] = useState<number | null>(null);
  const units = run?.spiking ? 'activity, firing rate ÷ rate scale' : 'activity, a rate';
  const scale: MapScale = useMemo(
    () =>
      paint === 'activity'
        ? // On a log scale from a thirtieth of the top, so faint activity shows beside strong.
          {
            low: 0,
            high: top ?? 1,
            log: true,
            floor: (top ?? 1) / 30,
            label: `${units}, with the changes`,
          }
        : {
            low: -(top ?? 1),
            high: top ?? 1,
            centre: 0,
            below: 'blue',
            label: 'more or less active than without the changes',
          },
    [paint, top, units],
  );
  const values = useMemo(() => liveMapValues(scale), [run, paint]); // eslint-disable-line react-hooks/exhaustive-deps
  const scaleRef = useRef<number | null>(null);
  useEffect(() => {
    scaleRef.current = null;
    setTop(null);
  }, [run, paint]);
  const pulses = useMemo(
    () => ({
      get current() {
        return run?.pulses ?? [];
      },
    }),
    [run],
  );

  // The nodes of parts driven or switched by hand, which the map's scale leaves out.
  const fixedKeys = useRef(new Set<string>());
  useEffect(() => {
    const fixed = new Set<number>();
    for (const item of [...(run?.inForce.interventions ?? []), ...(run?.inForce.drive ?? [])]) {
      const i = run?.info.parts.findIndex((p) => p.cell_type === item.cell_type) ?? -1;
      if (i >= 0) fixed.add(i);
    }
    fixedKeys.current = new Set(
      (readers ?? [])
        .filter((r) => r.members.length && r.members.every((m) => fixed.has(m.index)))
        .map((r) => r.key),
    );
  }, [readers, run, run?.inForce]);

  // The clock, the map and the words beside the time, at each animation frame, without React.
  const clock = useRef<HTMLSpanElement>(null);
  const left = useRef<HTMLSpanElement>(null);
  const bar = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!run) return;
    let frame = 0;
    let last = performance.now();
    let painted = -1;
    let paintedAt = 0;
    let shown = '';
    const tick = (t: number) => {
      frame = requestAnimationFrame(tick);
      run.tick(Math.min(250, t - last));
      last = t;
      if (readers && (run.playhead !== painted || painted < 0) && t - paintedAt > 30) {
        const v = paintValues(readers, run.history, run.playhead, paint);
        // The scale follows the parts that are neither driven nor switched: those are set by hand, so
        // they are painted at full depth and the spread to the rest stays visible.
        const free: number[] = [];
        for (const [key, value] of v) if (!fixedKeys.current.has(key)) free.push(value);
        const next = scaleTop(free, scaleRef.current, paint === 'activity' ? 1e-4 : 1e-5);
        if (next !== scaleRef.current) {
          scaleRef.current = next;
          setTop(next);
        }
        values.set(
          v,
          paint === 'activity'
            ? {...values.scale, high: next, floor: next / 30}
            : {...values.scale, low: -next, high: next},
        );
        painted = run.playhead;
        paintedAt = t;
      }
      const text = `${Math.floor(run.playhead).toLocaleString('en-GB')}`;
      if (text !== shown && clock.current) {
        shown = text;
        clock.current.textContent = text;
        if (left.current)
          left.current.textContent = msWords(Math.max(0, run.info.limit_ms - run.playhead));
        if (bar.current)
          bar.current.style.transform = `scaleX(${Math.min(1, run.playhead / run.info.limit_ms)})`;
      }
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [run, readers, values, paint]);

  // Space runs and pauses, as on the Workbench.
  useEffect(() => {
    const keydown = (e: KeyboardEvent) => {
      if (e.code !== 'Space' || e.ctrlKey || e.metaKey || e.altKey) return;
      const t = e.target as Element | null;
      if (
        t instanceof HTMLInputElement ||
        t instanceof HTMLSelectElement ||
        t instanceof HTMLButtonElement ||
        t instanceof HTMLTextAreaElement ||
        t instanceof HTMLAnchorElement ||
        t instanceof HTMLCanvasElement ||
        t?.closest('[role="button"], [role="dialog"], summary')
      )
        return;
      const r = currentRunOrNull();
      if (!r || !r.live) return;
      e.preventDefault();
      if (r.status === 'running') r.pause();
      else r.run();
    };
    window.addEventListener('keydown', keydown);
    return () => window.removeEventListener('keydown', keydown);
  }, []);

  // ---- Parts: the one chosen, the ones drawn as traces

  const [chosen, setChosen] = useState<string | null>(null);
  const [pinned, setPinned] = useState<string[]>([]);
  const [hidden, setHidden] = useState<string[]>([]);
  useEffect(() => {
    setChosen(null);
    setPinned([]);
    setHidden([]);
  }, [run?.id]);
  const partIndex = useMemo(
    () => new Map((run?.info.parts ?? []).map((p, i) => [p.cell_type, i])),
    [run?.info.parts],
  );
  const switchedNow = useMemo(() => {
    const out = new Set<string>();
    for (const m of run?.inForce.interventions ?? []) out.add(m.cell_type);
    return out;
  }, [run?.inForce]);
  const drivenNow = useMemo(
    () => new Set((run?.inForce.drive ?? []).map((d) => d.cell_type)),
    [run?.inForce],
  );
  // The parts that moved most since the last switch, read again a few times a second.
  const [movers, setMovers] = useState<string[]>([]);
  useEffect(() => {
    if (!run) return;
    const timer = setInterval(() => {
      const skip = new Set<number>();
      for (const name of [...switchedNow, ...drivenNow]) {
        const i = partIndex.get(name);
        if (i !== undefined) skip.add(i);
      }
      const since = Math.min(run.lastSwitchAt, run.playhead);
      const next = movedMost(run.history, since, run.playhead, skip, 6).map(
        (i) => run.info.parts[i].cell_type,
      );
      setMovers((was) => (was.join('\u0000') === next.join('\u0000') ? was : next));
    }, 700);
    return () => clearInterval(timer);
  }, [run, switchedNow, drivenNow, partIndex]);
  const watch = example?.watch ?? [];
  const rows: TraceRow[] = useMemo(() => {
    const out: TraceRow[] = [];
    const add = (name: string, flag: string) => {
      if (!partIndex.has(name) || out.some((r) => r.name === name) || out.length >= 12) return;
      if (hidden.includes(name) && !pinned.includes(name)) return;
      out.push({name, flag, switched: switchedNow.has(name), pinned: pinned.includes(name)});
    };
    for (const p of pinned) add(p, switchedNow.has(p) ? 'switched' : 'kept');
    for (const p of switchedNow) add(p, 'switched');
    for (const p of movers) if (out.length < 8) add(p, 'moved most');
    for (const p of watch) if (out.length < 8) add(p, 'worth watching');
    return out;
  }, [pinned, hidden, switchedNow, movers, watch, partIndex]);
  const [windowMs, setWindowMs] = useState(500);
  const [look, setLook] = useState<number | null>(null);

  // ---- What the reader hears

  const [said, setSaid] = useState('');
  const heard = useRef(0);
  useEffect(() => {
    if (!run) return;
    if (run.events.length > heard.current) {
      const e = run.events[run.events.length - 1];
      setSaid(`At ${msWords(e.at_ms)}, ${e.text}.${e.effect ? ` ${e.effect}` : ''}`);
    }
    heard.current = run.events.length;
  }, [run, run?.events.length]);

  if (!run || !run.live) {
    return (
      <div className="lab-page live-page">
        <LiveSetup
          circuits={circuits}
          circuitsError={circuitsError}
          form={form}
          setForm={setForm}
          circuit={circuit}
          onChoose={(name) => choose(name)}
          onApply={() => choose(form.circuit, form)}
          busy={starting}
          dirty={false}
        />
        <section className="live-empty" aria-live="polite">
          {starting ? (
            <p className="live-empty-title">Starting {form.circuit || 'the brain'}…</p>
          ) : startError ? (
            <>
              <p className="live-empty-title">This brain does not run as it is.</p>
              <p className="lab-note error">{startError}</p>
              <p>Change a setting above, then start it again.</p>
            </>
          ) : run && !run.live ? (
            <>
              <p className="live-empty-title">
                {run.status === 'elsewhere'
                  ? 'Another tab is playing this run.'
                  : run.status === 'lost'
                    ? 'This run is gone.'
                    : 'This run has ended.'}
              </p>
              <p className="lab-note">
                {run.status === 'lost'
                  ? 'The app does not know it, perhaps because it restarted. Start again.'
                  : run.reason}
              </p>
              <p>
                <button
                  type="button"
                  className="primary-button"
                  onClick={() => choose(run.form.circuit, run.form)}
                >
                  Start a new run here <ArrowRight size={14} aria-hidden />
                </button>
              </p>
            </>
          ) : (
            <p className="live-empty-title">Choose a brain to run it live.</p>
          )}
        </section>
      </div>
    );
  }

  // ---- A run

  const info = run.info;
  const limits = {
    switches: Number(info.limits.switches ?? 64),
    atOnce: Number(info.limits.at_once ?? 32),
  };
  const used = run.events.length;
  const marks = marksOf(run.inForce);
  const atRest = run.now === 0 && !run.events.length && !run.pending.length;
  const running = run.status === 'running';
  const slow = run.kept !== null && run.playPace < run.pace * 0.95;
  const dirty = settingsDiffer(form, run.form);
  const neuronLevel =
    map?.level === 'neuron' && info.parts.some((p) => Math.max(p.left, p.right) > 1);

  // Saving: every part when it fits well, else the parts that matter (pinned, switched, driven,
  // moved), at most 64.
  const chosenForSave = [
    ...pinned,
    ...rows.map((r) => r.name),
    ...run.events.map((e) => e.cell_type),
    ...run.inForce.drive.map((d) => d.cell_type),
    ...movers,
    ...watch,
  ].filter((n) => partIndex.has(n));
  const plan = savePlan(run.now, run.every, info.parts.length, chosenForSave);
  const save = async () => {
    if (!plan) return;
    await saveJob.submit(`/api/live/${run.id}/save`, {seq: run.seq, measure: plan.measure});
  };
  const saved = saveJob.detail?.id ?? null;
  const toOpenLoop = () => {
    const draft = openLoopForm(
      run.form,
      {drive: run.start.drive, interventions: run.start.interventions},
      run.events,
      run.now,
      plan?.measure.length ? plan.measure : chosenForSave.slice(0, 64),
    );
    saveDraft(OPEN_LOOP_DRAFT, draft);
    location.hash = routeHash('openloop');
  };

  return (
    <div className="lab-page live-page" data-status={run.status}>
      <LiveSetup
        circuits={circuits}
        circuitsError={circuitsError}
        form={form}
        setForm={setForm}
        circuit={circuit}
        onChoose={(name) =>
          run.now > 0 && name !== run.info.circuit ? setSwitching(name) : choose(name)
        }
        onApply={() => choose(form.circuit, form)}
        busy={starting}
        dirty={dirty}
      />
      {switching && (
        <div className="lab-note live-confirm" role="alert">
          <p>
            Choosing {switching} ends this run at {msWords(run.now)}. Save it first to keep it.
          </p>
          <p className="live-confirm-actions">
            <button type="button" className="secondary-button" onClick={() => choose(switching)}>
              End it and run {switching}
            </button>
            <button
              type="button"
              className="text-button"
              onClick={() => {
                setSwitching(null);
                setForm(run.form);
              }}
            >
              Keep this run
            </button>
          </p>
        </div>
      )}

      <section className="live-transport" aria-label="Transport">
        <div className="live-buttons">
          <button
            type="button"
            className="primary-button live-play"
            onClick={() => (running ? run.pause() : run.run())}
            disabled={run.status === 'limit'}
            aria-keyshortcuts="Space"
          >
            {running ? <Pause size={15} aria-hidden /> : <Play size={15} aria-hidden />}
            {running ? 'Pause' : 'Run'}
          </button>
          <button
            type="button"
            className="secondary-button"
            aria-label="Step"
            onClick={() => void run.step()}
            disabled={running || run.status === 'limit'}
          >
            <StepForward size={14} aria-hidden /> <span className="live-step-word">Step</span>
          </button>
          <Restart run={run} />
        </div>
        <div className="live-clock" aria-label="Time">
          <span className="live-time">
            <span ref={clock}>{Math.floor(run.playhead).toLocaleString('en-GB')}</span>
            <small> ms</small>
          </span>
          <span className="live-track" aria-hidden>
            <span ref={bar} />
          </span>
          <span className="live-left">
            <span ref={left}>{msWords(info.limit_ms - run.playhead)}</span> left of{' '}
            {msWords(info.limit_ms)}
          </span>
        </div>
        <label className="lab-field live-pace">
          <span className="lab-field-label">Pace</span>
          <select value={run.pace} onChange={(e) => run.setPace(Number(e.target.value))}>
            {info.paces.map((p) => (
              <option key={p} value={p}>
                {paceWords(p)}
              </option>
            ))}
          </select>
        </label>
        <p className="live-status">
          <span className="live-dot" data-status={run.status} aria-hidden />
          {run.status === 'running'
            ? 'Running'
            : run.status === 'limit'
              ? 'At its limit'
              : 'Paused'}
          <span className="live-sep" aria-hidden>
            ·
          </span>
          {used} of {limits.switches} switches
        </p>
        {slow && (
          <p className="live-slow">
            This brain keeps about {paceWords(run.kept ?? 0)} here, so it plays at that.
          </p>
        )}
      </section>

      {run.error && (
        <div className="lab-note error live-error" role="alert">
          <p>{run.error}</p>
          <button type="button" className="secondary-button" onClick={() => run.retry()}>
            Try again
          </button>
        </div>
      )}
      {run.status === 'limit' && (
        <p className="lab-note live-limit">
          The run reached {msWords(info.limit_ms)}, its limit. Save it, or start again from rest.
        </p>
      )}
      {atRest && example && (example.driven || example.silence) && (
        <Invitation example={example} onRun={() => run.run()} onShow={(part) => setChosen(part)} />
      )}

      <div className="live-stage-row">
        <section className="live-stage" aria-label="The brain">
          <div className="live-stage-top">
            <div className="segmented" role="group" aria-label="What the map shows">
              <button
                type="button"
                aria-pressed={paint === 'activity'}
                onClick={() => setPaint('activity')}
              >
                Activity
              </button>
              <button
                type="button"
                aria-pressed={paint === 'difference'}
                onClick={() => setPaint('difference')}
              >
                Difference from the run without the changes
              </button>
            </div>
          </div>
          {mapError && <p className="lab-note error">{mapError}</p>}
          {!map && !mapError && <p className="lab-empty-line">Drawing the brain…</p>}
          {map && map.circuit === info.circuit && (
            <BrainMap
              map={map}
              chosen={chosen}
              chosenAs="ink"
              values={values}
              marks={marks}
              pulses={pulses}
              onChoose={(part) => setChosen(part)}
              label={`Live map of ${map.title}`}
              marksNote={
                <>
                  <span className="live-key-switched" aria-hidden /> switched by hand now (a slash
                  when silenced, dashes when scaled, a second ring when activated).{' '}
                  <span className="live-key-drive" aria-hidden /> driven.{' '}
                  <span className="live-key-chosen" aria-hidden /> the part open beside the map.
                </>
              }
            />
          )}
          <p className="live-caption">
            {map?.layout === 'measured positions'
              ? 'Nodes sit at the positions the file records.'
              : 'The stage is a drawing of the wiring, not anatomy.'}{' '}
            {neuronLevel
              ? 'Each node is a neuron and shows its cell type’s mean on its side.'
              : map?.level === 'class'
                ? 'Each node is a class on one side and shows the mean of its neurons there.'
                : ''}{' '}
            Structure and signs come from the circuit’s labels. Dynamics, drive and switches are
            engineered.
          </p>
        </section>

        <aside className="live-side" aria-label="Switches">
          <FindPart run={run} onChoose={setChosen} />
          {chosen && partIndex.has(chosen) ? (
            <PartCard
              key={chosen}
              run={run}
              part={chosen}
              pinned={pinned.includes(chosen)}
              onPin={(on) => {
                setPinned((p) => (on ? [...p, chosen] : p.filter((x) => x !== chosen)));
                setHidden((h) => h.filter((x) => x !== chosen));
              }}
              onClose={() => setChosen(null)}
            />
          ) : (
            <p className="live-hint">
              Choose a part on the map, or find it by name, to switch it off or on.
            </p>
          )}
          {run.notice && (
            <p className="lab-note error live-notice" role="alert">
              {run.notice}{' '}
              <button type="button" className="text-button" onClick={() => run.dismiss()}>
                Dismiss
              </button>
            </p>
          )}
          <SwitchedNow run={run} limits={limits} />
          <SetChooser
            circuit={info.circuit}
            label="Silence a set"
            onChoose={(parts, name) => {
              const switches = parts
                .filter((p) => partIndex.has(p) && !switchedNow.has(p))
                .map((cell_type): LiveSwitch => ({action: 'silence', cell_type}));
              if (!switches.length) return `Every part of ${name} is switched already.`;
              const problem = run.queue(switches);
              return problem
                ? `${name} cannot be silenced as a group. ${problem}`
                : `${name} is silenced from the next step: ${switches.length} ${switches.length === 1 ? 'part' : 'parts'}.`;
            }}
          />
        </aside>
      </div>

      <section className="live-traces" aria-labelledby="live-traces-title">
        <div className="live-section-head">
          <div>
            <p className="lab-kicker">Over time</p>
            <h2 className="lab-title" id="live-traces-title">
              What it does as it runs
            </h2>
          </div>
          <div className="live-trace-tools">
            <label className="lab-field inline">
              <span className="lab-field-label">Window</span>
              <select value={windowMs} onChange={(e) => setWindowMs(Number(e.target.value))}>
                {WINDOWS.map((w) => (
                  <option key={w} value={w}>
                    {w ? msWords(w) : 'The whole run'}
                  </option>
                ))}
              </select>
            </label>
            {look !== null && (
              <button type="button" className="secondary-button" onClick={() => setLook(null)}>
                Back to now
              </button>
            )}
            <button
              type="button"
              className="text-button"
              onClick={() =>
                setSaid(
                  readingsSentence(
                    run.playhead,
                    rows.map((r) => {
                      const i = partIndex.get(r.name)!;
                      return {
                        name: r.name,
                        with: run.history.mean(1, i, run.playhead),
                        without: run.history.mean(0, i, run.playhead),
                      };
                    }),
                  ),
                )
              }
            >
              Say the newest readings
            </button>
          </div>
        </div>
        <p className="lab-legend live-legend" aria-hidden>
          <span className="legend-item">
            <span className="key-quiet" /> without the changes
          </span>
          <span className="legend-item">
            <span className="key-ink" /> with the changes
          </span>
          <span className="legend-item">
            <span className="key-switch" /> a switch
          </span>
        </p>
        {run.attachedAt > 0 && (
          <p className="live-hint">
            Readings before {msWords(run.attachedAt)} were in the page that was closed. Saving keeps
            the whole run.
          </p>
        )}
        {rows.length ? (
          <LiveTraces
            run={run}
            rows={rows}
            windowMs={windowMs}
            look={look}
            setLook={setLook}
            onPin={(name, on) =>
              setPinned((p) =>
                on ? [...p.filter((x) => x !== name), name] : p.filter((x) => x !== name),
              )
            }
            onDrop={(name) => {
              setPinned((p) => p.filter((x) => x !== name));
              setHidden((h) => [...h, name]);
            }}
          />
        ) : (
          <p className="lab-empty-line">
            Nothing is drawn yet. Switch a part, or keep one drawn from its card.
          </p>
        )}
        <p className="live-caption">
          Mean activity of each part, {run.info.units}, one sample every {msWords(run.every)}. Each
          row has its own scale with its top value at its left. Drag a row or use the arrow keys to
          look back.
        </p>
      </section>

      <div className="live-bottom">
        <section className="live-log" aria-labelledby="live-log-title">
          <p className="lab-kicker">The log</p>
          <h2 className="lab-title" id="live-log-title">
            Every switch
          </h2>
          <Log run={run} />
        </section>
        <section className="live-keep" aria-labelledby="live-keep-title">
          <p className="lab-kicker">Keep it</p>
          <h2 className="lab-title" id="live-keep-title">
            Save or repeat this run
          </h2>
          <p className="live-hint">
            {plan
              ? `Saving reruns it from rest as an open-loop trace of ${msWords(run.now)}, the same numbers this page drew, keeping ${plan.measure.length ? `${plan.parts} chosen parts (kept, switched, driven and those that moved most)` : `every part (${plan.parts.toLocaleString('en-GB')})`} with one sample every ${msWords(plan.every)}.`
              : 'Run it for a moment first. Nothing has happened yet.'}
          </p>
          <p className="live-keep-actions">
            <button
              type="button"
              className="primary-button"
              onClick={() => void save()}
              disabled={!plan || saveJob.sending || run.pending.length > 0}
            >
              Save this run <ArrowRight size={14} aria-hidden />
            </button>
            <button type="button" className="secondary-button" onClick={toOpenLoop}>
              Open as an experiment
            </button>
          </p>
          {run.pending.length > 0 && (
            <p className="live-hint">
              Switches wait for the next step. Run or step first, so they are in the saved run.
            </p>
          )}
          {saveJob.error && <p className="lab-note error">{saveJob.error}</p>}
          {saveJob.job && saveJob.job.status !== 'done' && (
            <JobProgress job={saveJob.job} cancel={cancelJob} />
          )}
          {saved && (
            <p className="lab-links">
              <a href={routeHash('reports', {id: saved})}>
                Saved. Open it in Reports <ArrowRight size={13} aria-hidden />
              </a>
            </p>
          )}
          <p className="live-hint">
            Open as an experiment carries the brain, its drive and every switch at its time into the
            Open loop page, watched over time, so the run can be repeated and changed there.
          </p>
        </section>
      </div>

      {typeof info.fitted_state?.text === 'string' && (
        <p className="lab-note fit-state">{info.fitted_state.text}</p>
      )}
      <Labels labels={info.labels} note="Results describe this simulation, not the animal." />
      <p className="live-other">
        This page runs any brain with no body. The walking fly’s own circuit, as it steers its body,
        is on the <a href={routeHash('circuit')}>Live circuit</a> page.
      </p>
      <p className="visually-hidden" aria-live="polite">
        {said}
      </p>
    </div>
  );
}

const currentRunOrNull = () => currentRun();
function currentPause() {
  currentRun()?.pause();
}

function settingsDiffer(a: LiveForm, b: LiveForm) {
  return (
    a.circuit === b.circuit &&
    (a.suggested !== b.suggested ||
      a.fitted !== b.fitted ||
      a.threshold !== b.threshold ||
      a.gain !== b.gain ||
      a.others !== b.others ||
      a.dynamics !== b.dynamics ||
      a.seed !== b.seed)
  );
}

// ---- The brain and its settings -------------------------------------------------------------------

function LiveSetup({
  circuits,
  circuitsError,
  form,
  setForm,
  circuit,
  onChoose,
  onApply,
  busy,
  dirty,
}: {
  circuits: Circuit[] | null;
  circuitsError: string;
  form: LiveForm;
  setForm: (f: LiveForm) => void;
  circuit: Circuit | undefined;
  onChoose: (name: string) => void;
  onApply: () => void;
  busy: boolean;
  dirty: boolean;
}) {
  const set = (change: Partial<LiveForm>) => setForm({...form, ...change});
  const brains = useMemo(
    () =>
      [...(circuits ?? [])].sort(
        (a, b) => Number(!!a.species) - Number(!!b.species) || a.name.localeCompare(b.name),
      ),
    [circuits],
  );
  return (
    <section className="live-setup" aria-label="The brain">
      <div className="live-setup-row">
        <label className="lab-field live-brain">
          <span className="lab-field-label">Brain</span>
          <select
            value={form.circuit}
            onChange={(e) => onChoose(e.target.value)}
            disabled={!circuits || busy}
          >
            {!circuits && <option value="">Reading the brains…</option>}
            {brains.map((c) => (
              <option key={c.name} value={c.name}>
                {circuitTitle(c)}
              </option>
            ))}
          </select>
        </label>
        <details className="live-settings">
          <summary>Model settings</summary>
          <div className="form-grid">
            <label className="lab-field">
              <span className="lab-field-label">Dynamics</span>
              <select
                value={form.dynamics}
                onChange={(e) => set({dynamics: e.target.value as LiveForm['dynamics']})}
              >
                <option value="">Default (rate)</option>
                <option value="rate">Rate</option>
                <option value="spiking">Spiking</option>
              </select>
            </label>
            <label className="lab-field">
              <span className="lab-field-label">Global gain</span>
              <input
                type="number"
                min={0}
                step={0.0005}
                placeholder="Default"
                value={form.gain}
                onChange={(e) => set({gain: e.target.value})}
              />
            </label>
            <label className="lab-field">
              <span className="lab-field-label">Synapse threshold</span>
              <input
                type="number"
                min={1}
                placeholder="Default"
                value={form.threshold}
                onChange={(e) => set({threshold: e.target.value})}
              />
            </label>
            <label className="lab-field">
              <span className="lab-field-label">Seed</span>
              <input
                type="number"
                min={0}
                value={form.seed}
                onChange={(e) => set({seed: Math.max(0, Math.floor(Number(e.target.value) || 0))})}
              />
            </label>
            <label className="lab-field wide">
              <span className="lab-field-label">Unsigned synapses</span>
              <select
                value={form.others}
                onChange={(e) => set({others: e.target.value as LiveForm['others']})}
              >
                <option value="">
                  {form.suggested && circuit?.suggested_parameters?.other_transmitters
                    ? `As suggested (${String(circuit.suggested_parameters.other_transmitters)})`
                    : 'Default (left out)'}
                </option>
                <option value="excluded">Left out</option>
                <option value="excitatory">Counted as excitatory (an assumption)</option>
              </select>
            </label>
          </div>
          {circuit?.fitted ? (
            <label className="check-row">
              <input
                type="checkbox"
                checked={form.fitted}
                onChange={(e) => set({fitted: e.target.checked})}
              />
              <span>
                <strong>Run it as fitted.</strong> Its fitted gains and output multipliers, in both
                runs. Fitted to targets, not measured.
              </span>
            </label>
          ) : circuit?.suggested_parameters ? (
            <label className="check-row">
              <input
                type="checkbox"
                checked={form.suggested}
                onChange={(e) => set({suggested: e.target.checked})}
              />
              <span>Start from the suggested parameters</span>
            </label>
          ) : null}
          {circuit && (
            <BrainNotes circuit={circuit} suggested={form.suggested} others={form.others} />
          )}
          <p className="lab-hint">
            Every setting here is engineered. Empty fields keep the circuit’s suggestion or the
            model’s default. A change starts the run again from rest.
          </p>
          <button
            type="button"
            className="secondary-button"
            onClick={onApply}
            disabled={busy || !form.circuit}
          >
            Start again with these settings
          </button>
        </details>
        {dirty && (
          <p className="live-dirty">
            The settings changed.{' '}
            <button type="button" className="text-button" onClick={onApply}>
              Start again with them
            </button>
          </p>
        )}
      </div>
      {circuitsError && <p className="lab-note error">{circuitsError}</p>}
    </section>
  );
}

// ---- What to try first ---------------------------------------------------------------------------

function Invitation({
  example,
  onRun,
  onShow,
}: {
  example: Example;
  onRun: () => void;
  onShow: (part: string) => void;
}) {
  return (
    <section className="live-invite" aria-label="What to try first">
      <p>
        <strong>Try this first.</strong>{' '}
        {example.driven ? `${capital(example.driven)} is driven at 0.5. ` : ''}Press Run, or Space.
        {example.silence
          ? ` Then choose ${example.silence} and silence it${example.watch.length ? `, and watch ${listWords(example.watch)}` : ''}.`
          : ' Then choose a part on the map and silence it.'}
      </p>
      <p className="live-invite-actions">
        <button type="button" className="primary-button" onClick={onRun}>
          <Play size={14} aria-hidden /> Run
        </button>
        {example.silence && (
          <button
            type="button"
            className="secondary-button"
            onClick={() => onShow(example.silence!)}
          >
            Show {example.silence}
          </button>
        )}
      </p>
    </section>
  );
}
const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const listWords = (xs: string[]) =>
  xs.length <= 1 ? (xs[0] ?? '') : `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}`;

// ---- Restart -----------------------------------------------------------------------------------------

function Restart({run}: {run: LiveRun}) {
  const [open, setOpen] = useState(false);
  const [problem, setProblem] = useState('');
  const again = async (keep: boolean) => {
    setOpen(false);
    setProblem((await run.restart(keep)) ?? '');
  };
  return (
    <div className="live-restart">
      <button
        type="button"
        className="secondary-button"
        aria-label="Start again"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <RotateCcw size={14} aria-hidden /> <span className="live-restart-word">Start again</span>
      </button>
      {open && (
        <div className="live-restart-menu" role="group" aria-label="Start again from rest">
          <button type="button" onClick={() => void again(true)}>
            <strong>Keeping the switches.</strong> What is switched and driven now holds from 0 ms.
          </button>
          <button type="button" onClick={() => void again(false)}>
            <strong>Clearing them.</strong> Back to the drive it started with and no changes.
          </button>
        </div>
      )}
      {problem && <p className="lab-note error">{problem}</p>}
    </div>
  );
}

// ---- Finding a part ----------------------------------------------------------------------------------

function FindPart({run, onChoose}: {run: LiveRun; onChoose: (part: string) => void}) {
  const [draft, setDraft] = useState('');
  const names = run.info.parts;
  const matches = useMemo(() => {
    const q = draft.trim().toLowerCase();
    if (!q) return [];
    return names
      .filter((p) => p.cell_type.toLowerCase().includes(q))
      .sort(
        (a, b) =>
          Number(!a.cell_type.toLowerCase().startsWith(q)) -
            Number(!b.cell_type.toLowerCase().startsWith(q)) ||
          a.cell_type.localeCompare(b.cell_type),
      )
      .slice(0, 8);
  }, [draft, names]);
  const pick = (name: string) => {
    onChoose(name);
    setDraft('');
  };
  return (
    <div className="live-find">
      <label className="lab-field">
        <span className="lab-field-label">
          Find a part, {names.length.toLocaleString('en-GB')} in all
        </span>
        <input
          value={draft}
          placeholder="Name of a part"
          autoComplete="off"
          spellCheck={false}
          role="combobox"
          aria-expanded={matches.length > 0}
          aria-controls="live-find-list"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && matches.length) {
              e.preventDefault();
              pick(matches[0].cell_type);
            } else if (e.key === 'Escape') setDraft('');
          }}
        />
      </label>
      {matches.length > 0 && (
        <ul className="live-find-list" id="live-find-list" aria-label="Matching parts">
          {matches.map((p) => (
            <li key={p.cell_type}>
              <button type="button" onClick={() => pick(p.cell_type)}>
                <span>{p.cell_type}</span>
                <small>
                  {p.super_class || 'no super class'} · {p.neurons.toLocaleString('en-GB')}
                </small>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ---- One part, close up, with what can be done to it --------------------------------------------------

function PartCard({
  run,
  part,
  pinned,
  onPin,
  onClose,
}: {
  run: LiveRun;
  part: string;
  pinned: boolean;
  onPin: (on: boolean) => void;
  onClose: () => void;
}) {
  const info = run.info.parts.find((p) => p.cell_type === part)!;
  const index = run.info.parts.indexOf(info);
  const spiking = run.spiking;
  const [mode, setMode] = useState<Mode>('silence');
  const [side, setSide] = useState<Side>('both');
  const [value, setValue] = useState<number>(0.5);
  const sides = SIDES.filter((s) => s === 'both' || (s === 'left' ? info.left : info.right) > 0);
  const held = run.inForce.interventions.filter((m) => m.cell_type === part);
  const driven = run.inForce.drive.filter((d) => d.cell_type === part);
  const waiting = run.pending.filter((p) => p.cell_type === part);
  const [drive, setDrive] = useState<number>(driven[0]?.value ?? 0.5);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  const now = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const timer = setInterval(() => {
      if (!now.current) return;
      const b = run.history.mean(0, index, run.playhead);
      const v = run.history.mean(1, index, run.playhead);
      now.current.textContent = `${num(v)} now, ${num(b)} without the changes`;
    }, 250);
    return () => clearInterval(timer);
  }, [run, index]);
  const chooseMode = (m: Mode) => {
    setMode(m);
    setValue(m === 'scale' ? 0.5 : spiking ? 80 : 0.8);
  };
  const act = () => {
    const s: LiveSwitch = {
      action: mode,
      cell_type: part,
      side,
      ...(mode === 'silence' ? {} : {value}),
    };
    run.queue([s]);
  };
  const already = held.some(
    (m) =>
      m.mode === mode &&
      (mode === 'silence' || m.value === value) &&
      (m.side === side || m.side === 'both' || !info.sided),
  );
  const valueOk =
    mode === 'silence' ||
    (mode === 'scale'
      ? value >= 0 && value <= 2
      : spiking
        ? value > 0 && value <= 500
        : value > 0 && value <= 1);
  const verb =
    mode === 'silence'
      ? `Silence ${part}`
      : mode === 'scale'
        ? `Scale ${part} ×${value}`
        : `Activate ${part} at ${value}${spiking ? ' Hz' : ''}`;
  return (
    <section className="live-card" aria-labelledby="live-card-title">
      <button
        type="button"
        className="icon-button live-card-close"
        aria-label="Close"
        onClick={onClose}
      >
        <X size={14} aria-hidden />
      </button>
      <p className="lab-kicker">
        {info.super_class ? groupLabel(info.super_class, 'super class') : 'Part'} ·{' '}
        {info.neurons.toLocaleString('en-GB')} {info.neurons === 1 ? 'neuron' : 'neurons'}
        {info.sided ? ` · ${info.left} left, ${info.right} right` : ''}
      </p>
      <h3 className="live-card-title" id="live-card-title" tabIndex={-1} ref={heading}>
        {part}
      </h3>
      <p className="live-card-now">
        <span ref={now} />
      </p>
      {(held.length > 0 || driven.length > 0 || waiting.length > 0) && (
        <ul className="live-card-held">
          {held.map((m, i) => (
            <li key={`m${i}`}>
              <span className="live-chip-dot" aria-hidden />
              {itemWords(m, spiking)}
              {m.side === 'both' ? '' : ` on the ${m.side}`}
              <button
                type="button"
                className="text-button"
                onClick={() =>
                  run.queue([{action: 'release', cell_type: part, side: m.side as Side}])
                }
              >
                Release
              </button>
            </li>
          ))}
          {driven.map((d, i) => (
            <li key={`d${i}`}>
              {itemWords(d, spiking)}
              {d.side === 'both' ? '' : ` on the ${d.side}`}
              <button
                type="button"
                className="text-button"
                onClick={() =>
                  run.queue([{action: 'stop-drive', cell_type: part, side: d.side as Side}])
                }
              >
                Stop driving
              </button>
            </li>
          ))}
          {waiting.map((w, i) => (
            <li key={`w${i}`} className="waiting">
              {switchText(w, spiking)}, waits for the next step
              <button type="button" className="text-button" onClick={() => run.unqueue(w)}>
                Undo
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="segmented live-modes" role="group" aria-label="What to do">
        {(['silence', 'scale', 'activate'] as Mode[]).map((m) => (
          <button key={m} type="button" aria-pressed={mode === m} onClick={() => chooseMode(m)}>
            {ACTION_WORDS[m]}
          </button>
        ))}
      </div>
      <div className="live-card-row">
        {mode !== 'silence' && (
          <label className="lab-field">
            <span className="lab-field-label">
              {mode === 'scale' ? 'Factor, 0 to 2' : spiking ? 'Rate, Hz' : 'Rate, 0 to 1'}
            </span>
            <input
              type="number"
              min={0}
              max={mode === 'scale' ? 2 : spiking ? 500 : 1}
              step={mode === 'scale' ? 0.1 : spiking ? 10 : 0.05}
              value={Number.isFinite(value) ? value : ''}
              aria-invalid={!valueOk || undefined}
              onChange={(e) => setValue(e.target.value === '' ? NaN : Number(e.target.value))}
            />
          </label>
        )}
        {sides.length > 1 && (
          <div className="segmented live-sides" role="group" aria-label="Side">
            {sides.map((s) => (
              <button key={s} type="button" aria-pressed={side === s} onClick={() => setSide(s)}>
                {s === 'both' ? 'Both sides' : s === 'left' ? 'Left' : 'Right'}
              </button>
            ))}
          </div>
        )}
      </div>
      <button
        type="button"
        className="primary-button live-act"
        disabled={!valueOk || already}
        onClick={act}
      >
        {already
          ? `Already ${itemWords({mode, value}, spiking)}`
          : `${verb}${side === 'both' ? '' : ` on the ${side}`}`}
      </button>
      <div className="live-drive">
        <label className="lab-field">
          <span className="lab-field-label">
            Drive, {drive.toFixed(2)}
            {driven.length ? ` (now ${driven.map((d) => d.value).join(' and ')})` : ''}
          </span>
          <input
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={drive}
            onChange={(e) => setDrive(Number(e.target.value))}
          />
        </label>
        <button
          type="button"
          className="secondary-button"
          onClick={() => run.queue([{action: 'drive', cell_type: part, side, value: drive}])}
        >
          Drive it at {drive.toFixed(2)}
        </button>
      </div>
      <p className="live-card-links">
        <button
          type="button"
          className="text-button"
          aria-pressed={pinned}
          onClick={() => onPin(!pinned)}
        >
          {pinned ? 'Stop keeping it drawn' : 'Keep it drawn below'}
        </button>
        <a href={routeHash('parts', {circuit: run.info.circuit, part})}>
          See it on the Parts page <ArrowRight size={12} aria-hidden />
        </a>
      </p>
      <p className="live-hint">
        A switch applies from the step after it is made and never resets the brain. The drive is a
        sensor-style input from 0 to 1. Silence, scale and activate are engineered stand-ins for
        what an experiment would do.
      </p>
    </section>
  );
}

// ---- What is switched now ------------------------------------------------------------------------

function SwitchedNow({run, limits}: {run: LiveRun; limits: {switches: number; atOnce: number}}) {
  const spiking = run.spiking;
  const items = run.inForce.interventions;
  const drive = run.inForce.drive;
  const release = (m: LiveItem, drives: boolean) =>
    run.queue([
      {action: drives ? 'stop-drive' : 'release', cell_type: m.cell_type, side: m.side as Side},
    ]);
  return (
    <section className="live-now" aria-labelledby="live-now-title">
      <h3 className="live-now-title" id="live-now-title">
        What is switched now
      </h3>
      {!items.length && !run.pending.length ? (
        <p className="live-hint">Nothing is switched. Every part runs as the wiring has it.</p>
      ) : (
        <ul className="live-chips" aria-label="Switched now">
          {items.map((m, i) => (
            <li key={`${m.cell_type}-${m.side}-${i}`} className="live-chip switched">
              <span className="live-chip-dot" aria-hidden />
              <span>
                {target(m)} {itemWords(m, spiking)}
              </span>
              <button
                type="button"
                className="icon-button"
                aria-label={`Release ${target(m)}`}
                onClick={() => release(m, false)}
              >
                <X size={12} aria-hidden />
              </button>
            </li>
          ))}
          {run.pending.map((p, i) => (
            <li key={`p${i}`} className="live-chip waiting">
              <span>{switchText(p, spiking)}</span>
              <small>waits for the next step</small>
              <button
                type="button"
                className="icon-button"
                aria-label={`Undo ${switchText(p, spiking)}`}
                onClick={() => run.unqueue(p)}
              >
                <X size={12} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      {items.length > 1 && (
        <button
          type="button"
          className="text-button"
          onClick={() =>
            run.queue(
              items.map((m) => ({action: 'release', cell_type: m.cell_type, side: m.side as Side})),
            )
          }
        >
          Release them all
        </button>
      )}
      <h3 className="live-now-title">Driven</h3>
      {drive.length ? (
        <ul className="live-chips" aria-label="Driven now">
          {drive.map((d, i) => (
            <li key={`${d.cell_type}-${d.side}-${i}`} className="live-chip driven">
              <span className="live-chip-wedge" aria-hidden />
              <span>
                {target(d)} at {d.value}
              </span>
              <button
                type="button"
                className="icon-button"
                aria-label={`Stop driving ${target(d)}`}
                onClick={() => release(d, true)}
              >
                <X size={12} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="live-hint">
          Nothing is driven, so the brain stays at rest. Drive a part from its card.
        </p>
      )}
      <p className="live-count">
        {items.length} of {limits.atOnce} changes at once · {run.events.length} of {limits.switches}{' '}
        switches used
      </p>
    </section>
  );
}
const target = (m: {cell_type: string; side: string}) =>
  m.side === 'both' ? m.cell_type : `${m.cell_type} (${m.side})`;

// ---- The log ------------------------------------------------------------------------------------

function Log({run}: {run: LiveRun}): ReactNode {
  const spiking = run.spiking;
  if (!run.events.length && !run.pending.length)
    return <p className="live-hint">No switch yet. Each one is written here with its time.</p>;
  return (
    <ol className="live-log-list" reversed>
      {run.pending.map((p, i) => (
        <li key={`p${i}`} className="waiting">
          <span className="live-log-time">next step</span>
          <span className="live-log-what">{switchText(p, spiking)}</span>
        </li>
      ))}
      {[...run.events].reverse().map((e) => (
        <li key={e.event}>
          <span className="live-log-time">{msWords(e.at_ms)}</span>
          <span className="live-log-what">
            {e.text}
            {e.effect && <small>{e.effect}</small>}
          </span>
        </li>
      ))}
    </ol>
  );
}
