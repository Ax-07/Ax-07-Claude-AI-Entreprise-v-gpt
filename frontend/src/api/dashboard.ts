import { ApiError } from './agents.ts';
import { parseStatus, parseInsights, type DashboardStatus, type Insights, type Period } from '../features/dashboard/model.ts';

async function getDashboardJson(path: string, signal?: AbortSignal, fetcher: typeof fetch = globalThis.fetch): Promise<unknown> {
  const response = await fetcher(path, {
    method: 'GET', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
    headers: { Accept: 'application/json' }, signal,
  });
  if (response.status === 401) throw new ApiError(401, 'Session absente ou expirée. Rouvre Command HQ avec ton lien de connexion.');
  if (!response.ok) throw new ApiError(response.status, 'Le serveur a répondu avec une erreur (' + response.status + ').');
  try { return await response.json(); } catch { throw new ApiError(502, 'Réponse JSON inattendue du serveur.'); }
}
export async function getStatus({ signal, fetcher }: { signal?: AbortSignal; fetcher?: typeof fetch } = {}): Promise<DashboardStatus> {
  const parsed = parseStatus(await getDashboardJson('/api/status', signal, fetcher));
  if (!parsed) throw new ApiError(502, 'Contrat du tableau de bord inattendu.');
  return parsed;
}
export async function getInsights(period: Period, { signal, fetcher }: { signal?: AbortSignal; fetcher?: typeof fetch } = {}): Promise<Insights> {
  if (period !== 7 && period !== 30) throw new ApiError(400, 'Période non prise en charge.');
  const parsed = parseInsights(await getDashboardJson('/api/insights?days=' + period, signal, fetcher), period);
  if (!parsed) throw new ApiError(502, 'Contrat des tendances inattendu.');
  return parsed;
}
