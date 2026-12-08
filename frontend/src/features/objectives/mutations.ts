import {useMutation,useQueryClient} from '@tanstack/react-query';
import {executeObjectiveCommand} from '../../api/objectives.ts';
import {objectiveAffectedKeys,type ObjectiveCommand} from './model.ts';

export function objectiveMutationOptions(){
  return {
    mutationFn:(command:ObjectiveCommand)=>executeObjectiveCommand(command),
    retry:false as const,
    networkMode:'always' as const, // jamais de file d'attente hors ligne / reprise automatique
    gcTime:0,
  };
}
export function useObjectiveMutation(){
  const client=useQueryClient();
  return useMutation({...objectiveMutationOptions(),
    onSettled:async()=>{
      // Même un résultat inconnu impose une relecture. Aucun cache optimiste.
      await Promise.allSettled(objectiveAffectedKeys.map(queryKey=>client.invalidateQueries({queryKey})));
    },
  });
}
