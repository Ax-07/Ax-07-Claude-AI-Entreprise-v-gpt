import test from 'node:test';
import assert from 'node:assert/strict';
import {parseIntegrations,parseMaintenance,parseVoiceCount,integrationSummary} from '../src/features/system/model.ts';
import {getIntegrations,getMaintenance,checkElevenLabs} from '../src/api/system.ts';
import {integrationsOptions,maintenanceOptions,voiceCheckOptions} from '../src/features/system/queries.ts';
import {ApiError} from '../src/api/agents.ts';
const services=[{name:'ElevenLabs',id:'elevenlabs',ok:true,default:true,detail:'Voix',channels:2,missing_voices:1,api_key:'fixture-secret'},{name:'Stripe',ok:false,detail:'Paiements'}];
const maintenance={engine:{running:false,last_cycle_at:null,last_budget_event:null},backups:[{name:'fixture',size:1024,complete:true,path:'/private/fixture'}],last_backup_day:null,backup_enabled:true,stripe_error:false,inbox_error:true};
const voices=[{id:'fixture',name:'Voix fictive',french:true,info:''}];
const res=(v,status=200)=>new Response(JSON.stringify(v),{status});
test('intégrations : projection, état configuré distinct de santé, compteurs',()=>{
  const rows=parseIntegrations(services);assert.deepEqual(integrationSummary(rows),{total:2,configured:1,missing:1});assert.equal(rows[0].api_key,undefined);assert.equal(rows[0].missingVoices,1);assert.equal(parseIntegrations([{...services[0],missing_voices:3}]),null);assert.equal(parseIntegrations([services[0],services[0]]),null);
});
test('maintenance : projection du manifeste sans chemins et limites',()=>{
  const d=parseMaintenance(maintenance);assert.equal(d.backups[0].path,undefined);assert.equal(d.backups[0].complete,true);assert.equal(d.engine.running,false);assert.equal(parseMaintenance({...maintenance,backup_enabled:'true'}),null);assert.equal(parseMaintenance({...maintenance,backups:Array.from({length:31},(_,i)=>({...maintenance.backups[0],name:String(i)}))}),null);
});
test('lecture locale : GET, signal et absence de diagnostic vocal implicite',async()=>{
  const signal=new AbortController().signal;let n=0;
  const fetcher=async(url,opts)=>{n++;assert.equal(opts.method,'GET');assert.equal(opts.credentials,'same-origin');assert.equal(opts.cache,'no-store');assert.equal(opts.signal,signal);assert.equal(opts.redirect,'error');assert.ok(['/api/integrations','/api/maintenance'].includes(url));return res(url==='/api/integrations'?services:maintenance);};
  assert.equal((await getIntegrations({fetcher,signal})).length,2);assert.equal((await getMaintenance({fetcher,signal})).backups.length,1);assert.equal(n,2);
  await assert.rejects(getIntegrations({fetcher:async()=>res({},401)}),ApiError);
  for(const o of [integrationsOptions(),maintenanceOptions()]){assert.equal(o.retry,false);assert.equal(o.gcTime,0);assert.equal(o.refetchInterval,false);}
});
test('test ElevenLabs explicite : lecture seule et aucun rejeu, résultat réduit au nombre',async()=>{
  let n=0;assert.equal(await checkElevenLabs({fetcher:async(url,opts)=>{n++;assert.equal(url,'/api/video/voices?provider=elevenlabs');assert.equal(opts.method,'GET');assert.equal(opts.body,undefined);return res(voices);}}),1);assert.equal(n,1);
  assert.equal(parseVoiceCount([]),0);assert.equal(parseVoiceCount([voices[0],voices[0]]),null);await assert.rejects(checkElevenLabs({fetcher:async()=>res({},502)}),ApiError);
  const opts=voiceCheckOptions();assert.equal(opts.retry,false);assert.equal(opts.networkMode,'always');assert.equal(opts.gcTime,0);
});
