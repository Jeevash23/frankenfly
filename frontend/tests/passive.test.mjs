import test from 'node:test';
import assert from 'node:assert/strict';
import {alternatives, passiveResult, passiveComparison} from '../src/lab/passive.ts';

function example() {
  const ids = [8, 9, 10, 12, 13, 14, 15];
  const scores = Object.fromEntries(Object.keys(alternatives).map((k) => [k, [0.6, 0.4]]));
  Object.assign(scores, {
    matched: [0.49, 0.33],
    neighbor: [0.5, 0.39],
    copy: [0.4, 0.31],
    onset: [0.35, 0.3],
    onset_repeat: [0.34, 0.25],
  });
  const means = Object.fromEntries(
    Object.entries(scores).map(([k, [rmse, mae]]) => [k, {rmse, mae}]),
  );
  const records = ids.map((fly) => ({
    fly,
    steps: 22,
    fps: fly < 12 ? 75 : 50,
    gain: 0.01,
    scores: structuredClone(scores),
  }));
  const rows = records.map(({scores, ...meta}) => ({
    ...meta,
    ...Object.fromEntries(Object.entries(scores).map(([k, v]) => [k, v[0]])),
    matched_mae: 0.33,
  }));
  const rules = {
    coverage: true,
    minimum: false,
    interval: false,
    tails: false,
    absolute: true,
    consistency: true,
    influence: false,
    timing: true,
    assignment: true,
    simple: false,
    onset: true,
  };
  return {
    command: 'leg-voltage',
    status: 'fail',
    phase: 'confirmation',
    n: 7,
    pairs: 154,
    wins: 7,
    gain: 0.01,
    interval: [-0.01, 0.04],
    best: 'neighbor',
    rules,
    records,
    rows,
    means,
  };
}

test('each voltage comparison keeps the planned recording set and primary decision', () => {
  const result = passiveResult(example());
  assert.equal(result.status, 'fail');
  assert.equal(result.met, 6);
  assert.equal(passiveComparison(result, result.best, 'rmse').wins, 7);
  assert.equal(passiveComparison(result, 'copy', 'mae').wins, 0);
  const onset = passiveComparison(result, 'onset', 'mae');
  assert.equal(onset.after, true);
  assert.equal(onset.wins, 7);
  assert.equal(onset.candidate, 0.25);
  assert.equal(result.gain, 0.01);
  assert.deepEqual(result.interval, [-0.01, 0.04]);
});

test('damaged or incomplete voltage comparisons fall back to the saved text', () => {
  for (const change of [
    (r) => {
      r.status = 'pass';
    },
    (r) => {
      r.phase = 'development';
    },
    (r) => {
      r.pairs = 153;
    },
    (r) => {
      r.best = 'movement';
    },
    (r) => {
      r.wins = 5;
    },
    (r) => {
      r.interval.reverse();
    },
    (r) => {
      r.rules.minimum = true;
    },
    (r) => {
      r.rows[2].gain = 0.3;
    },
    (r) => {
      r.records[0].scores.matched = [NaN, 0.33];
    },
    (r) => {
      r.records[0].scores.matched[1] = 0.9;
    },
    (r) => {
      r.records[2].fly = 11;
    },
    (r) => {
      r.rows.pop();
    },
    (r) => {
      r.means.neighbor.rmse = 1;
    },
    (r) => {
      r.records[2].fly = r.rows[2].fly = 8;
    },
    (r) => {
      delete r.rules.assignment;
    },
    (r) => {
      r.rows[0].fps = 60;
    },
  ]) {
    const data = example();
    change(data);
    assert.equal(passiveResult(data), null);
  }
});
