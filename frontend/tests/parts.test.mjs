import test from 'node:test';
import assert from 'node:assert/strict';
import {
  MAX_BRAINS,
  MAX_PARTS,
  addedParts,
  parseHighlights,
  partsLine,
  readHighlight,
  removedParts,
  toggledPart,
  withHighlight,
  writeHighlight,
} from '../src/parts/highlight.ts';
import {
  amountText,
  cellSign,
  composition,
  groupLabel,
  groupRuns,
  matrixQuery,
  readView,
  setLabel,
  setNameProblem,
  setParts,
  shareText,
  spread,
  strokeFor,
  tone,
  viewParams,
} from '../src/parts/parts.ts';
import {drivenParts, fromParts, startFor} from '../src/lab/openloop.ts';

test('a stored highlight is read back only as far as it is well formed', () => {
  assert.deepEqual(parseHighlights(null), {});
  assert.deepEqual(parseHighlights('not json'), {});
  assert.deepEqual(parseHighlights('[1,2]'), {});
  const read = parseHighlights(
    JSON.stringify({
      'fafb783-dna02': ['DNa02', 'DNa02', '', 7, 'x'.repeat(121), 'LC10a'],
      '../etc': ['DNa02'],
      'Upper-Case': ['DNa02'],
      empty: [],
      'larva-winding2023': 'KC',
    }),
  );
  assert.deepEqual(read, {'fafb783-dna02': ['DNa02', 'LC10a']});
  const many = Object.fromEntries(Array.from({length: MAX_BRAINS + 5}, (_, i) => [`b${i}`, ['A']]));
  const kept = parseHighlights(JSON.stringify(many));
  assert.equal(Object.keys(kept).length, MAX_BRAINS);
  assert.ok('b44' in kept && !('b0' in kept));
  const big = parseHighlights(
    JSON.stringify({b: Array.from({length: MAX_PARTS + 9}, (_, i) => `T${i}`)}),
  );
  assert.equal(big.b.length, MAX_PARTS);
});

test('picking toggles, adds each part once and removes', () => {
  assert.deepEqual(toggledPart(['A'], 'B'), ['A', 'B']);
  assert.deepEqual(toggledPart(['A', 'B'], 'A'), ['B']);
  assert.deepEqual(addedParts(['A'], ['A', 'B', '', 'C']), ['A', 'B', 'C']);
  assert.deepEqual(removedParts(['A', 'B', 'C'], ['B', 'Z']), ['A', 'C']);
  const full = Array.from({length: MAX_PARTS}, (_, i) => `T${i}`);
  assert.equal(addedParts(full, ['more']).length, MAX_PARTS);
});

test('a brain’s highlight moves to the end, and an empty one is dropped', () => {
  const all = {a: ['1'], b: ['2']};
  assert.deepEqual(Object.keys(withHighlight(all, 'a', ['3'])), ['b', 'a']);
  assert.deepEqual(withHighlight(all, 'a', []), {b: ['2']});
  assert.deepEqual(withHighlight({}, 'c', ['x']), {c: ['x']});
});

test('the store keeps each brain apart, without storage too', () => {
  assert.deepEqual(readHighlight(null), []);
  writeHighlight('fly', ['DNa02']);
  writeHighlight('larva', ['KC']);
  assert.deepEqual(readHighlight('fly'), ['DNa02']);
  assert.deepEqual(readHighlight('larva'), ['KC']);
  writeHighlight('fly', []);
  assert.deepEqual(readHighlight('fly'), []);
  // An unchanged brain keeps the same list, so pages that show it need not redraw.
  assert.equal(readHighlight('larva'), readHighlight('larva'));
});

test('parts read as a line', () => {
  assert.equal(partsLine([]), 'nothing');
  assert.equal(partsLine(['A']), 'A');
  assert.equal(partsLine(['A', 'B']), 'A and B');
  assert.equal(partsLine(['A', 'B', 'C', 'D']), 'A, B, C and D');
  assert.equal(partsLine(['A', 'B', 'C', 'D', 'E']), 'A, B, C and 2 more');
});

test('a connection’s sign is the sign of two thirds of it, and its parts are in proportion', () => {
  assert.equal(cellSign(9, 1, 0), 'excitatory');
  assert.equal(cellSign(1, 9, 0), 'inhibitory');
  assert.equal(cellSign(0, 0, 4), 'unsigned');
  assert.equal(cellSign(5, 5, 0), 'mixed');
  assert.equal(cellSign(0, 0, 0), 'unsigned');
  assert.deepEqual(composition(6, 2, 2), {
    excitatory: 0.6,
    unsigned: 0.2,
    inhibitory: 0.2,
    dot: false,
  });
  assert.equal(composition(0, 0, 3).dot, true);
  assert.equal(composition(1, 0, 3).dot, false);
});

test('tone runs on a log scale from faint to full', () => {
  assert.equal(tone(0, 1, 100), 0);
  assert.equal(tone(100, 1, 100), 1);
  assert.ok(Math.abs(tone(1, 1, 100) - 0.14) < 1e-12);
  assert.ok(Math.abs(tone(10, 1, 100) - 0.57) < 1e-12);
  assert.equal(tone(5, 5, 5), 1);
  // Relative weights spanning many orders of magnitude stay inside the scale.
  assert.ok(tone(2e-8, 2e-8, 0.3) >= 0.14);
});

