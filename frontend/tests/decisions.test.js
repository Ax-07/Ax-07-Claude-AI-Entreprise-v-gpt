import assert from 'node:assert/strict';
import test from 'node:test';
import { getApprovals } from '../src/api/approvals.ts';
import { ApiError } from '../src/api/agents.ts';
import { parseApprovals, decisionCounts, filterApprovals, detailFields, previewLinks, legacyDecisionsHref } from '../src/features/decisions/model.ts';
import { approvalsOptions } from '../src/features/decisions/queries.ts';
const base={id:1,action:'send_email',agent:'marketing',status:'pending',legal_block:0,payload:{to:'fixture@example.invalid',subject:'Été',body:'<script>texte</script>',attachment:'test.zip',html:'not retained',_exec_key:'not retained'},owner_authorization:'not retained'};
test('classe les issues incertaines avant les décisions et relectures, exclut le port fictif',()=>{
  const rows=parseApprovals([base,{...base,id:2,status:'uncertain',uncertain:true},{...base,id:3,in_review:true},{...base,id:4,status:'review'},{...base,id:5,legal_block:1},{...base,id:6,action:'module_finance_simulation'}]);
  assert.deepEqual(rows.map(a=>a.id),[2,1,5,3,4]);
  assert.deepEqual(decisionCounts(rows),{uncertain:1,pending:2,review:2,blocked:1});
  assert.equal(rows[1].owner_authorization,undefined);
  assert.equal(rows[1].payload._exec_key,undefined);
  assert.equal(rows[1].payload.html,undefined);
  assert.equal(filterApprovals(rows,'ete','pending','send_email').length,2);
  assert.ok(detailFields(rows[1]).some(x=>x.value==='<script>texte</script>'));
});
test('refuse les identifiants invalides, doublons et états non reconnus',()=>{
  for(const rows of [[base,base],[{...base,id:'1'}],[{...base,status:'executed'}],[{...base,payload:[]}],[{...base,legal_block:'false'}]]) assert.equal(parseApprovals(rows),null);
  assert.deepEqual(parseApprovals([]),[]);
});
test('aperçus uniquement sur routes locales construites à partir de l’identifiant',()=>{
  const [a]=parseApprovals([base]);
  assert.deepEqual(previewLinks(a),[{href:'/api/approvals/1/livrable/index.html',label:'Aperçu du livrable'}]);
  assert.deepEqual(previewLinks({...a,action:'publish_page',payload:{url:'https://example.invalid'}}),[{href:'/api/approvals/1/preview',label:'Aperçu de la page'}]);
  assert.equal(legacyDecisionsHref,'/#decisions');
});
test('GET seul, sans corps, même origine, erreurs explicites et cache éphémère',async()=>{
  const signal=new AbortController().signal;
  assert.equal((await getApprovals({signal,fetcher:async(url,opts)=>{
    assert.equal(url,'/api/approvals');assert.equal(opts.method,'GET');assert.equal(opts.credentials,'same-origin');
    assert.equal(opts.redirect,'error');assert.equal(opts.cache,'no-store');assert.equal(opts.signal,signal);assert.equal(opts.body,undefined);
    return new Response(JSON.stringify([base]));
  }})).length,1);
  for(const status of [401,403]) await assert.rejects(getApprovals({fetcher:async()=>new Response(null,{status})}),e=>e instanceof ApiError&&e.status===status);
  await assert.rejects(getApprovals({fetcher:async()=>new Response('{}')}),e=>e instanceof ApiError&&e.status===502);
  const options=approvalsOptions();
  assert.equal(options.gcTime,0);
  assert.equal(options.refetchInterval({state:{error:new ApiError(401,'expired')}}),false);
});
