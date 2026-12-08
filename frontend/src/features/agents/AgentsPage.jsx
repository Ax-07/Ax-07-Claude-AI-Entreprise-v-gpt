import React, { useEffect, useState } from 'react';
import { getAgents } from '../../api/agents.js';
import { STATES, stateLabel, filterAgents, agentCounts, costLabel } from './model.js';

function AgentDetails({ agent }) {
  return (
    <section className="panel details" aria-labelledby="detail-title">
      <h2 id="detail-title">{agent.title}</h2>
      <p>{agent.division} · {stateLabel(agent.state)}</p>
      <p>{agent.mission || 'Mission non renseignée.'}</p>
      <dl>
        <dt>Modèle</dt><dd>{agent.model || '—'}</dd>
        <dt>Tâches vérifiées</dt><dd>{agent.verified ?? '—'}</dd>
        <dt>Réussite vérifiée</dt><dd>{agent.success_rate == null ? '—' : agent.success_rate + ' %'}</dd>
        <dt>Coût du mois</dt><dd>{costLabel(agent.cost_month)}</dd>
        <dt>Tâche en cours</dt><dd>{agent.current?.title || 'Aucune'}</dd>
      </dl>
      <details>
        <summary>Outils autorisés ({agent.granted_tools?.length ?? 0})</summary>
        <ul>{(agent.granted_tools || []).map(tool => <li key={tool}>{tool}</li>)}</ul>
        <p>Certains outils peuvent rester indisponibles selon le contexte ou la configuration.</p>
      </details>
      <a href="/?vue=agents">Retrouver la fiche complète dans le cockpit actuel</a>
    </section>
  );
}

export default function AgentsPage() {
  const [request, setRequest] = useState(0);
  const [result, setResult] = useState({ loading: true, data: [], error: null });
  const [query, setQuery] = useState('');
  const [state, setState] = useState('all');
  const [view, setView] = useState('cards');
  const [selected, setSelected] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    getAgents({ signal: controller.signal }).then(data => {
      if (!controller.signal.aborted) setResult({ loading: false, data, error: null });
    }).catch(error => {
      if (!controller.signal.aborted) setResult({ loading: false, data: [], error });
    });
    return () => controller.abort();
  }, [request]);

  const reload = () => {
    setResult({ loading: true, data: [], error: null });
    setRequest(value => value + 1);
  };
  const rows = filterAgents(result.data, query, state);
  const counts = agentCounts(result.data);
  const active = result.data.find(agent => agent.name === selected);
  const choose = agent => setSelected(agent.name);

  return (
    <main id="main">
      <header className="page-header">
        <div><p className="eyebrow">Pilotage / aperçu de migration</p><h1>Équipe IA</h1>
          <p>Les données réelles de Command HQ, en lecture seule.</p></div>
        <button type="button" onClick={reload} disabled={result.loading}>Actualiser</button>
      </header>
      {result.loading && <p role="status">Chargement des agents…</p>}
      {result.error && <div role="alert" className="panel">
        <h2>Impossible de charger l’équipe</h2><p>{result.error.message}</p>
        <a href="/">Retour au cockpit</a>
      </div>}
      {!result.loading && !result.error && <>
        <section className="metrics" aria-label="Indicateurs de l’équipe">
          {[['Agents', counts.total], ['En cours', counts.running], ['En attente', counts.waiting], ['Disponibles', counts.idle]]
            .map(([label, count]) => <div className="panel metric" key={label}><span>{label}</span><strong>{count}</strong></div>)}
        </section>
        <section className="panel filters" aria-label="Filtres">
          <label>Rechercher un agent<input value={query} onChange={event => setQuery(event.target.value)} placeholder="Nom, division ou rôle" /></label>
          <label>État<select value={state} onChange={event => setState(event.target.value)}>
            <option value="all">Tous les états</option>
            {Object.entries(STATES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select></label>
          <label>Affichage<select value={view} onChange={event => setView(event.target.value)}>
            <option value="cards">Cartes</option><option value="table">Tableau</option>
          </select></label>
        </section>
        <p className="muted" role="status">{rows.length} agent(s) sur {counts.total}</p>
        {rows.length === 0 ? <p className="panel">Aucun agent pour ces critères.</p> : view === 'cards' ?
          <section className="agent-grid" aria-label="Agents">
            {rows.map(agent => <button className="panel agent-card" type="button" key={agent.name}
              onClick={() => choose(agent)} aria-pressed={selected === agent.name}>
              <strong>{agent.title}</strong><span>{agent.division}</span>
              <span className="state">{stateLabel(agent.state)}</span>
              <span>{agent.verified ?? '—'} vérifiée(s) · {costLabel(agent.cost_month)} ce mois</span>
            </button>)}
          </section> :
          <div className="panel table-wrap"><table>
            <caption>Agents de l’entreprise</caption>
            <thead><tr>{['Agent', 'Division', 'État', 'Vérifiées', 'Coût mensuel'].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
            <tbody>{rows.map(agent => <tr key={agent.name}>
              <td><button type="button" onClick={() => choose(agent)} aria-pressed={selected === agent.name}>{agent.title}</button></td>
              <td>{agent.division}</td><td>{stateLabel(agent.state)}</td>
              <td>{agent.verified ?? '—'}</td><td>{costLabel(agent.cost_month)}</td>
            </tr>)}</tbody>
          </table></div>}
        {active && <AgentDetails agent={active} />}
      </>}
    </main>
  );
}
