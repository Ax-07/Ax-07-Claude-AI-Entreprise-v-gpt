import {ApiError} from './agents.ts';
import {UncertainWriteError} from './owner-write.ts';
import {record} from '../features/missions/model.ts';
import {id,parseMeta,parseRevision,parsePage,parseVersion,parseRunItem,parseRun,validateDoc,equal,canControl,type Doc,type Block,type Revision,type Run,type Control} from '../features/automation/model.ts';
type IO={signal?:AbortSignal;fetcher?:typeof fetch};
const root='/api/automation';
const offset=(n:number)=>{if(!Number.isSafeInteger(n)||n<0||n>1000000||n%50!==0)throw new ApiError(400,'Page invalide.');return '?offset='+n;};
const workflow=(wid:string)=>{if(!id(wid))throw new ApiError(400,'Workflow invalide.');return '/workflows/'+wid;};
async function request<T>(path:string,parse:(r:unknown)=>T|null,io:IO={},body?:object,write=false):Promise<T>{
  const {signal,fetcher=globalThis.fetch}=io;
  const rawBody=body===undefined?undefined:JSON.stringify(body);
  if(rawBody!==undefined&&new TextEncoder().encode(rawBody).length>100512)throw new ApiError(400,'Requête trop grande.');
  let r:Response;try{r=await fetcher(root+path,{method:body===undefined?'GET':'POST',credentials:'same-origin',cache:'no-store',redirect:'error',signal:write?undefined:signal,headers:body===undefined?{Accept:'application/json'}:{Accept:'application/json','Content-Type':'application/json','X-AI-Studio':'1'},...(rawBody===undefined?{}:{body:rawBody})});}catch(e){if(write)throw new UncertainWriteError();throw e;}
  if(write&&r.status>=500)throw new UncertainWriteError();
  if(!r.ok){let detail:unknown;try{detail=await r.json();}catch{}throw new ApiError(r.status,record(detail)&&typeof detail.error==='string'?detail.error:'Automation : opération refusée ('+r.status+').');}
  let raw:unknown;try{raw=await r.json();}catch{if(write)throw new UncertainWriteError();throw new ApiError(502,'Réponse JSON invalide.');}
  const out=parse(raw);if(out===null){if(write)throw new UncertainWriteError();throw new ApiError(502,'Contrat Automation inattendu.');}return out;
}
export const getMeta=(page:number,io?:IO)=>request(offset(page),r=>parseMeta(r,page),io);
export async function getRevision(wid:string,blocks:Block[],version?:number,io?:IO){
  if(version!==undefined&&(!Number.isSafeInteger(version)||version<1))throw new ApiError(400,'Version invalide.');
  return request(workflow(wid)+(version===undefined?'':'/versions/'+version),r=>{const v=parseRevision(r,blocks);return v&&v.workflow_id===wid&&(version===undefined?v.version===v.head:v.version===version)?v:null;},io);
}
export const getHistory=(wid:string,page:number,io?:IO)=>request(workflow(wid)+'/history'+offset(page),r=>parsePage(r,page,parseVersion),io);
export const getRuns=(wid:string,page:number,io?:IO)=>request(workflow(wid)+'/runs'+offset(page),r=>parsePage(r,page,parseRunItem),io);
export async function validateGraph(d:Doc,blocks:Block[],io?:IO){
  if(!validateDoc(d,blocks))throw new ApiError(400,'Graphe incomplet ou invalide : vérifie les ports, les champs et les limites.');
  return request('/validate',r=>record(r)&&r.valid===true&&Array.isArray(r.order)&&r.order.length===d.nodes.length&&new Set(r.order).size===d.nodes.length&&r.order.every(x=>d.nodes.some(n=>n.id===x))&&Array.isArray(r.required_permissions)&&r.required_permissions.every(x=>typeof x==='string')?{order:r.order as string[],required_permissions:r.required_permissions as string[]}:null,io,{document:d});
}
export async function saveGraph(d:Doc,blocks:Block[],base:Revision|null,io:IO={}){
  if(base&&base.version!==base.head)throw new ApiError(409,'Version historique en lecture seule.');
  await validateGraph(d,blocks,io);
  return request(base?workflow(base.workflow_id)+'/save':'/workflows',r=>{const v=parseRevision(r,blocks);return v&&v.version===(base?base.version+1:1)&&v.head===v.version&&(!base||v.workflow_id===base.workflow_id)&&equal(v.document,d)?v:null;},{fetcher:io.fetcher},base?{document:d,expected_version:base.version}:{document:d},true);
}
export async function getRun(rid:string,wid:string,io?:IO){if(!id(rid)||!id(wid))throw new ApiError(400,'Simulation invalide.');return request('/runs/'+rid,r=>{const v=parseRun(r);return v&&v.id===rid&&v.workflow_id===wid?v:null;},io);}
export async function simulate(v:Revision,key:string,io?:IO){
  if(!id(key)||key.startsWith('sched_'))throw new ApiError(400,'Clé de simulation invalide.');
  return request(workflow(v.workflow_id)+'/simulate',r=>{const run=parseRun(r);return run&&run.workflow_id===v.workflow_id&&run.version===v.version&&run.version_digest===v.digest?run:null;},io,{version:v.version,request_key:key,mode:'simulation'},true);
}
export async function controlRun(r:Run,action:Control,io?:IO){
  if(!id(r.id)||!canControl(r,action)||!/^\d{1,19}$/.test(r.event_revision))throw new ApiError(400,'Commande de simulation invalide.');
  return request('/runs/'+r.id+'/'+action,x=>{const v=parseRun(x);return v&&v.id===r.id&&v.workflow_id===r.workflow_id&&v.version===r.version&&v.version_digest===r.version_digest?v:null;},io,{expected_event:r.event_revision},true);
}
