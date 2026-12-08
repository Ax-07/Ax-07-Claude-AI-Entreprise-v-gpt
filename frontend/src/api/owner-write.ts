import {ApiError} from './agents.ts';
import {record} from '../features/missions/model.ts';

export class UncertainWriteError extends Error {
  constructor(){super('Le résultat de l’opération est inconnu. Vérifie les données et le cockpit avant toute nouvelle tentative. Aucun renvoi automatique.');this.name='UncertainWriteError';}
}
export async function postOwnerCommand(path:string,body:object,fetcher:typeof fetch=globalThis.fetch):Promise<Record<string,unknown>> {
  let r:Response;
  try {
    r=await fetcher(path,{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',
      headers:{Accept:'application/json','Content-Type':'application/json','X-AI-Studio':'1'},body:JSON.stringify(body)});
  } catch {throw new UncertainWriteError();}
  if(r.status===401)throw new ApiError(401,'Session absente ou expirée. Rouvre Command HQ avec ton lien de connexion.');
  if(r.status===403)throw new ApiError(403,'Opération refusée par le serveur.');
  // En cas d'erreur serveur, la transaction peut avoir été exécutée avant la réponse.
  if(r.status>=500)throw new UncertainWriteError();
  if(!r.ok){
    let error:unknown;
    try{error=await r.json();}catch{/* réponse non JSON */}
    throw new ApiError(r.status,record(error)&&typeof error.error==='string'?error.error:'Opération refusée ('+r.status+').');
  }
  let result:unknown;
  try{result=await r.json();}catch{throw new UncertainWriteError();}
  if(!record(result)||result.ok!==true)throw new UncertainWriteError();
  return result;
}
