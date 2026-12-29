import test from 'node:test';
import assert from 'node:assert/strict';
import {
  LiveHistory,
  RING,
  addPending,
  applySwitch,
  checkSwitches,
  chunkMs,
  decodeSamples,
  drivenSentence,
  inForceAt,
  leadMs,
  replayPlan,
  waitingWords,
  exampleFor,
  keepKnownExample,
  keptPace,
  mapReaders,
  marksOf,
  movedMost,
  niceCeil,
  openLoopForm,
  paintValues,
  playPace,
  readingsSentence,
  saveInterval,
  savePlan,
  scaleTop,
  steadyMs,
  switchText,
  wholeMs,
  LIVE_FORM,
} from '../src/live/livebrain.ts';
import {formProblem, readOpenLoopDraft} from '../src/lab/openloop.ts';

// A chunk as the server sends it: [2 runs, 3 (mean, left, right), samples, parts], float32 base64.
function chunk(t, parts, value) {
  const n = t.length;
  const data = new Float32Array(2 * 3 * n * parts);
  for (let r = 0; r < 2; r++)
    for (let k = 0; k < 3; k++)
      for (let s = 0; s < n; s++)
        for (let p = 0; p < parts; p++)
          data[((r * 3 + k) * n + s) * parts + p] = value(r, k, t[s], p);
  return {
    t_ms: t,
    encoding: 'float32-le-base64',
    shape: [2, 3, n, parts],
    data: Buffer.from(data.buffer).toString('base64'),
  };
}
// Mean = t/100 + part, left = mean + 0.5, right = mean − 0.5; the run with the changes is doubled.
const ramp = (r, k, t, p) => (r + 1) * (t / 100 + p) + (k === 1 ? 0.5 : k === 2 ? -0.5 : 0);

test('samples decode to the shape and numbers the server sent, and damage is refused', () => {
  const d = decodeSamples(chunk([5, 10], 3, ramp));
  assert.equal(d.samples, 2);
  assert.equal(d.parts, 3);
  assert.equal(d.values[((1 * 3 + 0) * 2 + 1) * 3 + 2], Math.fround(2 * (0.1 + 2)));
  assert.throws(() => decodeSamples({...chunk([5], 3, ramp), shape: [2, 3, 2, 3]}), /damaged/);
  assert.throws(() => decodeSamples({...chunk([5], 3, ramp), encoding: 'json'}), /form/);
});

test('the history keeps every mean, interpolates between samples and refuses a gap', () => {
  const h = new LiveHistory(3, 5, 100);
  assert.equal(h.capacity, 21);
  h.reset(0);
  assert.ok(h.append(decodeSamples(chunk([0], 3, ramp))));
  assert.ok(h.append(decodeSamples(chunk([5, 10], 3, ramp))));
  assert.equal(h.last, 10);
  assert.ok(Math.abs(h.mean(0, 1, 7.5) - (0.075 + 1)) < 1e-6);
  assert.ok(Math.abs(h.mean(1, 2, 10) - 2 * (0.1 + 2)) < 1e-6);
  assert.ok(Math.abs(h.side(1, 'left', 0, 2.5) - (2 * 0.025 + 0.5)) < 1e-6);
  assert.ok(Math.abs(h.side(0, 'right', 2, 5) - (0.05 + 2 - 0.5)) < 1e-6);
  assert.equal(h.mean(0, 0, 999), h.mean(0, 0, 10)); // clamped to the newest
  assert.equal(h.append(decodeSamples(chunk([20], 3, ramp))), false); // 15 is missing
  assert.equal(h.append(decodeSamples(chunk([15], 2, ramp))), false); // another brain
  const w = h.window(1, 4, 10);
  assert.deepEqual(w.t, [0, 5, 10]);
  // A re-attached page starts at the time now; the ring keeps sides only for recent samples.
  const late = new LiveHistory(1, 1, 10_000);
  late.reset(400);
  const times = Array.from({length: RING + 20}, (_, k) => 400 + k);
  assert.ok(late.append(decodeSamples(chunk(times, 1, ramp))));
  assert.equal(late.first, 400);
  assert.equal(late.side(0, 'left', 0, 400), late.mean(0, 0, 400)); // older than the ring: its mean
});

