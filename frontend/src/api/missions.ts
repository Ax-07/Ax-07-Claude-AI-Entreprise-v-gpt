import {ApiError} from './agents.ts';
import {parseMissions,parseMissionDetail,parseObjectives,parseActivities,validId} from '../features/missions/model.ts';
import type {MissionRef} from '../components/layout/navigation.ts';
type Options={signal?:AbortSignal;fetcher?:typeof fetch};
async function read<T>(path:string,parse:(x:unknown)=>T|null,{signal,fetcher=globalThis.fetch}:Options={}):Promise<T>{
  const r=await fetcher(path,{method:'GET',credentials:'same-origin',cache:'no-store',redirect:'error',headers:{Accept:'application/json'},signal});
  if(r.status===401)throw new ApiError(401,'Session absente ou expirée. Rouvre Command HQ avec ton lien de connexion.');
  if(!r.ok)throw new ApiError(r.status,'Le serveur a répondu avec une erreur ('+r.status+').');
  let value:unknown;try{value=await r.json();}catch{throw new ApiError(502,'Réponse JSON inattendue du serveur.');}
  const parsed=parse(value);if(parsed===null)throw new ApiError(502,'Contrat du serveur inattendu.');
  return parsed;
}
export const getMissions=(options?:Options)=>read('/api/missions',parseMissions,options);
export const getObjectives=(options?:Options)=>read('/api/objectives',parseObjectives,options);
export const getActivities=(options?:Options)=>read('/api/activities',parseActivities,options);
export function getMission(ref:MissionRef,options?:Options){
  if(!validId(ref.id)||!['objectif','commande'].includes(ref.kind))throw new ApiError(400,'Référence de mission invalide.');
  return read('/api/missions/'+ref.kind+'/'+ref.id,x=>parseMissionDetail(x,ref),options);
}
