import { useState } from 'react';
import { AlertTriangleIcon, ShieldCheckIcon, ClockIcon, RefreshCwIcon, ArrowUpRightIcon, SearchIcon } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select';
import { Skeleton } from '@/components/ui/skeleton';
import { actionLabel, stateLabels, decisionCounts, filterApprovals, detailFields, previewLinks,
  legacyDecisionsHref, type Approval, type DecisionState } from './model';
import { useApprovals } from './queries';

function ApprovalStatus({ a }: {a:Approval}) {
  return <div className="flex flex-wrap gap-1">
    <Badge variant={a.state==='uncertain'?'destructive':a.state==='review'?'secondary':'outline'}>{stateLabels[a.state]}</Badge>
    {a.legalBlock && <Badge variant="destructive">Blocage juridique</Badge>}
    {a.reviewPending && a.state !== 'review' && <Badge variant="outline">Relecture en cours</Badge>}
  </div>;
}
function ApprovalDetail({ a }: {a:Approval}) {
  const fields = detailFields(a);
  return <section aria-label={'Détail de la demande '+a.id}>
    <Card>
      <CardHeader><CardTitle>#{a.id} · {actionLabel(a.action)}</CardTitle>
        <CardDescription>Agent : {a.agent}</CardDescription><ApprovalStatus a={a} /></CardHeader>
      <CardContent className="grid gap-4">
        {a.state==='uncertain' && <div role="note" className="rounded-lg border border-destructive p-3 text-sm">
          <strong>Vérification manuelle indispensable</strong>
          <p className="mt-1">{a.result || 'Le résultat de l’exécution est inconnu.'}</p>
          <p className="mt-1">Vérifie le service externe avant de confirmer l’issue dans le cockpit. Rien ne doit être renvoyé automatiquement.</p>
        </div>}
        {a.state==='review' && <p className="rounded-lg border p-3 text-sm">La validation est indisponible avant la fin de la relecture juridique.</p>}
        {a.legalBlock && <p className="rounded-lg border border-destructive p-3 text-sm">Demande bloquée : les règles de dérogation et les restrictions propres à l’action restent appliquées par le serveur.</p>}
        {a.reason && <div><h3 className="text-sm font-semibold">Motif de la demande</h3><p className="whitespace-pre-wrap wrap-anywhere text-sm text-muted-foreground">{a.reason}</p></div>}
        {a.review && <div className="rounded-lg border p-3"><h3 className="text-sm font-semibold">Avis juridique</h3><p className="mt-1 whitespace-pre-wrap wrap-anywhere text-sm">{a.review}</p></div>}
        <div className="grid gap-2"><h3 className="text-sm font-semibold">Contenu de la demande</h3>
          {fields.length ? <dl className="grid gap-2">{fields.map(field=><div key={field.label} className="rounded-md border p-3">
            <dt className="mb-1 text-xs text-muted-foreground">{field.label}</dt><dd className="whitespace-pre-wrap wrap-anywhere text-sm">{field.value}</dd></div>)}</dl>
          :<p className="text-sm text-muted-foreground">Aucun champ de détail pris en charge dans cet aperçu. Consulte la demande complète dans le cockpit.</p>}
        </div>
        {previewLinks(a).map(link=><a key={link.href} href={link.href} target="_blank" rel="noopener noreferrer" className="text-sm text-primary underline">{link.label} (nouvel onglet)</a>)}
        <div className="rounded-lg bg-muted p-3 text-sm"><p className="font-medium">Traiter la demande dans le cockpit historique</p>
          <p className="my-2 text-muted-foreground">Retrouve la demande #{a.id} pour répondre, modifier, refuser, valider ou confirmer une issue incertaine selon les règles existantes. Cet aperçu ne déclenche aucune action.</p>
          <a className="inline-flex items-center gap-2 text-primary underline" href={legacyDecisionsHref}>Ouvrir les validations <ArrowUpRightIcon className="size-4" aria-hidden="true" /></a></div>
      </CardContent>
    </Card>
  </section>;
}
export default function DecisionsPage() {
  const query = useApprovals();
  const [term,setTerm] = useState('');
  const [state,setState] = useState<DecisionState|'all'>('all');
  const [action,setAction] = useState('all');
  const [selected,setSelected] = useState<number|null>(null);
  const rows = query.isError ? [] : query.data ?? [];
  const counts = decisionCounts(rows);
  const actions = [...new Set(rows.map(a=>a.action))].sort((a,b)=>actionLabel(a).localeCompare(actionLabel(b),'fr'));
  const filtered = filterApprovals(rows,term,state,actions.includes(action)?action:'all');
  const active = filtered.find(a=>a.id===selected);
  return <main id="main" tabIndex={-1} className="grid min-w-0 content-start gap-4">
    <header className="flex flex-wrap items-center justify-between gap-3"><div>
      <p className="text-sm text-muted-foreground">Pilotage / Gouvernance</p><h1 className="text-3xl font-semibold tracking-tight">Centre de décisions</h1>
      <p className="text-sm text-muted-foreground">Examiner les demandes · lecture seule</p></div>
      <div className="flex flex-wrap items-center gap-2"><Button variant="outline" type="button" disabled={query.isFetching} onClick={()=>void query.refetch()}><RefreshCwIcon className="size-4" aria-hidden="true" />Actualiser</Button>
        <a href={legacyDecisionsHref} className="text-sm text-primary underline">Traiter dans le cockpit</a></div></header>
    {query.isError && <p role="alert" className="rounded-lg border border-destructive p-4">{query.error.message} <a href={legacyDecisionsHref} className="underline">Retour au cockpit</a></p>}
    {query.isPending && <section role="status" aria-label="Chargement des demandes" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <span className="sr-only">Chargement…</span>{Array.from({length:4},(_,i)=><Skeleton key={i} className="h-24" />)}</section>}
    {!query.isError && !query.isPending && <>
      <section aria-label="Indicateurs des décisions" className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        {[{label:'À décider',value:counts.pending,icon:ShieldCheckIcon},{label:'Issues incertaines',value:counts.uncertain,icon:AlertTriangleIcon},
          {label:'En relecture',value:counts.review,icon:ClockIcon},{label:'Bloquées juridiquement',value:counts.blocked,icon:AlertTriangleIcon}].map(item=>
          <Card key={item.label} size="sm"><CardHeader><div className="flex items-center justify-between gap-1"><CardDescription>{item.label}</CardDescription><item.icon className="size-4 shrink-0 text-primary" aria-hidden="true" /></div>
          <CardTitle className="text-3xl tabular-nums">{item.value}</CardTitle></CardHeader></Card>)}
      </section>
      <Card><CardContent className="grid gap-3 md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)]">
        <label className="grid gap-1.5 text-sm"><span className="flex items-center gap-1"><SearchIcon className="size-4" aria-hidden="true" />Rechercher</span><Input value={term} onChange={e=>setTerm(e.target.value)} placeholder="N° de demande, agent, objet…" /></label>
        <label className="grid gap-1.5 text-sm">État<NativeSelect value={state} onChange={e=>{const v=e.target.value;setState(v==='pending'||v==='review'||v==='uncertain'?v:'all');}}>
          <NativeSelectOption value="all">Tous les états</NativeSelectOption>{Object.entries(stateLabels).map(([key,label])=><NativeSelectOption key={key} value={key}>{label}</NativeSelectOption>)}</NativeSelect></label>
        <label className="grid gap-1.5 text-sm">Type<NativeSelect value={actions.includes(action)?action:'all'} onChange={e=>setAction(e.target.value)}>
          <NativeSelectOption value="all">Tous les types</NativeSelectOption>{actions.map(key=><NativeSelectOption value={key} key={key}>{actionLabel(key)}</NativeSelectOption>)}</NativeSelect></label>
      </CardContent></Card>
      <p role="status" className="text-sm text-muted-foreground">{filtered.length} demande(s) sur {rows.length} · Actualisé à {new Date(query.dataUpdatedAt).toLocaleTimeString('fr-FR')}</p>
      <div className={active?'grid min-w-0 gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]':'grid gap-4'}>
        <section aria-label="Demandes" className={active?'grid content-start gap-2':'grid gap-3 md:grid-cols-2 2xl:grid-cols-3'}>
          {filtered.length===0 && <Card><CardContent>{rows.length===0?'Aucune demande à traiter.':'Aucune demande pour ces critères.'}</CardContent></Card>}
          {filtered.map(a=><Card size="sm" key={a.id} className={selected===a.id?'border-primary':a.state==='uncertain'?'border-destructive':''}>
            <CardHeader><CardTitle className="wrap-anywhere">#{a.id} · {actionLabel(a.action)}</CardTitle><CardDescription>{a.agent}</CardDescription><ApprovalStatus a={a}/></CardHeader>
            <CardContent className="grid gap-2">{a.reason && <p className="line-clamp-2 text-sm text-muted-foreground">{a.reason}</p>}
              <Button variant="outline" type="button" aria-pressed={selected===a.id} onClick={()=>setSelected(selected===a.id?null:a.id)}>{selected===a.id?'Fermer le détail':'Examiner la demande'}</Button></CardContent></Card>)}
        </section>
        {active && <ApprovalDetail a={active} />}
      </div>
      <p className="text-xs text-muted-foreground">Les autorisations financières fictives sont séparées. <a href="/module-finance" className="text-primary underline">Ouvrir leur interface dédiée</a>.</p>
    </>}
  </main>;
}
