import test from 'node:test';
import assert from 'node:assert/strict';
import {
  anatomy,
  between,
  describeNode,
  fitScale,
  drawnHeight,
  drawnLayout,
  hull,
  leftOutText,
  levelNoun,
  liveMapValues,
  mapEdges,
  mapSummary,
  mapValues,
  nodeAt,
  nodeEdges,
  nodesOfPart,
  nodeToward,
  nodeValue,
  offeredLevels,
  project,
  quietLine,
  radii,
  rowName,
  rowsHeading,
  scaleBar,
  shortLabels,
  sizeBy,
  toneColor,
  unitWords,
  valueTone,
  views,
} from '../src/parts/brainmap.ts';
import {readView, viewParams} from '../src/parts/parts.ts';

const node = (over = {}) => ({
  key: 'left:A',
  name: 'A, left',
  part: 'A',
  group: 's',
  cell_class: '',
  side: 'left',
  id: null,
  neurons: 1,
  parts: null,
  transmitter: 'acetylcholine',
  sign: 'excitatory',
  amount_in: 0,
  amount_out: 0,
  self_amount: 0,
  unreached: 0,
  rank: 0,
  row: 0,
  x: 0,
  y: 0,
  z: null,
  ...over,
});

const map = (over = {}) => ({
  circuit: 'toy',
  title: 'Toy',
  species: 'Synthetic animal',
  sha256: 'x',
  relative: false,
  words: {group: 'super class', part: 'cell type', member: 'neuron', amount: 'synapses'},
  level: 'cell_type',
  level_text: '',
  levels: [],
  layout: 'a drawing of the wiring, not anatomy',
  layout_text: '',
  positions: null,
  drawing: {
    rank: 'hops',
    text: '',
    input: 'LCa',
    unreached: 0,
    mirrored: true,
    rows: [{label: 'the input', rank: 0, y0: 0, y1: 0.5}],
    stripes: [],
    centre: null,
    columns: 4,
    lines: 2,
  },
  groups: ['s'],
  signed: true,
  nodes: [node(), node({key: 'right:A', name: 'A, right', side: 'right', x: 0.5})],
  edges: [[0, 1, 10, 10, 0, 0]],
  direction: 'directed',
  edge_cap: 1500,
  per_node: 2,
  per_node_kept: 2,
  asked_level: 'auto',
  fell_back: false,
  edges_total: 1,
  edges_shown: 1,
  amount_total: 10,
  amount_shown: 10,
  self_amount: 0,
  left_out: {edges: 0, amount: 0},
  largest: 10,
  smallest: 10,
  weights: 'data-derived synapse counts',
  labels: {},
  ...over,
});

const HUMAN_AXES = {x: 'front to back', y: 'right to left', z: 'bottom to top'};

test('the file’s axis words give each anatomical direction', () => {
  const d = anatomy(HUMAN_AXES);
  assert.deepEqual(d.front, [-1, 0, 0]);
  assert.deepEqual(d.back, [1, 0, 0]);
  assert.deepEqual(d.left, [0, 1, 0]);
  assert.deepEqual(d.right, [0, -1, 0]);
  assert.deepEqual(d.top, [0, 0, 1]);
  assert.equal(anatomy(null), null);
  assert.equal(anatomy({x: 'front to back', y: 'right to left'}), null);
});

test('with named axes the views are from above, the left and the front, with the right words at the edges', () => {
  const [above, side, front] = views({positions: {axes: HUMAN_AXES}});
  assert.deepEqual([above.key, side.key, front.key], ['above', 'side', 'front']);
  assert.deepEqual(above.edges, {top: 'Front', bottom: 'Back', left: 'Left', right: 'Right'});
  assert.deepEqual(side.edges, {left: 'Front', right: 'Back', top: 'Top', bottom: 'Bottom'});
  // Facing the brain, its left is on the reader's right.
  assert.deepEqual(front.edges, {left: 'Right', right: 'Left', top: 'Top', bottom: 'Bottom'});
  // A point on the brain's left projects to the left of the screen from above.
  const leftPoint = [0, 10, 0];
  assert.ok(project(leftPoint, [0, 0, 0], above.frame)[0] < 0);
  assert.ok(project(leftPoint, [0, 0, 0], front.frame)[0] > 0);
  // Without axis words, the planes of the coordinates.
  const planes = views({positions: {axes: null}});
  assert.deepEqual(
    planes.map((v) => v.label),
    ['x and y', 'x and z', 'y and z'],
  );
});

