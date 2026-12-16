import test from 'node:test';
import assert from 'node:assert/strict';
import {
  aboutTime,
  blankSwitch,
  cellSize,
  defaultShown,
  eventsOf,
  filmLayout,
  groupParts,
  isTrace,
  mix,
  peakChange,
  sampleAt,
  seriesMax,
  startWatching,
  switchProblem,
  timetableLanes,
  tone,
  tracePlan,
  traceRequest,
  traceSeconds,
} from '../src/lab/trace.ts';
import {EMPTY, formProblem} from '../src/lab/openloop.ts';

const part = (cell_type, extra = {}) => ({
  cell_type,
  super_class: 'central',
  cell_class: '',
  neurons: 2,
  left: 1,
  right: 1,
  driven: false,
  manipulated_type: false,
  ...extra,
});

test('the size plan matches the server: about 250 samples, at most 50,000 numbers', () => {
  assert.deepEqual(tracePlan(5000, 4), {every: 20, samples: 251, problem: null});
  assert.equal(tracePlan(300, 4).every, 2);
  assert.equal(tracePlan(10, 4).every, 1);
  const big = tracePlan(10_000, 1000);
  assert.equal(big.problem, null);
  assert.ok(big.samples * 1000 <= 50_000 && big.samples >= 20);
  assert.match(tracePlan(10_000, 8827).problem, /^Measure fewer parts/);
  assert.match(tracePlan(2000, 100, 1).problem, /over the cap of 50,000/);
  assert.match(tracePlan(5000, 2, 1).problem, /over the cap of 1,000/);
  assert.match(tracePlan(100, 2, 0).problem, /Record every 1 to 100 ms/);
  // A fly circuit of 1,650 types still gets a film, coarsely.
  const fly = tracePlan(500, 1650);
  assert.equal(fly.problem, null);
  assert.ok(fly.samples >= 20 && fly.samples * 1650 <= 50_000);
});

test('switches are checked in the run and with values their action takes', () => {
  const row = {at: 100, action: 'silence', name: 'KC', side: 'both', value: 0.5};
  assert.equal(switchProblem([row], 500), null);
  assert.match(switchProblem([{...row, name: ' '}], 500), /Choose a cell type for switch 1/);
  assert.match(switchProblem([{...row, at: 500}], 500), /from 0 to 499 ms/);
  assert.match(switchProblem([{...row, at: 1.5}], 500), /from 0 to 499 ms/);
  assert.match(switchProblem([{...row, action: 'scale', value: 3}], 500), /from 0 to 2/);
  assert.match(switchProblem([{...row, action: 'drive', value: 1.2}], 500), /from 0 to 1/);
  assert.match(switchProblem([{...row, action: 'activate', value: 0}], 500), /above 0/);
  // The events sent carry a value only where the action takes one.
  assert.deepEqual(eventsOf([row, {...row, action: 'scale', value: 0.4, name: ' KC '}]), [
    {at_ms: 100, action: 'silence', cell_type: 'KC', side: 'both'},
    {at_ms: 100, action: 'scale', cell_type: 'KC', side: 'both', value: 0.4},
  ]);
  const request = traceRequest({circuit: 'x', drive: [], manipulations: []}, [row], '');
  assert.deepEqual(request.events, [
    {at_ms: 100, action: 'silence', cell_type: 'KC', side: 'both'},
  ]);
  assert.equal('record_every_ms' in request, false);
  assert.equal(traceRequest({circuit: 'x'}, [], '5').record_every_ms, 5);
});

test('watching a run turns its first change into a switch on and a switch off', () => {
  const changes = [
    {name: 'KC', side: 'both', mode: 'silence', value: 0},
    {name: 'LN', side: 'left', mode: 'scale', value: 0.5},
  ];
  const {switches, changes: left} = startWatching(changes, 500);
  assert.deepEqual(switches, [
    {at: 200, action: 'silence', name: 'KC', side: 'both', value: 0},
    {at: 350, action: 'release', name: 'KC', side: 'both', value: 0.5},
  ]);
  assert.deepEqual(left, [changes[1]]);
  assert.deepEqual(startWatching([], 500), {switches: [], changes: []});
  // A new row follows the last one and lets go of its part.
  assert.deepEqual(blankSwitch(switches, 500), {
    at: 450,
    action: 'release',
    name: 'KC',
    side: 'both',
    value: 0.5,
  });
  assert.equal(blankSwitch([], 500).at, 200);
});

test('the form refuses a watched run it cannot send, and an ordinary run is unchanged', () => {
  const form = {
    ...EMPTY,
    circuit: 'fafb783-dna02',
    watch: true,
    switches: [{at: 900, action: 'silence', name: 'KC', side: 'both', value: 0}],
  };
  assert.match(formProblem(form, 1257), /within the run/);
  assert.equal(formProblem({...form, switches: []}, 1257), null);
  assert.match(formProblem({...form, switches: []}, 8827), /Measure fewer parts/);
  assert.equal(formProblem({...form, switches: [], measure: ['DNa02']}, 8827), null);
  assert.equal(formProblem({...form, watch: false}, 8827), null);
});

