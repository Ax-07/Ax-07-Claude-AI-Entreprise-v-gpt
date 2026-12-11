import test from 'node:test';
import assert from 'node:assert/strict';
import {parseProject,parseDoc,parseAsset,changedDoc,uploadValid,montageHref,MAX_UPLOAD} from '../src/features/studio/model.ts';
import {execute,upload,getProjects,getNativeLaunch,launchNative,getNativeMonitor,openNativeMonitor,seekNativeMonitor,closeNativeMonitor,getNativeFrame,nativeFrameRGBA,sampleNativeFrame,getNativePCM} from '../src/api/studio.ts';
import {ApiError} from '../src/api/agents.ts';
import {UncertainWriteError} from '../src/api/owner-write.ts';
const id='a'.repeat(32),aid='b'.repeat(32),stamp='2026-12-08T10:00:00Z';
const d={schema_version:2,name:'Fixture',archived:false,settings:{width:1920,height:1080,fps_num:30,fps_den:1},asset_ids:[aid],tracks:[{id:'c'.repeat(32),type:'video',name:'Vidéo',locked:false,muted:false,hidden:false,clips:[{id:'d'.repeat(32),asset_id:aid,start:0,source_in:0,duration:240000,effects:{scale:110}}]}]};
const p={id,revision:4,document:d,can_undo:true,can_redo:false,updated:stamp};
const a={id:aid,sha256:'f'.repeat(64),filename:'fixture.wav',size:1,kind:'audio',duration_ticks:240000,width:null,height:null,codec:'pcm_s16le',created:stamp,license:{status:'unknown',holder:'',reference:'',notes:''}};
const res=(v,status=200)=>new Response(JSON.stringify(v),{status});
test('projet v2 : préserver la totalité des pistes et effets lors du renommage',()=>{
 assert.ok(parseProject(p));assert.equal(parseDoc({...d,settings:{...d.settings,width:1919}}),null);
 assert.equal(parseDoc({...d,tracks:[{...d.tracks[0],clips:[{...d.tracks[0].clips[0],asset_id:id}]}]}),null);
 const n=changedDoc({kind:'rename',base:p,name:' Nouveau '});assert.deepEqual(n,{...d,name:'Nouveau'});assert.equal(d.name,'Fixture');
 assert.equal(montageHref(id),'/studio/montage.html?project='+id);assert.throws(()=>montageHref('../'));
});
test('projet : sauvegarde CAS et document exact, conflit non rejoué',async()=>{
 const c={kind:'archive',base:p};let calls=0;
 const next=await execute(c,{fetcher:async(url,o)=>{calls++;assert.equal(url,'/api/studio-edit/projects/'+id+'/save');assert.equal(o.headers['X-AI-Studio'],'1');assert.equal(o.credentials,'same-origin');assert.deepEqual(JSON.parse(o.body),{expected_revision:4,document:{...d,archived:true}});return res({...p,revision:5,document:{...d,archived:true}});}});assert.equal(next.revision,5);assert.equal(calls,1);
 calls=0;await assert.rejects(execute(c,{fetcher:async()=>{calls++;return res({},409);}}),ApiError);assert.equal(calls,1);
 await assert.rejects(execute(c,{fetcher:async()=>res({...p,revision:5})}),UncertainWriteError);
});
test('création : format natif, duplication et contrôle historique',async()=>{
 const newDoc={schema_version:1,name:'Short',archived:false,settings:{width:1080,height:1920,fps_num:30,fps_den:1},asset_ids:[],tracks:[]};
 const r=await execute({kind:'create',name:'Short',preset:'9:16'},{fetcher:async(url,o)=>{assert.equal(url,'/api/studio-edit/projects');assert.deepEqual(JSON.parse(o.body),{name:'Short',preset:'9:16'});return res({...p,revision:1,document:newDoc},201);}});assert.equal(r.document.name,'Short');
 const copy=await execute({kind:'duplicate',base:p,name:'Copie'},{fetcher:async()=>res({...p,id:aid,revision:1,document:{...d,name:'Copie'}})});assert.equal(copy.id,aid);
 await assert.rejects(execute({kind:'redo',base:p},{fetcher:async()=>{throw Error('interdit');}}),ApiError);
 await assert.rejects(execute({kind:'restore',base:p,revision:5},{fetcher:async()=>{throw Error('interdit');}}),ApiError);
});
test('médiathèque : import binaire borné, aucune licence implicite',async()=>{
 assert.ok(parseAsset(a));assert.equal(parseAsset({...a,license:{...a.license,status:'approved'}}),null);
 for(const f of [{name:'../x.wav',size:1},{name:'x.exe',size:1},{name:'x.wav',size:MAX_UPLOAD+1}])assert.equal(uploadValid(f),false);
 const f=new File(['x'],'fixture.wav');let calls=0;
 assert.equal((await upload(f,{fetcher:async(url,o)=>{calls++;assert.equal(url,'/api/studio-edit/assets/upload?name=fixture.wav');assert.equal(o.body,f);assert.equal(o.headers['Content-Type'],'application/octet-stream');assert.equal(o.headers['X-AI-Studio'],'1');return res(a);}})).license.status,'unknown');assert.equal(calls,1);
 await assert.rejects(upload(f,{fetcher:async()=>res({},408)}),UncertainWriteError);
 await assert.rejects(getProjects({fetcher:async()=>res({},401)}),ApiError);
});

