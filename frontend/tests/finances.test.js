import test from 'node:test';
import assert from 'node:assert/strict';
import {parseCosts,parseReceipts,parseUncertain,prepareReconcile,matches} from '../src/features/finances/model.ts';
import {getReceipts,getReceiptsCsv,reconcile} from '../src/api/finances.ts';
import {reconcileOptions,uncertainOptions} from '../src/features/finances/queries.ts';
import {ApiError} from '../src/api/agents.ts';
import {UncertainWriteError} from '../src/api/owner-write.ts';
const m=(n)=>({month:'2026-'+String(n).padStart(2,'0'),invoices_cents:n===1?-100:0,stripe_cents:n===2?500:0,tax_cents:0,count:n===1?1:0,net_cents:n===1?-100:n===2?500:0,social_cents:n===2?128:0});
const receipts={year:2026,social_rate:.256,months:Array.from({length:12},(_,i)=>m(i+1)),quarters:[{quarter:'T1',net_cents:400,social_cents:102},...['T2','T3','T4'].map(quarter=>({quarter,net_cents:0,social_cents:0}))],net_cents:400,social_cents:102,invoices_cents:-100,stripe_cents:500,entries:[{date:'2026-01-02',kind:'remboursement',piece:'AV-000001',origin:'Fixture',method:'virement',amount_cents:-100,net_cents:-100,tax_cents:0}],vat_exempt:true,vat_threshold_eur:37500,vat_threshold_major_eur:41250,alert:null,note:'Fixture'};
const u={reservation_id:1,agent:'pdg',task_id:null,model:'fixture',reserved_usd:.45,state:'uncertain',updated_at:'2026-12-08T10:00:00Z',reserved_searches:2,task_title:null,task_status:null};
const res=(v,status=200)=>new Response(JSON.stringify(v),{status});
test('recettes : centimes signés, année et agrégats cohérents',()=>{
  assert.equal(parseReceipts(receipts,2026).months[0].net_cents,-100);assert.equal(parseReceipts(receipts,2025),null);assert.equal(parseReceipts({...receipts,net_cents:500}),null);assert.equal(parseReceipts({...receipts,months:receipts.months.slice(1)}),null);
});
test('coûts réels et recettes simulées séparés',()=>{
  const mission={kind:'commande',id:1,title:'Fixture',state:'test',tasks:1,cost_usd:.1,cost_eur:.09,test:true,simulated_revenue_eur:10,simulated_margin_eur:7};
  const c={days:[{day:'2026-12-08',usd:.1,searches:0}],by_agent:[],by_mission:[mission],usd_to_eur:.92,outside_missions_month_usd:0};
  assert.equal(parseCosts(c).by_mission[0].revenue_eur,undefined);
  assert.equal(parseCosts({...c,by_mission:[{...mission,revenue_eur:10}]}),null);
  assert.equal(parseCosts({...c,days:[{day:'2026-12-08',usd:-1,searches:0}]}),null);
});
test('lecture recettes et CSV natif : année stricte et nom exact',async()=>{
  let n=0;assert.equal((await getReceipts(2026,{fetcher:async(url,opts)=>{n++;assert.equal(url,'/api/finances/receipts?year=2026');assert.equal(opts.method,'GET');assert.equal(opts.credentials,'same-origin');return res(receipts);}})).net_cents,400);assert.equal(n,1);
  await assert.rejects(getReceipts(1999,{fetcher:async()=>{throw Error('interdit');}}),ApiError);
  const data=btoa("Date d'encaissement;Piece\r\n");
  assert.equal((await getReceiptsCsv(2026,{fetcher:async(url)=>{assert.equal(url,'/api/finances/receipts?year=2026&format=csv');return res({filename:'livre-des-recettes-2026.csv',data});}})).filename,'livre-des-recettes-2026.csv');
  await assert.rejects(getReceiptsCsv(2026,{fetcher:async()=>res({filename:'../fake.csv',data})}),ApiError);
});
test('réconciliation : saisie explicite, précision et relecture',()=>{
  const [r]=parseUncertain({items:[u]});assert.throws(()=>prepareReconcile(r,'','0'));assert.throws(()=>prepareReconcile(r,'0',''));assert.throws(()=>prepareReconcile(r,'0.1234567','0'));assert.throws(()=>prepareReconcile(r,'0','1001'));const i=prepareReconcile(r,'0,012345','1');assert.equal(i.command.usd,'0.012345');assert.equal(i.command.searches,1);assert.ok(matches(r,i));assert.equal(matches({...r,updated_at:'different'},i),false);
});
test('réconciliation : relecture, CSRF, réponse vérifiée, aucun rejeu',async()=>{
  const i=prepareReconcile(u,'0.03','0');let n=0;const r=await reconcile(i,{fetcher:async(url,opts)=>{if(++n===1){assert.equal(url,'/api/costs/uncertain');assert.equal(opts.method,'GET');return res({items:[u]});}assert.equal(url,'/api/costs/reconcile');assert.equal(opts.method,'POST');assert.equal(opts.headers['X-AI-Studio'],'1');assert.deepEqual(JSON.parse(opts.body),i.command);return res({id:1,usd:.03});}});assert.equal(r.usd,.03);assert.equal(n,2);
  n=0;await assert.rejects(reconcile(i,{fetcher:async()=>{n++;return res({items:[]});}}),ApiError);assert.equal(n,1);
  n=0;await assert.rejects(reconcile(i,{fetcher:async()=>++n===1?res({items:[u]}):res({},500)}),UncertainWriteError);assert.equal(n,2);
  assert.equal(reconcileOptions().retry,false);assert.equal(reconcileOptions().networkMode,'always');assert.equal(uncertainOptions().gcTime,0);
});
