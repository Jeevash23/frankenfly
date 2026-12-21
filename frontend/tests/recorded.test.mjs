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

test('odor study preserves the frozen status and checks the paired error calculation', () => {
  const summary = {
    command: 'odor-rank',
    phase: 'confirmation',
    status: 'fail',
    flies: 9,
    dates: 7,
    channels: {cell: {gain: 0.0009, interval: [-0.0001, 0.002]}},
    rules: {
      'gain_at_least_0.001': false,
      positive_interval: false,
      two_thirds_of_flies: true,
      lower_absolute_error: true,
      beats_baselines: true,
      matched_controls: true,
      survives_background_subtraction: true,
    },
    rows: Array.from({length: 9}, (_, i) => ({
      fly: 'g' + i,
      date: '2025-01-0' + ((i % 7) + 1),
      odors: 12,
      combined: 0.26,
      specific: i < 6 ? 0.262 : 0.2587,
      general: 0.27,
      optical: 0.28,
      two_ranks: 0.262,
    })),
  };
  const study = asRecorded('odor-rank', summary);
  assert.equal(study.kind, 'odor');
  assert.equal(study.met, 5);
  assert.deepEqual(study.interval, [-0.0001, 0.002]);
  for (const change of [
    {status: 'pass'},
    {phase: 'development'},
    {flies: 8},
    {dates: 6},
    {channels: {cell: {gain: 0.002, interval: [-0.0001, 0.002]}}},
    {channels: {cell: {gain: 0.0009, interval: [0.0001, -0.002]}}},
    {rows: summary.rows.slice(0, 7)},
    {rows: summary.rows.map((r) => ({...r, fly: 'one'}))},
    {rows: summary.rows.map((r) => ({...r, optical: Infinity}))},
    {rows: summary.rows.map((r) => ({...r, general: 0.25}))},
    {rules: {...summary.rules, positive_interval: true}},
  ]) {
    assert.equal(asRecorded('odor-rank', {...summary, ...change}), null);
  }
  assert.equal(asRecorded('leg-response', summary), null);
});

test('cross-study summaries verify the reference winner across all recording averages', () => {
  const rows = Array.from({length: 6}, (_, i) => ({
    recording: '11010' + Math.min(i, 4) + '_' + i,
    group: '11010' + Math.min(i, 4),
    odors: 7,
    combined: 0.25,
    specific: 0.26,
    general: 0.27,
    peak_adjusted: 0.2505,
    specific_plain: 0.28,
    general_plain: 0.29,
    specific_no_blank: 0.28,
    general_no_blank: 0.27,
    optical: 0.28,
    pre: 0.29,
    same_rank: 0.27,
    other_mean: 0.28,
    detected: 0.26,
    repeat: 0.3,
    zero: 0.29,
    two_ranks: 0.251,
  }));
  const input = {
    study: 'cross-study',
    command: 'odor-rank',
    status: 'fail',
    phase: 'confirmation',
    records: 6,
    dates: 5,
    rows,
    nominal: {gain: 0.0005, best: 'peak_adjusted', interval: [-0.001, 0.002]},
    rules: {
      'gain_at_least_0.001': false,
      positive_interval: false,
      consistent: true,
      absolute: false,
      influence: false,
      controls: true,
      timing: true,
    },
  };
  const view = asRecorded('odor-rank', input);
  assert.equal(view.external, 'Same odor, blank and peak criterion');
  assert.equal(view.rows[0].strongest, 0.2505);
  assert.equal(view.met, 3);
  for (const change of [
    {rows: rows.map((r) => ({...r, other_mean: 0.24}))},
    {rows: rows.map((r) => ({...r, recording: 'wrong'}))},
    {rows: rows.map((r) => ({...r, peak_adjusted: undefined}))},
    {status: 'pass'},
    {study: 'unknown'},
    {nominal: {...input.nominal, best: '__proto__'}},
    {nominal: {...input.nominal, best: 'general'}},
    {nominal: {...input.nominal, best: 'combined'}},
  ])
    assert.equal(asRecorded('odor-rank', {...input, ...change}), null);
});