test('a turn between views stays a rotation and ends on the view', () => {
  const [above, , front] = views({positions: {axes: HUMAN_AXES}});
  const close = (a, b) => a.every((v, i) => Math.abs(v - b[i]) < 1e-9);
  const start = between(above.frame, front.frame, 0);
  const end = between(above.frame, front.frame, 1);
  assert.ok(close(start.right, above.frame.right) && close(start.down, above.frame.down));
  assert.ok(close(end.right, front.frame.right) && close(end.down, front.frame.down));
  for (const t of [0.25, 0.5, 0.75]) {
    const f = between(above.frame, front.frame, t);
    const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    assert.ok(Math.abs(dot(f.right, f.right) - 1) < 1e-9);
    assert.ok(Math.abs(dot(f.down, f.down) - 1) < 1e-9);
    assert.ok(Math.abs(dot(f.right, f.down)) < 1e-9);
  }
});

test('one scale fits every view, and a map whose nodes share one point has none', () => {
  const frames = views({positions: {axes: HUMAN_AXES}}).map((v) => v.frame);
  const points = [
    [-50, 0, 0],
    [50, 0, 0],
    [0, -20, 0],
    [0, 20, 10],
  ];
  assert.equal(fitScale(points, [0, 0, 0], frames, 400, 200), 2);
  assert.equal(
    fitScale(
      [
        [3, 3, 3],
        [3, 3, 3],
      ],
      [3, 3, 3],
      frames,
      400,
      200,
    ),
    null,
  );
});

test('a scale bar has a round length', () => {
  assert.deepEqual(scaleBar(2, 90), {length: 50, px: 100});
  assert.deepEqual(scaleBar(10, 90), {length: 10, px: 100});
  assert.equal(scaleBar(0).length, 0);
});

test('the ground is the convex hull of the nodes', () => {
  const h = hull([
    [0, 0],
    [2, 0],
    [1, 1],
    [2, 2],
    [0, 2],
  ]);
  assert.equal(h.length, 4);
  assert.ok(!h.some(([x, y]) => x === 1 && y === 1));
  assert.equal(hull([[0, 0]]).length, 1);
});

test('sizes follow neurons, or the amount when every node has as many', () => {
  const m = map({nodes: [node({neurons: 1}), node({neurons: 4})]});
  assert.equal(sizeBy(m), 'neurons');
  const r = radii(m, 2, 10);
  assert.equal(r[1], 10);
  assert.equal(r[0], 2 + 8 * Math.sqrt(1 / 4));
  const same = map({nodes: [node({amount_in: 1}), node({amount_out: 9})]});
  assert.equal(sizeBy(same), 'amount');
});

test('quiet lines are thin and faint, fainter when there are many', () => {
  const strong = quietLine(100, 1, 100, 200);
  const weak = quietLine(1, 1, 100, 200);
  assert.ok(strong.width > weak.width && strong.alpha > weak.alpha);
  assert.ok(quietLine(100, 1, 100, 5000).alpha < strong.alpha);
  assert.ok(strong.alpha < 0.25);
});

test('a node’s connections are split into what it receives and what it sends', () => {
  const edges = mapEdges({
    edges: [
      [0, 1, 5, 5, 0, 0],
      [2, 0, 9, 0, 9, 0],
      [1, 0, 3, 1, 1, 1],
    ],
  });
  assert.deepEqual(
    edges.map((e) => e.sign),
    ['excitatory', 'inhibitory', 'mixed'],
  );
  const mine = nodeEdges(edges, 0, false);
  assert.deepEqual(
    mine.inputs.map((e) => e.from),
    [2, 1],
  );
  assert.deepEqual(
    mine.outputs.map((e) => e.to),
    [1],
  );
  assert.equal(nodeEdges(edges, 0, true).links.length, 3);
});

test('a part is found at every level, a class by its parts', () => {
  const m = map({
    nodes: [
      node(),
      node({key: 'right:A', side: 'right'}),
      node({key: 'left:s:', part: null, parts: ['B', 'C']}),
    ],
  });
  const found = nodesOfPart(m);
  assert.deepEqual(found.get('A'), [0, 1]);
  assert.deepEqual(found.get('C'), [2]);
});

