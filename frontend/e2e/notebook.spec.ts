import {expect, openApp, test, unique} from './helpers';

test('turn a trace into a notebook, review a revision and export the evidence', async ({
  page,
  request,
}) => {
  test.setTimeout(145000);
  page.setDefaultTimeout(18000);
  const name = unique('Silencing');
  await openApp(page, '#/experiments/open-loop?circuit=fafb783-dna02');
  const form = page.getByRole('form', {name: 'Open-loop experiment'});
  await form.getByRole('checkbox', {name: /Watch it as it runs/}).check();
  await form.getByRole('button', {name: /Switch AOTU025 off part-way/}).click();
  await form.getByRole('button', {name: 'Run it and watch'}).click();
  const add = page.getByRole('link', {name: 'Add to notebook'});
  await expect(add).toBeVisible({timeout: 90000});
  await add.click();
  await page.getByLabel('Research question').fill(name);
  await page.getByLabel('Measure this trace').check();
  await page.getByRole('button', {name: '200–350 ms'}).click();
  await page.getByRole('button', {name: 'Measure window'}).click();
  await expect(page.getByText('Mean difference')).toBeVisible();
  await page.getByRole('button', {name: 'Save notebook'}).click();
  await expect(page.getByText('Saved revision 1')).toBeVisible();
  await page.getByLabel('Conclusion').fill('Investigate recovery.');
  await page.getByRole('button', {name: 'Save notebook'}).click();
  await expect(page.getByText('Saved revision 2')).toBeVisible();
  await page.getByRole('combobox', {name: 'Revision'}).selectOption('1');
  await expect(page.getByLabel('Conclusion')).toHaveValue('');
  await page.getByRole('button', {name: 'Reopen latest'}).click();
  await expect(page.getByLabel('Conclusion')).toHaveValue('Investigate recovery.');
  const url = await page.getByText('Export study', {exact: false}).getAttribute('href');
  const response = await request.get(url!);
  expect(response.ok()).toBeTruthy();
  const data = await response.json();
  expect(data.book.question).toEqual(name);
  expect(data.analysis.rows[0].start_ms).toEqual(200);
  expect(data.reports[data.book.reports[0]].trace.t_ms.length).toBeGreaterThan(10);
  await page.setViewportSize({width: 390, height: 844});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test('compare a seeded weight draw with a directed cut, with explicit mapping across circuits', async ({
  page,
  request,
}) => {
  test.setTimeout(120000);
  const ids: string[] = [];
  for (const extra of [
    {circuit: 'fafb783-dna02', probe: {kind: 'cut', source: 'LC10a', target: 'AOTU025'}},
    {
      circuit: 'fafb783-dna02-balanced',
      uncertainty: {seed: 4, spread: 0.2},
      manipulations: [{name: 'AOTU025', mode: 'silence'}],
    },
  ]) {
    const body = {
      ...extra,
      measure: ['DNa02'],
      drive: [{cell_type: 'LC10a', value: 0.5}],
      ms: 100,
      average_ms: 20,
    };
    const job = await request.post('/api/experiments/open-loop-trace', {data: body});
    expect(job.ok(), await job.text()).toBe(true);
    const {report} = await job.json();
    await expect
      .poll(
        async () => (await request.get('/api/reports/' + encodeURIComponent(report))).status(),
        {timeout: 45000, intervals: [500, 1000]},
      )
      .toBe(200);
    ids.push(report);
  }
  await openApp(page, '#/experiments/notebook');
  for (const id of ids) await page.getByLabel('Attach a report').selectOption(id);
  const checks = page.getByLabel('Measure this trace');
  await checks.nth(0).check();
  await checks.nth(1).check();
  const run = page.getByRole('button', {name: 'Compare responses'});
  await run.click();
  await expect(page.getByRole('alert').filter({hasText: 'correspond'})).toBeVisible();
  await page
    .getByLabel('How do the selected parts correspond')
    .fill('Same type in two selections. Exploratory comparison only.');
  await run.click();
  await expect(page.locator('.book-figures figure')).toHaveCount(2);
  await expect(page.getByText(/What changed ·/)).toContainText('circuit');
  await page.getByRole('button', {name: 'Compare report settings and outcomes'}).click();
  await expect(page.getByRole('region', {name: 'Evidence table'})).toBeVisible();
});
