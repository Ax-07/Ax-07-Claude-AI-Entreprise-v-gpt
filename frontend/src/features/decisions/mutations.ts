import {useMutation,useQueryClient} from '@tanstack/react-query';
import {executeDecision} from '../../api/decision-actions.ts';
import {decisionAffectedKeys,type DecisionCommand} from './actions-model.ts';
export function decisionMutationOptions(){
  return {mutationKey:['decision-write'] as const,mutationFn:(c:DecisionCommand)=>executeDecision(c),retry:false as const,networkMode:'always' as const,gcTime:0};
}
export function useDecisionMutation(){
  const client=useQueryClient();
  return useMutation({...decisionMutationOptions(),onSettled:async()=>{
    await Promise.allSettled(decisionAffectedKeys.map(queryKey=>client.invalidateQueries({queryKey})));
  }});
}
