import {useSyncExternalStore} from 'react';
import type {
  LiveAdvance,
  LiveAdvanceRequest,
  LiveEvent,
  LiveStartRequest,
  LiveState,
  LiveSwitch,
} from '../api.gen';
import {request} from '../api';
import {EMPTY, chosenParameters} from '../lab/openloop';
import {
  DEFAULT_PACE,
  LiveHistory,
  checkSwitches,
  chunkMs,
  decodeSamples,
  inForceAt,
  keptPace,
  leadMs,
  msWords,
  playPace,
  replayPlan,
  switchText,
  type Example,
  type InForce,
  type LiveForm,
} from './livebrain';

// One live run, kept outside React so that leaving the page and coming back finds it as it was. The
// page's animation frame calls tick(): it moves the time shown at the chosen pace and asks the server
// for the next small chunk a little before the time shown reaches the newest sample, so a switch made
// now lands soon after. Until the time shown reaches a switch, the page shows it as waiting: what is
// in force, the count and the log follow the time shown, never the server's time ahead of it. Nothing
// runs between frames, so a closed or hidden tab stops asking, and the server ends an idle run. When
// that happens the page keeps what it drew, and the run can be made again from it, number for number.

export type Status =
  | 'paused'
  | 'stopping' // pausing: the samples already fetched play out, then it stops
  | 'running'
  | 'limit'
  | 'ended' // the server ended it, with a reason
  | 'lost' // the server does not know it (it restarted)
  | 'elsewhere'; // another tab plays it

const STORE = 'digitalfly.live.session';
const KEEP_EVERY_MS = 30_000;
const KEEP_AFTER_LEAVING_MS = 10 * 60_000;
const RETRIES = [300, 900, 2000];

export class LiveRun {
  info: LiveState;
  form: LiveForm;
  id: string;
  seq: number;
  now: number; // the server's time: the end of the samples fetched
  start: InForce; // what holds from 0 ms
  events: LiveEvent[];
  pending: LiveSwitch[] = [];
  history: LiveHistory;
  status: Status = 'paused';
  reason = '';
  error = '';
  notice = '';
  // A switch the server refused, by part, said beside its control.
  refusal: {part: string; text: string} | null = null;
  pace = DEFAULT_PACE;
  kept: number | null = null;
  speed: LiveState['speed'];
  playhead: number;
  attachedAt: number;
  epoch = 0; // one more at each start again, so views of the old run let go of it
  pulses: {part: string; at: number}[] = [];
  version = 0;
  seen = performance.now();
  // Running it again from the page's record after the server lost it: how far it is.
  replaying: {done: number; of: number} | null = null;
  private snapshots: {from: number; inForce: InForce}[];
  private listeners = new Set<() => void>();
  private inflight = false;
  private roundTrip = 30;
  private failed: {body: LiveAdvanceRequest; tries: number; at: number} | null = null;
  private stepTo: number | null = null;
  private landed = 0; // events the time shown has reached
  private waiters: (() => void)[] = [];

