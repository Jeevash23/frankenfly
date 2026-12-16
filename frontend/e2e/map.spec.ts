// The brain map on the Parts page against the toy server: a committed fly circuit drawn from its
// wiring, chosen by keyboard and by class, and a small synthetic region graph with positions (not
// data), written into data/circuits/local/ under a name of its own and deleted after.
import {mkdirSync, rmSync, writeFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {expect, openApp, test, unique} from './helpers';
import {drawnLayout} from '../src/parts/brainmap';

const LOCAL = fileURLToPath(new URL('../../data/circuits/local/', import.meta.url));

// Two regions per hemisphere, with positions in a named space whose axes it does not name.
function positioned(name: string) {
  const pre = [0, 1, 2, 3, 0, 2];
  const post = [1, 0, 3, 2, 2, 0];
  return {
    format: 'digitalfly-circuit',
    version: 4,
    name: `Synthetic positioned regions ${name}`,
    species: 'Synthetic animal',
    kind: 'A browser-test fixture, not biological data.',
    provenance: {
      dataset: 'synthetic',
      release: 'e2e',
      specimen: 'none',
      license: 'CC0 1.0',
      coverage: 'four regions',
      citations: ['A test fixture, not biological data.'],
      sources: [{file: 'none', sha256: '0'.repeat(64)}],
      counts: {neurons: 4, connections: 6, total_weight: 0, cell_types: 2},
    },
    sign_rule: {basis: 'none', text: 'No signs.', signs: {unknown: null}},
    weights: {unit: 'relative', quantity: 'synthetic fibre density', direction: 'undirected'},
    positions: {unit: 'mm', space: 'a synthetic grid', text: 'Synthetic positions for a test.'},
    defaults: {body: 'none', readout_types: [], input: null},
    lookups: {
      cell_type: ['Alpha', 'Beta'],
      super_class: ['x'],
      cell_class: [''],
      transmitter: ['unknown'],
      side: ['left', 'right'],
    },
    neurons: {
      id: ['1', '2', '3', '4'],
      cell_type: [0, 1, 0, 1],
      super_class: [0, 0, 0, 0],
      cell_class: [0, 0, 0, 0],
      transmitter: [0, 0, 0, 0],
      side: [0, 0, 1, 1],
      hop: [-1, -1, -1, -1],
      position: [
        [10, 40, 5],
        [30, 42, 6],
        [10, 0, 5],
        [30, 2, 6],
      ],
    },
    edges: {pre, post, synapses: [0.2, 0.2, 0.2, 0.2, 0.05, 0.05]},
  };
}

test('the map draws a fly circuit from its wiring, says so, and opens a part by keyboard', async ({
  page,
  consoleErrors,
}) => {
  await openApp(page, '#/connectome/parts?circuit=fafb783-dna02');
  const map = page.getByRole('region', {name: 'Its cell types, drawn by their wiring'});
  await expect(map).toBeVisible();
  await expect(map.locator('.pmap-honest')).toContainText('A drawing of the wiring, not anatomy.');
  await expect(map.locator('.pmap-honest .lab-tag[data-kind="engineered"]')).toBeVisible();
  // The caption says what the answer says it drew.
  const answer = await (
    await page.request.get('/api/parts/map?circuit=fafb783-dna02&level=auto&fallback=true')
  ).json();
  const total = answer.edges_total.toLocaleString('en-GB');
  await expect(map.locator('.bm-caption')).toContainText(
    answer.per_node === 0
      ? `The 1,500 strongest of ${total} connections are drawn. Not even each node’s strongest fits`
      : `then the strongest of the rest, 1,500 of ${total} in all`,
  );
  await expect(map.locator('.bm-legend')).toContainText('excitatory');

  // The arrow keys move between parts, the live region says which, and Enter opens one close up.
  const drawing = map.getByRole('application', {name: /Map of/});
  await drawing.focus();
  await page.keyboard.press('ArrowDown');
  await expect(map.locator('[aria-live="polite"]')).toContainText('synapses in');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/part=/);
  const part = new URL(page.url().replace('#/', '')).searchParams.get('part');
  await expect(page.getByRole('heading', {level: 2, name: part!, exact: true})).toBeVisible();

  // Zoom and reset.
  await map.getByRole('button', {name: 'Zoom in'}).click();
  await expect(map.locator('.bm-zoom-level')).toHaveText('140%');
  await map.getByRole('button', {name: 'Reset the view'}).click();
  await expect(map.locator('.bm-zoom-level')).toHaveText('100%');

  // Classes: a class opens to its strongest parts, and one of them opens close up.
  await map.getByRole('group', {name: 'Map level'}).getByRole('button', {name: 'Classes'}).click();
  await expect(page).toHaveURL(/map=class/);
  const classes = page.getByRole('region', {name: 'Its classes, drawn by their wiring'});
  await expect(classes).toBeVisible();
  await classes.getByText('Every class on the map, as a list').click();
  await classes
    .locator('.bm-list')
    .getByRole('button', {name: /^descending neuron, left$/})
    .click();
  const card = classes.getByRole('region', {name: /descending neuron, left, its strongest parts/});
  await expect(card).toBeVisible();
  const first = (await card.getByRole('button').nth(1).textContent())!.trim();
  await card.getByRole('button', {name: first, exact: true}).click();
  await expect(page.getByRole('heading', {level: 2, name: first, exact: true})).toBeVisible();

  // The grid is one switch away, and the map comes back.
  const views = page.getByRole('group', {name: 'View of the whole brain'});
  await views.getByRole('button', {name: 'Grid'}).click();
  await expect(page.getByRole('region', {name: 'Between super classes'})).toBeVisible();
  await views.getByRole('button', {name: 'Map'}).click();
  await expect(classes).toBeVisible();
  expect(consoleErrors).toEqual([]);
});