test('the pointer finds the nearest node it is on, and the arrows the next one their way', () => {
  const spots = [
    {x: 10, y: 10, r: 3},
    {x: 50, y: 10, r: 3},
    {x: 10, y: 60, r: 3},
    {x: 60, y: 70, r: 3},
  ];
  assert.equal(nodeAt(spots, 11, 11), 0);
  assert.equal(nodeAt(spots, 30, 30), null);
  assert.equal(nodeToward(spots, null, 'ArrowDown'), 0);
  assert.equal(nodeToward(spots, 0, 'ArrowRight'), 1);
  assert.equal(nodeToward(spots, 0, 'ArrowDown'), 2);
  assert.equal(nodeToward(spots, 2, 'ArrowRight'), 3);
  assert.equal(nodeToward(spots, 1, 'ArrowUp'), null);
});

test('painted values are found by key, then part, then a class’s parts, and change without React', () => {
  const live = liveMapValues({low: 0, high: 1, label: 'rate'}, {A: 0.5});
  assert.equal(nodeValue(node(), live), 0.5);
  assert.equal(nodeValue(node({part: null, parts: ['A', 'B']}), live), 0.5);
  let heard = 0;
  const stop = live.subscribe(() => heard++);
  live.set(new Map([['left:A', 0.9]]));
  assert.equal(nodeValue(node(), live), 0.9);
  assert.equal(nodeValue(node({key: 'right:A'}), live), undefined);
  assert.equal(heard, 1);
  assert.equal(live.version(), 1);
  stop();
  live.set({A: 0.1}, {low: 0, high: 2, label: 'rate'});
  assert.equal(heard, 1);
  assert.equal(live.scale.high, 2);
  const fixed = mapValues({A: Number.NaN}, {low: 0, high: 1, label: 'x'});
  assert.equal(nodeValue(node(), fixed), undefined);
  assert.equal('set' in fixed, false);
});

test('tones run along the scale, zero is a value, equal values sit in the middle', () => {
  assert.equal(valueTone(5, {low: 0, high: 10}), 0.5);
  assert.equal(valueTone(20, {low: 0, high: 10}), 1);
  assert.equal(valueTone(-5, {low: -10, high: 10, centre: 0}), -0.5);
  // Every value the same: the middle of the scale, not its darkest end.
  assert.equal(valueTone(1, {low: 1, high: 1}), 0.5);
  // On a log scale 0 is the foot, and the smallest value above 0 already rises from it.
  const log = {low: 0, high: 1000, floor: 1, log: true, label: 'synapses in'};
  assert.equal(valueTone(0, log), 0);
  assert.ok(valueTone(1, log) > 0.05);
  assert.ok(valueTone(10, log) < valueTone(100, log) && valueTone(1000, log) === 1);
});

test('the shading ramp is ochre, ordered by lightness in both themes, and never a sign colour or the red', () => {
  const lightness = (c) => c.match(/\d+/g).reduce((a, b) => a + Number(b), 0);
  const light = {surface: '#f6f6f3', muted: '#5c5f66', canvas: '#ffffff'};
  const dark = {surface: '#121318', muted: '#a3a5ab', canvas: '#0a0b0e'};
  const lightRamp = [0, 0.25, 0.5, 0.75, 1].map((t) => toneColor(t, light));
  const darkRamp = [0, 0.25, 0.5, 0.75, 1].map((t) => toneColor(t, dark));
  for (let i = 1; i < 5; i++) {
    assert.ok(lightness(lightRamp[i]) < lightness(lightRamp[i - 1]));
    assert.ok(lightness(darkRamp[i]) > lightness(darkRamp[i - 1]));
  }
  for (const c of [...lightRamp, ...darkRamp]) {
    const [r, g, b] = c.match(/\d+/g).map(Number);
    assert.ok(r > b && g > b, `${c} is warm, not blue`);
    assert.notEqual(c, 'rgb(224,50,28)');
  }
  assert.equal(toneColor(-1, light), 'rgb(92,95,102)');
});

