import {queryOptions,useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {getContacts,getOrganizations,executeCrm} from '../../api/crm.ts';
import {crmAffectedKeys,type ContactOptions,type OrgOptions,type CrmCommand} from './model.ts';
export const contactOptions=(options:ContactOptions)=>queryOptions({queryKey:['crm','contacts',options] as const,queryFn:({signal})=>getContacts(options,{signal}),gcTime:0,retry:false,staleTime:0});
export const organizationOptions=(options:OrgOptions)=>queryOptions({queryKey:['crm','organizations',options] as const,queryFn:({signal})=>getOrganizations(options,{signal}),gcTime:0,retry:false,staleTime:0});
export const useContacts=(options:ContactOptions,enabled:boolean)=>useQuery({...contactOptions(options),enabled});
export const useOrganizations=(options:OrgOptions,enabled:boolean)=>useQuery({...organizationOptions(options),enabled});
export const crmMutationOptions=()=>({mutationKey:['crm-write'] as const,mutationFn:(c:CrmCommand)=>executeCrm(c),retry:false as const,networkMode:'always' as const,gcTime:0});
export function useCrmMutation(){const client=useQueryClient();return useMutation({...crmMutationOptions(),onSettled:async()=>{await Promise.allSettled(crmAffectedKeys.map(queryKey=>client.invalidateQueries({queryKey})));}});}
