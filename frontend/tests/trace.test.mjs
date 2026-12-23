import test from 'node:test';
import assert from 'node:assert/strict';
import {
  MERGED,
  aboutTime,
  activityScale,
  blankSwitch,
  cellSize,
  checkTimetable,
  defaultShown,
  eventsOf,
  exampleSwitches,
  filmLayout,
  groupParts,
  isTrace,
  mix,
  numberPair,
  peakChange,
  sampleAt,
  seriesMax,
  shareSmallGroups,
  startTime,
  switchProblem,
  timetableLanes,
  tone,
  tracePlan,
  traceProblem,
  traceRequest,
  traceSeconds,
} from '../src/lab/trace.ts';
import {
  EMPTY,
  exampleNames,
  formProblem,
  keepKnown,
  openLoopRequest,
  readOpenLoopDraft,
  startFor,
} from '../src/lab/openloop.ts';
import {num} from '../src/lab/lab.ts';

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
const row = (at, action, name, extra = {}) => ({
  at,
  action,
  name,
  side: 'both',
  value: 0.5,
  ...extra,
});

test('the size plan matches the server and names the number of parts that really fits', () => {
  assert.deepEqual(tracePlan(5000, 4), {every: 20, samples: 251, problem: null});
  assert.equal(tracePlan(300, 4).every, 2);
  assert.equal(tracePlan(10, 4).every, 1);
  for (const ms of [100, 500, 2000, 10_000]) {
    const refused = tracePlan(ms, 50_000).problem;
    const most = Number(refused.match(/takes at most ([\d,]+) parts/)[1].replace(/,/g, ''));
    assert.equal(tracePlan(ms, most).problem, null, `${ms} ms, ${most} parts`);
    assert.match(tracePlan(ms, most + 1).problem, /^Measure fewer parts/, `${ms} ms, ${most + 1}`);
  }
  assert.match(tracePlan(2000, 100, 1).problem, /over the cap of 50,000/);
  assert.match(tracePlan(5000, 2, 1).problem, /over the cap of 1,000/);
  assert.match(tracePlan(100, 2, 0).problem, /from 1 to 100/);
  const fly = tracePlan(500, 1650);
  assert.equal(fly.problem, null);
  assert.equal(fly.samples, 26);
});

test('the timetable is checked as the server checks it, row by row', () => {
  const changes = [{name: 'RMD', side: 'both', mode: 'silence', value: 0}];
  const ok = (rows, ms = 500, c = changes, d = []) => checkTimetable(c, d, rows, ms).problems;
  assert.deepEqual(ok([row(100, 'release', 'RMD')]), [null]);
  // A one-side release of a both-sides change ends that side and keeps the other.
  assert.deepEqual(
    ok([row(100, 'release', 'RMD', {side: 'left'}), row(200, 'release', 'RMD', {side: 'right'})]),
    [null, null],
  );
  assert.match(
    ok([row(100, 'release', 'RMD'), row(200, 'release', 'RMD')])[1],
    /RMD is not changed then/,
  );
  assert.match(ok([row(100, 'silence', 'RMD', {side: 'left'})])[0], /already is/);
  assert.match(ok([row(0, 'scale', 'RMD')])[0], /what the form holds from the start/);
  assert.match(
    ok([row(50, 'silence', 'KC'), row(50, 'scale', 'KC')], 500, [])[1],
    /so does another switch/,
  );
  assert.match(ok([row(600, 'release', 'RMD')])[0], /outside the 500 ms run/);
  assert.match(ok([row(12.7, 'release', 'RMD')])[0], /whole milliseconds/);
  assert.match(ok([row(NaN, 'release', 'RMD')])[0], /Give switch 1 a time/);
  assert.match(ok([row(10, 'scale', 'KC', {value: NaN})], 500, [])[0], /Give switch 1 a value/);
  assert.match(ok([row(10, 'scale', 'KC', {value: 3})], 500, [])[0], /from 0 to 2/);
  // Drives: a stop for one side of a both-sides drive is fine, a stop of nothing is not.
  const drive = [{cell_type: 'IL1', side: 'both', value: 0.5}];
  assert.deepEqual(ok([row(50, 'stop-drive', 'IL1', {side: 'left'})], 500, [], drive), [null]);
  assert.match(ok([row(50, 'stop-drive', 'OLQ')], 500, [], drive)[0], /OLQ is not driven then/);
  // The first problem stops the form, in a sentence.
  assert.match(switchProblem([row(100, 'release', 'KC')], 500, changes), /KC is not changed then/);
  assert.equal(switchProblem([row(100, 'release', 'RMD')], 500, changes), null);
  // The events sent are exactly what the form shows, a value only where the action takes one.
  assert.deepEqual(eventsOf([row(100, 'silence', ' KC '), row(120, 'scale', 'KC', {value: 0.4})]), [
    {at_ms: 100, action: 'silence', cell_type: 'KC', side: 'both'},
    {at_ms: 120, action: 'scale', cell_type: 'KC', side: 'both', value: 0.4},
  ]);
  const request = traceRequest({circuit: 'x'}, [row(100, 'silence', 'KC')], '');
  assert.equal('record_every_ms' in request, false);
  assert.equal(traceRequest({circuit: 'x'}, [], '5').record_every_ms, 5);
});