test('lancement natif opt-in : confirmation, contrat exact et absence de relance',async()=>{
 assert.deepEqual(await getNativeLaunch({fetcher:async(url,o)=>{assert.equal(url,'/api/studio-edit/native-launch');assert.equal(o.method,'GET');return res({schema:1,enabled:true,busy:false});}}),{schema:1,enabled:true,busy:false});
 await assert.rejects(launchNative(p,false,{fetcher:async()=>{throw Error('appel interdit');}}),ApiError);
 let calls=0;
 const reply={schema:1,id,revision:4,status:'started'};
 const result=await launchNative(p,true,{fetcher:async(url,o)=>{calls++;assert.equal(url,'/api/studio-edit/native-launch');assert.equal(o.credentials,'same-origin');assert.equal(o.headers['X-AI-Studio'],'1');assert.deepEqual(JSON.parse(o.body),{id,expected_revision:4,confirm:true});return res(reply,202);}});
 assert.deepEqual(result,{id,revision:4,status:'started'});assert.equal(calls,1);
 await assert.rejects(launchNative(p,true,{fetcher:async()=>res({...reply,token:'secret'},202)}),UncertainWriteError);
 await assert.rejects(launchNative(p,true,{fetcher:async()=>res({...reply,revision:5},202)}),UncertainWriteError);
});

test('moniteur MLT : session révisionnée, positions bornées, pas de chemin ni secret',async()=>{
 const sid='e'.repeat(32),layout={width:960,height:540,fps_num:30,fps_den:1,total:30};
 const s={id:sid,project_id:id,revision:4,state:'ready',message:'',layout,target:null,delivered:null,frame_serial:null,active:true,blocked:false};
 const r={schema:1,enabled:true,busy:true,session:s};
 assert.deepEqual(await getNativeMonitor({fetcher:async(url,o)=>{assert.equal(url,'/api/studio-edit/native-monitor');assert.equal(o.method,'GET');return res(r);}}),r);
 await assert.rejects(getNativeMonitor({fetcher:async()=>res({...r,session:{...s,delivered:30}})}),ApiError);
 let calls=0;
 const io={fetcher:async(url,o)=>{calls++;assert.equal(url,'/api/studio-edit/native-monitor/open');assert.equal(o.headers['X-AI-Studio'],'1');assert.deepEqual(JSON.parse(o.body),{project_id:id,expected_revision:4,confirm:true});return res(r,202);}};
 assert.throws(()=>openNativeMonitor(p,false,io),ApiError);
 assert.deepEqual(await openNativeMonitor(p,true,io),r);assert.equal(calls,1);
 assert.throws(()=>seekNativeMonitor(s,30,io),ApiError);
 const sought={...r,session:{...s,target:12}};
 assert.deepEqual(await seekNativeMonitor(s,12,{fetcher:async(url,o)=>{assert.equal(url,'/api/studio-edit/native-monitor/'+sid+'/seek');assert.deepEqual(JSON.parse(o.body),{position:12});return res(sought,202);}}),sought);
 await assert.rejects(seekNativeMonitor(s,12,{fetcher:async()=>res({...sought,session:{...sought.session,revision:5}},202)}),UncertainWriteError);
 const stopped={...r,session:{...s,state:'stopping'}};
 assert.deepEqual(await closeNativeMonitor(s,{fetcher:async(url,o)=>{assert.equal(url,'/api/studio-edit/native-monitor/'+sid+'/close');assert.deepEqual(JSON.parse(o.body),{});return res(stopped,202);}}),stopped);
});

