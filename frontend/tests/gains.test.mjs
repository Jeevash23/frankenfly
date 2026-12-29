import test from 'node:test';
import assert from 'node:assert/strict';
import {drawnRows, gainAt, gainsRequest, isGains} from '../src/lab/gains.ts';

const row = (cell_type, extra = {}) => ({
  cell_type,
  neurons: 2,
  driven: false,
  manipulated_type: false,
  baseline: [1, 2, 3],
  manipulated: [0, 1, 2],
  ...extra,
});
const report = {
  command: 'open-loop-gains',
  gain: 0.001,
  gains: [0.0005, 0.001, 0.004],
  drive: [],
  interventions: [],
  rows: [row('Odor', {driven: true}), row('KC', {manipulated_type: true}), row('MBON'), row('LN')],
};

test('gains sit on a log axis and findings are drawn before the types set by hand', () => {
  assert.equal(gainAt([0.25, 1, 4], 1), 0.5);
  assert.ok(Math.abs(gainAt(report.gains, 0.001) - 1 / 3) < 1e-9);
  assert.deepEqual(
    drawnRows(report.rows, 3).map((r) => r.cell_type),
    ['MBON', 'LN', 'Odor'],
  );
});

test('a damaged gains report is not drawn', () => {
  assert.ok(isGains(report));
  for (const wrong of [
    null,
    {...report, command: 'open-loop'},
    {...report, gain: 0.002},
    {...report, gains: [0.001]},
    {...report, gains: [0.001, 0.0005, 0.004]},
    {...report, rows: [row('A', {baseline: [1, 2]})]},
    {...report, rows: [row('A', {manipulated: [1, 2, null]})]},
  ])
    assert.equal(isGains(wrong), false);
});

test('a result asks for itself at other gains, and only when it has a gain to change', () => {
  const result = {
    circuit: 'c',
    dynamics: 'rate',
    parameters: {circuit: 'c', global_gain: 0.002, synapse_threshold: 7, dynamics: 'rate'},
    drive: [{cell_type: 'Odor', side: 'left', value: 0.3}],
    interventions: [
      {cell_type: 'KC', side: 'both', mode: 'silence', value: null, neurons: 9, effect: 'x'},
      {cell_type: 'LN', side: 'right', mode: 'scale', value: 0.5},
    ],
    rows: Array.from({length: 20}, (_, i) => row(`T${i}`)),
    ms: 300,
    average_ms: 50,
    seed: 3,
  };
  assert.deepEqual(gainsRequest(result), {
    circuit: 'c',
    suggested: false,
    parameters: {global_gain: 0.002, synapse_threshold: 7, dynamics: 'rate'},
    drive: [{cell_type: 'Odor', side: 'left', value: 0.3}],
    manipulations: [
      {name: 'KC', side: 'both', mode: 'silence'},
      {name: 'LN', side: 'right', mode: 'scale', value: 0.5},
    ],
    measure: Array.from({length: 12}, (_, i) => `T${i}`),
    ms: 300,
    average_ms: 50,
    seed: 3,
  });
  assert.equal(gainsRequest({...result, dynamics: 'spiking'}), null);
  assert.equal(gainsRequest({...result, standing: [{}]}), null);
  assert.equal(gainsRequest({...result, fitted_state: {text: 'x'}}), null);
  assert.equal(gainsRequest({...result, parameters: {}}), null);
});