  constructor(state: LiveState, form: LiveForm) {
    this.info = state;
    this.form = form;
    this.id = state.id;
    this.seq = state.seq;
    this.now = state.now_ms;
    this.start = state.initial;
    this.snapshots = [{from: state.now_ms, inForce: state.in_force}];
    this.events = [...state.events];
    this.landed = this.events.length;
    this.speed = state.speed;
    this.history = new LiveHistory(state.parts.length, state.record_every_ms, state.limit_ms);
    this.history.reset(state.now_ms);
    this.history.append(decodeSamples(state.samples));
    this.playhead = state.now_ms;
    this.attachedAt = state.now_ms;
    remember(this);
  }

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };
  getVersion = () => this.version;
  emit() {
    this.version++;
    for (const l of this.listeners) l();
  }
  get spiking() {
    return this.info.dynamics === 'spiking';
  }
  get every() {
    return this.info.record_every_ms;
  }
  get limits() {
    return {
      switches: Number(this.info.limits.switches ?? 64),
      atOnce: Number(this.info.limits.at_once ?? 32),
    };
  }
  get live() {
    return (
      this.status === 'paused' ||
      this.status === 'running' ||
      this.status === 'stopping' ||
      this.status === 'limit'
    );
  }
  get atLimit() {
    return this.now >= this.info.limit_ms;
  }
  // The pace the page really plays at: the chosen one, or a little under what the brain keeps here.
  get playPace() {
    return playPace(this.pace, this.kept);
  }

  // ---- What the page shows: the run at the time shown

  // What is in force at the time shown.
  get inForce(): InForce {
    return inForceAt(this.snapshots, this.playhead);
  }
  // The switches the time shown has reached, and those made but not reached yet.
  get shownEvents(): LiveEvent[] {
    return this.events.slice(0, this.landed);
  }
  get scheduled(): LiveEvent[] {
    return this.events.slice(this.landed);
  }
  // Timed switches used by the time shown (those made before the first step changed the start).
  get used(): number {
    return this.shownEvents.filter((e) => !e.start).length;
  }
  // Timed switches made, reached or not, which the limit of 64 counts.
  get spent(): number {
    return this.events.filter((e) => !e.start).length;
  }
  get lastSwitchAt(): number {
    const shown = this.shownEvents;
    return shown.length ? shown[shown.length - 1].at_ms : 0;
  }

  // ---- The clock

  tick(dtMs: number) {
    this.seen = performance.now();
    if (!this.live) return;
    const playing = this.status === 'running' || this.status === 'stopping' || this.stepTo !== null;
    if (playing) {
      const end = Math.min(this.history.last, this.stepTo ?? Infinity);
      this.playhead = Math.min(end, this.playhead + (dtMs / 1000) * this.playPace);
      if (this.stepTo !== null && this.playhead >= this.stepTo - 1e-9) this.stepTo = null;
    }
    // A switch lands when the time shown reaches it: then the ring, the count, the strip and the log
    // change together, with a ring on the map, once.
    let landed = false;
    while (this.landed < this.events.length && this.events[this.landed].at_ms <= this.playhead) {
      this.pulses = [
        ...this.pulses.filter((p) => performance.now() - p.at < 1500),
        {part: this.events[this.landed].cell_type, at: performance.now()},
      ];
      this.landed++;
      landed = true;
    }
    if (landed) this.emit();
    if (this.status === 'stopping') {
      if (!this.inflight && this.playhead >= this.history.last - 1e-9) this.settle('paused');
      return;
    }
    if (this.status !== 'running' || this.inflight) return;
    if (this.failed) {
      if (performance.now() >= this.failed.at) void this.send(this.failed.body, this.failed.tries);
      return;
    }
    const pace = this.playPace;
    const chunk = chunkMs(pace, this.every, this.info.max_chunk_ms);
    const lead = this.history.last - this.playhead;
    if (!this.atLimit && lead < leadMs(pace, chunk, this.roundTrip)) {
      void this.advance(chunk);
    } else if (this.atLimit && this.playhead >= this.history.last - 1e-9) {
      this.settle('limit');
    }
  }

  private settle(status: 'paused' | 'limit') {
    this.status = status;
    if (status === 'limit' && this.pending.length) {
      this.notice = `The run reached its limit of ${msWords(this.info.limit_ms)} before ${this.pending.map((p) => switchText(p, this.spiking)).join(' and ')} could be made, so ${this.pending.length === 1 ? 'it was' : 'they were'} dropped.`;
      this.pending = [];
    }
    const waiters = this.waiters;
    this.waiters = [];
    for (const w of waiters) w();
    this.emit();
  }

  // ---- Requests

  advance(steps: number) {
    const left = this.info.limit_ms - this.now;
    if (left <= 0) return Promise.resolve(false);
    const body: LiveAdvanceRequest = {
      seq: this.seq,
      steps: Math.min(steps, left),
      switches: this.pending,
    };
    return this.send(body, 0);
  }

  private async send(body: LiveAdvanceRequest, tries: number): Promise<boolean> {
    this.inflight = true;
    const started = performance.now();
    const r = await request<LiveAdvance>('POST', `/api/live/${this.id}/advance`, body);
    this.inflight = false;
    if (!this.live) return false;
    if (r.ok) {
      this.failed = null;
      return this.apply(r.data, body, performance.now() - started);
    }
    if (r.status === 0 || r.status >= 500 || (r.status === 409 && /still stepping/.test(r.error))) {
      if (tries < RETRIES.length) {
        this.failed = {body, tries: tries + 1, at: performance.now() + RETRIES[tries]};
        return false;
      }
      this.failed = {body, tries: 0, at: Infinity};
      this.error = `${r.error} The step was not taken twice.`;
      this.status = 'paused';
      this.emit();
      return false;
    }
    this.failed = null;
    if (r.status === 422) {
      // Nothing stepped. The switch refused is dropped and said beside its control; the others wait
      // for the next step. Without one to blame, every switch sent is dropped.
      const sent = body.switches ?? [];
      const index = (r.data as {switch?: number | null} | undefined)?.switch;
      const blamed = typeof index === 'number' && sent[index] ? [sent[index]] : sent;
      this.pending = this.pending.filter((p) => !blamed.includes(p));
      this.refusal = blamed.length
        ? {
            part: blamed[0].cell_type,
            text: `${switchText(blamed[0], this.spiking)} was not made. ${r.error}`,
          }
        : null;
      this.notice = blamed.length ? '' : r.error;
      if (this.status === 'stopping') this.settle('paused');
      this.emit();
      return false;
    }
    this.end(r.status === 410 ? 'ended' : r.status === 404 ? 'lost' : 'elsewhere', r.error);
    return false;
  }

  private apply(answer: LiveAdvance, body: LiveAdvanceRequest, wallMs: number): boolean {
    let decoded;
    try {
      decoded = decodeSamples(answer.samples);
    } catch (e) {
      this.end('lost', (e as Error).message);
      return false;
    }
    if (answer.seq !== body.seq + 1 || !this.history.append(decoded)) {
      this.end(
        'elsewhere',
        'The readings arrived out of step. Reload this run, or start a new one.',
      );
      return false;
    }
    const sent = new Set(body.switches ?? []);
    const from = this.now;
    this.seq = answer.seq;
    this.now = answer.now_ms;
    this.snapshots.push({from, inForce: answer.in_force});
    if (answer.events.some((e) => e.start)) {
      // Made before the first step: what holds from 0 ms changed, and the time shown is at 0.
      this.start = answer.in_force;
      this.snapshots = [{from: 0, inForce: answer.in_force}];
    }
    this.speed = answer.speed;
    // The server measures the brain's speed as it steps, so the most it takes at a time can change.
    this.info = {...this.info, max_chunk_ms: answer.max_chunk_ms};
    this.kept = keptPace(this.kept, body.steps, wallMs);
    this.roundTrip = this.roundTrip * 0.7 + Math.max(1, wallMs - answer.compute_ms) * 0.3;
    this.pending = this.pending.filter((p) => !sent.has(p));
    if (answer.events.length) this.events = [...this.events, ...answer.events];
    if (sent.size || this.error) {
      this.error = '';
      this.emit();
    }
    return true;
  }

  retry() {
    if (!this.failed) return;
    this.failed = {...this.failed, at: 0};
    this.error = '';
    this.status = 'running';
    this.emit();
  }

  run() {
    if (!this.live) return;
    if (this.failed) return this.retry(); // a step that failed is taken again before any other
    if (this.atLimit && this.playhead >= this.history.last - 1e-9) this.status = 'limit';
    else {
      this.status = 'running';
      this.notice = '';
    }
    this.emit();
  }

  // Pause: what was fetched plays out, then the run stops, so the time shown, the server's time and
  // what a save keeps are one number.
  pause() {
    if (this.status !== 'running') return;
    this.status = 'stopping';
    this.emit();
  }

  // Resolves once the run is paused (or at its limit, or ended).
  stopped(): Promise<void> {
    if (this.status === 'running') this.pause();
    if (this.status !== 'stopping') return Promise.resolve();
    return new Promise((resolve) => this.waiters.push(resolve));
  }

  // One step: about 10 ms (a whole number of the recording interval), shown at once.
  async step() {
    if (!this.live || this.status !== 'paused' || this.inflight) return;
    const size = Math.max(this.every, Math.round(10 / this.every) * this.every);
    if (this.history.last - this.playhead < 1e-9) {
      const ok = await this.advance(size);
      if (!ok) return;
    }
    this.stepTo = Math.min(this.history.last, this.playhead + size);
    if (this.atLimit && this.stepTo >= this.history.last) this.status = 'limit';
    this.emit();
  }

  async restart(keep: boolean): Promise<string | null> {
    if (!this.live || this.inflight) return 'Wait for the step being taken to finish.';
    await this.stopped();
    const r = await request<LiveState>('POST', `/api/live/${this.id}/restart`, {
      seq: this.seq,
      keep,
    });
    if (!r.ok) {
      if (r.status === 410 || r.status === 404)
        this.end(r.status === 410 ? 'ended' : 'lost', r.error);
      return r.error;
    }
    this.reset(r.data);
    this.emit();
    return null;
  }

  private reset(s: LiveState) {
    this.info = s;
    this.seq = s.seq;
    this.now = s.now_ms;
    this.start = s.initial;
    this.snapshots = [{from: 0, inForce: s.in_force}];
    this.events = [...s.events];
    this.pending = [];
    this.landed = this.events.length;
    this.history.reset(0);
    this.history.append(decodeSamples(s.samples));
    this.playhead = 0;
    this.attachedAt = 0;
    this.stepTo = null;
    this.failed = null;
    this.status = 'paused';
    this.error = '';
    this.notice = '';
    this.refusal = null;
    this.epoch++;
  }

  queue(more: LiveSwitch[]): string | null {
    if (!this.live) return null;
    if (this.atLimit) {
      this.notice = `The run is at its limit of ${msWords(this.info.limit_ms)}, so nothing more can be switched. Save it, or start again from rest.`;
      this.emit();
      return this.notice;
    }
    const sided = (name: string) => {
      const p = this.info.parts.find((x) => x.cell_type === name);
      return p ? p.sided : true;
    };
    // Checked against what will hold when the switch is made: the server's time, with every switch
    // already made, reached or not.
    const r = checkSwitches(
      inForceAt(this.snapshots, this.now),
      this.pending,
      more,
      this.spent,
      this.limits,
      sided,
    );
    this.refusal = null;
    if (r.problem) {
      this.refusal = {part: more[0]?.cell_type ?? '', text: r.problem};
      this.emit();
      return r.problem;
    }
    this.pending = r.pending;
    this.notice = '';
    this.emit();
    return null;
  }

  unqueue(s: LiveSwitch) {
    this.pending = this.pending.filter((p) => p !== s);
    this.emit();
  }

  setPace(pace: number) {
    this.pace = pace;
    this.emit();
  }

  dismiss() {
    this.notice = '';
    this.error = '';
    this.refusal = null;
    this.emit();
  }

  end(status: Exclude<Status, 'paused' | 'running' | 'stopping' | 'limit'>, reason: string) {
    this.status = status;
    this.reason = reason;
    this.failed = null;
    this.pending = [];
    // The record stays: the time shown runs out to what was fetched, so the page shows all it drew.
    this.playhead = this.history.last;
    this.landed = this.events.length;
    forget(this.id);
    const waiters = this.waiters;
    this.waiters = [];
    for (const w of waiters) w();
    this.emit();
  }

  async close() {
    if (this.live) await request('DELETE', `/api/live/${this.id}`);
    if (this.live) this.end('ended', 'This run was ended on this page.');
  }

  // Asks the server whether it still has the run (on the keepalive, and when the tab is shown again).
  async check(): Promise<void> {
    if (!this.live) return;
    const r = await request('POST', `/api/live/${this.id}/keep`, {});
    if (!r.ok && (r.status === 404 || r.status === 410))
      this.end(r.status === 410 ? 'ended' : 'lost', r.error);
  }

  async keep() {
    if (!this.live || performance.now() - this.seen > KEEP_AFTER_LEAVING_MS) return;
    if (this.status === 'running' && performance.now() - this.seen < 5000) return;
    await this.check();
  }
}

