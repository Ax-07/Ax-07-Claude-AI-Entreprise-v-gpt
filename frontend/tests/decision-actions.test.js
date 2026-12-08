import assert from 'node:assert/strict';
import test from 'node:test';
import {parseApprovals} from '../src/features/decisions/model.ts';
import {prepareDecision,allowedModes,changePrefix} from '../src/features/decisions/actions-model.ts';
import {executeDecision} from '../src/api/decision-actions.ts';
import {decisionMutationOptions} from '../src/features/decisions/mutations.ts';
import {ApiError} from '../src/api/agents.ts';
import {UncertainWriteError} from '../src/api/owner-write.ts';
const version='a'.repeat(64), raw={id:1,action:'send_email',agent:'marketing',status:'pending',decision_version:version,payload:{to:'test@example.invalid',subject:'Test',body:'Fictif'}};
const get=(patch={})=>parseApprovals([{...raw,...patch}])[0];
const response=(body,status=200)=>new Response(JSON.stringify(body),{status});
test('relecture, dérogation, offre exacte, réponse obligatoire, simulation exclue',()=>{
  assert.equal(allowedModes(get({decision_version:undefined})).length,0);
  assert.deepEqual(allowedModes(get({status:'review'})),['reject','change']);
  assert.throws(()=>prepareDecision(get({legal_block:1}),'approve','',false));
  assert.equal(prepareDecision(get({legal_block:1}),'approve','',true).body.override_legal,true);
  assert.ok(!allowedModes(get({action:'offer_sale',legal_block:1,legal_verdict:'blocked'})).includes('approve'));
  assert.ok(allowedModes(get({action:'offer_sale',legal_verdict:'ok'})).includes('approve'));
  assert.throws(()=>prepareDecision(get({action:'decision'}),'approve','',false));
  assert.throws(()=>prepareDecision(get(),'change','',false));
  assert.equal(prepareDecision(get(),'change','Corriger',false).body.note,changePrefix+'Corriger');
  assert.throws(()=>prepareDecision(get(),'change','x'.repeat(1000),false));
  assert.deepEqual(parseApprovals([{...raw,action:'module_finance_simulation'}]),[]);
});
test('édition email : changements explicites et validation',()=>{
  const a=get();
  assert.equal(prepareDecision(a,'approve','',false).body.edits,undefined);
  assert.deepEqual(prepareDecision(a,'approve','',false,{to:'test@example.invalid',subject:'  Sujet  corrigé ',body:'Fictif'}).body.edits,{subject:'Sujet corrigé'});
  assert.throws(()=>prepareDecision(a,'approve','',false,{to:'incorrect',subject:'Sujet',body:'Texte'}));
});
test('relecture et POST versionné, pas de requête si la version change',async()=>{
  const c=prepareDecision(get(),'approve','',false);const calls=[];
  const result=await executeDecision(c,{fetcher:async(url,opts)=>{
    calls.push(opts.method);assert.equal(opts.credentials,'same-origin');assert.equal(opts.redirect,'error');
    if(opts.method==='GET'){assert.equal(url,'/api/approvals');return response([raw]);}
    assert.equal(url,'/api/approvals/1');assert.equal(opts.headers['X-AI-Studio'],'1');assert.deepEqual(JSON.parse(opts.body),{decision:'approve',note:'',expected_version:version});return response({ok:true,status:'executed',message:'Fictif'});
  }});
  assert.equal(result.confirmed,true);assert.deepEqual(calls,['GET','POST']);
  let n=0;
  await assert.rejects(executeDecision(c,{fetcher:async()=>{n++;return response([{...raw,decision_version:'b'.repeat(64)}]);}}),ApiError);assert.equal(n,1);
});
test('incidents : confirmation booléenne, état serveur, pas de retry',async()=>{
  const a=get({status:'uncertain'});assert.deepEqual(allowedModes(a),['done','not-done']);
  for(const [mode,done,status] of [['done',true,'executed'],['not-done',false,'pending']]){
    let n=0;const r=await executeDecision(prepareDecision(a,mode,'',false),{fetcher:async(url,opts)=>{
      if(++n===1)return response([{...raw,status:'uncertain'}]);
      assert.equal(url,'/api/approvals/1/resolve');assert.deepEqual(JSON.parse(opts.body),{done,expected_version:version});return response({ok:true,status,message:'Fictif'});
    }});assert.equal(r.confirmed,true);assert.equal(n,2);
  }
  for(const status of ['uncertain','error','review','rejected','processing','pending']){
    let n=0;const r=await executeDecision(prepareDecision(get(),'approve','',false),{fetcher:async()=>++n===1?response([raw]):response({ok:true,status,message:'Fictif'})});assert.equal(r.confirmed,false);
  }
  let n=0;await assert.rejects(executeDecision(prepareDecision(get(),'approve','',false),{fetcher:async()=>{if(++n===1)return response([raw]);throw new TypeError('network');}}),UncertainWriteError);assert.equal(n,2);
  const opts=decisionMutationOptions();assert.equal(opts.retry,false);assert.equal(opts.networkMode,'always');assert.equal(opts.gcTime,0);
});
