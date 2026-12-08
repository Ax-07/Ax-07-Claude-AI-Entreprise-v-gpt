import test from 'node:test';
import assert from 'node:assert/strict';
import {resolution,preflight,parseJob,parseJobs,downloadHref,cancellable} from '../src/features/studio/exports.ts';
import {getExports,enqueueExport,cancelExport} from '../src/api/studio.ts';
import {ApiError} from '../src/api/agents.ts';
import {UncertainWriteError} from '../src/api/owner-write.ts';
const id=s=>s.repeat(32),pid=id('a'),jid=id('b'),aid=id('c'),stamp='2026-12-09';
const asset={id:aid,kind:'audio',size:1024,duration_ticks:240000},assets=new Map([[aid,asset]]);
const doc={schema_version:1,name:'Fixture',archived:false,settings:{width:1080,height:1920,fps_num:30,fps_den:1},asset_ids:[aid],tracks:[{id:id('d'),type:'audio',name:'Audio',locked:false,muted:false,hidden:false,clips:[{id:id('e'),asset_id:aid,start:0,source_in:0,duration:240000}]}]};
const p={id:pid,revision:1,document:doc,can_undo:false,can_redo:false,updated:stamp};
const job={id:jid,project_id:pid,revision:1,profile:'draft',status:'queued',progress:0,created:stamp,started:null,finished:null,error:null,result:null};
const result={filename:jid+'/result.mp4',size:100,sha256:'f'.repeat(64),duration:1,width:480,height:852,fps_num:30,fps_den:1};
const done={...job,status:'succeeded',progress:100,result,finished:stamp};
const res=(x,status=200)=>new Response(JSON.stringify(x),{status});
test('profils sans agrandissement et limites E1',()=>{
 assert.deepEqual(resolution(doc,'draft'),{width:480,height:852,fps_num:30,fps_den:1});
 assert.equal(resolution(doc,'uhd').height,1920);assert.deepEqual(preflight(doc,assets),{end:240000,count:1,bytes:1024,errors:[]});
 assert.ok(preflight({...doc,archived:true},assets).errors.length);assert.ok(preflight({...doc,tracks:[{...doc.tracks[0],muted:true}]},assets).errors.length);
 assert.ok(preflight(doc,new Map()).errors.length);
});
test('contrats export et lien de téléchargement fermé',()=>{
 assert.ok(parseJob(job));assert.ok(parseJob(done));assert.equal(parseJob({...done,result:{...result,filename:'../secret'}}),null);
 assert.equal(parseJob({...job,progress:100}),null);assert.equal(parseJobs([job,job],pid),null);assert.equal(parseJobs([job],aid),null);
 assert.equal(downloadHref(done),'/api/studio-edit/exports/'+jid+'/download');assert.throws(()=>downloadHref(job));
});
test('mise en file : CAS et profil, sans exécution HTTP',async()=>{
 let n=0;assert.equal((await enqueueExport(p,'draft',assets,{fetcher:async(url,o)=>{n++;assert.equal(url,'/api/studio-edit/exports');assert.equal(o.method,'POST');assert.equal(o.headers['X-AI-Studio'],'1');assert.deepEqual(JSON.parse(o.body),{project_id:pid,expected_revision:1,profile:'draft'});return res(job,201);}})).status,'queued');assert.equal(n,1);
 await assert.rejects(enqueueExport(p,'invalid',assets,{fetcher:async()=>{throw Error('interdit');}}),ApiError);
 await assert.rejects(enqueueExport(p,'draft',assets,{fetcher:async()=>res({},500)}),UncertainWriteError);
});
test('annulation : réponse autoritaire même si course avec fin du rendu',async()=>{
 assert.ok(cancellable(job));assert.equal(cancellable(done),false);
 assert.equal((await cancelExport(job,{fetcher:async(url,o)=>{assert.equal(url,'/api/studio-edit/exports/'+jid+'/cancel');assert.deepEqual(JSON.parse(o.body),{});return res(done);}})).status,'succeeded');
 await assert.rejects(cancelExport(done,{fetcher:async()=>{throw Error('interdit');}}),ApiError);
 assert.equal((await getExports(pid,{fetcher:async(url,o)=>{assert.equal(url,'/api/studio-edit/exports?project='+pid);assert.equal(o.method,'GET');return res([job]);}})).length,1);
});
