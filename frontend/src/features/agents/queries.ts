import { queryOptions, useQuery } from '@tanstack/react-query';
import { getAgents } from '../../api/agents.ts';
import { isSessionError } from '../../providers/query-client.ts';

export const agentsKey = ['agents'] as const;
export const agentsQueryOptions = () => queryOptions({
  queryKey: agentsKey,
  queryFn: ({ signal }) => getAgents({ signal }),
  refetchInterval: query => isSessionError(query.state.error) ? false : 5_000,
  refetchIntervalInBackground: false,
});

export function useAgents() {
  return useQuery(agentsQueryOptions());
}
