import {record,validId} from '../missions/model.ts';
import {count,day,methods,type Board,type Offer,type Quote,type Invoice,type Credit,type PaymentMethod,type Snapshot,type Send} from './model.ts';
export type PriceEntry={code:string;name:string;price_cents:number;cost_cents:number|null};
export type Promotion={code:string;discount_bps:number;start_on:string;end_on:string};
export type OfferFields={name:string;kind:string;description:string;price_cents:number;tax_bps:number;agent:string;delay_hours:number;cost_cents:number|null;variants:PriceEntry[];options:PriceEntry[];promotions:Promotion[]};
export type Line={offer_id:number;version_id:number;quantity:number;discount_bps:number;variant:string;options:string[];promotion:string};
export type QuoteFields={client_type:'pro'|'particulier';lines:Line[];valid_until:string;terms:string;delivery:string;fee_cents:number;fee_tax_bps:number;fee_cost_cents:number|null;opportunity:{id:number;revision:number}|null};
export type ContactRef={id:number;revision:number;email:string};
export type ExtendedCommand=
  |{action:'commercial_offer';reference:string;fields:OfferFields;id?:number;revision?:number}
  |{action:'commercial_quote';contact_id:number;contact_revision:number;email:string;fields:QuoteFields;id?:number;revision?:number}
  |{action:'deposit_create';quote_id:number;revision:number;digest:string;percent_bps:number|null;amount_cents:number|null}
  |{action:'credit_issue';id:number;revision:number;digest:string;amount_cents:number;reason:string;confirm:true}
  |{action:'credit_refund';id:number;refunded_on:string;method:PaymentMethod;confirm:true}
  |{action:'quote_send';id:number;version_id:number}
  |{action:'invoice_send'|'credit_send';id:number};
