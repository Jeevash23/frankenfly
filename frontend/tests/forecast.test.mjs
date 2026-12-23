import test from 'node:test';
import assert from 'node:assert/strict';
import {asWiring, errorRanges} from '../src/lab/forecast.ts';

function example() {
  const stat = {n: 98, mean: 12, p_lower: 0.13, quantiles: {0.025: 9, 0.975: 14}};
  const families = Object.fromEntries(
    ['weights', 'degree', 'target', 'sign'].map((k) => [k, {rmse: stat, mae: stat}]),
  );
  const group = {
    units: 3,
    windows: 55,
    p_joint: 0.13,
    p_worst: 0.14,
    beats_own: false,
    measured: {rmse: 10, mae: 8},
    own: {rmse: 9, mae: 7},
    zero: {rmse: 20, mae: 18},
    families,
  };
  return {
    version: 1,
    exploratory: true,
    seed: 10,
    draws_per_family: 99,
    own: 'same leg',
    groups: {main: group},
  };
}

test('forecast picture only accepts complete comparisons and finite ranges', () => {
  const w = example();
  assert.equal(asWiring('motor-study', w), w);
  assert.equal(asWiring('cord-transfer', w), w);
  assert.equal(asWiring('fit', w), null);
  assert.equal(asWiring('single-transfer', {}), null);
  delete w.groups.main.families.target;
  assert.equal(asWiring('motor-study', w), null);
  const bad = example();
  bad.groups.main.families.sign.mae.quantiles['0.025'] = Infinity;
  assert.equal(asWiring('motor-study', bad), null);
});

test('ranges center measured wiring and use signed control differences', () => {
  const group = example().groups.main;
  const {rows, span, position} = errorRanges(group, 'rmse');
  assert.equal(rows.length, 5);
  assert.equal(rows[0].p, null);
  assert.equal(rows[0].delta, -1);
  assert.equal(rows[1].delta, 2);
  assert.equal(rows[1].low, -1);
  assert.equal(rows[1].high, 4);
  assert.equal(position(0), 50);
  assert.equal(span, 4);
  assert.equal(errorRanges(group, 'mae').rows[1].delta, 4);
});
