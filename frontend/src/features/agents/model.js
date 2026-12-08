export const STATES = Object.freeze({
  running: 'En cours',
  waiting: 'En attente',
  idle: 'Disponible',
});

export const stateLabel = state => Object.hasOwn(STATES, state) ? STATES[state] : 'État inconnu';

function normalized(value) {
  return String(value ?? '').normalize('NFD').replace(/\p{Diacritic}/gu, '').toLocaleLowerCase('fr');
}

export function filterAgents(agents, query, state) {
  const term = normalized(query).trim();
  return agents.filter(agent =>
    (state === 'all' || agent.state === state) &&
    [agent.name, agent.title, agent.division, agent.pole].some(value => normalized(value).includes(term))
  );
}

export function agentCounts(agents) {
  return {
    total: agents.length,
    running: agents.filter(a => a.state === 'running').length,
    waiting: agents.filter(a => a.state === 'waiting').length,
    idle: agents.filter(a => a.state === 'idle').length,
  };
}

export function costLabel(value) {
  return typeof value === 'number' && Number.isFinite(value)
    ? value.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 4 }) + ' $'
    : '—';
}
