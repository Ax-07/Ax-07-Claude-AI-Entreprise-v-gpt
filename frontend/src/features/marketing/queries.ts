import {queryOptions,useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {getMarketing,executeMarketing} from '../../api/marketing.ts';
import {isSessionError} from '../../providers/query-client.ts';
import type {Intent} from './model.ts';
export const marketingOptions=()=>queryOptions({queryKey:['marketing'] as const,queryFn:({signal})=>getMarketing({signal}),gcTime:0,retry:false,refetchInterval:q=>isSessionError(q.state.error)?false:15000,refetchIntervalInBackground:false});
export const useMarketing=()=>useQuery(marketingOptions());
export const marketingMutationOptions=()=>({mutationKey:['marketing-write'] as const,mutationFn:(i:Intent)=>executeMarketing(i),retry:false as const,networkMode:'always' as const,gcTime:0});
export function useMarketingMutation(){const c=useQueryClient();return useMutation({...marketingMutationOptions(),onSettled:async()=>{await Promise.allSettled([['marketing'],['approvals'],['status'],['missions'],['agents'],['insights'],['crm']].map(queryKey=>c.invalidateQueries({queryKey})));}});}
