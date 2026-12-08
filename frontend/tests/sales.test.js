import test from 'node:test';
import assert from 'node:assert/strict';
import {parseOrders,parseDossier,filterOrders,metrics,overdue,amountLabel} from '../src/features/sales/model.ts';
import {getSales,getOrder} from '../src/api/sales.ts';
import {salesOptions,orderOptions} from '../src/features/sales/queries.ts';
import {ApiError} from '../src/api/agents.ts';
const raw={n:1,id:'cs_fixture',payment_link:'private-fixture',created_at:'2026-12-01T10:00:00+00:00',amount:125.5,currency:'EUR',customer_email:'fixture@example.invalid',customer_name:'École',product:'Audit',livemode:1,stage:'a_livrer',due_at:'2026-12-02T10:00:00+00:00',delivered_at:null,task_id:3,feedback:null,satisfied:null,owner_notes:null};
const fixture={order:raw,orders:[raw],messages:[{id:2,subject:null,received_at:null,status:'new',task_id:null,body:'<script>fixture</script>'}],tasks:[{id:3,title:'Fixture',agent:'support',status:'done',outcome:null}],mission_available:true};
const now=Date.parse('2026-12-08T10:00:00Z');
const res=(v,status=200)=>new Response(JSON.stringify(v),{status});
test('projection des commandes et limites, sans identifiant ni lien Stripe',()=>{
  const [o]=parseOrders([raw]);
  assert.equal(o.livemode,true);assert.equal(o.id,undefined);assert.equal(o.payment_link,undefined);assert.equal(o.amount,125.5);
  assert.equal(parseOrders([{...raw,livemode:'0'}]),null);
  assert.equal(parseOrders([{...raw,amount:Infinity}]),null);
  assert.equal(parseOrders([raw,raw]),null);
  assert.equal(parseOrders(Array.from({length:101},(_,i)=>({...raw,n:i+1}))),null);
  assert.match(amountLabel(o),/125,50 EUR/);
});
test('filtres distincts des paiements de test, retard et compteurs des seules lignes chargées',()=>{
  const rows=parseOrders([raw,{...raw,n:2,livemode:0,stage:'livree'},{...raw,n:3,livemode:1,stage:'attente_client'}]);
  assert.deepEqual(metrics(rows,now),{total:3,real:2,test:1,due:1,late:1});
  assert.deepEqual(filterOrders(rows,'test','','',false,now).map(o=>o.n),[2]);
  assert.deepEqual(filterOrders(rows,'real','','ecole',true,now).map(o=>o.n),[1]);
  assert.equal(overdue(rows[2],now),false);
  assert.deepEqual(filterOrders(rows,'all','','#2',false,now).map(o=>o.n),[2]);
});
test('dossier strict : identité, limites, messages texte et historique projeté',()=>{
  const d=parseDossier(fixture,1);assert.equal(d.order.n,1);assert.equal(d.orders[0].payment_link,undefined);
  assert.equal(d.messages[0].body,'<script>fixture</script>');
  assert.equal(parseDossier(fixture,2),null);assert.equal(parseDossier({...fixture,mission_available:'true'},1),null);
  assert.equal(parseDossier({...fixture,messages:[{...fixture.messages[0],body:'a'.repeat(20001)}]},1),null);
  assert.equal(parseDossier({...fixture,order:{...raw,customer_email:null}},1),null);
});
test('API strictement GET, session, annulation et refus de réponses incorrectes',async()=>{
  const signal=new AbortController().signal;
  for(const [get,path,body] of [[o=>getSales(o),'/api/sales',[raw]],[o=>getOrder(1,o),'/api/sales/1',fixture]]){
    let n=0;assert.ok(await get({signal,fetcher:async(url,opts)=>{n++;assert.equal(url,path);assert.equal(opts.method,'GET');assert.equal(opts.credentials,'same-origin');assert.equal(opts.cache,'no-store');assert.equal(opts.redirect,'error');assert.equal(opts.signal,signal);assert.equal(opts.body,undefined);return res(body);}}));assert.equal(n,1);
    await assert.rejects(get({fetcher:async()=>res({},401)}),e=>e instanceof ApiError&&e.status===401);
    await assert.rejects(get({fetcher:async()=>res({},200)}),e=>e instanceof ApiError&&e.status===502);
  }
  await assert.rejects(getOrder(0,{fetcher:async()=>{throw Error('interdit');}}),ApiError);
  for(const opts of [salesOptions(),orderOptions(1)]){assert.equal(opts.gcTime,0);assert.equal(opts.retry,false);assert.equal(opts.refetchIntervalInBackground,false);assert.equal(opts.refetchInterval({state:{error:new ApiError(403,'refus')}}),false);}
});