test('the caption says which connections are drawn from the rule the answer states', () => {
  const base = {
    edges_total: 10,
    amount_total: 100,
    left_out: {edges: 6, amount: 25},
    edges_shown: 4,
  };
  const both = map({...base, amount_shown: 75, per_node: 2, per_node_kept: 3});
  assert.equal(
    leftOutText(both),
    'Each node’s 2 strongest connections in and out are drawn (3 connections), then the strongest of the rest, 4 of 10 in all. They hold 75% of the synapses between nodes, and 6 weaker ones with 25 synapses are left out.',
  );
  const one = map({...base, amount_shown: 75, per_node: 1, per_node_kept: 1});
  assert.match(
    leftOutText(one),
    /^Each node’s strongest connections in and out are drawn \(1 connection\)/,
  );
  const none = map({...base, amount_shown: 75, per_node: 0, per_node_kept: 0});
  assert.match(
    leftOutText(none),
    /^The 4 strongest of 10 connections are drawn\. Not even each node’s strongest fits under this cap/,
  );
  const links = map({
    ...base,
    amount_shown: 75,
    per_node: 2,
    per_node_kept: 3,
    direction: 'undirected',
  });
  assert.match(
    leftOutText(links),
    /2 strongest links are drawn.*Each pair of regions is drawn once/,
  );
  assert.equal(leftOutText(map()), 'Every connection between nodes is drawn.');
});

test('the words say what the map is, what a node holds and where its unit comes from', () => {
  const m = map({nodes: [node({unreached: 2, neurons: 5}), node({key: 'right:A', side: 'right'})]});
  assert.equal(
    mapSummary(m),
    'A map of 2 nodes, one per cell type and side, in a drawing of the wiring, not anatomy, in 1 row. 1 connection of 1 between them is drawn.',
  );
  const told = describeNode(m, 0);
  assert.equal(told.title, 'A, left');
  assert.ok(told.lines.includes('The input'));
  assert.ok(told.lines.includes('2 neurons of 5 not reached from the input'));
  assert.equal(
    levelNoun({level: 'neuron', relative: true, words: {...m.words, part: 'region'}}),
    'regions',
  );
  assert.equal(levelNoun({level: 'class', relative: false, words: m.words}), 'classes');
  // The human cortex's classes each hold one region, so they are its regions.
  const human = {level: 'class', relative: true, words: {...m.words, part: 'region'}};
  assert.equal(levelNoun({...human, nodes: [node({part: null, parts: ['cuneus']})]}), 'regions');
  assert.equal(rowName('2 connections from the input', 'hops'), '2');
  assert.equal(rowName('a mean of 1 connection from the input', 'hops'), '1');
  assert.equal(rowName('a mean of 1.5 connections from the input', 'hops'), '1.5');
  assert.equal(rowName('a mean of 6 connections or more from the input', 'hops'), '6 or more');
  assert.equal(rowName('not reached from the input', 'hops'), 'not reached');
  // Without a margin there is no heading, so the words stay with the number.
  const mean = 'a mean of 1.5 connections from the input';
  assert.equal(rowName(mean, 'hops', true), '1.5 connections, mean');
  assert.deepEqual(rowsHeading({rank: 'hops', rows: [{label: 'the input'}, {label: mean}]}), [
    'Mean connections',
    'from the input',
  ]);
  assert.deepEqual(rowsHeading({rank: 'hops', rows: [{label: '1 connection from the input'}]}), [
    'Connections',
    'from the input',
  ]);
  assert.deepEqual(rowsHeading({rank: 'trophic', rows: []}), ['Trophic level']);
  assert.equal(rowName('the input', 'hops'), 'the input');
  const where = (unit_assumed) =>
    map({
      layout: 'measured positions',
      positions: {unit: 'mm', unit_assumed},
      nodes: [node({x: 1, y: 2, z: 3})],
    });
  assert.equal(unitWords(where(true)), 'mm, assumed by the file');
  assert.equal(unitWords(where(false)), 'mm');
  assert.ok(
    describeNode(where(true), 0).lines.includes('At 1.0, 2.0, 3.0 mm, assumed by the file'),
  );
});

test('drawn places fill the frame, and the smallest node keeps a good part of the largest', () => {
  const m = map({
    drawing: {...map().drawing, columns: 60, lines: 36},
    nodes: [node({neurons: 1}), node({key: 'right:A', neurons: 10000, x: 0.5})],
  });
  const h = drawnHeight(m, 1000);
  const {spots, slot} = drawnLayout(m, 1000, h);
  assert.ok(Math.abs((h - 54) / 36 - slot) < 1, 'square places');
  assert.ok(spots[0].r >= 0.4 * spots[1].r);
  assert.equal(spots[1].x, drawnLayout(m, 1000, h).mid + 0.5 * drawnLayout(m, 1000, h).span);
});

