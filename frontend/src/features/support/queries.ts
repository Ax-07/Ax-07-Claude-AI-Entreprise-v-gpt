import {queryOptions,useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {getSupport,getInbox,executeSupport} from '../../api/customer.ts';
import {isSessionError} from '../../providers/query-client.ts';
import type {Filter,Intent} from './model.ts';
export const inboxOptions=()=>queryOptions({queryKey:['inbox'] as const,queryFn:({signal})=>getInbox({signal}),gcTime:0,retry:false,refetchInterval:q=>isSessionError(q.state.error)?false:15000,refetchIntervalInBackground:false});
export const supportOptions=(state:Filter)=>queryOptions({queryKey:['support',state] as const,queryFn:({signal})=>getSupport(state,{signal}),gcTime:0,retry:false,refetchInterval:q=>isSessionError(q.state.error)?false:15000,refetchIntervalInBackground:false});
export const useInbox=()=>useQuery(inboxOptions());
export const useSupport=(state:Filter)=>useQuery(supportOptions(state));
export const supportMutationOptions=()=>({mutationKey:['support-write'] as const,mutationFn:(i:Intent)=>executeSupport(i),retry:false as const,networkMode:'always' as const,gcTime:0});
export function useSupportMutation(){const c=useQueryClient();return useMutation({...supportMutationOptions(),onSettled:async()=>{await Promise.allSettled([['support'],['inbox'],['status'],['approvals']].map(queryKey=>c.invalidateQueries({queryKey})));}});}
