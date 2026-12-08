import {ApiError} from './agents.ts';
import {postOwnerCommand,UncertainWriteError} from './owner-write.ts';
import {parseSettings,parseVoices,prepareSave,prepareSample,draftOf,sameChannel,samplePath,provider,type Provider,type Intent} from '../features/studio/voices.ts';
type IO={signal?:AbortSignal;fetcher?:typeof fetch};
async function read<T>(path:string,parse:(x:unknown)=>T|null,io:IO={}){
 const r=await (io.fetcher??globalThis.fetch)(path,{method:'GET',credentials:'same-origin',cache:'no-store',redirect:'error',headers:{Accept:'application/json'},signal:io.signal});
 if(!r.ok)throw new ApiError(r.status,'Réglages / voix indisponibles ('+r.status+').');
 const x=parse(await r.json().catch(()=>null));if(x===null)throw new ApiError(502,'Contrat des voix inattendu.');return x;
}
export const getVoiceSettings=(io?:IO)=>read('/api/video/settings',parseSettings,io);
export function getVoices(p:Provider,io?:IO){if(!provider(p))throw new ApiError(400,'Fournisseur inconnu.');return read('/api/video/voices?provider='+p,parseVoices,io);}
export class SampleUncertainError extends UncertainWriteError{
 constructor(){super();this.message='Essai vocal non confirmé : une dépense peut avoir été réservée ou effectuée. Vérifie les opérations financières et les essais existants avant toute nouvelle demande.';}
}
export async function executeVoice(i:Intent,io:IO={}):Promise<{kind:'save'}|{kind:'sample';url:string}>{
 const s=await getVoiceSettings(io),base=s.channels.find(c=>c.id===i.base.id);
 if(!base||!sameChannel(base,i.base))throw new ApiError(409,'Réglages modifiés depuis la consultation.');
 if(i.kind==='save'){
  let expected;try{expected=prepareSave(base,draftOf(i.expected),s);}catch{throw new ApiError(400,'Réglages invalides.');}
  if(JSON.stringify(expected.changes)!==JSON.stringify(i.changes)||!sameChannel(expected.expected,i.expected))throw new ApiError(400,'Modification divergente.');
  await postOwnerCommand('/api/video/channel/'+encodeURIComponent(base.id),expected.changes,io.fetcher);
  // Le retour natif contient les champs bruts (éventuellement implicites). Relire l'état effectif.
  try{const actual=(await getVoiceSettings({fetcher:io.fetcher})).channels.find(c=>c.id===base.id);if(!actual||!sameChannel(actual,expected.expected))throw new UncertainWriteError();}catch{throw new UncertainWriteError();}
  return {kind:'save'};
 }
 if(i.kind!=='sample')throw new ApiError(400,'Opération inconnue.');
 let checked;try{checked=prepareSample(base,i.provider,i.voice,s);}catch{throw new ApiError(400,'Voix ou configuration invalide.');}
 const url=samplePath(checked.provider,checked.voice);
 try{
  const r=await postOwnerCommand('/api/video/sample',{channel:base.id,provider:checked.provider,voice:checked.voice},io.fetcher);
  if(r.url!==url)throw new SampleUncertainError();
  return {kind:'sample',url};
 }catch(e){
  // L'API native transforme aussi les erreurs TTS potentiellement facturées en HTTP 400.
  if(e instanceof ApiError&&(e.status===401||e.status===403))throw e;
  throw new SampleUncertainError();
 }
}
