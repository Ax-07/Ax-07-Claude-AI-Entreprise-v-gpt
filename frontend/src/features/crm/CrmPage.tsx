import {useState,useRef,type FormEvent,type ReactNode} from 'react';
import {useIsMutating} from '@tanstack/react-query';
import {UsersIcon,Building2Icon,RefreshCwIcon,SearchIcon,PlusIcon} from 'lucide-react';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {Badge} from '@/components/ui/badge';
import {NativeSelect,NativeSelectOption} from '@/components/ui/native-select';
import {Table,TableHeader,TableBody,TableRow,TableHead,TableCell} from '@/components/ui/table';
import {Skeleton} from '@/components/ui/skeleton';
import {UncertainWriteError} from '@/api/owner-write';
import {useContacts,useOrganizations,useCrmMutation} from './queries';
import {defaultContacts,defaultOrgs,kinds,statuses,orgKinds,emptyDraft,contactDraft,prepareContact,prepareTags,prepareArchive,prepareOpposition,prepareOrganization,commandLabels,type Contact,type ContactOptions,type OrgOptions,type CrmCommand,type Draft} from './model';

function FieldSelect({label,value,values,onChange,disabled=false}:{label:string;value:string;values:readonly (readonly [string,string])[];onChange:(s:string)=>void;disabled?:boolean}){
  return <label className="grid gap-1 text-sm">{label}<NativeSelect value={value} disabled={disabled} onChange={e=>onChange(e.target.value)}>{values.map(([v,t])=><NativeSelectOption key={v} value={v}>{t}</NativeSelectOption>)}</NativeSelect></label>;
}
const choice=(values:readonly string[])=>values.map(v=>[v,v] as const);
function Pager({page,total,size,next,onPage,disabled}:{page:number;total:number;size:number;next:boolean;onPage:(n:number)=>void;disabled:boolean}){
  return <div className="flex flex-wrap items-center justify-between gap-2"><p role="status" className="text-sm text-muted-foreground">{total} résultat(s) · page {page} / {Math.max(1,Math.ceil(total/size))}</p><div className="flex gap-2"><Button type="button" size="sm" variant="outline" disabled={disabled||page<=1} onClick={()=>onPage(page-1)}>Précédent</Button><Button type="button" size="sm" variant="outline" disabled={disabled||!next} onClick={()=>onPage(page+1)}>Suivant</Button></div></div>;
}
function DataTable({headers,rows,empty}:{headers:string[];rows:{id:number;cells:ReactNode[]}[];empty:string}){
  return <Table><TableHeader><TableRow>{headers.map(h=><TableHead scope="col" key={h}>{h}</TableHead>)}</TableRow></TableHeader><TableBody>{rows.length?rows.map(r=><TableRow key={r.id}>{r.cells.map((c,i)=><TableCell className="whitespace-normal align-top" key={i}>{c}</TableCell>)}</TableRow>):<TableRow><TableCell colSpan={headers.length}>{empty}</TableCell></TableRow>}</TableBody></Table>;
}
function ContactForm({contact,disabled,onPrepare,onError}:{contact?:Contact;disabled:boolean;onPrepare:(c:CrmCommand)=>void;onError:(s:string)=>void}){
  const [draft,setDraft]=useState<Draft>(()=>contact?contactDraft(contact):emptyDraft());
  const field=(k:keyof Draft['profile'],v:string)=>setDraft(d=>({...d,profile:{...d.profile,[k]:v}}));
  const submit=(e:FormEvent)=>{e.preventDefault();try{onPrepare(prepareContact(draft,contact));}catch(e){onError(e instanceof Error?e.message:'Fiche invalide.');}};
  return <form onSubmit={submit} className="grid gap-3"><fieldset disabled={disabled} className="grid gap-3 disabled:opacity-70">
    <div className="grid gap-2 sm:grid-cols-2"><label className="grid gap-1 text-sm">Email<Input type="email" required readOnly={!!contact} value={draft.email} onChange={e=>setDraft({...draft,email:e.target.value})}/></label>
    <label className="grid gap-1 text-sm">Nom<Input maxLength={200} value={draft.name} onChange={e=>setDraft({...draft,name:e.target.value})}/></label></div>
    <div className="grid gap-2 sm:grid-cols-2">{([['first_name','Prénom'],['function','Fonction'],['phone','Téléphone'],['sector','Secteur']] as const).map(([k,l])=><label key={k} className="grid gap-1 text-sm">{l}<Input value={draft.profile[k]} onChange={e=>field(k,e.target.value)}/></label>)}</div>
    <div className="grid gap-2 sm:grid-cols-2"><FieldSelect label="Type" value={draft.profile.kind} values={choice(kinds)} onChange={v=>field('kind',v)} disabled={disabled}/><FieldSelect label="Statut" value={draft.profile.status} values={choice(statuses)} onChange={v=>field('status',v)} disabled={disabled}/></div>
    <p className="text-xs text-muted-foreground">{contact?'Email immuable ; entreprise et autres champs non modifiés par ce formulaire.':'Création sans entreprise associée. Le rattachement et les champs avancés restent disponibles dans le cockpit.'}</p>
    <div><Button type="submit" disabled={disabled}>{contact?'Préparer la modification':'Préparer la création'}</Button></div>
  </fieldset></form>;
}
function ContactDetail({c,disabled,onPrepare,onError}:{c:Contact;disabled:boolean;onPrepare:(cmd:CrmCommand)=>void;onError:(s:string)=>void}){
  const [tags,setTags]=useState(c.tags.join(', '));
  function run(make:()=>CrmCommand){try{onPrepare(make());}catch(e){onError(e instanceof Error?e.message:'Commande invalide.');}}
  return <Card><CardHeader><CardTitle className="wrap-anywhere">{c.first_name} {c.name||c.email}</CardTitle><CardDescription>{c.email} · révision {c.revision} · source {c.source}</CardDescription>
    <div className="flex flex-wrap gap-1"><Badge variant={c.opposed?'destructive':'outline'}>{c.opposed?'Opposition STOP':'Sans opposition enregistrée'}</Badge>{c.archived&&<Badge variant="secondary">Archivé</Badge>}</div></CardHeader>
    <CardContent className="grid gap-3"><p className="text-sm">Entreprise : {c.organization_name||'—'} {c.organization_archived?'(archivée)':''}</p>
      {!c.archived&&<><ContactForm contact={c} disabled={disabled} onPrepare={onPrepare} onError={onError}/>
        <label className="grid gap-1 text-sm">Tags (séparés par des virgules)<Input value={tags} disabled={disabled} onChange={e=>setTags(e.target.value)}/></label>
        <div><Button type="button" variant="outline" disabled={disabled} onClick={()=>run(()=>prepareTags(c,tags))}>Préparer les tags</Button></div></>}
      {c.archived&&<dl className="grid gap-1 text-sm"><dt>Type / statut</dt><dd>{c.kind} · {c.status}</dd><dt>Tags</dt><dd>{c.tags.join(', ')||'—'}</dd><dt>Fonction / téléphone</dt><dd>{c.function||'—'} · {c.phone||'—'}</dd></dl>}
      <div className="flex flex-wrap gap-2">{!c.opposed&&<Button type="button" variant="destructive" disabled={disabled} onClick={()=>run(()=>prepareOpposition(c))}>Enregistrer un STOP</Button>}{!c.archived&&<Button type="button" variant="outline" disabled={disabled} onClick={()=>run(()=>prepareArchive(c))}>Archiver</Button>}</div>
      <p className="text-xs text-muted-foreground">Absence d'opposition ne signifie pas autorisation de prospecter. Les preuves et droits RGPD restent dans le cockpit.</p>
    </CardContent></Card>;
}
function OrgForm({disabled,onPrepare,onError}:{disabled:boolean;onPrepare:(c:CrmCommand)=>void;onError:(s:string)=>void}){
  const [name,setName]=useState(''),[kind,setKind]=useState('entreprise'),[sector,setSector]=useState('');
  return <form className="grid gap-3" onSubmit={e=>{e.preventDefault();try{onPrepare(prepareOrganization(name,kind,sector));}catch(e){onError(e instanceof Error?e.message:'Entreprise invalide.');}}}>
    <fieldset disabled={disabled} className="grid gap-2"><label className="grid gap-1 text-sm">Nom<Input value={name} required onChange={e=>setName(e.target.value)}/></label><FieldSelect label="Type" value={kind} values={choice(orgKinds)} onChange={setKind} disabled={disabled}/><label className="grid gap-1 text-sm">Secteur<Input value={sector} onChange={e=>setSector(e.target.value)}/></label><div><Button type="submit" disabled={disabled}>Préparer la création</Button></div></fieldset></form>;
}
export default function CrmPage(){
  const [tab,setTab]=useState<'contacts'|'organizations'>('contacts');
  const [co,setCo]=useState<ContactOptions>(defaultContacts),[oo,setOo]=useState<OrgOptions>(defaultOrgs);
  const [search,setSearch]=useState(''),[selected,setSelected]=useState<number|null>(null),[create,setCreate]=useState(false),[formVersion,setFormVersion]=useState(0);
  const [intent,setIntent]=useState<CrmCommand|null>(null),[checked,setChecked]=useState(false);
  const [feedback,setFeedback]=useState<{error:boolean;message:string}|null>(null),[uncertain,setUncertain]=useState(false),[checking,setChecking]=useState(false);
  const cq=useContacts(co,tab==='contacts'),oq=useOrganizations(oo,tab==='organizations');
  const mutation=useCrmMutation(),lock=useRef(false),writing=useIsMutating({mutationKey:['crm-write']})>0;
  const busy=mutation.isPending||writing||checking;
  const q=tab==='contacts'?cq:oq;
  const ready=q.isSuccess&&!q.isError;
  const contacts=cq.isSuccess?cq.data.rows:[],orgs=oq.isSuccess?oq.data.rows:[];
  const c=contacts.find(r=>r.id===selected);
  const valid=ready&&!!intent&&(!('revision' in intent)||contacts.some(r=>r.id===intent.id&&r.revision===intent.revision&&!r.archived))&&
    (intent?.action!=='suppress'||contacts.some(r=>r.email===intent.email&&!r.opposed));
  const disabled=busy||uncertain||!!intent||!ready;
  function changeContact(p:Partial<ContactOptions>){setCo(v=>({...v,...p,page:1}));setSelected(null);}
  function changeOrg(p:Partial<OrgOptions>){setOo(v=>({...v,...p,page:1}));}
  function error(message:string){setFeedback({error:true,message});}
  function prepare(c:CrmCommand){if(disabled||lock.current)return;setIntent(c);setChecked(false);setFeedback(null);}
  function switchTab(t:'contacts'|'organizations'){setTab(t);setSelected(null);setCreate(false);setSearch(t==='contacts'?co.query:oo.query);}
  async function confirm(){
    if(!intent||!valid||!checked||busy||lock.current||uncertain)return;
    lock.current=true;
    try{setFeedback({error:false,message:await mutation.mutateAsync(intent)});setCreate(false);setFormVersion(v=>v+1);setSelected(null);}
    catch(e){if(e instanceof UncertainWriteError)setUncertain(true);error(e instanceof Error?e.message:'Opération non confirmée.');}
    finally{setIntent(null);setChecked(false);mutation.reset();lock.current=false;}
  }
  async function reread(){
    if(lock.current||busy)return;lock.current=true;setChecking(true);
    try{const r=await q.refetch();if(r.isSuccess){setUncertain(false);error('Données relues. Vérifie si l’opération a déjà été enregistrée avant de la répéter.');}else error('Relecture impossible.');}
    finally{lock.current=false;setChecking(false);}
  }
  return <main id="main" tabIndex={-1} className="grid min-w-0 content-start gap-4">
    <header className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-sm text-muted-foreground">Ventes / Contacts</p><h1 className="text-3xl font-semibold">Contacts (CRM)</h1><p className="text-sm text-muted-foreground">Fiches réelles · aucune action d’envoi</p></div><div className="flex flex-wrap gap-2"><Button type="button" variant="outline" disabled={busy||q.isFetching} onClick={()=>void q.refetch()}><RefreshCwIcon className="size-4" aria-hidden="true"/>Actualiser</Button><a className="text-sm text-primary underline self-center" href="/#crm">CRM historique</a></div></header>
    <div className="flex flex-wrap gap-2" role="group" aria-label="Vue CRM"><Button type="button" variant={tab==='contacts'?'default':'outline'} disabled={busy||!!intent||uncertain} onClick={()=>switchTab('contacts')}><UsersIcon className="size-4" aria-hidden="true"/>Contacts</Button><Button type="button" variant={tab==='organizations'?'default':'outline'} disabled={busy||!!intent||uncertain} onClick={()=>switchTab('organizations')}><Building2Icon className="size-4" aria-hidden="true"/>Entreprises</Button></div>
    <Card><CardContent className="grid gap-3"><form className="flex flex-wrap items-end gap-2" onSubmit={e=>{e.preventDefault();tab==='contacts'?changeContact({query:search.trim()}):changeOrg({query:search.trim()});}}>
      <label className="grid flex-1 gap-1 text-sm min-w-40">Rechercher<Input type="search" maxLength={200} value={search} disabled={busy||!!intent||uncertain} onChange={e=>setSearch(e.target.value)} placeholder="Nom, email, secteur…"/></label>
      <Button type="submit" variant="outline" disabled={busy||!!intent||uncertain}><SearchIcon className="size-4" aria-hidden="true"/>Rechercher</Button></form>
      {tab==='contacts'?<div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
        <FieldSelect label="État des fiches" value={co.archived?'archived':'active'} values={ [['active','Actifs'],['archived','Archivés']] } onChange={v=>changeContact({archived:v==='archived'})} disabled={busy||!!intent||uncertain}/>
        <FieldSelect label="Type" value={co.kind} values={ [['','Tous'],...choice(kinds)] } onChange={kind=>changeContact({kind})} disabled={busy||!!intent||uncertain}/>
        <FieldSelect label="Statut" value={co.status} values={ [['','Tous'],...choice(statuses)] } onChange={status=>changeContact({status})} disabled={busy||!!intent||uncertain}/>
        <FieldSelect label="Opposition" value={co.opposed} values={ [['','Toutes'],['yes','STOP'],['no','Sans opposition enregistrée']] } onChange={opposed=>changeContact({opposed})} disabled={busy||!!intent||uncertain}/>
        <FieldSelect label="Trier par" value={co.sort} values={ [['id','Création'],['name','Nom'],['email','Email'],['revision','Révision']] } onChange={sort=>changeContact({sort})} disabled={busy||!!intent||uncertain}/>
        <FieldSelect label="Entreprise" value={co.organization===''?'':String(co.organization)} values={ [['','Toutes'],['none','Sans entreprise'],...(typeof co.organization==='number'?[[String(co.organization),'Entreprise #'+co.organization] as const]:[])] } onChange={v=>changeContact({organization:v===''?'':v==='none'?'none':Number(v)})} disabled={busy||!!intent||uncertain}/>
      </div>:<FieldSelect label="État des entreprises" value={oo.archived===null?'all':oo.archived?'archived':'active'} values={ [['all','Toutes'],['active','Actives'],['archived','Archivées']] } onChange={v=>changeOrg({archived:v==='all'?null:v==='archived'})} disabled={busy||!!intent||uncertain}/>}
      <div className="flex flex-wrap gap-2"><Button type="button" disabled={disabled} onClick={()=>{setCreate(v=>!v);setSelected(null);}}><PlusIcon className="size-4" aria-hidden="true"/>{create?'Fermer le formulaire':tab==='contacts'?'Nouveau contact':'Nouvelle entreprise'}</Button>{tab==='contacts'&&<Button type="button" variant="outline" disabled={disabled} onClick={()=>prepare({action:'project_legacy'})}>Rapprocher les prospects</Button>}</div>
    </CardContent></Card>
    {q.isError?<p role="alert" className="rounded-lg border border-destructive p-3">{q.error.message}</p>:q.isPending?<Skeleton className="h-48" aria-label="Chargement CRM"/>:null}
    {create&&<Card><CardHeader><CardTitle>{tab==='contacts'?'Nouveau contact':'Nouvelle entreprise'}</CardTitle></CardHeader><CardContent>{tab==='contacts'?<ContactForm key={formVersion} disabled={disabled} onPrepare={prepare} onError={error}/>:<OrgForm key={formVersion} disabled={disabled} onPrepare={prepare} onError={error}/>}</CardContent></Card>}
    {tab==='contacts'&&cq.isSuccess&&<Card><CardHeader><CardTitle>Contacts</CardTitle><Pager page={co.page} total={cq.data.total} size={co.size} next={cq.data.has_next} disabled={busy||!!intent||uncertain} onPage={page=>{setCo({...co,page});setSelected(null);}}/></CardHeader><CardContent className="min-w-0"><DataTable headers={['Contact','Entreprise','Type / statut','Tags','Opposition','Action']} empty="Aucun contact pour ces critères." rows={contacts.map(r=>({id:r.id,cells:[<div><strong>{r.first_name} {r.name||r.email}</strong><p className="text-xs text-muted-foreground wrap-anywhere">{r.email}</p></div>,r.organization_name||'—',r.kind+' · '+r.status,<div className="flex flex-wrap gap-1">{r.tags.map(t=><Badge key={t} variant="outline">{t}</Badge>)}</div>,<Badge variant={r.opposed?'destructive':'outline'}>{r.opposed?'STOP':'Non enregistrée'}</Badge>,<Button type="button" size="sm" variant="outline" disabled={busy||!!intent||uncertain} aria-pressed={selected===r.id} onClick={()=>{setSelected(selected===r.id?null:r.id);setCreate(false);}}>Fiche</Button>]}))}/></CardContent></Card>}
    {tab==='organizations'&&oq.isSuccess&&<Card><CardHeader><CardTitle>Entreprises</CardTitle><Pager page={oo.page} total={oq.data.total} size={oo.size} next={oq.data.has_next} disabled={busy||!!intent||uncertain} onPage={page=>setOo({...oo,page})}/></CardHeader><CardContent className="min-w-0"><DataTable headers={['Entreprise','Type','Secteur','Contacts actifs','État','Action']} empty="Aucune entreprise pour ces critères." rows={orgs.map(o=>({id:o.id,cells:[<div><strong>{o.name}</strong><p className="text-xs text-muted-foreground wrap-anywhere">{o.website}</p></div>,o.kind,o.sector,o.active_contacts,<Badge variant="outline">{o.archived?'Archivée':'Active'}</Badge>,<Button type="button" size="sm" variant="outline" disabled={busy||!!intent||uncertain} onClick={()=>{setCo({...defaultContacts,organization:o.id});setSearch('');setTab('contacts');setCreate(false);setSelected(null);}}>Contacts</Button>]}))}/></CardContent></Card>}
    {tab==='contacts'&&c&&<ContactDetail key={c.id+':'+c.revision+':'+c.opposed} c={c} disabled={disabled} onPrepare={prepare} onError={error}/>}
    {intent&&<Card className="border-primary"><CardHeader><CardTitle>Confirmer : {commandLabels[intent.action]}</CardTitle></CardHeader><CardContent className="grid gap-3">
      <pre className="whitespace-pre-wrap wrap-anywhere rounded-lg border p-3 text-xs">{JSON.stringify(intent,null,2)}</pre>
      <p className="text-sm">{intent.action==='suppress'?'Le STOP bloque aussi la prospection et les envois validés pour cette adresse. Aucune levée d’opposition ici.':intent.action==='archive'?'La fiche est archivée ; son historique est conservé.':intent.action==='project_legacy'?'Projette les prospects existants sans écraser les fiches ni envoyer de message.':'Les données seront enregistrées dans le CRM réel. Aucun email ne sera envoyé.'}</p>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1 accent-primary" checked={checked} disabled={busy||!valid} onChange={e=>setChecked(e.target.checked)}/>Je confirme cette opération.</label>
      {!valid&&<p role="alert" className="text-sm text-destructive">Données modifiées ou indisponibles. Annule et relis la fiche.</p>}
      <div className="flex gap-2 flex-wrap"><Button type="button" disabled={!checked||!valid||busy} variant={intent.action==='suppress'?'destructive':'default'} onClick={()=>void confirm()}>{busy?'Enregistrement…':'Confirmer'}</Button><Button type="button" variant="outline" disabled={busy} onClick={()=>{setIntent(null);setChecked(false);}}>Annuler</Button></div>
    </CardContent></Card>}
    {feedback&&<p role={feedback.error?'alert':'status'} className={'rounded-lg border p-3 text-sm '+(feedback.error?'border-destructive':'border-primary')}>{feedback.message}</p>}
    {uncertain&&<Card className="border-destructive"><CardContent className="grid gap-2"><strong>Résultat non confirmé</strong><p className="text-sm">Vérifie les fiches avant toute nouvelle écriture.</p><Button type="button" disabled={busy} variant="outline" onClick={()=>void reread()}>Relire le CRM</Button></CardContent></Card>}
    <Card><CardContent className="grid gap-2"><h2 className="font-medium">Gestion avancée</h2><p className="text-sm text-muted-foreground">Rattachement aux entreprises, modification des entreprises, fusion, historique complet, imports/exports et droits RGPD restent disponibles dans le cockpit historique. Aucune donnée CRM stockée dans Zustand.</p><a className="text-sm text-primary underline" href="/#crm">Ouvrir le CRM historique</a></CardContent></Card>
  </main>;
}
