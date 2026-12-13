import test from 'node:test';
import assert from 'node:assert/strict';
import {candidateDocument,setKeyframe} from '../src/features/studio/automation-document.ts';
import {keyframeState,toggleKeyframe,applyKeyframeValues} from '../src/features/studio/keyframe-controls.ts';
const T=240000,aid='a'.repeat(32),cid='b'.repeat(32),tid='c'.repeat(32);
const assets=new Map([[aid,{id:aid,kind:'image',duration_ticks:0}]]);
const base={schema_version:2,name:'Fixture',archived:false,settings:{width:320,height:180,fps_num:30,fps_den:1},asset_ids:[aid],tracks:[{id:tid,type:'overlay',name:'V1',locked:false,muted:false,hidden:false,clips:[{id:cid,asset_id:aid,start:T,source_in:0,duration:2*T,effects:{x:10}}]}]};
const clip=d=>d.tracks[0].clips[0];
test('diamond creates at current value, then removes last key without changing base',()=>{
 const d=candidateDocument(base,assets),a=toggleKeyframe(d,assets,cid,'x',T);
 assert.equal(clip(a).automation.x.points[0].value,10000);
 assert.equal(keyframeState(clip(a),'x',T,8000).atKey,true);
 assert.deepEqual(toggleKeyframe(a,assets,cid,'x',T),d);
 assert.equal(clip(d).automation,undefined);
});
test('navigation and interpolated value use absolute timeline positions',()=>{
 const d=setKeyframe(setKeyframe(candidateDocument(base,assets),assets,cid,'x',T,-50),assets,cid,'x',2*T,50);
 const s=keyframeState(clip(d),'x',T+T/2,8000);
 assert.equal(s.previous,T);assert.equal(s.next,2*T);assert.equal(s.value,0);assert.equal(s.atKey,false);
 const a=toggleKeyframe(d,assets,cid,'x',T+T/2);assert.equal(clip(a).automation.x.points[1].value,0);
});
test('off-grid and outside clip cannot create keys; locked track stays locked',()=>{
 const d=candidateDocument(base,assets);
 for(const h of [0,T+1,3*T])assert.throws(()=>toggleKeyframe(d,assets,cid,'x',h));
 d.tracks[0].locked=true;assert.throws(()=>toggleKeyframe(d,assets,cid,'x',T));
});

test('auto mode anchors first changed property at start and edits current key',()=>{
 const d=candidateDocument(base,assets);
 const a=applyKeyframeValues(d,assets,cid,2*T,{x:50},true);
 assert.deepEqual(clip(a).automation.x.points,[{offset:0,value:10000},{offset:T,value:50000}]);
 assert.equal(clip(a).automation.y,undefined);
 const b=applyKeyframeValues(a,assets,cid,2*T,{x:30},false);
 assert.equal(clip(b).automation.x.points[1].value,30000);
 assert.equal(clip(a).automation.x.points[1].value,50000);
});
test('manual mode refuses implicit keys, auto mode ignores unchanged values',()=>{
 const d=candidateDocument(base,assets);
 assert.throws(()=>applyKeyframeValues(d,assets,cid,T,{x:20},false));
 assert.equal(applyKeyframeValues(d,assets,cid,T,{x:10},true),d);
 const a=applyKeyframeValues(d,assets,cid,T,{x:20},true);
 assert.equal(clip(a).automation.x.points.length,1);
});
test('multi-property edit is atomic, invalid or locked changes rejected',()=>{
 const d=candidateDocument(base,assets);
 assert.throws(()=>applyKeyframeValues(d,assets,cid,T,{x:20,scale:0},true));
 assert.equal(clip(d).automation,undefined);
 const a=applyKeyframeValues(d,assets,cid,T,{x:20,y:-30},true);
 assert.equal(clip(a).automation.x.points[0].value,20000);
 assert.equal(clip(a).automation.y.points[0].value,-30000);
 d.tracks[0].locked=true;
 assert.throws(()=>applyKeyframeValues(d,assets,cid,T,{x:20},true));
});
