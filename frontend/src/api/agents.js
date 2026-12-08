// L'API et le cookie de session restent gérés par le serveur Python.
export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export async function getAgents({ signal, fetcher = globalThis.fetch } = {}) {
  const response = await fetcher('/api/agents', {
    method: 'GET',
    credentials: 'same-origin',
    cache: 'no-store',
    redirect: 'error',
    headers: { Accept: 'application/json' },
    signal,
  });
  if (response.status === 401) {
    throw new ApiError(401, 'Session absente ou expirée. Rouvre Command HQ avec ton lien de connexion.');
  }
  if (!response.ok) {
    throw new ApiError(response.status, 'Le serveur a répondu avec une erreur (' + response.status + ').');
  }
  const agents = await response.json();
  if (!Array.isArray(agents) || agents.some(agent =>
    !agent || typeof agent.name !== 'string' || typeof agent.title !== 'string'
  )) {
    throw new ApiError(502, 'Réponse inattendue du serveur.');
  }
  return agents;
}
