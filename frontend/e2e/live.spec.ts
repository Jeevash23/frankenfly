import {expect, openApp, test} from './helpers';

// The Live brain page against the toy server, on a committed fly circuit: a run starts paused with
// what to try first, runs, takes a switch chosen from the list and from the map, shows the readings
// change, lets go, saves as an ordinary trace report and opens it in Reports. Then a run ended
// elsewhere is said in a sentence.

test('a live run takes a switch, shows the change, lets go and saves as a report', async ({
  page,
}) => {
  test.setTimeout(150_000);
  await openApp(page, '#/simulate/live-brain?circuit=fafb783-dna02');
  const transport = page.getByRole('region', {name: 'Transport'});
  await expect(transport).toBeVisible({timeout: 60_000});
  await expect(page.getByRole('region', {name: 'What to try first'})).toContainText(
    'Then choose AOTU025 and silence it',
  );
  await expect(transport).toContainText('0 of 64 switches');
  await expect(page.locator('.bm-canvas')).toBeVisible();

  // Run, with the button; the clock moves.
  await transport.getByRole('button', {name: 'Run', exact: true}).click();
  await expect(transport.getByText('Running')).toBeVisible();
  await expect
    .poll(
      async () =>
        Number((await page.locator('.live-time span').first().textContent())?.replace(/,/g, '')),
      {
        timeout: 20_000,
      },
    )
    .toBeGreaterThan(120);

  // Choose AOTU025 by name and silence it.
  await page.getByPlaceholder('Name of a part').fill('AOTU025');
  await page.locator('.live-find-list button', {hasText: 'AOTU025'}).first().click();
  const card = page.locator('.live-card');
  await expect(card.getByRole('heading', {name: 'AOTU025'})).toBeVisible();
  await card.getByRole('button', {name: 'Silence AOTU025'}).click();
  const now = page.getByRole('region', {name: 'What is switched now'});
  await expect(now.getByRole('list', {name: 'Switched now'})).toContainText('AOTU025 silenced', {
    timeout: 15_000,
  });
  await expect(card.getByRole('button', {name: 'Already silenced'})).toBeDisabled();
  await expect(page.locator('.live-log-list')).toContainText('silence AOTU025');
  await expect(transport).toContainText('1 of 64 switches');
  // The readings change: DNa02 falls below the run without the changes.
  const dna02 = page.locator('.lt-row', {hasText: 'DNa02'}).locator('.lt-numbers');
  await expect(dna02).toContainText(/−\d+%/, {timeout: 20_000});

  // A part chosen on the map by keyboard opens its card too.
  await page.locator('.bm-canvas').focus();
  await page.keyboard.press('Home');
  await page.keyboard.press('Enter');
  await expect(card.locator('.live-card-title')).toBeFocused();

  // Let go, from the strip of what is switched.
  await now.getByRole('button', {name: 'Release AOTU025'}).click();
  await expect(now.getByText('Nothing is switched.')).toBeVisible({timeout: 15_000});
  await expect(page.locator('.live-log-list li').first()).toContainText('release AOTU025');

  // Space pauses; then the run is saved as an ordinary trace report.
  await page.locator('.live-traces h2').click();
  await page.keyboard.press('Space');
  await expect(transport.getByText('Paused')).toBeVisible();
  const keep = page.getByRole('region', {name: 'Save or repeat this run'});
  await expect(keep).toContainText('Saving reruns it from rest as an open-loop trace');
  await keep.getByRole('button', {name: 'Save this run'}).click();
  const link = keep.getByRole('link', {name: /Saved\. Open it in Reports/});
  await expect(link).toBeVisible({timeout: 90_000});
  await link.click();
  await expect(page).toHaveURL(/#\/experiments\/reports\?id=app.*open-loop-trace/);
  await expect(page.locator('.report-view h3')).toContainText('Open loop over time');
  await expect(page.locator('.report-view').getByText('silence AOTU025').first()).toBeVisible();
  await expect(page.locator('.report-view .trace-figure .tf-row').first()).toBeVisible();

  // Coming back finds the run as it was, paused.
  await page.goBack();
  await expect(page.getByRole('region', {name: 'Transport'})).toContainText('Paused');
  await expect(page.locator('.live-log-list')).toContainText('release AOTU025');
});

test('a run ended elsewhere says so and offers a new one', async ({page, request}) => {
  await openApp(page, '#/simulate/live-brain?circuit=fafb783-dna02');
  const transport = page.getByRole('region', {name: 'Transport'});
  await expect(transport).toBeVisible({timeout: 60_000});
  const id = await page.evaluate(
    () => JSON.parse(sessionStorage.getItem('digitalfly.live.session') ?? '{}').id as string,
  );
  expect(id).toMatch(/^[0-9a-f]{16}$/);
  expect((await request.delete(`/api/live/${id}`)).ok()).toBe(true);
  await transport.getByRole('button', {name: 'Run', exact: true}).click();
  await expect(page.getByText('This run has ended.')).toBeVisible({timeout: 15_000});
  await expect(page.getByText('This run was ended from its page.')).toBeVisible();
  await page.getByRole('button', {name: 'Start a new run here'}).click();
  await expect(page.getByRole('region', {name: 'Transport'})).toContainText('0 of 64 switches', {
    timeout: 60_000,
  });
});
