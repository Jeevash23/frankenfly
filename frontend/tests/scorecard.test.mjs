import test from 'node:test';
import assert from 'node:assert/strict';
import {
  cardLabel,
  columnName,
  earned,
  finishedScorecards,
  gridCell,
  gridKey,
  inOrder,
  keyFor,
  pickCard,
  requestFor,
  resultDetail,
  STATUS_MARK,
  STATUS_TEXT,
  testUnit,
} from '../src/scorecard.ts';

const connectome = {
  neural_model: 'connectome',
  connectome_parameters: {circuit: 'fafb783-steering', dynamics: 'spiking'},
};

test('the Workbench model becomes a scorecard request and its file name', () => {
  const r = requestFor(connectome, 'toy');
  assert.deepEqual(r, {
    model: 'connectome',
    circuit: 'fafb783-steering',
    dynamics: 'spiking',
    engine: 'toy',
  });
  assert.equal(keyFor(r), 'connectome-fafb783-steering-spiking-toy');
  const engineered = requestFor({neural_model: 'engineered', connectome_parameters: {}}, 'flygym');
  assert.deepEqual(engineered, {
    model: 'engineered',
    circuit: null,
    dynamics: 'rate',
    engine: 'flygym',
  });
  assert.equal(keyFor(engineered), 'engineered-flygym');
  assert.equal(keyFor(requestFor(undefined, 'toy')), 'engineered-toy');
});

test('the shown card is the requested one, or the newest', () => {
  const cards = [{key: 'b'}, {key: 'a'}];
  assert.equal(pickCard(cards, 'a').key, 'a');
  assert.equal(pickCard(cards, 'missing').key, 'b');
  assert.equal(pickCard([], 'a'), null);
});

test('finished scorecard jobs are counted once', () => {
  const job = (id, status, kind = 'scorecard') => ({id, status, kind});
  const before = [job('1', 'running'), job('2', 'done'), job('3', 'running', 'replay')];
  const after = [
    job('1', 'done'),
    job('2', 'done'),
    job('3', 'done', 'replay'),
    job('4', 'failed'),
  ];
  assert.equal(finishedScorecards(before, after), 2);
  assert.equal(finishedScorecards(after, after), 0);
});

test('every status has a word and a mark, and results say why there is no number', () => {
  assert.deepEqual(Object.keys(STATUS_TEXT).sort(), Object.keys(STATUS_MARK).sort());
  assert.equal(
    resultDetail({measured: {text: 'ratio 1.17', value: 1.17, unit: ''}, reasons: []}),
    'ratio 1.17',
  );
  assert.equal(resultDetail({measured: null, reasons: ['a', 'b']}), 'a; b');
  assert.equal(
    cardLabel({model: {label: 'fafb783-dna02 · rate'}, engine: 'flygym'}),
    'fafb783-dna02 · rate · FlyGym body',
  );
});

test('the grid gives each result a mark and its number, and draws a pass by construction hollow', () => {
  const result = (status, value, unit, by_construction = null) => ({
    status,
    by_construction,
    measured: value === undefined ? null : {text: '', value, unit},
  });
  const speed = '°/s toward the activated side';
  assert.deepEqual(gridCell(result('pass', 23.7387, speed)), {mark: 'pass', number: '+23.74'});
  assert.deepEqual(gridCell(result('pass', 320.86, speed, 'read out')), {
    mark: 'hollow',
    number: '+321',
  });
  assert.deepEqual(gridCell(result('fail', 0, 'silenced ÷ control rotational speed', 'x')), {
    mark: 'fail',
    number: '0',
  });
  assert.deepEqual(gridCell(result('fail', -0.2, 'bias index')), {mark: 'fail', number: '−0.200'});
  assert.deepEqual(gridCell(result('inconclusive', null, 'ratio')), {
    mark: 'inconclusive',
    number: '',
  });
  assert.deepEqual(gridCell(result('blocked')), {mark: 'blocked', number: ''});
  assert.deepEqual(gridCell(undefined), {mark: null, number: ''});
});

test('models keep their places in the grid, and only passes from the wiring are counted', () => {
  const card = (key, label, neural_model, tests = [], engine = 'toy') => ({
    key,
    engine,
    model: {neural_model, label},
    tests,
  });
  const tests = [
    {id: 'a', status: 'pass', by_construction: 'x', measured: null},
    {
      id: 'b',
      status: 'pass',
      by_construction: null,
      measured: {unit: 'mm/s forward (negative = backward)'},
    },
    {id: 'c', status: 'partial', by_construction: null, measured: null},
  ];
  const cards = [
    card('connectome-b-rate-toy', 'b · rate', 'connectome', tests),
    card('connectome-a-rate-flygym', 'a · rate · custom settings', 'connectome', [], 'flygym'),
    card('engineered-toy', 'Engineered six-unit model', 'engineered'),
  ];
  assert.deepEqual(
    inOrder(cards).map((c) => c.key),
    ['engineered-toy', 'connectome-a-rate-flygym', 'connectome-b-rate-toy'],
  );
  assert.deepEqual(columnName(cards[1]), ['a', 'rate, custom settings, FlyGym body']);
  // Two scorings of one circuit are told apart by their settings.
  const custom = {model: {label: 'a · rate · custom settings', settings: {global_gain: 0.002}}};
  assert.deepEqual(columnName({...custom, engine: 'toy'}), [
    'a',
    'rate, global gain 0.002, toy body',
  ]);
  assert.equal(cardLabel({...custom, engine: 'toy'}), 'a · rate · global gain 0.002 · toy body');
  // A run that broke or could not be judged has a mark and a word of its own, only where there is one.
  assert.equal(gridKey(cards).length, 6);
  assert.deepEqual(gridKey([{tests: [{status: 'error'}]}]).at(-1), ['error', 'Did not run']);
  assert.deepEqual(columnName(cards[2]), ['Engineered six-unit model', 'toy body']);
  assert.equal(earned(cards[0]), 1);
  assert.equal(testUnit(cards, 'b'), 'mm/s forward');
  assert.equal(testUnit(cards, 'a'), '');
});
