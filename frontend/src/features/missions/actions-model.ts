import type {MissionRef} from '../../components/layout/navigation.ts';
import type {MissionDetail} from './model.ts';

export type MissionVerdict='ok'|'issue'|'archive';
export type MissionCommand=MissionRef & {verdict:MissionVerdict;note:string;snapshot:string};
export const missionActionLabels:Record<MissionVerdict,string>={
  ok:'Confirmer : terminée',issue:'Pas terminée : renvoyer au PDG',archive:'Archiver',
};
export const missionConsequences:Record<MissionVerdict,string>={
  ok:'Tu confirmes avoir vérifié le résultat. Le serveur enregistre la vérification et peut marquer les résultats des tâches comme vérifiés. Cela ne confirme pas une livraison externe.',
  issue:'Une tâche de reprise sera créée pour le PDG avec ta remarque. Elle pourra entraîner du travail et des coûts API lors des prochains cycles.',
  archive:'La mission ne sera plus suivie et ses tâches en attente seront bloquées. Les tâches en cours ne sont pas interrompues par cette commande. Les données sont conservées.',
};
export function missionSnapshot(m:MissionDetail):string {
  // Inclut le dossier examiné, pas seulement son pourcentage ou son état.
  // Les nouveaux événements, résultats, décisions et coûts invalident une confirmation ancienne.
  return JSON.stringify(m);
}
export function prepareMissionCommand(m:MissionDetail,verdict:MissionVerdict,note:string):MissionCommand {
  if(m.archived)throw new Error('Mission archivée : aucune de ces actions n’est disponible.');
  if(!Object.hasOwn(missionActionLabels,verdict))throw new Error('Verdict inconnu.');
  const cleaned=note.trim();
  if([...cleaned].length>1000)throw new Error('Note trop longue (1 000 caractères maximum).');
  if(verdict==='issue'&&[...cleaned].length<5)throw new Error('Explique ce qui doit être corrigé (5 caractères minimum).');
  return {kind:m.kind,id:m.id,verdict,note:cleaned,snapshot:missionSnapshot(m)};
}
export function matchesMissionCommand(m:MissionDetail,c:MissionCommand):boolean {
  return !m.archived&&m.kind===c.kind&&m.id===c.id&&missionSnapshot(m)===c.snapshot;
}
export const missionAffectedKeys=[['missions'],['mission'],['objectives'],['status'],['insights'],['agents'],['activities'],['approvals']] as const;
