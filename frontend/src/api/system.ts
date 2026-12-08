import {ApiError} from './agents.ts';
import {parseIntegrations,parseMaintenance,parseVoiceCount} from '../features/system/model.ts';
type IO={signal?:AbortSignal;fetcher?:typeof fetch};
async function read<T>(path:string,parse:(r:unknown)=>T|null,{signal,fetcher=globalThis.fetch}:IO={}):Promise<T>{
  const r=await fetcher(path,{method:'GET',credentials:'same-origin',cache:'no-store',redirect:'error',headers:{Accept:'application/json'},signal});
  if(!r.ok)throw new ApiError(r.status,r.status===401?'Session expirée. Rouvre Command HQ.':'Diagnostic indisponible ('+r.status+').');
  let raw:unknown;try{raw=await r.json();}catch{throw new ApiError(502,'Réponse de diagnostic invalide.');}
  const result=parse(raw);if(result===null)throw new ApiError(502,'Contrat système inattendu.');return result;
}
export const getIntegrations=(io?:IO)=>read('/api/integrations',parseIntegrations,io);
export const getMaintenance=(io?:IO)=>read('/api/maintenance',parseMaintenance,io);
// Appel externe indirect : uniquement sur action explicite, jamais lors du montage ou d'un rafraîchissement.
export const checkElevenLabs=(io?:IO)=>read('/api/video/voices?provider=elevenlabs',parseVoiceCount,io);
