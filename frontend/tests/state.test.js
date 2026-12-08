import assert from 'node:assert/strict';
import test from 'node:test';
import { createUIStore, readPreferences } from '../src/stores/ui.store.ts';
import { createAppQueryClient, isSessionError } from '../src/providers/query-client.ts';
import { agentsKey, agentsQueryOptions } from '../src/features/agents/queries.ts';
import { ApiError } from '../src/api/agents.ts';

test('Zustand ne possède que des préférences d’interface et actions', () => {
  const store = createUIStore({ getItem: () => null, setItem: () => {}, removeItem: () => {} });
  const initial = store.getInitialState();
  try {
    assert.equal(store.getState().sidebarOpen, true);
    store.getState().toggleSidebar();
    assert.equal(store.getState().sidebarOpen, false);
    store.getState().setAgentsView('table');
    assert.equal(store.getState().agentsView, 'table');
    assert.deepEqual(Object.keys(store.getState()).sort(), ['agentsView', 'foldedGroups', 'setAgentsView', 'sidebarOpen', 'toggleGroup', 'toggleSidebar']);
  } finally { store.setState(initial, true); }
});

test('Query : pas de retry des mutations ni de polling après refus de session', () => {
  const client = createAppQueryClient();
  try {
    assert.equal(client.getDefaultOptions().mutations.retry, false);
    assert.equal(client.getDefaultOptions().queries.retry, false);
    assert.equal(isSessionError(new ApiError(401, 'expired')), true);
    assert.equal(isSessionError(new ApiError(403, 'forbidden')), true);
    assert.equal(isSessionError(new ApiError(500, 'server')), false);
    const options = agentsQueryOptions();
    assert.deepEqual(options.queryKey, agentsKey);
    assert.equal(options.refetchInterval({ state: { error: null } }), 5000);
    assert.equal(options.refetchInterval({ state: { error: new ApiError(401, 'expired') } }), false);
  } finally { client.clear(); }
});

test('persistance : uniquement les trois préférences UI, restauration et filtrage', () => {
  const values = new Map();
  const storage = { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value), removeItem: key => values.delete(key) };
  const store = createUIStore(storage);
  store.getState().toggleSidebar();
  store.getState().setAgentsView('table');
  store.getState().toggleGroup('ventes');
  const saved = JSON.parse(values.get('command-hq-react-ui-v1'));
  assert.deepEqual(saved.state, { sidebarOpen: false, agentsView: 'table', foldedGroups: ['ventes'] });
  const restored = createUIStore(storage);
  assert.equal(restored.getState().sidebarOpen, false);
  assert.equal(restored.getState().agentsView, 'table');
  assert.deepEqual(restored.getState().foldedGroups, ['ventes']);
  assert.deepEqual(readPreferences({ sidebarOpen: 'false', agentsView: 'other', foldedGroups: ['ventes', 'bad', 'ventes'], secret: 'ignored' }),
    { sidebarOpen: true, agentsView: 'cards', foldedGroups: ['ventes'] });
});
