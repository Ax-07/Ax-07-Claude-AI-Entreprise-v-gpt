import {ApiError} from './agents.ts';
import {UncertainWriteError,postOwnerCommand} from './owner-write.ts';
import {parseProfile,parseRules,parseEngine,prepareLegal,toDraft,same,type Intent} from '../features/settings/model.ts';
import {validId} from '../features/missions/model.ts';
type IO={signal?:AbortSignal;fetcher?:typeof fetch};
async function read<T>(path:string,parse:(r:unknown)=>T|null,{signal,fetcher=globalThis.fetch}:IO={}):Promise<T>{
  const r=await fetcher(path,{method:'GET',credentials:'same-origin',cache:'no-store',redirect:'error',headers:{Accept:'application/json'},signal});
  if(!r.ok)throw new ApiError(r.status,'Paramètres indisponibles ('+r.status+').');
  let raw:unknown;try{raw=await r.json();}catch{throw new ApiError(502,'Réponse JSON invalide.');}
  const result=parse(raw);if(result===null)throw new ApiError(502,'Contrat des paramètres inattendu.');return result;
}
export const getProfile=(io?:IO)=>read('/api/settings/company',parseProfile,io);
export const getRules=(io?:IO)=>read('/api/agent-rules',parseRules,io);
export const getEngine=(io?:IO)=>read('/api/status',parseEngine,io);
export async function executeSettings(i:Intent,{fetcher=globalThis.fetch}:IO={}):Promise<string>{
  if(i.action==='remove'){
    if(!validId(i.reviewed.id))throw new ApiError(400,'Consigne invalide.');
    const current=(await getRules({fetcher})).find(r=>r.id===i.reviewed.id);
    if(!current||!same(current,i.reviewed))throw new ApiError(409,'Consigne modifiée ou déjà retirée.');
    const r=await postOwnerCommand('/api/agent-rules/'+current.id+'/remove',{},fetcher);
    if(r.message!=='Consigne #'+current.id+' retirée pour '+current.agent+'.')throw new UncertainWriteError();
    return String(r.message);
  }
  if(i.action!=='profile')throw new ApiError(400,'Opération inconnue.');
  const current=await getProfile({fetcher});
  if(!same(current,i.reviewed))throw new ApiError(409,'Profil modifié depuis la consultation. Relis le profil.');
  let checked;try{checked=prepareLegal(current,toDraft(i.expected));}catch{throw new ApiError(400,'Modification invalide.');}
  if(!same(checked.changes,i.changes)||!same(checked.expected,i.expected))throw new ApiError(400,'Modification divergente.');
  let r:Response;try{r=await fetcher('/api/settings/company',{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',headers:{Accept:'application/json','Content-Type':'application/json','X-AI-Studio':'1'},body:JSON.stringify(checked.changes)});}catch{throw new UncertainWriteError();}
  if(r.status>=500)throw new UncertainWriteError();
  if(!r.ok)throw new ApiError(r.status,'Profil refusé ('+r.status+').');
  let raw:unknown;try{raw=await r.json();}catch{throw new UncertainWriteError();}
  const updated=parseProfile(raw);if(!updated||!same(updated.legal,checked.expected))throw new UncertainWriteError();
  return updated.ready?'Profil enregistré · aucun champ manquant selon le serveur.':'Profil enregistré · '+updated.missing.length+' élément(s) à compléter.';
}
