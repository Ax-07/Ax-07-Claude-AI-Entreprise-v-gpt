import {ApiError} from './agents.ts';
import {validId} from '../features/missions/model.ts';
import {safePath,textual,parseDocuments,parsePreview,parseLibrary,parseLibraryDetail} from '../features/documents/model.ts';
import {journalPath,parseCatalog,parsePage,type Filters} from '../features/journal/model.ts';
type IO={signal?:AbortSignal;fetcher?:typeof fetch};
async function get<T>(path:string,parse:(x:unknown)=>T|null,{signal,fetcher=globalThis.fetch}:IO={}):Promise<T>{
  const r=await fetcher(path,{method:'GET',credentials:'same-origin',cache:'no-store',redirect:'error',headers:{Accept:'application/json'},signal});
  if(!r.ok)throw new ApiError(r.status,r.status===401?'Session expirée. Rouvre Command HQ.':'Lecture refusée ('+r.status+').');
  let raw:unknown;try{raw=await r.json();}catch{throw new ApiError(502,'Réponse JSON invalide.');}
  const out=parse(raw);if(out===null)throw new ApiError(502,'Contrat de lecture inattendu.');return out;
}
export const getDocuments=(io?:IO)=>get('/api/files',parseDocuments,io);
export async function getPreview(path:string,io?:IO){
  if(!safePath(path)||!textual(path))throw new ApiError(400,'Aperçu de fichier interdit.');
  return get('/api/file?'+new URLSearchParams({path}),x=>parsePreview(x,path),io);
}
export async function getLibrary(query:string,io?:IO){
  if(typeof query!=='string'||query.length>200)throw new ApiError(400,'Recherche trop longue.');
  return get('/api/library?'+new URLSearchParams({q:query}),parseLibrary,io);
}
export async function getLibraryDetail(id:number,io?:IO){
  if(!validId(id))throw new ApiError(400,'Entrée invalide.');
  return get('/api/library?'+new URLSearchParams({id:String(id)}),x=>parseLibraryDetail(x,id),io);
}
export const getCatalog=(io?:IO)=>get('/api/events?journal=1&catalog=1',parseCatalog,io);
export async function getJournal(filters:Filters,before:number,io?:IO){return get(journalPath(filters,before),x=>parsePage(x,before,filters),io);}
