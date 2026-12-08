import assert from 'node:assert/strict';
import test from 'node:test';
import {composeObjective,emptyDraft,statusCommand,statusExplanation,textLength,objectiveAffectedKeys} from '../src/features/objectives/model.ts';
import {createObjective,setObjectiveStatus,executeObjectiveCommand,UncertainWriteError} from '../src/api/objectives.ts';
import {objectiveMutationOptions} from '../src/features/objectives/mutations.ts';
import {ApiError} from '../src/api/agents.ts';
test('consigne exacte, activité, critères, échéance et budget indicatif',()=>{
  const body=composeObjective({...emptyDraft(),text:' Préparer un dossier ',activity:'services',deadline:'2027-01-15',budget:'10.00',criteria:'Un rapport'},['services']);
  assert.deepEqual(body,{text:'Préparer un dossier\nÉchéance souhaitée : 2027-01-15\nBudget indicatif : 10.00 USD (non contraignant)\nCritères de réussite : Un rapport',activity:'services'});
  assert.equal(composeObjective({...emptyDraft(),text:'12345'},[]).activity,null);
  assert.equal(textLength('😀'.repeat(1000)),1000);
  assert.ok(composeObjective({...emptyDraft(),text:'😀'.repeat(1000)},[]));
  for(const partial of [{text:'abc'},{activity:'unknown'},{deadline:'2026-02-31'},{budget:'-1'},{budget:'1.234'},{criteria:'x'.repeat(1000)}])
    assert.throws(()=>composeObjective({...emptyDraft(),text:'Préparer un dossier',...partial},[]));
});
test('changements autorisés : pause, reprise et conséquences décrites',()=>{
  assert.deepEqual(statusCommand(1,'active'),{kind:'status',id:1,previous:'active',status:'paused'});
  for(const s of ['paused','done','archived'])assert.equal(statusCommand(1,s).status,'active');
  assert.match(statusExplanation(statusCommand(1,'active')),/bloquera/);
  assert.throws(()=>statusCommand(1,'unknown'));assert.throws(()=>statusCommand(0,'active'));
});
test('POST exact même origine, en-tête CSRF, corps minimal et réponse confirmée',async()=>{
  const body={text:'Préparer un dossier',activity:null};
  let calls=0;
  const options={fetcher:async(url,opts)=>{
    calls++;assert.equal(opts.method,'POST');assert.equal(opts.credentials,'same-origin');assert.equal(opts.redirect,'error');assert.equal(opts.cache,'no-store');assert.equal(opts.headers['X-AI-Studio'],'1');
    assert.equal(opts.headers['Content-Type'],'application/json');
    if(url==='/api/objectives'){assert.deepEqual(JSON.parse(opts.body),body);return new Response('{"ok":true,"id":5}');}
    assert.equal(url,'/api/objectives/5');assert.deepEqual(JSON.parse(opts.body),{status:'paused'});return new Response('{"ok":true}');
  }};
  assert.deepEqual(await executeObjectiveCommand({kind:'create',body},options),{id:5,kind:'create'});
  assert.deepEqual(await executeObjectiveCommand(statusCommand(5,'active'),options),{id:5,kind:'status'});
  assert.equal(calls,2);
  await assert.rejects(setObjectiveStatus(0,'active',options),ApiError);
  await assert.rejects(setObjectiveStatus(5,'done',options),ApiError);
  await assert.rejects(createObjective({text:'bad',activity:null},options),ApiError);
  assert.equal(calls,2);
});
test('échecs et réponse incertaine : jamais de retry automatique ni succès inventé',async()=>{
  const body={text:'Préparer un dossier',activity:null};
  for(const response of [()=>new Response('{"ok":true}',{status:200}),()=>new Response('not json'),()=>new Response('{"error":"incident"}',{status:500}),()=>{throw new TypeError('network');}]){
    let calls=0;
    await assert.rejects(createObjective(body,{fetcher:async()=>{calls++;return response();}}),UncertainWriteError);
    assert.equal(calls,1);
  }
  for(const status of [400,401,403,409])await assert.rejects(createObjective(body,{fetcher:async()=>new Response('{"error":"refus"}',{status})}),e=>e instanceof ApiError&&e.status===status);
  const options=objectiveMutationOptions();
  assert.equal(options.retry,false);assert.equal(options.networkMode,'always');assert.equal(options.gcTime,0);
  assert.ok(objectiveAffectedKeys.some(key=>key[0]==='status'));assert.ok(objectiveAffectedKeys.some(key=>key[0]==='mission'));
});
