import {useState,useRef,type FormEvent} from 'react';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {Textarea} from '@/components/ui/textarea';
import {NativeSelect,NativeSelectOption} from '@/components/ui/native-select';
import {record} from '@/features/missions/model';
import {money} from '@/features/pipeline/model';
import {lookupCommercialContact} from '@/api/commercial';
import {methods,type Board,type Offer,type Quote,type Invoice,type Credit,type PaymentMethod,type Snapshot} from './model';
import {euro,basisPoints,offerFormCommand,quoteFormCommand,availableCodes,depositCommand,creditCommand,refundCommand,sendCommand,activeSend,type OfferFields,type QuoteFields,type Line,type ContactRef} from './extended-model';
import type {Command} from './commands';
type Prepare=(c:()=>Command)=>void;
type Common={b:Board;disabled:boolean;prepare:Prepare};
const s=(x:unknown,f='')=>typeof x==='string'?x:f;
const n=(x:unknown,f=0)=>typeof x==='number'?x:f;
const euros=(x:unknown)=>typeof x==='number'?(x/100).toFixed(2):'';
const localDate=()=>{const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');};
function Field({label,value,onChange,type='text',required=false}:{label:string;value:string;onChange:(v:string)=>void;type?:string;required?:boolean}){return <label className="grid gap-1 text-sm">{label}<Input value={value} type={type} required={required} onChange={e=>onChange(e.target.value)}/></label>;}
function Choice({label,value,choices,onChange}:{label:string;value:string;choices:readonly (readonly [string,string])[];onChange:(v:string)=>void}){return <label className="grid gap-1 text-sm">{label}<NativeSelect value={value} onChange={e=>onChange(e.target.value)}>{choices.map(([v,l])=><NativeSelectOption key={v} value={v}>{l}</NativeSelectOption>)}</NativeSelect></label>;}
const choices=(v:readonly string[])=>v.map(x=>[x,x] as const);
export function OfferForm({b,o,disabled,prepare}:Common&{o?:Offer}){
  const d=o?.current?.data??{};
  const [reference,setReference]=useState(o?.reference??''),[name,setName]=useState(s(d.name)),[kind,setKind]=useState(s(d.kind,b.kinds[0]??'')),[description,setDescription]=useState(s(d.description)),[price,setPrice]=useState(euros(d.price_cents??0)),[tax,setTax]=useState(euros(d.tax_bps??0)),[agent,setAgent]=useState(s(d.agent,b.agents[0]??'')),[delay,setDelay]=useState(String(n(d.delay_hours,72))),[cost,setCost]=useState(euros(d.cost_cents)),[variants,setVariants]=useState(JSON.stringify(d.variants??[],null,2)),[options,setOptions]=useState(JSON.stringify(d.options??[],null,2)),[promos,setPromos]=useState(JSON.stringify(d.promotions??[],null,2));
  function submit(e:FormEvent){e.preventDefault();prepare(()=>offerFormCommand(b,reference,{name,kind,description,price_cents:euro(price),tax_bps:basisPoints(tax),agent,delay_hours:Number(delay),cost_cents:cost.trim()?euro(cost):null,variants:JSON.parse(variants),options:JSON.parse(options),promotions:JSON.parse(promos)} as OfferFields,o));}
  return <Card><CardHeader><CardTitle>{o?'Proposer une nouvelle version':'Nouvelle offre'}</CardTitle><CardDescription>La version ne devient pas approuvée par cette opération.</CardDescription></CardHeader><CardContent><form onSubmit={submit}><fieldset disabled={disabled||!b.kinds.length||!b.agents.length} className="grid gap-3">
    <div className="grid gap-2 sm:grid-cols-2">{o?<p className="text-sm">Référence : {reference}</p>:<Field label="Référence ASCII majuscule" value={reference} onChange={setReference} required/>}<Field label="Nom" value={name} onChange={setName} required/><Choice label="Type" value={kind} choices={choices(b.kinds)} onChange={setKind}/><Choice label="Agent" value={agent} choices={choices(b.agents)} onChange={setAgent}/><Field label="Prix HT (€)" value={price} onChange={setPrice} required/><Field label="TVA (%)" value={tax} onChange={setTax} required/><Field label="Coût estimé (€), vide si inconnu" value={cost} onChange={setCost}/><Field label="Délai (heures)" value={delay} onChange={setDelay} type="number" required/></div>
    <label className="grid gap-1 text-sm">Description<Textarea value={description} onChange={e=>setDescription(e.target.value)}/></label>
    <details className="rounded-lg border p-3"><summary className="cursor-pointer text-sm font-medium">Variantes, options et promotions</summary><p className="my-2 text-xs text-muted-foreground">Format JSON natif conservé. Variantes et options : code, name, price_cents, cost_cents (null si inconnu). Promotions : code, discount_bps, start_on, end_on. Les montants JSON sont en centimes.</p>{([['Variantes',variants,setVariants],['Options',options,setOptions],['Promotions',promos,setPromos]] as const).map(([label,v,set])=><label key={label} className="grid gap-1 text-sm mb-2">{label}<Textarea rows={4} value={v} onChange={e=>set(e.target.value)}/></label>)}</details>
    <div><Button type="submit">Préparer la proposition</Button></div></fieldset></form></CardContent></Card>;
}
type DraftLine={key:number;offer:string;quantity:string;discount:string;variant:string;options:string[];promotion:string};
const codeOf=(x:unknown)=>record(x)?s(x.code):'';
function initialLines(d:Snapshot):DraftLine[]{
  if(!Array.isArray(d.lines)||!d.lines.length)return [{key:1,offer:'',quantity:'1',discount:'0',variant:'',options:[],promotion:''}];
  return d.lines.map((l,i)=>{const r=record(l)?l:{};return {key:i+1,offer:String(r.offer_id)+':'+String(r.version_id),quantity:String(n(r.quantity,1)),discount:euros(r.manual_discount_bps??r.discount_bps??0),variant:codeOf(r.variant),options:Array.isArray(r.options)?r.options.map(codeOf):[],promotion:codeOf(r.promotion)};});
}
export function QuoteForm({b,q,disabled,prepare}:Common&{q?:Quote}){
  const d=q?.version.data??{},customer=record(d.customer)?d.customer:{},seller=record(d.seller)?d.seller:{},op=record(d.opportunity)?d.opportunity:null;
  const [email,setEmail]=useState(s(customer.email)),[contact,setContact]=useState<ContactRef|null>(null),[looking,setLooking]=useState(false),[error,setError]=useState('');
  const lookupLock=useRef(false);
  const [client,setClient]=useState<'pro'|'particulier'>(seller.client_type==='particulier'?'particulier':'pro'),[until,setUntil]=useState(s(d.valid_until)),[terms,setTerms]=useState(s(d.terms)),[delivery,setDelivery]=useState(s(d.delivery)),[fee,setFee]=useState(euros(d.fee_cents??0)),[tax,setTax]=useState(euros(d.fee_tax_bps??0)),[cost,setCost]=useState(euros(d.fee_cost_cents??(q?null:0))),[opportunity,setOpportunity]=useState(op?String(op.id)+':'+String(op.revision):'');
  const [lines,setLines]=useState(()=>initialLines(d)),nextKey=useRef(lines.length+1);
  const catalog=b.catalog.filter(o=>!o.archived&&o.current);
  function patch(key:number,p:Partial<DraftLine>){setLines(ls=>ls.map(l=>l.key===key?{...l,...p}:l));}
  async function lookup(){if(disabled||lookupLock.current)return;lookupLock.current=true;setLooking(true);setContact(null);setError('');try{setContact(await lookupCommercialContact(email));}catch(e){setError(e instanceof Error?e.message:'Contact introuvable.');}finally{lookupLock.current=false;setLooking(false);}}
  function submit(e:FormEvent){e.preventDefault();prepare(()=>{
    if(!contact||contact.email!==email.trim().toLowerCase())throw new Error('Recherche d’abord le contact CRM exact.');
    const [oid,rev]=opportunity.split(':').map(Number);
    const fields:QuoteFields={client_type:client,lines:lines.map(l=>{const [offer_id,version_id]=l.offer.split(':').map(Number);return {offer_id,version_id,quantity:Number(l.quantity),discount_bps:basisPoints(l.discount),variant:l.variant,options:l.options,promotion:l.promotion};}),valid_until:until,terms,delivery,fee_cents:euro(fee),fee_tax_bps:basisPoints(tax),fee_cost_cents:cost.trim()?euro(cost):null,opportunity:opportunity?{id:oid,revision:rev}:null};
    return quoteFormCommand(b,contact,fields,q);
  });}
  return <Card><CardHeader><CardTitle>{q?'Modifier le brouillon '+q.number:'Nouveau devis'}</CardTitle><CardDescription>Tarifs approuvés uniquement ; les totaux sont calculés par le serveur.</CardDescription></CardHeader><CardContent><form onSubmit={submit}><fieldset disabled={disabled||looking||b.legalMissing.length>0} className="grid gap-3">
    <div className="flex flex-wrap items-end gap-2"><label className="grid flex-1 gap-1 text-sm">Email du client CRM<Input type="email" required readOnly={!!q} value={email} onChange={e=>{setEmail(e.target.value);setContact(null);}}/></label><Button type="button" variant="outline" onClick={()=>void lookup()}>Rechercher le contact</Button></div>
    {contact&&<p className="text-sm">Contact #{contact.id} · révision {contact.revision} · {contact.email}</p>}{error&&<p role="alert" className="text-sm text-destructive">{error}</p>}
    <div className="grid gap-2 sm:grid-cols-2"><Choice label="Type de client" value={client} choices={ [['pro','Professionnel'],['particulier','Particulier']] } onChange={v=>setClient(v==='particulier'?'particulier':'pro')}/><Field label="Validité jusqu’au" type="date" value={until} onChange={setUntil} required/><Field label="Conditions" value={terms} onChange={setTerms}/><Field label="Livraison" value={delivery} onChange={setDelivery}/><Field label="Frais HT (€)" value={fee} onChange={setFee}/><Field label="TVA frais (%)" value={tax} onChange={setTax}/><Field label="Coût des frais (€), vide si inconnu" value={cost} onChange={setCost}/><Choice label="Opportunité" value={opportunity} choices={ [['','Sans opportunité'],...(opportunity&&!b.opportunities.some(o=>o.id+':'+o.revision===opportunity)?[[opportunity,'Révision périmée — choisir à nouveau'] as const]:[]),...b.opportunities.map(o=>[o.id+':'+o.revision,o.title+' · contact #'+o.contact_id] as const)] } onChange={setOpportunity}/></div>
    {lines.map((l,i)=>{const v=catalog.find(o=>o.id+':'+o.current?.id===l.offer)?.current;const data=v?.data??{};return <section key={l.key} className="grid gap-2 rounded-lg border p-3"><div className="flex justify-between items-center"><h3 className="font-medium">Ligne {i+1}</h3><Button type="button" size="sm" variant="outline" disabled={lines.length===1} onClick={()=>setLines(ls=>ls.filter(x=>x.key!==l.key))}>Retirer</Button></div><Choice label="Tarif validé" value={l.offer} choices={ [['','Choisir'],...(l.offer&&!v?[[l.offer,'Tarif périmé — choisir à nouveau'] as const]:[]),...catalog.map(o=>[o.id+':'+o.current!.id,s(o.current!.data.name)+' · '+money(n(o.current!.data.price_cents))+' · v'+o.current!.seq] as const)] } onChange={offer=>patch(l.key,{offer,variant:'',options:[],promotion:'',discount:'0'})}/><div className="grid gap-2 sm:grid-cols-2"><Field label="Quantité" type="number" value={l.quantity} onChange={quantity=>patch(l.key,{quantity})} required/><Field label="Remise (%)" value={l.discount} onChange={discount=>patch(l.key,{discount})}/><Choice label="Variante" value={l.variant} choices={ [['','Base'],...availableCodes(data,'variants').map(x=>[x.code,x.name??x.code] as const)] } onChange={variant=>patch(l.key,{variant})}/><Choice label="Promotion" value={l.promotion} choices={ [['','Aucune'],...availableCodes(data,'promotions').map(x=>[x.code,x.code] as const)] } onChange={promotion=>patch(l.key,{promotion})}/></div>
      {availableCodes(data,'options').map(x=><label className="flex gap-2 text-sm" key={x.code}><input type="checkbox" checked={l.options.includes(x.code)} onChange={e=>patch(l.key,{options:e.target.checked?[...l.options,x.code]:l.options.filter(k=>k!==x.code)})}/>{x.name??x.code}</label>)}
      {!v&&l.offer&&<p className="text-sm text-destructive">Le tarif n’est plus courant. Choisis explicitement une nouvelle version.</p>}</section>;})}
    <div className="flex flex-wrap gap-2"><Button type="button" variant="outline" disabled={lines.length>=30} onClick={()=>setLines(ls=>[...ls,{key:nextKey.current++,offer:'',quantity:'1',discount:'0',variant:'',options:[],promotion:''}])}>Ajouter une ligne</Button><Button type="submit" disabled={!contact}>Préparer le brouillon</Button></div>
  </fieldset></form></CardContent></Card>;
}
export function DepositForm({b,q,disabled,prepare}:Common&{q:Quote}){
  const [mode,setMode]=useState('percent'),[amount,setAmount]=useState('');
  return <form className="grid gap-2 rounded-lg border p-3" onSubmit={e=>{e.preventDefault();prepare(()=>depositCommand(b,q,mode==='percent'?basisPoints(amount):null,mode==='amount'?euro(amount):null));}}><fieldset disabled={disabled} className="grid gap-2"><h3 className="font-medium">Nouvel acompte</h3><Choice label="Mode" value={mode} choices={ [['percent','Pourcentage du devis'],['amount','Montant TTC en euros']] } onChange={setMode}/><Field label={mode==='percent'?'Pourcentage (%)':'Montant TTC (€)'} value={amount} onChange={setAmount} required/><p className="text-xs text-muted-foreground">Le serveur calcule le montant et contrôle le cumul des acomptes.</p><div><Button type="submit" variant="outline">Préparer l’acompte</Button></div></fieldset></form>;
}
export function CreditForm({b,i,disabled,prepare}:Common&{i:Invoice}){
  const [amount,setAmount]=useState(euros(i.due_cents)),[reason,setReason]=useState('');
  return <form className="grid gap-2 rounded-lg border p-3" onSubmit={e=>{e.preventDefault();prepare(()=>creditCommand(b,i,euro(amount),reason));}}><fieldset disabled={disabled} className="grid gap-2"><h3 className="font-medium">Émettre un avoir</h3><Field label="Montant TTC (€)" value={amount} onChange={setAmount} required/><Field label="Motif obligatoire" value={reason} onChange={setReason} required/><p className="text-xs text-muted-foreground">Numéro définitif et document immuable. Aucun remboursement déclenché.</p><div><Button type="submit" variant="outline">Préparer l’avoir</Button></div></fieldset></form>;
}
export function RefundForm({i,c,disabled,prepare}:{i:Invoice;c:Credit;disabled:boolean;prepare:Prepare}){
  const [date,setDate]=useState(localDate),[method,setMethod]=useState<PaymentMethod>('virement');
  return <form onSubmit={e=>{e.preventDefault();prepare(()=>refundCommand(i,c,date,method));}}><fieldset disabled={disabled} className="grid gap-2"><Field label="Date du remboursement déjà effectué" type="date" value={date} onChange={setDate} required/><Choice label="Moyen" value={method} choices={choices(methods)} onChange={v=>setMethod(v as PaymentMethod)}/><div><Button type="submit" variant="outline" size="sm">Préparer l’enregistrement du remboursement</Button></div></fieldset></form>;
}
export function SendButton({b,action,id,sends,disabled,prepare}:Common&{action:'quote_send'|'invoice_send'|'credit_send';id:number;sends:{approval_id:number;status:string}[]}){
  return <Button type="button" variant="outline" disabled={disabled||activeSend(sends)} onClick={()=>prepare(()=>sendCommand(b,action,id))}>Préparer l’envoi client</Button>;
}