test('image RGB native : identité, taille et conversion exacte, sans cache',async()=>{
 const s={id:'e'.repeat(32),project_id:id,revision:4,state:'ready',message:'',layout:{width:2,height:1,fps_num:30,fps_den:1,total:30},target:12,delivered:12,frame_serial:7,active:true,blocked:false};
 const rgb=new Uint8Array([255,0,0,0,128,255]);
 const headers={'Content-Type':'application/octet-stream','Content-Length':'6','X-Studio-Session':s.id,'X-Studio-Project':id,'X-Studio-Revision':'4','X-Studio-Serial':'7','X-Studio-Position':'12','X-Studio-Width':'2','X-Studio-Height':'1'};
 const frame=await getNativeFrame(s,{fetcher:async(url,o)=>{assert.equal(url,'/api/studio-edit/native-monitor/'+s.id+'/frame/7');assert.equal(o.cache,'no-store');assert.equal(o.credentials,'same-origin');assert.equal(o.redirect,'error');return new Response(rgb,{headers});}});
 assert.deepEqual(frame,{width:2,height:1,rgb});
 assert.deepEqual(Array.from(nativeFrameRGBA(frame)),[255,0,0,255,0,128,255,255]);
 for(const bad of [{...headers,'X-Studio-Serial':'6'},{...headers,'X-Studio-Revision':'5'},{...headers,'X-Studio-Position':'13'},{...headers,'Content-Length':'7'},{...headers,'Content-Encoding':'gzip'}]){
  await assert.rejects(getNativeFrame(s,{fetcher:async()=>new Response(rgb,{headers:bad})}),ApiError);
 }
 for(const bytes of [rgb.slice(0,5),new Uint8Array(7)])await assert.rejects(getNativeFrame(s,{fetcher:async()=>new Response(bytes,{headers})}),ApiError);
 await assert.rejects(getNativeFrame({...s,state:'stale'},{fetcher:async()=>{throw Error('appel interdit');}}),ApiError);
});

test('lecture MLT : requête binaire unique, position et révision contrôlées',async()=>{
 const s={id:'e'.repeat(32),project_id:id,revision:4,state:'ready',message:'',layout:{width:2,height:1,fps_num:30,fps_den:1,total:30},target:null,delivered:null,frame_serial:null,active:true,blocked:false};
 const rgb=new Uint8Array([255,0,0,0,128,255]),headers={'Content-Type':'application/octet-stream','Content-Length':'6','X-Studio-Session':s.id,'X-Studio-Project':id,'X-Studio-Revision':'4','X-Studio-Serial':'8','X-Studio-Position':'12','X-Studio-Width':'2','X-Studio-Height':'1'};
 let calls=0;
 const frame=await sampleNativeFrame(s,12,{fetcher:async(url,o)=>{calls++;assert.equal(url,'/api/studio-edit/native-monitor/'+s.id+'/sample');assert.equal(o.method,'POST');assert.equal(o.headers['X-AI-Studio'],'1');assert.equal(o.credentials,'same-origin');assert.equal(o.cache,'no-store');assert.deepEqual(JSON.parse(o.body),{position:12,expected_revision:4});return new Response(rgb,{headers});}});
 assert.equal(calls,1);assert.deepEqual(frame,{width:2,height:1,rgb});
 for(const bad of [{...headers,'X-Studio-Serial':'0'},{...headers,'X-Studio-Serial':'9999999999999999'},{...headers,'X-Studio-Position':'11'},{...headers,'X-Studio-Revision':'5'}]){
  await assert.rejects(sampleNativeFrame(s,12,{fetcher:async()=>new Response(rgb,{headers:bad})}),ApiError);
 }
 await assert.rejects(sampleNativeFrame(s,30,{fetcher:async()=>{throw Error('appel interdit');}}),ApiError);
 await assert.rejects(sampleNativeFrame(s,12,{fetcher:async()=>res({},409)}),ApiError);
});

