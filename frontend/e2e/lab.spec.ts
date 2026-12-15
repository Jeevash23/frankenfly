import {expect, openApp, test} from './helpers';

// The experiment pages against the toy server: each runs a real, small toolkit job on a committed
// fly circuit and reads its report back.

test('an open-loop run on a committed fly circuit draws what changed, and Reports lists it', async ({
  page,
}) => {
  test.setTimeout(120_000);
  await openApp(page, '#/experiments/open-loop?circuit=fafb783-dna02');
  await expect(page.getByRole('heading', {level: 1, name: 'Open loop'})).toBeVisible();
  const form = page.getByRole('form', {name: 'Open-loop experiment'});
  await expect(form.getByRole('combobox').first()).toHaveValue('fafb783-dna02');
  // The brain's assumptions are said before anything runs.
  await expect(form.getByText(/From predicted transmitters/)).toBeVisible();
  await form.getByRole('button', {name: 'Run the experiment'}).click();
  const answer = page.getByRole('region', {name: 'The answer'});
  await expect(answer.getByRole('heading', {name: 'What changed'})).toBeVisible({timeout: 60_000});
  const row = answer.locator('.open-rows li').filter({hasText: 'DNa02'});
  await expect(row).toHaveClass(/marked/);
  await expect(row).toContainText('%');
  await expect(answer.getByText('Results describe this simulation, not the animal.')).toBeVisible();
  await expect(answer.getByRole('link', {name: 'Table (CSV)'})).toBeVisible();

  await answer.getByRole('link', {name: /Open it in Reports/}).click();
  await expect(page).toHaveURL(/#\/experiments\/reports\?id=app/);
  const list = page.getByRole('region', {name: 'Saved reports'});
  await expect(list.getByRole('button', {name: /Open loop\s+fafb783-dna02/}).first()).toBeVisible();
  await expect(page.locator('.report-view h3')).toContainText('Open loop');
  await expect(page.locator('.report-view .open-rows li').filter({hasText: 'DNa02'})).toBeVisible();
  // Filtering by who made it.
  await page.getByRole('button', {name: /^An agent/}).click();
  await expect(list.getByRole('button', {name: /Open loop\s+fafb783-dna02/})).toHaveCount(0);
  await page.getByRole('button', {name: /^This app/}).click();
  await expect(list.getByRole('button', {name: /Open loop\s+fafb783-dna02/}).first()).toBeVisible();
});

test('the open-loop form explains what it cannot send, and the server’s refusal in a sentence', async ({
  page,
}) => {
  await openApp(page, '#/experiments/open-loop?circuit=fafb783-dna02');
  const form = page.getByRole('form', {name: 'Open-loop experiment'});
  await form.getByRole('button', {name: 'Change a cell type'}).click();
  await form.getByRole('button', {name: 'Run the experiment'}).click();
  await expect(
    form.getByText('Choose a cell type for every change, or remove the empty one.'),
  ).toBeVisible();
  await form.getByRole('combobox', {name: 'Changed cell type 2', exact: true}).fill('NOT_A_TYPE');
  await form.getByRole('button', {name: 'Run the experiment'}).click();
  await expect(form.getByRole('alert')).toContainText('NOT_A_TYPE');
});

test('Other animals lists the larva recipe with its licence, its files and one way to import it', async ({
  page,
}) => {
  await openApp(page, '#/connectome/animals');
  // Exact: the larva with published signs is a second recipe whose title starts the same way.
  const plate = page.getByRole('article', {
    name: 'Drosophila larva brain (Winding et al. 2023)',
    exact: true,
  });
  await expect(plate).toBeVisible();
  await expect(plate.getByText(/^CC BY 4\.0/)).toBeVisible();
  await expect(plate.getByText('winding2023/Supplementary_Data_S2.csv')).toBeVisible();
  await expect(
    plate.getByText(
      /Imported\. Its circuit is on this computer\.|Not on this computer yet\.|Not imported yet\./,
    ),
  ).toBeVisible();
  await expect(
    plate
      .getByRole('button', {name: /^(Import|Download and import|Import again)/})
      .or(plate.getByRole('link', {name: /Run an experiment/}))
      .first(),
  ).toBeVisible();
});

test('a small shuffled-wiring run keeps the wiring and weight-placement effects apart', async ({
  page,
}) => {
  test.setTimeout(150_000);
  await openApp(page, '#/validate/shuffled-wiring?circuit=fafb783-dna02');
  const form = page.getByRole('form', {name: 'Shuffled-wiring comparison'});
  await expect(form.getByRole('combobox').first()).toHaveValue('fafb783-dna02');
  await form.getByRole('checkbox', {name: /^Strength/}).uncheck();
  await form.getByLabel('Draws of each').fill('2');
  await expect(form.getByText('4 wirings to score, plus the measured one.')).toBeVisible();
  await form.getByRole('button', {name: 'Run the comparison'}).click();
  const answer = page.getByRole('region', {name: 'The answer'});
  await expect(answer.getByRole('heading', {name: 'Where the measured wiring sits'})).toBeVisible({
    timeout: 120_000,
  });
  const wiring = answer.getByRole('region', {name: 'The wiring effect'});
  const placement = answer.getByRole('region', {name: 'The weight-placement effect'});
  await expect(wiring.getByText('Degree', {exact: true})).toBeVisible();
  await expect(placement.getByText('Weights', {exact: true})).toBeVisible();
  await expect(wiring.getByText('Weights', {exact: true})).toHaveCount(0);
  await expect(answer.getByText('Every draw kept its claims').first()).toBeVisible();
  await expect(answer.locator('.strip-measured').first()).toBeVisible();
});

test('the front page pokes the real fly model and says what changed, with its assumptions', async ({
  page,
}) => {
  test.setTimeout(120_000);
  await openApp(page, '#/overview');
  const poke = page.getByRole('region', {name: 'Silence one cell type, and ask the model.'});
  await poke.scrollIntoViewIfNeeded();
  await expect(poke.getByText('Signs come from predicted transmitters.')).toBeVisible();
  await poke.getByRole('button', {name: /^Silence AOTU025/}).click();
  await expect(poke.getByRole('button', {name: /^Silence AOTU025/})).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await expect(poke.getByText(/^DNa02 (fell|rose) by \d+%, from [\d.]+ to [\d.]+\.$/)).toBeVisible({
    timeout: 60_000,
  });
  await expect(poke.getByText('Results describe this simulation, not the animal.')).toBeVisible();
  // The plates follow the circuit list: the adult fly is always there.
  await expect(page.getByRole('article', {name: 'The adult fly'})).toBeVisible();
});
