import test from 'node:test';
import assert from 'node:assert/strict';
import {
  axisRoom,
  commandTitle,
  drawValues,
  drawnKind,
  driveProblems,
  effectOf,
  facets,
  familyName,
  familyRows,
  filterReports,
  firstBars,
  floorWords,
  isNulls,
  keptWords,
  labelParts,
  lastWords,
  noFilter,
  num,
  openLoopBars,
  openingScore,
  parseCsv,
  percent,
  relative,
  reportResult,
  scanBars,
  scoreNames,
  scoreTitle,
  signed,
  smallestP,
  stackDots,
  standing,
  stripDomain,
} from '../src/lab/lab.ts';
import {inline, parseMarkdown} from '../src/lab/markdown.ts';

test('numbers read as a person wants them, with a real minus sign', () => {
  assert.equal(num(0.17793), '0.178');
  assert.equal(num(-0.1363), '−0.136');
  assert.equal(num(0.0008023), '0.00080');
  assert.equal(num(4.7e-5), '4.7e-5');
  assert.equal(num(0), '0');
  assert.equal(num(12.345), '12.35');
  assert.equal(num(null), '—');
  assert.equal(num(Number.NaN), '—');
  assert.equal(signed(0.068), '+0.068');
  assert.equal(signed(-0.5), '−0.500');
});

test('relative change is a share of what was there, and says when there was nothing', () => {
  assert.equal(percent(relative(0.178, 0.042)), '−76%');
  assert.equal(percent(relative(0.2, 0.3)), '+50%');
  assert.equal(percent(relative(0, 0)), '0%');
  assert.equal(relative(0, 0.1), null);
  assert.equal(percent(null), 'from zero');
  assert.equal(percent(0.001), '+<1%');
});

const report = (id, source, command, circuit) => ({
  id,
  source,
  command,
  circuit,
  created: '2026-12-15T12:00:00+00:00',
  bytes: 10,
  files: ['json'],
});

test('reports filter by who made them, the command and the brain, with counts for each', () => {
  const items = [
    report('a', 'app', 'open-loop', 'fafb783-dna02'),
    report('b', 'agent', 'nulls', 'larva-winding2023'),
    report('c', 'agent', 'open-loop', 'larva-winding2023'),
    report('d', 'command line', 'bias', null),
  ];
  assert.deepEqual(
    filterReports(items, {...noFilter, source: 'agent'}).map((r) => r.id),
    ['b', 'c'],
  );
  assert.deepEqual(
    filterReports(items, {...noFilter, command: 'open-loop', circuit: 'larva-winding2023'}).map(
      (r) => r.id,
    ),
    ['c'],
  );
  // The search looks in the result, the title, the brain and the file name, for every word.
  const said = [
    {...items[0], result: 'Silencing KC lowered MBON-e1 by 100%.'},
    {...items[1], id: 'app:steer-triple'},
  ];
  const found = (text) => filterReports(said, {...noFilter, text}).map((r) => r.id);
  assert.deepEqual(found('kc  silencing'), [said[0].id]);
  assert.deepEqual(found('kc nothing'), []);
  assert.deepEqual(found('TRIPLE'), ['app:steer-triple']);
  assert.equal(found(' ').length, 2);
  const f = facets(items);
  assert.deepEqual(
    f.sources.map((s) => [s.value, s.count]),
    [
      ['app', 1],
      ['agent', 2],
      ['command line', 1],
    ],
  );
  assert.deepEqual(f.commands[0], {value: 'open-loop', count: 2});
  assert.deepEqual(
    f.circuits.map((c) => c.value),
    ['larva-winding2023', 'fafb783-dna02'],
  );
  assert.equal(commandTitle('open-loop-scan'), 'Open-loop scan');
  assert.equal(commandTitle('nulls'), 'Shuffled wiring');
  assert.equal(commandTitle('my-thing'), 'My thing');
  assert.equal(commandTitle(null), 'Report');
  assert.equal(drawnKind('nulls'), 'nulls');
  assert.equal(drawnKind('fit'), 'fit');
  assert.equal(drawnKind('bias'), null);
});

test('a finished job names its report; its log gives the last line that says something', () => {
  assert.deepEqual(reportResult({report: 'app:x', complete: true}), {
    report: 'app:x',
    complete: true,
  });
  assert.equal(reportResult(null), null);
  assert.equal(reportResult({ok: true}), null);
  assert.equal(lastWords(['Scoring 3 of 9', '', '  ']), 'Scoring 3 of 9');
  assert.equal(lastWords([]), '');
});