test('mesures mémoire optionnelles, réutilisation du tampon RGBA',async()=>{
 const s={id:'e'.repeat(32),project_id:id,revision:4,state:'ready',message:'',layout:{width:2,height:1,fps_num:30,fps_den:1,total:30},target:null,delivered:null,frame_serial:null,active:true,blocked:false};
 const rgb=new Uint8Array([255,0,0,0,128,255]),headers={'Content-Type':'application/octet-stream','Content-Length':'6','X-Studio-Session':s.id,'X-Studio-Project':id,'X-Studio-Revision':'4','X-Studio-Serial':'8','X-Studio-Position':'12','X-Studio-Width':'2','X-Studio-Height':'1','X-Studio-Decode-Us':'1200','X-Studio-IPC-Us':'300','X-Studio-Server-Us':'2500'};
 const frame=await sampleNativeFrame(s,12,{fetcher:async()=>new Response(rgb,{headers})});
 assert.deepEqual(frame.timing,{decodeUs:1200,ipcUs:300,serverUs:2500});
 const reusable=new Uint8ClampedArray(8);
 assert.equal(nativeFrameRGBA(frame,reusable),reusable);
 assert.deepEqual(Array.from(reusable),[255,0,0,255,0,128,255,255]);
 assert.throws(()=>nativeFrameRGBA(frame,new Uint8ClampedArray(4)),ApiError);
 for(const bad of [{...headers,'X-Studio-Server-Us':'1499'},{...headers,'X-Studio-IPC-Us':'-1'},{...headers,'X-Studio-Decode-Us':'NaN'}]){
  await assert.rejects(sampleNativeFrame(s,12,{fetcher:async()=>new Response(rgb,{headers:bad})}),ApiError);
 }
});

test('mixage PCM : contrat session, taille exacte, silence explicite',async()=>{
 const s={id:'e'.repeat(32),project_id:id,revision:4,state:'ready',message:'',layout:{width:2,height:1,fps_num:30,fps_den:1,total:1},target:null,delivered:null,frame_serial:null,active:true,blocked:false};
 const pcm=new Uint8Array(6400);pcm[0]=255;
 const headers={'Content-Type':'application/octet-stream','Content-Length':'6400','X-Studio-Session':s.id,'X-Studio-Project':id,'X-Studio-Revision':'4','X-Studio-Samples':'1600','X-Studio-Rate':'48000','X-Studio-Channels':'2','X-Studio-PCM':'s16le'};
 assert.deepEqual(await getNativePCM(s,{fetcher:async(url,o)=>{assert.equal(url,'/api/studio-edit/native-monitor/'+s.id+'/audio/4');assert.equal(o.cache,'no-store');assert.equal(o.redirect,'error');assert.equal(o.credentials,'same-origin');return new Response(pcm,{headers});}}),{samples:1600,pcm});
 assert.deepEqual(await getNativePCM(s,{fetcher:async()=>new Response(new Uint8Array(0),{headers:{...headers,'Content-Length':'0','X-Studio-Samples':'0'}})}),{samples:0,pcm:new Uint8Array(0)});
 for(const bad of [{...headers,'X-Studio-Revision':'5'},{...headers,'X-Studio-Samples':'14400001'},{...headers,'X-Studio-Channels':'1'},{...headers,'X-Studio-Rate':'44100'},{...headers,'Content-Length':'6399'}]){
  await assert.rejects(getNativePCM(s,{fetcher:async()=>new Response(pcm,{headers:bad})}),ApiError);
 }
 for(const raw of [pcm.slice(0,-1),new Uint8Array(6401)])await assert.rejects(getNativePCM(s,{fetcher:async()=>new Response(raw,{headers})}),ApiError);
 await assert.rejects(getNativePCM({...s,state:'stale'},{fetcher:async()=>{throw Error('appel interdit');}}),ApiError);
});