test('"Add a switch" always adds a row the server takes', () => {
  const changes = [{name: 'KC', side: 'both', mode: 'silence', value: 0}];
  let rows = [];
  for (let n = 0; n < 12; n++) {
    rows = [...rows, blankSwitch(rows, 500, changes, [])];
    assert.deepEqual(
      checkTimetable(changes, [], rows, 500).problems,
      rows.map(() => null),
      JSON.stringify(rows),
    );
  }
  // After a release the next row switches the part on again, never a second release.
  const after = blankSwitch([row(100, 'silence', 'LN'), row(300, 'release', 'LN')], 500);
  assert.equal(after.action, 'silence');
  assert.equal(after.name, 'LN');
  // Near the end of the run, rows find free times instead of piling up on one.
  rows = [row(498, 'silence', 'LN')];
  for (let n = 0; n < 4; n++) rows = [...rows, blankSwitch(rows, 500)];
  assert.deepEqual(
    checkTimetable([], [], rows, 500).problems,
    rows.map(() => null),
  );
  // With no part named anywhere, the row asks for one.
  assert.equal(blankSwitch([], 500).name, '');
});

test('watching changes nothing the reader entered, and the example is an explicit move', () => {
  const form = {
    ...EMPTY,
    circuit: 'fafb783-dna02',
    changes: [{name: 'AOTU025', side: 'both', mode: 'scale', value: 0.3}],
  };
  const watched = {...form, watch: true};
  const off = {...watched, watch: false};
  assert.deepEqual(openLoopRequest(off), openLoopRequest(form));
  assert.deepEqual(openLoopRequest(off).manipulations, [
    {name: 'AOTU025', side: 'both', mode: 'scale', value: 0.3},
  ]);
  const example = exampleSwitches(form.changes, 500);
  assert.deepEqual(example.switches, [
    {at: 200, action: 'scale', name: 'AOTU025', side: 'both', value: 0.3},
    {at: 350, action: 'release', name: 'AOTU025', side: 'both', value: 0.5},
  ]);
  assert.deepEqual(example.changes, []);
  assert.equal(exampleSwitches([], 500), null);
  // The small timetable shows changes and drives held from the start.
  const lanes = timetableLanes(
    form.changes,
    [{cell_type: 'LC10a', side: 'both', value: 0.5}],
    [row(100, 'silence', 'AOTU025', {side: 'left'})],
    500,
  );
  const by = Object.fromEntries(lanes.map((l) => [l.name, l.bars]));
  assert.deepEqual(by.LC10a, [{from: 0, to: 1, mode: 'drive', side: 'both', value: 0.5}]);
  assert.deepEqual(by.AOTU025, [
    {from: 0, to: 0.2, mode: 'scale', side: 'left', value: 0.3},
    {from: 0, to: 1, mode: 'scale', side: 'right', value: 0.3},
    {from: 0.2, to: 1, mode: 'silence', side: 'left', value: null},
  ]);
});

test('empty and invalid number fields stop the form in a sentence, never coerced', () => {
  const form = {...EMPTY, circuit: 'fafb783-dna02'};
  assert.match(formProblem({...form, ms: NaN}), /Give the run a whole number/);
  assert.match(formProblem({...form, seed: NaN}), /seed/);
  assert.match(
    formProblem({...form, changes: [{name: 'KC', side: 'both', mode: 'scale', value: NaN}]}),
    /Give the change of KC a value/,
  );
  assert.match(
    formProblem({...form, drive: [{cell_type: 'LC10a', side: 'both', value: NaN}]}),
    /from 0 to 1/,
  );
  const watched = {...form, watch: true, switches: [row(12.7, 'silence', 'KC')]};
  assert.match(formProblem(watched, 1257), /whole milliseconds/);
  assert.match(formProblem({...watched, switches: [row(900, 'silence', 'KC')]}, 1257), /outside/);
  assert.equal(formProblem({...watched, switches: []}, 1257), null);
  assert.match(formProblem({...watched, switches: []}, 8827), /Measure fewer parts/);
  assert.equal(formProblem({...watched, watch: false}, 8827), null);
});

