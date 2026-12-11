import test from 'node:test';
import assert from 'node:assert/strict';
import {refreshTarget,refreshDecision} from '../src/features/studio/monitor-refresh.ts';
const id='a'.repeat(32),sid='b'.repeat(32);
const edit={projectId:id,from:4,to:5};
const previous={id:sid,project_id:id,revision:4};
const target=refreshTarget(edit,previous);
const status=(patch={},outer={})=>({schema:1,enabled:true,busy:false,session:{...previous,state:'stale',active:false,blocked:false,...patch},...outer});
test('actualisation uniquement après une transition locale confirmée sur le lecteur précédent',()=>{
 assert.deepEqual(target,{...edit,sessionId:sid});
 assert.equal(refreshTarget(edit,null),null);
 assert.equal(refreshTarget({...edit,to:6},previous),null);
 assert.equal(refreshTarget(edit,{...previous,revision:3}),null);
 assert.equal(refreshTarget(edit,{...previous,project_id:'c'.repeat(32)}),null);
});
test('attente de l’arrêt puis préparation unique de la nouvelle révision',()=>{
 assert.equal(refreshDecision(target,null,id,5,false),'wait');
 assert.equal(refreshDecision(target,status({state:'ready',active:true},{busy:true}),id,5,false),'wait');
 assert.equal(refreshDecision(target,status({active:true},{busy:true}),id,5,false),'wait');
 assert.equal(refreshDecision(target,status(),id,5,true),'wait');
 assert.equal(refreshDecision(target,status(),id,5,false),'open');
 assert.equal(refreshDecision(target,status({state:'error'}),id,5,false),'open');
 assert.equal(refreshDecision(target,status({id:'c'.repeat(32),revision:5,active:true,state:'preparing'},{busy:true}),id,5,false),'done');
});
test('aucune reprise de session étrangère, arrêt incertain ou révision différente',()=>{
 for(const s of [status({blocked:true},{busy:true}),status({}, {enabled:false}),status({}, {session:null}),status({project_id:'c'.repeat(32)}),status({id:'d'.repeat(32)}),status({revision:6}),status({state:'ready'})]){
  assert.equal(refreshDecision(target,s,id,5,false),'stop');
 }
 assert.equal(refreshDecision(target,status(),id,6,false),'stop');
 assert.equal(refreshDecision(target,status(),'c'.repeat(32),5,false),'stop');
});
