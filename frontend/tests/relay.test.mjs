import assert from 'node:assert/strict';
import test from 'node:test';
import {references, shuffleNames, legNames, relayResult, relayLoss} from '../src/lab/relay.ts';

function example(early = false) {
  const truth = [0.3, -0.3, 0, 0, 0, 0];
  const n = 71;
  const sides = early ? 2 : 1;
  const rms = Math.sqrt(0.03);
  const o = Array.from({length: sides}, () => [...truth]);
  const rows = Array.from({length: n}, (_, i) => ({
    name: 'DNa' + String(i).padStart(2, '0'),
    prediction: structuredClone(o),
    profile: structuredClone(o),
    source_relays: [20, 23],
    target_relays: early ? [20, 23] : [12, 11],
    rmse: 0,
    mae: 0,
    both: true,
    own_rmse: rms,
    own_mae: 0.1,
  }));
  const methods = Object.fromEntries(
    [...references, 'measured', 'raw'].map((k) => [k, {label: k, rmse: rms, mae: 0.1}]),
  );
  methods.measured = {label: 'Signed', rmse: 0, mae: 0};
  methods.counts = {label: 'Counts', rmse: rms / 2, mae: 0.05};
  const draws = early ? 39 : 499;
  const p = 1 / (draws + 1);
  const families = Object.fromEntries(
    shuffleNames.map((label) => [
      label,
      {
        label,
        mean: [0.1, 0.09],
        best: [0.08, 0.07],
        wins: [0, 0],
        p: [p, p],
        joint: p,
        holm: 8 * p,
      },
    ]),
  );
  const gain = [rms / 2, 0.05];
  const review = {
    scope: 'post_decision',
    reference: 'counts',
    wins: [71, 71],
    both: 71,
    neither: 0,
    leave_one_min: gain,
    drop: {5: gain, 10: gain},
    predictions: rows.map(() => truth.map((t) => t / 2)),
  };
  return {
    command: 'relay-map',
    n,
    draws,
    rows,
    methods,
    families,
    legs: [...legNames],
    supported: n,
    both: n,
    best: ['counts', 'counts'],
    gain,
    joint: 0.05,
    status: early ? 'exploratory' : 'passed',
    phase: early ? 'development' : 'confirmation',
    checks: {
      coverage: true,
      references: true,
      shuffles: true,
      margin: true,
      breadth: true,
      influence: true,
      glutamate: true,
    },
    robust: {drop_ten: [rms, 0.1], without_four: [rms, 0.1]},
    no_glutamate: {measured: [0, 0], own: [rms, 0.1]},
    ...(early ? {} : {review}),
  };
}

test('the two mirror directions stay separate from the frozen target', () => {
  for (const early of [true, false]) {
    const d = example(early);
    assert.equal(relayResult(d), d);
    assert.equal(d.rows[0].profile.length, early ? 2 : 1);
    d.phase = early ? 'confirmation' : 'development';
    assert.equal(relayResult(d), null);
  }
  assert.deepEqual(relayLoss([1, 1, -2], [0, 0, 0]), [Math.sqrt(2), 4 / 3]);
});

test('respect the recorded verdict, even with a small positive gain', () => {
  const d = example();
  d.status = 'failed';
  assert.equal(relayResult(d), null);
  d.checks.influence = false;
  d.robust.drop_ten[0] = -0.05;
  assert.equal(relayResult(d), d);
  delete d.review;
  assert.equal(relayResult(d), d);
});

test('reject stale controls, mixed types, truncated tables, nonfinite values and false gains', () => {
  for (const change of [
    (d) => d.rows.pop(),
    (d) => (d.rows[0].name = d.rows[1].name),
    (d) => (d.draws = 0),
    (d) => (d.families.weights.holm = 0),
    (d) => (d.families.weights.wins = [1, 0]),
    (d) => (d.families.identity.best = [0.8, 0.2]),
    (d) => (d.methods.own.rmse = 0.8),
    (d) => (d.gain = [0, 0.05]),
    (d) => (d.rows[0].profile[0][3] = Infinity),
    (d) => d.rows[0].prediction[0].pop(),
    (d) => (d.methods.binary.mae = 0.02),
    (d) => (d.both = 19),
    (d) => (d.methods.direct = undefined),
    (d) => (d.checks.glutamate = false),
    (d) => d.legs.reverse(),
    (d) => (d.review.drop[5] = [0, 0]),
    (d) => d.review.predictions[0].reverse(),
    (d) => (d.review.scope = 'primary'),
    (d) => (d.review.both = 70),
  ]) {
    const d = example();
    change(d);
    assert.equal(relayResult(d), null, String(change));
  }
  for (const d of [false, 0, null, {}, {command: 'relay-map'}]) assert.equal(relayResult(d), null);
});
