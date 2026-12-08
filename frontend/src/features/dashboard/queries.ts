import { queryOptions, useQuery } from '@tanstack/react-query';
import { getStatus, getInsights } from '../../api/dashboard.ts';
import { isSessionError } from '../../providers/query-client.ts';
import type { Period } from './model.ts';

export const statusKey = ['status'] as const;
export const statusOptions = () => queryOptions({
  queryKey: statusKey,
  queryFn: ({ signal }) => getStatus({ signal }),
  refetchInterval: query => isSessionError(query.state.error) ? false : 5_000,
  refetchIntervalInBackground: false,
});
export const insightsOptions = (period: Period) => queryOptions({
  queryKey: ['insights', period] as const,
  queryFn: ({ signal }) => getInsights(period, { signal }),
  staleTime: 30_000,
  refetchInterval: query => isSessionError(query.state.error) ? false : 30_000,
  refetchIntervalInBackground: false,
});
export const useStatus = () => useQuery(statusOptions());
export const useInsights = (period: Period) => useQuery(insightsOptions(period));
