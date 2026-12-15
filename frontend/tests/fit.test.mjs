import test from 'node:test';
import assert from 'node:assert/strict';
import {
  FIT_EMPTY,
  activityDomain,
  blankTarget,
  fitCount,
  fitName,
  fitProblem,
  fitRequest,
  fitStart,
  fittable,
  holdoutMode,
  isFit,
  part,
  settingPosition,
  targetMarks,
  wiringValues,
} from '../src/lab/fit.ts';

const form = (change = {}) => ({
  ...FIT_EMPTY,
  circuit: 'larva-winding2023-signed',
  targets: [{...blankTarget('sensory / olfactory'), measure: part('KC')}],
  ...change,
});

test('the larva starts with the worked example, its targets labelled illustrative', () => {
  const start = fitStart({name: 'larva-winding2023-signed', body: 'none'});
  assert.equal(start.signs.length, 3);
  assert.ok(start.signs.includes('MBON / MBON-d3'));
  assert.equal(start.targets.length, 4);
  assert.ok(start.targets.every((t) => t.source.startsWith('Illustrative')));
  assert.equal(start.targets[1].compare, 'unmanipulated');
  assert.deepEqual(start.globalGain, {on: true, low: '0.0005', high: '0.05'});
  assert.equal(fitStart({name: 'larva-winding2023', body: 'none'}).signs.length, 0);
  assert.equal(fitStart({name: 'celegans-witvliet2021'}).targets.length, 0);
  assert.equal(fittable({name: 'null-x', null_draw: {}}), false);
  assert.equal(fittable({name: 'fafb783-whole-brain', neurons: 134180}), false);
  assert.equal(fittable({name: 'fafb783-dna02', neurons: 2000}), true);
});

test('the request sends only what was chosen: free settings, targets as the server reads them', () => {
  const f = form({
    inputGain: {on: true, low: '0.5', high: '4'},
    signs: ['MBON / MBON-d3'],
    multipliers: ['KC'],
    threshold: '1',
    targets: [
      {...blankTarget('sensory / olfactory'), measure: part('KC'), value: 0.3, source: ' a note '},
      {
        ...blankTarget('sensory / olfactory'),
        change: {name: 'KC', mode: 'silence', side: 'both', value: 0},
        measure: {types: ['MBON / MBON-e1', 'MBON / MBON-e2'], name: 'MBON-e', side: 'left'},
        relation: 'below',
        compare: 'unmanipulated',
        margin: 0.02,
        heldOut: true,
      },
    ],
  });
  const r = fitRequest(f);
  assert.deepEqual(r.free, [
    {kind: 'global_gain', low: null, high: null},
    {kind: 'input_gain', low: 0.5, high: 4},
    {kind: 'sign', part: 'MBON / MBON-d3'},
    {kind: 'multiplier', part: 'KC'},
  ]);
  assert.deepEqual(r.parameters, {synapse_threshold: 1});
  assert.deepEqual(r.targets[0].measure, {type: 'KC', side: 'both'});
  assert.equal(r.targets[0].value, 0.3);
  assert.equal(r.targets[0].compare, null);
  assert.equal(r.targets[0].source, 'a note');
  assert.deepEqual(r.targets[0].manipulations, []);
  assert.deepEqual(r.targets[1].manipulations, [{name: 'KC', side: 'both', mode: 'silence'}]);
  assert.deepEqual(r.targets[1].measure, {
    types: ['MBON / MBON-e1', 'MBON / MBON-e2'],
    name: 'MBON-e',
    side: 'left',
  });
  assert.equal(r.targets[1].compare, 'unmanipulated');
  assert.equal(r.targets[1].value, null);
  assert.equal(r.targets[1].held_out, true);
  assert.equal(r.wiring, null);
  const wired = fitRequest({...f, wiring: true, families: ['degree', 'weights'], draws: 19});
  assert.deepEqual(wired.wiring, {families: ['degree', 'weights'], draws: 19, seed: 0});
});

test('what stops a fit is said in a sentence before it is sent', () => {
  assert.equal(fitProblem({...form(), circuit: ''}), 'Choose a brain.');
  assert.match(fitProblem(form({globalGain: {on: false, low: '', high: ''}})), /Free at least one/);
  assert.match(fitProblem(form({targets: []})), /at least one target/);
  assert.match(
    fitProblem(form({globalGain: {on: true, low: '0.1', high: '0.01'}})),
    /below its upper/,
  );
  assert.match(fitProblem(form({globalGain: {on: true, low: '0', high: ''}})), /above 0/);
  assert.match(fitProblem(form({targets: [blankTarget('x')]})), /Target 1 measures nothing/);
  const relation = {
    ...blankTarget('x'),
    measure: part('KC'),
    relation: 'above',
    compare: 'unmanipulated',
  };
  assert.match(fitProblem(form({targets: [relation]})), /needs a change/);
  const heldAll = {...blankTarget('x'), measure: part('KC'), heldOut: true};
  assert.match(fitProblem(form({targets: [heldAll]})), /Every target is held out/);
  assert.match(fitProblem(form({holdout: 'leave-one-out'})), /at least two targets/);
  assert.match(fitProblem(form({wiring: true, families: []})), /kind of shuffle/);
  assert.match(
    fitProblem(form({wiring: true, families: ['degree', 'weights', 'strength'], draws: 50})),
    /At most 100/,
  );
  assert.equal(fitProblem(form()), null);
});

