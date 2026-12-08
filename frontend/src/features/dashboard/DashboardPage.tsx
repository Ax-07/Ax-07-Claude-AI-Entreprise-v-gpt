import { useState } from 'react';
import { ActivityIcon, BotIcon, CheckCircleIcon, ChartNoAxesCombinedIcon, WalletIcon, ZapIcon, RefreshCwIcon, AlertTriangleIcon, ArrowUpRightIcon, CalendarIcon, TargetIcon } from 'lucide-react';
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from '@/components/ui/table';
import { pageHref } from '@/components/layout/navigation';
import { useStatus, useInsights } from './queries';
import { chartSegments, eur, usd, percentage, priorities, systemAlerts, type DashboardStatus, type Period, type Insights } from './model';

function Meter({ value, max, label }: { value: number; max: number; label: string }) {
  // Native progress et attributs SVG : aucun style injecté par JavaScript.
  return <progress className="hq-meter" max={100} value={percentage(value, max)} aria-label={label} />;
}
function Sparkline({ label, values, max, color }: { label: string; values: (number | null)[]; max: number; color: string }) {
  const paths = chartSegments(values, max);
  return <div className="min-w-0 rounded-lg border p-3">
    <h3 className="text-sm font-medium">{label}</h3>
    <svg viewBox="0 0 300 100" className="mt-2 w-full" role="img" aria-label={label + ' — données détaillées dans le tableau'}>
      {[4, 50, 96].map(y => <line key={y} x1={4} y1={y} x2={296} y2={y} stroke="var(--border)" />)}
      {paths.map((path, i) => <g key={i}>
        <polyline points={path} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" />
        {path.split(' ').map((point, j) => { const [x,y] = point.split(','); return <circle key={j} cx={x} cy={y} r={2.2} fill={color} />; })}
      </g>)}
    </svg>
    {!paths.length && <p className="text-xs text-muted-foreground">Aucun résultat évalué sur la période.</p>}
    <div className="flex justify-between text-xs text-muted-foreground"><span>Début</span><span>Fin</span></div>
  </div>;
}
function LoadingCards() {
  return <div role="status" aria-label="Chargement" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
    <span className="sr-only">Chargement…</span>
    {Array.from({ length: 6 }, (_, i) => <Skeleton className="h-28" key={i} />)}
  </div>;
}
function Metrics({ s }: { s: DashboardStatus }) {
  const t = s.tasks;
  const b = s.budget;
  const items = [
    { label: 'Agents actifs', value: s.active_agents, detail: 'sur ' + s.agents_total + ' agents', icon: BotIcon, page: 'agents' },
    { label: 'Tâches en cours', value: t.pending + t.running, detail: t.running + ' en exécution · ' + t.blocked + ' bloquées', icon: ActivityIcon, page: 'missions' },
    { label: 'Tâches terminées', value: t.done, detail: t.done_today + ' aujourd’hui', icon: CheckCircleIcon, page: 'missions' },
    { label: 'Réussite vérifiée', value: s.verified_rate === null ? '—' : s.verified_rate + ' %', detail: s.evaluated_tasks + ' résultats évalués', icon: ChartNoAxesCombinedIcon, page: 'agents' },
    { label: s.stripe ? 'CA réel du mois' : 'CA réel enregistré', value: eur(s.real_revenue_month), detail: s.stripe ? (s.revenue.test_month ? s.revenue.test_month + ' paiements test exclus' : 'Hors paiements de test') : 'Stripe non configuré · données locales', icon: WalletIcon, page: 'analyses' },
    { label: 'Budget API aujourd’hui', value: usd(b.day), detail: 'Plafond : ' + usd(b.day_limit), icon: ZapIcon, page: 'analyses' },
  ] as const;
  return <section aria-label="Indicateurs clés" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
    {items.map(item => <Card key={item.label} size="sm">
      <CardHeader><div className="flex items-center justify-between gap-2"><CardDescription>{item.label}</CardDescription>
        <item.icon className="size-5 shrink-0 text-primary" aria-hidden="true" /></div>
        <CardTitle className="text-2xl tabular-nums">{item.value}</CardTitle></CardHeader>
      <CardContent className="flex items-end justify-between gap-2"><span className="text-xs text-muted-foreground">{item.detail}</span>
        <a href={pageHref(item.page)} className="text-primary" aria-label={'Voir le détail : ' + item.label}><ArrowUpRightIcon className="size-4" aria-hidden="true" /></a></CardContent>
    </Card>)}
  </section>;
}
function Overview({ s }: { s: DashboardStatus }) {
  const urgent = priorities(s);
  const alerts = systemAlerts(s);
  const b = s.budget;
  return <>
    {alerts.length > 0 && <Card className="border-destructive/60"><CardContent className="flex gap-3">
      <AlertTriangleIcon className="mt-1 size-5 shrink-0 text-destructive" aria-hidden="true" />
      <div><h2 className="font-semibold">Alertes système</h2><ul className="mt-1 grid gap-1 text-sm">{alerts.map(a => <li key={a}>{a}</li>)}</ul></div>
    </CardContent></Card>}
    <Card><CardHeader><CardTitle>{urgent.some(p => p.value > 0) ? 'À traiter en priorité' : 'Aucune action prioritaire'}</CardTitle>
      <CardDescription>Décisions, incidents et suivi opérationnel</CardDescription></CardHeader>
      <CardContent className="grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-6">
        {urgent.map(p => <a className="rounded-lg border p-3 hover:bg-secondary" key={p.label} href={pageHref(p.page)}>
          <div className={p.value ? 'text-xl font-semibold text-primary tabular-nums' : 'text-xl font-semibold tabular-nums'}>{p.value}</div><div className="text-xs text-muted-foreground">{p.label}</div></a>)}
      </CardContent></Card>
    <section className="grid gap-3 xl:grid-cols-3" aria-label="Objectifs et budget">
      <Card><CardHeader><CardTitle>Objectif actif</CardTitle><CardDescription>Avancement des tâches</CardDescription></CardHeader>
        <CardContent className="grid gap-3">{s.objective ? <><div className="flex gap-2"><TargetIcon className="size-5 shrink-0 text-primary" aria-hidden="true" /><p className="wrap-anywhere">{s.objective.text}</p></div>
          <Meter value={s.objective.tasks_done} max={s.objective.tasks_total} label="Avancement de l’objectif" />
          <p className="text-sm text-muted-foreground">{s.objective.tasks_done} / {s.objective.tasks_total} tâches · {percentage(s.objective.tasks_done, s.objective.tasks_total)} %</p></> : <p className="text-sm text-muted-foreground">Aucun objectif actif.</p>}
          <a className="text-sm text-primary underline" href={pageHref('objectives')}>Gérer les objectifs dans le cockpit</a></CardContent></Card>
      <Card><CardHeader><CardTitle>Consommation API</CardTitle><CardDescription>Plafonds configurés côté serveur</CardDescription></CardHeader>
        <CardContent className="grid gap-3">{[{ name: 'Jour', value: b.day, limit: b.day_limit }, { name: 'Mois', value: b.month, limit: b.month_limit }].map(p =>
          <div className="grid gap-1.5" key={p.name}><div className="flex flex-wrap justify-between gap-1 text-sm"><span>{p.name}</span><span className="tabular-nums">{usd(p.value)} / {usd(p.limit)}</span></div>
            <Meter value={p.value} max={p.limit} label={'Budget ' + p.name} /></div>)}
          <a className="text-sm text-primary underline" href={pageHref('analyses')}>Détail des finances</a></CardContent></Card>
      <Card><CardHeader><CardTitle>Progression de l’entreprise</CardTitle><CardDescription>Score indicatif, pas un indicateur financier</CardDescription></CardHeader>
        <CardContent className="grid gap-3"><div className="flex items-center gap-2"><Badge>Niveau {s.level}</Badge><span className="text-sm">{s.xp} XP</span></div>
          <Meter value={s.level_progress} max={100} label="Progression du niveau" />
          {s.achievements.map(a => <div key={a.name} className="grid gap-1"><div className="flex justify-between gap-2 text-xs"><span title={a.desc}>{a.name}</span><span className="shrink-0 tabular-nums">{a.value}/{a.max}</span></div><Meter value={a.value} max={a.max} label={a.name} /></div>)}
        </CardContent></Card>
    </section>
  </>;
}
function TrendsContent({ d, period }: { d: Insights; period: Period }) {
  return <>
    <Card><CardHeader><CardTitle>Performance · {period} jours</CardTitle><CardDescription>Dates de dernière mise à jour des tâches, pas un historique immuable</CardDescription></CardHeader>
      <CardContent className="grid gap-3">
        <div className="grid gap-3 lg:grid-cols-3">
          <Sparkline label="Tâches terminées" values={d.done} max={Math.max(1, ...d.done)} color="var(--chart-2)" />
          <Sparkline label="Dépenses API (USD)" values={d.cost} max={Math.max(.01, ...d.cost)} color="var(--chart-3)" />
          <Sparkline label="Réussite vérifiée (%)" values={d.verified_rate} max={100} color="var(--chart-1)" />
        </div>
        <p className="text-sm text-muted-foreground">{d.done.reduce((a,b) => a+b, 0)} tâches terminées · {usd(d.cost.reduce((a,b) => a+b, 0))}</p>
        <details><summary className="cursor-pointer text-sm font-medium">Données quotidiennes</summary>
          <Table><TableHeader><TableRow>{['Date', 'Terminées', 'Vérifiées', 'Coût API', 'Réussite vérifiée'].map(label => <TableHead scope="col" key={label}>{label}</TableHead>)}</TableRow></TableHeader>
            <TableBody>{d.days.map((day,i) => <TableRow key={day}><TableCell>{day}</TableCell><TableCell>{d.done[i]}</TableCell><TableCell>{d.verified[i]}</TableCell><TableCell>{usd(d.cost[i])}</TableCell><TableCell>{d.verified_rate[i] === null ? '—' : d.verified_rate[i] + ' %'}</TableCell></TableRow>)}</TableBody></Table>
        </details>
      </CardContent></Card>
    <div className="grid gap-3 xl:grid-cols-2">
      <Card><CardHeader><CardTitle>Activité commerciale</CardTitle><CardDescription>Volumes cumulés indépendants — pas un entonnoir</CardDescription></CardHeader>
        <CardContent className="grid gap-3">{d.pipeline.map(p => <div className="grid gap-1" key={p.stage}>
          <div className="flex justify-between gap-2 text-sm">{p.open ? <a href={pageHref(p.open)} className="text-primary underline">{p.stage}</a> : <span>{p.stage}</span>}<strong className="tabular-nums">{p.value}</strong></div>
          <Meter value={p.value} max={Math.max(1, ...d.pipeline.map(p => p.value))} label={p.stage} /></div>)}
          <div className="rounded-lg border p-3"><h3 className="font-medium">Cohorte de prospection · {period} jours</h3>
            <p className="my-2 text-xs text-muted-foreground">Premiers contacts sur la période ; réponses et achats observés depuis ce contact. Correspondance par email, sans preuve d’attribution.</p>
            <dl className="grid grid-cols-[1fr_auto] gap-1 text-sm"><dt>Contactés</dt><dd>{d.commercial.contacted}</dd><dt>Réponses observées</dt><dd>{d.commercial.answered}</dd><dt>Acheteurs réels identifiés</dt><dd>{d.commercial.paid}</dd></dl>
          </div></CardContent></Card>
      <Card><CardHeader><CardTitle>Prochaines échéances</CardTitle><CardDescription>Planification renvoyée par le moteur</CardDescription></CardHeader>
        <CardContent className="grid gap-3">{d.schedule.length === 0 && <p className="text-sm text-muted-foreground">Aucune échéance renseignée.</p>}
          {d.schedule.map((e, i) => <div className="flex items-start gap-3 border-b pb-3 last:border-0" key={e.at + '-' + i}>
            <CalendarIcon className="size-5 shrink-0 text-primary" aria-hidden="true" /><div><p className="text-sm font-medium">{e.title}</p><p className="text-xs text-muted-foreground">{e.who} · <time dateTime={e.at}>{new Date(e.at).toLocaleString('fr-FR')}</time></p></div>
          </div>)}</CardContent></Card>
    </div>
  </>;
}
function Trends() {
  const [period, setPeriod] = useState<Period>(7);
  const query = useInsights(period);
  return <section className="grid gap-3" aria-label="Tendances">
    <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-lg font-semibold">Tendances et activité</h2>
      <div className="flex items-center gap-1" role="group" aria-label="Période">{([7,30] as const).map(days => <Button key={days} size="sm" type="button" variant={period === days ? 'default' : 'outline'} aria-pressed={period === days} onClick={() => setPeriod(days)}>{days} jours</Button>)}
        <Button type="button" size="sm" variant="ghost" disabled={query.isFetching} onClick={() => void query.refetch()} aria-label="Actualiser les tendances"><RefreshCwIcon className="size-4" aria-hidden="true" /></Button>
      </div></div>
    {query.isError ? <p role="alert" className="rounded-lg border border-destructive p-3 text-sm">{query.error.message}</p> : query.isPending ? <Skeleton className="h-48" aria-label="Chargement des tendances" /> : <TrendsContent d={query.data} period={period} />}
  </section>;
}
export default function DashboardPage() {
  const query = useStatus();
  const s = query.isError ? undefined : query.data;
  return <main id="main" tabIndex={-1} className="grid min-w-0 gap-4">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <div><p className="text-sm text-muted-foreground">{s?.company ?? 'Pilotage'}</p><h1 className="text-3xl font-semibold tracking-tight">Centre de commandement</h1>
        <p className="text-sm text-muted-foreground">Vue d’ensemble · lecture seule du profil connecté</p></div>
      <div className="flex flex-wrap items-center gap-2">
        {s && <Badge variant={s.engine.running ? 'secondary' : 'destructive'}>{s.engine.running ? 'Cycle récent' : 'Cycle absent ou ancien'}</Badge>}
        <Button type="button" variant="outline" disabled={query.isFetching} onClick={() => void query.refetch()}><RefreshCwIcon className="size-4" aria-hidden="true" /> Actualiser</Button>
      </div>
    </header>
    {query.isError && <p role="alert" className="rounded-lg border border-destructive p-4">{query.error.message} <a className="underline" href="/">Retour au cockpit</a></p>}
    {query.isPending && <LoadingCards />}
    {s && <><p className="text-xs text-muted-foreground">Actualisé à {new Date(query.dataUpdatedAt).toLocaleTimeString('fr-FR')} · dernier cycle : {s.engine.last_cycle_at ? new Date(s.engine.last_cycle_at).toLocaleString('fr-FR') : 'aucun enregistré'}</p>
      <Metrics s={s} /><Overview s={s} /><Trends />
      <Card><CardContent className="grid gap-2 sm:flex sm:items-center sm:justify-between"><div><h2 className="font-medium">Ville, file des tâches et journal complet</h2><p className="text-sm text-muted-foreground">Ces vues et les actions métier restent disponibles dans le cockpit existant.</p></div><a className="shrink-0 text-sm text-primary underline" href="/">Ouvrir le cockpit historique</a></CardContent></Card>
    </>}
  </main>;
}
