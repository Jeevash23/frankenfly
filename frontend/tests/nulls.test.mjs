import test from 'node:test';
import assert from 'node:assert/strict';
import {
  FAMILY_KEEPS,
  NULLS_EMPTY,
  allowedFamilies,
  hasBody,
  isUndirected,
  regionFamilies,
  nullsFamilies,
  nullsFromResult,
  nullsProblem,
  nullsRequest,
  nullsStart,
  wirings,
} from '../src/lab/nulls.ts';

test('a brain with a body starts with the turn scores; one without, with the open-loop score', () => {
  assert.equal(hasBody({name: 'fafb783-dna02'}), true);
  assert.equal(hasBody({name: 'larva-winding2023', body: 'none'}), false);
  assert.equal(nullsStart({name: 'fafb783-dna02'}).builtin, true);
  const larva = nullsStart({
    name: 'larva-winding2023',
    body: 'none',
    suggested_parameters: {other_transmitters: 'excitatory'},
  });
  assert.equal(larva.builtin, false);
  assert.equal(larva.openScore, true);
  assert.deepEqual(larva.silence, ['KC']);
  assert.equal(nullsStart({name: 'celegans', body: 'none'}).measure.length, 0);
});

test('the request names each family, by sign too when asked, and never sends turn scores without a body', () => {
  const form = {
    ...NULLS_EMPTY,
    circuit: 'fafb783-dna02',
    families: ['weights', 'degree'],
    bySign: true,
    draws: 3,
  };
  assert.deepEqual(nullsFamilies(form), ['weights', 'weights-sign', 'degree', 'degree-sign']);
  assert.equal(wirings(form), 12);
  assert.equal(wirings({...form, retuned: true}), 24);
  const body = nullsRequest(form, true);
  assert.equal(body.builtin, true);
  assert.equal(body.open_loop, null);
  assert.deepEqual(body.modes, ['fixed']);
  const larva = nullsRequest(
    {
      ...form,
      circuit: 'larva-winding2023',
      openScore: true,
      drive: [{cell_type: 'sensory / olfactory', side: 'both', value: 0.5}],
      silence: ['KC'],
      measure: ['MBON / MBON-e1'],
      threshold: '1',
    },
    false,
  );
  assert.equal(larva.builtin, false);
  assert.deepEqual(larva.open_loop.manipulations, [{name: 'KC', mode: 'silence'}]);
  assert.deepEqual(larva.parameters, {synapse_threshold: 1});
});

test('the comparison form says what stops it', () => {
  const base = {...NULLS_EMPTY, circuit: 'x'};
  assert.equal(nullsProblem(base, true), null);
  assert.match(nullsProblem({...base, families: []}, true), /kind of shuffle/);
  assert.match(nullsProblem({...base, draws: 0}, true), /1 to 1,000/);
  assert.match(nullsProblem({...base, fixed: false}, true), /fixed scoring/);
  // The page checks its model settings itself, because the browser cannot point at a field in a closed section.
  assert.match(nullsProblem({...base, gain: '-1'}, true), /gain is a number above 0/);
  for (const threshold of ['0', '2.5'])
    assert.match(nullsProblem({...base, threshold}, true), /threshold is a whole number/);
  assert.match(
    nullsProblem(
      {
        ...base,
        draws: 1000,
        families: [
          'weights',
          'degree',
          'strength',
          'side',
          'super-class',
          'cell-type',
          'boundary',
          'erdos-renyi',
        ],
        bySign: true,
        retuned: true,
      },
      true,
    ),
    /20,000/,
  );
  assert.match(nullsProblem({...base, retuned: true}, false), /no body/);
  assert.match(nullsProblem({...base, builtin: false}, false), /without a body/);
  assert.match(nullsProblem({...base, builtin: false}, true), /at least one score/);
  assert.match(nullsProblem({...base, openScore: true}, true), /Measure at least one/);
});

