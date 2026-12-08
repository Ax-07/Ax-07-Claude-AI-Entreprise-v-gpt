import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {RefreshCwIcon} from 'lucide-react';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Button} from '@/components/ui/button';
import {Badge} from '@/components/ui/badge';
import {Input} from '@/components/ui/input';
import {NativeSelect,NativeSelectOption} from '@/components/ui/native-select';
import {Table,TableHeader,TableBody,TableRow,TableHead,TableCell} from '@/components/ui/table';
import {Skeleton} from '@/components/ui/skeleton';
import {getProspects} from '@/api/prospects';
import {pageHref,missionHref} from '@/components/layout/navigation';
import {prospectLabels,prospectMetrics,filterProspects,noContact,safeSource,displayDate,type ProspectFilter} from './model';
const groups=[['active','En cours'],['replies','Réponses'],['closed','Clos'],['all','Tous']] as const;
export default function ProspectsPage(){
  const q=useQuery({queryKey:['prospects'],queryFn:({signal})=>getProspects({signal}),gcTime:0,retry:false});
  const [group,setGroup]=useState<ProspectFilter>('active'),[term,setTerm]=useState(''),[status,setStatus]=useState(''),[selected,setSelected]=useState<number|null>(null),[page,setPage]=useState(1);
  const d=q.isSuccess?q.data:null;
  const filtered=d?filterProspects(d.prospects,group,term,status):[];
  const p=Math.min(page,Math.max(1,Math.ceil(filtered.length/25)));
  const active=filtered.find(r=>r.id===selected);
  const metrics=d?prospectMetrics(d):null;
  return <main id="main" tabIndex={-1} className="grid min-w-0 content-start gap-4">
    <header className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-sm text-muted-foreground">Ventes / Prospection</p><h1 className="text-3xl font-semibold">Prospection</h1><p className="text-sm text-muted-foreground">Suivi des contacts et des relances · lecture seule</p></div><div className="flex flex-wrap gap-2"><Button variant="outline" type="button" disabled={q.isFetching} onClick={()=>void q.refetch()}><RefreshCwIcon className="size-4" aria-hidden="true"/>Actualiser</Button><a className="self-center text-sm text-primary underline" href="/#prospects">Cockpit historique</a></div></header>
    {q.isPending&&<Skeleton className="h-48" aria-label="Chargement des prospects"/>}
    {q.isError&&<p role="alert" className="rounded-lg border border-destructive p-3">{q.error.message}</p>}
    {d&&metrics&&<>
      <section className="grid grid-cols-2 gap-3 xl:grid-cols-4" aria-label="Indicateurs"><Card size="sm"><CardHeader><CardDescription>Prospects (total serveur)</CardDescription><CardTitle className="text-2xl">{metrics.total}</CardTitle></CardHeader></Card>{[['Contactés (statuts)',metrics.contacted],['Réponses (statuts)',metrics.answered],['Clients (statut)',metrics.clients]].map(([label,n])=><Card size="sm" key={label}><CardHeader><CardDescription>{label}</CardDescription><CardTitle className="text-2xl">{n}</CardTitle></CardHeader></Card>)}</section>
      <p className="text-sm text-muted-foreground">{d.prospects.length} fiches chargées sur {metrics.total}, limite serveur : 500. La recherche porte sur ces fiches ; les compteurs par statut ne sont pas un taux de conversion ni une preuve d’envoi.</p>
      <Card><CardContent className="grid gap-3"><div role="group" aria-label="Groupe de prospects" className="flex flex-wrap gap-2">{groups.map(([k,label])=><Button type="button" key={k} variant={group===k?'default':'outline'} aria-pressed={group===k} onClick={()=>{setGroup(k);setPage(1);setSelected(null);}}>{label}</Button>)}</div>
        <div className="grid gap-3 sm:grid-cols-2"><label className="grid gap-1 text-sm">Recherche<Input type="search" value={term} onChange={e=>{setTerm(e.target.value);setPage(1);}} placeholder="Entreprise, nom, offre…"/></label>
        <label className="grid gap-1 text-sm">Statut<NativeSelect value={status} onChange={e=>{setStatus(e.target.value);setPage(1);}}><NativeSelectOption value="">Tous</NativeSelectOption>{Object.entries(prospectLabels).map(([k,v])=><NativeSelectOption key={k} value={k}>{v}</NativeSelectOption>)}</NativeSelect></label></div>
        <div className="flex flex-wrap items-center justify-between gap-2"><p role="status" className="text-sm text-muted-foreground">{filtered.length} résultat(s) · page {p}/{Math.max(1,Math.ceil(filtered.length/25))}</p><div className="flex gap-2"><Button type="button" size="sm" variant="outline" disabled={p===1} onClick={()=>{setPage(p-1);setSelected(null);}}>Précédent</Button><Button type="button" size="sm" variant="outline" disabled={p*25>=filtered.length} onClick={()=>{setPage(p+1);setSelected(null);}}>Suivant</Button></div></div>
        <Table><TableHeader><TableRow>{['Prospect','Statut','1er contact','Réponse','Prochaine action','Offre'].map(h=><TableHead key={h} scope="col">{h}</TableHead>)}</TableRow></TableHeader><TableBody>{filtered.slice((p-1)*25,p*25).map(r=><TableRow key={r.id}><TableCell className="whitespace-normal"><Button variant="ghost" size="sm" type="button" onClick={()=>setSelected(r.id)}>{r.company||r.name||r.email}</Button><p className="text-xs text-muted-foreground wrap-anywhere">{r.email}</p></TableCell><TableCell><Badge variant={noContact.some(s=>s===r.status)?'destructive':'outline'}>{prospectLabels[r.status]}</Badge></TableCell><TableCell>{displayDate(r.first_contact_at)}</TableCell><TableCell>{displayDate(r.replied_at)}</TableCell><TableCell>{displayDate(r.next_action_at)}</TableCell><TableCell className="whitespace-normal">{r.offer||'—'}</TableCell></TableRow>)}{!filtered.length&&<TableRow><TableCell colSpan={6}>Aucun prospect pour ces critères.</TableCell></TableRow>}</TableBody></Table>
      </CardContent></Card>
      {active&&<Card><CardHeader><CardTitle>{active.company||active.name||active.email}</CardTitle><CardDescription>{active.email} · {prospectLabels[active.status]}</CardDescription></CardHeader><CardContent className="grid gap-3"><p>Offre : {active.offer||'—'}</p><p>Dernier contact : {displayDate(active.last_contact_at)}</p><p>Source : {active.source||'Non renseignée'}</p>{safeSource(active.source)&&<a className="text-sm text-primary underline" href={safeSource(active.source)??undefined} target="_blank" rel="noopener noreferrer">Consulter la source publique</a>}<p className="whitespace-pre-wrap wrap-anywhere text-sm">{active.notes||'Aucune note.'}</p>{noContact.some(s=>s===active.status)&&<p role="note" className="text-sm text-destructive">Ne pas recontacter.</p>}<div className="flex flex-wrap gap-3"><a className="text-sm text-primary underline" href={pageHref('crm')}>CRM et registre STOP</a>{active.objective_id&&<a className="text-sm text-primary underline" href={missionHref({kind:'objectif',id:active.objective_id})}>Mission associée</a>}<a className="text-sm text-primary underline" href={pageHref('decisions')}>Décisions d’envoi</a></div></CardContent></Card>}
      <p className="text-xs text-muted-foreground">Les statuts et relances sont gérés par le moteur. Aucun envoi ni changement de statut depuis cet écran. Une absence de STOP ne constitue pas une autorisation de prospecter.</p>
    </>}
  </main>;
}
