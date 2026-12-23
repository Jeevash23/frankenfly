import {mkdirSync, rmSync, writeFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {expect, openApp, test} from './helpers';

const ROOT = fileURLToPath(new URL('../..', import.meta.url));

// Open loop over time against the toy server, on a committed fly circuit: the form turns its change
// into a switch on and off, the run draws its traces and its film, "now" moves with the keyboard,
// and Reports opens the saved trace the same way.

test('a run watched over time switches a part off and on, and draws traces and a film', async ({
  page,
}) => {
  test.setTimeout(150_000);
  await openApp(page, '#/experiments/open-loop?circuit=fafb783-dna02');
  const form = page.getByRole('form', {name: 'Open-loop experiment'});
  await expect(form.getByRole('combobox').first()).toHaveValue('fafb783-dna02');
  await form.getByRole('checkbox', {name: /Watch it as it runs/}).check();
  // Watching changes nothing entered: the silencing still holds from the start.
  await expect(form.getByRole('combobox', {name: 'Changed cell type 1', exact: true})).toHaveValue(
    'AOTU025',
  );
  await expect(form.getByLabel('Time of switch 1, ms')).toHaveCount(0);
  // The example is a labelled action, and it says what it moves.
  await form.getByRole('button', {name: 'Switch AOTU025 off part-way, then let go'}).click();
  await expect(form.getByLabel('Time of switch 1, ms')).toHaveValue('200');
  await expect(form.getByLabel('What switch 1 does')).toHaveValue('silence');
  await expect(form.getByLabel('What switch 2 does')).toHaveValue('release');
  await expect(form.getByLabel('Cell type of switch 2')).toHaveValue('AOTU025');
  await expect(form.getByRole('combobox', {name: 'Changed cell type 1', exact: true})).toHaveCount(
    0,
  );
  await form.getByRole('button', {name: 'Measure it too'}).click();
  await expect(form.getByText(/251 samples of 4 parts, one every 2 ms\./)).toBeVisible();
  // A switch outside the run is marked on its row before anything is sent, and so is an empty time.
  await form.getByLabel('Time of switch 2, ms').fill('900');
  await expect(
    form.getByText(/Switch 2 is at 900 ms, outside the 500 ms run/).first(),
  ).toBeVisible();
  await form.getByLabel('Time of switch 2, ms').fill('');
  await expect(form.getByText('Give switch 2 a time in ms.').first()).toBeVisible();
  await form.getByLabel('Time of switch 2, ms').fill('350');
  // The form survives a reload, switches and all.
  await page.reload();
  await expect(form.getByLabel('Time of switch 2, ms')).toHaveValue('350');
  await expect(form.getByRole('checkbox', {name: /Watch it as it runs/})).toBeChecked();

  await form.getByRole('button', {name: 'Run it and watch'}).click();
  const answer = page.getByRole('region', {name: 'The answer'});
  await expect(answer.getByRole('heading', {name: 'What happened over time'})).toBeVisible({
    timeout: 90_000,
  });
  const switches = answer.getByRole('list', {name: 'The switches'});
  await expect(switches.getByText('Silence AOTU025')).toBeVisible();
  await expect(switches.getByText('Release AOTU025')).toBeVisible();
  const traces = answer.getByRole('group', {name: /^Activity over time of/});
  await expect(traces.locator('.tf-row').filter({hasText: 'AOTU025'})).toContainText(
    'changed by hand',
  );
  await expect(traces.locator('.tf-nowline')).toHaveCount(1); // one red line through every row
  // Going to the first switch moves "now" on the scrubber, and the keyboard steps from there.
  await switches.getByRole('button', {name: /^Go to 200 ms/}).click();
  const slider = answer.getByRole('slider', {name: 'The film’s time'});
  await expect(slider).toHaveAttribute('aria-valuetext', '200 ms of 500 ms');
  await traces.focus();
  await page.keyboard.press('ArrowRight');
  await expect(slider).toHaveAttribute('aria-valuetext', '202 ms of 500 ms');
  // The film paints every measured part, as named tiles for so few, and shows the difference.
  const film = answer.getByRole('group', {name: /^The film of 4 parts/});
  await expect(film.locator('.film-tile')).toHaveCount(4);
  await answer.getByRole('button', {name: 'Difference from the run without the changes'}).click();
  await expect(answer.getByText(/less active · 0 ·/)).toBeVisible();
  // The keyboard reads a part out without a mouse.
  await film.focus();
  await page.keyboard.press('ArrowRight');
  await expect(answer.locator('.film-readout strong')).not.toBeEmpty();
  await page.keyboard.press('Space');
  await expect(answer.getByRole('button', {name: 'Pause'})).toBeVisible();
  await page.keyboard.press('Space');
  await expect(answer.getByRole('button', {name: 'Play'})).toBeVisible();
  await expect(answer.getByText('Results describe this simulation, not the animal.')).toBeVisible();

  await answer.getByRole('link', {name: /Open it in Reports/}).click();
  await expect(page).toHaveURL(/#\/experiments\/reports\?id=app.*open-loop-trace/);
  await expect(page.locator('.report-view h3')).toContainText('Open loop over time');
  await expect(page.locator('.report-view .trace-figure .tf-row').first()).toBeVisible();
  await expect(page.locator('.report-view .activity-film .film-tile')).toHaveCount(4);
});

test('a run over time that is too big to keep is refused in a sentence', async ({page}) => {
  await openApp(page, '#/experiments/open-loop?circuit=fafb783-dna02');
  const form = page.getByRole('form', {name: 'Open-loop experiment'});
  await expect(form.getByRole('combobox').first()).toHaveValue('fafb783-dna02');
  await form.getByRole('checkbox', {name: /Watch it as it runs/}).check();
  await page.getByText('Timing and model').click();
  await form.getByLabel('Record every, ms').fill('1');
  await form.getByLabel('Run, ms').fill('5000');
  await expect(form.getByText(/over the cap of 1,000\. Record less often\./)).toBeVisible();
});

test('unticking Over time sends exactly the change the form shows', async ({page}) => {
  await openApp(page, '#/experiments/open-loop?circuit=fafb783-dna02');
  const form = page.getByRole('form', {name: 'Open-loop experiment'});
  await expect(form.getByRole('combobox').first()).toHaveValue('fafb783-dna02');
  await form.getByLabel('How to change cell type 1').selectOption('scale');
  await form.getByLabel('Scale factor of cell type 1').fill('0.3');
  const watch = form.getByRole('checkbox', {name: /Watch it as it runs/});
  await watch.check();
  await watch.uncheck();
  const sent = page.waitForRequest((r) => r.url().endsWith('/api/experiments/open-loop'));
  await form.getByRole('button', {name: 'Run the experiment'}).click();
  const body = (await sent).postDataJSON();
  expect(body.manipulations).toEqual([{name: 'AOTU025', side: 'both', mode: 'scale', value: 0.3}]);
  expect(body.measure).toEqual(['DNa02', 'AOTU019', 'CB0359']);
  // A cleared value is never sent as 0.
  await form.getByLabel('Scale factor of cell type 1').fill('');
  await form.getByRole('button', {name: 'Run the experiment'}).click();
  await expect(form.getByText('Give the change of AOTU025 a value.')).toBeVisible();
});

test('a damaged trace report is said in a sentence and the Reports page stays up', async ({
  page,
}) => {
  const id = `e2e-damaged-${Date.now().toString(36)}-open-loop-trace`;
  const folder = `${ROOT}/runs/toolkit`;
  mkdirSync(folder, {recursive: true});
  const file = `${folder}/${id}.json`;
  writeFileSync(
    file,
    JSON.stringify({
      command: 'open-loop-trace',
      circuit: 'fafb783-dna02',
      ms: 4,
      average_ms: 2,
      record_every_ms: 2,
      events: [],
      rows: [],
      drive: [],
      interventions: [],
      labels: {},
      trace: {t_ms: [0, 2, 4], parts: [{cell_type: 'DNa02'}], manipulated: [[0, null, 1]]},
    }),
  );
  try {
    await openApp(page, `#/experiments/reports?id=${id}`);
    await expect(page.getByRole('alert')).toContainText('This trace cannot be drawn.');
    await expect(page.getByRole('alert')).toContainText('without the changes are missing');
    await expect(page.getByRole('region', {name: 'Saved reports'})).toBeVisible();
    await expect(page.locator('.report-view h3')).toContainText('Open loop over time');
  } finally {
    rmSync(file, {force: true});
  }
});
