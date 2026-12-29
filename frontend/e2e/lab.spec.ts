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
  // Its row says what it found in a sentence, and so does the report. The search looks in it.
  const line = /^Silencing AOTU025 lowered DNa02 .*, from 0\.\d+ to 0\.\d+, with LC10a/;
  await expect(page.locator('.report-view .report-result')).toHaveText(line);
  await page.getByRole('searchbox', {name: 'Search the reports'}).fill('silencing aotu025');
  await expect(list.locator('.report-row-result').first()).toHaveText(line);
  await page.getByRole('searchbox', {name: 'Search the reports'}).fill('no such words');
  await expect(list.getByText('Nothing matches these filters.')).toBeVisible();
  await page.getByRole('searchbox', {name: 'Search the reports'}).fill('');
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

  // Every plate starts at the same place, with what to do above its facts and one reference shown.
  const plates = page.locator('.recipe-plate');
  const starts = await plates.evaluateAll((all) =>
    all.map((p) => p.querySelector('.plate-text')!.getBoundingClientRect().left),
  );
  expect(new Set(starts).size).toBe(1);
  const first = plates.first();
  const actions = (await first.locator('.recipe-actions').boundingBox())!;
  const facts = (await first.locator('.recipe-facts').boundingBox())!;
  expect(actions.y).toBeLessThan(facts.y);
  await expect(first.locator('.citation').nth(1)).toBeHidden();
  await first.getByText(/more references?$/).click();
  await expect(first.locator('.citation').nth(1)).toBeVisible();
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

test('an open-loop result leads to the shuffled-wiring test of the same experiment', async ({
  page,
  request,
}) => {
  test.setTimeout(150_000);
  const job = await request.post('/api/experiments/open-loop', {
    data: {
      circuit: 'fafb783-dna02',
      parameters: {global_gain: 0.0012},
      drive: [{cell_type: 'LC10a', side: 'left', value: 0.4}],
      manipulations: [
        {name: 'AOTU025', mode: 'silence'},
        {name: 'AOTU019', side: 'right', mode: 'scale', value: 0.5},
      ],
      measure: ['DNa02'],
      ms: 60,
      average_ms: 20,
    },
  });
  expect(job.ok(), await job.text()).toBe(true);
  const {report} = await job.json();
  const read = async (id: string) =>
    (await request.get(`/api/reports/${encodeURIComponent(id)}`)).json();
  await expect.poll(async () => (await read(report)).id, {timeout: 45_000}).toBe(report);
  const change = (await read(report)).summary.rows[0].change;

  await openApp(page, `#/experiments/reports?id=${encodeURIComponent(report)}`);
  await page.getByRole('link', {name: 'Test it against shuffled wiring'}).click();
  const form = page.getByRole('form', {name: 'Shuffled-wiring comparison'});
  await expect(form.getByText(/^Filled in from an open-loop result/)).toBeVisible();
  await expect(form.getByLabel('Score drive 1', {exact: true})).toHaveValue('LC10a');
  await expect(form.getByText('AOTU019 scaled ×0.5 (right)')).toBeVisible();
  await form.getByRole('checkbox', {name: /^Strength/}).uncheck();
  await form.getByLabel('Draws of each').fill('2');
  await form.getByRole('button', {name: 'Run the comparison'}).click();
  const answer = page.getByRole('region', {name: 'The answer'});
  // It opens on the change the experiment made, and says where that sits.
  await expect(answer.locator('.report-result')).toHaveText(
    /^The change in DNa02 with AOTU025 and AOTU019 \(right\) changed, −0\.\d+, is /,
    {timeout: 120_000},
  );
  await expect(answer.getByLabel('Score')).toHaveValue('open_loop.change.DNa02');
  // The measured wiring scores the very change the result reported.
  const {id} = (await (await request.get('/api/reports?command=nulls&limit=1')).json()).reports[0];
  const {real} = (await read(id)).summary.comparison;
  expect(real.scores['open_loop.change.DNa02']).toBeCloseTo(change, 12);
});

