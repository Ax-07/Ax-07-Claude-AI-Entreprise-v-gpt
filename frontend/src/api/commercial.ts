import {ApiError} from './agents.ts';
import {UncertainWriteError} from './owner-write.ts';
import {record,validId} from '../features/missions/model.ts';
import {businessRequest,type BusinessIO} from './business-read.ts';
import {parseBoard,parseOffer,parseQuote,parseInvoice,validateCommand,quoteTransitions,pdfNameValid,parseCredit,type PdfRef} from '../features/commercial/model.ts';
import {isExtended,type Command} from '../features/commercial/commands.ts';
import {validateExtended,type ExtendedCommand,type ContactRef} from '../features/commercial/extended-model.ts';
import {requireOwner} from './business-read.ts';
const path='/api/business/commercial';
export async function getCommercial(io:BusinessIO={}){
  const raw=await businessRequest(path,{action:'commercial_board'},io);
  if(record(raw)&&raw.mode==='demo')throw new ApiError(403,'Catalogue fictif isolé : aperçu réel indisponible.');
  const b=parseBoard(raw);if(!b)throw new ApiError(502,'Contrat catalogue/devis/factures inattendu.');return b;
}
export async function executeCommercial(command:Command,io:BusinessIO={}){
  const options={fetcher:io.fetcher};
  const b=await getCommercial(options);
  if(isExtended(command))return executeExtended(b,command,options);
  let c:typeof command;try{c=validateCommand(b,command);}catch(e){throw new ApiError(409,e instanceof Error?e.message:'Commande invalide.');}
  const raw=await businessRequest(path,c,options,true);
  if(c.action==='commercial_offer_decide'){
    const o=parseOffer(raw);
    if(!o||o.id!==c.id||o.revision!==c.revision+1||o.pending!==null||
      (c.decision==='approve'&&o.current?.digest!==c.digest)||(c.decision==='archive'&&!o.archived))throw new UncertainWriteError();
    return 'Offre '+o.reference+' · décision enregistrée.';
  }
  if(c.action==='commercial_quote_decide'){
    const q=parseQuote(raw);if(!q||q.id!==c.id||q.revision!==c.revision+1||q.version.digest!==c.digest||q.state!==quoteTransitions[c.decision][1])throw new UncertainWriteError();
    return q.number+' · état serveur : '+q.state;
  }
  const i=parseInvoice(raw);
  if(!i)throw new UncertainWriteError();
  if(c.action==='invoice_create'){
    if(i.quote_id!==c.quote_id||i.state!=='draft'||i.kind!=='final'||i.revision!==1)throw new UncertainWriteError();
  }else if(i.id!==c.id||i.revision!==c.revision+1||
    (c.action==='invoice_issue'&&i.state!=='issued')||(c.action==='invoice_cancel'&&i.state!=='cancelled')||
    (c.action==='invoice_paid'&&(!i.paid||i.paid_on!==c.paid_on)))throw new UncertainWriteError();
  return (i.number??'Brouillon #'+i.id)+' · '+(i.paid?'règlement enregistré':i.state==='issued'?'facture émise':i.state==='cancelled'?'annulé':'créé');
}
export async function getCommercialPdf(ref:PdfRef,io:BusinessIO={}){
  if(!validId(ref.id)||!['commercial_pdf','invoice_pdf','credit_pdf'].includes(ref.action)||(ref.action==='commercial_pdf'&&!validId(ref.version_id)))throw new ApiError(400,'Référence PDF invalide.');
  const b=await getCommercial(io);
  const expected=ref.action==='commercial_pdf'?b.quotes.find(q=>q.id===ref.id&&q.version.id===ref.version_id):
    ref.action==='invoice_pdf'?b.invoices.find(i=>i.id===ref.id&&i.state==='issued'):
    b.invoices.flatMap(i=>i.credits).find(c=>c.id===ref.id);
  if(!expected)throw new ApiError(409,'Document indisponible ou version modifiée.');
  const payload=await businessRequest(path,ref,io);
  if(!record(payload)||!pdfNameValid(payload.filename)||typeof payload.data!=='string'||payload.data.length>40_000_000)throw new ApiError(502,'Réponse PDF invalide.');
  const name=ref.action==='commercial_pdf'?b.quotes.find(q=>q.id===ref.id)!.number+'-v'+b.quotes.find(q=>q.id===ref.id)!.version.seq+'.pdf':expected.number+'.pdf';
  if(payload.filename!==name)throw new ApiError(502,'Nom de document inattendu.');
  let bytes:Uint8Array<ArrayBuffer>;
  try{bytes=Uint8Array.from(atob(payload.data),c=>c.charCodeAt(0));}catch{throw new ApiError(502,'PDF illisible.');}
  if(String.fromCharCode(...bytes.slice(0,5))!=='%PDF-')throw new ApiError(502,'Document non PDF.');
  return {filename:name,bytes};
}

