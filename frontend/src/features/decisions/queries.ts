import { queryOptions, useQuery } from '@tanstack/react-query';
import { getApprovals } from '../../api/approvals.ts';
import { isSessionError } from '../../providers/query-client.ts';
export const approvalsKey = ['approvals'] as const;
export const approvalsOptions = () => queryOptions({
  queryKey:approvalsKey, queryFn:({signal})=>getApprovals({signal}),
  gcTime:0, refetchInterval:query=>isSessionError(query.state.error)?false:5000,
  refetchIntervalInBackground:false,
});
export const useApprovals = () => useQuery(approvalsOptions());
