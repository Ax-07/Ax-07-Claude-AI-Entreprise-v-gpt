import {useState} from 'react';
import {RefreshCwIcon,MailIcon} from 'lucide-react';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from '@/components/ui/card';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {Badge} from '@/components/ui/badge';
import {NativeSelect,NativeSelectOption} from '@/components/ui/native-select';
import {Skeleton} from '@/components/ui/skeleton';
import {pageHref} from '@/components/layout/navigation';
import {dateLabel} from '@/features/sales/model';
import {useInbox} from '@/features/support/queries';
import {inboxLabels,filterMail,inboxMetrics} from './model';
export default function InboxPage(){
  const q=useInbox(),[term,setTerm]=useState(''),[status,setStatus]=useState(''),[selected,setSelected]=useState<number|null>(null),[page,setPage]=useState(1);
  const rows=q.isSuccess?q.data:[],m=inboxMetrics(rows),filtered=filterMail(rows,term,status),p=Math.min(page,Math.max(1,Math.ceil(filtered.length/25))),active=filtered.find(r=>r.id===selected);
  return <main id="main" tabIndex={-1} className="grid min-w-0 content-start gap-4">
    <header className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-sm text-muted-foreground">Clients / Messagerie</p><h1 className="text-3xl font-semibold">Messagerie</h1><p className="text-sm text-muted-foreground">Emails reçus · lecture seule</p></div><Button type="button" variant="outline" disabled={q.isFetching} onClick={()=>void q.refetch()}><RefreshCwIcon className="size-4" aria-hidden="true"/>Actualiser</Button></header>
    {q.isPending&&<Skeleton className="h-48" aria-label="Chargement des emails"/>}{q.isError&&<p role="alert" className="rounded-lg border border-destructive p-3">{q.error.message}</p>}
    {q.isSuccess&&<>
      <section className="grid grid-cols-2 gap-3 xl:grid-cols-4">{[['Emails chargés',m.total],['À traiter',m.waiting],['Répondus',m.replied],['Non distribués',m.bounce]].map(([label,v])=><Card size="sm" key={label}><CardHeader><CardDescription>{label}</CardDescription><CardTitle className="text-2xl">{v}</CardTitle></CardHeader></Card>)}</section>
      <p className="text-sm text-muted-foreground">Les 100 derniers emails reçus depuis la connexion de la boîte, au maximum. Les compteurs et la recherche portent sur ces messages. Actualiser relit uniquement la base locale.</p>
      <Card><CardContent className="grid gap-3 sm:grid-cols-2"><label className="grid gap-1 text-sm">Recherche<Input type="search" value={term} onChange={e=>{setTerm(e.target.value);setPage(1);setSelected(null);}} placeholder="Expéditeur, objet…"/></label><label className="grid gap-1 text-sm">État<NativeSelect value={status} onChange={e=>{setStatus(e.target.value);setPage(1);setSelected(null);}}><NativeSelectOption value="">Tous</NativeSelectOption>{[...new Set([...Object.keys(inboxLabels),...rows.map(m=>m.status)])].map(k=><NativeSelectOption key={k} value={k}>{inboxLabels[k]??k}</NativeSelectOption>)}</NativeSelect></label></CardContent></Card>
      <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
        <Card><CardHeader><CardTitle>Boîte de réception</CardTitle><CardDescription>{filtered.length} résultat(s) · page {p}/{Math.max(1,Math.ceil(filtered.length/25))}</CardDescription></CardHeader><CardContent className="grid gap-2">
          {filtered.slice((p-1)*25,p*25).map(m=><button type="button" key={m.id} aria-pressed={selected===m.id} className={'grid min-w-0 gap-1 rounded-lg border p-3 text-left hover:bg-muted focus-visible:outline-2 focus-visible:outline-primary '+(selected===m.id?'border-primary':'')} onClick={()=>setSelected(m.id)}><div className="flex flex-wrap justify-between gap-1"><strong className="text-sm wrap-anywhere">{m.from_name||m.from_addr}</strong><span className="text-xs text-muted-foreground">{dateLabel(m.received_at)}</span></div><span className="text-sm wrap-anywhere">{m.subject||'Sans objet'}</span><div><Badge variant={m.status==='bounce'?'destructive':'outline'}>{inboxLabels[m.status]??m.status}</Badge></div></button>)}
          {!filtered.length&&<p className="text-sm text-muted-foreground">Aucun email pour ces critères.</p>}<div className="flex flex-wrap gap-2"><Button type="button" size="sm" variant="outline" disabled={p===1} onClick={()=>{setPage(p-1);setSelected(null);}}>Précédent</Button><Button type="button" size="sm" variant="outline" disabled={p*25>=filtered.length} onClick={()=>{setPage(p+1);setSelected(null);}}>Suivant</Button></div>
        </CardContent></Card>
        <Card>{active?<><CardHeader><CardTitle className="wrap-anywhere">{active.subject||'Sans objet'}</CardTitle><CardDescription className="wrap-anywhere">{active.from_name||''} · {active.from_addr} · {dateLabel(active.received_at)}</CardDescription></CardHeader><CardContent className="grid gap-3"><div><Badge variant={active.status==='bounce'?'destructive':'outline'}>{inboxLabels[active.status]??active.status}</Badge></div>{active.reason&&<p className="text-sm text-muted-foreground">{active.reason}</p>}<div className="rounded-lg border p-3 whitespace-pre-wrap wrap-anywhere text-sm">{active.body||'(vide)'}</div>{active.task_id&&<p className="text-sm">Tâche associée #{active.task_id}</p>}<div className="flex flex-wrap gap-3"><a className="text-sm text-primary underline" href={pageHref('support')}>Support client</a><a className="text-sm text-primary underline" href={pageHref('decisions')}>Centre de décisions</a><a className="text-sm text-primary underline" href={pageHref('prospects')}>Prospection</a></div></CardContent></>:<CardContent className="grid justify-items-center gap-2 py-12 text-muted-foreground"><MailIcon className="size-8" aria-hidden="true"/><p className="text-sm">Sélectionne un email pour le consulter.</p></CardContent>}</Card>
      </div>
    </>}
    <p className="text-sm text-muted-foreground">Le contenu des emails est affiché en texte, sans rendu HTML ni chargement de ressources distantes. Aucun envoi depuis cet écran. <a className="text-primary underline" href="/#inbox">Messagerie historique</a></p>
  </main>;
}
