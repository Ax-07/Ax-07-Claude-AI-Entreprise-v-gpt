import {useQuery,useMutation,useQueryClient} from '@tanstack/react-query';
import {getPipeline,executePipeline} from '../../api/pipeline.ts';
import {affectedKeys,type Command} from './model.ts';
export const usePipeline=()=>useQuery({queryKey:['pipeline'],queryFn:({signal})=>getPipeline({signal}),gcTime:0,retry:false});
export const pipelineMutationOptions=()=>({mutationKey:['pipeline-write'] as const,mutationFn:(c:Command)=>executePipeline(c),retry:false as const,networkMode:'always' as const,gcTime:0});
export function usePipelineMutation(){const client=useQueryClient();return useMutation({...pipelineMutationOptions(),onSettled:async()=>{await Promise.allSettled(affectedKeys.map(queryKey=>client.invalidateQueries({queryKey})));}});}
