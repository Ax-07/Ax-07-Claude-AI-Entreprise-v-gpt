import type { Agent } from '../../types/agent.ts';

export const STATES = Object.freeze({
  running: 'En cours',
  waiting: 'En attente',
  idle: 'Disponible',
});
export type AgentFilter = keyof typeof STATES | 'all';
export const stateLabel = (state: string | undefined) =>
  state && Object.hasOwn(STATES, state) ? STATES[state as keyof typeof STATES] : 'État inconnu';

function normalized(value: unknown) {
  return String(value ?? '').normalize('NFD').replace(/\p{Diacritic}/gu, '').toLocaleLowerCase('fr');
}
export function filterAgents(agents: Agent[], query: string, state: AgentFilter) {
  const term = normalized(query).trim();
  return agents.filter(agent =>
    (state === 'all' || agent.state === state) &&
    [agent.name, agent.title, agent.division, agent.pole].some(value => normalized(value).includes(term))
  );
}
export function agentCounts(agents: Agent[]) {
  return {
    total: agents.length,
    running: agents.filter(a => a.state === 'running').length,
    waiting: agents.filter(a => a.state === 'waiting').length,
    idle: agents.filter(a => a.state === 'idle').length,
  };
}
export function costLabel(value: number | undefined) {
  return typeof value === 'number' && Number.isFinite(value)
    ? value.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 4 }) + ' $'
    : '—';
}