test('a drawing is tall enough on a phone for a name in every row', () => {
  // The rows of the DNa02 circuit, as fractions of the drawing's height.
  const rows = [
    [0, 0.176],
    [0.189, 0.378],
    [0.392, 0.446],
    [0.459, 0.622],
    [0.635, 0.662],
    [0.676, 0.716],
    [0.73, 0.757],
    [0.77, 0.797],
    [0.811, 1],
  ].map(([y0, y1]) => ({label: 'x', y0, y1}));
  const m = map({drawing: {...map().drawing, columns: 131, lines: 74, rows}});
  const h = drawnHeight(m, 358);
  const at = rows.map((r) => 40 + ((r.y0 + r.y1) / 2) * (h - 54));
  // BrainMap leaves a name out when it is less than 13 px under the last one on a phone.
  at.slice(1).forEach((y, i) => assert.ok(y - at[i] >= 13, `row ${i + 1}: ${y - at[i]}`));
  assert.ok(h <= 760);
});

test('region abbreviations name the nodes when every region has its own', () => {
  const human = map({
    level: 'neuron',
    nodes: [
      node({part: 'superiorfrontal', cell_class: 'SF'}),
      node({part: 'superiorfrontal', cell_class: 'SF', side: 'right'}),
      node({part: 'insula', cell_class: 'INS'}),
    ],
  });
  assert.deepEqual(shortLabels(human), ['SF', 'SF', 'INS']);
  const fly = map({nodes: [node({cell_class: 'kenyon_cell'}), node({part: 'B', cell_class: ''})]});
  assert.deepEqual(shortLabels(fly), ['A', 'B']);
});

test('levels on offer are the available ones that differ', () => {
  const levels = [
    {level: 'neuron', nodes: 68, available: true, text: ''},
    {level: 'cell_type', nodes: 68, available: true, text: ''},
    {level: 'class', nodes: 68, available: true, text: ''},
  ];
  assert.deepEqual(
    offeredLevels({levels}).map((l) => l.level),
    ['neuron'],
  );
  const fly = [
    {level: 'neuron', nodes: 3000, available: false, text: ''},
    {level: 'cell_type', nodes: 2144, available: true, text: ''},
    {level: 'class', nodes: 57, available: true, text: ''},
  ];
  // A level too large for the brain is shown, unavailable, so the switch can say why.
  assert.deepEqual(
    offeredLevels({levels: fly}).map((l) => [l.level, l.available]),
    [
      ['neuron', false],
      ['cell_type', true],
      ['class', true],
    ],
  );
  const worm = [
    {level: 'neuron', nodes: 180, available: true, text: ''},
    {level: 'class', nodes: 3, available: true, text: ''},
  ];
  assert.deepEqual(
    offeredLevels({levels: worm}).map((l) => l.level),
    ['neuron'],
  );
});

test('the address holds the map or the grid, and the map’s level', () => {
  const plain = readView(new URLSearchParams('circuit=c&part=P'));
  assert.equal(plain.view, 'map');
  assert.equal(plain.map, 'auto');
  assert.deepEqual(viewParams(plain), {circuit: 'c', part: 'P'});
  // An address that names the grid's groups opens the grid, as before.
  const grid = readView(new URLSearchParams('circuit=c&level=cell_type&rows=a'));
  assert.equal(grid.view, 'grid');
  assert.deepEqual(viewParams(grid), {circuit: 'c', level: 'cell_type', rows: 'a'});
  assert.deepEqual(viewParams({...grid, view: 'map'}), {
    circuit: 'c',
    level: 'cell_type',
    rows: 'a',
    view: 'map',
  });
  assert.deepEqual(viewParams({...plain, view: 'grid', map: 'class'}), {
    circuit: 'c',
    part: 'P',
    view: 'grid',
    map: 'class',
  });
  assert.equal(readView(new URLSearchParams('map=everything')).map, 'auto');
  assert.equal(readView(new URLSearchParams('view=grid')).view, 'grid');
});