export const extendedActions=['commercial_offer','commercial_quote','deposit_create','credit_issue','credit_refund','quote_send','invoice_send','credit_send'] as const;
const limit=(v:unknown,max:number):v is number=>count(v)&&v<=max;
const cents=(v:unknown):v is number=>limit(v,100_000_000);
const optionalCost=(v:unknown)=>v===null||cents(v);
function text(s:string,max:number,required=false){
  if(typeof s!=='string'||[...s].length>max||required&&!s.trim()||/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/.test(s))throw new Error('Champ vide, invalide ou trop long.');
  return s.trim();
}
export function euro(input:string):number{
  const m=/^(\d+)(?:[.,](\d{1,2}))?$/.exec(input.trim());
  if(!m)throw new Error('Montant en euros invalide.');
  const n=Number(m[1])*100+Number((m[2]??'').padEnd(2,'0'));
  if(!cents(n))throw new Error('Montant hors limite.');
  return n;
}
export function basisPoints(input:string):number{const n=euro(input);if(n>10000)throw new Error('Pourcentage entre 0 et 100 requis.');return n;}
const code=(x:unknown):x is string=>typeof x==='string'&&/^[A-Z0-9][A-Z0-9_-]{0,31}$/.test(x);
function entries(x:unknown):PriceEntry[]{
  if(!Array.isArray(x)||x.length>20)throw new Error('20 variantes ou options maximum.');
  const result=x.map(r=>{if(!record(r)||Object.keys(r).length!==4||!code(r.code)||typeof r.name!=='string'||!cents(r.price_cents)||!optionalCost(r.cost_cents))throw new Error('Variante ou option invalide.');return {code:r.code,name:text(r.name,100,true),price_cents:r.price_cents,cost_cents:r.cost_cents as number|null};});
  if(new Set(result.map(r=>r.code)).size!==result.length)throw new Error('Codes dupliqués.');
  return result;
}
function promotions(x:unknown):Promotion[]{
  if(!Array.isArray(x)||x.length>20)throw new Error('20 promotions maximum.');
  const result=x.map(r=>{if(!record(r)||Object.keys(r).length!==4||!code(r.code)||!limit(r.discount_bps,10000)||r.discount_bps===0||!day(r.start_on)||!day(r.end_on)||r.start_on>r.end_on)throw new Error('Promotion invalide.');return {code:r.code,discount_bps:r.discount_bps,start_on:r.start_on,end_on:r.end_on};});
  if(new Set(result.map(r=>r.code)).size!==result.length)throw new Error('Codes de promotion dupliqués.');
  return result;
}
export function offerFormCommand(b:Board,reference:string,f:OfferFields,o?:Offer):ExtendedCommand{
  if(!/^[A-Z0-9][A-Z0-9_-]{0,39}$/.test(reference)||!b.kinds.includes(f.kind)||!b.agents.includes(f.agent)||!cents(f.price_cents)||!limit(f.tax_bps,10000)||!limit(f.delay_hours,87600)||f.delay_hours<1||!optionalCost(f.cost_cents))throw new Error('Référence, tarif, type, rôle ou délai invalide.');
  if(o?(o.archived||o.pending!==null||o.reference!==reference):b.catalog.some(i=>i.reference===reference))throw new Error('Offre indisponible ou référence déjà utilisée.');
  const variants=entries(f.variants),options=entries(f.options);
  if(variants.some(v=>options.some(x=>x.code===v.code)))throw new Error('Codes de variantes et options ambigus.');
  const fields:OfferFields={name:text(f.name,120,true),kind:f.kind,description:text(f.description,1000),price_cents:f.price_cents,tax_bps:f.tax_bps,agent:f.agent,delay_hours:f.delay_hours,cost_cents:f.cost_cents,variants,options,promotions:promotions(f.promotions)};
  return {action:'commercial_offer',reference,fields,...(o?{id:o.id,revision:o.revision}:{})};
}
export function availableCodes(data:Snapshot,key:string):{code:string;name?:string}[]{
  const a=data[key];return Array.isArray(a)?a.flatMap(r=>record(r)&&code(r.code)?[{code:r.code,...(typeof r.name==='string'?{name:r.name}:{})}]:[]):[];
}
export function quoteFormCommand(b:Board,contact:ContactRef,f:QuoteFields,q?:Quote):ExtendedCommand{
  if(b.legalMissing.length||!validId(contact.id)||!validId(contact.revision)||typeof contact.email!=='string'||!contact.email.includes('@')||
    !['pro','particulier'].includes(f.client_type)||!day(f.valid_until)||!cents(f.fee_cents)||!limit(f.fee_tax_bps,10000)||!optionalCost(f.fee_cost_cents)||!Array.isArray(f.lines)||f.lines.length<1||f.lines.length>30)throw new Error('Profil légal, client, validité ou lignes invalides.');
  if(q&&(q.state!=='draft'||!record(q.version.data.customer)||q.version.data.customer.id!==contact.id))throw new Error('Seul un brouillon du même client est modifiable.');
  const lines=f.lines.map(l=>{
    const v=b.catalog.find(o=>o.id===l.offer_id&&!o.archived&&o.current?.id===l.version_id)?.current;
    if(!v||!limit(l.quantity,1000)||l.quantity<1||!limit(l.discount_bps,10000)||typeof l.variant!=='string'||typeof l.promotion!=='string'||!Array.isArray(l.options)||l.options.length>20||new Set(l.options).size!==l.options.length||
      l.variant&&!availableCodes(v.data,'variants').some(x=>x.code===l.variant)||l.options.some(k=>!availableCodes(v.data,'options').some(x=>x.code===k))||
      l.promotion&&(l.discount_bps>0||!availableCodes(v.data,'promotions').some(x=>x.code===l.promotion)))throw new Error('Tarif périmé, quantité, remise, variante, option ou promotion invalide.');
    return {offer_id:l.offer_id,version_id:l.version_id,quantity:l.quantity,discount_bps:l.discount_bps,variant:l.variant,options:[...l.options],promotion:l.promotion};
  });
  const op=f.opportunity;
  if(op!==null&&!b.opportunities.some(o=>o.id===op.id&&o.revision===op.revision))throw new Error('Opportunité indisponible ou périmée.');
  const fields:QuoteFields={client_type:f.client_type,lines,valid_until:f.valid_until,terms:text(f.terms,1000),delivery:text(f.delivery,300),fee_cents:f.fee_cents,fee_tax_bps:f.fee_tax_bps,fee_cost_cents:f.fee_cost_cents,opportunity:op?{id:op.id,revision:op.revision}:null};
  return {action:'commercial_quote',contact_id:contact.id,contact_revision:contact.revision,email:contact.email,fields,...(q?{id:q.id,revision:q.revision}:{})};
}
export function depositCommand(b:Board,q:Quote,percent_bps:number|null,amount_cents:number|null):ExtendedCommand{
  if(q.state!=='accepted'||b.legalMissing.length||b.invoices.some(i=>i.quote_id===q.id&&i.kind==='final'&&i.state!=='cancelled')||(percent_bps===null)===(amount_cents===null)||
    percent_bps!==null&&(!limit(percent_bps,9999)||percent_bps===0)||amount_cents!==null&&(!cents(amount_cents)||amount_cents===0||typeof q.version.data.total_cents!=='number'||amount_cents>=q.version.data.total_cents))throw new Error('Devis accepté, absence de facture finale et acompte valide requis.');
  return {action:'deposit_create',quote_id:q.id,revision:q.revision,digest:q.version.digest,percent_bps,amount_cents};
}
export function creditCommand(b:Board,i:Invoice,amount_cents:number,reason:string):ExtendedCommand{
  if(i.state!=='issued'||b.legalMissing.length||!count(amount_cents)||amount_cents<1||amount_cents>i.due_cents||i.kind==='deposit'&&b.invoices.some(f=>f.quote_id===i.quote_id&&f.kind==='final'&&f.state!=='cancelled'))throw new Error('Avoir interdit ou montant supérieur au solde corrigible.');
  return {action:'credit_issue',id:i.id,revision:i.revision,digest:i.digest,amount_cents,reason:text(reason,300,true),confirm:true};
}
export function refundCommand(i:Invoice,c:Credit,refunded_on:string,method:PaymentMethod):ExtendedCommand{
  if(!i.paid||c.refunded||!i.credits.some(x=>x.id===c.id)||!day(refunded_on)||!methods.includes(method))throw new Error('Facture réglée et avoir non remboursé requis.');
  return {action:'credit_refund',id:c.id,refunded_on,method,confirm:true};
}
export const activeSend=(s:Send[])=>s.some(x=>['pending','review','processing','uncertain'].includes(x.status));
export function sendCommand(b:Board,action:'quote_send'|'invoice_send'|'credit_send',id:number):ExtendedCommand{
  if(b.legalMissing.length)throw new Error('Profil légal incomplet.');
  if(action==='quote_send'){const q=b.quotes.find(q=>q.id===id);if(!q||!['validated','accepted'].includes(q.state)||activeSend(q.sends))throw new Error('Devis validé et sans envoi actif requis.');return {action,id,version_id:q.version.id};}
  if(action==='invoice_send'){const i=b.invoices.find(i=>i.id===id);if(!i||i.state!=='issued'||activeSend(i.sends))throw new Error('Facture émise et sans envoi actif requise.');return {action,id};}
  const c=b.invoices.flatMap(i=>i.credits).find(c=>c.id===id);if(!c||activeSend(c.sends))throw new Error('Avoir sans envoi actif requis.');return {action,id};
}
function same(a:unknown,b:unknown):boolean{
  if(a===b)return true;
  if(Array.isArray(a)&&Array.isArray(b))return a.length===b.length&&a.every((v,i)=>same(v,b[i]));
  if(record(a)&&record(b))return Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>Object.hasOwn(b,k)&&same(a[k],b[k]));
  return false;
}
export function validateExtended(b:Board,c:ExtendedCommand):ExtendedCommand{
  let next:ExtendedCommand;
  switch(c.action){
    case 'commercial_offer':{const o=b.catalog.find(o=>o.id===c.id);if(c.id!==undefined&&!o)throw new Error('Offre introuvable.');next=offerFormCommand(b,c.reference,c.fields,o);break;}
    case 'commercial_quote':{const q=b.quotes.find(q=>q.id===c.id);if(c.id!==undefined&&!q)throw new Error('Devis introuvable.');next=quoteFormCommand(b,{id:c.contact_id,revision:c.contact_revision,email:c.email},c.fields,q);break;}
    case 'deposit_create':{const q=b.quotes.find(q=>q.id===c.quote_id);if(!q)throw new Error('Devis introuvable.');next=depositCommand(b,q,c.percent_bps,c.amount_cents);break;}
    case 'credit_issue':{const i=b.invoices.find(i=>i.id===c.id);if(!i)throw new Error('Facture introuvable.');next=creditCommand(b,i,c.amount_cents,c.reason);break;}
    case 'credit_refund':{const i=b.invoices.find(i=>i.credits.some(x=>x.id===c.id));const cr=i?.credits.find(x=>x.id===c.id);if(!i||!cr)throw new Error('Avoir introuvable.');next=refundCommand(i,cr,c.refunded_on,c.method);break;}
    case 'quote_send':case 'invoice_send':case 'credit_send':next=sendCommand(b,c.action,c.id);break;
    default:throw new Error('Commande inconnue.');
  }
  if(!same(next,c))throw new Error('Document modifié ou commande invalide. Relis-le.');
  return next;
}
export const extendedLabel=(c:ExtendedCommand)=>({commercial_offer:'Proposer une version de l’offre',commercial_quote:'Enregistrer le brouillon de devis',deposit_create:'Créer un brouillon d’acompte',credit_issue:'Émettre un avoir définitif',credit_refund:'Enregistrer un remboursement effectué',quote_send:'Préparer l’envoi du devis',invoice_send:'Préparer l’envoi de la facture',credit_send:'Préparer l’envoi de l’avoir'})[c.action];