test('the held-out check and the number of fits follow the server’s rule', () => {
  const two = form({targets: [form().targets[0], form().targets[0]]});
  assert.equal(holdoutMode(form()), 'none');
  assert.equal(holdoutMode(two), 'leave-one-out');
  assert.equal(
    holdoutMode({...two, targets: [two.targets[0], {...two.targets[1], heldOut: true}]}),
    'chosen',
  );
  assert.equal(fitCount(two), 3);
  assert.equal(fitCount({...two, wiring: true, families: ['degree'], draws: 19}), 60);
});

const T = (change) => ({
  number: 1,
  label: null,
  source: null,
  text: '',
  role: 'fitted',
  relation: 'equals',
  value: 0.3,
  margin: 0,
  compare: null,
  measure: {types: ['KC']},
  default: {a: 0.1, b: null, residual: -0.2},
  fitted: {a: 0.25, b: null, residual: -0.05},
  ...change,
});

test('a target is drawn with the error that remains from the fit to what was wanted', () => {
  const m = targetMarks(T());
  assert.deepEqual(m.gap, [0.25, 0.3]);
  assert.equal(m.met, false);
  const met = targetMarks(T({fitted: {a: 0.3, b: null, residual: 0}}));
  assert.equal(met.gap, null);
  const above = targetMarks(
    T({relation: 'above', value: null, margin: 0.05, fitted: {a: 0.2, b: 0.2, residual: 0.05}}),
  );
  assert.deepEqual(above.gap, [0.2, 0.25]);
  assert.equal(above.allowed, 'above');
  const below = targetMarks(
    T({relation: 'below', value: null, margin: 0, fitted: {a: 0.1, b: 0.2, residual: 0}}),
  );
  assert.equal(below.met, true);
  assert.deepEqual(activityDomain([T()]), [0, 0.3 * 1.08]);
});

test('settings sit on their bounds, gains on a log scale', () => {
  assert.equal(settingPosition({low: 0.001, high: 0.1, scale: 'log'}, 0.01), 0.5);
  assert.equal(settingPosition({low: -1, high: 1, scale: 'linear'}, 0), 0.5);
  assert.equal(settingPosition({low: 0, high: 2, scale: 'linear'}, 5), 1);
});

test('the report is recognised, and the wiring test reads the error it compared', () => {
  assert.equal(isFit({command: 'fit', settings: [], targets: []}), true);
  assert.equal(isFit({command: 'nulls'}), false);
  const w = {
    compared: 'held-out error',
    rows: [
      {held_out_rms: 0.1, fitted_rms: 0.01},
      {held_out_rms: 0.2, error: 'x'},
      {held_out_rms: 0.3},
    ],
  };
  assert.deepEqual(wiringValues(w), [0.1, 0.3]);
  assert.deepEqual(wiringValues({...w, compared: 'error on the fitted targets'}), [0.01]);
});

test('a fitted brain’s name is made safe as it is typed', () => {
  assert.equal(fitName('Edit-Fit-My Larva!'), 'my-larva-');
  assert.equal(fitName('-x'), 'x');
  assert.equal(fitName('larva-winding2023-signed-fit'), 'larva-winding2023-signed-fit');
});

test('a fitted brain starts as fitted, on its parent’s example', async () => {
  const {startFor} = await import('../src/lab/openloop.ts');
  const start = startFor({
    name: 'edit-fit-x',
    species: 'Drosophila melanogaster (first-instar larva)',
    fitted: {parameters: {}},
    edited: {parent: 'larva-winding2023-signed'},
  });
  assert.equal(start.fitted, true);
  assert.equal(start.suggested, false);
  assert.equal(start.drive[0].cell_type, 'sensory / olfactory');
  assert.equal(start.threshold, '');
  assert.equal(startFor({name: 'larva-winding2023-signed'}).fitted, false);
});

test('a fitted brain with multipliers is never offered a half-fitted start', async () => {
  const {hasFittedMultipliers, VERDICT_WORDS} = await import('../src/lab/fit.ts');
  const {halfFitted, nullsStart} = await import('../src/lab/nulls.ts');
  const half = {
    name: 'edit-fit-x',
    suggested_parameters: {global_gain: 0.02},
    fitted: {standing: [{name: 'OUT', value: 1.2}]},
  };
  const whole = {...half, fitted: {standing: []}};
  assert.equal(hasFittedMultipliers(half), true);
  assert.equal(hasFittedMultipliers(whole), false);
  assert.equal(fitStart(half).suggested, false);
  assert.equal(fitStart(whole).suggested, true);
  assert.equal(halfFitted(half), true);
  assert.equal(nullsStart(half).suggested, false);
  assert.equal(nullsStart(whole).suggested, true);
  assert.equal(VERDICT_WORDS.unsettled, 'not settled');
});
