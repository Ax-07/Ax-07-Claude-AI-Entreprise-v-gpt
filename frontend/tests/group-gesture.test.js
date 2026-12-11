import test from 'node:test';
import assert from 'node:assert/strict';
import {editDoc} from '../src/features/studio/timeline.ts';
import {groupPreview,selectClips} from '../src/features/studio/group-gesture.ts';
const id=x=>x.repeat(32),a=id('a'),b=id('b'),c=id('c'),d=id('d'),e=id('e'),f=id('f');
const asset={id:a,kind:'video',duration_ticks:480000},assets=new Map([[a,asset]]);
const clip=(id,start)=>({id,asset_id:a,start,source_in:8000,duration:80000});
const track=(id,clips)=>({id,type:'video',name:'Vidéo',locked:false,muted:false,hidden:false,clips});
const doc={schema_version:1,name:'Groupe',archived:false,settings:{width:1920,height:1080,fps_num:30,fps_den:1},asset_ids:[a],tracks:[track(b,[clip(c,0),clip(d,80000)]),track(e,[clip(f,160000)])]};
const start=(doc,id)=>doc.tracks.flatMap(t=>t.clips).find(c=>c.id===id).start;
test('sélection additive, retrait, sélection unique et limite',()=>{
 assert.deepEqual(selectClips([c],d,true),[c,d]);
 assert.deepEqual(selectClips([c,d],c,true),[d]);
 assert.deepEqual(selectClips([c,d],c,false),[c,d]);
 assert.deepEqual(selectClips([c,d],f,false),[f]);
 const full=Array.from({length:100},(_,i)=>String(i));
 assert.equal(selectClips(full,c,true).length,100);
});
test('déplacement atomique : anciennes positions ignorées et écarts conservés',()=>{
 const r=editDoc(doc,assets,{kind:'move-group',ids:[c,d,f],delta:40000}).document;
 assert.deepEqual([start(r,c),start(r,d),start(r,f)],[40000,120000,200000]);
 assert.equal(start(doc,c),0);assert.equal(r.tracks[0].clips[0].source_in,8000);
 const p=groupPreview(doc,assets,[c,d,f],41000,1,0,false);
 assert.equal(p.op.delta,40000);assert.equal(p.error,'');assert.equal(p.items.length,3);
});
test('collision, verrou, limites et identifiants invalides refusés sans mutation',()=>{
 assert.throws(()=>editDoc(doc,assets,{kind:'move-group',ids:[c,f],delta:8000}),/Chevauchement/);
 assert.match(groupPreview(doc,assets,[c,f],8000,1,0,false).error,/Chevauchement/);
 const locked=structuredClone(doc);locked.tracks[1].locked=true;
 for(const op of [{kind:'move-group',ids:[c,f],delta:8000},{kind:'delete-group',ids:[c,f]}])assert.throws(()=>editDoc(locked,assets,op),/verrouillée/);
 for(const ids of [[c,c],[c,id('9')],[c]])assert.throws(()=>editDoc(doc,assets,{kind:'delete-group',ids}));
 assert.throws(()=>editDoc(doc,assets,{kind:'move-group',ids:[c,d],delta:1}),/grille/);
 assert.throws(()=>editDoc(doc,assets,{kind:'move-group',ids:[c,d],delta:-8000}),/Temps/);
 assert.equal(groupPreview(doc,assets,[c,d],-8000,1,0,false).op.delta,0);
});
test('magnétisme du groupe et suppression sans retrait des médias',()=>{
 const p=groupPreview(doc,assets,[c,d],74000,0.000375,80000,true);
 assert.equal(p.op.delta,80000);assert.equal(p.guide,80000);
 const r=editDoc(doc,assets,{kind:'delete-group',ids:[c,f]});
 assert.deepEqual(r.document.asset_ids,[a]);assert.equal(r.document.tracks[0].clips[0].id,d);
 assert.equal(r.document.tracks[1].clips.length,0);assert.equal(r.selected,null);
});