const parts = [
  {cell_type: 'A', super_class: 's', cell_class: 'c', neurons: 4, left: 3, right: 1, sided: true},
  {cell_type: 'B', super_class: 's', cell_class: 'c', neurons: 2, left: 2, right: 0, sided: false},
  {cell_type: 'C', super_class: 't', cell_class: '', neurons: 1, left: 1, right: 0, sided: false},
];

test('each map node reads its part on its side, and a class the mean of its neurons there', () => {
  const nodes = [
    {key: 'left:A', part: 'A', parts: null, side: 'left'},
    {key: 'n:7', part: 'B', parts: null, side: 'left'}, // a neuron of a one-sided part: its mean
    {key: 'left:s:c', part: null, parts: ['A', 'B', 'Z'], side: 'left'},
    {key: 'right:s:c', part: null, parts: ['A', 'B'], side: 'right'},
    {key: 'other:x', part: null, parts: ['Z'], side: 'other'},
  ];
  const readers = mapReaders(nodes, parts);
  assert.deepEqual(readers[0].members, [{index: 0, weight: 1, side: 'left'}]);
  assert.deepEqual(readers[1].members, [{index: 1, weight: 1, side: 'both'}]);
  assert.deepEqual(readers[2].members, [
    {index: 0, weight: 3, side: 'left'},
    {index: 1, weight: 2, side: 'both'},
  ]);
  assert.deepEqual(readers[3].members, [{index: 0, weight: 1, side: 'right'}]); // B has no right neuron
  assert.deepEqual(readers[4].members, []);
  const h = new LiveHistory(3, 1, 100);
  h.reset(0);
  h.append(decodeSamples(chunk([0, 1], 3, ramp)));
  const activity = paintValues(readers, h, 1, 'activity');
  const left = (p) => 2 * (0.01 + p) + 0.5;
  const mean = (p) => 2 * (0.01 + p);
  assert.ok(Math.abs(activity.get('left:A') - left(0)) < 1e-6);
  assert.ok(Math.abs(activity.get('left:s:c') - (3 * left(0) + 2 * mean(1)) / 5) < 1e-6);
  assert.equal(activity.has('other:x'), false); // no value: an open ring
  const difference = paintValues(readers, h, 1, 'difference');
  assert.ok(Math.abs(difference.get('n:7') - (mean(1) - (0.01 + 1))) < 1e-6);
});

test('the map scale is a round number that rises at once and falls only when values have dropped', () => {
  assert.deepEqual([0.0031, 0.07, 0.3, 1, 1.01, 4].map(niceCeil), [0.005, 0.1, 0.5, 1, 2, 5]);
  const values = Array.from({length: 100}, (_, k) => k / 1000);
  assert.equal(scaleTop(values, null), 0.1);
  assert.equal(
    scaleTop(
      values.map((v) => v / 2),
      0.1,
    ),
    0.1,
  ); // down a little: it stays
  assert.equal(
    scaleTop(
      values.map((v) => v / 10),
      0.1,
    ),
    0.01,
  ); // a quarter or less: it falls
  assert.equal(
    scaleTop(
      values.map((v) => v * 3),
      0.1,
    ),
    0.5,
  );
  assert.equal(scaleTop([-0.2, 0.05], null), 0.2); // sizes, for the difference view
  assert.equal(scaleTop([], 0.3), 0.3);
});

test('the pace sets the chunk and slows to what the brain keeps here', () => {
  // About a tenth of a second of the run, so a switch lands soon after it is made.
  assert.equal(chunkMs(50, 1, 1000), 5);
  assert.equal(chunkMs(50, 25, 500), 25); // never less than one interval
  assert.equal(chunkMs(200, 5, 1000), 20);
  assert.equal(chunkMs(200, 5, 15), 15); // within what the server takes at once
  assert.equal(leadMs(50, 5, 20), 6);
  assert.equal(playPace(50, null), 50);
  assert.equal(playPace(50, 1000), 50);
  assert.equal(playPace(200, 80), 72);
  const kept = keptPace(null, 25, 312);
  assert.ok(Math.abs(kept - 80.1) < 0.1);
  assert.ok(keptPace(kept, 25, 156) > kept);
});

