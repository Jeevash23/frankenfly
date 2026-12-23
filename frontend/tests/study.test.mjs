import test from 'node:test';
import assert from 'node:assert/strict';
import {EMPTY, readOpenLoopDraft, formProblem} from '../src/lab/openloop.ts';

const base = {...EMPTY, circuit: 'fafb783-dna02', watch: true, measure: ['DNa02']};
test('a seeded wiring assumption round trips without changing the simulation seed', () => {
  const form = {...base, draw: {seed: '12', spread: '0.2', probability: ''}};
  assert.deepEqual(readOpenLoopDraft(form), form);
  assert.equal(formProblem(form), null);
  assert.match(formProblem({...form, draw: {...form.draw, probability: '1.1'}}), /zero and one/);
  assert.match(formProblem({...form, draw: {...form.draw, probability: '0.5'}}), /excitatory/);
  assert.equal(
    formProblem({...form, others: 'excitatory', draw: {...form.draw, probability: '0.5'}}),
    null,
  );
});
test('a probe survives reload, and cannot silently combine with incompatible manipulations', () => {
  const form = {
    ...base,
    probe: {
      kind: 'gap',
      strength: 0.2,
      source: 'LC10a',
      target: 'DNa02',
      source_id: null,
      target_id: null,
    },
  };
  assert.deepEqual(readOpenLoopDraft(form), form);
  assert.equal(formProblem(form), null);
  assert.match(formProblem({...form, dynamics: 'spiking'}), /rate model/);
  assert.match(
    formProblem({...form, changes: [{name: 'DNa02', mode: 'silence', side: 'both', value: 0}]}),
    /Remove other changes/,
  );
});
