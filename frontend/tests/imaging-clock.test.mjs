import assert from 'node:assert/strict';
import test from 'node:test';
import {imagingClock} from '../src/lab/imagingClock.ts';

function report() {
  return {
    command: 'imaging-clock',
    phase: 'development',
    status: 'timing_check',
    fly: 'f1',
    horizon_ms: 150,
    guard_ms: 75,
    samples: 100,
    stacks: 18,
    reconstructed: 14,
    checked: 12,
    channels: 48,
    planes: 4,
    plane_ms: 60,
    max_difference: 1e-10,
    delays_ms: {
      last_plane: {min: 90, median: 200, max: 330},
      end: {min: 150, median: 260, max: 390},
      guarded: {min: 225, median: 335, max: 465},
    },
    camera: {
      frames: 1000,
      consecutive: 989,
      gaps: 10,
      resets: 1,
      centered_tested: 90,
      centered_matches: 85,
    },
    rows: [
      {horizon_ms: 0, last_plane: 100, end: 100, guarded: 100},
      {horizon_ms: 150, last_plane: 75, end: 99, guarded: 100},
      {horizon_ms: 500, last_plane: 0, end: 0, guarded: 0},
    ],
  };
}
test('clock data keep exact per-horizon counts and camera coverage', () => {
  const d = report();
  assert.deepEqual(imagingClock(d), d);
  assert.equal(imagingClock(d).rows[1].last_plane, 75);
});

test('a missing target, partial rows, reversed time or understated timing delay cannot show a plot', () => {
  for (const x of [null, false, [], {}, '150', 13, {command: 'imaging-clock'}])
    assert.equal(imagingClock(x), null);
  for (const alter of [
    (d) => (d.guard_ms = -1),
    (d) => (d.guard_ms = 0),
    (d) => (d.horizon_ms = 120),
    (d) => (d.fly = 'f3'),
    (d) => (d.rows[2].end = 101),
    (d) => (d.rows[1].last_plane = 100),
    (d) => (d.rows[1].guarded = 99),
    (d) => (d.rows[1].end = null),
    (d) => (d.rows[0] = null),
    (d) => d.rows.reverse(),
    (d) => (d.delays_ms.end.median = 220),
    (d) => (d.delays_ms.end.max = NaN),
    (d) => (d.delays_ms.last_plane = null),
    (d) => (d.delays_ms = null),
    (d) => (d.rows[2].guarded = 1),
    (d) => (d.rows[0].last_plane = 0),
    (d) => (d.camera.frames = 5),
    (d) => (d.camera.gaps = -1),
    (d) => (d.camera.centered_matches = 91),
    (d) => (d.max_difference = 1),
    (d) => (d.checked = 18),
    (d) => (d.planes = 0),
    (d) => (d.samples = 1e40),
  ]) {
    const d = report();
    alter(d);
    assert.equal(imagingClock(d), null, String(alter));
  }
});
test('a zero buffer preserves exposure-end counts exactly', () => {
  const d = report();
  d.guard_ms = 0;
  d.delays_ms.guarded = {...d.delays_ms.end};
  for (const row of d.rows) row.guarded = row.end;
  assert.ok(imagingClock(d));
  d.rows[1].guarded = 100;
  assert.equal(imagingClock(d), null);
});
