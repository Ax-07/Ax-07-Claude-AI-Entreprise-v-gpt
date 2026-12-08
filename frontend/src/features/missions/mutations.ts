import {useMutation,useQueryClient} from '@tanstack/react-query';
import {executeMissionCommand} from '../../api/mission-actions.ts';
import {missionAffectedKeys,type MissionCommand} from './actions-model.ts';
export function missionMutationOptions(){
  return {mutationKey:['mission-write'] as const,mutationFn:(c:MissionCommand)=>executeMissionCommand(c),
    retry:false as const,networkMode:'always' as const,gcTime:0};
}
export function useMissionMutation(){
  const client=useQueryClient();
  return useMutation({...missionMutationOptions(),onSettled:async()=>{
    await Promise.allSettled(missionAffectedKeys.map(queryKey=>client.invalidateQueries({queryKey})));
  }});
}