const held = (cell_type, side, mode, value = null) => ({cell_type, side, mode, value});

test('a switch resolves as the server resolves it', () => {
  // One side of a both-sides change keeps the other side.
  let r = applySwitch([held('A', 'both', 'silence')], {
    action: 'release',
    cell_type: 'A',
    side: 'left',
  });
  assert.deepEqual(r.items, [held('A', 'right', 'silence')]);
  r = applySwitch([held('A', 'both', 'silence')], {
    action: 'scale',
    cell_type: 'A',
    side: 'left',
    value: 0.5,
  });
  assert.deepEqual(r.items, [held('A', 'right', 'silence'), held('A', 'left', 'scale', 0.5)]);
  // Both sides replace either side.
  r = applySwitch([held('A', 'left', 'scale', 0.5)], {action: 'silence', cell_type: 'A'});
  assert.deepEqual(r.items, [held('A', 'both', 'silence')]);
  // What changes nothing is refused in a sentence.
  assert.equal(
    applySwitch([held('A', 'both', 'silence')], {action: 'silence', cell_type: 'A'}).problem,
    'A is already silenced.',
  );
  assert.equal(
    applySwitch([], {action: 'release', cell_type: 'A', side: 'left'}).problem,
    'A (left) is not changed now.',
  );
  assert.equal(
    applySwitch([], {action: 'stop-drive', cell_type: 'A'}).problem,
    'A is not driven now.',
  );
  r = applySwitch([held('A', 'both', null, 0.5)], {action: 'drive', cell_type: 'A', value: 0.8});
  assert.deepEqual(r.items, [held('A', 'both', null, 0.8)]);
});

test('waiting switches replace one another, and the limits are said before anything is sent', () => {
  const p1 = addPending([], {action: 'silence', cell_type: 'A'});
  const p2 = addPending(p1, {action: 'scale', cell_type: 'A', side: 'left', value: 0.4});
  assert.deepEqual(p2, [{action: 'scale', cell_type: 'A', side: 'left', value: 0.4}]);
  const p3 = addPending(p2, {action: 'drive', cell_type: 'A', value: 0.2}); // a drive is its own
  assert.equal(p3.length, 2);
  const none = {interventions: [], drive: []};
  const limits = {switches: 64, atOnce: 32};
  assert.equal(
    checkSwitches(none, [], [{action: 'silence', cell_type: 'A'}], 63, limits).problem,
    null,
  );
  assert.match(
    checkSwitches(none, [], [{action: 'silence', cell_type: 'A'}], 64, limits).problem,
    /used its 64 switches/,
  );
  const many = Array.from({length: 33}, (_, k) => ({action: 'silence', cell_type: `X${k}`}));
  assert.match(checkSwitches(none, [], many, 0, limits).problem, /At most 32 changes hold at once/);
  const twice = checkSwitches(
    {interventions: [held('A', 'both', 'silence')], drive: []},
    [],
    [{action: 'silence', cell_type: 'A'}],
    1,
    limits,
  );
  assert.equal(twice.problem, 'A is already silenced.');
  assert.deepEqual(twice.pending, []);
  assert.deepEqual(
    [
      ...marksOf({
        interventions: [held('A', 'left', 'scale', 0.5)],
        drive: [held('B', 'both', null, 1)],
      }),
    ],
    [
      ['A', [{mode: 'scale', side: 'left'}]],
      ['B', [{mode: 'drive', side: 'both'}]],
    ],
  );
  assert.equal(
    switchText({action: 'activate', cell_type: 'A', side: 'right', value: 80}, true),
    'activate A (right) at 80 Hz',
  );
});

