import {useQuery,useMutation,useQueryClient,queryOptions} from '@tanstack/react-query';
import {getCosts,getReport,getActivities,getReceipts,getUncertain,reconcile} from '../../api/finances.ts';
import {isSessionError} from '../../providers/query-client.ts';
import type {Intent} from './model.ts';
export const receiptsOptions=(year?:number)=>queryOptions({queryKey:['finances','receipts',year??'current'] as const,queryFn:({signal})=>getReceipts(year,{signal}),gcTime:0,retry:false});
export const uncertainOptions=()=>queryOptions({queryKey:['finances','uncertain'] as const,queryFn:({signal})=>getUncertain({signal}),gcTime:0,retry:false,refetchInterval:q=>isSessionError(q.state.error)?false:15000,refetchIntervalInBackground:false});
export const useReceipts=(year?:number)=>useQuery(receiptsOptions(year));
export const useCosts=()=>useQuery({queryKey:['finances','costs'],queryFn:({signal})=>getCosts({signal}),gcTime:0,retry:false});
export const useReport=()=>useQuery({queryKey:['finances','report'],queryFn:({signal})=>getReport({signal}),gcTime:0,retry:false});
export const useActivities=()=>useQuery({queryKey:['finances','activities'],queryFn:({signal})=>getActivities({signal}),gcTime:0,retry:false});
export const useUncertain=()=>useQuery(uncertainOptions());
export const reconcileOptions=()=>({mutationKey:['finance-reconcile'] as const,mutationFn:(i:Intent)=>reconcile(i),retry:false as const,networkMode:'always' as const,gcTime:0});
export function useReconcile(){const c=useQueryClient();return useMutation({...reconcileOptions(),onSettled:async()=>{await Promise.allSettled([['finances'],['status'],['agents'],['insights'],['missions'],['mission']].map(queryKey=>c.invalidateQueries({queryKey})));}});}
