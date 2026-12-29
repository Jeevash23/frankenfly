import test from 'node:test';
import assert from 'node:assert/strict';
import {
  MODEL_CAVEAT,
  otherScores,
  recentJobs,
  runTitle,
  scoreChips,
  timeAgo,
} from '../src/overview/summary.ts';

const job = (id, status) => ({id, status, kind: 'build', label: id});

test('running and waiting jobs come first, then the newest finished ones', () => {
  const jobs = [job('a', 'done'), job('b', 'running'), job('c', 'failed'), job('d', 'queued')];
  assert.deepEqual(
    recentJobs(jobs, 3).map((j) => j.id),
    ['b', 'd', 'a'],
  );
  assert.deepEqual(recentJobs([], 5), []);
});

test('a saved run is named by its comparison condition, its tags, or as a Workbench run', () => {
  assert.equal(
    runTitle({condition: 'left_sensor_off', trial: {condition: 'x', seed: 43}, tags: []}),
    'Left sensor off · seed 43',
  );
  assert.equal(runTitle({condition: null, trial: null, tags: ['pilot', 'dark']}), 'pilot, dark');
  assert.equal(runTitle({condition: null, trial: null, tags: []}), 'Workbench run');
});

test('a scorecard shows pass, partial and fail counts, in that order', () => {
  const card = {summary: {pass: 4, partial: 1, fail: 0, inconclusive: 2, scored: 7, text: ''}};
  assert.deepEqual(scoreChips(card), [
    {status: 'pass', count: 4},
    {status: 'partial', count: 1},
    {status: 'fail', count: 0},
  ]);
  // The rest are counted together.
  assert.equal(otherScores(card), 2);
  assert.equal(otherScores({summary: {...card.summary, not_testable: 3, blocked: 1, error: 1}}), 7);
});

test('times read as how long ago they were', () => {
  const now = Date.parse('2026-11-13T12:00:00Z');
  assert.equal(timeAgo('2026-11-13T11:59:30Z', now), 'just now');
  assert.equal(timeAgo('2026-11-13T11:15:00Z', now), '45 min ago');
  assert.equal(timeAgo('2026-11-13T09:00:00Z', now), '3 h ago');
  assert.equal(timeAgo('2026-11-12T09:00:00Z', now), '1 day ago');
  assert.equal(timeAgo('2026-11-08T12:00:00Z', now), '5 days ago');
  assert.equal(timeAgo('2026-10-01T12:00:00Z', now), '1 Oct 2026');
  assert.equal(timeAgo('not a date', now), '—');
});

test('the model caveat says results belong to the models', () => {
  assert.match(MODEL_CAVEAT, /properties of these models, not fly biology/);
});

test('plates follow the circuit list by species, so a new animal appears by itself', async () => {
  const {plates, platesHeading, sourceLine} = await import('../src/overview/plates.ts');
  const fly = (name, neurons) => ({name, neurons, connections: neurons * 10, cell_types: 9});
  const larva = (name) => ({
    name,
    neurons: 2956,
    connections: 110677,
    cell_types: 303,
    species: 'Drosophila melanogaster (first-instar larva)',
    body: 'none',
    sign_rule: name.endsWith('-signed') ? 'transmitter' : 'none',
    dataset: 'Larval Drosophila brain connectome (Winding et al. 2023)',
    license: 'CC BY 4.0',
  });
  const worm = {
    name: 'celegans-witvliet2021',
    neurons: 180,
    connections: 1939,
    cell_types: 80,
    species: 'Caenorhabditis elegans (hermaphrodite, young adult)',
    body: 'none',
    sign_rule: 'transmitter',
    dataset: 'Developmental connectomes of the C. elegans brain (Witvliet et al. 2021), dataset 8',
    license: 'CC BY 4.0',
  };
  const mouse = {
    name: 'mouse-v1',
    neurons: 50,
    connections: 90,
    cell_types: 4,
    species: 'Mus musculus (adult)',
    body: 'none',
  };
  // Only the fly: the larva still shows, as not here yet, with its recipe.
  const only = plates([fly('fafb783-dna02', 3000), fly('fafb783-whole-brain', 134180)]);
  assert.deepEqual(
    only.map((p) => [p.key, p.present, p.numeral]),
    [
      ['fly', true, 'I'],
      ['larva', false, 'II'],
    ],
  );
  assert.equal(only[0].neurons, 134180);
  assert.equal(only[0].circuits, 2);
  assert.equal(only[1].recipe, 'larva-winding2023');
  assert.equal(platesHeading(only), 'One animal, two wiring diagrams.');
  // Every animal on the computer, fly first, then larva, worm and any other.
  const all = plates([
    fly('fafb783-dna02', 3000),
    larva('larva-winding2023-signed'),
    larva('larva-winding2023'),
    worm,
    mouse,
    {name: 'broken', error: 'x'},
  ]);
  assert.deepEqual(
    all.map((p) => p.key),
    ['fly', 'larva', 'worm', 'mus-musculus'],
  );
  // Of equal circuits, the plain one speaks for the animal: the larva's has no signs.
  assert.equal(all[1].circuit, 'larva-winding2023');
  assert.match(all[1].note, /every synapse is assumed to excite/);
  assert.equal(all[2].name, 'The worm');
  assert.match(all[2].note, /assumed from each neuron’s transmitter/);
  assert.equal(all[2].source, 'Witvliet et al. 2021 · CC BY 4.0');
  assert.equal(all[3].name, 'Mus musculus');
  assert.equal(all[3].detail, 'adult');
  assert.equal(all[0].body, true);
  assert.equal(all[3].body, false);
  assert.equal(platesHeading(all), 'Four animals, five wiring diagrams.');
  // A committed recipe that is not imported shows as still to come.
  const withRecipe = plates(
    [fly('fafb783-dna02', 3000)],
    [
      {
        name: 'celegans-witvliet2021',
        circuit: 'celegans-witvliet2021',
        species: 'Caenorhabditis elegans',
        imported: false,
      },
    ],
  );
  assert.deepEqual(
    withRecipe.map((p) => [p.key, p.present]),
    [
      ['fly', true],
      ['larva', false],
      ['worm', false],
    ],
  );
  assert.equal(
    sourceLine('FlyWire', 'CC BY-NC 4.0 (FlyWire terms): non-commercial'),
    'FlyWire · CC BY-NC 4.0',
  );
});

