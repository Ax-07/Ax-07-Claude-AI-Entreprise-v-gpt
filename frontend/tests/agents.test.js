import assert from 'node:assert/strict';
import test from 'node:test';
import { getAgents, ApiError } from '../src/api/agents.js';
import { agentCounts, filterAgents, stateLabel, costLabel } from '../src/features/agents/model.js';

const sample = [
  { name: 'recherche', title: 'Recherche', division: 'Production', pole: 'Études', state: 'running' },
  { name: 'rh', title: 'Ressources humaines', division: 'Direction', state: 'idle' },
  { name: 'finance', title: 'Finance', division: 'Direction', state: 'waiting' },
];

test('GET local, session existante, signal et absence de corps', async () => {
  const signal = new AbortController().signal;
  const result = await getAgents({ signal, fetcher: async (url, options) => {
    assert.equal(url, '/api/agents');
    assert.equal(options.method, 'GET');
    assert.equal(options.credentials, 'same-origin');
    assert.equal(options.cache, 'no-store');
    assert.equal(options.redirect, 'error');
    assert.equal(options.signal, signal);
    assert.equal(options.body, undefined);
    return new Response(JSON.stringify(sample));
  } });
  assert.deepEqual(result, sample);
});

test('session expirée, refus HTTP et contrat inattendu', async () => {
  for (const status of [401, 403, 500]) {
    await assert.rejects(getAgents({ fetcher: async () => new Response(null, { status }) }),
      error => error instanceof ApiError && error.status === status);
  }
  await assert.rejects(getAgents({ fetcher: async () => new Response('{}') }),
    error => error instanceof ApiError && error.status === 502);
});

test('recherche accentuée, filtres combinés, absence de mutation', () => {
  assert.deepEqual(filterAgents(sample, 'etudes', 'running'), [sample[0]]);
  assert.deepEqual(filterAgents(sample, 'direction', 'idle'), [sample[1]]);
  assert.deepEqual(filterAgents(sample, 'absent', 'all'), []);
  assert.equal(sample.length, 3);
});

test('indicateurs et distinction entre zéro et absence de valeur', () => {
  assert.deepEqual(agentCounts(sample), { total: 3, running: 1, waiting: 1, idle: 1 });
  assert.equal(stateLabel('running'), 'En cours');
  assert.equal(stateLabel('future'), 'État inconnu');
  assert.equal(costLabel(undefined), '—');
  assert.match(costLabel(0), /^0,00/);
});
