import test from 'node:test';
import assert from 'node:assert/strict';
import {parseSettings,parseVoices,prepareSave,prepareSample,draftOf,samplePath} from '../src/features/studio/voices.ts';
import {executeVoice,getVoices,SampleUncertainError} from '../src/api/voices.ts';
import {ApiError} from '../src/api/agents.ts';
const base={id:'test-fr',name:'Fixture',language:'fr',format:'short',active:false,cadence_per_week:2,tts_provider:'openai',voice:'marin'};
const raw={default_provider:'elevenlabs',keys:{openai:true,elevenlabs:true,youtube:false},tools:{ffmpeg:true,ffprobe:true,font:true},channels:[base],openai_voices:['marin','cedar'],videos:{},medias:{}};
const s=parseSettings(raw),res=(v,status=200)=>new Response(JSON.stringify(v),{status});
test('projection des réglages sans secret et catalogue borné',()=>{
 assert.ok(s);assert.equal(parseSettings({...raw,secret:'ignored'}).secret,undefined);assert.equal(parseSettings({...raw,channels:[base,base]}),null);
 assert.equal(parseVoices([{id:'fr1',name:'Fixture',french:true,info:'fr',key:'ignored'}])[0].key,undefined);assert.equal(parseVoices([{id:'../secret',name:'Fixture',french:true,info:''}]),null);
});
test('préparation partielle : changement de fournisseur et cadence',()=>{
 const i=prepareSave(base,{...draftOf(base),tts_provider:'elevenlabs',voice:'fr1',cadence_per_week:'3,5'},s);
 assert.deepEqual(i.changes,{tts_provider:'elevenlabs',voice:'fr1',cadence_per_week:3.5});
 for(const d of [{voice:'../secret'},{tts_provider:'elevenlabs',voice:'marin'},{tts_provider:'openai',voice:'unknown'},{cadence_per_week:'15'}])assert.throws(()=>prepareSave(base,{...draftOf(base),...d},s));
 assert.throws(()=>prepareSave(base,draftOf(base),s));
});
test('lecture fraîche et sauvegarde native limitée aux quatre champs',async()=>{
 const i=prepareSave(base,{...draftOf(base),active:true},s);let n=0;
 const r=await executeVoice(i,{fetcher:async(url,o)=>{n++;assert.equal(o.credentials,'same-origin');if(n===1){assert.equal(url,'/api/video/settings');return res(raw);}if(n===2){assert.equal(url,'/api/video/channel/test-fr');assert.equal(o.headers['X-AI-Studio'],'1');assert.deepEqual(JSON.parse(o.body),{active:true});return res({ok:true});}return res({...raw,channels:[i.expected]});}});
 assert.equal(r.kind,'save');assert.equal(n,3);
 n=0;await assert.rejects(executeVoice(i,{fetcher:async()=>{n++;return res({...raw,channels:[{...base,active:true}]});}}),ApiError);assert.equal(n,1);
});
test('catalogue seulement sur demande et essai borné à la phrase native',async()=>{
 const voices=await getVoices('elevenlabs',{fetcher:async(url,o)=>{assert.equal(url,'/api/video/voices?provider=elevenlabs');assert.equal(o.method,'GET');return res([{id:'fr1',name:'Fixture',french:true,info:''}]);}});assert.equal(voices.length,1);
 const i=prepareSample(base,'elevenlabs','fr1',s);let n=0;
 const r=await executeVoice(i,{fetcher:async(url,o)=>{if(++n===1)return res(raw);assert.equal(url,'/api/video/sample');assert.equal(o.headers['X-AI-Studio'],'1');assert.deepEqual(JSON.parse(o.body),{channel:'test-fr',provider:'elevenlabs',voice:'fr1'});return res({ok:true,url:'/api/video/sample/elevenlabs-fr1.mp3'});}});
 assert.equal(r.url,samplePath('elevenlabs','fr1'));assert.equal(n,2);assert.throws(()=>prepareSample(base,'elevenlabs','fr1',{...s,keys:{...s.keys,elevenlabs:false}}));
});
test('essai : même HTTP 400 ambigu, aucun renvoi et URL fermée',async()=>{
 const i=prepareSample(base,'openai','marin',s);let n=0;
 await assert.rejects(executeVoice(i,{fetcher:async()=>++n===1?res(raw):res({error:'issue incertaine'},400)}),SampleUncertainError);assert.equal(n,2);
 n=0;await assert.rejects(executeVoice(i,{fetcher:async()=>++n===1?res(raw):res({ok:true,url:'/api/file?path=secret'})}),SampleUncertainError);assert.equal(n,2);
});