test('the form is kept as a draft and read back with every field checked', () => {
  const form = {
    ...EMPTY,
    circuit: 'larva-winding2023-signed',
    watch: true,
    switches: [row(200, 'silence', 'KC'), row(NaN, 'release', 'KC')],
    changes: [{name: 'LN', side: 'left', mode: 'scale', value: NaN}],
  };
  const back = readOpenLoopDraft(JSON.parse(JSON.stringify(form)));
  assert.equal(back.watch, true);
  assert.deepEqual(back.switches[0], row(200, 'silence', 'KC'));
  assert.ok(Number.isNaN(back.switches[1].at) && Number.isNaN(back.changes[0].value));
  assert.equal(back.ms, 500);
  assert.equal(readOpenLoopDraft({circuit: ''}), null);
  assert.equal(readOpenLoopDraft('nonsense'), null);
  assert.equal(
    readOpenLoopDraft({circuit: 'x', switches: [{action: 'explode'}]}).switches[0].action,
    'silence',
  );
});

test('a starting example keeps only the parts its brain has', () => {
  const start = startFor({name: 'fafb783-steering', species: null});
  assert.ok(exampleNames(start).includes('LC10d'));
  const known = new Set(exampleNames(start).filter((n) => n !== 'LC10d' && n !== 'LC10e'));
  const kept = keepKnown(start, known);
  assert.deepEqual(
    kept.drive.map((d) => d.cell_type),
    ['LC10a', 'LC10b', 'LC10c', 'LC10f'],
  );
  assert.deepEqual(kept.changes, start.changes);
});

const goodTrace = () => ({
  command: 'open-loop-trace',
  circuit: 'x',
  ms: 4,
  average_ms: 2,
  record_every_ms: 2,
  drive: [],
  interventions: [],
  events: [{at_ms: 1, text: 'silence A'}],
  rows: [{cell_type: 'A'}],
  trace: {
    t_ms: [0, 2, 4],
    parts: [part('A')],
    baseline: [[0, 1, 1]],
    manipulated: [[0, 0.5, null]],
    baseline_left: [null],
  },
});

test('a damaged trace is said in a sentence, each kind of damage', () => {
  assert.equal(traceProblem(goodTrace()), null);
  const damaged = [
    [(r) => delete r.trace.baseline, /without the changes are missing/],
    [(r) => (r.trace.manipulated = [null]), /with the changes are missing/],
    [(r) => (r.trace.baseline = [[0, 1]]), /without the changes/],
    [(r) => (r.trace.baseline = [[0, 'x', 1]]), /without the changes/],
    [(r) => (r.trace.t_ms = [0]), /too short/],
    [(r) => (r.trace.t_ms = [0, 4, 2]), /not in order/],
    [(r) => (r.trace.parts = []), /no measured parts/],
    [(r) => (r.trace.parts = [{}]), /has no name/],
    [(r) => delete r.events, /switches is missing/],
    [(r) => delete r.rows, /rows is missing/],
    [(r) => delete r.drive, /drive is missing/],
    [(r) => delete r.interventions, /interventions is missing/],
    [(r) => (r.events = [{at_ms: 'soon'}]), /switches is damaged/],
    [(r) => (r.trace.baseline_left = [[1]]), /by side are damaged/],
    [(r) => delete r.trace, /no series over time/],
    [(r) => delete r.ms, /timing is missing/],
  ];
  for (const [damage, words] of damaged) {
    const r = goodTrace();
    damage(r);
    assert.match(traceProblem(r), words, String(damage));
  }
  assert.equal(isTrace({command: 'open-loop'}), false);
});

