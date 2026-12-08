import {ApiError} from './agents.ts';
import {validId} from '../features/missions/model.ts';
import {textLength,type CreateObjective,type ObjectiveCommand} from '../features/objectives/model.ts';

import {postOwnerCommand,UncertainWriteError} from './owner-write.ts';
export {UncertainWriteError} from './owner-write.ts';
type Options={fetcher?:typeof fetch};
export async function createObjective(body:CreateObjective,options:Options={}):Promise<{id:number}> {
  if(typeof body.text!=='string'||textLength(body.text.trim())<5||textLength(body.text.trim())>1000||
    !(body.activity===null||(typeof body.activity==='string'&&body.activity.length>0)))throw new ApiError(400,'Consigne ou activité invalide.');
  const result=await postOwnerCommand('/api/objectives',{text:body.text.trim(),activity:body.activity},options.fetcher);
  if(!validId(result.id))throw new UncertainWriteError();
  return {id:result.id};
}
export async function setObjectiveStatus(id:number,status:'active'|'paused',options:Options={}):Promise<void>{
  if(!validId(id)||(status!=='active'&&status!=='paused'))throw new ApiError(400,'Objectif ou état invalide.');
  await postOwnerCommand('/api/objectives/'+id,{status},options.fetcher);
}
export async function executeObjectiveCommand(command:ObjectiveCommand,options:Options={}):Promise<{id:number;kind:'create'|'status'}>{
  if(command.kind==='create')return {...await createObjective(command.body,options),kind:'create'};
  if(command.kind==='status'){await setObjectiveStatus(command.id,command.status,options);return {id:command.id,kind:'status'};}
  throw new ApiError(400,'Commande inconnue.');
}
