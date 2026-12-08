import {ApiError} from './agents.ts';
import {UncertainWriteError} from './owner-write.ts';
import {record,validId} from '../features/missions/model.ts';
import {parsePage,parseContact,parseOrganization,type ContactOptions,type OrgOptions,type CrmCommand} from '../features/crm/model.ts';
const path='/api/business/crm';
type Options={signal?:AbortSignal;fetcher?:typeof fetch};
async function request(method:'GET'|'POST',body:object|undefined,{signal,fetcher=globalThis.fetch}:Options={},write=false):Promise<unknown>{
  let r:Response;
  try{r=await fetcher(path,{method,signal,credentials:'same-origin',cache:'no-store',redirect:'error',
    headers:method==='POST'?{Accept:'application/json','Content-Type':'application/json','X-AI-Studio':'1'}:{Accept:'application/json'},...(body?{body:JSON.stringify(body)}:{})});}
  catch(e){if(write)throw new UncertainWriteError();throw e;}
  if(write&&r.status>=500)throw new UncertainWriteError();
  if(!r.ok){let detail:unknown;try{detail=await r.json();}catch{/* aucun détail */}
    throw new ApiError(r.status,r.status===401?'Session expirée. Rouvre Command HQ.':record(detail)&&typeof detail.error==='string'?detail.error:'Opération refusée ('+r.status+').');}
  try{return await r.json();}catch{if(write)throw new UncertainWriteError();throw new ApiError(502,'Réponse CRM inattendue.');}
}
export async function assertOwner(options:Options={}){
  const value=await request('GET',undefined,options);
  if(!record(value)||value.mode!=='owner')throw new ApiError(403,'CRM réel indisponible : la démonstration reste isolée.');
}
export async function getContacts(options:ContactOptions,io:Options={}){
  await assertOwner(io);
  const result=parsePage(await request('POST',{action:'page',options},io),options,parseContact);
  if(!result)throw new ApiError(502,'Contrat de pagination des contacts inattendu.');
  return result;
}
export async function getOrganizations(options:OrgOptions,io:Options={}){
  await assertOwner(io);
  const result=parsePage(await request('POST',{action:'page',options},io),options,parseOrganization);
  if(!result)throw new ApiError(502,'Contrat de pagination des entreprises inattendu.');
  return result;
}
export async function executeCrm(c:CrmCommand,io:Options={}):Promise<string>{
  // Les écritures ne sont jamais mises en file hors ligne ni annulées en cours de transport.
  const options={fetcher:io.fetcher};
  if(!['create','update','tags','archive','suppress','organization_create','project_legacy'].includes(c.action))throw new ApiError(400,'Action CRM inconnue.');
  await assertOwner(options);
  const r=await request('POST',c,options,true);
  if(!record(r))throw new UncertainWriteError();
  if(c.action==='create'||c.action==='organization_create'){
    if(!validId(r.id))throw new UncertainWriteError();return 'Création enregistrée · #'+r.id;
  }
  if(c.action==='update'||c.action==='tags'){
    if(r.revision!==c.revision+1)throw new UncertainWriteError();return 'Fiche enregistrée · révision '+r.revision;
  }
  if(c.action==='project_legacy'){
    if(typeof r.count!=='number'||!Number.isSafeInteger(r.count)||r.count<0)throw new UncertainWriteError();return r.count+' fiche(s) projetée(s).';
  }
  if(r.ok!==true)throw new UncertainWriteError();
  return c.action==='suppress'?'Opposition enregistrée dans le registre commun.':'Contact archivé.';
}