test('a region graph with positions is drawn where its regions lie, in views of its own axes', async ({
  page,
}) => {
  const name = unique('map-regions').toLowerCase();
  mkdirSync(LOCAL, {recursive: true});
  const file = `${LOCAL}${name}.json`;
  writeFileSync(file, JSON.stringify(positioned(name)));
  try {
    await openApp(page, `#/connectome/parts?circuit=${name}`);
    const map = page.getByRole('region', {name: 'Its regions where they lie'});
    await expect(map).toBeVisible();
    await expect(map.locator('.pmap-honest')).toContainText('Measured positions.');
    await expect(map.locator('.pmap-honest .lab-tag[data-kind="data-derived"]')).toBeVisible();
    // The file does not name its axes, so the views are the planes of its coordinates.
    const views = map.getByRole('group', {name: 'View', exact: true});
    await expect(views.getByRole('button')).toHaveText(['x and y', 'x and z', 'y and z']);
    await views.getByRole('button', {name: 'y and z'}).click();
    await expect(views.getByRole('button', {name: 'y and z'})).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await expect(map.locator('.bm-caption')).toContainText('Each pair of regions is drawn once');
    await expect(map.locator('.bm-legend')).toContainText('It is not the outline of a brain.');
    await map.getByText('Where the positions come from').click();
    await expect(map.locator('.pmap-source')).toContainText('Synthetic positions for a test.');
    // A region chosen from the list opens close up and is marked on the map.
    await map.getByText('Every region on the map, as a list').click();
    await map.locator('.bm-list').getByRole('button', {name: 'Beta, right'}).click();
    await expect(page).toHaveURL(/part=Beta/);
    await expect(page.getByRole('heading', {level: 2, name: 'Beta', exact: true})).toBeVisible();
  } finally {
    rmSync(file, {force: true});
  }
});

