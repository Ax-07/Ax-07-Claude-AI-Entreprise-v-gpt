import test from 'node:test';
import assert from 'node:assert/strict';
import {validEffects,validCaption,envelope,previewVolume,previewOpacity} from '../src/features/studio/effects.ts';
import {editDoc} from '../src/features/studio/timeline.ts';
import {parseDoc} from '../src/features/studio/model.ts';
import {activeMedia,sourceTime,monitorSize} from '../src/features/studio/preview-model.ts';
const id=n=>n.repeat(32),aid=id('a'),tid=id('b'),cid=id('c'),txt=id('d'),img=id('e');
const asset={id:aid,kind:'video',filename:'fixture.mp4',duration_ticks:480000},assets=new Map([[aid,asset],[img,{id:img,kind:'image',filename:'fixture.png',duration_ticks:0}]]);
const clip={id:cid,asset_id:aid,start:0,source_in:120000,duration:240000};
const track={id:tid,type:'video',name:'Vidéo',locked:false,muted:false,hidden:false,clips:[clip]};
const doc={schema_version:1,name:'Fixture',archived:false,settings:{width:1920,height:1080,fps_num:30,fps_den:1},asset_ids:[aid,img],tracks:[track,{id:txt,type:'subtitle',name:'Sous-titres',locked:false,muted:false,hidden:false,clips:[]}]};
test('contrat F1 : rotation, bornes, compatibilité et somme des fondus',()=>{
 assert.ok(validEffects({scale:200,rotation:270,gain_db:-24},240000,'video'));
 assert.ok(validEffects({rotation:45},240000,'video'));
 for(const e of [{rotation:360},{rotation:-90},{opacity:101},{gain_db:13},{scale:24},{x:101},{audio_in:200000,audio_out:100000},{arbitrary:1}])assert.equal(validEffects(e,240000,'video'),false);
 assert.equal(validEffects({gain_db:1},240000,'image'),false);assert.equal(validEffects({scale:100},240000,'audio'),false);
 assert.ok(validEffects({video_in:240000},240000,'image'));
});
test('effets : upgrade v2, conservation des temps, reset, refus des valeurs hors limites',()=>{
 const op={kind:'update',id:cid,trackId:tid,start:0,source_in:120000,duration:240000};
 const next=editDoc(doc,assets,{...op,effects:{rotation:270,scale:110,gain_db:-3}}).document;
 assert.equal(next.schema_version,2);assert.ok(parseDoc(next));assert.equal(doc.schema_version,1);assert.equal(next.tracks[0].clips[0].source_in,120000);
 const reset=editDoc(next,assets,{...op,effects:{}}).document;assert.equal(reset.tracks[0].clips[0].effects,undefined);
 const arbitrary=editDoc(doc,assets,{...op,effects:{rotation:45}}).document;assert.equal(arbitrary.tracks[0].clips[0].effects.rotation,45);assert.ok(parseDoc(arbitrary));assert.throws(()=>editDoc(doc,assets,{...op,effects:{rotation:360}}));assert.equal(parseDoc({...next,tracks:[{...track,clips:[{...clip,effects:{rotation:360}}]}]}),null);
});
test('texte et sous-titres : upgrade v2, chevauchement et validation',()=>{
 assert.equal(validCaption('Bonjour 🌍'),true);for(const s of ['',' ','a\nb','a\u00a0b','x'.repeat(161)])assert.equal(validCaption(s),false);
 const op={kind:'caption',id:id('f'),trackId:txt,start:0,duration:240000,text:'Bonjour'};
 const d=editDoc(doc,assets,op).document;assert.equal(d.schema_version,2);assert.equal(d.tracks[1].clips[0].asset_id,null);assert.ok(parseDoc(d));
 assert.throws(()=>editDoc(d,assets,{...op,id:id('0')}));assert.throws(()=>editDoc(doc,assets,{...op,trackId:tid}));
 const r=editDoc(d,assets,{kind:'update',id:op.id,trackId:txt,start:0,source_in:0,duration:240000,text:'Suite'});assert.equal(r.document.tracks[1].clips[0].text,'Suite');
});
test('aperçu : priorité visuelle, pistes masquées, audio limité et offsets source',()=>{
 const overlay={...track,id:id('1'),type:'overlay',clips:[{...clip,id:id('2'),asset_id:img,source_in:0}]};
 const d={...doc,tracks:[track,overlay]};assert.equal(activeMedia(d,assets,120000).visual.asset.id,img);assert.equal(activeMedia({...d,tracks:[track,{...overlay,hidden:true}]},assets,120000).visual.asset.id,aid);
 assert.equal(activeMedia(d,assets,240000).visual,undefined);assert.equal(sourceTime(clip,120000),1);
 const aa={id:id('3'),kind:'audio'},all=new Map([...assets,[aa.id,aa]]);
 const audio={...track,type:'audio',clips:[{...clip,asset_id:aa.id}]};const a=activeMedia({...doc,tracks:Array.from({length:8},(_,i)=>({...audio,muted:i===0}))},all,1);assert.equal(a.audio.length,6);assert.equal(a.truncated,true);
 assert.equal(activeMedia(doc,new Map(),1).missing.length,1);assert.deepEqual(monitorSize(1080,1920),{width:540,height:960});
});
test('aperçu : enveloppes et gain borné',()=>{
 const c={...clip,effects:{volume:50,gain_db:6,audio_in:120000,video_out:120000,opacity:80}};
 assert.equal(envelope(c,60000,'audio'),.5);assert.equal(previewOpacity(c,180000),.4);assert.ok(Math.abs(previewVolume(c,120000)-.997631)<.001);assert.equal(previewVolume({...c,effects:{gain_db:12}},120000),1);
});