export async function lookupCommercialContact(email:string,io:BusinessIO={}):Promise<ContactRef>{
  const key=email.trim().toLowerCase();
  if(!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(key))throw new ApiError(400,'Email CRM invalide.');
  await requireOwner(io);
  const r=await businessRequest('/api/business/crm',{action:'lookup',entity:'contact',key},io);
  if(!record(r)||!record(r.row)||!validId(r.row.id)||!validId(r.row.revision)||r.row.email!==key||!(r.row.archived===0||r.row.archived===false))throw new ApiError(409,'Contact actif introuvable.');
  return {id:r.row.id,revision:r.row.revision,email:key};
}
async function executeExtended(b:ReturnType<typeof parseBoard> extends infer T?NonNullable<T>:never,command:ExtendedCommand,io:BusinessIO):Promise<string>{
  let c:ExtendedCommand;try{c=validateExtended(b,command);}catch(e){throw new ApiError(409,e instanceof Error?e.message:'Commande invalide.');}
  let body:object=c;
  if(c.action==='commercial_quote'){
    const current=await lookupCommercialContact(c.email,io);
    if(current.id!==c.contact_id||current.revision!==c.contact_revision)throw new ApiError(409,'Le contact CRM a changé. Relis le contact et prépare le devis.');
    const {email:_,...payload}=c;body=payload;
  }
  const raw=await businessRequest(path,body,io,true);
  if(c.action==='commercial_offer'){
    const o=parseOffer(raw);if(!o||o.reference!==c.reference||!o.pending||o.revision!==(c.revision??0)+1||c.id!==undefined&&o.id!==c.id)throw new UncertainWriteError();
    return 'Offre '+o.reference+' · version proposée à approuver.';
  }
  if(c.action==='commercial_quote'){
    const q=parseQuote(raw);if(!q||q.state!=='draft'||q.revision!==(c.revision??0)+1||c.id!==undefined&&q.id!==c.id||!record(q.version.data.customer)||q.version.data.customer.id!==c.contact_id)throw new UncertainWriteError();
    return q.number+' · brouillon enregistré. Vérifie les totaux serveur.';
  }
  if(c.action==='deposit_create'){
    const i=parseInvoice(raw);if(!i||i.quote_id!==c.quote_id||i.kind!=='deposit'||i.state!=='draft'||i.revision!==1)throw new UncertainWriteError();
    return 'Brouillon d’acompte #'+i.id+' · montant calculé par le serveur.';
  }
  if(c.action==='credit_issue'||c.action==='credit_refund'){
    const r=parseCredit(raw);
    if(!r||(c.action==='credit_issue'&&(r.data.invoice_id!==c.id||r.amount_cents!==c.amount_cents||r.data.reason!==c.reason))||(c.action==='credit_refund'&&(r.id!==c.id||!r.refunded||!record(raw)||raw.refunded_on!==c.refunded_on)))throw new UncertainWriteError();
    return r.number+' · '+(c.action==='credit_issue'?'avoir émis':'remboursement enregistré');
  }
  if(!record(raw)||!validId(raw.approval_id)||typeof raw.document!=='string'||typeof raw.to!=='string')throw new UncertainWriteError();
  const expected=c.action==='quote_send'?b.quotes.find(q=>q.id===c.id)?.number:c.action==='invoice_send'?b.invoices.find(i=>i.id===c.id)?.number:b.invoices.flatMap(i=>i.credits).find(cr=>cr.id===c.id)?.number;
  if(raw.document!==expected)throw new UncertainWriteError();
  return 'Demande #'+raw.approval_id+' créée pour '+raw.document+' · '+raw.to+' ; à valider dans le Centre de décisions. Aucun envoi confirmé.';
}
