import {queryOptions,useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {getProfile,getRules,getEngine,executeSettings} from '../../api/settings.ts';
import type {Intent} from './model.ts';
export const profileOptions=()=>queryOptions({queryKey:['settings','profile'] as const,queryFn:({signal})=>getProfile({signal}),gcTime:0,retry:false});
export const rulesOptions=()=>queryOptions({queryKey:['settings','rules'] as const,queryFn:({signal})=>getRules({signal}),gcTime:0,retry:false});
export const useProfile=()=>useQuery(profileOptions());
export const useRules=()=>useQuery(rulesOptions());
export const useEngine=()=>useQuery({queryKey:['settings','engine'],queryFn:({signal})=>getEngine({signal}),gcTime:0,retry:false});
export const settingsMutationOptions=()=>({mutationKey:['settings-write'] as const,mutationFn:(i:Intent)=>executeSettings(i),retry:false as const,networkMode:'always' as const,gcTime:0});
export function useSettingsMutation(){const c=useQueryClient();return useMutation({...settingsMutationOptions(),onSettled:async()=>{await Promise.allSettled([['settings'],['agents'],['status'],['commercial'],['finances'],['approvals']].map(queryKey=>c.invalidateQueries({queryKey})));}});}
