import {useState,type FormEvent} from 'react';
import {useQuery} from '@tanstack/react-query';
import {RefreshCwIcon,HistoryIcon} from 'lucide-react';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {NativeSelect,NativeSelectOption} from '@/components/ui/native-select';
import {Badge} from '@/components/ui/badge';
import {Skeleton} from '@/components/ui/skeleton';
import {missionHref,type MissionRef} from '@/components/layout/navigation';
import {dateLabel} from '@/features/sales/model';
import {getCatalog,getJournal} from '@/api/knowledge';
import {defaultFilters,levelLabels,levels,missionFilter,type Filters,type Level} from './model';
export default function JournalPage(){
  const [draft,setDraft]=useState<Filters>(defaultFilters),[filters,setFilters]=useState<Filters>(defaultFilters),[kind,setKind]=useState<MissionRef['kind']>('objectif'),[number,setNumber]=useState(''),[error,setError]=useState('');
  const [cursors,setCursors]=useState<number[]>([0]);
  const before=cursors[cursors.length-1];
  const catalog=useQuery({queryKey:['journal','catalog'],queryFn:({signal})=>getCatalog({signal}),gcTime:0,retry:false});
  const q=useQuery({queryKey:['journal',filters,before],queryFn:({signal})=>getJournal(filters,before,{signal}),gcTime:0,retry:false});
  const patch=(p:Partial<Filters>)=>setDraft(d=>({...d,...p}));
  function apply(e:FormEvent){e.preventDefault();try{const next={...draft,mission:missionFilter(kind,number)};setError('');setCursors([0]);setFilters(next);if(before===0&&JSON.stringify(next)===JSON.stringify(filters))void q.refetch();}catch(e){setError(e instanceof Error?e.message:'Filtres invalides.');}}
  function reset(){setDraft(defaultFilters);setFilters(defaultFilters);setKind('objectif');setNumber('');setError('');setCursors([0]);}
  function refresh(){void catalog.refetch();if(before===0)void q.refetch();else setCursors([0]);}
  const data=q.isSuccess?q.data:null;
  return <main id="main" tabIndex={-1} className="grid min-w-0 content-start gap-4"><header className="flex flex-wrap items-center justify-between gap-2"><div><p className="text-sm text-muted-foreground">Système / Journal</p><h1 className="text-3xl font-semibold">Journal d’activité</h1><p className="text-sm text-muted-foreground">Historique enregistré par le serveur, du plus récent au plus ancien.</p></div><Button type="button" variant="outline" disabled={q.isFetching||catalog.isFetching} onClick={refresh}><RefreshCwIcon className="size-4" aria-hidden="true"/>Actualiser</Button></header>
  <Card><CardHeader><CardTitle>Filtres</CardTitle><CardDescription>Les niveaux d’importance sont déduits des types de logs ; ils ne constituent pas une gravité certifiée.</CardDescription></CardHeader><CardContent><form onSubmit={apply} className="grid gap-3"><div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
  <label className="grid gap-1 text-sm">Agent<NativeSelect value={draft.agent} onChange={e=>patch({agent:e.target.value})}><NativeSelectOption value="">Tous les agents</NativeSelectOption>{[...new Set([...(catalog.data?.agents??[]),draft.agent])].filter(Boolean).map(a=><NativeSelectOption key={a} value={a}>{a}</NativeSelectOption>)}</NativeSelect></label>
  <label className="grid gap-1 text-sm">Type<NativeSelect value={draft.kind} onChange={e=>patch({kind:e.target.value,importance:e.target.value==='tool'&&draft.importance==='nontechnical'?'technical':e.target.value!=='tool'&&draft.importance==='technical'?'nontechnical':draft.importance})}><NativeSelectOption value="">Tous les types</NativeSelectOption>{[...new Set([...(catalog.data?.kinds??[]),draft.kind])].filter(Boolean).map(k=><NativeSelectOption key={k} value={k}>{k}</NativeSelectOption>)}</NativeSelect></label>
  <label className="grid gap-1 text-sm">Importance<NativeSelect value={draft.importance} onChange={e=>patch({importance:e.target.value as Level})}>{levels.map(l=><NativeSelectOption key={l} value={l}>{levelLabels[l]}</NativeSelectOption>)}</NativeSelect></label>
  <label className="grid gap-1 text-sm">Dossier<NativeSelect value={kind} onChange={e=>setKind(e.target.value==='commande'?'commande':'objectif')}><NativeSelectOption value="objectif">Mission</NativeSelectOption><NativeSelectOption value="commande">Commande</NativeSelectOption></NativeSelect></label>
  <label className="grid gap-1 text-sm">Numéro (facultatif)<Input inputMode="numeric" value={number} onChange={e=>setNumber(e.target.value)}/></label></div>
  {catalog.isError&&<p role="alert" className="text-sm text-destructive">Catalogue des filtres indisponible : {catalog.error.message}</p>}{error&&<p role="alert" className="text-sm text-destructive">{error}</p>}
  <div className="flex flex-wrap gap-2"><Button type="submit">Appliquer</Button><Button type="button" variant="outline" onClick={reset}>Réinitialiser</Button></div></form></CardContent></Card>
  {q.isPending&&<Skeleton className="h-40"/>}{q.isError&&<p role="alert" className="rounded-lg border border-destructive p-3">{q.error.message}</p>}
  {data&&<Card><CardHeader><CardTitle>Événements</CardTitle><CardDescription>Pagination serveur par identifiant (50 par page). Actualiser revient à la première page ; aucun défilement automatique.</CardDescription></CardHeader><CardContent className="grid gap-3">
  <div className="flex flex-wrap items-center justify-between gap-2"><p role="status" className="text-sm text-muted-foreground">Page {cursors.length} · {data.items.length} événement(s){data.next_before===null?' · fin de l’historique':''}</p><div className="flex gap-2"><Button type="button" size="sm" variant="outline" disabled={q.isFetching||cursors.length===1} onClick={()=>setCursors(c=>c.slice(0,-1))}>Plus récents</Button><Button type="button" size="sm" variant="outline" disabled={q.isFetching||data.next_before===null} onClick={()=>{const next=data.next_before;if(next!==null)setCursors(c=>[...c,next]);}}>Plus anciens</Button></div></div>
  {data.items.map(e=><article key={e.id} className="grid gap-2 rounded-lg border p-3"><div className="flex flex-wrap items-center gap-2"><Badge variant={e.importance==='alert'?'destructive':'outline'}>{levelLabels[e.importance]}</Badge><strong className="text-sm">{e.agent} · {e.kind}</strong><span className="text-xs text-muted-foreground">{dateLabel(e.ts)} · #{e.id}</span></div><p className="whitespace-pre-wrap wrap-anywhere text-sm">{e.message}</p><div className="flex flex-wrap gap-3 text-xs">{e.task_id&&<span>Tâche #{e.task_id}</span>}{e.mission&&<a className="text-primary underline" href={missionHref(e.mission)}>{e.mission.label}</a>}</div></article>)}
  {!data.items.length&&<div className="grid justify-items-center gap-2 py-8 text-muted-foreground"><HistoryIcon className="size-8" aria-hidden="true"/><p className="text-sm">Aucun événement pour ces filtres.</p></div>}
  </CardContent></Card>}
  <p className="text-sm text-muted-foreground">Lecture seule, sans effacement ni modification des événements. Les fiches unitaires des tâches restent dans le <a className="text-primary underline" href="/#events">cockpit historique</a>.</p></main>;
}