test('the region shuffles appear only for brains they apply to, without a by-sign version', () => {
  const fly = {name: 'fafb783-dna02'};
  const human = {
    name: 'human-shafiei2019-dk68',
    body: 'none',
    weights: {unit: 'relative', direction: 'undirected'},
    positions: {unit: 'mm', space: 'the record'},
  };
  const directed = {
    name: 'cortex',
    body: 'none',
    weights: {unit: 'relative', direction: 'directed'},
  };
  assert.deepEqual(regionFamilies(fly), []);
  assert.deepEqual(regionFamilies(human), ['strength-sa', 'geometry']);
  assert.deepEqual(regionFamilies(directed), ['strength-sa']);
  assert.deepEqual(regionFamilies({name: 'x', positions: {unit: 'mm'}}), ['geometry']);
  assert.equal(isUndirected(human), true);
  assert.equal(isUndirected(directed), false);
  const form = {
    ...NULLS_EMPTY,
    circuit: human.name,
    families: ['degree', 'strength-sa', 'geometry'],
    bySign: true,
  };
  assert.deepEqual(nullsFamilies(form), ['degree', 'degree-sign', 'strength-sa', 'geometry']);
  assert.deepEqual(allowedFamilies(form, directed), ['degree', 'strength-sa']);
  assert.deepEqual(allowedFamilies(form, fly), ['degree']);
  assert.equal(nullsProblem({...form, openScore: true, measure: ['cuneus']}, false, human), null);
  assert.match(
    nullsProblem({...form, openScore: true, measure: ['x']}, false, directed),
    /cannot use/,
  );
  assert.match(
    nullsProblem(
      {...form, families: ['degree'], multiEdges: 'keep', openScore: true, measure: ['x']},
      false,
      human,
    ),
    /undirected/,
  );
  for (const f of ['strength-sa', 'geometry']) assert.ok(FAMILY_KEEPS[f]);
  // Geometry compares every pair of regions, so a brain above 2,000 nodes is not offered it.
  assert.deepEqual(regionFamilies({...human, neurons: 68}), ['strength-sa', 'geometry']);
  assert.deepEqual(regionFamilies({...human, neurons: 2001}), ['strength-sa']);
});

test('an open-loop result fills the comparison with all it ran with, and nothing it did not', () => {
  const row = (cell_type, change, flags = {}) => ({
    cell_type,
    baseline: 0.2,
    manipulated: 0.2 + change,
    change,
    driven: false,
    manipulated_type: false,
    ...flags,
  });
  const result = {
    command: 'open-loop',
    circuit: 'larva',
    parameters: {
      circuit: 'larva',
      backend: 'torch',
      synapse_threshold: 1,
      global_gain: 0.002,
      other_transmitters: 'excitatory',
      dynamics: 'rate',
      tau_ms: 30,
    },
    ms: 300,
    average_ms: 50,
    seed: 7,
    drive: [{cell_type: 'odor', side: 'left', value: 0.4}],
    interventions: [
      {cell_type: 'KC', side: 'both', mode: 'silence', value: null},
      {cell_type: 'LN', side: 'right', mode: 'scale', value: 0.5},
    ],
    rows: [
      row('odor', 0.1, {driven: true}),
      row('KC', -0.2, {manipulated_type: true}),
      row('M', -0.1),
    ],
  };
  const form = {...NULLS_EMPTY, ...nullsFromResult(result, 'app:x')};
  assert.equal(nullsProblem(form, false), null);
  const sent = nullsRequest(form, true);
  assert.equal(sent.circuit, 'larva');
  assert.equal(sent.suggested, false);
  assert.equal(sent.builtin, false);
  assert.deepEqual(sent.parameters, {
    tau_ms: 30,
    synapse_threshold: 1,
    global_gain: 0.002,
    other_transmitters: 'excitatory',
    dynamics: 'rate',
  });
  assert.deepEqual(sent.open_loop, {
    drive: [{cell_type: 'odor', side: 'left', value: 0.4}],
    manipulations: [
      {name: 'KC', mode: 'silence'},
      {name: 'LN', side: 'right', mode: 'scale', value: 0.5},
    ],
    measure: ['M'],
    ms: 300,
    average_ms: 50,
    seed: 7,
  });
  // Every cell type was measured: the one that changed most is the score.
  const many = Array.from({length: 40}, (_, i) => row(`T${i}`, i === 30 ? -0.2 : 0.001));
  assert.deepEqual(nullsFromResult({...result, rows: many}, 'x').measure, ['T30']);
  // Another brain starts afresh, and a fitted brain's multipliers cannot be shuffled.
  assert.equal(nullsStart({name: 'fafb783-dna02'}).carried, null);
  assert.equal(nullsFromResult({...result, standing: [{}]}, 'x'), null);
});
