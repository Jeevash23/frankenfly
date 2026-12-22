import assert from 'node:assert/strict';
import test from 'node:test';
import {steeringResult, steeringComparison, spikeResult} from '../src/lab/pfl3.ts';

function study(development = false) {
  const means = {
    bilateral: [9, 6],
    motion_13: [10, 7],
    zero: [15, 11],
    red_0_w13: [12, 8],
    common_0_w13: [12, 8],
    stale_0_w13: [12, 8],
    reversed_long: [13, 10],
    left_0_w13: [9.25, 7],
    right_0_w13: [12, 5.9],
    linear_green: [8, 5],
  };
  const rows = Object.entries(means).flatMap(([method, [rmse, mae]]) =>
    Array.from({length: 5}, (_, j) => ({
      method,
      windows: 30000,
      fly: j + (development ? 1 : 6),
      label: 'Test ' + method,
      rmse,
      mae,
    })),
  );
  const parts = Object.fromEntries(
    ['turn_0', 'turn_15', 'turn_40', 'turn_90', 'turn_180', 'first', 'second', 'steady'].map(
      (k) => [
        k,
        {
          abs_y: 2,
          abs_p: 4,
          n: 30000,
          errors: {motion_13: [4, 3], bilateral: [3, 2]},
          matched_gain: [1, 1],
        },
      ],
    ),
  );
  return {
    command: 'pfl3-steering',
    phase: development ? 'development' : 'confirmation',
    n: 5,
    sessions: 9,
    controls: 1404,
    means,
    rows,
    excluded: {},
    parts,
    windows: 150000,
    gain: [0.25, -0.1],
    joint: -0.1,
    joint_interval: [-0.1, -0.1],
    matched_gain: [1, 1],
    matched_interval: [
      [1, 1],
      [1, 1],
    ],
    leave_one_out_min: [1, 1],
    both: 5,
    best: ['left_0_w13', 'right_0_w13'],
    status: development ? 'exploratory' : 'failed',
    checks: development
      ? {}
      : {
          coverage: true,
          strongest: false,
          matched: true,
          interval: true,
          flies: true,
          sensitivity: true,
          timing: true,
        },
  };
}

test('one prediction faces separate best controls and keeps its verdict when changing the view', () => {
  const result = steeringResult(study());
  assert.equal(result.status, 'Did not pass');
  assert.equal(result.checks, 6);
  assert.deepEqual(result.flies, [6, 7, 8, 9, 10]);
  const rmse = steeringComparison(result, 'best', 0),
    mae = steeringComparison(result, 'best', 1);
  assert.equal(rmse.label, 'Test left_0_w13');
  assert.equal(mae.label, 'Test right_0_w13');
  assert.equal(rmse.wins, 5);
  assert.equal(mae.wins, 0);
  assert.equal(steeringComparison(result, 'motion_13', 1).wins, 5);
  assert.equal(result.gain[1], -0.1);
  assert.equal(result.slices.length, 5);
  const early = steeringResult(study(true));
  assert.equal(early.status, 'Development only');
  assert.equal(early.checks, 0);
});
test('only a consistent steering summary can display a pass', () => {
  const d = study();
  d.rows
    .filter((r) => r.method === 'right_0_w13')
    .forEach((r) => {
      r.mae = 6.5;
    });
  d.means.right_0_w13[1] = 6.5;
  d.gain[1] = 0.5;
  d.joint = 0.25;
  d.joint_interval = [0.25, 0.25];
  d.status = 'passed';
  d.checks.strongest = true;
  assert.equal(steeringResult(d).checks, 7);
  for (const key of Object.keys(d.checks)) {
    const copy = structuredClone(d);
    copy.checks[key] = false;
    assert.equal(steeringResult(copy), null);
  }
});
test('partial, duplicate, mislabeled or numerically inconsistent reports use the plain text fallback', () => {
  for (const edit of [
    (d) => d.rows.pop(),
    (d) => {
      d.rows[0].fly = 7;
    },
    (d) => {
      d.status = 'passed';
    },
    (d) => {
      d.gain[0] = 0.5;
    },
    (d) => {
      d.means.zero[1] = NaN;
    },
    (d) => {
      d.rows[0].windows = 1;
    },
    (d) => {
      d.best[1] = 'bilateral';
    },
    (d) => {
      d.best[1] = 'linear_green';
    },
    (d) => {
      d.parts.turn_0.n = 55;
    },
    (d) => {
      d.parts.turn_0.matched_gain[1] = -1;
    },
    (d) => {
      d.excluded.x = 'timing';
    },
    (d) => {
      d.phase = 'development';
    },
    (d) => {
      d.leave_one_out_min[0] = 0;
    },
    (d) => {
      d.parts.first.matched_gain[0] = -1;
    },
    (d) => {
      d.matched_interval[1][0] = 0;
    },
    (d) => {
      d.both = 0;
    },
    (d) => {
      d.rows[0].label = '';
    },
    (d) => {
      d.checks.interval = false;
    },
    (d) => {
      d.controls = 1;
    },
  ]) {
    const d = study();
    edit(d);
    assert.equal(steeringResult(d), null, edit.toString());
  }
  assert.equal(steeringResult(null), null);
});

