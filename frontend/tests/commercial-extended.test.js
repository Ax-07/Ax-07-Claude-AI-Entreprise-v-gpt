import test from 'node:test';
import assert from 'node:assert/strict';
import {parseBoard} from '../src/features/commercial/model.ts';
import {offerFormCommand,quoteFormCommand,depositCommand,creditCommand,refundCommand,sendCommand,validateExtended,euro,basisPoints} from '../src/features/commercial/extended-model.ts';
import {executeCommercial} from '../src/api/commercial.ts';
import {ApiError} from '../src/api/agents.ts';
import {UncertainWriteError} from '../src/api/owner-write.ts';
const digest='a'.repeat(64),customer={id:2,name:'Fixture',email:'fixture@example.invalid',address:'Fixture'};
const fields={name:'Service',kind:'service',description:'Fixture',price_cents:10000,tax_bps:0,agent:'atelier',delay_hours:72,cost_cents:null,variants:[],options:[],promotions:[]};
const doc={currency:'EUR',total_cents:10000,net_cents:10000,tax_cents:0,customer,lines:[],seller:{mentions:[]},valid_until:'2027-01-01'};
const v={id:1,seq:1,digest,data:doc};
const quote={id:1,revision:1,number:'DEV-000001',state:'accepted',version:v,sends:[]};
const offer={offer_id:1,reference:'FIXTURE',revision:1,archived:0,current_version:{...v,data:{...fields,currency:'EUR'}},pending_version:null};
const invoice={id:1,quote_id:1,revision:2,digest,number:'FAC-000001',state:'issued',kind:'final',paid:false,paid_on:null,due_cents:10000,credited_cents:0,deposits_cents:0,data:doc,credits:[],sends:[]};
const raw={mode:'owner',authorization:false,currency:'EUR',legal_missing:[],catalog:[offer],quotes:[quote],invoices:[],legacy:[],kinds:['service'],agents:['atelier'],opportunities:[]};
const b=parseBoard(raw),ib=parseBoard({...raw,invoices:[invoice]});
const res=(r,status=200)=>new Response(JSON.stringify(r),{status});
const qf={client_type:'pro',lines:[{offer_id:1,version_id:1,quantity:1,discount_bps:0,variant:'',options:[],promotion:''}],valid_until:'2027-01-01',terms:'',delivery:'',fee_cents:0,fee_tax_bps:0,fee_cost_cents:0,opportunity:null};
const contact={id:2,revision:3,email:customer.email};
test('offres et devis : centimes exacts, versions approuvées, révisions et champs',()=>{
  assert.equal(euro('12,34'),1234);assert.equal(basisPoints('30'),3000);assert.throws(()=>euro('0.001'));
  assert.equal(offerFormCommand(b,'NEW',fields).fields.price_cents,10000);
  assert.throws(()=>offerFormCommand(b,'FIXTURE',fields));
  assert.throws(()=>offerFormCommand(b,'NEW',{...fields,variants:[{code:'bad'}]}));
  const q=quoteFormCommand(b,contact,qf);assert.equal(q.contact_revision,3);
  assert.throws(()=>quoteFormCommand(b,contact,{...qf,lines:[{...qf.lines[0],version_id:99}]}));
  assert.throws(()=>quoteFormCommand(b,contact,qf,b.quotes[0]));
  assert.throws(()=>validateExtended(b,{...q,unexpected:true}));
});
test('acompte, avoir, remboursement et envoi en attente',()=>{
  assert.equal(depositCommand(b,b.quotes[0],3000,null).percent_bps,3000);
  assert.throws(()=>depositCommand(b,b.quotes[0],3000,100));
  assert.throws(()=>depositCommand(ib,ib.quotes[0],null,100));
  assert.equal(creditCommand(ib,ib.invoices[0],100,'Correction').amount_cents,100);
  assert.throws(()=>creditCommand(ib,ib.invoices[0],10001,'Correction'));
  assert.throws(()=>creditCommand(ib,ib.invoices[0],100,''));
  assert.throws(()=>refundCommand(ib.invoices[0],{id:1,refunded:false},'2026-12-08','virement'));
  assert.equal(sendCommand(b,'quote_send',1).version_id,1);
  assert.throws(()=>sendCommand({...b,quotes:[{...b.quotes[0],sends:[{approval_id:1,status:'uncertain'}]}]},'quote_send',1));
});
test('devis : relecture exacte du CRM, email non transmis au port commercial',async()=>{
  const cmd=quoteFormCommand(b,contact,qf);let n=0;
  assert.ok(await executeCommercial(cmd,{fetcher:async(url,opts)=>{n++;if(n===1)return res(raw);if(n===2){assert.equal(opts.method,'GET');return res({mode:'owner'});}if(n===3)return res({row:{...contact,archived:0}});const {email,...expected}=cmd;assert.deepEqual(JSON.parse(opts.body),expected);assert.equal(opts.headers['X-AI-Studio'],'1');return res({...quote,id:2,state:'draft'});}}));assert.equal(n,4);
  n=0;await assert.rejects(executeCommercial(cmd,{fetcher:async()=>{n++;return n===1?res(raw):n===2?res({mode:'owner'}):res({row:{...contact,revision:4,archived:0}});}}),ApiError);assert.equal(n,3);
});
test('envoi : seule la création de demande est confirmée, jamais l’envoi',async()=>{
  const cmd=sendCommand(b,'quote_send',1);let n=0;
  const out=await executeCommercial(cmd,{fetcher:async(url,opts)=>{if(++n===1)return res(raw);assert.deepEqual(JSON.parse(opts.body),cmd);return res({approval_id:9,document:quote.number,to:customer.email});}});
  assert.match(out,/à valider/);assert.equal(n,2);
  n=0;await assert.rejects(executeCommercial(cmd,{fetcher:async()=>++n===1?res(raw):res({approval_id:9,document:'wrong',to:customer.email})}),UncertainWriteError);
  n=0;await assert.rejects(executeCommercial(cmd,{fetcher:async()=>{if(++n===1)return res(raw);throw new TypeError('network');}}),UncertainWriteError);assert.equal(n,2);
});
test('avoir et acompte : réponses du serveur contrôlées',async()=>{
  let n=0;const cmd=depositCommand(b,b.quotes[0],null,2000);
  assert.ok(await executeCommercial(cmd,{fetcher:async()=>++n===1?res(raw):res({...invoice,number:null,state:'draft',kind:'deposit',revision:1,due_cents:2000,data:{...doc,total_cents:2000}})}));
  const credit=creditCommand(ib,ib.invoices[0],100,'Correction');n=0;
  assert.ok(await executeCommercial(credit,{fetcher:async()=>++n===1?res({...raw,invoices:[invoice]}):res({id:1,number:'AV-000001',amount_cents:100,refunded:false,data:{...doc,total_cents:100,invoice_id:1,reason:'Correction'}})}));
});
