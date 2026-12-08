import { ApiError } from './agents.ts';
import { parseApprovals, type Approval } from '../features/decisions/model.ts';
export async function getApprovals({ signal, fetcher = globalThis.fetch }: {signal?: AbortSignal;fetcher?: typeof fetch} = {}): Promise<Approval[]> {
  const r = await fetcher('/api/approvals', {
    method:'GET', credentials:'same-origin', cache:'no-store', redirect:'error',
    headers:{Accept:'application/json'}, signal,
  });
  if (r.status === 401) throw new ApiError(401,'Session absente ou expirée. Rouvre Command HQ avec ton lien de connexion.');
  if (!r.ok) throw new ApiError(r.status,'Le serveur a répondu avec une erreur ('+r.status+').');
  let value: unknown;
  try { value = await r.json(); } catch { throw new ApiError(502,'Réponse JSON inattendue du serveur.'); }
  const parsed = parseApprovals(value);
  if (parsed === null) throw new ApiError(502,'Contrat du centre de décisions inattendu.');
  return parsed;
}
