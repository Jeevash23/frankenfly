import test from 'node:test';
import assert from 'node:assert/strict';
import {
  axis,
  expected,
  nearest,
  outliers,
  placeNames,
  tally,
  tickText,
  walk,
} from '../src/lab/influence.ts';
import {fromScan, openLoopRequest, readOpenLoopDraft, EMPTY} from '../src/lab/openloop.ts';

const point = (cell_type, influence, change, driven = false) => ({
  cell_type,
  neurons: 2,
  influence,
  change,
  target_activity: 1 + change,
  driven,
});

test('an axis holds zero, keeps the order of values and has round ticks', () => {
  for (const log of [false, true]) {
    const a = axis([-180, -0.5, 0, 0.02, 84], log);
    const at = [-180, -0.5, 0, 0.02, 84].map(a.at);
    assert.deepEqual(
      [...at].sort((p, q) => p - q),
      at,
    );
    assert.ok(at[0] > 0 && at[4] < 1);
    assert.ok(a.ticks.includes(0));
    assert.ok(a.ticks.every((t) => a.at(t) >= 0 && a.at(t) <= 1));
  }
  assert.deepEqual(axis([-180, 84], false, 6).ticks, [-150, -100, -50, 0, 50]);
  assert.deepEqual(axis([0, 100], true).ticks, [0, 0.1, 1, 10, 100]);
  // On the log scale each power of ten takes the same room.
  const log = axis([0, 100], true);
  assert.ok(Math.abs(log.at(100) - log.at(10) - (log.at(10) - log.at(1))) < 1e-9);
  assert.ok(Number.isFinite(axis([0, 0], true).at(0)), 'nothing moved');
});

test('the count asks whether types moved the target the way their influence says', () => {
  const points = [
    point('Excites', 10, -0.5), // silenced, so the target falls
    point('Inhibits', -5, 0.2),
    point('Against', 4, 0.3),
    point('Unwired', 0, -0.1), // an effect the wiring does not predict
    point('Tiny', 50, -0.001), // under 1% of the target's activity
    point('Driven', 9, -0.9, true),
  ];
  const data = {points, baseline_target_activity: 1};
  const silence = {mode: 'silence', value: null};
  assert.deepEqual(tally(data, silence), {moved: 4, agree: 2});
  assert.deepEqual(tally(data, {mode: 'activate', value: 1}), {moved: 4, agree: 1});
  // A clamp of 0.05 lowers a type that ran at 0.8, so which way it should move the target is not known.
  assert.equal(expected({mode: 'activate', value: 0.05}), null);
  assert.equal(tally(data, {mode: 'activate', value: 0.05}), null);
  // One spiking run of each type: 1% of the activity is within chance, so nothing is counted.
  assert.equal(tally(data, {...silence, dynamics: 'spiking'}), null);
  assert.equal(expected({mode: 'activate', value: 100, dynamics: 'spiking'}), null);
  assert.deepEqual(tally({points: [], baseline_target_activity: 1}, silence), {moved: 0, agree: 0});
  assert.equal(tally({points, baseline_target_activity: 0}, silence), null);
  assert.equal(expected({mode: 'scale', value: 0.5}), -1);
  assert.equal(expected({mode: 'scale', value: 2}), 1);
  assert.equal(walk(points)[0].cell_type, 'Driven');
  assert.deepEqual(
    outliers(points, 2).map((p) => p.cell_type),
    ['Driven', 'Tiny', 'Excites'],
  );
});

test('names keep inside the frame, clear of each other and of the dots where they can', () => {
  const dots = [
    {name: 'A', x: 50, y: 50},
    {name: 'B', x: 50, y: 50},
    {name: 'Edge', x: 98, y: 50},
    {name: 'Much too long to fit in here', x: 50, y: 20},
  ];
  const placed = placeNames(dots, dots, 100, 100);
  assert.deepEqual(
    placed.map((p) => p.name),
    ['A', 'B', 'Edge'],
  );
  assert.notDeepEqual([placed[0].x, placed[0].y], [placed[1].x, placed[1].y]);
  assert.notEqual(placed[2].anchor, 'start');
  const line = [0, 10, 20, 30, 40].map((d) => ({x: 50 + d, y: 50}));
  assert.equal(placeNames([dots[0]], line, 100, 100)[0].anchor, 'end', 'away from the other dots');
  assert.equal(nearest(dots, 95, 52), 2);
  assert.equal(nearest(dots, 0, 0), null);
  assert.deepEqual([50, -0.05, 0, 1e-5].map(tickText), ['+50', '−0.05', '0', '+1e-5']);
});

test('one type of a scan becomes the same experiment, with every setting of the scan', () => {
  const scan = {
    command: 'open-loop-scan',
    circuit: 'fafb783-dna02',
    parameters: {circuit: 'fafb783-dna02', global_gain: 0.002, synapse_threshold: 7, input_gain: 3},
    target: ['DNa02'],
    drive: [{cell_type: 'LC10a', side: 'left', value: 0.3}],
    mode: 'scale',
    side: 'right',
    value: 0.5,
    ms: 300,
    average_ms: 50,
    seed: 4,
    rows: [],
  };
  const form = {...EMPTY, ...fromScan(scan, 'AOTU025', 'app:x')};
  const wanted = {
    circuit: 'fafb783-dna02',
    suggested: false,
    parameters: {input_gain: 3, synapse_threshold: 7, global_gain: 0.002},
    drive: [{cell_type: 'LC10a', side: 'left', value: 0.3}],
    manipulations: [{name: 'AOTU025', side: 'right', mode: 'scale', value: 0.5}],
    measure: ['DNa02'],
    ms: 300,
    average_ms: 50,
    seed: 4,
  };
  assert.deepEqual(openLoopRequest(form), wanted);
  // The draft a reload reads back asks for the same run.
  assert.deepEqual(openLoopRequest(readOpenLoopDraft(JSON.parse(JSON.stringify(form)))), wanted);
});
