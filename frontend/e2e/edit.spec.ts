import {expect, openApp, test, unique} from './helpers';

// Edit a brain against the toy server, on a committed fly circuit: build an edit from the parts,
// see it drawn before saving, save it, ask the question on the brain and on its edit, and delete it.
// Every edit a test saves is deleted after it, so the circuit folder is left as it was.

const saved: string[] = [];
test.afterEach(async ({request}) => {
  for (const name of saved.splice(0)) await request.delete(`/api/edits/${name}`);
});

async function addPart(page: import('@playwright/test').Page, group: string, part: string) {
  const picker = page.getByRole('group', {name: group, exact: true});
  await picker.getByRole('combobox').first().fill(part);
  await picker.getByRole('button', {name: `Add to ${group}`}).click();
  await expect(picker.locator('.type-chips')).toContainText(part);
}

test('an edit is made from parts, drawn before saving, saved and compared with its parent', async ({
  page,
  request,
}) => {
  await openApp(page, '#/overview');
  await page
    .getByRole('navigation', {name: 'Main navigation'})
    .getByRole('link', {name: 'Edit a brain'})
    .click();
  await expect(page).toHaveURL(/#\/connectome\/edit/);
  await expect(page.getByRole('heading', {level: 1, name: 'Edit a brain'})).toBeVisible();

  await page.goto('/#/connectome/edit?parent=fafb783-dna02');
  await expect(page.getByText('What will change appears here.')).toBeVisible();

  // A cut that does not exist is refused with a sentence, and nothing is added.
  await addPart(page, 'From', 'DNa02');
  await addPart(page, 'Onto', 'LC10a');
  await page.getByRole('button', {name: 'Add this edit'}).click();
  await expect(page.getByRole('alert')).toContainText('No connection runs from DNa02 onto LC10a');
  await expect(page.locator('.ed-ops')).toHaveCount(0);

  // The strongest input of DNa02, cut.
  await page.getByRole('button', {name: 'Leave out DNa02'}).click();
  await page.getByRole('button', {name: 'Leave out LC10a'}).click();
  await addPart(page, 'From', 'PS049');
  await addPart(page, 'Onto', 'DNa02');
  await page.getByRole('button', {name: 'Add this edit'}).click();
  const ops = page.locator('.ed-ops');
  await expect(ops).toContainText('Cut PS049 onto DNa02. 2 connections and 731 synapses removed.');
  await expect(page).toHaveURL(/ops=/);

  // Drawn before saving: the numbers, the close-up with the cut in red, the matrix cells.
  const answer = page.getByRole('region', {name: 'What will change'});
  await expect(answer.locator('.ed-totals')).toContainText('78,613');
  await expect(answer.getByRole('group', {name: /DNa02 before and after the edit/})).toBeVisible();
  await expect(answer.locator('.ed-cross')).toHaveCount(1);
  await expect(
    answer.getByRole('img', {name: /cells of the matrix this edit touches/}),
  ).toBeVisible();
  await expect(answer.locator('.lab-tag[data-kind="edited"]')).toBeVisible();

  // A second edit by choosing a partner in the drawing, then the order is changed.
  await page.locator('.ed-composer').getByRole('button', {name: 'Set a sign'}).click();
  await addPart(page, 'Set the sign of', 'DNa02');
  await page.getByRole('button', {name: 'Excitatory'}).click();
  await page.getByRole('button', {name: 'Add this edit'}).click();
  await expect(page.getByRole('alert')).toContainText('already has excitatory');
  await page.getByRole('button', {name: 'Inhibitory'}).click();
  await page.getByRole('button', {name: 'Add this edit'}).click();
  await expect(ops.locator('li')).toHaveCount(2);
  await page.getByRole('button', {name: 'Move edit 2 up'}).click();
  await expect(ops.locator('li').first()).toContainText('Set DNa02 to inhibitory');

  // Saved under a name; it is listed with its parent and its operations in words.
  const name = unique('e2e');
  await page.locator('.ed-name-field input').fill(name);
  await page.getByPlaceholder(/What does this change do/).fill('Does DNa02 need PS049?');
  await page.getByRole('button', {name: 'Save the edited brain'}).click();
  saved.push(`edit-${name}`);
  await expect(page.getByRole('status').filter({hasText: 'Saved as'})).toContainText(
    `edit-${name}`,
  );
  const list = page.getByRole('region', {name: 'Edited brains'});
  const item = list.locator('li', {hasText: `edit-${name}`}).first();
  await expect(item).toContainText('copy of fafb783-dna02');
  await expect(item).toContainText('“Does DNa02 need PS049?”');
  const circuits = await (await request.get('/api/connectome/circuits')).json();
  const listed = circuits.circuits.find((c: {name: string}) => c.name === `edit-${name}`);
  expect(listed.edited.parent).toBe('fafb783-dna02');

  // The question: one open-loop experiment on the brain and on its edit, side by side.
  const question = page.getByRole('region', {name: 'Ask the question'});
  await question.getByRole('button', {name: 'Run on both'}).click();
  await expect(question.locator('.ed-verdict')).toContainText(
    /differs? between the brain and its edit/,
    {
      timeout: 80_000,
    },
  );
  await expect(question.locator('.ed-cmp-row.differs').first()).toBeVisible();
  await expect(question.locator('.lab-tag[data-kind="edited"]').first()).toBeVisible();

  // Deleted from the list, with a second word first.
  await item.getByRole('button', {name: 'Delete'}).click();
  await item.getByRole('button', {name: 'Delete'}).click();
  await expect(list.locator('li', {hasText: `edit-${name}`})).toHaveCount(0);
  saved.splice(0);
});

test('the editor never deletes a measured circuit and edits stay off the front page plates', async ({
  page,
  request,
}) => {
  const refused = await request.delete('/api/edits/fafb783-dna02');
  expect(refused.status()).toBe(422);
  const name = `edit-${unique('plate')}`;
  const made = await request.post('/api/edits', {
    data: {
      parent: 'fafb783-dna02',
      name: name.replace(/^edit-/, ''),
      operations: [{op: 'cut', pre: {types: ['PS049']}, post: {types: ['DNa02']}}],
    },
  });
  expect(made.status(), await made.text()).toBe(201);
  saved.push(name);
  await openApp(page, '#/overview');
  const before = await page.locator('.frontispiece, body').first().textContent();
  expect(before).not.toContain(name);
  await page.goto(`/#/connectome/parts?circuit=${name}`);
  await expect(page.locator('.pp-labels .lab-tag[data-kind="edited"]')).toBeVisible();
});
