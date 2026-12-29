import {mkdirSync, rmSync, writeFileSync} from 'node:fs';
import {APP_ROOT, expect, openApp, resetToy, test} from './helpers';

// The app shell: old addresses, the sidebar, the theme toggle, the command palette and the
// phone drawer.

test.beforeEach(async ({request}) => {
  await resetToy(request);
});

test('addresses from before the sidebar open the page that holds the same view', async ({page}) => {
  for (const [old, now, title] of [
    ['#/experiments', '#/experiments/protocols', 'Protocols & comparisons'],
    ['#/atlas/anatomy', '#/anatomy/atlas', 'Male & female anatomy'],
    ['#/atlas/circuit', '#/connectome/circuit', 'Live circuit'],
    ['#/atlas/build', '#/connectome/build', 'Build a circuit'],
    ['#/atlas/explore', '#/connectome/explorer', 'Connectivity explorer'],
    ['#/atlas/connectivity', '#/anatomy/connectivity', 'Imported connectivity'],
    ['#/somewhere', '#/overview', 'Overview'],
  ]) {
    await page.goto(`/${old}`);
    await expect(page).toHaveURL(new RegExp(`${now.replace(/[/#]/g, '\\$&')}$`));
    await expect(page.getByRole('heading', {level: 1, name: title, exact: true})).toBeVisible();
  }
  // A redirect replaces the old address, so Back does not bounce through it.
  await page.goto('/#/workbench');
  await page.goto('/#/atlas/build');
  await expect(page).toHaveURL(/#\/connectome\/build$/);
  await page.goBack();
  await expect(page).toHaveURL(/#\/workbench$/);
});

test('the Overview summarises the lab and links to every section', async ({page}) => {
  await openApp(page, '#/overview');
  await expect(
    page.getByText('Results are properties of these models, not fly biology.'),
  ).toBeVisible();
  for (const name of [
    'Simulation',
    'Reports',
    'Notebooks',
    'Recent runs',
    'Jobs',
    'Scorecards',
    'Plugins',
  ])
    await expect(page.getByRole('heading', {level: 2, name, exact: true})).toBeVisible();
  await expect(page.getByText('PAUSED', {exact: true})).toBeVisible();
  // The quick actions are in the palette.
  await page.keyboard.press('Control+k');
  await page.getByRole('combobox').fill('Explore DNa02');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/#\/connectome\/explorer$/);
  await expect(page.getByRole('heading', {level: 1, name: 'Connectivity explorer'})).toBeVisible();
  await expect(page.getByLabel('Cell types or neurons', {exact: false}).first()).toHaveValue(
    /DNa02/,
  );
});

test('the footer names the walking controller only where the fly walks', async ({page}) => {
  await openApp(page, '#/workbench');
  const footer = page.locator('footer');
  await expect(footer.getByText(/walking controller/i)).toBeVisible();
  await page.goto('/#/connectome/animals');
  await expect(page.getByRole('heading', {level: 1, name: 'Other animals'})).toBeVisible();
  await expect(footer.getByRole('button', {name: 'Model & sources'})).toBeVisible();
  await expect(footer.getByText(/walking controller/i)).toHaveCount(0);
});

test('the Overview opens on the latest results and notebooks', async ({page, request}) => {
  const job = await request.post('/api/experiments/open-loop', {
    data: {circuit: 'fafb783-dna02', drive: [{cell_type: 'LC10a'}], measure: ['DNa02'], ms: 40},
  });
  // Averaging over more than the run is refused, and a refused run leaves nothing to list.
  expect(job.status()).toBe(422);
  const ran = await request.post('/api/experiments/open-loop', {
    data: {
      circuit: 'fafb783-dna02',
      drive: [{cell_type: 'LC10a', value: 0.5}],
      measure: ['DNa02'],
      ms: 40,
      average_ms: 10,
    },
  });
  const {report} = await ran.json();
  await expect
    .poll(async () => (await request.get(`/api/reports/${encodeURIComponent(report)}`)).status(), {
      timeout: 45_000,
    })
    .toBe(200);
  const question = 'What does the Overview show?';
  await request.post('/api/notebooks', {data: {question, reports: [report]}});
  await openApp(page, '#/overview');
  const reports = page.getByRole('region', {name: 'Reports'});
  await expect(reports.getByText(/^DNa02 averaged .*, with LC10a driven at 0\.5\.$/)).toBeVisible();
  await page.getByRole('region', {name: 'Notebooks'}).getByRole('link', {name: question}).click();
  await expect(page.getByLabel('Research question')).toHaveValue(question);
  await expect(page.locator('.attachment-result')).toContainText('DNa02 averaged');
});

test('the theme toggle switches to dark, is remembered, and can follow the system again', async ({
  page,
}) => {
  await page.emulateMedia({colorScheme: 'light'});
  await openApp(page, '#/overview');
  const html = page.locator('html');
  const canvas = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  const light = await canvas();
  await page.getByRole('button', {name: 'Switch to the dark theme'}).click();
  await expect(html).toHaveAttribute('data-theme', 'dark');
  expect(await canvas()).not.toBe(light);
  expect(await page.evaluate(() => localStorage.getItem('digitalfly.theme'))).toBe('dark');

  // Remembered across a reload, applied before the app starts.
  await page.reload();
  await expect(html).toHaveAttribute('data-theme', 'dark');
  await expect(page.getByRole('button', {name: 'Switch to the light theme'})).toBeVisible();

  // Without a choice, the system's dark preference applies through the media query.
  await page.evaluate(() => localStorage.removeItem('digitalfly.theme'));
  await page.emulateMedia({colorScheme: 'dark'});
  await page.reload();
  await expect(html).not.toHaveAttribute('data-theme', /./);
  expect(await canvas()).not.toBe(light);
  await page.getByRole('button', {name: 'Switch to the light theme'}).click();
  await expect(html).toHaveAttribute('data-theme', 'light');
  expect(await canvas()).toBe(light);
});

test('Ctrl+K opens the command palette to jump to pages and run actions', async ({page}) => {
  await openApp(page, '#/workbench');
  await page.keyboard.press('Control+k');
  const palette = page.getByRole('dialog', {name: 'Command palette'});
  await expect(palette).toBeVisible();
  const search = palette.getByRole('combobox', {name: /Search pages/});
  await expect(search).toBeFocused();
  await search.fill('run lib');
  await expect(palette.getByRole('option').first()).toContainText('Run library');
  await page.keyboard.press('Enter');
  await expect(palette).toHaveCount(0);
  await expect(page).toHaveURL(/#\/experiments\/library$/);

  // Arrow keys move the highlight; Escape closes.
  await page.keyboard.press('Control+k');
  await search.fill('score');
  const options = palette.getByRole('option');
  await expect(options.first()).toHaveAttribute('aria-selected', 'true');
  await page.keyboard.press('ArrowDown');
  await expect(options.nth(1)).toHaveAttribute('aria-selected', 'true');
  await page.keyboard.press('Escape');
  await expect(palette).toHaveCount(0);

  // An action: the theme.
  await page.getByRole('button', {name: 'Search pages, actions and cell types'}).click();
  await search.fill('dark theme');
  await page.keyboard.press('Enter');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
});

test('the sidebar collapses to icons and remembers it; arrow keys move between pages', async ({
  page,
}) => {
  await openApp(page, '#/overview');
  const nav = page.getByRole('navigation', {name: 'Main navigation'});
  await page.getByRole('button', {name: 'Collapse the sidebar'}).click();
  await expect(page.locator('.app-shell')).toHaveAttribute('data-sidebar', 'collapsed');
  // The labels hide, the links keep their names.
  await expect(nav.getByRole('link', {name: 'Run library'})).toBeVisible();
  await page.reload();
  await expect(page.locator('.app-shell')).toHaveAttribute('data-sidebar', 'collapsed');
  await page.getByRole('button', {name: 'Expand the sidebar'}).click();
  await expect(page.locator('.app-shell')).toHaveAttribute('data-sidebar', 'expanded');

  await nav.getByRole('link', {name: 'Overview'}).focus();
  await page.keyboard.press('ArrowDown');
  await expect(nav.getByRole('link', {name: 'Workbench'})).toBeFocused();
  await page.keyboard.press('End');
  await expect(nav.getByRole('link', {name: 'Agents & MCP'})).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(/#\/extend\/agents$/);
});

test('the Agents page fits a phone, and no command runs under its copy button', async ({page}) => {
  for (const width of [390, 1440]) {
    await page.setViewportSize({width, height: 844});
    await openApp(page, '#/extend/agents');
    const command = page.getByLabel('Claude Code command', {exact: true});
    await expect(command).toBeVisible();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
      `${width} px wide`,
    ).toBeLessThanOrEqual(width);
    const text = (await command.boundingBox())!;
    const copy = (await page
      .getByRole('button', {name: 'Copy: Claude Code command'})
      .boundingBox())!;
    expect(text.x + text.width).toBeLessThanOrEqual(copy.x);
  }
});

test('on a phone the sidebar is a drawer', async ({page}) => {
  await page.setViewportSize({width: 390, height: 844});
  await openApp(page, '#/overview');
  const nav = page.getByRole('navigation', {name: 'Main navigation'});
  await expect(nav).toBeHidden();
  await page.getByRole('button', {name: 'Open navigation'}).click();
  await expect(nav).toBeVisible();
  await nav.getByRole('link', {name: 'Scorecard'}).click();
  await expect(page).toHaveURL(/#\/validate\/scorecard$/);
  await expect(nav).toBeHidden();
  await expect(page.getByRole('heading', {level: 1, name: 'Validation scorecard'})).toBeFocused();
  // Escape closes it too, and nothing scrolls sideways.
  await page.getByRole('button', {name: 'Open navigation'}).click();
  await page.keyboard.press('Escape');
  await expect(nav).toBeHidden();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test('the scorecard sets every model side by side and explains the chosen result', async ({
  page,
  request,
}) => {
  const {version, tests} = await (await request.get('/api/scorecards')).json();
  const folder = `${APP_ROOT}/runs/scorecards`;
  mkdirSync(folder, {recursive: true});
  const files = (
    [
      ['connectome-fafb783-dna02-rate-toy', 'fafb783-dna02 · rate', 320.9, 'DNa02 is read out'],
      ['connectome-fafb783-steering-rate-toy', 'fafb783-steering · rate', 23.7, null],
    ] as const
  ).map(([key, label, value, by_construction]) => {
    const [circuit, dynamics] = label.split(' · ');
    const card = {
      format: 'digitalfly-scorecard',
      key,
      version,
      created: '2026-12-29T10:00:00+00:00',
      engine: 'toy',
      seeds: [1, 2, 3],
      duration_s: 3,
      model: {neural_model: 'connectome', circuit, dynamics, readout_types: [], label},
      summary: {pass: 1, scored: 1, text: '1 pass of 1 scored'},
      tests: tests.map((t: object, i: number) => ({
        ...t,
        status: i ? 'blocked' : 'pass',
        measured: i ? null : {text: `+${value} °/s ipsilateral`, value, unit: '°/s'},
        reasons: i ? ['no such sense'] : [],
        by_construction: i ? null : by_construction,
      })),
    };
    writeFileSync(`${folder}/${key}.json`, JSON.stringify(card));
    return `${folder}/${key}.json`;
  });
  try {
    await openApp(page, '#/validate/scorecard');
    const grid = page.getByRole('grid', {name: 'Tests by model'});
    const cell = (name: string) => grid.getByRole('button', {name});
    await expect(cell('fafb783-dna02 · rate · toy body: Pass by construction, +321')).toBeVisible();
    await expect(grid.getByRole('row', {name: /not by construction/})).toContainText(
      '0 of 11 of 1',
    );
    const wired = cell('fafb783-steering · rate · toy body: Pass, +23.70');
    await wired.click();
    await expect(wired).toHaveAttribute('aria-pressed', 'true');
    const detail = page.getByRole('region', {name: 'The chosen result'});
    await expect(detail).toContainText('+23.7 °/s ipsilateral');
    await expect(detail).toContainText(tests[0].rule);
    // The arrow keys choose another cell, and the one in view is the only tab stop.
    await page.keyboard.press('ArrowDown');
    await expect(detail).toContainText('no such sense');
    await expect(detail.getByRole('heading')).toHaveText(tests[1].title);
    await page.keyboard.press('ArrowLeft');
    await expect(detail).toContainText('fafb783-dna02 · rate');
    await expect(grid.locator('button[tabindex="0"]')).toHaveCount(1);
    await page.setViewportSize({width: 390, height: 844});
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      390,
    );
  } finally {
    files.forEach((file) => rmSync(file));
  }
});