test('the traces start with the parts that moved, and say how many stayed quiet', () => {
  const trace = {
    t_ms: [0, 1, 2],
    parts: [
      part('A', {driven: true}),
      part('B', {manipulated_type: true}),
      part('C'),
      part('D'),
      part('E'),
      part('F'),
    ],
    baseline: [
      [0, 1, 1],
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
      [0, 1, 1],
    ],
  };
  assert.deepEqual(peakChange(trace.baseline, trace.manipulated), [0, 1, 0.5, 2, 0, 0]);
  assert.deepEqual(defaultShown(trace, 'every', 8), {shown: ['A', 'B', 'D', 'C'], quiet: 2});
  assert.deepEqual(defaultShown(trace, 'every', 3), {shown: ['A', 'B', 'D'], quiet: 2});
  // Parts the reader named are drawn whole, quiet or not.
  assert.deepEqual(defaultShown(trace, 'named').shown, ['A', 'B', 'D', 'C', 'E', 'F']);
  // "Now" starts where the parts not changed by hand differ most, else at the first switch.
  assert.equal(startTime(trace, [{at_ms: 1}]), 2);
  const still = {...trace, manipulated: trace.baseline};
  assert.equal(startTime(still, [{at_ms: 1}]), 1);
  assert.equal(startTime(still, []), 2);
});

test('numbers side by side agree with their difference', () => {
  assert.deepEqual(numberPair(0.0044, 0.00436, num), ['0.00440', '0.00436']);
  assert.deepEqual(numberPair(0.5, 0.25, num), ['0.500', '0.250']);
  assert.deepEqual(numberPair(0.3, 0.3, num), ['0.300', '0.300']);
  assert.deepEqual(numberPair(null, 0.3, num), ['—', '0.300']);
});

test('the film groups as the Parts page does, and small groups share a row', () => {
  const groups = groupParts([
    {key: 'x', group: '', neurons: 50},
    {key: 'b', group: 'sensory', subgroup: 'olfactory', neurons: 10},
    {key: 'a', group: 'sensory', subgroup: 'visual', neurons: 10},
    {key: 'c', group: 'central', neurons: 5},
    {key: 'd', group: 'sensory', subgroup: 'olfactory', neurons: 1},
  ]);
  assert.deepEqual(
    groups.map((g) => g.group),
    ['sensory', 'central', ''],
  );
  assert.deepEqual(groups[0].parts, [1, 4, 2]);
  const many = groupParts(
    ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h'].map((k, i) => ({
      key: k,
      group: i < 3 ? 'big' : `g${i}`,
      neurons: 1,
    })),
  );
  const shared = shareSmallGroups(many);
  assert.equal(shared.length, 2);
  assert.equal(shared[1].group, MERGED);
  assert.equal(shared[1].parts.length, 5);
  const layout = filmLayout(shared, 800, cellSize(8));
  assert.equal(layout.cells.length, 8);
  assert.ok(layout.cells.every((c) => c.x >= layout.margin && c.x + layout.size <= 800));
  // The margin is wide enough for the longest group name.
  const long = filmLayout(
    groupParts([
      {key: 'a', group: 'cinguloopercular', neurons: 2},
      {key: 'b', group: 'visual', neurons: 2},
    ]),
    900,
    26,
  );
  assert.ok(long.margin >= 16 * 8.4);
  const narrow = filmLayout(groups, 360, cellSize(5));
  assert.ok(narrow.cells.every((c) => c.x + narrow.size <= 360));
  assert.ok(cellSize(1650) < cellSize(300) && cellSize(300) < cellSize(30));
});

test('time, tone, scale and colour for the drawings', () => {
  const t = [0, 2, 4, 6, 10];
  assert.equal(sampleAt(t, -5), 0);
  assert.equal(sampleAt(t, 2.9), 1);
  assert.equal(sampleAt(t, 3.1), 2);
  assert.equal(sampleAt(t, 99), 4);
  assert.equal(seriesMax([[0, null, 0.2], null, [0.5]]), 0.5);
  assert.equal(seriesMax([[0, 0]]), 1);
  assert.equal(tone(0.25, 1), 0.5);
  assert.equal(tone(null, 1), 0);
  assert.equal(mix('#ffffff', '#000000', 0.5), 'rgb(128,128,128)');
  const values = Array.from({length: 99}, (_, i) => (i + 1) / 100);
  assert.equal(activityScale([[...values, 50]]), 0.99);
});

test('a time estimate before it runs, in words', () => {
  assert.equal(traceSeconds({}, 500, 'rate'), null);
  const larva = traceSeconds({neurons: 2956, connections: 110_677}, 500, 'rate');
  assert.ok(larva > 1 && larva < 5);
  assert.equal(aboutTime(2), 'under 5 seconds');
  assert.equal(aboutTime(23), 'about 25 seconds');
  assert.equal(aboutTime(70), 'about a minute');
  assert.equal(aboutTime(null), null);
});
