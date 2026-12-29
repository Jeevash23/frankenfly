// The Explorer on a region-level connectome (circuit format 4): relative weights, never synapses. The test writes a
// small synthetic format-4 circuit (not data) into data/circuits/local/ under a name of its own and deletes it after.
import {mkdirSync, rmSync, writeFileSync} from 'node:fs';
import {APP_ROOT, expect, openApp, test, unique} from './helpers';

const LOCAL = `${APP_ROOT}/data/circuits/local/`;

// Three regions per hemisphere; undirected weights as two directed connections each.
function regionCircuit(name: string, positions = false) {
  const types = ['Alpha', 'Beta', 'Gamma'];
  const pairs: [number, number, number][] = [
    [0, 1, 0.2],
    [1, 2, 0.003],
    [3, 4, 0.2],
    [4, 5, 0.003],
    [0, 3, 0.05],
    [2, 5, 2e-8],
  ];
  const pre: number[] = [];
  const post: number[] = [];
  const weights: number[] = [];
  for (const [a, b, w] of pairs) (pre.push(a, b), post.push(b, a), weights.push(w, w));
  return {
    format: 'digitalfly-circuit',
    version: 4,
    name: `Synthetic region graph ${name}`,
    species: 'Synthetic animal',
    kind: 'A browser-test fixture, not biological data.',
    provenance: {
      dataset: 'synthetic',
      release: 'e2e',
      specimen: 'none',
      license: 'CC0 1.0',
      coverage: 'six regions',
      citations: ['A test fixture, not biological data.'],
      sources: [{file: 'none', sha256: '0'.repeat(64)}],
      counts: {neurons: 6, connections: pre.length, total_weight: 0, cell_types: 3},
    },
    sign_rule: {basis: 'none', text: 'No signs.', signs: {unknown: null}},
    weights: {unit: 'relative', quantity: 'synthetic fibre density', direction: 'undirected'},
    ...(positions ? {positions: {unit: 'mm', space: 'a synthetic grid'}} : {}),
    defaults: {body: 'none', readout_types: [], input: null},
    lookups: {
      cell_type: types,
      super_class: ['x'],
      cell_class: [''],
      transmitter: ['unknown'],
      side: ['left', 'right'],
    },
    neurons: {
      id: ['1', '2', '3', '4', '5', '6'],
      cell_type: [0, 1, 2, 0, 1, 2],
      super_class: [0, 0, 0, 0, 0, 0],
      cell_class: [0, 0, 0, 0, 0, 0],
      transmitter: [0, 0, 0, 0, 0, 0],
      side: [0, 0, 0, 1, 1, 1],
      hop: [-1, -1, -1, -1, -1, -1],
      ...(positions
        ? {
            position: [
              [0, 0, 0],
              [10, 0, 0],
              [20, 0, 0],
              [0, 40, 0],
              [10, 40, 0],
              [20, 40, 0],
            ],
          }
        : {}),
    },
    edges: {pre, post, synapses: weights},
  };
}

test('the Explorer shows a region-level circuit by weight, in partners, paths and influence', async ({
  page,
}) => {
  const name = unique('e2e-region');
  const file = `${LOCAL}${name}.json`;
  mkdirSync(LOCAL, {recursive: true});
  writeFileSync(file, JSON.stringify(regionCircuit(name)));
  try {
    await openApp(page, '#/connectome/explorer');
    await page.getByLabel('Graph').selectOption(name);
    await expect(page.getByLabel('Synapse threshold')).toHaveValue('1');
    await expect(page.getByText('Threshold (none: relative weights)')).toBeVisible();
    const results = page.locator('.explore-results');

    await page.getByRole('button', {name: 'Find partners'}).click();
    await expect(results.locator('th', {hasText: /^Weight$/})).toBeVisible();
    await expect(results).toContainText('every connection (relative weights)');
    await expect(results).toContainText(/weight \d/);
    await expect(results).not.toContainText(/synapse|null/i);

    await page.getByRole('tab', {name: 'Paths'}).click();
    await page.getByLabel('From', {exact: true}).fill('Alpha');
    await page.getByLabel('To', {exact: true}).fill('Gamma');
    await page.getByRole('button', {name: 'Find paths'}).click();
    await expect(results.locator('.explore-path-steps').first()).toBeVisible();
    await expect(results).not.toContainText(/synapse|null/i);
    const arrow = results.locator('.explore-arrow').first();
    await expect(arrow).toHaveAttribute('title', /^weight .* of the input weight$/);

    await page.getByRole('tab', {name: 'Influence'}).click();
    await page.getByRole('button', {name: 'Find influence'}).click();
    await expect(results.locator('th', {hasText: /^Influence$/})).toBeVisible();
    await expect(results).toContainText('nodes with nonzero influence');
    await expect(results).not.toContainText(/synapse|null/i);
  } finally {
    rmSync(file, {force: true});
  }
});

