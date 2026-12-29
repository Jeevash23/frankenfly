import test from 'node:test';
import assert from 'node:assert/strict';
import {
  amountText,
  buildDraft,
  isRelative,
  keptText,
  stepTitle,
  totalText,
  units,
  circuitName,
  compact,
  defaultForm,
  formProblem,
  manipulationBlocker,
  openLoopCircuit,
  pathExperiment,
  pathGroups,
  percent,
  queryUrl,
  rowGroups,
  rowManipulation,
  rowSide,
  signText,
} from '../src/connectome/explore.ts';
import {parseHash, routeHash} from '../src/route.ts';

const connectome = (circuit = 'fafb783-dna02', dynamics = 'rate') => ({
  config: {neural_model: 'connectome', connectome_parameters: {circuit, dynamics}},
});

test('each query asks the explorer API with the form', () => {
  const partners = new URL(queryUrl('partners', defaultForm), 'http://x');
  assert.equal(partners.pathname, '/api/explore/partners');
  assert.equal(partners.searchParams.get('query'), 'DNa02');
  assert.equal(partners.searchParams.get('direction'), 'upstream');
  assert.equal(partners.searchParams.get('graph'), 'brain');
  const paths = new URL(
    queryUrl('paths', {...defaultForm, limit: 200, level: 'neuron'}),
    'http://x',
  );
  assert.equal(paths.searchParams.get('limit'), '50'); // the paths endpoint takes at most 50
  assert.equal(paths.searchParams.get('level'), 'neuron');
  assert.equal(paths.searchParams.get('max_hops'), '10');
  const influence = new URL(queryUrl('influence', {...defaultForm, signed: false}), 'http://x');
  assert.equal(influence.searchParams.get('direction'), 'onto');
  assert.equal(influence.searchParams.get('signed'), 'false');
});

test('form problems are explained before anything is sent', () => {
  assert.equal(formProblem('partners', defaultForm), null);
  assert.match(formProblem('partners', {...defaultForm, query: ' '}), /cell type/);
  assert.match(formProblem('paths', {...defaultForm, target: 'LC10a'}), /same/);
  assert.match(formProblem('paths', {...defaultForm, maxHops: 0}), /1 to 20/);
  assert.match(formProblem('influence', {...defaultForm, threshold: 0}), /threshold/);
  assert.match(formProblem('influence', {...defaultForm, limit: 1.5}), /rows/);
});

test('a row can be manipulated only where the running circuit has it', () => {
  const inCircuit = {neurons: 2, left: 1, right: 1};
  assert.equal(manipulationBlocker(connectome(), 'DNa02', 'both', inCircuit), null);
  assert.match(manipulationBlocker(null, 'DNa02', 'both', inCircuit), /Not connected/);
  assert.match(
    manipulationBlocker(
      {config: {...connectome().config, neural_model: 'engineered'}},
      'DNa02',
      'both',
      inCircuit,
    ),
    /engineered model/,
  );
  assert.match(
    manipulationBlocker(connectome(), 'MDN', 'both', null),
    /not in the running circuit \(fafb783-dna02\)/,
  );
  assert.match(
    manipulationBlocker(connectome(), 'Solo', 'right', {neurons: 1, left: 1, right: 0}),
    /no right Solo neurons/,
  );
});

test('rows silence or activate their type on their own side, at the Workbench default', () => {
  assert.equal(rowSide({side: 'left'}), 'left');
  assert.equal(rowSide({side: 'center'}), 'both');
  assert.equal(rowSide({}), 'both');
  assert.deepEqual(rowManipulation('PS049', 'both', 'silence', 'rate'), {
    name: 'PS049',
    side: 'both',
    mode: 'silence',
    value: 0,
  });
  assert.equal(rowManipulation('PS049', 'left', 'activate', 'rate').value, 0.6);
  assert.equal(rowManipulation('PS049', 'left', 'activate', 'spiking').value, 80);
});

test('building around a row fills the builder and keeps an unsent draft’s settings', () => {
  assert.equal(circuitName(['LC10a', 'DNa02']), 'lc10a-dna02-circuit');
  assert.equal(circuitName(['(PS023,PS024)a']), 'ps023-ps024-a-circuit');
  assert.equal(circuitName(['---']), 'explorer-circuit');
  assert.match(circuitName(['x'.repeat(80)]), /^[a-z0-9][a-z0-9._-]{0,63}$/);
  const draft = buildDraft(['LC10a', 'LC10a', ' DNa02 '], {
    name: 'old',
    seeds: ['MDN'],
    hops: 3,
    threshold: 10,
    cap: 500,
    whole_brain: false,
    balance_sides: true,
  });
  assert.deepEqual(draft.request.seeds, ['LC10a', 'DNa02']);
  assert.equal(draft.request.name, 'lc10a-dna02-circuit');
  assert.equal(draft.request.hops, 3);
  assert.equal(draft.request.balance_sides, true);
  assert.equal(buildDraft(['DNa02'], null).request.cap, 3000);
});