test('amounts read as whole synapses or as relative weights, never rounded to counts', () => {
  assert.equal(amountText(1234567, false), '1,234,567');
  assert.equal(amountText(12.6, false), '13');
  assert.equal(amountText(0.0596, true), '0.0596');
  assert.equal(amountText(4e-8, true), '4.00×10⁻⁸');
  assert.equal(amountText(25000, true), '2.50×10⁴');
  assert.equal(amountText(0, true), '0');
  assert.equal(amountText(NaN, true), '—');
  assert.equal(shareText(0.554), '55%');
  assert.equal(shareText(0.001), '<1%');
  assert.equal(shareText(0), '0%');
});

test('groups read in sentence case, and runs of a group are found along an axis', () => {
  assert.equal(groupLabel('central_brain_intrinsic'), 'Central brain intrinsic');
  assert.equal(groupLabel('DN-VNC'), 'DN-VNC');
  assert.equal(groupLabel('', 'group'), 'No group given');
  assert.deepEqual(groupRuns([{group: 'a'}, {group: 'a'}, {group: 'b'}, {group: 'a'}]), [
    {group: 'a', start: 0, count: 2},
    {group: 'b', start: 2, count: 1},
    {group: 'a', start: 3, count: 1},
  ]);
});

test('the close-up spreads its partners and draws lines by amount', () => {
  assert.deepEqual(spread(0, 400), []);
  assert.deepEqual(spread(1, 400), [200]);
  assert.deepEqual(spread(3, 400, 50), [50, 200, 350]);
  assert.equal(strokeFor(0, 10), 1);
  assert.equal(strokeFor(10, 10), 9);
  assert.equal(strokeFor(2.5, 10), 5);
});

test('the page’s address round-trips its view, with "*" for every group', () => {
  const view = readView(
    new URLSearchParams('circuit=larva&part=KC&level=cell_type&rows=KC|&columns=*'),
  );
  assert.deepEqual(view, {
    circuit: 'larva',
    part: 'KC',
    rows: ['KC', ''],
    columns: [],
    level: 'cell_type',
    explicit: true,
    view: 'grid',
    map: 'auto',
  });
  assert.deepEqual(viewParams(view), {
    circuit: 'larva',
    part: 'KC',
    level: 'cell_type',
    rows: 'KC|',
    columns: '*',
  });
  const bare = readView(new URLSearchParams('circuit=fly'));
  assert.equal(bare.level, 'super_class');
  assert.equal(bare.explicit, false);
  assert.deepEqual(viewParams(bare), {circuit: 'fly'});
  // Rows alone mean the cell-type level with the same groups for columns.
  const rows = readView(new URLSearchParams('rows=descending'));
  assert.equal(rows.level, 'cell_type');
  assert.deepEqual(rows.columns, ['descending']);
  const q = new URLSearchParams(matrixQuery('fly', {...rows, part: 'DNa02'}, 40));
  assert.deepEqual(q.getAll('rows'), ['descending']);
  assert.equal(q.get('focus'), 'DNa02');
  assert.equal(new URLSearchParams(matrixQuery('fly', bare, 40)).get('focus'), null);
});

const SET = {
  id: 'abcdef123456',
  name: 'Mushroom body outputs',
  parts: ['A', 'B', 'C'],
  status: {circuit_exists: true, changed: true, missing: ['B']},
};

test('a set gives experiments the parts its brain still has, and says what it lost', () => {
  assert.deepEqual(setParts(SET), {parts: ['A', 'C'], missing: ['B']});
  assert.equal(setLabel(SET), 'Mushroom body outputs · 2 parts, 1 no longer in the brain');
  assert.equal(
    setLabel({...SET, status: {circuit_exists: true, changed: false, missing: []}}),
    'Mushroom body outputs · 3 parts',
  );
});

test('set names are checked as the server checks them', () => {
  assert.equal(setNameProblem('  ', []), 'Give the set a name.');
  assert.equal(setNameProblem('a/b', []), 'A name cannot hold slashes or angle brackets.');
  assert.equal(setNameProblem('x'.repeat(61), []), 'A name is at most 60 characters.');
  assert.equal(
    setNameProblem('mushroom  BODY outputs', [SET]),
    'This brain already has a set of that name.',
  );
  assert.equal(setNameProblem('Mushroom body outputs', [SET], SET.id), null);
  assert.equal(setNameProblem('Steering', [SET]), null);
});

test('a link from the Parts page fills in the Open loop form', () => {
  const fly = startFor({name: 'fafb783-dna02'});
  assert.equal(fromParts(fly, {}), null);
  const drive = fromParts(fly, {drive: 'DNa02'});
  assert.deepEqual(drive.drive, [{cell_type: 'DNa02', side: 'both', value: 0.5}]);
  assert.deepEqual(drive.changes, []);
  assert.deepEqual(drive.measure, []);
  const silence = fromParts(fly, {silence: 'AOTU019|CB0359'});
  assert.equal(silence.drive, undefined); // the example's drive stays
  assert.deepEqual(
    silence.changes.map((c) => [c.name, c.mode]),
    [
      ['AOTU019', 'silence'],
      ['CB0359', 'silence'],
    ],
  );
  assert.deepEqual(silence.measure, ['DNa02']);
  assert.deepEqual(fromParts(fly, {measure: 'DNa02|LC10a'}).measure, ['DNa02', 'LC10a']);
});

test('a set driven in a form adds each part once, at most 32 rows', () => {
  const rows = [
    {cell_type: 'A', side: 'left', value: 0.3},
    {cell_type: '', side: 'both', value: 0.5},
  ];
  assert.deepEqual(drivenParts(rows, ['A', 'B']), [
    {cell_type: 'A', side: 'left', value: 0.3},
    {cell_type: 'B', side: 'both', value: 0.5},
  ]);
  const many = Array.from({length: 40}, (_, i) => `T${i}`);
  assert.equal(drivenParts([], many).length, 32);
});
