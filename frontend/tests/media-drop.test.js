import test from 'node:test';
import assert from 'node:assert/strict';
import {mediaDropPreview,matchesMediaDrag} from '../src/features/studio/media-drop.ts';
import {editDoc} from '../src/features/studio/timeline.ts';
const id=x=>x.repeat(32),a=id('a'),b=id('b'),c=id('c'),d=id('d'),e=id('e');
const asset={id:a,kind:'video',filename:'clip.mp4',duration_ticks:240000};
const assets=new Map([[a,asset]]);
const track={id:b,type:'video',name:'Vidéo',locked:false,muted:false,hidden:false,clips:[]};
const doc={schema_version:1,name:'Drop',archived:false,settings:{width:1920,height:1080,fps_num:30,fps_den:1},asset_ids:[],tracks:[track]};
test('dépôt calé sur la grille et insertion identique au fantôme',()=>{
 const p=mediaDropPreview(doc,assets,a,track,123456,1,0,false);
 assert.equal(p.start,120000);assert.equal(p.duration,240000);assert.equal(p.error,'');
 const saved=editDoc(doc,assets,{kind:'insert',id:c,assetId:a,trackId:p.trackId,start:p.start});
 assert.equal(saved.document.tracks[0].clips[0].start,p.start);
 assert.equal(saved.document.tracks[0].clips[0].duration,p.duration);
 assert.deepEqual(saved.document.asset_ids,[a]);assert.equal(doc.tracks[0].clips.length,0);
});
test('magnétisme sur tête et bord, refus de collision et incompatibilité',()=>{
 const t={...track,clips:[{id:c,asset_id:a,start:0,source_in:0,duration:240000}]};
 const p=mediaDropPreview(doc,assets,a,t,226000,.000375,0,true);
 assert.equal(p.start,240000);assert.equal(p.guide,240000);assert.equal(p.error,'');
 assert.match(mediaDropPreview(doc,assets,a,t,120000,1,0,false).error,/Chevauchement/);
 assert.match(mediaDropPreview(doc,assets,a,{...track,locked:true},0,1,0,false).error,/verrouillée/);
 assert.match(mediaDropPreview(doc,assets,a,{...track,type:'audio'},0,1,0,false).error,/incompatible/);
 assert.equal(mediaDropPreview(doc,assets,d,track,0,1,0,false),null);
});
test('image fixe : durée identique à insertion existante',()=>{
 const image={id:a,kind:'image',duration_ticks:0};
 assert.equal(mediaDropPreview(doc,new Map([[a,image]]),a,track,0,1,0,false).duration,1200000);
});
test('jeton local et révision obligatoires, aucune donnée externe acceptée',()=>{
 const drag={assetId:a,projectId:b,revision:4,token:e};
 assert.equal(matchesMediaDrag(e,drag,b,4),true);
 assert.equal(matchesMediaDrag('',drag,b,4),false);
 assert.equal(matchesMediaDrag(e,drag,b,5),false);
 assert.equal(matchesMediaDrag(e,drag,c,4),false);
 assert.equal(matchesMediaDrag(e,null,b,4),false);
});

test('durée source non entière : insertion et dépôt restent dans la grille sans dépasser le média',()=>{
 const raw={...asset,duration_ticks:8887999},map=new Map([[a,raw]]);
 const p=mediaDropPreview(doc,map,a,track,0,1,0,false);
 assert.equal(p.duration,8880000);assert.equal(p.error,'');
 const result=editDoc(doc,map,{kind:'insert',id:c,assetId:a,trackId:b,start:0});
 assert.equal(result.document.tracks[0].clips[0].duration,p.duration);
 const short=new Map([[a,{...raw,duration_ticks:7999}]]);
 assert.notEqual(mediaDropPreview(doc,short,a,track,0,1,0,false).error,'');
 assert.throws(()=>editDoc(doc,short,{kind:'insert',id:c,assetId:a,trackId:b,start:0}));
});
