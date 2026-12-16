import {expect, openApp, test} from './helpers';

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
  // The example's silencing became a switch on at 200 ms and a switch off at 350 ms.
  await expect(form.getByLabel('Time of switch 1, ms')).toHaveValue('200');
  await expect(form.getByLabel('What switch 1 does')).toHaveValue('silence');
  await expect(form.getByLabel('What switch 2 does')).toHaveValue('release');
  await expect(form.getByLabel('Cell type of switch 2')).toHaveValue('AOTU025');
  await expect(form.getByText(/samples of 4 parts, every 2 ms\./)).toBeVisible();
  // A switch outside the run is caught before anything is sent.
  await form.getByLabel('Time of switch 2, ms').fill('900');
  await form.getByRole('button', {name: 'Run it and watch'}).click();
  await expect(form.getByText(/Switch 2 is at 900 ms/)).toBeVisible();
  await form.getByLabel('Time of switch 2, ms').fill('350');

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
  await expect(traces.locator('.tf-now')).toHaveCount(4); // "now" crosses every row
  // Going to the first switch moves "now" on the scrubber, and the keyboard steps from there.
  await switches.getByRole('button', {name: /^Go to 200 ms/}).click();
  const slider = answer.getByRole('slider', {name: 'The film’s time'});
  await expect(slider).toHaveAttribute('aria-valuetext', '200 ms of 500 ms');
  await traces.focus();
  await page.keyboard.press('ArrowRight');
  await expect(slider).toHaveAttribute('aria-valuetext', '202 ms of 500 ms');
  // The film paints every measured part, and shows the change on request.
  const film = answer.getByRole('group', {name: /^The film of 4 parts/});
  await expect(film.locator('canvas')).toBeVisible();
  await answer.getByRole('button', {name: 'Change against the baseline'}).click();
  await expect(answer.getByText(/fell · 0 ·/)).toBeVisible();
  await film.focus();
  await page.keyboard.press('Space');
  await expect(answer.getByRole('button', {name: 'Pause'})).toBeVisible();
  await page.keyboard.press('Space');
  await expect(answer.getByRole('button', {name: 'Play'})).toBeVisible();
  await expect(answer.getByText('Results describe this simulation, not the animal.')).toBeVisible();

  await answer.getByRole('link', {name: /Open it in Reports/}).click();
  await expect(page).toHaveURL(/#\/experiments\/reports\?id=app.*open-loop-trace/);
  await expect(page.locator('.report-view h3')).toContainText('Open loop over time');
  await expect(page.locator('.report-view .trace-figure .tf-row').first()).toBeVisible();
  await expect(page.locator('.report-view .activity-film canvas')).toBeVisible();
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