function spikes() {
  const names = ['2021_07_12_0008', '2021_07_09_0003'];
  return {
    command: 'spike-latency',
    phase: 'development',
    status: 'exploratory',
    tolerance_ms: 1,
    checks: names.map((recording) => ({
      recording,
      bins: 50,
      matched_bins: 50,
      offline: {reference: 10, detected: 10, exact: 10},
    })),
    rows: names.flatMap((recording) =>
      [15, 25, 45, 65].map((latency_ms) => ({
        recording,
        latency_ms,
        hits: 9,
        reference: 10,
        detected: 10,
        exact: 7,
        precision: 0.9,
        recall: 0.9,
        f1: 0.9,
        prefix_checks: 4,
      })),
    ),
  };
}
test('spike latency requires all four delays in both reference recordings', () => {
  assert.equal(spikeResult(spikes()).length, 8);
  for (const edit of [
    (s) => {
      s.rows[1].latency_ms = 15;
    },
    (s) => {
      s.rows[0].hits = 11;
    },
    (s) => {
      s.rows[3].f1 = 0.8;
    },
    (s) => {
      s.rows[7].prefix_checks = 0;
    },
    (s) => {
      s.checks[1].matched_bins = 2;
    },
    (s) => {
      s.phase = 'confirmation';
    },
    (s) => {
      s.checks[0].offline.exact = 8;
    },
    (s) => {
      s.status = 'passed';
    },
    (s) => {
      s.rows[4].recording = 'other';
    },
  ]) {
    const s = spikes();
    edit(s);
    assert.equal(spikeResult(s), null);
  }
});

test('only internally consistent post-decision comparisons appear next to the sealed result', () => {
  const d = study();
  const view = {
    total: 1404,
    scope: 'post_decision',
    lower_rmse: 0,
    lower_mae: 3,
    lower_both: 0,
    frontier: [
      {method: 'left_0_w13', label: 'Left', rmse: 9.25, mae: 7},
      {method: 'right_0_w13', label: 'Right', rmse: 12, mae: 5.9},
    ],
  };
  const result = steeringResult({...d, tradeoff: view});
  assert.equal(result.tradeoff.frontier.length, 2);
  assert.equal(result.status, 'Did not pass');
  assert.equal(steeringResult(d).tradeoff, null);
  assert.equal(steeringResult({...study(true), tradeoff: view}).tradeoff, null);
  for (const edit of [
    (t) => {
      t.scope = 'confirmation';
    },
    (t) => {
      t.lower_both = 1;
    },
    (t) => {
      t.lower_mae = 0;
    },
    (t) => {
      t.lower_mae = 1405;
    },
    (t) => {
      t.frontier.reverse();
    },
    (t) => {
      t.frontier[0].rmse = 10;
    },
    (t) => {
      t.frontier[1].method = 'both_long';
    },
    (t) => {
      t.frontier[1].mae = 5.8;
    },
    (t) => {
      t.frontier[1].method = 'left_0_w13';
    },
    (t) => {
      t.frontier[0].mae = NaN;
    },
  ]) {
    const bad = structuredClone(view);
    edit(bad);
    const shown = steeringResult({...d, tradeoff: bad});
    assert.equal(shown.tradeoff, null, edit.toString());
    assert.equal(shown.status, result.status);
  }
});
