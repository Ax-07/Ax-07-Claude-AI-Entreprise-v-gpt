import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { navigation, pageHref, groupContainsPage, previewPage, resolvePreviewPage, pageInfo, missionHref, missionRefFromHash, orderHref, orderRefFromHash, studioRefFromHash, studioHref } from '../src/components/layout/navigation.ts';

test('la navigation reprend les identifiants réels du cockpit sans Creative simulé', () => {
  const html = readFileSync(new URL('../../outils/tableau/index_source.html', import.meta.url), 'utf8');
  const block = html.slice(html.indexOf('const NAV=['), html.indexOf('const ROUTES='));
  const historical = [...block.matchAll(/\["([a-z]+)","[^"]+","[A-Z]+",\(\)=>/g)].map(match => match[1]);
  const ids = navigation.flatMap(group => group.items.map(item => item.id));
  assert.equal(ids.length, 22);
  assert.deepEqual(ids, historical);
  assert.equal(new Set(ids).size, ids.length);
  assert.equal(pageHref('agents'), '/react-preview/index.html#/agents');
  assert.equal(pageHref('home'), '/react-preview/index.html#/home');
  assert.equal(pageHref('decisions'), '/react-preview/index.html#/decisions');
  assert.equal(pageHref('missions'), '/react-preview/index.html#/missions');
  assert.equal(pageHref('objectives'), '/react-preview/index.html#/objectives');
  assert.equal(pageHref('crm'), '/react-preview/index.html#/crm');
  assert.equal(resolvePreviewPage('#/crm'), 'crm');
  assert.equal(pageHref('prospects'), '/react-preview/index.html#/prospects');
  assert.equal(pageHref('pipeline'), '/react-preview/index.html#/pipeline');
  assert.equal(resolvePreviewPage('#/pipeline'), 'pipeline');
  assert.equal(pageHref('commercial'), '/react-preview/index.html#/commercial');
  assert.equal(resolvePreviewPage('#/commercial'), 'commercial');
  assert.equal(pageHref('sales'), '/react-preview/index.html#/sales');
  assert.equal(pageHref('inbox'), '/react-preview/index.html#/inbox');
  assert.equal(pageHref('support'), '/react-preview/index.html#/support');
  assert.equal(resolvePreviewPage('#/support'), 'support');
  assert.equal(pageHref('marketing'), '/react-preview/index.html#/marketing');
  assert.equal(resolvePreviewPage('#/marketing'), 'marketing');
  assert.equal(pageHref('analyses'), '/react-preview/index.html#/analyses');
  assert.equal(resolvePreviewPage('#/analyses'), 'analyses');
  assert.equal(pageHref('files'), '/react-preview/index.html#/files');
  assert.equal(pageHref('events'), '/react-preview/index.html#/events');
  assert.equal(resolvePreviewPage('#/events'), 'events');
  assert.equal(pageHref('integrations'), '/react-preview/index.html#/integrations');
  assert.equal(pageHref('maintenance'), '/react-preview/index.html#/maintenance');
  assert.equal(resolvePreviewPage('#/maintenance'), 'maintenance');
  assert.equal(pageHref('settings'), '/react-preview/index.html#/settings');
  assert.equal(resolvePreviewPage('#/settings'), 'settings');
  assert.equal(pageHref('automation'), '/react-preview/index.html#/automation');
  assert.equal(resolvePreviewPage('#/automation'), 'automation');
  assert.equal(pageHref('city'), '/react-preview/index.html#/city');
  assert.equal(resolvePreviewPage('#/city'), 'city');
  assert.equal(pageHref('studio'), '/react-preview/index.html#/studio');
  assert.equal(resolvePreviewPage('#/studio'), 'studio');
  for (const id of ids.filter(id => id !== 'agents' && id !== 'studio' && id !== 'home' && id !== 'decisions' && id !== 'missions' && id !== 'objectives' && id !== 'crm' && id !== 'prospects' && id !== 'pipeline' && id !== 'commercial' && id !== 'sales' && id !== 'inbox' && id !== 'support' && id !== 'marketing' && id !== 'analyses' && id !== 'files' && id !== 'events' && id !== 'integrations' && id !== 'maintenance' && id !== 'settings' && id !== 'automation' && id !== 'city')) assert.equal(pageHref(id), '/#' + id);
  assert.deepEqual(navigation.filter(group => groupContainsPage(group, previewPage)).map(group => group.id), ['pilotage']);
});

test('routes internes par fragment et fil d’Ariane', () => {
  assert.equal(resolvePreviewPage(''), 'home');
  assert.equal(resolvePreviewPage('#/home'), 'home');
  assert.equal(resolvePreviewPage('#/agents'), 'agents');
  assert.equal(resolvePreviewPage('#/decisions'), 'decisions');
  assert.equal(resolvePreviewPage('#/unknown'), 'home');
  assert.deepEqual(pageInfo('agents'), { group: 'Pilotage', label: 'Équipe IA' });
});

test('sous-route dossier : identifiants composés et fragments stricts',()=>{
  assert.equal(resolvePreviewPage('#/missions/commande/12'),'missions');
  assert.equal(resolvePreviewPage('#/objectives'),'objectives');
  assert.deepEqual(missionRefFromHash('#/missions/objectif/1'),{kind:'objectif',id:1});
  assert.equal(missionHref({kind:'commande',id:1}),'/react-preview/index.html#/missions/commande/1');
  for(const hash of ['#/missions/evil/1','#/missions/objectif/0','#/missions/objectif/9007199254740992','#/missions/objectif/1/extra'])assert.equal(missionRefFromHash(hash),null);
  assert.throws(()=>missionHref({kind:'../',id:1}));
});

test('dossiers Stripe : route positive et sûre',()=>{
  assert.equal(resolvePreviewPage('#/sales/42'),'sales');
  assert.equal(orderRefFromHash('#/sales/42'),42);
  assert.equal(orderHref(42),'/react-preview/index.html#/sales/42');
  for(const hash of ['#/sales/0','#/sales/-2','#/sales/01','#/sales/9007199254740992','#/sales/1/extra'])assert.equal(orderRefFromHash(hash),null);
  assert.throws(()=>orderHref(0));
});

test('route montage React limitée aux identifiants Studio',()=>{const id='a'.repeat(32);assert.equal(studioRefFromHash('#/studio/'+id),id);assert.equal(resolvePreviewPage('#/studio/'+id),'studio');assert.equal(studioHref(id),'/react-preview/index.html#/studio/'+id);assert.equal(studioRefFromHash('#/studio/../'),null);assert.throws(()=>studioHref('bad'));});

test('route des réglages vocaux distincte des projets',()=>{assert.equal(resolvePreviewPage('#/studio/voices'),'studio');assert.equal(studioRefFromHash('#/studio/voices'),null);assert.equal(resolvePreviewPage('#/studio/voices/extra'),'home');});
