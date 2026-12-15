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
