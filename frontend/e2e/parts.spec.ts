import {expect, openApp, test, unique} from './helpers';

// The Parts page and the highlight against the toy server, on the committed fly circuits. The sets
// a test saves are deleted after it, and the highlight lives in the test's own browser storage.

const saved: string[] = [];
test.afterEach(async ({request}) => {
  for (const id of saved.splice(0)) await request.delete(`/api/sets/${id}`);
});

test('the Parts page opens a brain by its parts, one part close up and its matrix', async ({
  page,
}) => {
  await openApp(page, '#/overview');
  const nav = page.getByRole('navigation', {name: 'Main navigation'});
  await nav.getByRole('link', {name: 'Parts'}).click();
  await expect(page).toHaveURL(/#\/connectome\/parts$/);
  await expect(page.getByRole('heading', {level: 1, name: 'A brain in parts'})).toBeVisible();

  // The page's own skip link shows only once the keyboard reaches it.
  const skip = page.getByRole('link', {name: 'Skip to the map'});
  const drawn = () =>
    skip.evaluate((link) => {
      const box = link.getBoundingClientRect();
      const at = (y: number) => document.elementFromPoint(box.left + box.width / 2, y);
      return at(box.top + box.height / 2) === link;
    });
  await expect(skip).toBeAttached();
  expect(await drawn()).toBe(false);
  await skip.focus();
  expect(await drawn()).toBe(true);

  // A deep link to one brain and one part.
  await page.goto('/#/connectome/parts?circuit=fafb783-dna02&part=DNa02');
  await expect(page.getByRole('heading', {level: 2, name: 'The adult fly'})).toBeVisible();
  // What the brain is and what is assumed, said before anything else.
  const plate = page.getByRole('region', {name: 'The brain'});
  await expect(plate.locator('.pp-rule')).toContainText('Signs are assumed from the predicted');
  await expect(plate.locator('.lab-tag[data-kind="assumed"]')).toBeVisible();
  const closeUp = page.getByRole('region', {name: 'DNa02', exact: true});
  await expect(closeUp.getByRole('heading', {level: 2, name: 'DNa02'})).toBeVisible();
  await expect(closeUp.getByText(/synapses in from \d+ cell types/)).toBeVisible();
  await expect(
    closeUp.getByRole('group', {name: 'DNa02, its strongest inputs above and outputs below'}),
  ).toBeVisible();
  await expect(closeUp.getByRole('link', {name: /Silence it in Open loop/})).toHaveAttribute(
    'href',
    '#/experiments/open-loop?circuit=fafb783-dna02&silence=DNa02',
  );

  // The whole brain opens as a map; the grid is beside it.
  await expect(
    page.getByRole('region', {name: 'Its cell types, drawn by their wiring'}),
  ).toBeVisible();
  await page
    .getByRole('group', {name: 'View of the whole brain'})
    .getByRole('button', {name: 'Grid'})
    .click();
  await expect(page).toHaveURL(/view=grid/);

  // The matrix between super classes, its numbers in a table, and a cell read by keyboard.
  const matrix = page.getByRole('region', {name: 'Between super classes'});
  const grid = matrix.getByRole('group', {name: /Connection matrix/});
  await expect(grid).toBeVisible();
  await grid.focus();
  await page.keyboard.press('ArrowRight');
  await expect(matrix.locator('[aria-live="polite"]')).toContainText('synapses');
  await matrix.getByText('The numbers').click();
  await expect(matrix.getByRole('table')).toContainText('Descending');
  // A cell opens the cell types between its two classes.
  await page.keyboard.press('Escape');
  await matrix.getByRole('button', {name: 'Cell types'}).click();
  await expect(page).toHaveURL(/level=cell_type/);
  await expect(
    page.getByRole('heading', {level: 2, name: 'Between every cell type'}),
  ).toBeVisible();

  // The tree: a super class opens to its cell types, a cell type to its neurons with their side.
  const tree = page.getByRole('region', {name: 'The parts'});
  await tree.getByRole('button', {name: /^Visual projection/}).click();
  await tree.getByRole('button', {name: 'LC10a', exact: true}).click();
  await expect(page).toHaveURL(/part=LC10a/);
  await expect(page.getByRole('heading', {level: 2, name: 'LC10a'})).toBeVisible();
  await tree.getByRole('button', {name: 'Show the neurons of LC10a'}).click();
  await expect(tree.getByRole('list', {name: 'The neurons of LC10a'})).toContainText(/left|right/);

  // A search finds a type by part of its name.
  await tree.getByRole('searchbox').fill('AOTU01');
  await expect(tree.getByRole('button', {name: /^AOTU019 Central brain/})).toBeVisible();
});

test('a highlight is kept, saved as a set, renamed and deleted', async ({page, request}) => {
  await openApp(page, '#/connectome/parts?circuit=fafb783-dna02&part=DNa02');
  const closeUp = page.getByRole('region', {name: 'DNa02', exact: true});
  const pick = closeUp.getByRole('button', {name: 'Highlight DNa02'});
  await expect(pick).toHaveAttribute('aria-pressed', 'false');
  await pick.click();
  await expect(pick).toHaveAttribute('aria-pressed', 'true');
  await expect(closeUp.getByText('highlighted', {exact: true})).toBeVisible();
  const panel = page.getByRole('region', {name: 'Highlighted'});
  await expect(panel.getByRole('list', {name: 'Highlighted parts'})).toContainText('DNa02');

  // It survives a reload, and its mark follows into the matrix's rows.
  await page.reload();
  await expect(closeUp.getByRole('button', {name: 'Highlight DNa02'})).toHaveAttribute(
    'aria-pressed',
    'true',
  );

  const name = unique('Steering');
  await panel.getByRole('button', {name: 'Save as a set'}).click();
  await panel.getByRole('textbox', {name: 'Name of the set'}).fill(name);
  await panel.getByRole('button', {name: 'Save the set'}).click();
  await expect(panel.getByRole('button', {name, exact: true})).toBeVisible();
  const listed = await (
    await request.get('/api/sets', {params: {circuit: 'fafb783-dna02'}})
  ).json();
  const set = listed.sets.find((s: {name: string}) => s.name === name);
  saved.push(set.id);
  expect(set.parts).toEqual(['DNa02']);

  const row = () => panel.getByRole('listitem').filter({hasText: name});
  await row().getByRole('button', {name: 'Rename'}).click();
  await panel.getByRole('textbox', {name: `New name for ${name}`}).fill(`${name} renamed`);
  await row().getByRole('button', {name: 'Rename', exact: true}).click();
  await expect(panel.getByRole('button', {name: `${name} renamed`, exact: true})).toBeVisible();

  // Clearing the highlight and bringing the set back.
  await panel.getByRole('button', {name: 'Clear the highlight'}).click();
  await expect(panel.getByRole('list', {name: 'Highlighted parts'})).toHaveCount(0);
  await row().getByRole('button', {name: 'Highlight these'}).click();
  await expect(panel.getByRole('list', {name: 'Highlighted parts'})).toContainText('DNa02');

  // The palette lists the set.
  await page.keyboard.press('Control+k');
  await page
    .getByRole('combobox', {name: 'Search pages, actions and cell types'})
    .fill(`${name} renamed`);
  await expect(
    page.getByRole('option', {name: new RegExp(`Highlight ${name} renamed`)}),
  ).toBeVisible();
  await page.keyboard.press('Escape');

  await row().getByRole('button', {name: 'Delete', exact: true}).click();
  await expect(row()).toContainText(`Delete ${name} renamed?`);
  await row().getByRole('button', {name: 'Delete', exact: true}).click();
  await expect(panel.getByRole('button', {name: `${name} renamed`, exact: true})).toHaveCount(0);
});

test('a highlight picked on the Parts page is silenced in an Open loop run and marked in its answer', async ({
  page,
}) => {
  test.setTimeout(120_000);
  await openApp(page, '#/connectome/parts?circuit=fafb783-dna02');
  const tree = page.getByRole('region', {name: 'The parts'});
  await tree.getByRole('searchbox').fill('AOTU019');
  await tree.getByRole('button', {name: 'Highlight AOTU019'}).click();
  await expect(tree.getByRole('button', {name: 'Highlight AOTU019'})).toHaveAttribute(
    'aria-pressed',
    'true',
  );

  await page.goto('/#/experiments/open-loop?circuit=fafb783-dna02');
  const form = page.getByRole('form', {name: 'Open-loop experiment'});
  await expect(form.getByRole('combobox').first()).toHaveValue('fafb783-dna02');
  // The measured AOTU019 carries the mark in the form's list.
  await expect(
    form.getByRole('list', {name: 'Measured cell types'}).getByRole('img', {name: 'highlighted'}),
  ).toHaveCount(1);
  await form.getByRole('combobox', {name: 'Silence a set'}).selectOption('highlight');
  await expect(form.getByText('Silencing 1 part of the highlight.')).toBeVisible();
  await expect(form.getByRole('combobox', {name: 'Changed cell type 2', exact: true})).toHaveValue(
    'AOTU019',
  );
  await form.getByRole('button', {name: 'Run the experiment'}).click();
  const answer = page.getByRole('region', {name: 'The answer'});
  await expect(answer.getByRole('heading', {name: 'What changed'})).toBeVisible({timeout: 60_000});
  await expect(answer.getByText(/AOTU019 silenced/)).toBeVisible();
  const row = answer.locator('.open-rows li').filter({hasText: 'AOTU019'});
  await expect(row.getByRole('button', {name: 'Highlight AOTU019'})).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  // And it can be picked from the answer: CB0359 joins the highlight.
  const cb = answer.locator('.open-rows li').filter({hasText: 'CB0359'});
  await cb.getByRole('button', {name: 'Highlight CB0359'}).click();
  await page.goto('/#/connectome/parts?circuit=fafb783-dna02');
  await expect(
    page.getByRole('region', {name: 'Highlighted'}).getByRole('list', {name: 'Highlighted parts'}),
  ).toContainText('CB0359');
});

test('a region-level brain speaks of regions and weights', async ({page, request}) => {
  const circuits = (await (await request.get('/api/connectome/circuits')).json()).circuits;
  const human = circuits.find(
    (c: {name: string; weights?: {unit: string}; positions?: object}) =>
      c.weights?.unit === 'relative',
  );
  test.skip(!human, 'No region-level circuit is imported on this computer.');
  await openApp(page, `#/connectome/parts?circuit=${human.name}`);
  await expect(
    page.getByRole('region', {name: 'The brain'}).getByText('Regions', {exact: true}),
  ).toBeVisible();
  // Its map, at the positions the file records, says so.
  const map = page.locator('.pmap');
  await expect(map.locator('.pmap-honest').first()).toContainText(
    human.positions ? 'Measured positions.' : 'A drawing of the wiring, not anatomy.',
  );
  await expect(map.locator('.bm-legend')).toContainText('weight');
  await page
    .getByRole('group', {name: 'View of the whole brain'})
    .getByRole('button', {name: 'Grid'})
    .click();
  await expect(page.getByRole('heading', {level: 2, name: 'Between every region'})).toBeVisible();
  await expect(page.locator('.pm-key')).toContainText('Weight');
  await expect(page.locator('.pm-key')).not.toContainText('Synapses');
});