test('the front-page poke asks the real model and says the answer in a sentence', async () => {
  const {PATHWAYS, availablePathways, pokeRequest, pokeSentence, edgeWidth} =
    await import('../src/overview/poke.ts');
  assert.deepEqual(
    availablePathways(['fafb783-dna02']).map((p) => p.key),
    ['fly'],
  );
  assert.deepEqual(
    availablePathways(['larva-winding2023', 'fafb783-dna02']).map((p) => p.key),
    ['fly', 'larva'],
  );
  assert.deepEqual(availablePathways([]), []);
  for (const p of PATHWAYS) {
    assert.equal(p.choices.length, 4);
    assert.ok(p.assumptions.some((a) => a.kind === 'assumed'));
  }
  const [fly, larva] = PATHWAYS;
  const body = pokeRequest(fly, 'AOTU025');
  assert.equal(body.circuit, 'fafb783-dna02');
  assert.deepEqual(body.manipulations, [{name: 'AOTU025', mode: 'silence'}]);
  assert.deepEqual(body.measure, ['DNa02', 'AOTU025']);
  assert.equal(body.drive.length, 6);
  assert.equal('parameters' in body, false);
  assert.deepEqual(pokeRequest(larva, 'KC').parameters, {synapse_threshold: 1, global_gain: 0.002});
  const f = (v) => v.toFixed(3);
  assert.equal(pokeSentence('DNa02', 0.178, 0.042, f), 'DNa02 fell by 76%, from 0.178 to 0.042.');
  assert.equal(pokeSentence('DNa02', 0.178, 0.246, f), 'DNa02 rose by 38%, from 0.178 to 0.246.');
  assert.equal(pokeSentence('X', 0.2, 0.2, f), 'X hardly moved, 0.200 to 0.200.');
  assert.equal(pokeSentence('X', 0, 0, f), 'X stayed silent.');
  assert.ok(edgeWidth(5555) <= 5 && edgeWidth(5555) > edgeWidth(5));
});

test('a region-level brain gets a plate that counts regions and says what its weights are', async () => {
  const {plates} = await import('../src/overview/plates.ts');
  const human = {
    name: 'human-shafiei2019-dk68',
    neurons: 68,
    connections: 1282,
    cell_types: 34,
    species: 'Homo sapiens',
    body: 'none',
    sign_rule: 'none',
    license: 'CC BY 4.0',
    dataset: 'Consensus structural connectome (Shafiei et al. 2020)',
    weights: {unit: 'relative'},
  };
  const shown = plates([
    {name: 'fafb783-dna02', neurons: 3000, connections: 78615, cell_types: 1257},
    human,
  ]);
  const plate = shown.find((p) => p.key === 'human');
  assert.equal(plate.name, 'The human cortex');
  assert.equal(plate.latin, 'Homo sapiens');
  assert.equal(plate.regions, true);
  assert.equal(plate.neurons, 68);
  assert.match(plate.note, /brain regions/);
  assert.match(plate.note, /fibre densities, not synapse counts/);
  assert.doesNotMatch(plate.note, /synapse is assumed/);
  assert.equal(plate.source, 'Shafiei et al. 2020 · CC BY 4.0');
  // The fly's plate is unchanged by the new field.
  assert.equal(shown.find((p) => p.key === 'fly').regions, false);
});

test('an edited brain or a shuffled draw is never an animal’s plate or another wiring diagram', async () => {
  const {plates, platesHeading, measured} = await import('../src/overview/plates.ts');
  const fly = (name, neurons, more = {}) => ({
    name,
    neurons,
    connections: neurons * 10,
    cell_types: 9,
    ...more,
  });
  const shown = plates([
    fly('fafb783-dna02', 3000),
    // Larger than the measured circuit, so it would win the plate if it were counted.
    fly('edit-big', 9000, {edited: {parent: 'fafb783-dna02'}}),
    fly('null-fafb783-dna02-degree-s0-12345678', 3000, {null_draw: {parent: 'fafb783-dna02'}}),
    fly('edit-worm', 180, {
      species: 'Caenorhabditis elegans (hermaphrodite)',
      body: 'none',
      edited: {parent: 'celegans-witvliet2021'},
    }),
  ]);
  assert.equal(shown[0].circuit, 'fafb783-dna02');
  assert.equal(shown[0].neurons, 3000);
  assert.equal(shown[0].circuits, 1);
  assert.equal(
    shown.some((p) => p.key === 'worm'),
    false,
  );
  assert.equal(platesHeading(shown), 'One animal, one wiring diagram.');
  assert.equal(measured({name: 'x'}), true);
  assert.equal(measured({name: 'x', edited: {parent: 'y'}}), false);
});
