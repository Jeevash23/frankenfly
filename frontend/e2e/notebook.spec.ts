import {existsSync, statSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {APP_ROOT, expect, openApp, test, unique} from './helpers';

const NOTEBOOKS = 'runs/notebooks/studies.sqlite3';
// When this checkout's own notebooks were last written, or null when it has none.
const written = () => {
  const file = fileURLToPath(new URL(`../../${NOTEBOOKS}`, import.meta.url));
  return existsSync(file) ? statSync(file).mtimeMs : null;
};

test('turn a trace into a notebook, review a revision and export the evidence', async ({
  page,
  request,
}) => {
  test.setTimeout(145000);
  page.setDefaultTimeout(18000);
  const name = unique('Silencing');
  const before = written();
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
  // It went into the temporary copy, never into the notebooks of the person running the tests.
  expect(existsSync(`${APP_ROOT}/${NOTEBOOKS}`)).toBe(true);
  expect(written()).toBe(before);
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
  const table = page.getByRole('region', {name: 'Evidence table'});
  await expect(table).toBeVisible();
  // The results come first, in words, and settings read as words too.
  await expect(table.getByRole('row').nth(1)).toContainText(
    /^ResultCutting the connections from LC10a to AOTU025 lowered DNa02 by \d+%/,
  );
  await expect(table.getByRole('row', {name: /^Changed/})).toContainText('AOTU025 silenced');
});

test('a report from another tab says where it went and can move to the last used notebook', async ({
  page,
  context,
  request,
}) => {
  const reports: string[] = [];
  for (const value of [0.4, 0.6]) {
    const job = await request.post('/api/experiments/open-loop', {
      data: {
        circuit: 'fafb783-dna02',
        measure: ['DNa02'],
        drive: [{cell_type: 'LC10a', value}],
        ms: 60,
        average_ms: 20,
      },
    });
    expect(job.ok(), await job.text()).toBe(true);
    const {report} = await job.json();
    await expect
      .poll(
        async () => (await request.get(`/api/reports/${encodeURIComponent(report)}`)).status(),
        {
          timeout: 45000,
        },
      )
      .toBe(200);
    reports.push(report);
  }
  const attach = (id: string) => `#/experiments/notebook?attach=${encodeURIComponent(id)}`;
  const name = unique('Two tabs');
  await openApp(page, attach(reports[0]));
  const note = page.getByRole('group', {name: 'The report you added'});
  await expect(note).toContainText('The report was added to a new notebook.');
  await page.getByLabel('Research question').fill(name);
  await page.getByRole('button', {name: 'Save notebook'}).click();
  await expect(page.getByText('Saved revision 1')).toBeVisible();
  await expect(note).toHaveCount(0);

  // A second tab has no draft of its own. The report can still join the notebook of the first.
  const second = await context.newPage();
  const asked: string[] = [];
  second.on('dialog', (dialog) => {
    asked.push(dialog.message());
    void dialog.accept();
  });
  await openApp(second, attach(reports[1]));
  const there = second.getByRole('group', {name: 'The report you added'});
  await expect(there).toContainText('The report was added to a new notebook.');
  // The note and its choices outlast a reload, so that the report can still go along.
  await second.reload();
  await expect(there).toContainText('The report was added to a new notebook.');
  await there.getByRole('button', {name: `Add it to “${name}” instead`}).click();
  await expect(there).toContainText(`The report was added to “${name}”.`);
  await expect(second.getByRole('link', {name: reports[0], exact: true})).toBeVisible();
  // Each piece of evidence is its result in a sentence, with its own drawing under it.
  const evidence = second.locator('.attachment').first();
  await expect(evidence.locator('.attachment-result')).toHaveText(
    /^DNa02 averaged 0\.\d+, with LC10a driven at 0\.4\.$/,
  );
  await expect(evidence.locator('.open-rows li')).toHaveCount(1);
  await expect(second.getByRole('link', {name: reports[1], exact: true})).toBeVisible();
  expect(asked, 'nothing else was unsaved').toEqual([]);

  // Other unsaved work is asked about, and the report still goes along, by the list too.
  await second.getByLabel('Hypothesis').fill('Not saved.');
  await second.getByRole('button', {name: 'Start a new notebook with it'}).click();
  await expect(second.getByLabel('Research question')).toHaveValue('');
  await expect(second.getByRole('link', {name: reports[1], exact: true})).toBeVisible();
  await expect(second.getByRole('link', {name: reports[0], exact: true})).toHaveCount(0);
  expect(asked).toHaveLength(1);
  const id = await second.getByRole('option', {name, exact: true}).getAttribute('value');
  await second.getByRole('combobox', {name: 'Open notebook'}).selectOption(id!);
  await expect(second.getByRole('link', {name: reports[1], exact: true})).toBeVisible();
  await second.getByRole('button', {name: 'Save notebook'}).click();
  await expect(second.getByText('Saved revision 2')).toBeVisible();
  const saved = await (await request.get(`/api/notebooks/${id}`)).json();
  expect(saved.book.reports).toEqual(reports);
});