test('the timetable draws a bar while a part is changed and ticks for its drive', () => {
  const lanes = timetableLanes(
    [{name: 'LN', side: 'both', mode: 'scale'}],
    [
      {at: 100, action: 'silence', name: 'KC', side: 'both', value: 0},
      {at: 300, action: 'release', name: 'KC', side: 'both', value: 0},
      {at: 200, action: 'silence', name: 'LN', side: 'left', value: 0},
      {at: 250, action: 'drive', name: 'OSN', side: 'both', value: 0.5},
    ],
    500,
  );
  const by = Object.fromEntries(lanes.map((l) => [l.name, l]));
  assert.deepEqual(by.KC.bars, [{from: 0.2, to: 0.6, mode: 'silence'}]);
  // A left switch ends a change of both sides, and holds to the end.
  assert.deepEqual(by.LN.bars, [
    {from: 0, to: 0.4, mode: 'scale'},
    {from: 0.4, to: 1, mode: 'silence'},
  ]);
  assert.deepEqual(by.OSN.ticks, [{at: 0.5, action: 'drive'}]);
});

test('the traces start with the parts that matter and the film groups as the Parts page does', () => {
  const trace = {
    t_ms: [0, 1, 2],
    parts: [
      part('A', {driven: true}),
      part('B', {manipulated_type: true}),
      part('C'),
      part('D'),
      part('E'),
    ],
    baseline: [
      [0, 1, 1],
      [0, 1, 1],
      [0, 1, 1],
      [0, 1, 1],
      [0, 1, 1],
    ],
    manipulated: [
      [0, 1, 1],
      [0, 0, 0],
      [0, 1, 1.5],
      [0, 1, 3],
      [0, 1, 1],
    ],
  };
  assert.deepEqual(peakChange(trace.baseline, trace.manipulated), [0, 1, 0.5, 2, 0]);
  assert.deepEqual(defaultShown(trace, 8), ['A', 'B', 'C', 'D', 'E']);
  assert.deepEqual(defaultShown(trace, 3), ['A', 'B', 'D']);
  assert.deepEqual(defaultShown(trace, 4), ['A', 'B', 'D', 'C']);
  const groups = groupParts([
    {key: 'x', group: '', neurons: 50},
    {key: 'b', group: 'sensory', subgroup: 'olfactory', neurons: 10},
    {key: 'a', group: 'sensory', subgroup: 'visual', neurons: 10},
    {key: 'c', group: 'central', neurons: 5},
    {key: 'd', group: 'sensory', subgroup: 'olfactory', neurons: 1},
  ]);
  // The largest group first, the unnamed one last, and classes in runs within a group.
  assert.deepEqual(
    groups.map((g) => g.group),
    ['sensory', 'central', ''],
  );
  assert.deepEqual(groups[0].parts, [1, 4, 2]);
  assert.deepEqual(groups[0].runs, [
    {subgroup: 'olfactory', count: 2},
    {subgroup: 'visual', count: 1},
  ]);
  const layout = filmLayout(groups, 800, cellSize(5));
  assert.equal(layout.cells.length, 5);
  assert.ok(layout.cells.every((c) => c.x >= 110 && c.x + layout.size <= 800));
  const narrow = filmLayout(groups, 360, cellSize(5));
  assert.ok(narrow.cells.every((c) => c.x + narrow.size <= 360));
  assert.ok(cellSize(1650) < cellSize(300) && cellSize(300) < cellSize(30));
});

test('time, tone and colour for the drawings', () => {
  const t = [0, 2, 4, 6, 10];
  assert.equal(sampleAt(t, -5), 0);
  assert.equal(sampleAt(t, 2.9), 1);
  assert.equal(sampleAt(t, 3.1), 2);
  assert.equal(sampleAt(t, 9), 4);
  assert.equal(sampleAt(t, 99), 4);
  assert.equal(seriesMax([[0, null, 0.2], null, [0.5]]), 0.5);
  assert.equal(seriesMax([[0, 0]]), 1);
  assert.equal(tone(0.25, 1), 0.5);
  assert.equal(tone(null, 1), 0);
  assert.equal(tone(-4, 1), 1);
  assert.equal(mix('#ffffff', '#000000', 0.5), 'rgb(128,128,128)');
  assert.equal(mix('#ffffff', '#0b0c0f', 0), 'rgb(255,255,255)');
});

test('a time estimate before it runs, generous and in words', () => {
  assert.equal(traceSeconds({}, 500, 'rate'), null);
  const larva = traceSeconds({neurons: 2956, connections: 110_677}, 500, 'rate');
  assert.ok(larva > 1 && larva < 5);
  const whole = traceSeconds({neurons: 134_180, connections: 2_700_509}, 10_000, 'spiking');
  assert.ok(whole > 200);
  assert.equal(aboutTime(2), 'a few seconds');
  assert.equal(aboutTime(23), 'about 25 seconds');
  assert.equal(aboutTime(70), 'about a minute');
  assert.equal(aboutTime(300), 'about 5 minutes');
  assert.equal(isTrace({command: 'open-loop-trace', trace: {t_ms: [], parts: []}}), true);
  assert.equal(isTrace({command: 'open-loop', rows: []}), false);
});

test('the film’s activity scale ignores the few strongest values', async () => {
  const {activityScale} = await import('../src/lab/trace.ts');
  const row = Array.from({length: 99}, (_, i) => (i + 1) / 100);
  assert.equal(activityScale([[...row, 50]]), 0.99);
  assert.equal(activityScale([[0, null]]), 1);
});
