import {ApiError} from './agents.ts';
import {UncertainWriteError} from './owner-write.ts';
import {record} from '../features/missions/model.ts';
import {ident} from '../features/studio/model.ts';
import {parsePublications,parseReceipt,preparePublication,type Draft,type Publication,type Publications} from '../features/studio/publication.ts';
import type {Job} from '../features/studio/exports.ts';
import type {Channel} from '../features/studio/voices.ts';
type IO={signal?:AbortSignal;fetcher?:typeof fetch};
async function request<T>(body:object,parse:(x:unknown)=>T|null,write:boolean,io:IO={}):Promise<T>{
 let r:Response;
 try{r=await (io.fetcher??globalThis.fetch)('/api/studio/publication',{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',signal:write?undefined:io.signal,headers:{Accept:'application/json','Content-Type':'application/json','X-AI-Studio':'1'},body:JSON.stringify(body)});}
 catch(e){if(write)throw new UncertainWriteError();throw e;}
 if(write&&(r.status>=500||r.status===408))throw new UncertainWriteError();
 if(!r.ok){const e:unknown=await r.json().catch(()=>null);throw new ApiError(r.status,record(e)&&typeof e.error==='string'?e.error:'Publication : requête refusée ('+r.status+').');}
 const value=parse(await r.json().catch(()=>null));if(value===null){if(write)throw new UncertainWriteError();throw new ApiError(502,'Contrat de publication inattendu.');}return value;
}
export async function getPublications(ids:string[],io:IO={}):Promise<Publications>{
 if(ids.length>200||!ids.every(ident)||new Set(ids).size!==ids.length)throw new ApiError(400,'Liste d’exports invalide.');
 if(!ids.length)return {};
 return request({action:'status',exports:ids},x=>parsePublications(x,ids),false,io);
}
export async function proposePublication(j:Job,d:Draft,channels:Channel[],status:Publication|undefined,io:IO={}){
 const body=preparePublication(j,d,channels,status);
 return request(body,parseReceipt,true,io);
}
