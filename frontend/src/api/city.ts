import {ApiError} from './agents.ts';
import {postOwnerCommand,UncertainWriteError} from './owner-write.ts';
import {parseMeta,parseSettings,parseTasks,recentTasks,validCommand,type Meta,type MapCommand} from '../features/city/model.ts';
type IO={signal?:AbortSignal;fetcher?:typeof fetch};
async function read(path:string,io:IO={},accept='application/json'){
  const r=await (io.fetcher??globalThis.fetch)(path,{method:'GET',credentials:'same-origin',cache:'no-store',redirect:'error',headers:{Accept:accept},signal:io.signal});
  if(!r.ok)throw new ApiError(r.status,'Carte indisponible ('+r.status+').');return r;
}
async function json<T>(path:string,parse:(r:unknown)=>T|null,io?:IO){
  const r=await read(path,io);const x=parse(await r.json().catch(()=>null));if(x===null)throw new ApiError(502,'Contrat de carte inattendu.');return x;
}
export const getMeta=(io?:IO)=>json('/carte.json',parseMeta,io);
export const getMap=(io?:IO)=>json('/api/map',parseSettings,io);
export async function getArtwork(io?:IO){const r=await read('/carte.svg',io,'image/svg+xml');if(!(r.headers.get('Content-Type')??'').startsWith('image/svg+xml'))throw new ApiError(502,'Illustration inattendue.');const s=await r.text();if(s.length>3_000_000)throw new ApiError(502,'Illustration trop grande.');return s;}
export async function getRecentTasks(names:string[],io?:IO){
  if(names.length>30||new Set(names).size!==names.length||names.some(n=>!/^[a-z][a-z0-9_]{0,63}$/.test(n)))throw new ApiError(400,'Agents invalides.');
  return recentTasks(await Promise.all(names.map(n=>json('/api/tasks?'+new URLSearchParams({limit:'4',agent:n}),r=>parseTasks(r,n),io))));
}
export async function saveMap(meta:Meta,c:MapCommand,io:IO={}){
  if(!validCommand(meta,c))throw new ApiError(400,'Préférence de carte invalide.');
  const r=parseSettings(await postOwnerCommand('/api/map',c,io.fetcher));
  if(!r||('view'in c?r.view!==c.view:r.variants[c.pole]!==c.variant))throw new UncertainWriteError();
  return r;
}