test('a saved report keeps what the server will keep, by the same rule', () => {
  // The same cases as backend/tests/test_live.py.
  assert.equal(saveInterval(10_000, 25, 64), 25);
  assert.equal(saveInterval(10_000, 1, 64), 20);
  assert.equal(saveInterval(240, 1, 80), 1);
  assert.equal(saveInterval(10_000, 5, 1650), 500);
  assert.equal(saveInterval(10_000, 5, 8827), null);
  // Every part when that keeps a good number of samples, else the chosen ones, at most 64.
  assert.deepEqual(savePlan(240, 1, 80, ['A']), {measure: [], every: 1, samples: 241, parts: 80});
  const few = savePlan(10_000, 5, 8827, ['A', 'B', 'A']);
  assert.deepEqual(few, {measure: ['A', 'B'], every: 20, samples: 501, parts: 2}); // 10 ms would be 1,001 samples
});

test('a live run becomes an Open loop form that the page reads back and would send', () => {
  const form = openLoopForm(
    {...LIVE_FORM, circuit: 'mini-brain', suggested: true},
    {drive: [held('SensA', 'both', null, 0.5)], interventions: [held('InterB', 'left', 'silence')]},
    [
      {at_ms: 40, action: 'release', cell_type: 'InterB', side: 'left', value: null},
      {at_ms: 90, action: 'drive', cell_type: 'SensA', side: 'right', value: 0.8},
    ],
    130,
    ['OutD', 'OutD'],
  );
  assert.equal(form.watch, true);
  assert.equal(form.ms, 130);
  assert.deepEqual(form.measure, ['OutD']);
  assert.deepEqual(form.changes, [{name: 'InterB', side: 'left', mode: 'silence', value: 0}]);
  assert.deepEqual(readOpenLoopDraft(JSON.parse(JSON.stringify(form))), form);
  assert.equal(formProblem(form, 4), null);
});

test('each brain starts with something to drive and something to silence, if it has them', () => {
  const fly = exampleFor({name: 'fafb783-steering'});
  assert.equal(fly.silence, 'AOTU025');
  assert.equal(fly.drive.length, 6);
  const kept = keepKnownExample(fly, new Set(['LC10a', 'LC10b', 'DNa02']));
  assert.deepEqual(
    kept.drive.map((d) => d.cell_type),
    ['LC10a', 'LC10b'],
  );
  assert.equal(kept.silence, null);
  assert.deepEqual(kept.watch, ['DNa02']);
  assert.equal(exampleFor({name: 'celegans-witvliet2021'}).drive[0].cell_type, 'ASH');
  assert.equal(exampleFor({name: 'human-shafiei2019-dk68'}).settings.suggested, true);
  assert.equal(
    exampleFor({name: 'larva-winding2023', suggested_parameters: {x: 1}}).settings.gain,
    '0.002',
  );
  const fitted = exampleFor({name: 'edit-fit-x', fitted: {}, edited: {parent: 'fafb783-dna02'}});
  assert.equal(fitted.settings.fitted, true);
  assert.equal(fitted.silence, 'AOTU025');
  assert.deepEqual(exampleFor({name: 'something-else'}).drive, []);
});

test('moved most leaves out what is set by hand and ranks the change since the last switch', () => {
  const h = new LiveHistory(3, 1, 100);
  h.reset(0);
  // Part 1 changes most between 0 and 2 ms in the run with the changes; part 0 is skipped.
  h.append(
    decodeSamples(chunk([0, 1, 2], 3, (r, k, t, p) => (r ? [5 * t, 3 * t, 0.1 * t][p] : 0))),
  );
  assert.deepEqual(movedMost(h, 0, 2, new Set([0])), [1, 2]);
  assert.deepEqual(movedMost(h, 0, 2, new Set([0]), 1), [1]);
});

test('the words read without colons or semicolons', () => {
  const said = readingsSentence(1240, [
    {name: 'DNa02', with: 0.0412, without: 0.0533},
    {name: 'AOTU019', with: 0.0000123, without: NaN},
  ]);
  assert.equal(
    said,
    'At 1,240 ms. DNa02 0.0412, 0.0533 without the changes. AOTU019 1.23e-5, no value without the changes.',
  );
  assert.doesNotMatch(said, /[:;]/);
  assert.equal(readingsSentence(0, []), 'At 0 ms. No part is drawn.');
});

