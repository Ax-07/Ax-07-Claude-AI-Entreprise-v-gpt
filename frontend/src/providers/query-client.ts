import { QueryClient } from '@tanstack/react-query';
import { ApiError } from '../api/agents.ts';

export function isSessionError(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 401 || error.status === 403);
}

// Pas de cache persistant, pas de jeton ni d'identité côté React.
export function createAppQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 5_000,
        gcTime: 60_000,
        retry: false,
        refetchOnWindowFocus: query => !isSessionError(query.state.error),
        refetchOnReconnect: query => !isSessionError(query.state.error),
      },
      mutations: {
        retry: false, // une action externe ne doit jamais être répétée automatiquement
      },
    },
  });
}