test('Neuroglancer groups for rows and paths', () => {
  assert.deepEqual(rowGroups([{cell_type: 'A'}, {cell_type: 'B'}], 1), [
    {label: 'A', cell_type: 'A'},
  ]);
  assert.deepEqual(
    rowGroups([
      {id: '7', cell_type: 'A'},
      {id: '8', cell_type: 'B'},
    ]),
    [{label: 'neurons', ids: ['7', '8']}],
  );
  assert.deepEqual(pathGroups({cell_types: ['A', 'B']}), [
    {label: '1. A', cell_type: 'A'},
    {label: '2. B', cell_type: 'B'},
  ]);
  assert.deepEqual(pathGroups({cell_types: ['A'], neurons: [{id: '9', cell_type: 'A'}]}), [
    {label: '1. A', ids: ['9']},
  ]);
});

test('numbers and signs for the tables', () => {
  assert.equal(signText(1), '+');
  assert.equal(signText(-1), '−');
  assert.equal(signText(0), '0');
  assert.equal(percent(0.0305), '3.0%');
  assert.equal(percent(0.00012), '0.012%');
  assert.equal(compact(1086.4), '1.09e+3');
  assert.equal(compact(0.5), '0.500');
  assert.equal(compact(0), '0');
  assert.equal(compact(Number.NaN), '—');
});

test('the explorer has its own address, and the old one redirects to it', () => {
  assert.equal(routeHash('explorer'), '#/connectome/explorer');
  assert.equal(parseHash('#/connectome/explorer').redirect, null);
  const old = parseHash('#/atlas/explore');
  assert.equal(old.route, 'explorer');
  assert.equal(old.redirect, '#/connectome/explorer');
  // A cell type to open travels as a parameter.
  assert.equal(routeHash('explorer', {type: 'DNa02'}), '#/connectome/explorer?type=DNa02');
  assert.equal(parseHash('#/connectome/explorer?type=DNa02').params.get('type'), 'DNa02');
});

test('another animal’s graph starts on its own cell types at 1 synapse, the fly’s on DNa02 at 5', async () => {
  const {graphStart} = await import('../src/connectome/explore.ts');
  assert.deepEqual(graphStart({key: 'brain'}), {
    query: 'DNa02',
    source: 'LC10a',
    target: 'DNa02',
    threshold: 5,
  });
  assert.equal(graphStart({key: 'fafb783-steering'}).query, 'DNa02');
  const larva = graphStart({key: 'larva-winding2023', dataset: 'Winding et al. 2023'});
  assert.equal(larva.query, 'MBON / MBON-e1');
  assert.equal(larva.threshold, 1);
  assert.equal(graphStart({key: 'celegans-witvliet2021', dataset: 'x'}).source, 'ASH');
  assert.deepEqual(graphStart({key: 'mouse', dataset: 'x'}, ['A', 'B']), {
    query: 'A',
    source: 'A',
    target: 'B',
    threshold: 1,
  });
});

// Region-level connectomes (circuit format 4): the server sends weights and leaves synapses null.
const relative = {unit: 'relative', quantity: 'fibre density'};

test('a graph with relative weights shows weights and nodes, never synapses', () => {
  assert.equal(isRelative({weights: relative}), true);
  assert.equal(isRelative({}), false);
  assert.equal(isRelative(null), false);
  assert.deepEqual(units(true).amount, 'Weight');
  assert.deepEqual(units(false).amount, 'Synapses');
  assert.equal(amountText({synapses: null, weight: 0.13493}), '0.135');
  assert.equal(amountText({synapses: null, weight: 2e-8}), '2.00e-8');
  assert.equal(amountText({synapses: 1234}), '1,234');
  assert.equal(amountText({synapses: null}), '—'); // never a crash on null
  assert.equal(totalText({total_synapses: null, total_weight: 0.2617}), 'weight 0.262');
  assert.equal(totalText({total_synapses: 1234}), '1,234 synapses');
  assert.equal(keptText({threshold: 1, weights: relative}), 'every connection (relative weights)');
  assert.equal(keptText({threshold: 5}), '≥5 synapses');
  const title = stepTitle({synapses: null, weight: 0.0085, fraction: 0.032});
  assert.ok(title.startsWith('weight 8.50e-3') && !title.includes('synapse'), title);
  assert.equal(stepTitle({synapses: 12, fraction: 0.5}), '12 synapses, 50.0% of the input');
});

test('a graph with relative weights takes no synapse threshold', () => {
  const form = {...defaultForm, graph: 'human-shafiei2019-dk68', query: 'pericalcarine'};
  assert.match(formProblem('partners', {...form, threshold: 5}, true), /relative weights/);
  assert.equal(formProblem('partners', {...form, threshold: 1}, true), null);
  assert.equal(formProblem('partners', {...form, threshold: 5}), null);
});

test('a path becomes the experiment that asks whether it carries the signal', () => {
  assert.deepEqual(pathExperiment(['LC10a', 'AOTU025', 'DNa02']), {
    drive: 'LC10a',
    silence: 'AOTU025',
    measure: 'DNa02',
  });
  // Each part between once, and never the ends (a path of neurons may pass a type twice).
  assert.deepEqual(pathExperiment(['A', 'B', 'A', 'C', 'B', 'D']).silence, 'B|C');
  assert.deepEqual(pathExperiment(['A', 'B']), {drive: 'A', measure: 'B'});
  assert.equal(openLoopCircuit('larva', []), 'larva');
  assert.equal(openLoopCircuit('brain', ['fafb783-dna02']), 'fafb783-dna02');
  assert.equal(openLoopCircuit('brain', ['fafb783-whole-brain']), 'fafb783-whole-brain');
});
