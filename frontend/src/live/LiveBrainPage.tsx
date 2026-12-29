import {useEffect, useMemo, useRef, useState, type ReactNode} from 'react';
import {createPortal} from 'react-dom';
import {ArrowRight, Pause, Play, RotateCcw, StepForward, X} from 'lucide-react';
import type {CellTypePage, LiveEvent, LiveSwitch, PartsMap} from '../api.gen';
import type {Job} from '../types';
import {request} from '../api';
import {routeHash} from '../route';
import {saveDraft} from '../localDrafts';
import {OPEN_LOOP_DRAFT, openLoopRequest} from '../lab/openloop';
import {traceRequest, numberPair} from '../lab/trace';
import {JobProgress, Labels, circuitTitle, useCircuits, type Circuit} from '../lab/parts';
import {BrainNotes} from '../lab/formparts';
import {useExperiment} from '../lab/useExperiment';
import {num} from '../lab/lab';
import {BrainMap} from '../parts/BrainMap';
import {liveMapValues, type MapScale} from '../parts/brainmap';
import {groupLabel, mapQuery, setLabel, setParts} from '../parts/parts';
import {partsLine} from '../parts/highlight';
import {useHighlight, useSets} from '../parts/useHighlight';
import {useJson} from '../parts/useJson';
import {useMedia} from '../useShell';
import {
  ACTION_WORDS,
  LIVE_FORM,
  drivenSentence,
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
  waitingWords,
  type Example,
  type Held,
  type LiveForm,
  type Mode,
  type Paint,
  type Side,
  wholeMs,
} from './livebrain';
import {
  attachRun,
  currentRun,
  runAgain,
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
// in words. Everything shown follows the time shown: a switch made is waiting until the time shown
// reaches it. Red marks what is switched by hand now, and nothing else.

const WINDOWS = [250, 500, 1000, 2500, 0];
const SIDES: Side[] = ['both', 'left', 'right'];
const MAX_ROWS = 12;
const NARROW = '(max-width: 820px)';
const isManipulation = (e: {action: string}) => !['drive', 'stop-drive'].includes(e.action);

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
  const narrow = useMedia(NARROW);
  const [form, setForm] = useState<LiveForm>(() => run?.form ?? storedRun()?.form ?? LIVE_FORM);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState('');
  const [switching, setSwitching] = useState<string | null>(null); // a brain chosen while a run has gone on
  const [example, setExample] = useState<Example | null>(null);
  const [againError, setAgainError] = useState('');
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
  const again = async () => {
    if (!run) return;
    setAgainError('');
    const r = await runAgain(run);
    if ('error' in r) setAgainError(r.error);
  };

  // The first brain: the run this tab already has, the one before a reload, the one asked for, or
  // the fly's DNa02 circuit.
  const first = useRef(false);
  useEffect(() => {
    if (first.current || !circuits?.length) return;
    first.current = true;
    if (run && (!focusCircuit || run.info.circuit === focusCircuit)) {
      setForm(run.form);
      setExample(exampleFor(circuits.find((c) => c.name === run.info.circuit)));
      if (run.live) void run.check();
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
  useEffect(() => () => currentRun()?.pause(), []);

  // ---- The map and what it paints

  const mapUrl = run ? `/api/parts/map?${mapQuery(run.info.circuit, 'auto')}` : null;
  const {data: map, error: mapError} = useJson<PartsMap>(mapUrl);
  const readers = useMemo(
    () =>
      map && run && map.circuit === run.info.circuit ? mapReaders(map.nodes, run.info.parts) : null,
    [map, run],
  );
  const [paint, setPaint] = useState<Paint>('activity');
  const [autoDiff, setAutoDiff] = useState<{key: string; showing: boolean} | null>(null);
  const [top, setTop] = useState<number | null>(null);
  const units = run?.spiking ? 'activity, firing rate ÷ rate scale' : 'activity, a rate';
  const shownInForce = run?.inForce ?? {interventions: [], drive: []};
  const anySwitched = shownInForce.interventions.length > 0;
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
    for (const item of [...shownInForce.interventions, ...shownInForce.drive]) {
      const i = run?.info.parts.findIndex((p) => p.cell_type === item.cell_type) ?? -1;
      if (i >= 0) fixed.add(i);
    }
    fixedKeys.current = new Set(
      (readers ?? [])
        .filter((r) => r.members.length && r.members.every((m) => fixed.has(m.index)))
        .map((r) => r.key),
    );
  }, [readers, run, shownInForce]);

  // The first switch of a run that changes a part shows the difference, once, with a way back.
  const runKey = run ? `${run.id}:${run.epoch}` : '';
  const firstChange = run?.shownEvents.some(isManipulation) ?? false;
  useEffect(() => {
    if (!run || !firstChange || autoDiff?.key === runKey) return;
    setAutoDiff({key: runKey, showing: true});
    setPaint('difference');
  }, [firstChange, runKey]); // eslint-disable-line react-hooks/exhaustive-deps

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
      const text = wholeMs(run.playhead).toLocaleString('en-GB');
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

  // Space runs and pauses from anywhere on the page, except a text field or a control that owns Space
  // (and the map when it opens the part it is on), and never scrolls.
  useEffect(() => {
    const keydown = (e: KeyboardEvent) => {
      if (e.code !== 'Space' || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
      const t = e.target as HTMLElement | null;
      if (
        t instanceof HTMLInputElement ||
        t instanceof HTMLSelectElement ||
        t instanceof HTMLButtonElement ||
        t instanceof HTMLTextAreaElement ||
        t instanceof HTMLAnchorElement ||
        t?.isContentEditable ||
        t?.closest('[role="button"], [role="dialog"], summary')
      )
        return;
      const r = currentRun();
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
  const [allRows, setAllRows] = useState(false);
  const stage = useRef<HTMLElement>(null);
  useEffect(() => {
    setChosen(null);
    setPinned([]);
    setHidden([]);
  }, [run?.info.circuit]);
  const partIndex = useMemo(
    () => new Map((run?.info.parts ?? []).map((p, i) => [p.cell_type, i])),
    [run?.info.parts],
  );
  const switchedNow = useMemo(
    () => new Set(shownInForce.interventions.map((m) => m.cell_type)),
    [shownInForce],
  );
  const drivenNow = useMemo(
    () => new Set(shownInForce.drive.map((d) => d.cell_type)),
    [shownInForce],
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
  // A part switched by hand always has a row while it is in force. Kept parts fill the rest of the
  // room, then those that moved most and those worth watching.
  const {rows, notDrawn} = useMemo(() => {
    const out: TraceRow[] = [];
    const room = allRows ? Infinity : MAX_ROWS;
    const add = (name: string, flag: string, force = false) => {
      if (!partIndex.has(name) || out.some((r) => r.name === name)) return;
      if (!force && out.length >= room) return;
      if (!force && hidden.includes(name) && !pinned.includes(name)) return;
      out.push({name, flag, switched: switchedNow.has(name), pinned: pinned.includes(name)});
    };
    for (const p of switchedNow) add(p, 'switched', true);
    for (const p of pinned) add(p, 'kept');
    for (const p of movers) if (out.length < Math.min(room, 8)) add(p, 'moved most');
    for (const p of watch) if (out.length < Math.min(room, 8)) add(p, 'worth watching');
    const missing = pinned.filter((p) => !out.some((r) => r.name === p));
    return {rows: out, notDrawn: missing};
  }, [pinned, hidden, switchedNow, movers, watch, partIndex, allRows]);
  const [windowMs, setWindowMs] = useState(500);
  const [look, setLook] = useState<number | null>(null);
  useEffect(() => setLook(null), [runKey]); // a start again returns the traces to now

  // ---- What the reader hears

  const [said, setSaid] = useState('');
  const heard = useRef(0);
  const shownCount = run?.shownEvents.length ?? 0;
  useEffect(() => {
    if (!run) return;
    if (shownCount > heard.current) {
      const e = run.shownEvents[shownCount - 1];
      setSaid(`At ${msWords(e.at_ms)}, ${e.text}.${e.effect ? ` ${e.effect}` : ''}`);
    }
    heard.current = shownCount;
  }, [run, shownCount]);

  const openChosen = (part: string, fromList: boolean) => {
    setChosen(part);
    if (fromList && narrow) stage.current?.scrollIntoView({block: 'start', behavior: 'smooth'});
  };

  if (!run) {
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
            <p className="live-empty-title">
              Starting {circuit ? circuitTitle(circuit) : 'the brain'}…
            </p>
          ) : startError ? (
            <>
              <p className="live-empty-title">This brain does not run as it is.</p>
              <p className="lab-note error">{startError}</p>
              <p>Change a setting above, then start it again.</p>
            </>
          ) : (
            <p className="live-empty-title">Choose a brain to run it live.</p>
          )}
        </section>
      </div>
    );
  }

  // ---- A run, live or kept as the record of what was seen

  const info = run.info;
  const limits = run.limits;
  const marks = marksOf(shownInForce);
  const atRest = run.now === 0 && !run.events.length && !run.pending.length;
  const running = run.status === 'running';
  const stopping = run.status === 'stopping';
  const record = !run.live;
  const limited = run.kept !== null && run.playPace < run.pace * 0.99;
  const dirty = settingsDiffer(form, run.form);
  const neuronLevel =
    map?.level === 'neuron' && info.parts.some((p) => Math.max(p.left, p.right) > 1);
  const target = switching ? circuits?.find((c) => c.name === switching) : undefined;

  // Saving: every part when it fits well, else the parts that matter (kept, switched, driven,
  // moved), at most 64.
  const chosenForSave = [
    ...pinned,
    ...rows.map((r) => r.name),
    ...run.events.map((e) => e.cell_type),
    ...run.start.drive.map((d) => d.cell_type),
    ...movers,
    ...watch,
  ].filter((n) => partIndex.has(n));
  const plan = savePlan(run.now, run.every, info.parts.length, chosenForSave);
  const draft = () =>
    openLoopForm(
      run.form,
      {drive: run.start.drive, interventions: run.start.interventions},
      run.events.filter((e) => !e.start),
      run.now,
      plan?.measure.length ? plan.measure : chosenForSave.slice(0, 64),
    );
  const save = async () => {
    if (record) {
      // The server no longer has the run: the same trace, built from what this page holds.
      if (!plan) return;
      const form = draft();
      await saveJob.submit(
        '/api/experiments/open-loop-trace',
        traceRequest(
          {...openLoopRequest(form), measure: plan.measure},
          form.switches,
          String(plan.every),
        ),
      );
      return;
    }
    await run.stopped();
    const now = savePlan(run.now, run.every, info.parts.length, chosenForSave);
    if (!now) return;
    await saveJob.submit(`/api/live/${run.id}/save`, {seq: run.seq, measure: now.measure});
  };
  const saved = saveJob.detail?.id ?? null;
  const toOpenLoop = () => {
    saveDraft(OPEN_LOOP_DRAFT, draft());
    location.hash = routeHash('openloop');
  };
  const chooseBrain = (name: string) => {
    if (name === run.info.circuit) return;
    if (run.live && run.now > 0) {
      run.pause();
      setSwitching(name);
    } else choose(name);
  };

  return (
    <div className="lab-page live-page" data-status={run.status}>
      <LiveSetup
        circuits={circuits}
        circuitsError={circuitsError}
        form={form}
        setForm={setForm}
        circuit={circuit}
        onChoose={chooseBrain}
        onApply={() => choose(form.circuit, form)}
        busy={starting}
        dirty={dirty}
      />
      {switching && (
        <div className="lab-note live-confirm" role="alert">
          <p>
            Choosing {target ? circuitTitle(target) : switching} ends this run, which is paused now.
            Save it first to keep it.
          </p>
          <p className="live-confirm-actions">
            <button type="button" className="secondary-button" onClick={() => choose(switching)}>
              End it and run the other brain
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
            disabled={record || run.status === 'limit' || stopping || !!run.replaying}
            aria-keyshortcuts="Space"
            aria-label={running ? 'Pause' : 'Run'}
          >
            {running || stopping ? <Pause size={15} aria-hidden /> : <Play size={15} aria-hidden />}
            <span className="live-play-word">
              {running ? 'Pause' : stopping ? 'Pausing' : 'Run'}
            </span>
          </button>
          <button
            type="button"
            className="secondary-button"
            aria-label="Step"
            onClick={() => void run.step()}
            disabled={record || run.status !== 'paused'}
          >
            <StepForward size={14} aria-hidden /> <span className="live-step-word">Step</span>
          </button>
          <Restart run={run} disabled={record} />
        </div>
        <div className="live-clock" aria-label="Time">
          <span className="live-time">
            <span ref={clock}>{wholeMs(run.playhead).toLocaleString('en-GB')}</span>
            <small> ms</small>
          </span>
          <span className="live-track" aria-hidden>
            <span ref={bar} />
          </span>
          <span className="live-left">
            <span ref={left}>{msWords(info.limit_ms - run.playhead)}</span>
            <span className="live-left-words"> left of {msWords(info.limit_ms)}</span>
          </span>
        </div>
        <label className="lab-field live-pace">
          <span className="lab-field-label">Pace</span>
          <select
            value={run.pace}
            onChange={(e) => run.setPace(Number(e.target.value))}
            disabled={record}
            aria-label="Pace, simulated ms a second"
          >
            {info.paces.map((p) => (
              <option key={p} value={p}>
                {narrow ? `${p} ms/s` : paceWords(p)}
              </option>
            ))}
          </select>
        </label>
        <div className="live-status">
          <p>
            <span className="live-dot" data-status={run.status} aria-hidden />
            {record
              ? 'Ended'
              : running
                ? 'Running'
                : stopping
                  ? 'Pausing'
                  : run.status === 'limit'
                    ? 'At its limit'
                    : 'Paused'}
            <span className="live-sep" aria-hidden>
              ·
            </span>
            {run.used} of {limits.switches} switches
          </p>
          <p className="live-plays">
            Plays at {paceWords(run.playPace)}
            {limited ? ', as fast as this brain goes here' : ''}
          </p>
        </div>
      </section>
      <p className="live-idle-rule">
        A paused run is kept while this page is open. Closed or left alone for 2 minutes it ends,
        and the page can run it again from what it drew.
      </p>

      {record && (
        <section className="live-record" aria-labelledby="live-record-title" role="alert">
          <p className="live-record-title" id="live-record-title">
            {run.status === 'elsewhere'
              ? 'Another tab is playing this run.'
              : run.status === 'lost'
                ? 'The app no longer has this run.'
                : 'This run has ended.'}
          </p>
          <p>
            {run.status === 'lost'
              ? 'The app does not know it, perhaps because it restarted.'
              : run.reason}{' '}
            What the page drew stays below as the record of what was seen, up to {msWords(run.now)}.
          </p>
          {run.replaying ? (
            <p role="status">
              Running it again, {msWords(run.replaying.done)} of {msWords(run.replaying.of)}.
            </p>
          ) : (
            <p className="live-record-actions">
              {run.status !== 'elsewhere' && (
                <button type="button" className="primary-button" onClick={() => void again()}>
                  Run it again from the start <ArrowRight size={14} aria-hidden />
                </button>
              )}
              <button type="button" className="secondary-button" onClick={toOpenLoop}>
                Open as an experiment
              </button>
              <button
                type="button"
                className="secondary-button"
                onClick={() => void save()}
                disabled={!plan || saveJob.sending}
              >
                Save it as a report
              </button>
              <button
                type="button"
                className="text-button"
                onClick={() => choose(run.form.circuit, run.form)}
              >
                Start a new run
              </button>
            </p>
          )}
          {againError && <p className="lab-note error">{againError}</p>}
          {run.status !== 'elsewhere' && (
            <p className="live-hint">
              Running it again makes a new run from rest with the same brain, settings, seed and
              switches, to the same time. The model is deterministic, so it gives the same numbers.
            </p>
          )}
        </section>
      )}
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
          The run reached {msWords(info.limit_ms)}, its limit. Nothing more can be switched. Save
          it, or start again from rest.
        </p>
      )}
      {atRest && example && (example.driven || example.silence) && !record && (
        <Invitation example={example} onRun={() => run.run()} onShow={(p) => openChosen(p, true)} />
      )}

      <div className="live-stage-row">
        <FindPart run={run} onChoose={(p) => openChosen(p, true)} />
        <section className="live-stage" aria-label="The brain" ref={stage}>
          <div className="live-stage-top">
            <div className="segmented" role="group" aria-label="What the map shows">
              <button
                type="button"
                aria-pressed={paint === 'activity'}
                onClick={() => {
                  setPaint('activity');
                  if (autoDiff) setAutoDiff({...autoDiff, showing: false});
                }}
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
          {autoDiff?.showing && autoDiff.key === runKey && paint === 'difference' && (
            <p className="live-auto">
              Showing the difference from the run without the changes, so the switch shows.{' '}
              <button
                type="button"
                className="text-button"
                onClick={() => {
                  setPaint('activity');
                  setAutoDiff({...autoDiff, showing: false});
                }}
              >
                Back to activity
              </button>
            </p>
          )}
          {mapError && <p className="lab-note error">{mapError}</p>}
          {!map && !mapError && <p className="lab-empty-line">Drawing the brain…</p>}
          {map && map.circuit === info.circuit && (
            <BrainMap
              map={map}
              chosen={chosen}
              chosenAs="ink"
              quietForward={running}
              minRadius={map.nodes.length > 300 ? 3.4 : 0}
              values={values}
              marks={marks}
              pulses={pulses}
              onChoose={(part) => openChosen(part, false)}
              label={`Live map of ${map.title}`}
              marksNote={
                <>
                  <span className="live-key-switched" aria-hidden /> switched by hand now (a slash
                  when silenced, dashes when scaled, a second ring when activated).{' '}
                  <span className="live-key-drive" aria-hidden /> driven.{' '}
                  <span className="live-key-chosen" aria-hidden /> the part open beside the map.
                </>
              }
              scaleNote={
                paint === 'difference' && !anySwitched
                  ? 'No difference yet. Nothing is switched, so both runs are the same.'
                  : undefined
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
            {paint === 'difference'
              ? 'Parts driven or switched by hand are left out of the scale and drawn at full depth. '
              : ''}
            Structure and signs come from the circuit’s labels. Dynamics, drive and switches are
            engineered.
          </p>
        </section>

        <aside className="live-side" aria-label="Switches">
          {chosen && partIndex.has(chosen) ? (
            <PartCard
              key={`${chosen}:${runKey}`}
              run={run}
              part={chosen}
              pinned={pinned.includes(chosen)}
              sheet={narrow}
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
          <SwitchedNow run={run} />
          <LiveSets run={run} />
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
            key={runKey}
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
        {(notDrawn.length > 0 || allRows) && (
          <p className="live-hint">
            {notDrawn.length > 0
              ? `${notDrawn.length} more kept ${notDrawn.length === 1 ? 'part is' : 'parts are'} not drawn (${partsLine(notDrawn)}), to keep the rows readable. `
              : ''}
            <button type="button" className="text-button" onClick={() => setAllRows((a) => !a)}>
              {allRows ? `Draw at most ${MAX_ROWS} rows` : 'Draw them all'}
            </button>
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
              ? `Saving ${running || stopping ? 'pauses the run, then ' : ''}reruns it from rest as an open-loop trace to the time it stops, ${msWords(run.now)} now, the same numbers this page drew, keeping ${plan.measure.length ? `${plan.parts} chosen parts (kept, switched, driven and those that moved most)` : `every part (${plan.parts.toLocaleString('en-GB')})`} with one sample every ${msWords(plan.every)}.`
              : 'Run it for a moment first. Nothing has happened yet.'}
          </p>
          <p className="live-keep-actions">
            <button
              type="button"
              className="primary-button"
              onClick={() => void save()}
              disabled={!plan || saveJob.sending || (!record && run.pending.length > 0)}
            >
              Save this run <ArrowRight size={14} aria-hidden />
            </button>
            <button type="button" className="secondary-button" onClick={toOpenLoop}>
              Open as an experiment
            </button>
          </p>
          {!record && run.pending.length > 0 && (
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
            Open as an experiment carries the brain, its start and every switch at its time into the
            Open loop page, watched over time. It measures up to 64 chosen parts (kept, switched,
            driven and those that moved most) at an interval Open loop chooses, so the run can be
            repeated and changed there.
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
        <strong>Try this first.</strong> {drivenSentence(example)} Press Run, or Space.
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
const listWords = (xs: string[]) =>
  xs.length <= 1 ? (xs[0] ?? '') : `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}`;

// ---- Restart -----------------------------------------------------------------------------------------

function Restart({run, disabled}: {run: LiveRun; disabled: boolean}) {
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
        disabled={disabled}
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
                  {p.super_class ? groupLabel(p.super_class) : 'No super class'} ·{' '}
                  {p.neurons.toLocaleString('en-GB')}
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
  sheet,
  onPin,
  onClose,
}: {
  run: LiveRun;
  part: string;
  pinned: boolean;
  sheet: boolean;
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
  const shown = run.inForce;
  const held = shown.interventions.filter((m) => m.cell_type === part);
  const driven = shown.drive.filter((d) => d.cell_type === part);
  const waiting = run.pending.filter((p) => p.cell_type === part);
  const scheduled = run.scheduled.filter((e) => e.cell_type === part);
  const [drive, setDrive] = useState<number>(driven[0]?.value ?? 0.5);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus({preventScroll: sheet}), [sheet]);
  const now = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const update = () => {
      if (!now.current) return;
      const b = run.history.mean(0, index, run.playhead);
      const v = run.history.mean(1, index, run.playhead);
      // Enough digits to show a small effect, as the traces of a saved run give them.
      const [bt, vt] = numberPair(b, v, num);
      now.current.textContent = `${vt} now, ${bt} without the changes`;
    };
    update();
    const timer = setInterval(update, 250);
    return () => clearInterval(timer);
  }, [run, index]);
  const chooseMode = (m: Mode) => {
    setMode(m);
    setValue(m === 'scale' ? 0.5 : spiking ? 80 : 0.8);
  };
  const unavailable = !run.live
    ? 'This run has ended, so nothing can be switched. Run it again from the start to go on.'
    : run.atLimit
      ? `The run is at its limit of ${msWords(run.info.limit_ms)}, so nothing more can be switched. Save it, or start again from rest.`
      : null;
  const act = () => {
    run.queue([{action: mode, cell_type: part, side, ...(mode === 'silence' ? {} : {value})}]);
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
  const refused = run.refusal?.part === part ? run.refusal.text : null;
  // On a narrow screen the card is a sheet over the lower part of the screen, outside the page's own
  // layers, so the map above it stays in view.
  const card = (
    <section
      className={`live-card${sheet ? ' sheet' : ''}`}
      aria-labelledby="live-card-title"
      role={sheet ? 'dialog' : undefined}
      aria-modal={sheet ? false : undefined}
    >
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
      {(held.length > 0 || driven.length > 0 || waiting.length > 0 || scheduled.length > 0) && (
        <ul className="live-card-held">
          {held.map((m, i) => (
            <li key={`m${i}`}>
              <span className="live-chip-dot" aria-hidden />
              {itemWords(m, spiking)}
              {m.side === 'both' ? '' : ` on the ${m.side}`}
              <button
                type="button"
                className="text-button"
                disabled={!!unavailable}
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
                disabled={!!unavailable}
                onClick={() =>
                  run.queue([{action: 'stop-drive', cell_type: part, side: d.side as Side}])
                }
              >
                Stop driving
              </button>
            </li>
          ))}
          {scheduled.map((e) => (
            <li key={`s${e.event}`} className="waiting">
              {waitingWords(e.text, e.at_ms)}, waiting for the time shown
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
      {refused && (
        <p className="lab-note error live-refused" role="alert">
          {refused}
        </p>
      )}
      {unavailable ? (
        <p className="lab-note live-unavailable">{unavailable}</p>
      ) : (
        <>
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
                  <button
                    key={s}
                    type="button"
                    aria-pressed={side === s}
                    onClick={() => setSide(s)}
                  >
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
        </>
      )}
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
        A switch lands when the time shown reaches the step after it is made, and never resets the
        brain. The drive is a sensor-style input from 0 to 1. Silence, scale and activate are
        engineered stand-ins for what an experiment would do.
      </p>
    </section>
  );
  return sheet
    ? createPortal(<div className="live-page live-sheet-layer">{card}</div>, document.body)
    : card;
}

// ---- What is switched now ------------------------------------------------------------------------

function SwitchedNow({run}: {run: LiveRun}) {
  const spiking = run.spiking;
  const shown = run.inForce;
  const items = shown.interventions;
  const drive = shown.drive;
  const limits = run.limits;
  const closed = !run.live || run.atLimit;
  const release = (m: Held, drives: boolean) =>
    run.queue([
      {action: drives ? 'stop-drive' : 'release', cell_type: m.cell_type, side: m.side as Side},
    ]);
  const scheduled = run.scheduled;
  const waitingCount = run.pending.length + scheduled.length;
  return (
    <section className="live-now" aria-labelledby="live-now-title">
      <h3 className="live-now-title" id="live-now-title">
        What is switched now
      </h3>
      {!items.length && !waitingCount ? (
        <p className="live-hint">Nothing is switched. Every part runs as the wiring has it.</p>
      ) : (
        <ul className="live-chips" aria-label="Switched now">
          {items.map((m, i) => (
            <li key={`${m.cell_type}-${m.side}-${i}`} className="live-chip switched">
              <span className="live-chip-dot" aria-hidden />
              <span>
                {target(m)} {itemWords(m, spiking)}
              </span>
              {!closed && (
                <button
                  type="button"
                  className="icon-button"
                  aria-label={`Release ${target(m)}`}
                  onClick={() => release(m, false)}
                >
                  <X size={12} aria-hidden />
                </button>
              )}
            </li>
          ))}
          {scheduled.map((e) => (
            <li key={`s${e.event}`} className="live-chip waiting">
              <span>{waitingWords(e.text, e.at_ms)}</span>
              <small>waiting</small>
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
      {run.refusal && (
        <p className="lab-note error live-refused" role="alert">
          {run.refusal.text}{' '}
          <button type="button" className="text-button" onClick={() => run.dismiss()}>
            Dismiss
          </button>
        </p>
      )}
      {items.length > 1 && !closed && (
        <button
          type="button"
          className="text-button"
          onClick={() =>
            run.queue(
              items.map((m) => ({
                action: 'release',
                cell_type: m.cell_type,
                side: m.side as Side,
              })),
            )
          }
        >
          Release them all ({items.length} switches)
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
              {!closed && (
                <button
                  type="button"
                  className="icon-button"
                  aria-label={`Stop driving ${target(d)}`}
                  onClick={() => release(d, true)}
                >
                  <X size={12} aria-hidden />
                </button>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="live-hint">
          Nothing is driven, so the brain stays at rest. Drive a part from its card.
        </p>
      )}
      <p className="live-count">
        {items.length} of {limits.atOnce} changes at once · {run.used} of {limits.switches} switches
        used
        {run.spent > run.used ? `, ${run.spent - run.used} more made` : ''}
      </p>
    </section>
  );
}
const target = (m: {cell_type: string; side: string}) =>
  m.side === 'both' ? m.cell_type : `${m.cell_type} (${m.side})`;

// ---- A set of parts at once, its cost said first ----------------------------------------------------

function LiveSets({run}: {run: LiveRun}) {
  const circuit = run.info.circuit;
  const highlight = useHighlight(circuit);
  const {sets} = useSets(circuit);
  const [choice, setChoice] = useState('');
  const [said, setSaid] = useState('');
  const known = new Set(run.info.parts.map((p) => p.cell_type));
  const switched = new Set(run.inForce.interventions.map((m) => m.cell_type));
  const options: {id: string; name: string; parts: string[]}[] = [];
  if (highlight.parts.length)
    options.push({id: 'highlight', name: 'The highlight', parts: [...highlight.parts]});
  for (const s of sets ?? []) options.push({id: s.id, name: setLabel(s), parts: setParts(s).parts});
  if (!options.length) return null;
  const picked = options.find((o) => o.id === choice);
  const parts = picked ? picked.parts.filter((p) => known.has(p) && !switched.has(p)) : [];
  const left = run.limits.switches - run.spent;
  const closed = !run.live || run.atLimit;
  const go = () => {
    if (!picked || !parts.length) return;
    const problem = run.queue(
      parts.map((cell_type): LiveSwitch => ({action: 'silence', cell_type})),
    );
    setSaid(
      problem
        ? `${picked.name} cannot be silenced as a group. ${problem}`
        : `${picked.name} is silenced from the next step, ${parts.length} ${parts.length === 1 ? 'part' : 'parts'}.`,
    );
  };
  return (
    <section className="live-sets" aria-label="A set at once">
      <label className="lab-field">
        <span className="lab-field-label">Silence a set</span>
        <select value={choice} onChange={(e) => setChoice(e.target.value)} disabled={closed}>
          <option value="">Choose a set or the highlight…</option>
          {options.map((o) => (
            <option key={o.id} value={o.id}>
              {o.name}
            </option>
          ))}
        </select>
      </label>
      {picked && (
        <>
          <p className="live-hint">
            {parts.length
              ? `Silencing ${partsLine(parts)} uses ${parts.length} of the ${left} ${left === 1 ? 'switch' : 'switches'} left, one for each part.`
              : `Every part of ${picked.name} is switched already, or not in this brain.`}
          </p>
          <button
            type="button"
            className="secondary-button"
            disabled={!parts.length || parts.length > left || closed}
            onClick={go}
          >
            Silence {parts.length} {parts.length === 1 ? 'part' : 'parts'}
          </button>
        </>
      )}
      {said && (
        <p className="live-hint" role="status">
          {said}
        </p>
      )}
    </section>
  );
}

// ---- The log ------------------------------------------------------------------------------------

function Log({run}: {run: LiveRun}): ReactNode {
  const spiking = run.spiking;
  const shown = run.shownEvents;
  const scheduled = run.scheduled;
  if (!shown.length && !scheduled.length && !run.pending.length)
    return <p className="live-hint">No switch yet. Each one is written here with its time.</p>;
  const line = (e: LiveEvent) => (
    <span className="live-log-what">
      {e.text}
      {e.start ? <small>Made before the first step, so it holds from 0 ms.</small> : null}
      {e.effect && <small>{e.effect}</small>}
    </span>
  );
  return (
    <ol className="live-log-list" reversed>
      {run.pending.map((p, i) => (
        <li key={`p${i}`} className="waiting">
          <span className="live-log-time">next step</span>
          <span className="live-log-what">{switchText(p, spiking)}</span>
        </li>
      ))}
      {[...scheduled].reverse().map((e) => (
        <li key={`s${e.event}`} className="waiting">
          <span className="live-log-time">{msWords(e.at_ms)}</span>
          <span className="live-log-what">
            {waitingWords(e.text, e.at_ms)}
            <small>Waiting for the time shown to reach it.</small>
          </span>
        </li>
      ))}
      {[...shown].reverse().map((e) => (
        <li key={e.event}>
          <span className="live-log-time">{msWords(e.at_ms)}</span>
          {line(e)}
        </li>
      ))}
    </ol>
  );
}