// ---- The run of this tab

let current: LiveRun | null = null;
const listeners = new Set<() => void>();
let generation = 0;
let keeper: ReturnType<typeof setInterval> | null = null;

export function currentRun() {
  return current;
}

export function setRun(run: LiveRun | null) {
  if (current && current !== run && current.live) void current.close();
  current = run;
  generation++;
  for (const l of listeners) l();
  if (run && !keeper) {
    keeper = setInterval(() => {
      void current?.keep();
    }, KEEP_EVERY_MS);
    // Coming back to the tab: say at once if the server no longer has the run.
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible') void current?.check();
    });
  }
}

export function useCurrentRun(): LiveRun | null {
  useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => generation,
  );
  const run = current;
  useSyncExternalStore(run ? run.subscribe : noop, run ? run.getVersion : zero);
  return run;
}
const noop = () => () => {};
const zero = () => 0;

function remember(run: LiveRun) {
  try {
    sessionStorage.setItem(STORE, JSON.stringify({id: run.id, form: run.form}));
  } catch {
    // a private window: the run lasts as long as the page
  }
}
function forget(id: string) {
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORE) ?? 'null');
    if (saved?.id === id) sessionStorage.removeItem(STORE);
  } catch {
    // nothing kept
  }
}

// The run this tab had before a reload, if the server still has it.
export function storedRun(): {id: string; form: LiveForm} | null {
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORE) ?? 'null');
    if (saved && typeof saved.id === 'string' && /^[0-9a-f]{16}$/.test(saved.id) && saved.form)
      return saved;
  } catch {
    // unreadable: start afresh
  }
  return null;
}

