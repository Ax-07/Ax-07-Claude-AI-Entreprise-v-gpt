import test from 'node:test';
import assert from 'node:assert/strict';
import {sliceCurve,evaluate,HANDLE_UNIT} from '../src/features/studio/automation-curves.ts';
import {candidateDocument,setKeyframe,effectiveValue} from '../src/features/studio/automation-document.ts';
import {editAnimatedDoc} from '../src/features/studio/automation-edit.ts';
const T=240000,aid='a'.repeat(32),cid='b'.repeat(32),tid='c'.repeat(32),rid='d'.repeat(32);
const assets=new Map([[aid,{id:aid,kind:'image',duration_ticks:0}]]);
const base={schema_version:2,name:'Fixture',archived:false,settings:{width:320,height:180,fps_num:30,fps_den:1},asset_ids:[aid],tracks:[{id:tid,type:'overlay',name:'V1',locked:false,muted:false,hidden:false,clips:[{id:cid,asset_id:aid,start:T,source_in:0,duration:4*T}]}]};
const clip=(d,id=cid)=>d.tracks[0].clips.find(c=>c.id===id);
const fixture=()=>setKeyframe(setKeyframe(candidateDocument(base,assets),assets,cid,'x',T,-50),assets,cid,'x',4*T,50);
test('slice linear and hold with edge extension',()=>{
 const c={interpolation:'linear',points:[{offset:0,value:0},{offset:3,value:1000}]};
 assert.equal(evaluate(sliceCurve(c,3,1,2,'x'),0),333);
 const h={...c,interpolation:'hold'};
 const s=sliceCurve(h,3,-2,8,'x');assert.equal(evaluate(s,4),0);assert.equal(evaluate(s,5),1000);assert.equal(evaluate(s,8),1000);
});
test('slice free Bezier preserves shape within rounding tolerance',()=>{
 const c={interpolation:'bezier',points:[{offset:0,value:10000,in_value:10000,out_value:90000,out_time:0},{offset:4*T,value:80000,in_value:20000,out_value:80000,in_time:HANDLE_UNIT/2}]};
 for(const [start,duration] of [[T,2*T],[-T,6*T],[0,T],[3*T,2*T]]){
  const s=sliceCurve(c,4*T,start,duration,'opacity');
  for(let t=0;t<=duration;t+=T/40)assert.ok(Math.abs(evaluate(s,t)-evaluate(c,t+start))<=1.1);
 }
});
test('split still uses local split offset and keeps source immutable',()=>{
 const d=fixture(),r=editAnimatedDoc(d,assets,{kind:'split',id:cid,newId:rid,position:2*T}).document;
 assert.equal(clip(r,rid).source_in,0);
 for(let t=0;t<=3*T;t+=T/4)assert.ok(Math.abs(effectiveValue(clip(r,rid),'x',t)-effectiveValue(clip(d),'x',t+T))<=.001);
 assert.equal(clip(d).duration,4*T);
});
test('move and paste preserve independent curves, trim still explicit',()=>{
 const d=fixture(),op={kind:'update',id:cid,trackId:tid,start:2*T,source_in:0,duration:4*T};
 const moved=editAnimatedDoc(d,assets,op).document;assert.deepEqual(clip(moved).automation,clip(d).automation);
 assert.throws(()=>editAnimatedDoc(d,assets,{...op,duration:3*T}));
 const trimmed=editAnimatedDoc(d,assets,{...op,duration:3*T},T).document;
 assert.ok(Math.abs(effectiveValue(clip(trimmed),'x',0)-effectiveValue(clip(d),'x',T))<=.001);
 const pasted=editAnimatedDoc(d,assets,{kind:'paste',items:[{trackId:tid,clip:{...clip(d),id:rid,start:6*T}}]}).document;
 assert.deepEqual(clip(pasted,rid).automation,clip(d).automation);
 clip(pasted,rid).automation.x.points[0].value=0;assert.equal(clip(d).automation.x.points[0].value,-50000);
});
test('locked and incompatible edits still fail via original montage checks',()=>{
 const d=fixture();d.tracks[0].locked=true;
 assert.throws(()=>editAnimatedDoc(d,assets,{kind:'split',id:cid,newId:rid,position:2*T}));
});
