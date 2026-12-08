import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { navigation, pageHref, groupContainsPage, previewPage } from '../src/components/layout/navigation.ts';

test('la navigation reprend les identifiants réels du cockpit sans Creative simulé', () => {
  const html = readFileSync(new URL('../../outils/tableau/index_source.html', import.meta.url), 'utf8');
  const block = html.slice(html.indexOf('const NAV=['), html.indexOf('const ROUTES='));
  const historical = [...block.matchAll(/\["([a-z]+)","[^"]+","[A-Z]+",\(\)=>/g)].map(match => match[1]);
  const ids = navigation.flatMap(group => group.items.map(item => item.id));
  assert.equal(ids.length, 22);
  assert.deepEqual(ids, historical);
  assert.equal(new Set(ids).size, ids.length);
  assert.equal(pageHref('agents'), '/react-preview/index.html');
  assert.equal(pageHref('studio'), '/studio/index.html');
  for (const id of ids.filter(id => id !== 'agents' && id !== 'studio')) assert.equal(pageHref(id), '/#' + id);
  assert.deepEqual(navigation.filter(group => groupContainsPage(group, previewPage)).map(group => group.id), ['pilotage']);
});
