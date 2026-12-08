import test from 'node:test';
import assert from 'node:assert/strict';
import {safePath,textual,downloadable,downloadHref,parseDocuments,parsePreview,parseLibrary,parseLibraryDetail} from '../src/features/documents/model.ts';
import {defaultFilters,journalPath,missionFilter,parsePage} from '../src/features/journal/model.ts';
import {getDocuments,getPreview,getLibrary,getLibraryDetail,getJournal} from '../src/api/knowledge.ts';
import {ApiError} from '../src/api/agents.ts';
const path='rapports/été & bilan.html',file={path,size:12,modified:'2026-12-08T10:00:00Z'},res=(v,status=200)=>new Response(JSON.stringify(v),{status});
const entry={id:1,kind:'search',key:'boulangerie',agent:'recherche',task_id:null,created_at:file.modified,size:12};
const event={id:100,ts:file.modified,agent:'atelier',kind:'file',message:'<script>fixture</script>',task_id:1,importance:'important',mission:{kind:'objectif',id:2,label:'Mission #2'}};
test('documents : chemins relatifs, encodage, limite et aperçu texte',()=>{
  assert.equal(safePath(path),true);assert.equal(textual(path),true);
  for(const p of ['../secret','/absolute','C:/secret','folder\\secret','folder/../secret','folder//file',' a ','a\x00b'])assert.equal(safePath(p),false);
  assert.equal(new URL(downloadHref(path),'http://localhost').searchParams.get('path'),path);
  assert.equal(downloadable({...file,size:50*1024*1024+1}),false);
  assert.equal(parseDocuments([file,file]),null);
  assert.equal(parsePreview({path,content:'<script>fixture</script>',truncated:false},path).content,'<script>fixture</script>');
  assert.equal(parsePreview({path:'other',content:'x',truncated:false},path),null);
});
test('bibliothèque : limites, identité et préfixe de recherche',()=>{
  assert.equal(parseLibrary({total:1,searches:1,items:[entry]}).items[0].key,'boulangerie');
  assert.equal(parseLibrary({total:1,searches:2,items:[entry]}),null);
  assert.equal(parseLibraryDetail({...entry,key:'FR|boulangerie',content:'Fixture'},1).key,'boulangerie');
  assert.equal(parseLibraryDetail({...entry,content:'Fixture'},2),null);
});
test('clients connaissances : GET uniquement, encodage et absence de requête interdite',async()=>{
  let n=0;
  const get=async(url,opts)=>{n++;assert.equal(opts.method,'GET');assert.equal(opts.credentials,'same-origin');assert.equal(opts.cache,'no-store');assert.equal(opts.redirect,'error');if(url==='/api/files')return res([file]);if(url.startsWith('/api/file?')){assert.equal(new URL(url,'http://localhost').searchParams.get('path'),path);return res({path,content:'Fixture',truncated:false});}return res({total:1,searches:1,items:[entry]});};
  assert.equal((await getDocuments({fetcher:get})).length,1);assert.equal((await getPreview(path,{fetcher:get})).content,'Fixture');assert.equal((await getLibrary('a&b',{fetcher:get})).total,1);
  await assert.rejects(getPreview('../secret.txt',{fetcher:get}),ApiError);await assert.rejects(getPreview('file.pdf',{fetcher:get}),ApiError);assert.equal(n,3);
  await assert.rejects(getLibraryDetail(0,{fetcher:get}),ApiError);
  await assert.rejects(getDocuments({fetcher:async()=>res({},401)}),ApiError);
});
test('journal : curseur exclusif, filtres exacts et ordre décroissant',()=>{
  assert.equal(missionFilter('objectif','002'),'objectif:2');assert.throws(()=>missionFilter('commande','9007199254740992'));
  const f={...defaultFilters,agent:'atelier',mission:'objectif:2'};
  const url=new URL(journalPath(f,101),'http://localhost');assert.equal(url.searchParams.get('before'),'101');assert.equal(url.searchParams.get('mission'),'objectif:2');
  assert.equal(parsePage({items:[event],next_before:null},101,f).items[0].message,event.message);
  assert.equal(parsePage({items:[event],next_before:null},100,f),null);
  assert.equal(parsePage({items:[event,{...event,id:101}],next_before:null},0,f),null);
  assert.equal(parsePage({items:[event],next_before:100},0,f),null);
  assert.equal(parsePage({items:[{...event,mission:{...event.mission,id:20}}],next_before:null},0,f),null);
  const items=Array.from({length:50},(_,i)=>({...event,id:100-i}));assert.equal(parsePage({items,next_before:51},0,f).next_before,51);
});
test('journal : URL serveur, signal et réponse incorrecte',async()=>{
  const signal=new AbortController().signal;
  assert.equal((await getJournal(defaultFilters,0,{signal,fetcher:async(url,opts)=>{assert.match(url,/journal=1/);assert.equal(opts.method,'GET');assert.equal(opts.signal,signal);return res({items:[event],next_before:null});}})).items.length,1);
  await assert.rejects(getJournal(defaultFilters,0,{fetcher:async()=>res({items:[{...event,importance:'technical'}],next_before:null})}),ApiError);
});
