import {queryOptions,useQuery} from '@tanstack/react-query';
import {getSales,getOrder} from '../../api/sales.ts';
import {isSessionError} from '../../providers/query-client.ts';
export const salesOptions=()=>queryOptions({queryKey:['sales'] as const,queryFn:({signal})=>getSales({signal}),gcTime:0,retry:false,refetchInterval:query=>isSessionError(query.state.error)?false:15000,refetchIntervalInBackground:false});
export const orderOptions=(id:number)=>queryOptions({queryKey:['sales','order',id] as const,queryFn:({signal})=>getOrder(id,{signal}),gcTime:0,retry:false,refetchInterval:query=>isSessionError(query.state.error)?false:15000,refetchIntervalInBackground:false});
export const useSales=()=>useQuery(salesOptions());
export const useOrder=(id:number)=>useQuery(orderOptions(id));