test('labels split into their kind and the words after it', () => {
  assert.deepEqual(labelParts('data-derived (FlyWire v783)'), {
    tag: 'data-derived',
    rest: 'FlyWire v783',
  });
  assert.deepEqual(labelParts('assumed: the source gives no signs'), {
    tag: 'assumed',
    rest: 'the source gives no signs',
  });
  assert.deepEqual(labelParts('engineered'), {tag: 'engineered', rest: ''});
  assert.deepEqual(labelParts('describes this simulation'), {
    tag: null,
    rest: 'describes this simulation',
  });
});

const row = (cell_type, baseline, manipulated, flags = {}) => ({
  cell_type,
  neurons: 2,
  left: 1,
  right: 1,
  baseline,
  manipulated,
  change: manipulated - baseline,
  change_left: null,
  change_right: null,
  driven: false,
  manipulated_type: false,
  ...flags,
});

test('the open-loop drawing marks the largest change of a type that was neither driven nor changed', () => {
  const rows = [
    row('AOTU025', 0.8, 0, {manipulated_type: true}),
    row('LC10a', 0.5, 0.9, {driven: true}),
    row('DNa02', 0.178, 0.042),
    row('AOTU019', 0.307, 0.289),
  ];
  const {scale, marked, bars} = openLoopBars(rows);
  assert.equal(scale, 0.9);
  assert.equal(marked, 'DNa02');
  assert.equal(bars[0].with, 0);
  assert.ok(Math.abs(bars[2].without - 0.178 / 0.9) < 1e-12);
  // A short drawing keeps the marked row.
  const names = (list) => list.map((b) => b.cell_type);
  assert.deepEqual(names(firstBars(bars, marked, 2)), ['AOTU025', 'DNa02']);
  assert.deepEqual(names(firstBars(bars, marked, 3)), ['AOTU025', 'LC10a', 'DNa02']);
  assert.deepEqual(names(firstBars(bars, null, 1)), ['AOTU025']);
  // Nothing changed: nothing is marked.
  assert.equal(openLoopBars([row('A', 0.1, 0.1)]).marked, null);
});

test('a scan ranks the largest changes and leaves failed rows out', () => {
  const rows = [
    {cell_type: 'A', change: -0.1, target_activity: 0.08, error: null},
    {cell_type: 'B', change: 0.2, target_activity: 0.38, error: null},
    {cell_type: 'C', change: Number.NaN, target_activity: 0, error: 'boom'},
    {cell_type: 'D', change: 0.01, target_activity: 0.19, error: null},
  ];
  const {bars, failed, largest} = scanBars(rows, 0.18, 2);
  assert.deepEqual(
    bars.map((b) => b.cell_type),
    ['B', 'A'],
  );
  assert.equal(failed, 1);
  assert.equal(largest, 0.2);
  assert.equal(bars[1].extent, -0.5);
});

test('a scan keeps the driven types out of its ranking, so the first is a finding', () => {
  const rows = [
    {cell_type: 'olfactory', change: -0.4, error: null, driven: true},
    {cell_type: 'KC', change: -0.3, error: null, driven: false},
    {cell_type: 'LN', change: 0.1, error: null, driven: false},
  ];
  const {bars, driven} = scanBars(rows, 0.4, 1);
  assert.deepEqual(
    bars.map((b) => b.cell_type),
    ['KC'],
  );
  assert.deepEqual(
    driven.map((b) => [b.cell_type, b.extent]),
    [['olfactory', -1]],
  );
  // Both lists share one scale.
  assert.ok(Math.abs(bars[0].extent + 0.75) < 1e-12);
});

test('drive rows are checked as the server will: a type, a value from 0 to 1, each side once', () => {
  assert.equal(driveProblems([{cell_type: 'LC10a', value: 0.5}]), null);
  assert.equal(
    driveProblems([
      {cell_type: 'LC10a', side: 'left', value: 0.5},
      {cell_type: 'LC10a', side: 'right', value: 0.2},
    ]),
    null,
  );
  assert.match(driveProblems([{cell_type: ' ', value: 0.5}]), /Choose a cell type/);
  assert.match(driveProblems([{cell_type: 'A', value: 2}]), /from 0 to 1/);
  assert.match(
    driveProblems([
      {cell_type: 'A', side: 'both', value: 0.5},
      {cell_type: 'A', side: 'left', value: 0.5},
    ]),
    /driven twice/,
  );
});

