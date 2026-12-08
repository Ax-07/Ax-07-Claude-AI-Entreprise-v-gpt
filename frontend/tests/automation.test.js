import test from 'node:test';
import assert from 'node:assert/strict';
import {fresh,validateDoc,canConnect,addNode,removeNode,parseRevision,parseRun,equal,canControl} from '../src/features/automation/model.ts';
import {validateGraph,saveGraph,simulate,controlRun} from '../src/api/automation.ts';
import {ApiError} from '../src/api/agents.ts';
import {UncertainWriteError} from '../src/api/owner-write.ts';
const blocks=[{type:'trigger.manual',type_version:1,inputs:{},outputs:{event:'event'},fields:{},permissions:[]},{type:'agent.task',type_version:1,inputs:{trigger:'event'},outputs:{result:'document'},fields:{agent_id:{kind:'choice',maximum:0,choices:['pdg']},instruction:{kind:'text',maximum:4000,choices:[]}},permissions:['agent.request']},{type:'logic.condition',type_version:1,inputs:{document:'document'},outputs:{yes:'event',no:'event'},fields:{operator:{kind:'choice',maximum:0,choices:['contains']},value:{kind:'text',maximum:1000,choices:[]}},permissions:[]}];
const d=addNode(fresh(),blocks[1],'agent'),e={from:'start',output:'event',to:'agent',input:'trigger'},doc={...d,edges:[e]},digest='a'.repeat(64),stamp='2026-12-08T10:00:00Z';
const rev={workflow_id:'wf',version:1,head:1,digest,document:doc,created_at:stamp,required_permissions:['agent.request'],status:'draft'};
const run={id:'run',workflow_id:'wf',version:1,version_digest:digest,state:'queued',created_at:stamp,event_revision:'1234567890123456789',mode:'simulation',mock_guarded:false,fixture_approval:0,simulated_cost_microusd:0,steps:[{node_id:'start',ordinal:0,state:'pending',reason:null,output:null},{node_id:'agent',ordinal:1,state:'pending',reason:null,output:null}]};
const res=(v,status=200)=>new Response(JSON.stringify(v),{status});
test('graphe : déclencheur, ports typés, entrée unique, cycles et limites',()=>{
  assert.equal(validateDoc(fresh(),blocks),true);assert.equal(validateDoc(d,blocks),false);assert.equal(canConnect(d,blocks,e),true);assert.equal(validateDoc(doc,blocks),true);assert.equal(canConnect(doc,blocks,e),false);
  assert.equal(validateDoc({...doc,enabled:true},blocks),false);assert.equal(validateDoc({...doc,budget:{...doc.budget,max_step_microusd:1}},blocks),false);
  assert.throws(()=>removeNode(doc,'start'));assert.equal(removeNode(doc,'agent').edges.length,0);
  const c=addNode(doc,blocks[2],'condition');const g={...c,edges:[{from:'agent',output:'result',to:'condition',input:'document'}]};assert.equal(canConnect(g,blocks,{from:'condition',output:'yes',to:'agent',input:'trigger'}),false);
});
test('versions : identité, ordre canonique et contrôle historique',async()=>{
  assert.ok(parseRevision(rev,blocks));assert.equal(equal({b:2,a:1},{a:1,b:2}),true);assert.equal(parseRevision({...rev,head:0},blocks),null);
  await assert.rejects(saveGraph(doc,blocks,{...rev,head:2},{fetcher:async()=>{throw Error('interdit');}}),ApiError);
});
test('validation serveur et sauvegarde CAS exacte',async()=>{
  let n=0;const validation={valid:true,order:['start','agent'],required_permissions:['agent.request']};
  const r=await saveGraph(doc,blocks,rev,{fetcher:async(url,opts)=>{assert.equal(opts.method,'POST');assert.equal(opts.headers['X-AI-Studio'],'1');assert.equal(opts.credentials,'same-origin');if(++n===1){assert.equal(url,'/api/automation/validate');return res(validation);}assert.equal(url,'/api/automation/workflows/wf/save');assert.equal(JSON.parse(opts.body).expected_version,1);return res({...rev,version:2,head:2});}});assert.equal(r.version,2);assert.equal(n,2);
  n=0;await assert.rejects(saveGraph(doc,blocks,rev,{fetcher:async()=>++n===1?res(validation):res({},409)}),ApiError);assert.equal(n,2);
  await assert.rejects(validateGraph({...doc,enabled:true},blocks,{fetcher:async()=>{throw Error('interdit');}}),ApiError);
});
test('simulation exclusivement pure, version immuable et zéro coût réel',async()=>{
  assert.ok(parseRun(run));assert.equal(parseRun({...run,mock_guarded:true}),null);assert.equal(parseRun({...run,fixture_approval:1}),null);assert.equal(parseRun({...run,mode:'real'}),null);
  let n=0;const r=await simulate(rev,'req',{fetcher:async(url,opts)=>{n++;assert.equal(url,'/api/automation/workflows/wf/simulate');assert.deepEqual(JSON.parse(opts.body),{version:1,request_key:'req',mode:'simulation'});return res(run);}});assert.equal(r.event_revision,run.event_revision);assert.equal(n,1);
  assert.equal(canControl(r,'resume'),false);assert.equal(canControl(r,'advance'),true);
  await assert.rejects(simulate(rev,'sched_fixture',{fetcher:async()=>{throw Error('interdit');}}),ApiError);
});
test('contrôle des simulations : CAS événement string, aucun rejeu',async()=>{
  const r=parseRun(run);let n=0;
  assert.equal((await controlRun(r,'pause',{fetcher:async(url,opts)=>{n++;assert.equal(url,'/api/automation/runs/run/pause');assert.deepEqual(JSON.parse(opts.body),{expected_event:run.event_revision});return res({...run,state:'paused',event_revision:'1234567890123456790'});}})).state,'paused');assert.equal(n,1);
  n=0;await assert.rejects(controlRun(r,'advance',{fetcher:async()=>{n++;return res({},500);}}),UncertainWriteError);assert.equal(n,1);
  await assert.rejects(controlRun(r,'resume',{fetcher:async()=>{throw Error('interdit');}}),ApiError);
});