function startBody(form: LiveForm, start: InForce): LiveStartRequest {
  return {
    circuit: form.circuit,
    suggested: form.suggested,
    ...(form.fitted ? {fitted: true} : {}),
    parameters: chosenParameters({...EMPTY, ...form}),
    seed: form.seed,
    drive: start.drive.map((d) => ({
      cell_type: d.cell_type,
      side: d.side as 'both' | 'left' | 'right',
      value: d.value ?? 0,
    })),
    manipulations: start.interventions.map((m) => ({
      name: m.cell_type,
      side: m.side as 'both' | 'left' | 'right',
      mode: (m.mode ?? 'silence') as 'silence' | 'scale' | 'activate',
      ...(m.mode === 'silence' || m.value === null ? {} : {value: m.value}),
    })),
  };
}

export async function startRun(
  form: LiveForm,
  example: Example,
): Promise<{run: LiveRun} | {error: string}> {
  const start: InForce = {
    interventions: [],
    drive: example.drive.map((d) => ({...d, mode: null})),
  };
  const r = await request<LiveState>('POST', '/api/live', startBody(form, start));
  if (!r.ok) return {error: r.error};
  return {run: new LiveRun(r.data, form)};
}

export async function attachRun(
  id: string,
  form: LiveForm,
): Promise<{run: LiveRun} | {error: string; status: number}> {
  const r = await request<LiveState>('GET', `/api/live/${id}`);
  if (!r.ok) return {error: r.error, status: r.status};
  return {run: new LiveRun(r.data, form)};
}

