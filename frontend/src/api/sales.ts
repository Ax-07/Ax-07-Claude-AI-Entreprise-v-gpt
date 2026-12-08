import {ApiError} from './agents.ts';
import {validId} from '../features/missions/model.ts';
import {parseOrders,parseDossier} from '../features/sales/model.ts';
type Options={signal?:AbortSignal;fetcher?:typeof fetch};
async function read<T>(path:string,parse:(x:unknown)=>T|null,{signal,fetcher=globalThis.fetch}:Options={}):Promise<T>{
  const r=await fetcher(path,{method:'GET',credentials:'same-origin',cache:'no-store',redirect:'error',headers:{Accept:'application/json'},signal});
  if(r.status===401)throw new ApiError(401,'Session expirée. Rouvre Command HQ.');
  if(!r.ok)throw new ApiError(r.status,'Commandes indisponibles ('+r.status+').');
  let raw:unknown;try{raw=await r.json();}catch{throw new ApiError(502,'Réponse JSON inattendue.');}
  const parsed=parse(raw);if(parsed===null)throw new ApiError(502,'Contrat Stripe inattendu.');
  return parsed;
}
export const getSales=(options?:Options)=>read('/api/sales',parseOrders,options);
export async function getOrder(id:number,options?:Options){
  if(!validId(id))throw new ApiError(400,'Numéro de commande invalide.');
  return read('/api/sales/'+id,x=>parseDossier(x,id),options);
}