test('each animal’s plate on the front page links to its map', async ({page}) => {
  await openApp(page, '#/overview');
  const link = page.getByRole('link', {name: 'See its map'}).first();
  await expect(link).toHaveAttribute('href', /#\/connectome\/parts\?circuit=/);
  await link.click();
  await expect(page.locator('.pmap')).toBeVisible();
});

// A small drawn brain with an input, written as a format-3 circuit (not data).
function drawn(name: string) {
  const types = ['IN', 'MID', 'OUT'];
  return {
    format: 'digitalfly-circuit',
    version: 3,
    name: `Synthetic drawn brain ${name}`,
    species: 'Synthetic animal',
    kind: 'A browser-test fixture, not biological data.',
    provenance: {
      dataset: 'synthetic',
      release: 'e2e',
      specimen: 'none',
      license: 'CC0 1.0',
      coverage: 'six neurons',
      citations: ['A test fixture, not biological data.'],
      sources: [{file: 'none', sha256: '0'.repeat(64)}],
      counts: {neurons: 6, connections: 4, cell_types: 3},
      build: {synapse_threshold: 1},
    },
    sign_rule: {basis: 'transmitter', signs: {acetylcholine: 1}},
    defaults: {body: 'none', readout_types: [], input: {cell_types: ['IN']}},
    lookups: {
      cell_type: types,
      super_class: ['s'],
      cell_class: [''],
      transmitter: ['acetylcholine'],
      side: ['left', 'right'],
    },
    neurons: {
      id: ['1', '2', '3', '4', '5', '6'],
      cell_type: [0, 0, 1, 1, 2, 2],
      super_class: [0, 0, 0, 0, 0, 0],
      cell_class: [0, 0, 0, 0, 0, 0],
      transmitter: [0, 0, 0, 0, 0, 0],
      side: [0, 1, 0, 1, 0, 1],
      hop: [0, 0, 0, 0, 0, 0],
    },
    edges: {pre: [0, 1, 2, 3], post: [2, 3, 4, 5], synapses: [20, 20, 10, 10]},
  };
}

test('pointing at a node on the canvas names it without the live region, and a click opens it', async ({
  page,
  consoleErrors,
}) => {
  const name = unique('map-drawn').toLowerCase();
  mkdirSync(LOCAL, {recursive: true});
  const file = `${LOCAL}${name}.json`;
  writeFileSync(file, JSON.stringify(drawn(name)));
  try {
    await openApp(page, `#/connectome/parts?circuit=${name}`);
    const map = page.locator('.pmap');
    const canvas = map.locator('.bm-canvas');
    await expect(canvas).toBeVisible();
    await canvas.scrollIntoViewIfNeeded();
    await page.waitForTimeout(1200); // the drawing settles in
    const answer = await (await page.request.get(`/api/parts/map?circuit=${name}`)).json();
    const box = (await canvas.boundingBox())!;
    const {spots} = drawnLayout(answer, Math.round(box.width), box.height);
    const k = answer.nodes.findIndex((n: {key: string}) => n.key === 'n:4');
    const at = {x: box.x + spots[k].x, y: box.y + spots[k].y};
    await page.mouse.move(at.x, at.y);
    await expect(map.locator('.bm-tip strong')).toHaveText(answer.nodes[k].name);
    // The pointer is not announced; only the keyboard and the chosen part are.
    await expect(map.locator('[aria-live="polite"]')).toHaveText('');
    await page.mouse.click(at.x, at.y);
    await expect(page).toHaveURL(/part=MID/);
    await expect(page.getByRole('heading', {level: 2, name: 'MID', exact: true})).toBeVisible();
    await expect(map.locator('[aria-live="polite"]')).toHaveText('MID is chosen.');
    expect(consoleErrors).toEqual([]);
  } finally {
    rmSync(file, {force: true});
  }
});

test('a link to a level too large for the brain draws the automatic one and says so', async ({
  page,
  consoleErrors,
}) => {
  await openApp(page, '#/connectome/parts?circuit=fafb783-dna02&map=neuron');
  const map = page.locator('.pmap');
  await expect(map.locator('.pmap-fell')).toContainText(
    'This brain has 3,000 neurons, too many to draw one by one, so',
  );
  await expect(map.locator('.bm-canvas')).toBeVisible();
  await expect(map.getByRole('group', {name: 'Map level'})).toBeVisible();
  expect(consoleErrors).toEqual([]);
});

test('an old link to a part brings its close-up into view', async ({page}) => {
  await openApp(page, '#/connectome/parts?circuit=fafb783-dna02&part=DNa02');
  await expect(page.getByRole('heading', {level: 2, name: 'DNa02', exact: true})).toBeInViewport();
});

test('a skip link at the start of the page reaches the map in two keys', async ({page}) => {
  await openApp(page, '#/connectome/parts?circuit=fafb783-dna02');
  await expect(page.locator('.pmap .bm-canvas')).toBeVisible();
  await page.locator('#page-content').focus();
  await page.keyboard.press('Tab');
  const skip = page.getByRole('link', {name: 'Skip to the map'});
  await expect(skip).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('.pmap .bm-canvas')).toBeFocused();
});
