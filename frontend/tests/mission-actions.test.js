import assert from 'node:assert/strict';
import test from 'node:test';
import {parseMissionDetail} from '../src/features/missions/model.ts';
import {prepareMissionCommand,matchesMissionCommand,missionAffectedKeys} from '../src/features/missions/actions-model.ts';
import {executeMissionCommand} from '../src/api/mission-actions.ts';
import {UncertainWriteError} from '../src/api/owner-write.ts';
import {ApiError} from '../src/api/agents.ts';
import {missionMutationOptions} from '../src/features/missions/mutations.ts';
const raw={kind:'objectif',id:7,title:'Fixture',text:'Fixture mission',activity:null,state:'En cours',status:'active',declared_done:false,archived:false,to_check:false,pm:true,counts:{pending:1,running:0,blocked:0,done:1,failed:0},total:2,progress:50,cost_usd:.04,issues:[],waiting:[],owner_check:null,owner_note:null,checked_at:null,last_activity:null,pm_summary:null,tasks:[],decisions:[],events:[]};
const m=parseMissionDetail(raw,{kind:'objectif',id:7});
const response=(data,status=200)=>new Response(JSON.stringify(data),{status});
test('confirmation de mission : note, identité, archive, suppression non exposée',()=>{
  assert.equal(prepareMissionCommand(m,'issue',' corriger ').note,'corriger');
  assert.throws(()=>prepareMissionCommand(m,'issue','non'));
  assert.throws(()=>prepareMissionCommand(m,'ok','x'.repeat(1001)));
  assert.throws(()=>prepareMissionCommand({...m,archived:true},'ok',''));
  assert.throws(()=>prepareMissionCommand(m,'delete',''));
  const command=prepareMissionCommand(m,'ok','');
  assert.equal(matchesMissionCommand(m,command),true);
  assert.equal(matchesMissionCommand({...m,waiting:[2]},command),false);
  assert.equal(matchesMissionCommand({...m,kind:'commande'},command),false);
});
test('relecture obligatoire, puis POST local avec corps minimal et CSRF',async()=>{
  for(const [verdict,message] of [['ok','Mission confirmée comme terminée.'],['issue','Mission renvoyée au PDG avec ta remarque.'],['archive','Mission archivée (1 tâche(s) en attente annulée(s)).']]){
    const calls=[];
    const command=prepareMissionCommand(m,verdict,'Une remarque');
    assert.deepEqual(await executeMissionCommand(command,{fetcher:async(url,opts)=>{
      calls.push(opts.method);assert.equal(url,'/api/missions/objectif/7');assert.equal(opts.credentials,'same-origin');assert.equal(opts.redirect,'error');
      if(opts.method==='GET')return response(raw);
      assert.equal(opts.headers['X-AI-Studio'],'1');assert.deepEqual(JSON.parse(opts.body),{verdict,note:'Une remarque'});return response({ok:true,message});
    }}),{message});
    assert.deepEqual(calls,['GET','POST']);
  }
});
test('dossier modifié ou refus de session : aucun POST',async()=>{
  for(const reply of [response({...raw,progress:51}),response({},403)]){
    let calls=0;
    await assert.rejects(executeMissionCommand(prepareMissionCommand(m,'ok',''),{fetcher:async()=>{calls++;return reply;}}),ApiError);
    assert.equal(calls,1);
  }
  await assert.rejects(executeMissionCommand({...prepareMissionCommand(m,'ok',''),verdict:'delete'},{fetcher:async()=>{throw Error('ne doit pas être appelé');}}),ApiError);
});
test('refus métier ok:true et issue incertaine ne sont pas des succès',async()=>{
  for(const [reply,error] of [[()=>response({ok:true,message:'Clôture refusée : mission archivée par le propriétaire.'}),ApiError],[()=>response({ok:true,message:'Autre réponse'}),UncertainWriteError],[()=>{throw new TypeError('network');},UncertainWriteError]]){
    let calls=0;
    await assert.rejects(executeMissionCommand(prepareMissionCommand(m,'ok',''),{fetcher:async()=>++calls===1?response(raw):reply()}),error);
    assert.equal(calls,2);
  }
  const opts=missionMutationOptions();assert.equal(opts.retry,false);assert.equal(opts.networkMode,'always');assert.equal(opts.gcTime,0);
  assert.ok(missionAffectedKeys.some(key=>key[0]==='approvals'));
});
