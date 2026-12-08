import {ApiError} from './agents.ts';
import {UncertainWriteError} from './owner-write.ts';
import {record} from '../features/missions/model.ts';
import {parseCosts,parseReceipts,parseReport,parseActivities,parseUncertain,validYear,matches,finite,type Intent} from '../features/finances/model.ts';
type IO={signal?:AbortSignal;fetcher?:typeof fetch};
async function read<T>(path:string,parse:(r:unknown)=>T|null,{signal,fetcher=globalThis.fetch}:IO={}):Promise<T>{
  const r=await fetcher(path,{method:'GET',credentials:'same-origin',cache:'no-store',redirect:'error',headers:{Accept:'application/json'},signal});
  if(!r.ok)throw new ApiError(r.status,r.status===401?'Session expirée. Rouvre Command HQ.':'Lecture finances refusée ('+r.status+').');
  let raw:unknown;try{raw=await r.json();}catch{throw new ApiError(502,'Réponse financière non JSON.');}
  const parsed=parse(raw);if(parsed===null)throw new ApiError(502,'Contrat financier inattendu.');return parsed;
}
export const getCosts=(io?:IO)=>read('/api/costs',parseCosts,io);
export const getReport=(io?:IO)=>read('/api/report',parseReport,io);
export const getActivities=(io?:IO)=>read('/api/activities',parseActivities,io);
export const getUncertain=(io?:IO)=>read('/api/costs/uncertain',parseUncertain,io);
export async function getReceipts(year?:number,io?:IO){
  if(year!==undefined&&!validYear(year))throw new ApiError(400,'Année invalide.');
  return read('/api/finances/receipts'+(year===undefined?'':'?year='+year),r=>parseReceipts(r,year),io);
}
export async function getReceiptsCsv(year:number,io?:IO){
  if(!validYear(year))throw new ApiError(400,'Année invalide.');
  return read('/api/finances/receipts?year='+year+'&format=csv',r=>{
    const filename='livre-des-recettes-'+year+'.csv';
    if(!record(r)||r.filename!==filename||typeof r.data!=='string'||r.data.length>40_000_000)return null;
    try{const bytes=Uint8Array.from(atob(r.data),c=>c.charCodeAt(0));const content=new TextDecoder('utf-8',{fatal:true}).decode(bytes);return content.startsWith("Date d'encaissement;")?{filename,bytes}:null;}catch{return null;}
  },io);
}
export async function reconcile(i:Intent,{fetcher=globalThis.fetch}:IO={}){
  const current=(await getUncertain({fetcher})).find(r=>r.reservation_id===i.command.id);
  if(!current||!matches(current,i))throw new ApiError(409,'Dépense modifiée ou déjà réconciliée. Relis les dépenses.');
  let r:Response;try{r=await fetcher('/api/costs/reconcile',{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',headers:{Accept:'application/json','Content-Type':'application/json','X-AI-Studio':'1'},body:JSON.stringify(i.command)});}catch{throw new UncertainWriteError();}
  if(r.status>=500)throw new UncertainWriteError();
  if(!r.ok){let detail:unknown;try{detail=await r.json();}catch{/* réponse non JSON */}throw new ApiError(r.status,record(detail)&&typeof detail.error==='string'?detail.error:'Réconciliation refusée ('+r.status+').');}
  let raw:unknown;try{raw=await r.json();}catch{throw new UncertainWriteError();}
  if(!record(raw)||raw.id!==i.command.id||!finite(raw.usd)||raw.usd!==Number(i.command.usd))throw new UncertainWriteError();
  return {id:i.command.id,usd:raw.usd};
}
