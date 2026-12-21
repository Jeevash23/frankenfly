import test from 'node:test';
import assert from 'node:assert/strict';
import {asRecorded, mazeChange, legs, legComparisons} from '../src/lab/recorded.ts';

const row = {
  cohort: 'One',
  records: 15,
  choices: 2010,
  updated_loss: 0.5,
  reference_loss: 0.625,
  reference_brier: 0.25,
  updated_brier: 0.1875,
  reference_accuracy: 0.625,
  updated_accuracy: 0.5,
};
const report = {
  command: 'maze-study',
  phase: 'confirmation',
  status: 'fail',
  rows: [row, {...row, cohort: 'Two'}, {...row, cohort: 'Three'}],
};

test('maze gains favor smaller errors and larger accuracy', () => {
  const view = asRecorded('maze-study', report);
  assert.equal(view.kind, 'maze');
  assert.equal(view.status, 'fail');
  assert.equal(mazeChange(row, 'loss').gain, 0.125);
  assert.equal(mazeChange(row, 'brier').gain, 0.0625);
  assert.equal(mazeChange(row, 'accuracy').gain, -0.125);
});

test('unknown, incomplete and mixed study summaries keep their original Markdown', () => {
  for (const bad of [
    null,
    {},
    [],
    {...report, phase: 'development'},
    {...report, rows: [row, row]},
    {...report, status: 'inconclusive'},
    {...report, rows: [{...row, choices: 0}]},
    {...report, rows: [{...row, updated_loss: Infinity}]},
    {...report, rows: [{...row, reference_accuracy: -1}]},
  ]) {
    assert.equal(asRecorded('maze-study', bad), null);
  }
  assert.equal(asRecorded('motor-study', report), null);
});

test('observed decreases are valid. Predicted shares sum to one within each line', () => {
  const r = {line: 'A', flies: 8, pulses: 80};
  for (const method of ['change', 'signed', 'unsigned', 'direct']) {
    for (const leg of legs) r[method + '_' + leg] = method === 'change' ? -0.03 : 1 / 3;
  }
  const template = {
    command: 'leg-response',
    phase: 'development',
    status: 'exploratory',
    rows: [r],
  };
  assert.equal(asRecorded('leg-response', template).kind, 'legs');
  for (const defect of [
    {change_front_leg: NaN},
    {signed_hind_leg: -0.5},
    {direct_middle_leg: 2 / 3},
    {unsigned_front_leg: undefined},
    {line: ''},
    {pulses: -1},
  ]) {
    assert.equal(asRecorded('leg-response', {...template, rows: [{...r, ...defect}]}), null);
  }
});

test('a partial maze shows only as inconclusive with an ordered failure record', () => {
  const stopped = {
    ...report,
    status: 'inconclusive',
    completed: ['One'],
    required: ['One', 'Two', 'Three'],
    failure: {type: 'ValueError'},
    rows: [row],
  };
  assert.equal(asRecorded('maze-study', stopped).status, 'inconclusive');
  for (const wrong of [
    {status: 'pass'},
    {status: 'fail'},
    {completed: []},
    {required: ['Other', 'Two', 'Three']},
    {failure: null},
  ])
    assert.equal(asRecorded('maze-study', {...stopped, ...wrong}), null);
});

test('pattern agreement uses the same scale for measured, unsigned, direct and functional comparisons', () => {
  const summary = {
    command: 'leg-response',
    scores: {signed: {similarity: 0.3, direct: 0.6}, unsigned: {similarity: -0.06}},
    baselines: {grooming: 0.74},
  };
  assert.deepEqual(
    legComparisons(summary).map((v) => v.value),
    [0.3, -0.06, 0.6, 0.74],
  );
  for (const change of [
    {scores: 1},
    {baselines: {grooming: 2}},
    {command: 'maze-study'},
    {baselines: {}},
  ])
    assert.deepEqual(legComparisons({...summary, ...change}), []);
});