test('a scan is set against the wiring, and one of its dots runs as an experiment', async ({
  page,
  request,
}) => {
  test.setTimeout(120_000);
  page.setDefaultTimeout(20_000);
  const job = await request.post('/api/experiments/open-loop-scan', {
    data: {
      circuit: 'fafb783-dna02',
      drive: [{cell_type: 'LC10a', side: 'left', value: 0.4}],
      target: ['DNa02'],
      types: ['AOTU025', 'AOTU019', 'PFL3', 'LC10a'],
      parameters: {global_gain: 0.0012, input_gain: 1.5},
      ms: 100,
      average_ms: 20,
    },
  });
  expect(job.ok(), await job.text()).toBe(true);
  const {report} = await job.json();
  const address = `/api/reports/${encodeURIComponent(report)}`;
  await expect.poll(async () => (await request.get(address)).status(), {timeout: 60_000}).toBe(200);
  const rows = (await (await request.get(address)).json()).summary.rows;
  const wiring = await (await request.get(`${address}/influence`)).json();
  expect(wiring.points).toHaveLength(4);
  await openApp(page, `#/experiments/reports?id=${encodeURIComponent(report)}`);
  const figure = page.getByRole('region', {name: 'Does the wiring alone predict it?'});
  const read = figure.locator('.influence-read');
  // The largest effect that was not driven is read first. The arrow keys walk the rest in order.
  const largest = rows.find((r: {driven: boolean}) => !r.driven);
  await expect(read).toContainText(largest.cell_type);
  await expect(figure.getByText(/^One dot for each of 4 cell types/)).toBeVisible();
  const plot = figure.getByRole('group');
  await plot.focus();
  for (let i = 0; i < 4; i++) await page.keyboard.press('ArrowRight');
  await expect(read).toContainText('PFL3');
  await page.keyboard.press('Home');
  await expect(read).toContainText(rows[0].cell_type);
  await figure.getByLabel('Log scale on both sides of zero').check();
  await expect(read).toContainText(rows[0].cell_type);

  // It opens with the settings of the scan, those the form has no field for among them.
  while (!(await read.textContent())!.includes(largest.cell_type)) {
    await plot.focus();
    await page.keyboard.press('ArrowRight');
  }
  await read.getByRole('link', {name: 'Open this experiment'}).click();
  const form = page.getByRole('form', {name: 'Open-loop experiment'});
  await expect(form.getByText(/^Filled in from a scan/)).toBeVisible();
  await expect(page).toHaveURL(/#\/experiments\/open-loop$/);
  const sent = page.waitForRequest((r) => r.method() === 'POST' && /open-loop$/.test(r.url()));
  await form.getByRole('button', {name: 'Run the experiment'}).click();
  expect((await sent).postDataJSON().parameters).toMatchObject({
    global_gain: 0.0012,
    input_gain: 1.5,
  });
  const answer = page.getByRole('region', {name: 'The answer'});
  await expect(answer.locator('.open-rows li')).toHaveCount(1, {timeout: 60_000});
  const list = await (await request.get('/api/reports?command=open-loop&limit=1')).json();
  const again = await (
    await request.get(`/api/reports/${encodeURIComponent(list.reports[0].id)}`)
  ).json();
  expect(again.summary.rows[0].change).toBe(largest.change);
});

test('an open-loop result runs again at other gains, with its own gain among them', async ({
  page,
  request,
}) => {
  test.setTimeout(120_000);
  await openApp(page, '#/experiments/open-loop?circuit=fafb783-dna02');
  const form = page.getByRole('form', {name: 'Open-loop experiment'});
  await form.getByText('Timing and model').click();
  await form.getByLabel('Run, ms').fill('120');
  await form.getByLabel('Average last, ms').fill('20');
  await form.getByLabel('Global gain').fill('0.0012');
  await form.getByRole('button', {name: 'Run the experiment'}).click();
  const section = page.getByRole('region', {name: 'Does it hold at other gains?'});
  await section.getByRole('button', {name: 'Try other gains'}).click({timeout: 60_000});
  await expect(section.locator('.gains-panel')).toHaveCount(3, {timeout: 60_000});
  await expect(section.locator('.gains-result')).toHaveText(
    /^Silencing AOTU025 lowered DNa02 at (all 9|\d of 9) gains from 0\.00030 to 0\.0048/,
  );
  const read = async (command: string) => {
    const list = await (await request.get(`/api/reports?command=${command}&limit=1`)).json();
    const id = encodeURIComponent(list.reports[0].id);
    return (await (await request.get(`/api/reports/${id}`)).json()).summary;
  };
  const [one, many] = [await read('open-loop'), await read('open-loop-gains')];
  // At the gain of the result the numbers are the result's own, to the last digit.
  const own = many.gains.indexOf(0.0012);
  expect(own).toBe(4);
  for (const row of one.rows) {
    const same = many.rows.find((r: {cell_type: string}) => r.cell_type === row.cell_type);
    expect([same.baseline[own], same.manipulated[own]]).toEqual([row.baseline, row.manipulated]);
  }
  // A reload keeps the answer, and Reports draws the same report.
  await page.reload();
  await expect(section.locator('.gains-panel')).toHaveCount(3, {timeout: 20_000});
  await section.getByRole('link', {name: 'Open it in Reports'}).click();
  await expect(page.locator('.report-view h3')).toContainText('Open loop at other gains');
  await expect(page.locator('.report-view .gains-panel')).toHaveCount(3);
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

test('a steering report shows both errors and a choice of matched controls', async ({page}) => {
  const item = {
    id: 'wiring-test',
    source: 'command line',
    command: 'motor-study',
    created: '2026-12-21T00:00:00Z',
    circuit: null,
    bytes: 1024,
    files: ['json', 'md'],
  };
  const stat = {n: 98, mean: 12, p_lower: 0.13, quantiles: {'0.025': 9, '0.975': 14}};
  const families = Object.fromEntries(
    ['weights', 'degree', 'target', 'sign'].map((k) => [k, {rmse: stat, mae: stat}]),
  );
  const first = {
    units: 10,
    windows: 12000,
    measured: {rmse: 10, mae: 8},
    own: {rmse: 9, mae: 7},
    zero: {rmse: 13, mae: 11},
    p_joint: 0.13,
    p_worst: 0.14,
    beats_own: false,
    families,
  };
  const groups = {first, second: {...first, measured: {rmse: 9, mae: 6}}};
  const wiring = {
    version: 1,
    exploratory: true,
    own: 'same leg',
    seed: 10,
    draws_per_family: 99,
    groups,
  };
  await page.route('**/api/reports?*', (route) =>
    route.fulfill({json: {reports: [item], total: 1, unreadable: 0}}),
  );
  await page.route('**/api/reports/wiring-test', (route) =>
    route.fulfill({
      json: {
        ...item,
        summary: {wiring},
        markdown: '# Historical report',
        truncated: {},
        downloads: {},
        error: null,
      },
    }),
  );
  await openApp(page, '#/experiments/reports?id=wiring-test');
  const figure = page.getByRole('figure', {name: 'Forecast wiring controls'});
  await expect(figure.getByText('10.0000°/s')).toBeVisible();
  await expect(figure.getByText(/4 unsupported draws/)).toBeVisible();
  await figure.getByRole('button', {name: 'MAE'}).click();
  await expect(figure.getByText('8.0000°/s')).toBeVisible();
  await figure.getByRole('combobox').selectOption('second');
  await expect(figure.getByText('6.0000°/s')).toBeVisible();
  await page.setViewportSize({width: 390, height: 850});
  await expect(figure.getByText('Shuffled targets')).toBeVisible();
  expect(await figure.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBeTruthy();
  await page.getByText('The full report', {exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Historical report'})).toBeVisible();
});

test('maze report switches score direction and keeps the full text', async ({page}) => {
  const item = {
    id: 'maze-figure-test',
    source: 'command line',
    command: 'maze-study',
    created: '2026-12-21T00:00:00Z',
    circuit: null,
    bytes: 1024,
    files: ['json', 'md'],
  };
  const summary = {
    command: item.command,
    phase: 'confirmation',
    status: 'inconclusive',
    failure: {type: 'ValueError'},
    completed: ['ShortMazeFixture'],
    required: ['ShortMazeFixture', 'Next', 'Last'],
    rows: [
      {
        cohort: 'ShortMazeFixture',
        records: 82,
        choices: 20100,
        reference_loss: 0.625,
        updated_loss: 0.5,
        reference_brier: 0.1875,
        updated_brier: 0.25,
        reference_accuracy: 0.625,
        updated_accuracy: 0.5,
      },
    ],
  };
  await page.route('**/api/reports?*', (route) =>
    route.fulfill({json: {reports: [item], total: 1, unreadable: 0}}),
  );
  await page.route('**/api/reports/maze-figure-test', (route) =>
    route.fulfill({
      json: {
        ...item,
        summary,
        markdown: '# Frozen comparison',
        truncated: {},
        downloads: {},
        error: null,
      },
    }),
  );
  await openApp(page, '#/experiments/reports?id=maze-figure-test');
  const figure = page.getByRole('figure', {name: 'Y-maze exit forecasts'});
  await expect(figure.getByText('Inconclusive')).toBeVisible();
  await expect(figure.getByText(/Stopped after 1 of 3 files/)).toBeVisible();
  await expect(figure.getByText(/\+0\.125000/)).toBeVisible();
  await figure.getByRole('button', {name: 'Brier score'}).click();
  await expect(figure.getByText(/−0\.062500/)).toBeVisible();
  await figure.getByRole('button', {name: 'Accuracy'}).click();
  await expect(figure.getByText(/−12\.500 pp/)).toBeVisible();
  await expect(page.getByText('Frozen comparison')).toBeVisible();
  expect(await figure.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
});

test('right-leg report separates predicted shares from recorded movement', async ({page}) => {
  const item = {
    id: 'leg-figure-test',
    source: 'command line',
    command: 'leg-response',
    created: '2026-12-21T00:00:00Z',
    circuit: null,
    bytes: 1024,
    files: ['json', 'md'],
  };
  const summary = {
    command: item.command,
    phase: 'development',
    status: 'exploratory',
    rows: [
      {
        line: 'DNa01',
        flies: 3,
        pulses: 30,
        change_front_leg: -0.03,
        change_middle_leg: 0.15,
        change_hind_leg: 0.02,
        signed_front_leg: 0.5,
        signed_middle_leg: 0.22,
        signed_hind_leg: 0.28,
        unsigned_front_leg: 0.4,
        unsigned_middle_leg: 0.25,
        unsigned_hind_leg: 0.35,
        direct_front_leg: 0.9,
        direct_middle_leg: 0.03,
        direct_hind_leg: 0.07,
      },
    ],
  };
  await page.route('**/api/reports?*', (route) =>
    route.fulfill({json: {reports: [item], total: 1, unreadable: 0}}),
  );
  await page.route('**/api/reports/leg-figure-test', (route) =>
    route.fulfill({
      json: {
        ...item,
        summary,
        markdown: '# Sustained movement',
        truncated: {},
        downloads: {},
        error: null,
      },
    }),
  );
  await openApp(page, '#/experiments/reports?id=leg-figure-test');
  const figure = page.getByRole('figure', {name: 'Right-leg response profiles'});
  await expect(figure.getByText('Development only')).toBeVisible();
  await expect(figure.getByText(/−3\.0%/)).toBeVisible();
  const select = figure.getByRole('combobox', {name: 'Right leg measure'});
  for (const [key, percent] of [
    ['signed', '50.0%'],
    ['unsigned', '40.0%'],
    ['direct', '90.0%'],
  ]) {
    await select.selectOption(key);
    await expect(figure.getByText(percent)).toBeVisible();
    await expect(figure.getByText(/Share of the predicted/)).toBeVisible();
  }
  expect(await figure.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
});

test('changing an odor reference preserves the original threshold and outcome', async ({page}) => {
  const summary = {
    command: 'odor-rank',
    phase: 'confirmation',
    status: 'fail',
    flies: 9,
    dates: 7,
    channels: {cell: {gain: 0.0009, interval: [-0.0001, 0.002]}},
    rules: {
      'gain_at_least_0.001': false,
      positive_interval: false,
      two_thirds_of_flies: true,
      lower_absolute_error: true,
      beats_baselines: true,
      matched_controls: true,
      survives_background_subtraction: true,
    },
    rows: Array.from({length: 9}, (_, i) => ({
      fly: 'g' + i,
      date: '2025-01-0' + ((i % 7) + 1),
      odors: 12,
      combined: 0.26,
      specific: i < 6 ? 0.262 : 0.2587,
      general: 0.27,
      optical: 0.28,
      two_ranks: 0.262,
    })),
  };
  const item = {
    id: 'odor-figure-test',
    source: 'command line',
    command: summary.command,
    created: '2026-12-21T00:00:00Z',
    circuit: null,
    bytes: 1024,
    files: ['json', 'md'],
  };
  await page.route('**/api/reports?*', (route) =>
    route.fulfill({json: {reports: [item], total: 1, unreadable: 0}}),
  );
  await page.route('**/api/reports/odor-figure-test', (route) =>
    route.fulfill({
      json: {
        ...item,
        summary,
        markdown: '# Held-out dates',
        truncated: {},
        downloads: {},
        error: null,
      },
    }),
  );
  await openApp(page, '#/experiments/reports?id=odor-figure-test');
  const figure = page.getByRole('figure', {name: 'Repeat odor responses'});
  await expect(figure.getByText(/lowered error in 6 of 9/)).toBeVisible();
  const select = figure.getByRole('combobox', {name: 'Compare both histories with'});
  for (const reference of ['general', 'optical', 'two_ranks', 'specific']) {
    await select.selectOption(reference);
    await expect(
      figure.getByText(reference === 'specific' ? /6 of 9 flies/ : /9 of 9 flies/),
    ).toBeVisible();
    await expect(figure.getByText('Did not pass')).toBeVisible();
    await expect(figure.getByText('+0.090', {exact: true})).toBeVisible();
    await expect(figure.getByText('5 of 7')).toBeVisible();
    expect(await figure.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  }
});
