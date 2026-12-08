import {ApiError} from './agents.ts';
import {UncertainWriteError} from './owner-write.ts';
import {record} from '../features/missions/model.ts';
export type BusinessIO={fetcher?:typeof fetch;signal?:AbortSignal};
export async function businessRequest(path:string,body:object|undefined,io:BusinessIO={},write=false):Promise<unknown>{
  const {fetcher=globalThis.fetch,signal}=io;
  if(!['/api/prospects','/api/business/crm','/api/business/pipeline','/api/business/commercial','/api/business/support','/api/inbox','/api/business/marketing','/api/costs/reconcile'].includes(path))throw new ApiError(400,'Route commerciale inconnue.');
  let r:Response;
  try{r=await fetcher(path,{method:body?'POST':'GET',credentials:'same-origin',cache:'no-store',redirect:'error',signal:write?undefined:signal,
    headers:body?{Accept:'application/json','Content-Type':'application/json','X-AI-Studio':'1'}:{Accept:'application/json'},
    ...(body?{body:JSON.stringify(body)}:{})});}
  catch(e){if(write)throw new UncertainWriteError();throw e;}
  if(write&&r.status>=500)throw new UncertainWriteError();
  if(!r.ok){let detail:unknown;try{detail=await r.json();}catch{/* réponse non JSON */}throw new ApiError(r.status,r.status===401?'Session expirée. Rouvre Command HQ.':record(detail)&&typeof detail.error==='string'?detail.error:'Opération refusée ('+r.status+').');}
  try{return await r.json();}catch{if(write)throw new UncertainWriteError();throw new ApiError(502,'Contrat commercial inattendu.');}
}
export async function requireOwner(io:BusinessIO={}){
  const r=await businessRequest('/api/business/crm',undefined,io);
  if(!record(r)||r.mode!=='owner')throw new ApiError(403,'Mode réel indisponible : la démonstration reste isolée.');
}
