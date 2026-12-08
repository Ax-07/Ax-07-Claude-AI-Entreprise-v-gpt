import {useState} from 'react';
import {RefreshCwIcon,TargetIcon} from 'lucide-react';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Badge} from '@/components/ui/badge';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {NativeSelect,NativeSelectOption} from '@/components/ui/native-select';
import {Skeleton} from '@/components/ui/skeleton';
import {missionHref} from '@/components/layout/navigation';
import {percentage} from '@/features/dashboard/model';
import {filterObjectives,objectiveLabels,ownerLabel} from '@/features/missions/model';
import {useObjectives,useActivities} from '@/features/missions/queries';

export default function ObjectivesPage(){
  const q=useObjectives(),acts=useActivities();
  const [term,setTerm]=useState(''),[status,setStatus]=useState('all'),[activity,setActivity]=useState('all');
  const rows=q.isError?[]:q.data??[];
  const activities=acts.isError?[]:acts.data??[];
  const ids=[...new Set([...activities.map(a=>a.id??''),...rows.map(o=>o.activity??'')])];
  const activityName=(id:string|null)=>activities.find(a=>a.id===id)?.name??id??'Transverse';
  const label=(s:string)=>Object.hasOwn(objectiveLabels,s)?objectiveLabels[s]:s;
  const shown=filterObjectives(rows,term,status,activity);
  return <main id="main" tabIndex={-1} className="grid min-w-0 gap-4">
    <header className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-sm text-muted-foreground">Pilotage / Stratégie</p><h1 className="text-3xl font-semibold">Objectifs</h1><p className="text-sm text-muted-foreground">Résultats attendus et avancement · consultation</p></div>
      <div className="flex flex-wrap items-center gap-2"><Button type="button" variant="outline" disabled={q.isFetching||acts.isFetching} onClick={()=>{void q.refetch();void acts.refetch();}}><RefreshCwIcon className="size-4" aria-hidden="true"/>Actualiser</Button><a className="text-sm text-primary underline" href="/#objectives">Créer ou gérer un objectif</a></div></header>
    {q.isError?<p role="alert" className="rounded-lg border border-destructive p-3">{q.error.message}</p>:q.isPending?<Skeleton className="h-48" aria-label="Chargement des objectifs"/>:<>
    {acts.isError&&<p role="status" className="text-sm text-muted-foreground">Libellés d’activité indisponibles : les identifiants sont affichés.</p>}
    <section className="grid grid-cols-2 gap-3 xl:grid-cols-4" aria-label="Indicateurs des objectifs">{Object.entries(objectiveLabels).map(([s,l])=><Card size="sm" key={s}><CardHeader><div className="flex justify-between gap-2"><CardDescription>{l}</CardDescription><TargetIcon className="size-4 text-primary" aria-hidden="true"/></div><CardTitle className="text-3xl tabular-nums">{rows.filter(o=>o.status===s).length}</CardTitle></CardHeader></Card>)}</section>
    <Card><CardContent className="grid gap-3 md:grid-cols-[2fr_1fr_1fr]"><label className="grid gap-1 text-sm">Rechercher<Input value={term} onChange={e=>setTerm(e.target.value)} placeholder="Numéro ou texte de l’objectif"/></label>
      <label className="grid gap-1 text-sm">État<NativeSelect value={status} onChange={e=>setStatus(e.target.value)}><NativeSelectOption value="all">Tous les états</NativeSelectOption>{[...new Set([...Object.keys(objectiveLabels),...rows.map(o=>o.status)])].map(s=><NativeSelectOption key={s} value={s}>{label(s)}</NativeSelectOption>)}</NativeSelect></label>
      <label className="grid gap-1 text-sm">Activité<NativeSelect value={activity} onChange={e=>setActivity(e.target.value)}><NativeSelectOption value="all">Toutes</NativeSelectOption>{ids.map(id=><NativeSelectOption key={id} value={id}>{activityName(id||null)}</NativeSelectOption>)}</NativeSelect></label></CardContent></Card>
    <p role="status" className="text-sm text-muted-foreground">{shown.length} objectif(s) sur {rows.length}</p>
    <section aria-label="Objectifs" className="grid gap-3 xl:grid-cols-2">{!shown.length&&<Card><CardContent>Aucun objectif pour ces critères.</CardContent></Card>}{shown.map(o=><Card key={o.id}><CardHeader><CardTitle>Objectif #{o.id}</CardTitle><CardDescription>{activityName(o.activity)}</CardDescription><div className="flex gap-2 flex-wrap"><Badge>{label(o.status)}</Badge><Badge variant="outline">{ownerLabel(o.owner_check)}</Badge></div></CardHeader>
      <CardContent className="grid gap-3"><p className="whitespace-pre-wrap wrap-anywhere text-sm">{o.text}</p><progress className="hq-meter" max={100} value={percentage(o.tasks_done,o.tasks_total)} aria-label="Avancement des tâches"/><p className="text-xs text-muted-foreground">{o.tasks_done}/{o.tasks_total} tâches terminées</p><a className="text-sm text-primary underline" href={missionHref({kind:'objectif',id:o.id})}>Ouvrir le dossier de mission</a></CardContent></Card>)}</section>
    <Card><CardContent className="grid gap-2"><h2 className="font-medium">Créer une mission ou modifier son état</h2><p className="text-sm text-muted-foreground">Le formulaire historique conserve le résultat attendu, l'activité, l'échéance souhaitée, le budget indicatif et les critères de réussite. Les changements d'état restent sous contrôle serveur.</p><a href="/#objectives" className="text-sm text-primary underline">Ouvrir le formulaire historique</a></CardContent></Card>
    </>}
  </main>;
}
