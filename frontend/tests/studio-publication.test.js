import test from 'node:test';
import assert from 'node:assert/strict';
import {canPropose,preparePublication,parsePublications,parseReceipt,publicationUrl} from '../src/features/studio/publication.ts';
import {getPublications,proposePublication} from '../src/api/publication.ts';
import {UncertainWriteError} from '../src/api/owner-write.ts';
const id='a'.repeat(32),pid='b'.repeat(32),job={id,project_id:pid,revision:2,profile:'draft',status:'succeeded',progress:100,created:'2026-12-09',started:null,finished:'2026-12-09',error:null,result:{filename:id+'/result.mp4',size:100,sha256:'f'.repeat(64),duration:1,width:480,height:852,fps_num:30,fps_den:1}};
const channels=[{id:'promo-fr'}],draft={channel:'promo-fr',title:' Mon teaser ',description:' Présentation ',tags:'studio, vidéo\n test',privacy:'private'};
const row={video_id:2,status:'proposed',approval_id:3,url:null};
const res=(x,status=200)=>new Response(JSON.stringify(x),{status});
test('métadonnées et export figé, refus des entrées invalides',()=>{
 const body=preparePublication(job,draft,channels,undefined);assert.deepEqual(body,{action:'propose',export_id:id,channel:'promo-fr',title:'Mon teaser',description:'Présentation',tags:['studio','vidéo','test'],privacy:'private',confirm:true});
 for(const d of [{title:''},{title:'<x>'},{description:'a'.repeat(4501)},{tags:'x,'.repeat(30)+'x'},{channel:'absent'},{privacy:'secret'}])assert.throws(()=>preparePublication(job,{...draft,...d},channels,undefined));
 assert.equal(canPropose(job,row),false);assert.equal(canPropose(job,{...row,status:'published'}),false);assert.equal(canPropose(job,{...row,status:'failed'}),false);assert.equal(canPropose(job,{...row,status:'rejected'}),true);assert.equal(canPropose({...job,status:'queued'},undefined),false);
});
test('registre strict, identifiants bornés et URL sûre',()=>{
 assert.deepEqual(parsePublications({[id]:row},[id]),{[id]:row});assert.equal(parsePublications({[pid]:row},[id]),null);assert.equal(parsePublications({[id]:{...row,approval_id:null}},[id]),null);assert.equal(parsePublications([],[]),null);
 assert.equal(parseReceipt({approval_id:3,video_id:2,status:'published'}),null);
 assert.equal(publicationUrl({...row,status:'published',url:'https://youtube.com/watch?v=abcdefghijk'}),'https://youtube.com/watch?v=abcdefghijk');assert.equal(publicationUrl({...row,status:'published',url:'https://youtube.com.evil.example/watch?v=abcdefghijk'}),null);
});
test('lecture POST authentifiée et proposition sans envoi externe',async()=>{
 const fetcher=async(url,o)=>{assert.equal(url,'/api/studio/publication');assert.equal(o.method,'POST');assert.equal(o.credentials,'same-origin');assert.equal(o.headers['X-AI-Studio'],'1');assert.equal(o.redirect,'error');const b=JSON.parse(o.body);if(b.action==='status'){assert.deepEqual(b,{action:'status',exports:[id]});return res({[id]:row});}assert.equal(b.confirm,true);assert.equal(b.export_id,id);assert.equal(b.file,undefined);return res({approval_id:3,video_id:2,status:'proposed'});};
 assert.deepEqual(await getPublications([id],{fetcher}),{[id]:row});assert.equal((await proposePublication(job,draft,channels,undefined,{fetcher})).approval_id,3);
});
test('aucune répétition automatique après réponse ambiguë',async()=>{
 let calls=0;await assert.rejects(proposePublication(job,draft,channels,undefined,{fetcher:async()=>{calls++;return res({},500);}}),UncertainWriteError);assert.equal(calls,1);
 await assert.rejects(proposePublication(job,draft,channels,undefined,{fetcher:async()=>res({ok:true})}),UncertainWriteError);
 await assert.rejects(proposePublication(job,draft,channels,row,{fetcher:async()=>{throw Error('interdit');}}),/demande existante/);
});
