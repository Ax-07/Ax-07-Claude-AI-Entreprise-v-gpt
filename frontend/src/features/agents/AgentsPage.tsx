import { useId, useState } from 'react';
import { RefreshCwIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select';
import { Skeleton } from '@/components/ui/skeleton';
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell, TableCaption } from '@/components/ui/table';
import { useUIStore } from '@/stores/ui.store';
import type { Agent } from '@/types/agent';
import { STATES, stateLabel, filterAgents, agentCounts, costLabel, type AgentFilter } from './model.ts';
import { useAgents } from './queries.ts';

function AgentDetails({ agent }: { agent: Agent }) {
  const id = useId();
  return (
    <section aria-labelledby={id}>
      <Card>
        <CardHeader>
          <h2 id={id} className="text-xl font-semibold">{agent.title}</h2>
          <CardDescription>{agent.division} · {stateLabel(agent.state)}</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 wrap-anywhere">
          <p>{agent.mission || 'Mission non renseignée.'}</p>
          <dl className="grid grid-cols-[minmax(0,1fr)_minmax(0,2fr)] gap-2 text-sm">
            <dt className="text-muted-foreground">Modèle</dt><dd>{agent.model || '—'}</dd>
            <dt className="text-muted-foreground">Tâches vérifiées</dt><dd>{agent.verified ?? '—'}</dd>
            <dt className="text-muted-foreground">Réussite vérifiée</dt><dd>{agent.success_rate == null ? '—' : agent.success_rate + ' %'}</dd>
            <dt className="text-muted-foreground">Coût du mois</dt><dd>{costLabel(agent.cost_month)}</dd>
            <dt className="text-muted-foreground">Tâche en cours</dt><dd>{agent.current?.title || 'Aucune'}</dd>
          </dl>
          <details className="rounded-md border p-3">
            <summary className="cursor-pointer">Outils autorisés ({agent.granted_tools?.length ?? 0})</summary>
            <ul className="my-2 flex flex-wrap gap-2">{(agent.granted_tools || []).map(tool => <li key={tool}><Badge variant="outline">{tool}</Badge></li>)}</ul>
            <p className="text-xs text-muted-foreground">Certains outils peuvent rester indisponibles selon le contexte ou la configuration.</p>
          </details>
          <a className="text-primary underline underline-offset-4" href="/?vue=agents">Retrouver la fiche complète dans le cockpit actuel</a>
        </CardContent>
      </Card>
    </section>
  );
}

