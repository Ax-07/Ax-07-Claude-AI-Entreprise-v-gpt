export type ObjectiveDraft = { text:string; activity:string; deadline:string; budget:string; criteria:string };
export type CreateObjective = { text:string; activity:string|null };
export type ObjectiveCommand = { kind:'create'; body:CreateObjective } | { kind:'status'; id:number; status:'active'|'paused'; previous:string };
export const emptyDraft = ():ObjectiveDraft => ({text:'',activity:'',deadline:'',budget:'',criteria:''});
export const textLength = (text:string) => [...text].length;

export function composeObjective(draft:ObjectiveDraft, allowedActivities:readonly string[]):CreateObjective {
  const text=draft.text.trim(), budget=draft.budget.trim(), deadline=draft.deadline.trim(), criteria=draft.criteria.trim();
  if(textLength(text)<5)throw new Error('Décris le résultat attendu (5 caractères minimum).');
  if(draft.activity!==''&&!allowedActivities.includes(draft.activity))throw new Error('Activité inconnue ou indisponible.');
  if(deadline && (!/^\d{4}-\d{2}-\d{2}$/.test(deadline) || !Number.isFinite(Date.parse(deadline)) || new Date(deadline).toISOString().slice(0,10)!==deadline))throw new Error('Échéance invalide.');
  if(budget && (!/^\d+(?:\.\d{1,2})?$/.test(budget)||!Number.isFinite(Number(budget))))throw new Error('Budget indicatif invalide (USD, deux décimales maximum).');
  const combined=[text,deadline?'Échéance souhaitée : '+deadline:'',budget?'Budget indicatif : '+budget+' USD (non contraignant)':'',criteria?'Critères de réussite : '+criteria:''].filter(Boolean).join('\n');
  if(textLength(combined)>1000)throw new Error('La consigne complète dépasse 1 000 caractères.');
  return {text:combined,activity:draft.activity||null};
}
export function statusCommand(id:number,previous:string):ObjectiveCommand {
  if(!Number.isSafeInteger(id)||id<=0||!['active','paused','done','archived'].includes(previous))throw new Error('Objectif ou état non reconnu.');
  return {kind:'status',id,previous,status:previous==='active'?'paused':'active'};
}
export function statusExplanation(command:Extract<ObjectiveCommand,{kind:'status'}>):string {
  return command.status==='paused'
    ? 'Le serveur bloquera les tâches encore en attente. Les tâches déjà en exécution ne sont pas interrompues par cette commande.'
    : 'Le PDG pourra reprendre cet objectif lors de ses prochains cycles. La réactivation ne garantit pas le déblocage automatique des tâches précédemment bloquées.';
}
export const objectiveAffectedKeys = [['objectives'],['missions'],['mission'],['status'],['insights'],['agents'],['activities']] as const;