const stats = (real, percentile) => ({
  real,
  n: 20,
  mean: 0,
  sd: 1,
  quantiles: {0.025: -1, 0.25: -0.5, 0.5: 0, 0.75: 0.5, 0.975: 1},
  percentile,
  effect_size: real,
  p_two_sided: 0.5,
  min: -1.2,
  max: 1.3,
});
const family = (name, mode, score) => ({
  family: name,
  mode,
  description: '',
  draws: 20,
  errors: 0,
  draws_with_violations: 0,
  violated: {},
  claims: ['connections', 'out_degree', 'in_degree', 'weights'],
  scores: score,
});

test('shuffled wiring keeps the wiring and the weight-placement effects apart', () => {
  assert.equal(effectOf('weights'), 'placement');
  assert.equal(effectOf('weights-sign'), 'placement');
  assert.equal(effectOf('degree'), 'wiring');
  assert.equal(effectOf('strength-sign'), 'wiring');
  assert.equal(effectOf('erdos-renyi'), 'other');
  const result = {
    command: 'nulls',
    families: ['weights', 'degree', 'side'],
    draws: 20,
    modes: ['fixed', 'retuned'],
    errors: 0,
    comparison: {
      real: {scores: {turn_target_right: 0.3, 'open_loop.activity.MBON': 0.002}},
      families: [
        family('weights', 'fixed', {turn_target_right: stats(0.3, 90)}),
        family('degree', 'fixed', {turn_target_right: stats(0.3, 99)}),
        family('side', 'fixed', {turn_target_right: stats(0.3, 50)}),
        family('degree', 'retuned', {turn_target_right: stats(0.3, 40)}),
      ],
    },
  };
  assert.ok(isNulls(result));
  assert.deepEqual(scoreNames(result), ['open_loop.activity.MBON', 'turn_target_right']);
  assert.equal(openingScore(scoreNames(result)), 'open_loop.activity.MBON');
  assert.equal(openingScore(['open_loop.activity.A', 'open_loop.change.A']), 'open_loop.change.A');
  const groups = familyRows(result, 'turn_target_right', 'fixed');
  assert.deepEqual(
    groups.map((g) => [g.effect, g.rows.map((r) => r.family)]),
    [
      ['wiring', ['degree']],
      ['placement', ['weights']],
      ['other', ['side']],
    ],
  );
  assert.equal(familyRows(result, 'turn_target_right', 'retuned').length, 1);
  assert.equal(groups[0].rows[0].stats.percentile, 99);
  assert.equal(familyName('cell-type-sign'), 'Cell type, by sign');
  assert.equal(familyName('strength-sa'), 'Strength, annealed');
  assert.equal(familyName('geometry'), 'Geometry');
  assert.equal(scoreTitle('open_loop.change.MBON / MBON-e1'), 'Change in MBON / MBON-e1');
  assert.equal(scoreTitle('turn_target_left'), 'Turn toward a target on the left');
  assert.deepEqual(keptWords(['connections', 'out_degree', 'in_degree', 'weights']), [
    'degrees',
    'synapse counts',
  ]);
  assert.equal(standing(stats(1, 100)), 'Above every or nearly every draw.');
  for (const p of [5, 20, 50, 80, 95])
    assert.equal(standing(stats(0, p)), 'Among the draws.', `percentile ${p}`);
  assert.equal(standing(stats(1, 96)), 'Near the upper edge of the draws.');
  assert.equal(standing(stats(1, 4)), 'Near the lower edge of the draws.');
  assert.equal(standing(null), 'No score.');
});

test('an axis leaves room for its longest number', () => {
  // The human cortex: "0.00054" is seven characters of 7.2 px, and was cut to ".00054".
  assert.ok(axisRoom(['0', '0.00054']) >= 7 * 7.2 + 8);
  assert.ok(axisRoom(['+0.0001', '−0.00015']) >= 8 * 7.2 + 8);
  assert.equal(axisRoom(['0', '0.52']), 44);
  assert.equal(axisRoom([]), 44);
});

