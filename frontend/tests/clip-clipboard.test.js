import test from 'node:test';
import assert from 'node:assert/strict';
import {copyClips,pasteClips,lastFrame} from '../src/features/studio/clip-clipboard.ts';
import {editDoc} from '../src/features/studio/timeline.ts';
const id=x=>x.repeat(32),a=id('a'),b=id('b'),c=id('c'),d=id('d'),e=id('e'),f=id('f'),pid=id('1');
const asset={id:a,kind:'video',duration_ticks:480000},assets=new Map([[a,asset]]);
const clip=(id,start)=>({id,asset_id:a,start,source_in:8000,duration:80000,effects:{scale:110}});
const track=(id,clips)=>({id,type:'video',name:'Vidéo',locked:false,muted:false,hidden:false,clips});
const doc={schema_version:2,name:'Clipboard',archived:false,settings:{width:1920,height:1080,fps_num:30,fps_den:1},asset_ids:[a],tracks:[track(b,[clip(c,0)]),track(d,[clip(e,80000)])]};
const ids=()=>{let n=0;return ()=>[f,id('2')][n++];};
test('copie immuable, collage aligné à la tête, offsets, sources et effets conservés',()=>{
 const clipboard=copyClips(pid,doc,[c,e]);
 assert.notEqual(clipboard.items[0].clip,doc.tracks[0].clips[0]);
 assert.notEqual(clipboard.items[0].clip.effects,doc.tracks[0].clips[0].effects);
 const op=pasteClips(clipboard,pid,doc,241000,ids());
 assert.deepEqual(op.items.map(i=>i.clip.start),[240000,320000]);
 const r=editDoc(doc,assets,op);
 assert.equal(r.selected,f);
 assert.deepEqual(r.document.tracks.map(t=>t.clips.length),[2,2]);
 assert.deepEqual(r.document.tracks[0].clips[1],{...clip(f,240000)});
 assert.equal(doc.tracks[0].clips.length,1);
});
test('refus atomique collision, verrou, piste manquante, identité et projet étranger',()=>{
 const clipboard=copyClips(pid,doc,[c,e]);
 assert.throws(()=>editDoc(doc,assets,pasteClips(clipboard,pid,doc,0,ids())),/Chevauchement/);
 const locked=structuredClone(doc);locked.tracks[1].locked=true;
 assert.throws(()=>editDoc(locked,assets,pasteClips(clipboard,pid,locked,240000,ids())),/verrouillée/);
 assert.equal(locked.tracks[0].clips.length,1);
 const missing={...doc,tracks:[doc.tracks[0]]};
 assert.throws(()=>editDoc(missing,assets,pasteClips(clipboard,pid,missing,240000,ids())),/introuvable/);
 assert.throws(()=>editDoc(doc,assets,pasteClips(clipboard,pid,doc,240000,()=>c)),/Identifiant/);
 assert.throws(()=>pasteClips(clipboard,id('9'),doc,240000,ids()),/incompatible/);
 assert.throws(()=>copyClips(pid,doc,[c,c]),/invalide/);
 assert.throws(()=>copyClips(pid,doc,[c,f]),/introuvable/);
});
test('couper conserve les médias et permet de coller après suppression',()=>{
 const clipboard=copyClips(pid,doc,[c,e]);
 const cut=editDoc(doc,assets,{kind:'delete-group',ids:[c,e]}).document;
 assert.deepEqual(cut.asset_ids,[a]);
 const pasted=editDoc(cut,assets,pasteClips(clipboard,pid,cut,0,ids())).document;
 assert.equal(pasted.tracks[0].clips[0].start,0);
 assert.equal(pasted.tracks[1].clips[0].start,80000);
});
test('dernière image, pas la borne exclusive',()=>{
 assert.equal(lastFrame(0,8000),0);
 assert.equal(lastFrame(8000,8000),0);
 assert.equal(lastFrame(240000,8000),232000);
 assert.equal(lastFrame(240001,8000),240000);
});
