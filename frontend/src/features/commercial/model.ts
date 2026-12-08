import {record,validId} from '../missions/model.ts';
export type Snapshot=Record<string,unknown>;
export type Version={id:number;seq:number;digest:string;data:Snapshot};
export type Offer={id:number;reference:string;revision:number;archived:boolean;current:Version|null;pending:Version|null};
export type Send={approval_id:number;status:string};
export type Quote={id:number;revision:number;number:string;state:'draft'|'submitted'|'validated'|'accepted'|'refused';version:Version;sends:Send[]};
export type Credit={id:number;number:string;amount_cents:number;refunded:boolean;data:Snapshot;sends:Send[]};
export type Invoice={id:number;quote_id:number;revision:number;digest:string;number:string|null;state:'draft'|'issued'|'cancelled';kind:'deposit'|'final';paid:boolean;paid_on:string|null;due_cents:number;credited_cents:number;deposits_cents:number;data:Snapshot;credits:Credit[];sends:Send[]};
export type Board={kinds:string[];agents:string[];opportunities:{id:number;revision:number;title:string;contact_id:number}[];catalog:Offer[];quotes:Quote[];invoices:Invoice[];legalMissing:string[];legacy:{id:number;name:string}[]};
export const count=(x:unknown):x is number=>typeof x==='number'&&Number.isSafeInteger(x)&&x>=0;
const digest=(x:unknown):x is string=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const strings=(x:unknown):x is string[]=>Array.isArray(x)&&x.every(s=>typeof s==='string');
const bool=(x:unknown)=>x===true||x===false||x===0||x===1;
export function day(x:unknown):x is string{return typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;}
export function version(x:unknown):Version|null{
  if(!record(x)||!validId(x.id)||!validId(x.seq)||!digest(x.digest)||!record(x.data))return null;
  return {id:x.id,seq:x.seq,digest:x.digest,data:x.data};
}
function sends(x:unknown):Send[]|null{
  if(!Array.isArray(x)||!x.every(s=>record(s)&&validId(s.approval_id)&&typeof s.status==='string'))return null;
  return (x as Send[]).map(({approval_id,status})=>({approval_id,status}));
}
function document(x:unknown):x is Snapshot{
  return record(x)&&x.currency==='EUR'&&count(x.total_cents)&&record(x.customer)&&typeof x.customer.name==='string'&&typeof x.customer.email==='string';
}
export function parseOffer(x:unknown):Offer|null{
  if(!record(x)||!validId(x.offer_id)||!validId(x.revision)||typeof x.reference!=='string'||!bool(x.archived))return null;
  const current=version(x.current_version),pending=version(x.pending_version);
  if(x.current_version!==null&&!current||x.pending_version!==null&&!pending)return null;
  if([current,pending].some(v=>v&&(typeof v.data.name!=='string'||!count(v.data.price_cents)||v.data.currency!=='EUR')))return null;
  return {id:x.offer_id,revision:x.revision,reference:x.reference,archived:!!x.archived,current,pending};
}
export function parseQuote(x:unknown):Quote|null{
  if(!record(x)||!validId(x.id)||!validId(x.revision)||typeof x.number!=='string'||!/^DEV-\d{6,}$/.test(x.number)||!['draft','submitted','validated','accepted','refused'].includes(String(x.state)))return null;
  const v=version(x.version),s=sends(x.sends??[]);
  if(!v||!s||!document(v.data)||!day(v.data.valid_until)||!Array.isArray(v.data.lines)||!record(v.data.seller))return null;
  return {id:x.id,revision:x.revision,number:x.number,state:x.state as Quote['state'],version:v,sends:s};
}
export function parseCredit(x:unknown):Credit|null{
  if(!record(x)||!validId(x.id)||typeof x.number!=='string'||!/^AV-\d{6,}$/.test(x.number)||!count(x.amount_cents)||typeof x.refunded!=='boolean'||!document(x.data))return null;
  const s=sends(x.sends??[]);if(!s)return null;
  return {id:x.id,number:x.number,amount_cents:x.amount_cents,refunded:x.refunded,data:x.data,sends:s};
}
export function parseInvoice(x:unknown):Invoice|null{
  if(!record(x)||!validId(x.id)||!validId(x.quote_id)||!validId(x.revision)||!digest(x.digest)||!['draft','issued','cancelled'].includes(String(x.state))||
    !['deposit','final'].includes(String(x.kind))||!(x.number===null||typeof x.number==='string'&&/^FAC-\d{6,}$/.test(x.number))||
    (x.state==='issued')!==(x.number!==null)||typeof x.paid!=='boolean'||!(x.paid_on===null||day(x.paid_on))||x.paid!==(x.paid_on!==null)||
    !count(x.due_cents)||!count(x.credited_cents)||!count(x.deposits_cents)||!document(x.data)||!Array.isArray(x.credits))return null;
  const credits=x.credits.map(parseCredit),s=sends(x.sends??[]);if(credits.some(c=>!c)||!s)return null;
  return {id:x.id,quote_id:x.quote_id,revision:x.revision,digest:x.digest,number:x.number,state:x.state as Invoice['state'],kind:x.kind as Invoice['kind'],paid:x.paid,paid_on:x.paid_on,due_cents:x.due_cents,credited_cents:x.credited_cents,deposits_cents:x.deposits_cents,data:x.data,credits:credits as Credit[],sends:s};
}
function rows<T extends {id:number}>(x:unknown,parse:(r:unknown)=>T|null):T[]|null{
  if(!Array.isArray(x))return null;const r=x.map(parse);if(r.some(v=>!v))return null;const valid=r as T[];return new Set(valid.map(v=>v.id)).size===valid.length?valid:null;
}
export function parseBoard(x:unknown):Board|null{
  if(!record(x)||x.mode!=='owner'||x.currency!=='EUR'||x.authorization!==false||!strings(x.legal_missing))return null;
  const catalog=rows(x.catalog,parseOffer),quotes=rows(x.quotes,parseQuote),invoices=rows(x.invoices,parseInvoice);
  const legacy=rows(x.legacy,r=>record(r)&&validId(r.id)&&typeof r.name==='string'?{id:r.id,name:r.name}:null);
  if(!catalog||!quotes||!invoices||!legacy)return null;
  const opportunities=rows(x.opportunities??[],r=>record(r)&&validId(r.id)&&validId(r.revision)&&validId(r.contact_id)&&typeof r.title==='string'?{id:r.id,revision:r.revision,contact_id:r.contact_id,title:r.title}:null);
  if(!opportunities||!strings(x.kinds??[])||!strings(x.agents??[]))return null;
  return {catalog,quotes,invoices,legacy,legalMissing:x.legal_missing,kinds:(x.kinds??[]) as string[],agents:(x.agents??[]) as string[],opportunities};
}
export const quoteLabels:Record<Quote['state'],string>={draft:'Brouillon',submitted:'Soumis',validated:'Validé',accepted:'Accepté',refused:'Refusé'};
export const quoteTransitions={submit:['draft','submitted'],validate:['submitted','validated'],accept:['validated','accepted'],refuse:['validated','refused'],revise:['submitted','draft']} as const;
export type QuoteDecision=keyof typeof quoteTransitions;
export const methods=['virement','carte','cheque','especes','autre'] as const;
export type PaymentMethod=typeof methods[number];
export type Command=
  |{action:'commercial_offer_decide';id:number;revision:number;digest:string;decision:'approve'|'reject'|'archive';confirm:true}
  |{action:'commercial_quote_decide';id:number;revision:number;digest:string;decision:QuoteDecision;confirm:true}
  |{action:'invoice_create';quote_id:number;revision:number;digest:string;service_date:string}
  |{action:'invoice_issue';id:number;revision:number;digest:string;confirm:true}
  |{action:'invoice_cancel';id:number;revision:number;confirm:true}
  |{action:'invoice_paid';id:number;revision:number;paid_on:string;method:PaymentMethod;confirm:true};
