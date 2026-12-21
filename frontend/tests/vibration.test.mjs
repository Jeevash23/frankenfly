import assert from 'node:assert/strict';
import test from 'node:test';
import {against, vibrationControls, vibrationResult} from '../src/lab/vibration.ts';

function example(dev = false) {
  const n = dev ? 5 : 10;
  const rows = Array.from({length: n}, (_, i) => ({
    fly: i + (dev ? 1 : 6),
    amplitude_uv: 2,
    reference_uv: 1,
    direct_uv: 0.2,
    pickup_uv: 0.1,
    other_uv: 0.4,
    neighbor_uv: 1,
    quiet_uv: 0.9,
    phase_lock: 0.95,
    piece_lock: 0.85,
    margin_uv: 1,
    min_projection_uv: 1.2,
    weakest_second_uv: 1.3,
    limiting: 'neighbor_uv',
    rank: 1,
    states: 16,
    repeats: 3,
  }));
  return {
    command: 'leg-vibration',
    phase: dev ? 'development' : 'confirmation',
    status: dev ? 'exploratory' : 'passed',
    n,
    total: n,
    wins: n,
    median_uv: 1,
    interval_uv: [1, 1],
    sign_p: 1 / 2 ** n,
    phase_matches: n,
    timing_matches: n,
    leave_one_out_min_uv: 1,
    rules: dev
      ? {}
      : {
          coverage: true,
          magnitude: true,
          interval: true,
          signs: true,
          phase: true,
          timing: true,
          sensitivity: true,
        },
    rows,
  };
}

test('the largest control fixes the median and decision while individual controls can change', () => {
  const data = example();
  const result = vibrationResult(data);
  assert.equal(result.met, 7);
  assert.equal(result.status, 'pass');
  for (const key of Object.keys(vibrationControls)) {
    const alternative = against(result, key);
    assert.equal(alternative.wins, 10);
    assert.equal(alternative.median, 2 - data.rows[0][key]);
    assert.equal(result.median, 1);
  }
  const early = vibrationResult(example(true));
  assert.equal(early.status, 'exploratory');
  assert.equal(early.met, 0);
});

test('incomplete, nonfinite or inconsistent vibration results are omitted', () => {
  for (const change of [
    (d) => d.rows.pop(),
    (d) => d.rows.reverse(),
    (d) => (d.rows[0].piece_lock = 1.4),
    (d) => (d.rows[0].limiting = 'quiet_uv'),
    (d) => (d.rows[0].margin_uv = 0.1),
    (d) => (d.wins = 0),
    (d) => (d.median_uv = NaN),
    (d) => (d.rows[1].rank = 17),
    (d) => (d.rows[0].other_uv = 2),
    (d) => (d.rows[0].amplitude_uv = Infinity),
    (d) => (d.rules.phase = false),
    (d) => (d.phase = 'development'),
    (d) => (d.interval_uv = [1.2, 1.1]),
    (d) => (d.sign_p = 0.7),
    (d) => (d.status = 'failed'),
    (d) => (d.rows[0].quiet_uv = -5),
    (d) => (d.timing_matches = 9),
    (d) => (d.phase_matches = 1),
  ]) {
    const d = example();
    change(d);
    assert.equal(vibrationResult(d), null, String(change));
  }
});
