import test from 'node:test';
import assert from 'node:assert/strict';
import {parseProfile,parseRules,parseEngine,prepareLegal,toDraft} from '../src/features/settings/model.ts';
import {getProfile,executeSettings} from '../src/api/settings.ts';
import {settingsMutationOptions} from '../src/features/settings/queries.ts';
import {ApiError} from '../src/api/agents.ts';
import {UncertainWriteError} from '../src/api/owner-write.ts';
const legal={name:'Fixture',trade_name:'',siret:'123456789',address:'Fixture',email:'fixture@example.invalid',phone:'',vat_exempt:true,vat_mention:'Fixture',vat_number:'',vat_rate_bps:2000,clientele:'pro',payment_days:30,quote_validity_days:30,late_penalty:'Fixture',discount:'néant',mediator:'',mediator_url:'',insurance:'',cgv_url:''};
const raw={legal,ready:true,missing:[],clienteles:['pro','particuliers','mixte'],default_vat_mention:'Fixture'};
const p=parseProfile(raw),rule={id:1,agent:'pdg',rule:'Fixture',reason:null,created_at:'2026-12-08T10:00:00Z'};
const res=(v,status=200)=>new Response(JSON.stringify(v),{status});
test('projection des paramètres : profil, moteur et consignes',()=>{
  assert.equal(parseProfile({...raw,legal:{...legal,secret:'ignored'}}).legal.secret,undefined);
  assert.equal(parseProfile({...raw,ready:false}),null);assert.equal(parseRules([rule,rule]),null);
  const e=parseEngine({provider:'fixture',models:{default:'fixture'},budget:{day_limit:5,month_limit:50,searches_limit:20},secret:'ignored'});assert.equal(e.secret,undefined);assert.equal(e.searches_limit,20);
});
test('profil : champs partiels, normalisation et bornes natives',()=>{
  const draft=toDraft(p.legal),i=prepareLegal(p,{...draft,vat_rate_bps:'5,50',siret:'123 456 789',name:' Nouveau '});
  assert.deepEqual(i.changes,{name:'Nouveau',vat_rate_bps:550});assert.equal(i.expected.siret,'123456789');
  for(const d of [{payment_days:'61'},{quote_validity_days:'366'},{vat_rate_bps:'5.123'},{vat_number:'INVALID'},{siret:'123'},{cgv_url:'http://example.invalid'},{name:'a\nb'}])assert.throws(()=>prepareLegal(p,{...draft,...d}));
  assert.throws(()=>prepareLegal(p,draft));
});
test('profil : lecture fraîche, écriture partielle et retour natif sans enveloppe ok',async()=>{
  const i=prepareLegal(p,{...toDraft(p.legal),name:'Autre'});let n=0;
  assert.match(await executeSettings(i,{fetcher:async(url,opts)=>{assert.equal(url,'/api/settings/company');assert.equal(opts.credentials,'same-origin');if(++n===1){assert.equal(opts.method,'GET');return res(raw);}assert.equal(opts.method,'POST');assert.equal(opts.headers['X-AI-Studio'],'1');assert.deepEqual(JSON.parse(opts.body),{name:'Autre'});return res({...raw,legal:{...legal,name:'Autre'}});}}),/enregistré/);assert.equal(n,2);
  n=0;await assert.rejects(executeSettings(i,{fetcher:async()=>{n++;return res({...raw,legal:{...legal,address:'Changed'}});}}),ApiError);assert.equal(n,1);
  n=0;await assert.rejects(executeSettings(i,{fetcher:async()=>++n===1?res(raw):res({},500)}),UncertainWriteError);assert.equal(n,2);
  await assert.rejects(getProfile({fetcher:async()=>res({},401)}),ApiError);
});
test('retrait de consigne : exact, pas de rejeu ni de suppression brute',async()=>{
  let n=0;const i={action:'remove',reviewed:rule};
  assert.match(await executeSettings(i,{fetcher:async(url,opts)=>{if(++n===1){assert.equal(url,'/api/agent-rules');assert.equal(opts.method,'GET');return res([rule]);}assert.equal(url,'/api/agent-rules/1/remove');assert.equal(opts.method,'POST');assert.deepEqual(JSON.parse(opts.body),{});return res({ok:true,message:'Consigne #1 retirée pour pdg.'});}}),/retirée/);assert.equal(n,2);
  n=0;await assert.rejects(executeSettings(i,{fetcher:async()=>{n++;return res([]);}}),ApiError);assert.equal(n,1);
  assert.equal(settingsMutationOptions().retry,false);assert.equal(settingsMutationOptions().networkMode,'always');
});
