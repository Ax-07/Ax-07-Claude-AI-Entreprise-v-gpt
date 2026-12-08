import {queryOptions,useQuery,useMutation} from '@tanstack/react-query';
import {getIntegrations,getMaintenance,checkElevenLabs} from '../../api/system.ts';
export const integrationsOptions=()=>queryOptions({queryKey:['integrations'] as const,queryFn:({signal})=>getIntegrations({signal}),gcTime:0,retry:false,refetchInterval:false as const});
export const maintenanceOptions=()=>queryOptions({queryKey:['maintenance'] as const,queryFn:({signal})=>getMaintenance({signal}),gcTime:0,retry:false,refetchInterval:false as const});
export const voiceCheckOptions=()=>({mutationKey:['elevenlabs-check'] as const,mutationFn:()=>checkElevenLabs(),retry:false as const,networkMode:'always' as const,gcTime:0});
export const useIntegrations=()=>useQuery(integrationsOptions());
export const useMaintenance=()=>useQuery(maintenanceOptions());
export const useVoiceCheck=()=>useMutation(voiceCheckOptions());