test('a value beyond every draw says that its p is the lowest so many draws can give', () => {
  assert.equal(smallestP(20).toFixed(3), '0.095');
  const at = (n, p) => floorWords({n, p_two_sided: p});
  assert.equal(at(20, 2 / 21), 'With 20 draws p can go no lower.');
  assert.equal(at(1, 1), 'With 1 draw p can go no lower.');
  assert.equal(at(20, 4 / 21), null);
  assert.equal(at(0, null), null);
  assert.equal(floorWords(null), null);
});

test('per-draw scores come from the CSV, quoted fields and all', () => {
  const csv =
    'family,mode,draw,error,"score.open_loop.activity.MBON / MBON-e1",draw_name\r\n' +
    'real,,,,0.0028,\r\n' +
    'weights,fixed,0,,0.0004,"null, a"\r\n' +
    'weights,fixed,1,,0.0005,b\n' +
    'weights,fixed,2,boom,,c\n' +
    'degree,fixed,0,,0.0006,"say ""hi"""\n';
  const rows = parseCsv(csv);
  assert.equal(rows.length, 5);
  assert.equal(rows[1].draw_name, 'null, a');
  assert.equal(rows[4].draw_name, 'say "hi"');
  const values = drawValues(rows, 'open_loop.activity.MBON / MBON-e1');
  assert.deepEqual(values.get('weights fixed'), [0.0004, 0.0005]);
  assert.deepEqual(values.get('degree fixed'), [0.0006]);
  assert.equal(values.has('real '), false);
  assert.deepEqual(parseCsv(''), []);
});

test('a strip has a padded, never empty, axis, and equal values stack instead of hiding', () => {
  const [lo, hi] = stripDomain([-1, 1]);
  assert.ok(lo < -1 && hi > 1);
  // An activity is never below zero, so its axis is not either.
  assert.deepEqual(stripDomain([0, 1])[0], 0);
  assert.equal(stripDomain([0.001, 0.1])[0], 0);
  assert.ok(stripDomain([5, 6])[0] > 4);
  const [a, b] = stripDomain([2, 2]);
  assert.ok(a < 2 && b > 2);
  assert.deepEqual(stripDomain([]), [0, 1]);
  assert.deepEqual(stackDots([10, 10, 10, 50], 5), [0, 1, -1, 0]);
});

test('Markdown reads as blocks of text, never HTML', () => {
  const blocks = parseMarkdown(
    [
      '# Open loop',
      '',
      'Circuit `x`, **rate** dynamics.',
      'Second line.',
      '',
      '| Cell type | Change |',
      '| --- | --- |',
      '| DNa02 | -0.136 |',
      '| <b>A</b> | +0.003 |',
      '',
      '- one',
      '- two',
      '',
      '```',
      'code here',
      '```',
    ].join('\n'),
  );
  assert.deepEqual(
    blocks.map((b) => b.kind),
    ['heading', 'paragraph', 'table', 'list', 'code'],
  );
  assert.equal(
    blocks[1].text.map((p) => p.text).join(''),
    'Circuit x, rate dynamics. Second line.',
  );
  assert.equal(blocks[2].rows[1][0][0].text, '<b>A</b>');
  assert.deepEqual(blocks[2].align, ['left', 'right']);
  assert.deepEqual(blocks[3].items.length, 2);
  assert.deepEqual(inline('a *b* c'), [{text: 'a '}, {text: 'b', em: true}, {text: ' c'}]);
});

test('a label keeps the brackets inside its words', () => {
  assert.deepEqual(
    labelParts(
      'engineered: silence, scale or activate (an uncalibrated stand-in for optogenetics)',
    ),
    {
      tag: 'engineered',
      rest: 'silence, scale or activate (an uncalibrated stand-in for optogenetics)',
    },
  );
  assert.deepEqual(labelParts('data-derived (Larval connectome (Winding et al. 2023), S1)'), {
    tag: 'data-derived',
    rest: 'Larval connectome (Winding et al. 2023), S1',
  });
});

test('a recipe is imported, ready, missing, blocked or broken, in that order of precedence', async () => {
  const {recipeState} = await import('../src/lab/animals.ts');
  assert.equal(recipeState({error: 'bad', imported: true}), 'broken');
  assert.equal(
    recipeState({imported: true, import_blocked: 'x', sources_ready: false}),
    'imported',
  );
  assert.equal(
    recipeState({import_blocked: 'another tool wrote it', sources_ready: true}),
    'blocked',
  );
  assert.equal(recipeState({sources_ready: true}), 'ready');
  assert.equal(recipeState({sources_ready: false}), 'missing');
});
