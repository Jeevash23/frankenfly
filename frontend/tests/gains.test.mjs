import test from 'node:test';
import assert from 'node:assert/strict';
import {
  defaultGains,
  drawnRows,
  gainAt,
  gainLabels,
  gainsRequest,
  gainsWords,
  isGains,
} from '../src/lab/gains.ts';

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

test('the button says how many gains it runs, also near the largest gain the model takes', () => {
  assert.equal(defaultGains(0.001).length, 9);
  assert.equal(
    gainsWords(0.001),
    'This runs the same experiment at 9 gains, from a quarter of that to four times it.',
  );
  // The human cortex runs at 0.8: 0.2, 0.28, 0.4, 0.57 and 0.8.
  assert.equal(defaultGains(0.8).length, 5);
  assert.equal(
    gainsWords(0.8),
    'This runs the same experiment at 5 gains, from a quarter of that to its own. The model takes no gain above 1.',
  );
  assert.match(gainsWords(0.4), /at 7 gains, from a quarter of that to 0\.800\./);
});

test('the numbers under the gain axis stay inside the frame and apart', () => {
  const at = (gains, own) =>
    gainLabels(gains, own, 50, 250).map((l) => [l.text, Math.round(l.x), l.anchor]);
  assert.deepEqual(at([0.25, 0.5, 1], 0.5), [
    ['0.250', 50, 'start'],
    ['1.00', 300, 'end'],
    ['0.500', 175, 'middle'],
  ]);
  assert.deepEqual(at([0.2, 0.4, 0.8], 0.8), [
    ['0.200', 50, 'start'],
    ['0.800', 300, 'end'],
  ]);
  // An end that would touch the experiment's own gain gives way to it.
  assert.deepEqual(at([0.0009, 0.001, 0.1], 0.001), [
    ['0.100', 300, 'end'],
    ['0.0010', 50, 'start'],
  ]);
});