export default function AgentsPage() {
  const result = useAgents();
  const [query, setQuery] = useState('');
  const [state, setState] = useState<AgentFilter>('all');
  const [selected, setSelected] = useState<string | null>(null);
  const view = useUIStore(store => store.agentsView);
  const setView = useUIStore(store => store.setAgentsView);
  // Même si Query conserve sa dernière réponse en mémoire après un échec,
  // ne jamais afficher les données périmées après une erreur (dont expiration de session).
  const agents = result.isError ? [] : result.data ?? [];
  const rows = filterAgents(agents, query, state);
  const counts = agentCounts(agents);
  const active = agents.find(agent => agent.name === selected);
  const choose = (agent: Agent) => setSelected(agent.name);

  return (
    <main id="main" tabIndex={-1} className="grid min-w-0 content-start gap-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div><p className="text-sm text-muted-foreground">Pilotage / Équipe</p><h1 className="text-3xl font-semibold tracking-tight">Équipe IA</h1>
          <p className="text-sm text-muted-foreground">Les données de Command HQ, en lecture seule.</p></div>
        <Button type="button" variant="outline" onClick={() => void result.refetch()} disabled={result.isFetching}>
          <RefreshCwIcon className="size-4" aria-hidden="true" /> Actualiser
        </Button>
      </header>
      {result.isPending && <section aria-label="Chargement des agents" role="status" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <span className="sr-only">Chargement des agents…</span>
        {Array.from({ length: 4 }, (_, i) => <Skeleton className="h-24" key={i} />)}
      </section>}
      {result.isError && <div role="alert" className="rounded-xl border border-destructive bg-card p-5">
        <h2 className="font-semibold">Impossible de charger l’équipe</h2>
        <p className="my-2 text-sm">{result.error.message}</p><a className="text-primary underline" href="/">Retour au cockpit</a>
      </div>}
      {!result.isPending && !result.isError && <>
        <section className="grid grid-cols-2 gap-3 xl:grid-cols-4" aria-label="Indicateurs de l’équipe">
          {[['Agents', counts.total], ['En cours', counts.running], ['En attente', counts.waiting], ['Disponibles', counts.idle]]
            .map(([label, count]) => <Card key={label} size="sm"><CardHeader><CardDescription>{label}</CardDescription>
              <CardTitle className="text-3xl tabular-nums">{count}</CardTitle></CardHeader></Card>)}
        </section>
        <Card>
          <CardContent className="grid gap-3 md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)]">
            <label className="grid gap-1.5 text-sm">Rechercher un agent
              <Input value={query} onChange={event => setQuery(event.target.value)} placeholder="Nom, division ou rôle" />
            </label>
            <label className="grid gap-1.5 text-sm">État
              <NativeSelect className="w-full" value={state} onChange={event => setState(event.target.value as AgentFilter)}>
                <NativeSelectOption value="all">Tous les états</NativeSelectOption>
                {Object.entries(STATES).map(([key, label]) => <NativeSelectOption key={key} value={key}>{label}</NativeSelectOption>)}
              </NativeSelect>
            </label>
            <label className="grid gap-1.5 text-sm">Affichage
              <NativeSelect className="w-full" value={view} onChange={event => setView(event.target.value === 'table' ? 'table' : 'cards')}>
                <NativeSelectOption value="cards">Cartes</NativeSelectOption><NativeSelectOption value="table">Tableau</NativeSelectOption>
              </NativeSelect>
            </label>
          </CardContent>
        </Card>
        <p className="text-sm text-muted-foreground" role="status">{rows.length} agent(s) sur {counts.total}</p>
        {rows.length === 0 ? <Card><CardContent>Aucun agent pour ces critères.</CardContent></Card> : view === 'cards' ?
          <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4" aria-label="Agents">
            {rows.map(agent => <Card key={agent.name} className={selected === agent.name ? 'border-primary' : ''}>
              <CardHeader><CardTitle className="wrap-anywhere">{agent.title}</CardTitle><CardDescription>{agent.division}</CardDescription></CardHeader>
              <CardContent className="grid gap-3">
                <Badge variant={agent.state === 'running' ? 'default' : 'secondary'}>{stateLabel(agent.state)}</Badge>
                <span className="text-xs text-muted-foreground">{agent.verified ?? '—'} vérifiée(s) · {costLabel(agent.cost_month)} ce mois</span>
                <Button type="button" variant="outline" onClick={() => choose(agent)} aria-pressed={selected === agent.name}
                  aria-label={'Voir la fiche : ' + agent.title}>Voir la fiche</Button>
              </CardContent>
            </Card>)}
          </section> :
          <Card><CardContent className="min-w-0">
            <Table>
              <TableCaption>Agents de l’entreprise</TableCaption>
              <TableHeader><TableRow>{['Agent', 'Division', 'État', 'Vérifiées', 'Coût mensuel'].map(label => <TableHead key={label} scope="col">{label}</TableHead>)}</TableRow></TableHeader>
              <TableBody>{rows.map(agent => <TableRow key={agent.name}>
                <TableCell><Button type="button" variant="ghost" onClick={() => choose(agent)} aria-pressed={selected === agent.name}>{agent.title}</Button></TableCell>
                <TableCell>{agent.division}</TableCell><TableCell><Badge variant="secondary">{stateLabel(agent.state)}</Badge></TableCell>
                <TableCell>{agent.verified ?? '—'}</TableCell><TableCell>{costLabel(agent.cost_month)}</TableCell>
              </TableRow>)}</TableBody>
            </Table>
          </CardContent></Card>}
        {active && <AgentDetails agent={active} />}
      </>}
    </main>
  );
}