test('what holds at a time follows the answers, and a timetable runs again in the same chunks', () => {
  const a = {interventions: [], drive: [{cell_type: 'A', side: 'both', mode: null, value: 0.5}]};
  const b = {
    interventions: [{cell_type: 'K', side: 'both', mode: 'silence', value: null}],
    drive: a.drive,
  };
  const snaps = [
    {from: 0, inForce: a},
    {from: 40, inForce: a},
    {from: 45, inForce: b},
  ];
  assert.equal(inForceAt(snaps, 44.9), a);
  assert.equal(inForceAt(snaps, 45), b);
  assert.equal(inForceAt(snaps, 999), b);
  const plan = replayPlan(
    [
      {at_ms: 45, action: 'silence', cell_type: 'K', side: 'both', value: null},
      {at_ms: 45, action: 'drive', cell_type: 'A', side: 'left', value: 0.9},
      {at_ms: 1200, action: 'release', cell_type: 'K', side: 'both', value: null},
    ],
    1300,
    5,
    500,
  );
  assert.deepEqual(
    plan.map((p) => [p.steps, p.switches.map((s) => s.action)]),
    [
      [45, []],
      [500, ['silence', 'drive']],
      [500, []],
      [155, []],
      [100, ['release']],
    ],
  );
  assert.equal(
    plan.reduce((t, p) => t + p.steps, 0),
    1300,
  );
  assert.deepEqual(plan[1].switches[1], {
    action: 'drive',
    cell_type: 'A',
    side: 'left',
    value: 0.9,
  });
});

test('a switch made but not reached, and what is driven, read as sentences', () => {
  assert.equal(waitingWords('silence KC', 349), 'silences KC from 349 ms');
  assert.equal(
    waitingWords('stop driving ASH (left)', 1200),
    'stops driving ASH (left) from 1,200 ms',
  );
  assert.equal(waitingWords('scale A ×0.5', 5), 'scales A ×0.5 from 5 ms');
  assert.equal(
    drivenSentence(exampleFor({name: 'larva-winding2023-signed'})),
    'The olfactory sensory neurons are driven at 0.5.',
  );
  assert.equal(
    drivenSentence(exampleFor({name: 'human-shafiei2019-dk68'})),
    'Pericalcarine, where vision enters the cortex, is driven at 0.5.',
  );
  assert.equal(drivenSentence({driven: ''}), '');
});

test('letting go of a switch that only waits cancels it, and a drive moved at 0 ms is taken', () => {
  const lim = {switches: 64, atOnce: 32};
  const none = {interventions: [], drive: []};
  let r = checkSwitches(none, [], [{action: 'silence', cell_type: 'KC'}], 0, lim);
  r = checkSwitches(none, r.pending, [{action: 'release', cell_type: 'KC'}], 0, lim);
  assert.equal(r.problem, null);
  assert.deepEqual(r.pending, []);
  const driven = {interventions: [], drive: [held('ASH', 'both', null, 0.5)]};
  r = checkSwitches(driven, [], [{action: 'drive', cell_type: 'ASH', value: 0.8}], 0, lim);
  assert.equal(r.problem, null);
  // A part in force and waiting to change: the release ends both.
  const silenced = {interventions: [held('KC', 'both', 'silence')], drive: []};
  r = checkSwitches(
    silenced,
    [{action: 'scale', cell_type: 'KC', side: 'left', value: 0.5}],
    [{action: 'release', cell_type: 'KC'}],
    1,
    lim,
  );
  assert.deepEqual(r.pending, [{action: 'release', cell_type: 'KC'}]);
});

test('the clock does not lose a millisecond to the rounding of added frames', () => {
  assert.equal(wholeMs(154.9999999999998), 155);
  assert.equal(steadyMs(154.9999999999998), 155);
  assert.equal(wholeMs(154.9), 154);
  assert.equal(wholeMs(0), 0);
});
