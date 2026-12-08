import {useRef,useState} from 'react';
import {useIsMutating} from '@tanstack/react-query';
import {RefreshCwIcon,FileTextIcon,PackageIcon,ReceiptIcon} from 'lucide-react';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {Badge} from '@/components/ui/badge';
import {Skeleton} from '@/components/ui/skeleton';
import {NativeSelect,NativeSelectOption} from '@/components/ui/native-select';
import {Table,TableHeader,TableBody,TableRow,TableHead,TableCell} from '@/components/ui/table';
import {pageHref} from '@/components/layout/navigation';
import {getCommercialPdf} from '@/api/commercial';
import {UncertainWriteError} from '@/api/owner-write';
import {money} from '@/features/pipeline/model';
import {record} from '@/features/missions/model';
import {useCommercial,useCommercialMutation} from './queries';
import {OfferForm,QuoteForm,DepositForm,CreditForm,RefundForm,SendButton} from './CommercialForms';
import {validateCommercial,commercialLabel,type Command} from './commands';
import {quoteLabels,quoteTransitions,decisionLabels,offerCommand,quoteCommand,invoiceDraft,invoiceCommand,methods,type Board,type Offer,type Quote,type Invoice,type Snapshot,type PdfRef,type PaymentMethod,type Send,type QuoteDecision} from './model';
const str=(x:unknown)=>typeof x==='string'?x:'—';
const cash=(x:unknown)=>typeof x==='number'&&Number.isFinite(x)?money(x):'—';
const customer=(d:Snapshot)=>record(d.customer)?d.customer:{};
const today=()=>{const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');};
const invoiceState=(i:Invoice)=>i.state==='draft'?'Brouillon':i.state==='cancelled'?'Annulé':i.paid?'Réglée':i.due_cents===0?'Émise · solde nul':'Émise · à régler';
function Sends({s}:{s:Send[]}){return <div className="flex flex-wrap gap-2 text-xs">{s.map(r=><a href={pageHref('decisions')} key={r.approval_id} className="text-primary underline">Envoi #{r.approval_id} · {r.status}</a>)}</div>;}
function SnapshotDetails({d}:{d:Snapshot}){
  return <details className="rounded-lg border p-3"><summary className="cursor-pointer text-sm font-medium">Contenu intégral de la version serveur</summary><pre className="mt-2 whitespace-pre-wrap wrap-anywhere text-xs">{JSON.stringify(d,null,2)}</pre></details>;
}
function Document({d}:{d:Snapshot}){
  const c=customer(d);
  return <div className="grid gap-3">
    <div><h3 className="font-medium">Client</h3><p className="text-sm wrap-anywhere">{str(c.name)} · {str(c.email)}</p><p className="text-sm text-muted-foreground">{str(c.address)}</p></div>
    {Array.isArray(d.lines)&&d.lines.length>0&&<Table><TableHeader><TableRow>{['Désignation','Quantité','Prix unitaire','Total TTC'].map(l=><TableHead key={l} scope="col">{l}</TableHead>)}</TableRow></TableHeader><TableBody>{d.lines.map((l,i)=>record(l)?<TableRow key={i}><TableCell className="whitespace-normal">{str(l.name)}</TableCell><TableCell>{typeof l.quantity==='number'?l.quantity:'—'}</TableCell><TableCell>{cash(l.unit_cents)}</TableCell><TableCell>{cash(l.total_cents)}</TableCell></TableRow>:null)}</TableBody></Table>}
    <dl className="grid grid-cols-[1fr_auto] gap-1 text-sm"><dt>Total HT</dt><dd>{cash(d.net_cents)}</dd><dt>TVA</dt><dd>{cash(d.tax_cents)}</dd><dt className="font-semibold">Total TTC</dt><dd className="font-semibold">{cash(d.total_cents)}</dd></dl>
    {typeof d.terms==='string'&&d.terms&&<p className="whitespace-pre-wrap text-sm">Conditions : {d.terms}</p>}
    {record(d.seller)&&Array.isArray(d.seller.mentions)&&<div className="text-xs text-muted-foreground whitespace-pre-wrap">{d.seller.mentions.filter(m=>typeof m==='string').join('\n')}</div>}
    <SnapshotDetails d={d}/>
  </div>;
}
type Prepare=(c:()=>Command)=>void;
function OfferDetail({b,o,disabled,prepare}:{b:Board;o:Offer;disabled:boolean;prepare:Prepare}){
  return <Card><CardHeader><CardTitle>{o.reference}</CardTitle><CardDescription>Révision {o.revision} · {o.archived?'Archivée':'Active ou en attente'}</CardDescription></CardHeader><CardContent className="grid gap-3">
    {([['Version approuvée',o.current],['Version proposée',o.pending]] as const).map(([label,v])=>v&&<section key={label} className="grid gap-2 rounded-lg border p-3"><h3 className="font-medium">{label} · v{v.seq}</h3><p>{str(v.data.name)} · {cash(v.data.price_cents)}</p><p className="text-sm whitespace-pre-wrap">{str(v.data.description)}</p><SnapshotDetails d={v.data}/></section>)}
    {!o.archived&&!o.pending&&<OfferForm key={o.id+':'+o.revision} b={b} o={o} disabled={disabled} prepare={prepare}/>}
    {!o.archived&&<div className="flex flex-wrap gap-2">{o.pending?(['approve','reject'] as const).map(d=><Button key={d} variant={d==='approve'?'default':'outline'} type="button" disabled={disabled} onClick={()=>prepare(()=>offerCommand(o,d))}>{d==='approve'?'Approuver la version':'Refuser'}</Button>):o.current&&<Button variant="outline" type="button" disabled={disabled} onClick={()=>prepare(()=>offerCommand(o,'archive'))}>Archiver</Button>}</div>}
  </CardContent></Card>;
}
function QuoteDetail({q,b,disabled,prepare,pdf}:{q:Quote;b:Board;disabled:boolean;prepare:Prepare;pdf:(r:PdfRef)=>void}){
  const [service,setService]=useState(today);
  const op=q.version.data.opportunity;
  return <Card><CardHeader><CardTitle>{q.number} · {quoteLabels[q.state]}</CardTitle><CardDescription>Version {q.version.seq} · révision {q.revision} · valable jusqu’au {str(q.version.data.valid_until)}</CardDescription></CardHeader><CardContent className="grid gap-3">
    <Document d={q.version.data}/>{record(op)&&<p className="text-sm">Opportunité liée : {str(op.title)} · <a className="text-primary underline" href={pageHref('pipeline')}>Pipeline</a></p>}
    {q.state==='draft'&&<QuoteForm b={b} q={q} disabled={disabled} prepare={prepare}/>}
    <Sends s={q.sends}/><div className="flex flex-wrap gap-2"><Button variant="outline" type="button" disabled={disabled} onClick={()=>pdf({action:'commercial_pdf',id:q.id,version_id:q.version.id})}>Télécharger le PDF</Button>{['validated','accepted'].includes(q.state)&&<SendButton b={b} action="quote_send" id={q.id} sends={q.sends} disabled={disabled} prepare={prepare}/>}{(Object.keys(quoteTransitions) as QuoteDecision[]).filter(d=>quoteTransitions[d][0]===q.state).map(d=><Button key={d} type="button" variant={d==='refuse'||d==='revise'?'outline':'default'} disabled={disabled} onClick={()=>prepare(()=>quoteCommand(q,d))}>{decisionLabels[d]}</Button>)}</div>
    {q.state==='accepted'&&<DepositForm b={b} q={q} disabled={disabled} prepare={prepare}/>}
    {q.state==='accepted'&&<div className="grid gap-2 border-t pt-3"><h3 className="font-medium">Facture finale</h3><label className="grid gap-1 text-sm">Date de prestation<Input type="date" disabled={disabled} value={service} onChange={e=>setService(e.target.value)}/></label><div><Button type="button" disabled={disabled} onClick={()=>prepare(()=>invoiceDraft(b,q,service))}>Préparer le brouillon de facture</Button></div><p className="text-xs text-muted-foreground">Le serveur vérifie les acomptes et l’absence de facture finale active. Aucun numéro définitif avant émission.</p></div>}
  </CardContent></Card>;
}
function InvoiceDetail({i,b,disabled,prepare,pdf}:{i:Invoice;b:Board;disabled:boolean;prepare:Prepare;pdf:(r:PdfRef)=>void}){
  const [paidOn,setPaidOn]=useState(today),[method,setMethod]=useState<PaymentMethod>('virement');
  return <Card><CardHeader><CardTitle>{i.number??'Brouillon #'+i.id} · {invoiceState(i)}</CardTitle><CardDescription>{i.kind==='deposit'?'Acompte':'Facture finale'} · devis #{i.quote_id} · révision {i.revision}</CardDescription></CardHeader><CardContent className="grid gap-3">
    <Document d={i.data}/><dl className="grid grid-cols-[1fr_auto] gap-1 text-sm"><dt>Acomptes déduits</dt><dd>{money(i.deposits_cents)}</dd><dt>Avoirs</dt><dd>{money(i.credited_cents)}</dd><dt>Montant dû après déductions</dt><dd>{money(i.due_cents)}</dd></dl>
    {i.paid&&<p className="text-sm">Règlement enregistré le {i.paid_on}.</p>}<Sends s={i.sends}/>
    <div className="flex flex-wrap gap-2">{i.state==='draft'&&<><Button type="button" disabled={disabled} onClick={()=>prepare(()=>invoiceCommand(b,i,'invoice_issue'))}>Émettre</Button><Button variant="outline" type="button" disabled={disabled} onClick={()=>prepare(()=>invoiceCommand(b,i,'invoice_cancel'))}>Annuler le brouillon</Button></>}{i.state==='issued'&&<Button variant="outline" type="button" disabled={disabled} onClick={()=>pdf({action:'invoice_pdf',id:i.id})}>Télécharger le PDF</Button>}</div>
    {i.state==='issued'&&!i.paid&&i.due_cents>0&&<div className="grid gap-2 border-t pt-3"><h3 className="font-medium">Règlement reçu hors application</h3><p className="text-sm">Montant intégral attendu : {money(i.due_cents)}. Aucun paiement n’est déclenché.</p><div className="grid gap-2 sm:grid-cols-2"><label className="grid gap-1 text-sm">Date du règlement<Input type="date" max={today()} value={paidOn} disabled={disabled} onChange={e=>setPaidOn(e.target.value)}/></label><label className="grid gap-1 text-sm">Moyen<NativeSelect value={method} disabled={disabled} onChange={e=>{if(methods.includes(e.target.value as PaymentMethod))setMethod(e.target.value as PaymentMethod);}}>{methods.map(m=><NativeSelectOption key={m} value={m}>{m}</NativeSelectOption>)}</NativeSelect></label></div><div><Button type="button" disabled={disabled} onClick={()=>prepare(()=>invoiceCommand(b,i,'invoice_paid',paidOn,method))}>Préparer l’enregistrement du règlement</Button></div></div>}
    {i.state==='issued'&&<div className="flex gap-2"><SendButton b={b} action="invoice_send" id={i.id} sends={i.sends} disabled={disabled} prepare={prepare}/></div>}
    {i.state==='issued'&&i.due_cents>0&&<CreditForm b={b} i={i} disabled={disabled} prepare={prepare}/>}
    <h3 className="font-medium">Avoirs</h3>{!i.credits.length&&<p className="text-sm text-muted-foreground">Aucun avoir.</p>}{i.credits.map(c=><div key={c.id} className="grid gap-2 rounded-lg border p-3"><p className="text-sm">{c.number} · {money(c.amount_cents)} · {c.refunded?'Remboursé':'Remboursement non enregistré'}</p><p className="text-sm">{str(c.data.reason)}</p><Sends s={c.sends}/><SnapshotDetails d={c.data}/><div><Button type="button" size="sm" variant="outline" disabled={disabled} onClick={()=>pdf({action:'credit_pdf',id:c.id})}>PDF de l’avoir</Button> <SendButton b={b} action="credit_send" id={c.id} sends={c.sends} disabled={disabled} prepare={prepare}/></div>{i.paid&&!c.refunded&&<RefundForm i={i} c={c} disabled={disabled} prepare={prepare}/>}</div>)}
  </CardContent></Card>;
}
type Tab='catalog'|'quotes'|'invoices';
const tabs=[['catalog','Catalogue',PackageIcon],['quotes','Devis',FileTextIcon],['invoices','Factures',ReceiptIcon]] as const;
export default function CommercialPage(){
  const q=useCommercial(),m=useCommercialMutation(),writing=useIsMutating({mutationKey:['commercial-write']})>0;
  const b=q.isSuccess?q.data:null;
  const [tab,setTab]=useState<Tab>('catalog'),[search,setSearch]=useState(''),[page,setPage]=useState(1),[selected,setSelected]=useState<number|null>(null),[intent,setIntent]=useState<Command|null>(null),[checked,setChecked]=useState(false),[uncertain,setUncertain]=useState(false),[checking,setChecking]=useState(false),[downloading,setDownloading]=useState(false),[feedback,setFeedback]=useState<{error:boolean;message:string}|null>(null);
  const [creating,setCreating]=useState(false),[formVersion,setFormVersion]=useState(0);
  const lock=useRef(false),busy=m.isPending||writing||checking||downloading;
  const disabled=busy||uncertain||!!intent||!b;
  let valid=false;try{if(b&&intent){validateCommercial(b,intent);valid=true;}}catch{/* confirmation périmée */}
  function error(message:string){setFeedback({error:true,message});}
  const prepare:Prepare=make=>{if(disabled||lock.current)return;try{setIntent(make());setChecked(false);setFeedback(null);}catch(e){error(e instanceof Error?e.message:'Commande invalide.');}};
  async function confirm(){if(!intent||!checked||!valid||busy||lock.current||uncertain)return;lock.current=true;try{setFeedback({error:false,message:await m.mutateAsync(intent)});setCreating(false);setFormVersion(v=>v+1);}catch(e){if(e instanceof UncertainWriteError)setUncertain(true);error(e instanceof Error?e.message:'Opération non confirmée.');}finally{setIntent(null);setChecked(false);m.reset();lock.current=false;}}
  async function reread(){if(lock.current||busy)return;lock.current=true;setChecking(true);try{const r=await q.refetch();if(r.isSuccess){setUncertain(false);error('Données relues. Vérifie le document avant toute nouvelle tentative.');}else error('Relecture impossible.');}finally{setChecking(false);lock.current=false;}}
  async function pdf(ref:PdfRef){if(disabled||lock.current)return;lock.current=true;setDownloading(true);try{const r=await getCommercialPdf(ref);const url=URL.createObjectURL(new Blob([r.bytes],{type:'application/pdf'}));try{const a=document.createElement('a');a.href=url;a.download=r.filename;document.body.append(a);a.click();a.remove();}finally{window.setTimeout(()=>URL.revokeObjectURL(url),60_000);}}catch(e){error(e instanceof Error?e.message:'Téléchargement impossible.');}finally{setDownloading(false);lock.current=false;}}
  const term=search.trim().toLowerCase();
  const match=(...v:unknown[])=>v.some(x=>typeof x==='string'&&x.toLowerCase().includes(term));
  const rows=!b?[]:tab==='catalog'?b.catalog.filter(o=>match(o.reference,o.current?.data.name,o.pending?.data.name)).map(o=>({id:o.id,label:o.reference+' · '+str((o.current??o.pending)?.data.name),status:o.archived?'Archivée':o.pending?'Version à décider':o.current?'Approuvée':'Sans version active',amount:cash((o.current??o.pending)?.data.price_cents)})):tab==='quotes'?b.quotes.filter(q=>match(q.number,customer(q.version.data).name,customer(q.version.data).email,quoteLabels[q.state])).map(q=>({id:q.id,label:q.number+' · '+str(customer(q.version.data).name),status:quoteLabels[q.state],amount:cash(q.version.data.total_cents)})):b.invoices.filter(i=>match(i.number??'#'+i.id,customer(i.data).name,customer(i.data).email,invoiceState(i))).map(i=>({id:i.id,label:(i.number??'Brouillon #'+i.id)+' · '+str(customer(i.data).name),status:invoiceState(i),amount:cash(i.data.total_cents)}));
  const currentPage=Math.min(page,Math.max(1,Math.ceil(rows.length/25)));
  const o=tab==='catalog'?b?.catalog.find(o=>o.id===selected):undefined;
  const quote=tab==='quotes'?b?.quotes.find(q=>q.id===selected):undefined;
  const invoice=tab==='invoices'?b?.invoices.find(i=>i.id===selected):undefined;
  return <main id="main" tabIndex={-1} className="grid min-w-0 content-start gap-4">
    <header className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-sm text-muted-foreground">Ventes / Documents commerciaux</p><h1 className="text-3xl font-semibold">Catalogue, devis et factures</h1><p className="text-sm text-muted-foreground">Versions et montants calculés par le serveur</p></div><Button type="button" variant="outline" disabled={busy||q.isFetching} onClick={()=>void q.refetch()}><RefreshCwIcon className="size-4" aria-hidden="true"/>Actualiser</Button></header>
    {q.isPending&&<Skeleton className="h-48" aria-label="Chargement commercial"/>}{q.isError&&<p role="alert" className="rounded-lg border border-destructive p-3">{q.error.message}</p>}
    {b&&<>
      {b.legalMissing.length>0&&<Card className="border-destructive"><CardContent className="grid gap-2"><strong>Profil légal incomplet</strong><p className="text-sm">{b.legalMissing.join(' · ')}</p><a className="text-primary underline text-sm" href={pageHref('settings')}>Compléter les paramètres</a></CardContent></Card>}
      <section className="grid grid-cols-2 gap-3 xl:grid-cols-3">{[['Offres du catalogue',b.catalog.length],['Devis',b.quotes.length],['Factures chargées',b.invoices.length]].map(([l,v])=><Card size="sm" key={l}><CardHeader><CardDescription>{l}</CardDescription><CardTitle className="text-2xl">{v}</CardTitle></CardHeader></Card>)}</section>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Documents commerciaux">{tabs.map(([t,l,Icon])=><Button key={t} type="button" variant={tab===t?'default':'outline'} aria-pressed={tab===t} disabled={busy||!!intent||uncertain} onClick={()=>{setTab(t);setCreating(false);setSelected(null);setPage(1);setSearch('');}}><Icon className="size-4" aria-hidden="true"/>{l}</Button>)}</div>
      {tab!=='invoices'&&<div><Button type="button" disabled={disabled} onClick={()=>{setCreating(v=>!v);setSelected(null);}}>{creating?'Fermer le formulaire':tab==='catalog'?'Nouvelle offre':'Nouveau devis'}</Button></div>}
      {creating&&tab==='catalog'&&<OfferForm key={formVersion} b={b} disabled={disabled} prepare={prepare}/>}
      {creating&&tab==='quotes'&&<QuoteForm key={formVersion} b={b} disabled={disabled} prepare={prepare}/>}
      <Card><CardContent className="grid gap-3"><label className="grid gap-1 text-sm">Rechercher<Input value={search} disabled={busy||!!intent||uncertain} onChange={e=>{setSearch(e.target.value);setPage(1);setSelected(null);}} placeholder="Référence, nom, état…"/></label>
        <p className="text-xs text-muted-foreground">{tab==='invoices'?'Factures : les 500 plus récentes au maximum. ':''}Recherche sur les documents chargés.</p>
        <Table><TableHeader><TableRow>{['Document','État','Montant','Action'].map(l=><TableHead scope="col" key={l}>{l}</TableHead>)}</TableRow></TableHeader><TableBody>{rows.slice((currentPage-1)*25,currentPage*25).map(r=><TableRow key={r.id}><TableCell className="whitespace-normal">{r.label}</TableCell><TableCell><Badge variant="outline">{r.status}</Badge></TableCell><TableCell>{r.amount}</TableCell><TableCell><Button type="button" variant="outline" size="sm" aria-pressed={selected===r.id} disabled={busy||!!intent||uncertain} onClick={()=>{setCreating(false);setSelected(r.id);}}>Examiner</Button></TableCell></TableRow>)}{!rows.length&&<TableRow><TableCell colSpan={4}>Aucun résultat.</TableCell></TableRow>}</TableBody></Table>
        <div className="flex flex-wrap justify-between items-center gap-2"><p role="status" className="text-sm text-muted-foreground">{rows.length} résultat(s) · page {currentPage}/{Math.max(1,Math.ceil(rows.length/25))}</p><div className="flex gap-2"><Button type="button" size="sm" variant="outline" disabled={disabled||currentPage===1} onClick={()=>{setPage(currentPage-1);setSelected(null);}}>Précédent</Button><Button type="button" size="sm" variant="outline" disabled={disabled||currentPage*25>=rows.length} onClick={()=>{setPage(currentPage+1);setSelected(null);}}>Suivant</Button></div></div>
      </CardContent></Card>
      {tab==='catalog'&&b.legacy.length>0&&<Card><CardHeader><CardTitle>Offres historiques non projetées</CardTitle></CardHeader><CardContent className="grid gap-1 text-sm">{b.legacy.map(o=><p key={o.id}>{o.name} · #{o.id}</p>)}<a className="text-primary underline" href="/#commercial">Importer une offre dans le catalogue historique</a></CardContent></Card>}
      {o&&<OfferDetail b={b} o={o} disabled={disabled} prepare={prepare}/>}
      {quote&&<QuoteDetail key={quote.id+':'+quote.revision} q={quote} b={b} disabled={disabled} prepare={prepare} pdf={r=>void pdf(r)}/>}
      {invoice&&<InvoiceDetail key={invoice.id+':'+invoice.revision} i={invoice} b={b} disabled={disabled} prepare={prepare} pdf={r=>void pdf(r)}/>}
    </>}
    {intent&&<Card className="border-primary"><CardHeader><CardTitle>Confirmer : {commercialLabel(intent)}</CardTitle></CardHeader><CardContent className="grid gap-3">
      <p className="text-sm">{['quote_send','invoice_send','credit_send'].includes(intent.action)?'Le PDF sera figé au coffre et une demande d’envoi créée dans le Centre de décisions. Rien ne part avant ta validation.':intent.action==='credit_issue'?'L’avoir recevra un numéro définitif ; il sera immuable.':intent.action==='credit_refund'?'Confirme uniquement un remboursement déjà effectué hors application.':intent.action==='invoice_issue'?'Numéro définitif attribué à l’émission ; correction uniquement par avoir.':intent.action==='invoice_paid'?'Confirme uniquement un règlement effectivement reçu, pour le montant intégral affiché.':intent.action==='commercial_quote_decide'&&intent.decision==='accept'?'Confirme uniquement un accord réel du client. L’opportunité liée peut devenir gagnée.':intent.action==='commercial_quote_decide'&&intent.decision==='refuse'?'Confirme uniquement un refus réel du client. Le serveur peut clôturer l’opportunité liée.':'La version et les règles métier sont vérifiées par le serveur.'} Aucun envoi ni paiement déclenché.</p>
      <pre className="rounded-lg border p-3 whitespace-pre-wrap wrap-anywhere text-xs">{JSON.stringify(intent,null,2)}</pre>
      <label className="flex gap-2 items-start text-sm"><input type="checkbox" className="mt-1 accent-primary" checked={checked} disabled={busy||!valid} onChange={e=>setChecked(e.target.checked)}/>J’ai examiné le document exact et je confirme cette opération.</label>{!valid&&<p role="alert" className="text-destructive text-sm">Document modifié ou indisponible. Annule et relis-le.</p>}<div className="flex gap-2"><Button type="button" disabled={!checked||!valid||busy} onClick={()=>void confirm()}>Confirmer</Button><Button type="button" variant="outline" disabled={busy} onClick={()=>{setIntent(null);setChecked(false);}}>Annuler</Button></div>
    </CardContent></Card>}
    {feedback&&<p role={feedback.error?'alert':'status'} className="rounded-lg border p-3 text-sm">{feedback.message}</p>}
    {uncertain&&<Card className="border-destructive"><CardContent className="grid gap-2"><strong>Résultat non confirmé</strong><p className="text-sm">Vérifie les documents avant toute nouvelle opération. Aucun renvoi automatique.</p><Button type="button" variant="outline" disabled={busy} onClick={()=>void reread()}>Relire les documents</Button></CardContent></Card>}
    <Card><CardContent className="grid gap-2"><h2 className="font-medium">Fonctions avancées</h2><p className="text-sm text-muted-foreground">Import et duplication des offres historiques, contrôle qualité détaillé, historiques et téléchargement des versions antérieures : cockpit historique. Les envois préparés ici restent soumis au Centre de décisions.</p><a className="text-primary underline text-sm" href="/#commercial">Ouvrir le module historique complet</a></CardContent></Card>
  </main>;
}
