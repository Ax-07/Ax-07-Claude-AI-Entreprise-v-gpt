import {useState,type ReactNode} from 'react';
import {ArrowLeftIcon,RefreshCwIcon,AlertTriangleIcon,FlagIcon,SearchIcon} from 'lucide-react';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Badge} from '@/components/ui/badge';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {NativeSelect,NativeSelectOption} from '@/components/ui/native-select';
import {Skeleton} from '@/components/ui/skeleton';
import {Table,TableHeader,TableBody,TableRow,TableHead,TableCell} from '@/components/ui/table';
import {missionHref,pageHref,type MissionRef} from '@/components/layout/navigation';
import {usd} from '@/features/dashboard/model';
import {actionLabel} from '@/features/decisions/model';
import {missionFilters,matchesMission,filterMissions,missionKey,ownerLabel,taskTree,type Mission,type MissionFilter,type MissionDetail} from './model';
import {useMissions,useMission} from './queries';

const legacy='/#missions';
const date=(v:string|null)=>v?new Date(v).toLocaleString('fr-FR'):'—';
const statuses:Record<string,string>={pending:'En attente',running:'En cours',blocked:'Bloquée',done:'Terminée',failed:'Échec',cancelled:'Annulée',review:'Relecture',uncertain:'Issue incertaine',approved:'Validée',rejected:'Refusée',executed:'Exécutée',processing:'En exécution',error:'Erreur'};
function statusLabel(s:string){return Object.hasOwn(statuses,s)?statuses[s]:s;}
function Progress({m}:{m:Mission}){
  return <div className="grid min-w-32 gap-1"><progress className="hq-meter" max={100} value={m.progress} aria-label={'Avancement : '+m.progress+' %'}/>
    <span className="text-xs text-muted-foreground">{m.counts.done}/{m.total} tâches terminées · {m.progress} %</span></div>;
}
function Notice({m}:{m:Mission}){
  return <div className="grid gap-1 text-xs">{m.issues.map((s,i)=><p key={i} className="text-destructive">{s}</p>)}
    {m.waiting.length>0&&<a href={pageHref('decisions')} className="text-primary underline">Validations #{m.waiting.join(', #')}</a>}
    {!m.issues.length&&!m.waiting.length&&<span className="text-muted-foreground">—</span>}</div>;
}
function GridTable({headers,rows,empty='Aucune donnée.'}:{headers:string[];rows:{key:string|number;cells:ReactNode[]}[];empty?:string}){
  return <Table><TableHeader><TableRow>{headers.map(h=><TableHead key={h} scope="col">{h}</TableHead>)}</TableRow></TableHeader>
    <TableBody>{rows.length?rows.map(r=><TableRow key={r.key}>{r.cells.map((c,i)=><TableCell key={i} className="whitespace-normal align-top">{c}</TableCell>)}</TableRow>):<TableRow><TableCell colSpan={headers.length}>{empty}</TableCell></TableRow>}</TableBody></Table>;
}
const sections=['Tâches','Décisions','Dépenses','Journal'] as const;
type Section=typeof sections[number];
function Dossier({m}:{m:MissionDetail}){
  const [section,setSection]=useState<Section>('Tâches');
  return <div className="grid gap-4">
    <Card><CardHeader><CardTitle className="wrap-anywhere">{m.title}</CardTitle><CardDescription>{m.kind==='commande'?'Commande client':'Objectif'} · {m.pm?'Chef de projet':'Pilotage PDG'}</CardDescription>
      <div className="flex flex-wrap gap-2"><Badge>{m.state}</Badge><Badge variant="outline">{ownerLabel(m.owner_check)}</Badge>{m.test&&<Badge variant="secondary">Essai</Badge>}{m.archived&&<Badge variant="secondary">Archivée</Badge>}</div></CardHeader>
      <CardContent className="grid gap-3"><Progress m={m}/><p className="text-xs text-muted-foreground">L'avancement des tâches ne constitue pas une preuve de livraison ou de réussite vérifiée.</p>
        <p className="text-sm">Coût API enregistré : <strong>{usd(m.cost_usd)}</strong></p>
        {m.kind==='objectif'?<p className="whitespace-pre-wrap wrap-anywhere">{m.text}</p>:<dl className="grid grid-cols-[auto_1fr] gap-2 text-sm"><dt>Client</dt><dd className="wrap-anywhere">{m.customer_name||m.customer_email||'—'}</dd><dt>Montant{m.test?' (test)':''}</dt><dd>{m.amount===null?'—':m.amount+' '+(m.currency??'')}</dd><dt>Échéance</dt><dd>{date(m.due_at)}</dd><dt>Livraison</dt><dd>{date(m.delivered_at)}</dd></dl>}
        {m.pm_summary&&<div><h3 className="font-medium">Bilan du chef de projet</h3><p className="whitespace-pre-wrap wrap-anywhere text-sm">{m.pm_summary}</p></div>}
        {m.feedback&&<div><h3 className="font-medium">Avis du client {m.satisfied===1?'· satisfait':m.satisfied===0?'· insatisfait':''}</h3><p className="whitespace-pre-wrap wrap-anywhere text-sm">{m.feedback}</p></div>}
        {m.aftercare_at&&<p className="text-sm text-muted-foreground">Suivi après livraison : {date(m.aftercare_at)}</p>}
        {m.owner_note&&<div><h3 className="font-medium">Note du propriétaire</h3><p className="whitespace-pre-wrap wrap-anywhere text-sm">{m.owner_note}</p></div>}
        {m.checked_at&&<p className="text-xs text-muted-foreground">Vérification : {date(m.checked_at)}</p>}
        <Notice m={m}/>
      </CardContent></Card>
    <Card><CardHeader><CardTitle>Dossier de mission</CardTitle><div className="flex flex-wrap gap-2" role="group" aria-label="Sections du dossier">
      {sections.map(s=><Button key={s} size="sm" type="button" variant={section===s?'default':'outline'} aria-pressed={section===s} onClick={()=>setSection(s)}>{s}</Button>)}</div></CardHeader>
      <CardContent className="min-w-0">
        {section==='Tâches'&&<div className="grid gap-2">{!m.tasks.length&&<p>Aucune tâche.</p>}{taskTree(m.tasks).map(({task:t,depth})=><div key={t.id} className="rounded-lg border p-3" data-depth={Math.min(depth,5)}>
          <div className="flex flex-wrap items-center gap-2"><Badge variant="outline">{statusLabel(t.status)}</Badge>{t.outcome&&<Badge variant="secondary">{t.outcome}</Badge>}<strong className="text-sm">#{t.id} · {t.title}</strong></div>
          <p className="mt-1 text-xs text-muted-foreground">{t.agent} · {usd(t.cost_usd)}{t.parent_id?' · Parent #'+t.parent_id:''}</p>{t.result&&<p className="mt-2 whitespace-pre-wrap wrap-anywhere text-sm">{t.result}</p>}</div>)}</div>}
        {section==='Décisions'&&<GridTable headers={['Demande','Agent','État','Date']} rows={m.decisions.map(a=>({key:a.id,cells:[<div>#{a.id} · {actionLabel(a.action)}{a.result&&<p className="mt-1 text-xs text-muted-foreground wrap-anywhere">{a.result}</p>}</div>,a.agent,statusLabel(a.status),date(a.decided_at||a.created_at)]}))}/>}
        {section==='Dépenses'&&<GridTable headers={['Tâche','Agent','Coût API']} rows={m.tasks.map(t=>({key:t.id,cells:[t.title,t.agent,usd(t.cost_usd)]}))}/>}
        {section==='Journal'&&<><p className="mb-3 text-xs text-muted-foreground">100 derniers événements rattachés aux tâches de la mission.</p><GridTable headers={['Date','Agent / type','Événement','Tâche']} rows={m.events.map((e,i)=>({key:i,cells:[date(e.ts),e.agent+' · '+e.kind,e.message,'#'+e.task_id]}))}/></>}
      </CardContent></Card>
    <Card><CardContent className="grid gap-2"><h2 className="font-medium">Vérification par le propriétaire</h2><p className="text-sm text-muted-foreground">Pour confirmer, renvoyer au PDG, archiver ou supprimer si autorisé, utilise le cockpit historique. Aucune action n'est déclenchée ici.</p><a href={legacy} className="text-sm text-primary underline">Ouvrir les missions historiques</a></CardContent></Card>
  </div>;
}
function DetailPage({selected}:{selected:MissionRef}){
  const q=useMission(selected);
  return <main id="main" tabIndex={-1} className="grid min-w-0 gap-4">
    <header className="flex flex-wrap items-center justify-between gap-2"><a href={pageHref('missions')} className="flex items-center gap-2 text-sm text-primary"><ArrowLeftIcon className="size-4" aria-hidden="true"/>Toutes les missions</a><Button variant="outline" type="button" disabled={q.isFetching} onClick={()=>void q.refetch()}><RefreshCwIcon className="size-4" aria-hidden="true"/>Actualiser</Button></header>
    <h1 className="text-2xl font-semibold">Dossier de mission · #{selected.id}</h1>
    {q.isError?<p role="alert" className="rounded-lg border border-destructive p-3">{q.error.message}</p>:q.isPending?<Skeleton className="h-52" aria-label="Chargement du dossier"/>:<Dossier key={missionKey(selected)} m={q.data}/>}
  </main>;
}
function ListPage(){
  const q=useMissions();
  const [filter,setFilter]=useState<MissionFilter>('open');
  const [term,setTerm]=useState('');
  const [kind,setKind]=useState<'all'|MissionRef['kind']>('all');
  const rows=q.isError?[]:q.data??[];
  const shown=filterMissions(rows,filter,term,kind);
  return <main id="main" tabIndex={-1} className="grid min-w-0 gap-4">
    <header className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-sm text-muted-foreground">Pilotage / Production</p><h1 className="text-3xl font-semibold">Missions</h1><p className="text-sm text-muted-foreground">Avancement et vérification · consultation</p></div><div className="flex items-center gap-2"><Button variant="outline" type="button" disabled={q.isFetching} onClick={()=>void q.refetch()}><RefreshCwIcon className="size-4" aria-hidden="true"/>Actualiser</Button><a href={legacy} className="text-sm text-primary underline">Gérer dans le cockpit</a></div></header>
    {q.isError?<p role="alert" className="rounded-lg border border-destructive p-3">{q.error.message}</p>:q.isPending?<Skeleton className="h-48" aria-label="Chargement des missions"/>:<>
    <section className="grid grid-cols-2 gap-3 xl:grid-cols-4" aria-label="Indicateurs des missions">
      {(['open','todo','issues','archived'] as const).map(f=><Card size="sm" key={f}><CardHeader><div className="flex items-center justify-between"><CardDescription>{missionFilters[f]}</CardDescription>{f==='issues'?<AlertTriangleIcon className="size-4 text-primary" aria-hidden="true"/>:<FlagIcon className="size-4 text-primary" aria-hidden="true"/>}</div><CardTitle className="text-3xl tabular-nums">{rows.filter(m=>matchesMission(m,f)).length}</CardTitle></CardHeader></Card>)}
    </section>
    <Card><CardContent className="grid gap-3"><div className="flex flex-wrap gap-2" role="group" aria-label="État des missions">{(Object.keys(missionFilters) as MissionFilter[]).map(f=><Button type="button" size="sm" key={f} variant={filter===f?'default':'outline'} aria-pressed={filter===f} onClick={()=>setFilter(f)}>{missionFilters[f]} ({rows.filter(m=>matchesMission(m,f)).length})</Button>)}</div>
      <div className="grid gap-2 sm:grid-cols-[2fr_1fr]"><label className="grid gap-1 text-sm"><span className="flex items-center gap-1"><SearchIcon className="size-4" aria-hidden="true"/>Rechercher</span><Input value={term} onChange={e=>setTerm(e.target.value)} placeholder="Mission, activité, client…"/></label>
      <label className="grid gap-1 text-sm">Type<NativeSelect value={kind} onChange={e=>setKind(e.target.value==='objectif'?'objectif':e.target.value==='commande'?'commande':'all')}><NativeSelectOption value="all">Tous les types</NativeSelectOption><NativeSelectOption value="objectif">Objectifs</NativeSelectOption><NativeSelectOption value="commande">Commandes</NativeSelectOption></NativeSelect></label></div>
    </CardContent></Card>
    <p role="status" className="text-sm text-muted-foreground">{shown.length} mission(s) affichée(s). Le serveur fournit les objectifs et jusqu'à 60 commandes récentes.</p>
    <Card><CardContent className="min-w-0"><GridTable headers={['Mission','État','Avancement','Anomalies / validations','Vérification','Coût API','Activité récente']} empty="Aucune mission pour ces critères." rows={shown.map(m=>({key:missionKey(m),cells:[
      <div className="min-w-44"><a className="font-medium text-primary underline wrap-anywhere" href={missionHref(m)}>{m.kind==='objectif'?'#'+m.id+' ':''}{m.title}</a><div className="mt-1 flex flex-wrap gap-1">{m.test&&<Badge variant="outline">Essai</Badge>}{m.pm&&<Badge variant="secondary">Chef de projet</Badge>}</div></div>,
      <Badge variant="outline">{m.state}</Badge>,<Progress m={m}/>,<Notice m={m}/>,ownerLabel(m.owner_check),usd(m.cost_usd),date(m.last_activity)]}))}/></CardContent></Card>
    <p className="text-xs text-muted-foreground">« À vérifier » reprend les critères du serveur, sans assimiler une tâche terminée à une mission réellement réussie.</p></>}
  </main>;
}
export default function MissionsPage({selected}:{selected:MissionRef|null}){return selected?<DetailPage key={missionKey(selected)} selected={selected}/>:<ListPage/>;}
