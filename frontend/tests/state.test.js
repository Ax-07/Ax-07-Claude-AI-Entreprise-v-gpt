import assert from 'node:assert/strict';
import test from 'node:test';
import { useUIStore } from '../src/stores/ui.store.ts';
import { createAppQueryClient, isSessionError } from '../src/providers/query-client.ts';
import { agentsKey, agentsQueryOptions } from '../src/features/agents/queries.ts';
import { ApiError } from '../src/api/agents.ts';

test('Zustand ne possède que des préférences d’interface et actions', () => {
  const store = useUIStore;
  const initial = store.getInitialState();
  try {
    assert.equal(store.getState().sidebarOpen, true);
    store.getState().toggleSidebar();
    assert.equal(store.getState().sidebarOpen, false);
    store.getState().setAgentsView('table');
    assert.equal(store.getState().agentsView, 'table');
    assert.deepEqual(Object.keys(store.getState()).sort(), ['agentsView', 'setAgentsView', 'sidebarOpen', 'toggleSidebar']);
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
