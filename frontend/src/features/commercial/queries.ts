import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {getCommercial,executeCommercial} from '../../api/commercial.ts';
import {affectedKeys} from './model.ts';
import type {Command} from './commands.ts';
export const useCommercial=()=>useQuery({queryKey:['commercial'],queryFn:({signal})=>getCommercial({signal}),gcTime:0,retry:false});
export const commercialMutationOptions=()=>({mutationKey:['commercial-write'] as const,mutationFn:(c:Command)=>executeCommercial(c),retry:false as const,networkMode:'always' as const,gcTime:0});
export function useCommercialMutation(){const client=useQueryClient();return useMutation({...commercialMutationOptions(),onSettled:async()=>{await Promise.allSettled([...affectedKeys,['approvals']].map(queryKey=>client.invalidateQueries({queryKey})));}});}
