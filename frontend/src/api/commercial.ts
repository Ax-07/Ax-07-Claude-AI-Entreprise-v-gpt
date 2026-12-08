import {ApiError} from './agents.ts';
import {UncertainWriteError} from './owner-write.ts';
import {record,validId} from '../features/missions/model.ts';
import {businessRequest,type BusinessIO} from './business-read.ts';
import {parseBoard,parseOffer,parseQuote,parseInvoice,validateCommand,quoteTransitions,pdfNameValid,type Command,type PdfRef} from '../features/commercial/model.ts';
const path='/api/business/commercial';
export async function getCommercial(io:BusinessIO={}){
  const raw=await businessRequest(path,{action:'commercial_board'},io);
  if(record(raw)&&raw.mode==='demo')throw new ApiError(403,'Catalogue fictif isolé : aperçu réel indisponible.');
  const b=parseBoard(raw);if(!b)throw new ApiError(502,'Contrat catalogue/devis/factures inattendu.');return b;
}
export async function executeCommercial(command:Command,io:BusinessIO={}){
  const options={fetcher:io.fetcher};
  const b=await getCommercial(options);
  let c:Command;try{c=validateCommand(b,command);}catch(e){throw new ApiError(409,e instanceof Error?e.message:'Commande invalide.');}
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