test('a path has one set of actions, and one of them tests it in Open loop', async ({page}) => {
  await openApp(page, '#/connectome/explorer');
  await page.getByLabel('Graph').selectOption('fafb783-dna02');
  await page.getByRole('tab', {name: 'Paths'}).click();
  await page.getByRole('button', {name: 'Find paths'}).click();
  const results = page.locator('.explore-results');
  const path = results
    .locator('.explore-paths li')
    .filter({hasText: /AOTU025/})
    .first();
  await expect(path).toBeVisible({timeout: 30_000});
  // Names and numbers, no row of icons on every cell.
  await expect(results.locator('.icon-button')).toHaveCount(0);
  await path.getByRole('button', {name: 'AOTU025', exact: true}).click();
  const cell = results.getByRole('group', {name: 'Actions for AOTU025'});
  await expect(cell.getByRole('link', {name: 'Silence it in Open loop'})).toBeVisible();
  await expect(
    cell.getByText(/^No Workbench actions\. The Workbench runs the engineered/),
  ).toBeVisible();
  await path.getByRole('button', {name: /^Choose path/}).click();
  await expect(results.getByText(/^Open loop would drive LC10a, silence AOTU025/)).toBeVisible();
  await results.getByRole('link', {name: 'Test it in Open loop'}).click();
  const form = page.getByRole('form', {name: 'Open-loop experiment'});
  await expect(form.getByLabel('Driven cell type 1', {exact: true})).toHaveValue('LC10a');
  await expect(form.getByLabel('Changed cell type 1', {exact: true})).toHaveValue('AOTU025');
  await expect(form.getByText('DNa02', {exact: true}).first()).toBeVisible();

  // One neuron is on one side, and the experiment takes its whole type.
  await page.goBack();
  await page.getByRole('tab', {name: 'Partners'}).click();
  await page.getByRole('button', {name: 'Neuron', exact: true}).click();
  await page.getByRole('button', {name: 'Find partners'}).click();
  const neuron = results.getByRole('group', {name: /^Actions for .+ \((left|right)\)$/});
  await expect(neuron.getByRole('link')).toHaveText('Silence both sides in Open loop');
});

test('the Shuffled wiring page offers the region shuffles only for a brain they apply to', async ({
  page,
}) => {
  const name = unique('e2e-region');
  const file = `${LOCAL}${name}.json`;
  mkdirSync(LOCAL, {recursive: true});
  writeFileSync(file, JSON.stringify(regionCircuit(name, true)));
  try {
    await openApp(page, `#/validate/shuffled-wiring?circuit=${name}`);
    const form = page.getByRole('form', {name: 'Shuffled-wiring comparison'});
    await expect(form.getByRole('combobox').first()).toHaveValue(name);
    await expect(form.getByRole('checkbox', {name: /^Strength, annealed/})).toBeVisible();
    await expect(form.getByRole('checkbox', {name: /^Geometry/})).toBeVisible();
    await expect(form.getByText(/how many connections each length has/)).toBeVisible();
    await form.getByRole('checkbox', {name: /^Geometry/}).check();
    await form.getByRole('combobox').first().selectOption('fafb783-dna02');
    await expect(form.getByRole('checkbox', {name: /^Geometry/})).toHaveCount(0);
    await expect(form.getByRole('checkbox', {name: /^Strength, annealed/})).toHaveCount(0);
  } finally {
    rmSync(file, {force: true});
  }
});
