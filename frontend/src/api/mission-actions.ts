import {ApiError} from './agents.ts';
import {postOwnerCommand,UncertainWriteError} from './owner-write.ts';
import {getMission} from './missions.ts';
import {validId} from '../features/missions/model.ts';
import {matchesMissionCommand,type MissionCommand} from '../features/missions/actions-model.ts';

export async function executeMissionCommand(c:MissionCommand,{fetcher=globalThis.fetch}:{fetcher?:typeof fetch}={}):Promise<{message:string}> {
  if(!validId(c.id)||!['objectif','commande'].includes(c.kind)||!['ok','issue','archive'].includes(c.verdict)||
    typeof c.note!=='string'||[...c.note.trim()].length>1000||(c.verdict==='issue'&&[...c.note.trim()].length<5))
    throw new ApiError(400,'Commande de mission invalide.');
  // Relecture avant toute écriture ; ne garantit pas une comparaison atomique côté serveur.
  const current=await getMission({kind:c.kind,id:c.id},{fetcher});
  if(!matchesMissionCommand(current,c))throw new ApiError(409,'Le dossier a changé. Relis-le puis prépare une nouvelle confirmation.');
  const result=await postOwnerCommand('/api/missions/'+c.kind+'/'+c.id,{verdict:c.verdict,note:c.note.trim()},fetcher);
  // L'API peut retourner ok:true avec un message de refus métier.
  if(typeof result.message!=='string'||!result.message.trim())throw new UncertainWriteError();
  if(result.message.startsWith('Clôture refusée'))throw new ApiError(409,result.message);
  const expected=c.verdict==='ok'?result.message==='Mission confirmée comme terminée.':
    c.verdict==='issue'?result.message==='Mission renvoyée au PDG avec ta remarque.':
    /^Mission archivée \(\d+ tâche\(s\) en attente annulée\(s\)\)\.$/.test(result.message);
  if(!expected)throw new UncertainWriteError();
  return {message:result.message};
}
