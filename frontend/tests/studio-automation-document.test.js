import test from 'node:test';
import assert from 'node:assert/strict';
import {candidateDocument,parseAnimatedDoc,replaceEnvelope,setKeyframe,effectiveValue} from '../src/features/studio/automation-document.ts';
import {parseDoc} from '../src/features/studio/model.ts';
const aid='a'.repeat(32),cid='b'.repeat(32),tid='c'.repeat(32);
const assets=new Map([[aid,{id:aid,kind:'image',duration_ticks:0}]]);
const base={schema_version:2,name:'Fixture',archived:false,settings:{width:320,height:180,fps_num:30,fps_den:1},asset_ids:[aid],tracks:[{id:tid,type:'overlay',name:'V1',locked:false,muted:false,hidden:false,clips:[{id:cid,asset_id:aid,start:240000,source_in:0,duration:480000,effects:{x:10}}]}]};
const clip=d=>d.tracks[0].clips[0];
test('candidate v3 round trip and production gate',()=>{
 const d=candidateDocument(base,assets);assert.equal(d.schema_version,3);assert.equal(base.schema_version,2);assert.equal(parseDoc(d),null);
 assert.deepEqual(parseAnimatedDoc(d,assets),d);assert.equal(effectiveValue(clip(d),'x',0),10);
});
test('absolute keyframes use clip local time and preserve base',()=>{
 const d=candidateDocument(base,assets),a=setKeyframe(d,assets,cid,'x',240000,-50),b=setKeyframe(a,assets,cid,'x',480000,50);
 assert.equal(clip(d).automation,undefined);assert.equal(clip(a).automation.x.points.length,1);
 assert.deepEqual(clip(b).automation.x.points,[{offset:0,value:-50000},{offset:240000,value:50000}]);
 assert.equal(effectiveValue(clip(b),'x',120000),0);
 assert.equal(effectiveValue({...clip(b),start:960000},'x',120000),0);
 assert.deepEqual(replaceEnvelope(b,assets,cid,'x',null),d);
});
test('locked, archived, incompatible and off-grid edits fail atomically',()=>{
 const d=candidateDocument(base,assets);
 for(const [head,param,value] of [[239999,'x',0],[720000,'x',0],[240001,'x',0],[240000,'volume',50],[240000,'x',101]])assert.throws(()=>setKeyframe(d,assets,cid,param,head,value));
 for(const bad of [{...d,archived:true},{...d,tracks:[{...d.tracks[0],locked:true}]}])assert.throws(()=>setKeyframe(bad,assets,cid,'x',240000,0));
 assert.equal(clip(d).automation,undefined);
});
test('candidate strict validation rejects invalid fields and unknown media',()=>{
 const d=candidateDocument(base,assets);
 for(const automation of [{},{rotation:{interpolation:'linear',points:[{offset:0,value:0}]}},{x:{interpolation:'linear',points:[{offset:480001,value:0}]}}]){
  const bad=structuredClone(d);clip(bad).automation=automation;assert.equal(parseAnimatedDoc(bad,assets),null);
 }
 assert.equal(parseAnimatedDoc(d,new Map()),null);
});
test('document point quota across clips',()=>{
 const d=candidateDocument(base,assets);
 d.tracks[0].clips=Array.from({length:9},(_,i)=>({...clip(d),id:(100+i).toString(16).padStart(32,'0'),start:i*480000,automation:{x:{interpolation:'linear',points:Array.from({length:64},(_,offset)=>({offset,value:0}))}}}));
 assert.equal(parseAnimatedDoc(d,assets),null);
});
