import {ApiError} from './agents.ts';
import {record,validId} from '../features/missions/model.ts';
import {textLength,type CreateObjective,type ObjectiveCommand} from '../features/objectives/model.ts';

export class UncertainWriteError extends Error {
  constructor(){super('Le résultat de l’opération est inconnu. Vérifie les objectifs et le cockpit avant toute nouvelle tentative. Aucun renvoi automatique.');this.name='UncertainWriteError';}
}
type Options={fetcher?:typeof fetch};
async function post(path:string,body:object,fetcher:typeof fetch=globalThis.fetch):Promise<Record<string,unknown>> {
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
export async function createObjective(body:CreateObjective,options:Options={}):Promise<{id:number}> {
  if(typeof body.text!=='string'||textLength(body.text.trim())<5||textLength(body.text.trim())>1000||
    !(body.activity===null||(typeof body.activity==='string'&&body.activity.length>0)))throw new ApiError(400,'Consigne ou activité invalide.');
  const result=await post('/api/objectives',{text:body.text.trim(),activity:body.activity},options.fetcher);
  if(!validId(result.id))throw new UncertainWriteError();
  return {id:result.id};
}
export async function setObjectiveStatus(id:number,status:'active'|'paused',options:Options={}):Promise<void>{
  if(!validId(id)||(status!=='active'&&status!=='paused'))throw new ApiError(400,'Objectif ou état invalide.');
  await post('/api/objectives/'+id,{status},options.fetcher);
}
export async function executeObjectiveCommand(command:ObjectiveCommand,options:Options={}):Promise<{id:number;kind:'create'|'status'}>{
  if(command.kind==='create')return {...await createObjective(command.body,options),kind:'create'};
  if(command.kind==='status'){await setObjectiveStatus(command.id,command.status,options);return {id:command.id,kind:'status'};}
  throw new ApiError(400,'Commande inconnue.');
}
