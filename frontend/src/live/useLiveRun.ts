import {useSyncExternalStore} from 'react';
import type {
  LiveAdvance,
  LiveAdvanceRequest,
  LiveEvent,
  LiveInForce,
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
  keptPace,
  playPace,
  type Example,
  type LiveForm,
} from './livebrain';

// One live run, kept outside React so that leaving the page and coming back finds it as it was. The
// page's animation frame calls tick(): it moves the time shown at the chosen pace and asks the server
// for the next chunk a little before the time shown reaches the newest sample. Nothing runs between
// frames, so a closed or hidden tab stops asking, and the server ends the run when it is idle.

export type Status =
  | 'paused'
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
  now: number;
  inForce: LiveInForce;
  start: LiveInForce;
  events: LiveEvent[];
  pending: LiveSwitch[] = [];
  history: LiveHistory;
  status: Status = 'paused';
  reason = '';
  error = '';
  notice = '';
  pace = DEFAULT_PACE;
  kept: number | null = null;
  speed: LiveState['speed'];
  playhead: number;
  attachedAt: number;
  lastSwitchAt = 0;
  pulses: {part: string; at: number}[] = [];
  version = 0;
  seen = performance.now();
  private listeners = new Set<() => void>();
  private inflight = false;
  private failed: {body: LiveAdvanceRequest; tries: number; at: number} | null = null;
  private stepTo: number | null = null;
  private landed = 0; // events whose pulse has been shown

  constructor(state: LiveState, form: LiveForm) {
    this.info = state;
    this.form = form;
    this.id = state.id;
    this.seq = state.seq;
    this.now = state.now_ms;
    this.inForce = state.in_force;
    this.start = state.initial;
    this.events = [...state.events];
    this.landed = this.events.length;
    this.lastSwitchAt = this.events.length ? this.events[this.events.length - 1].at_ms : 0;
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
  private emit() {
    this.version++;
    for (const l of this.listeners) l();
  }
  get spiking() {
    return this.info.dynamics === 'spiking';
  }
  get every() {
    return this.info.record_every_ms;
  }
  get live() {
    return this.status === 'paused' || this.status === 'running' || this.status === 'limit';
  }
  get playPace() {
    return playPace(this.pace, this.kept);
  }

  // ---- The clock

  tick(dtMs: number) {
    this.seen = performance.now();
    if (!this.live) return;
    const playing = this.status === 'running' || this.stepTo !== null;
    if (playing) {
      const end = Math.min(this.history.last, this.stepTo ?? Infinity);
      this.playhead = Math.min(end, this.playhead + (dtMs / 1000) * this.playPace);
      if (this.stepTo !== null && this.playhead >= this.stepTo - 1e-9) this.stepTo = null;
    }
    // A switch lands when the time shown reaches it: a ring on the map, once.
    while (this.landed < this.events.length && this.events[this.landed].at_ms <= this.playhead) {
      this.pulses = [
        ...this.pulses.filter((p) => performance.now() - p.at < 1500),
        {part: this.events[this.landed].cell_type, at: performance.now()},
      ];
      this.landed++;
    }
    if (this.status !== 'running' || this.inflight) return;
    if (this.failed) {
      if (performance.now() >= this.failed.at) void this.send(this.failed.body, this.failed.tries);
      return;
    }
    const pace = this.playPace;
    const chunk = chunkMs(pace, this.every, this.info.max_chunk_ms);
    const lead = this.history.last - this.playhead;
    if (this.now < this.info.limit_ms && lead < chunk + pace * 0.35) {
      void this.advance(chunk);
    } else if (this.now >= this.info.limit_ms && this.playhead >= this.history.last - 1e-9) {
      this.status = 'limit';
      this.emit();
    }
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
      // A switch the server would not take: nothing stepped. Its sentence, and the run goes on without it.
      const sent = new Set(body.switches ?? []);
      this.pending = this.pending.filter((p) => !sent.has(p));
      this.notice = r.error;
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
    const changed = answer.events.length > 0 || sent.size > 0 || !!this.notice || !!this.error;
    this.seq = answer.seq;
    this.now = answer.now_ms;
    this.inForce = answer.in_force;
    this.speed = answer.speed;
    this.kept = keptPace(this.kept, body.steps, wallMs);
    this.pending = this.pending.filter((p) => !sent.has(p));
    if (answer.events.length) {
      this.events = [...this.events, ...answer.events];
      this.lastSwitchAt = answer.events[0].at_ms;
      this.notice = '';
    }
    this.error = '';
    if (changed) this.emit();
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
    if (this.now >= this.info.limit_ms && this.playhead >= this.history.last - 1e-9) {
      this.status = 'limit';
    } else {
      this.status = 'running';
      this.notice = '';
    }
    this.emit();
  }

  pause() {
    if (this.status !== 'running') return;
    this.status = 'paused';
    this.emit();
  }

  // One step: about 10 ms (a whole number of the recording interval), shown at once.
  async step() {
    if (!this.live || this.status === 'running' || this.inflight) return;
    const size = Math.max(this.every, Math.round(10 / this.every) * this.every);
    if (this.history.last - this.playhead < 1e-9) {
      const ok = await this.advance(size);
      if (!ok) return;
    }
    this.stepTo = Math.min(this.history.last, this.playhead + size);
    if (this.now >= this.info.limit_ms && this.stepTo >= this.history.last) this.status = 'limit';
    this.emit();
  }

  async restart(keep: boolean): Promise<string | null> {
    if (!this.live || this.inflight) return 'Wait for the step being taken to finish.';
    const r = await request<LiveState>('POST', `/api/live/${this.id}/restart`, {
      seq: this.seq,
      keep,
    });
    if (!r.ok) {
      if (r.status === 410 || r.status === 404)
        this.end(r.status === 410 ? 'ended' : 'lost', r.error);
      return r.error;
    }
    const s = r.data;
    this.info = s;
    this.seq = s.seq;
    this.now = s.now_ms;
    this.inForce = s.in_force;
    this.start = s.initial;
    this.events = [];
    this.pending = [];
    this.landed = 0;
    this.lastSwitchAt = 0;
    this.history.reset(0);
    this.history.append(decodeSamples(s.samples));
    this.playhead = 0;
    this.attachedAt = 0;
    this.stepTo = null;
    this.failed = null;
    this.status = 'paused';
    this.error = '';
    this.notice = '';
    this.emit();
    return null;
  }

  queue(more: LiveSwitch[]): string | null {
    const sided = (name: string) => {
      const p = this.info.parts.find((x) => x.cell_type === name);
      return p ? p.sided : true;
    };
    const r = checkSwitches(
      this.inForce,
      this.pending,
      more,
      this.events.length,
      {
        switches: Number(this.info.limits.switches ?? 64),
        atOnce: Number(this.info.limits.at_once ?? 32),
      },
      sided,
    );
    if (r.problem) {
      this.notice = r.problem;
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
    this.emit();
  }

  end(status: Exclude<Status, 'paused' | 'running' | 'limit'>, reason: string) {
    this.status = status;
    this.reason = reason;
    this.failed = null;
    forget(this.id);
    this.emit();
  }

  async close() {
    if (this.live) await request('DELETE', `/api/live/${this.id}`);
    this.end('ended', 'This run was ended from its page.');
  }

  async keep() {
    if (!this.live || performance.now() - this.seen > KEEP_AFTER_LEAVING_MS) return;
    if (this.status === 'running' && performance.now() - this.seen < 5000) return;
    const r = await request('POST', `/api/live/${this.id}/keep`, {});
    if (!r.ok && (r.status === 404 || r.status === 410))
      this.end(r.status === 410 ? 'ended' : 'lost', r.error);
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
  if (run && !keeper)
    keeper = setInterval(() => {
      void current?.keep();
    }, KEEP_EVERY_MS);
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

export async function startRun(
  form: LiveForm,
  example: Example,
): Promise<{run: LiveRun} | {error: string}> {
  const body: LiveStartRequest = {
    circuit: form.circuit,
    suggested: form.suggested,
    ...(form.fitted ? {fitted: true} : {}),
    parameters: chosenParameters({...EMPTY, ...form}),
    seed: form.seed,
    drive: example.drive.map((d) => ({cell_type: d.cell_type, side: d.side, value: d.value})),
    manipulations: [],
  };
  const r = await request<LiveState>('POST', '/api/live', body);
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
