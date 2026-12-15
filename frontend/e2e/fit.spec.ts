import {expect, openApp, test, unique} from './helpers';

// Fit a brain against the toy server: a small fit of the fly's DNa02 circuit runs as a job, its
// honesty report is drawn, it is saved as a fitted brain, and Open loop runs that brain as fitted.
// Every fitted brain a test saves is deleted after it, so the circuit folder is left as it was.

const saved: string[] = [];
test.afterEach(async ({request}) => {
  for (const name of saved.splice(0)) await request.delete(`/api/edits/${name}`);
});

test('a small fit runs, its report says what was and was not fitted, and the fitted brain runs as fitted', async ({
  page,
}) => {
  test.setTimeout(240_000);
  await openApp(page, '#/experiments/fit?circuit=fafb783-dna02');
  await expect(page.getByRole('heading', {level: 1, name: 'Fit a brain'})).toBeVisible();
  const form = page.getByRole('form', {name: 'Fit a brain'});
  await expect(form.getByRole('combobox').first()).toHaveValue('fafb783-dna02');
  await expect(form.getByText('Nothing measured is ever fitted.', {exact: false})).toBeVisible();
  // The example target is there, with its source said to be illustrative.
  await expect(form.getByRole('textbox', {name: 'Target 1 source'})).toHaveValue(/^Illustrative/);
  // A target with nothing measured is stopped before it is sent.
  await form.getByRole('button', {name: 'Add a target'}).click();
  await form.getByRole('button', {name: 'Fit the brain'}).click();
  await expect(form.getByText('Target 2 measures nothing. Choose a part.')).toBeVisible();
  await form.getByRole('button', {name: 'Remove target 2'}).click();
  await form.getByText('Runs and budget').click();
  await form.getByRole('spinbutton', {name: 'Run (ms)'}).fill('120');
  await form.getByRole('spinbutton', {name: 'Averaged (ms)'}).fill('40');
  await form.getByRole('button', {name: 'Fit the brain'}).click();

  const answer = page.getByRole('region', {name: 'The answer'});
  await expect(answer.getByRole('heading', {name: 'How well it fits'})).toBeVisible({
    timeout: 180_000,
  });
  // Warnings in words, first: one target and one setting, and no held-out check.
  await expect(answer.getByRole('list', {name: 'Warnings'})).toContainText('No held-out check');
  await expect(answer.locator('.fit-rows li')).toHaveCount(1);
  await expect(answer.locator('.fit-setting-rows li').first()).toContainText('global gain');
  await expect(answer.getByText('No wiring test was asked for', {exact: false})).toBeVisible();
  await expect(answer.getByText('Nothing measured was fitted', {exact: false})).toBeVisible();
  await expect(answer.getByText('Results describe this simulation, not the animal.')).toBeVisible();

  const name = unique('e2e');
  saved.push(`edit-fit-${name}`);
  const save = answer.getByRole('form', {name: 'Save the fitted brain'});
  await save.getByRole('textbox').fill(name);
  await save.getByRole('button', {name: 'Save the fitted brain'}).click();
  await expect(save.getByRole('status')).toContainText('FITTED, not measured');
  await save.getByRole('link', {name: /Run an experiment on it, as fitted/}).click();
  await expect(page).toHaveURL(/#\/experiments\/open-loop\?circuit=edit-fit-/);
  const open = page.getByRole('form', {name: 'Open-loop experiment'});
  await expect(open.getByRole('combobox').first()).toHaveValue(`edit-fit-${name}`);
  await expect(open.getByRole('checkbox', {name: /Run it as fitted/})).toBeChecked();
  await expect(
    open.getByText('Chosen by a fit to targets, not measured', {exact: false}),
  ).toBeVisible();
});

test('the server refuses a fit that cannot run, in a sentence', async ({page}) => {
  await openApp(page, '#/experiments/fit?circuit=fafb783-dna02');
  const form = page.getByRole('form', {name: 'Fit a brain'});
  await expect(form.getByRole('combobox').first()).toHaveValue('fafb783-dna02');
  await form.getByRole('combobox', {name: 'Add to signs to fit'}).fill('DNa02');
  await form.getByRole('button', {name: 'Add', exact: true}).first().click();
  await form.getByRole('button', {name: 'Fit the brain'}).click();
  await expect(form.getByRole('alert')).toContainText('already have a sign');
});
