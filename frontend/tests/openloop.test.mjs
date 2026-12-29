import test from 'node:test';
import assert from 'node:assert/strict';
import {
  EMPTY,
  chosenParameters,
  formProblem,
  openLoopRequest,
  scanRequest,
  startFor,
} from '../src/lab/openloop.ts';

test('each brain starts from a small working example, and any other brain from nothing', () => {
  const fly = startFor({name: 'fafb783-dna02', species: null});
  assert.equal(fly.drive.length, 6);
  assert.deepEqual(fly.changes, [{name: 'AOTU025', side: 'both', mode: 'silence', value: 0}]);
  assert.deepEqual(fly.target, ['DNa02']);
  const larva = startFor({
    name: 'larva-winding2023',
    species: 'Drosophila melanogaster (first-instar larva)',
    suggested_parameters: {other_transmitters: 'excitatory'},
  });
  assert.equal(larva.suggested, true);
  assert.equal(larva.threshold, '1');
  assert.deepEqual(larva.target, ['MBON / MBON-e1']);
  const worm = startFor({name: 'celegans-witvliet2021', species: 'Caenorhabditis elegans'});
  assert.deepEqual(worm.drive, []);
  assert.equal(worm.suggested, false);
  // The whole brain has no small example.
  assert.deepEqual(startFor({name: 'fafb783-whole-brain', species: null}).drive, []);
});

test('a request sends only the parameters the reader set, and no value for silencing', () => {
  const form = {
    ...EMPTY,
    circuit: 'fafb783-dna02',
    drive: [{cell_type: ' LC10a ', side: 'both', value: 0.5}],
    changes: [
      {name: 'AOTU025', side: 'both', mode: 'silence', value: 0},
      {name: 'PS049', side: 'left', mode: 'scale', value: 0.5},
    ],
    measure: ['DNa02'],
    target: ['DNa02'],
    threshold: '1',
  };
  assert.deepEqual(chosenParameters(form), {synapse_threshold: 1});
  assert.equal(chosenParameters(EMPTY), undefined);
  const one = openLoopRequest(form);
  assert.deepEqual(one.drive, [{cell_type: 'LC10a', side: 'both', value: 0.5}]);
  assert.deepEqual(one.manipulations, [
    {name: 'AOTU025', side: 'both', mode: 'silence'},
    {name: 'PS049', side: 'left', mode: 'scale', value: 0.5},
  ]);
  assert.equal(one.ms, 500);
  const scan = scanRequest({...form, scanMode: 'silence'});
  assert.equal(scan.value, null);
  assert.equal(scanRequest({...form, scanMode: 'scale', scanValue: 2}).value, 2);
  assert.equal(scan.workers, 2);
});

test('the form says what stops it, one sentence at a time', () => {
  const base = {...EMPTY, circuit: 'x', drive: [{cell_type: 'A', side: 'both', value: 0.5}]};
  assert.equal(formProblem({...EMPTY}), 'Choose a brain.');
  assert.equal(formProblem(base), null);
  assert.match(
    formProblem({...base, changes: [{name: '', side: 'both', mode: 'silence', value: 0}]}),
    /every change/,
  );
  assert.match(formProblem({...base, kind: 'scan'}), /target/);
  assert.match(formProblem({...base, averageMs: 900}), /averaging window/);
  assert.match(formProblem({...base, threshold: '0'}), /threshold/);
  assert.match(formProblem({...base, threshold: '2.5'}), /threshold/);
  assert.match(formProblem({...base, gain: '-1'}), /gain/);
  const scaled = {name: 'KC', side: 'both', mode: 'scale', value: -1};
  assert.equal(
    formProblem({...base, changes: [scaled]}),
    'Give the change of KC a value from 0 to 500.',
  );
});