// The run made again from what the page holds, after the server lost it: a new session from rest
// with the same brain, settings, seed and start, every timed switch at its time, to the same time.
// Runs are deterministic, so it gives the same numbers. Paused at the end, at the pace it had.
export async function runAgain(old: LiveRun): Promise<{run: LiveRun} | {error: string}> {
  const r = await request<LiveState>('POST', '/api/live', startBody(old.form, old.start));
  if (!r.ok) return {error: r.error};
  const run = new LiveRun(r.data, old.form);
  run.pace = old.pace;
  const timed = old.events.filter((e) => !e.start);
  const plan = replayPlan(timed, old.now, run.every, run.info.max_chunk_ms);
  const total = plan.reduce((a, p) => a + p.steps, 0);
  run.replaying = {done: 0, of: total};
  setRun(run);
  for (const step of plan) {
    run.pending = step.switches;
    // The most the server takes at a time can fall below the plan's once it has measured the brain.
    for (let left = step.steps; left > 0;) {
      const steps = Math.min(left, run.info.max_chunk_ms);
      if (!(await run.advance(steps))) {
        run.replaying = null;
        return {
          error:
            run.refusal?.text || run.notice || run.reason || 'The run could not be made again.',
        };
      }
      left -= steps;
    }
    run.replaying = {done: run.now, of: total};
    run.playhead = run.now;
    run.tick(0);
  }
  run.replaying = null;
  run.playhead = run.now;
  run.tick(0);
  return {run};
}