export function offerCommand(o:Offer,decision:'approve'|'reject'|'archive'):Command{
  const v=decision==='archive'?(!o.pending?o.current:null):o.pending;
  if(o.archived||!v||!['approve','reject','archive'].includes(decision))throw new Error('Offre ou version indisponible.');
  return {action:'commercial_offer_decide',id:o.id,revision:o.revision,digest:v.digest,decision,confirm:true};
}
export function quoteCommand(q:Quote,decision:QuoteDecision):Command{
  if(!Object.hasOwn(quoteTransitions,decision)||quoteTransitions[decision][0]!==q.state)throw new Error('Transition de devis interdite.');
  return {action:'commercial_quote_decide',id:q.id,revision:q.revision,digest:q.version.digest,decision,confirm:true};
}
export function invoiceDraft(b:Board,q:Quote,date:string):Command{
  if(q.state!=='accepted'||!day(date)||b.legalMissing.length||b.invoices.some(i=>i.quote_id===q.id&&i.kind==='final'&&i.state!=='cancelled')||
    b.invoices.some(i=>i.quote_id===q.id&&i.kind==='deposit'&&i.state!=='cancelled'&&(i.state==='draft'||!i.paid&&i.due_cents>0)))throw new Error('Devis accepté, profil légal complet et acomptes régularisés requis. Vérifie les factures existantes.');
  return {action:'invoice_create',quote_id:q.id,revision:q.revision,digest:q.version.digest,service_date:date};
}
export function invoiceCommand(b:Board,i:Invoice,action:'invoice_issue'|'invoice_cancel'|'invoice_paid',date='',method:PaymentMethod='virement'):Command{
  if(action==='invoice_issue'&&i.state==='draft'&&!b.legalMissing.length)return {action,id:i.id,revision:i.revision,digest:i.digest,confirm:true};
  if(action==='invoice_cancel'&&i.state==='draft')return {action,id:i.id,revision:i.revision,confirm:true};
  if(action==='invoice_paid'&&i.state==='issued'&&!i.paid&&i.due_cents>0&&day(date)&&methods.includes(method))return {action,id:i.id,revision:i.revision,paid_on:date,method,confirm:true};
  throw new Error('État de facture, profil légal ou règlement incompatible.');
}
export function validateCommand(b:Board,c:Command):Command{
  let next:Command;
  if(c.action==='commercial_offer_decide'){
    const o=b.catalog.find(o=>o.id===c.id);if(!o)throw new Error('Offre introuvable.');next=offerCommand(o,c.decision);
  }else if(c.action==='commercial_quote_decide'||c.action==='invoice_create'){
    const q=b.quotes.find(q=>q.id===(c.action==='invoice_create'?c.quote_id:c.id));if(!q)throw new Error('Devis introuvable.');
    next=c.action==='invoice_create'?invoiceDraft(b,q,c.service_date):quoteCommand(q,c.decision);
  }else if(['invoice_issue','invoice_cancel','invoice_paid'].includes(c.action)){
    const i=b.invoices.find(i=>i.id===c.id);if(!i)throw new Error('Facture introuvable.');
    next=invoiceCommand(b,i,c.action,c.action==='invoice_paid'?c.paid_on:'',c.action==='invoice_paid'?c.method:'virement');
  }else throw new Error('Commande inconnue.');
  // Comparaison de toutes les préconditions, sans transmission de champs arbitraires.
  if(Object.keys(next).length!==Object.keys(c).length||Object.entries(next).some(([k,v])=>v!==(c as unknown as Snapshot)[k]))throw new Error('Document modifié. Relis-le avant confirmation.');
  return next;
}
export const decisionLabels:Record<QuoteDecision,string>={submit:'Soumettre',validate:'Valider le devis',accept:'Enregistrer l’accord du client',refuse:'Enregistrer le refus du client',revise:'Renvoyer en brouillon'};
export function commandLabel(c:Command):string{
  switch(c.action){
    case 'commercial_offer_decide':return {approve:'Approuver la version de l’offre',reject:'Refuser la version',archive:'Archiver l’offre'}[c.decision];
    case 'commercial_quote_decide':return decisionLabels[c.decision];
    case 'invoice_create':return 'Créer le brouillon de facture finale';
    case 'invoice_issue':return 'Émettre la facture (numéro définitif)';
    case 'invoice_cancel':return 'Annuler le brouillon';
    case 'invoice_paid':return 'Enregistrer un règlement déjà reçu';
  }
}
export type PdfRef={action:'commercial_pdf';id:number;version_id:number}|{action:'invoice_pdf'|'credit_pdf';id:number};
export function pdfNameValid(name:unknown):name is string{return typeof name==='string'&&/^(DEV-\d{6,}-v\d+|FAC-\d{6,}|AV-\d{6,})\.pdf$/.test(name);}
export const affectedKeys=[['commercial'],['pipeline'],['crm'],['status'],['insights'],['finances']] as const;
