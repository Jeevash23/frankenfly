import {test} from 'node:test';
import assert from 'node:assert/strict';

const load = () => import('../src/edit/edit.ts');
const P = (types, side = 'both') => ({types, side});

test('operations read as sentences and travel in the address', async () => {
  const {opSentence, readOps, writeOps, touchedParts} = await load();
  const ops = [
    {op: 'cut', pre: P(['PS049']), post: P(['DNa02']), pairs: 'same-side'},
    {op: 'scale', pre: P(['A', 'B', 'C', 'D']), post: P(['DNa02']), factor: 0.5},
    {op: 'remove', parts: P(['DNp09'], 'left')},
    {op: 'sign', parts: P(['PS059']), sign: 'unknown'},
    {op: 'add', pre: {types: [], side: 'both', set: 'abc123abc123'}, post: P(['X']), amount: 5},
  ];
  assert.equal(opSentence(ops[0]), 'Cut PS049 onto DNa02 on the same side.');
  assert.equal(opSentence(ops[1]), 'Scale A, B and 2 more onto DNa02 by 0.5.');
  assert.equal(opSentence(ops[2]), 'Remove DNp09 (left).');
  assert.equal(opSentence(ops[3]), 'Set PS059 to no sign.');
  assert.equal(
    opSentence(ops[4], {abc123abc123: 'Steering inputs'}),
    'Add 5 each from Steering inputs onto X. Invented.',
  );
  assert.deepEqual(readOps(writeOps(ops)), ops);
  assert.deepEqual(readOps('not json'), []);
  assert.deepEqual(readOps('[{"op":"drop"},{"op":"remove","parts":{"types":["A"]}}]'), [
    {op: 'remove', parts: {types: ['A']}},
  ]);
  assert.deepEqual(touchedParts(ops), [
    'DNa02',
    'PS049',
    'A',
    'B',
    'C',
    'D',
    'DNp09',
    'PS059',
    'X',
  ]);
});

test('order can be changed and names are made safe', async () => {
  const {moved, slug} = await load();
  assert.deepEqual(moved([1, 2, 3], 0, 1), [2, 1, 3]);
  assert.deepEqual(moved([1, 2, 3], 0, -1), [1, 2, 3]);
  assert.equal(slug('No DNa02 inhibition!'), 'no-dna02-inhibition');
  assert.equal(slug('edit-../../etc/passwd'), 'etc-passwd');
  assert.equal(slug('  '), '');
  assert.equal(slug('x'.repeat(80)).length, 58);
});

test('each line of the close-up says what the edit did to it', async () => {
  const {lineChange, changeText, shownPartners} = await load();
  const p = (before, after, more = {}) => ({
    cell_type: 'P',
    before,
    after,
    sign_before: 1,
    sign_after: 1,
    removed: false,
    ...more,
  });
  const text = (v) => String(v);
  assert.equal(lineChange(p(731, 0)), 'cut');
  assert.equal(changeText(p(731, 0), text), '731 → 0');
  assert.equal(lineChange(p(0, 20)), 'added');
  assert.equal(changeText(p(0, 20), text), '+20');
  assert.equal(lineChange(p(684, 344)), 'scaled');
  assert.equal(lineChange(p(5, 5, {sign_after: -1})), 'resigned');
  assert.equal(lineChange(p(5, 0, {removed: true})), 'removed');
  assert.equal(lineChange(p(5, 5)), 'same');
  // A changed partner is drawn even when weaker than the ones it would push out.
  const list = [
    {...p(9, 9), cell_type: 'a'},
    {...p(8, 8), cell_type: 'b'},
    {...p(1, 0), cell_type: 'c'},
  ];
  assert.deepEqual(
    shownPartners(list, 2).map((x) => x.cell_type),
    ['a', 'c'],
  );
});

test('the comparison sets the two answers side by side and says what is missing', async () => {
  const {compareRows, differs, signedText} = await load();
  const parent = [
    {cell_type: 'A', baseline: 0.5},
    {cell_type: 'B', baseline: 0.2},
    {cell_type: 'Gone', baseline: 0.1},
  ];
  const edit = [
    {cell_type: 'A', baseline: 0.5},
    {cell_type: 'B', baseline: 0.05},
  ];
  const rows = compareRows(parent, edit, ['B', 'A', 'Gone', 'Nowhere']);
  assert.deepEqual(
    rows.map((r) => [
      r.cell_type,
      r.difference === null ? null : +r.difference.toFixed(6),
      r.missing,
    ]),
    [
      ['B', -0.15, null],
      ['A', 0, null],
      ['Gone', null, 'edit'],
    ],
  );
  assert.deepEqual(rows.map(differs), [true, false, true]);
  // Floating-point noise is no difference.
  assert.equal(
    differs({cell_type: 'n', parent: 0, edit: 6.4e-19, difference: 6.4e-19, missing: null}),
    false,
  );
  assert.equal(signedText(0.0068), '+0.0068');
  assert.equal(signedText(-0.15), '−0.1500');
  // Without a list, a part the edit removed comes first, then the largest difference.
  const sorted = compareRows(parent, edit);
  assert.deepEqual(
    sorted.map((r) => r.cell_type),
    ['Gone', 'B', 'A'],
  );
});

test('a shuffled-wiring comparison of an edited brain never calls it the measured wiring', async () => {
  const {wiringWords} = await import('../src/lab/lab.ts');
  assert.equal(wiringWords(false).the, 'the measured wiring');
  assert.equal(wiringWords(true).the, 'the edited brain');
  assert.equal(wiringWords(true).title, 'Edited brain');
  assert.doesNotMatch(JSON.stringify(wiringWords(true)), /easured/);
});
