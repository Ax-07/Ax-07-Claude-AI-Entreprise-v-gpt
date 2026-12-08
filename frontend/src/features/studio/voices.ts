import {record} from '../missions/model.ts';
export type Provider='openai'|'elevenlabs';
export type Channel={id:string;name:string|null;language:string|null;format:string|null;active:boolean;cadence_per_week:number;tts_provider:Provider;voice:string};
export type Settings={default_provider:Provider;keys:Record<Provider|'youtube',boolean>;tools:Record<'ffmpeg'|'ffprobe'|'font',boolean>;channels:Channel[];openai_voices:string[];medias:Record<string,number>;videos:Record<string,number>};
export type Voice={id:string;name:string;french:boolean;info:string};
export type Draft={tts_provider:Provider;voice:string;active:boolean;cadence_per_week:string};
export type Changes={tts_provider?:Provider;voice?:string;active?:boolean;cadence_per_week?:number};
export type SaveIntent={kind:'save';base:Channel;changes:Changes;expected:Channel};
export type SampleIntent={kind:'sample';base:Channel;provider:Provider;voice:string};
export type Intent=SaveIntent|SampleIntent;
export const provider=(v:unknown):v is Provider=>v==='openai'||v==='elevenlabs';
export const voiceId=(v:unknown):v is string=>typeof v==='string'&&/^[A-Za-z0-9_-]{1,64}$/.test(v);
export const channelId=(v:unknown):v is string=>typeof v==='string'&&/^[A-Za-z0-9_-]{1,100}$/.test(v);
const nullable=(v:unknown):v is string|null=>v===null||typeof v==='string';
const cadence=(v:unknown):v is number=>typeof v==='number'&&Number.isFinite(v)&&v>=0&&v<=14;
const unique=(v:string[])=>new Set(v).size===v.length;
export function parseChannel(x:unknown):Channel|null{
 if(!record(x)||!channelId(x.id)||!nullable(x.name)||!nullable(x.language)||!nullable(x.format)||typeof x.active!=='boolean'||!cadence(x.cadence_per_week)||!provider(x.tts_provider)||typeof x.voice!=='string'||x.voice!==''&&!voiceId(x.voice))return null;
 return {id:x.id,name:x.name,language:x.language,format:x.format,active:x.active,cadence_per_week:x.cadence_per_week,tts_provider:x.tts_provider,voice:x.voice};
}
function counts(v:unknown):Record<string,number>|null{
 if(!record(v)||!Object.values(v).every(n=>typeof n==='number'&&Number.isSafeInteger(n)&&n>=0))return null;
 return Object.fromEntries(Object.entries(v)) as Record<string,number>;
}
export function parseSettings(x:unknown):Settings|null{
 if(!record(x)||!provider(x.default_provider)||!record(x.keys)||!record(x.tools)||typeof x.keys.openai!=='boolean'||typeof x.keys.elevenlabs!=='boolean'||typeof x.keys.youtube!=='boolean'||typeof x.tools.ffmpeg!=='boolean'||typeof x.tools.ffprobe!=='boolean'||typeof x.tools.font!=='boolean'||!Array.isArray(x.channels)||!Array.isArray(x.openai_voices)||!x.openai_voices.length||!x.openai_voices.every(voiceId)||!unique(x.openai_voices))return null;
 const channels=x.channels.map(parseChannel),medias=counts(x.medias),videos=counts(x.videos);
 if(channels.some(c=>!c)||!unique(channels.map(c=>c?.id??''))||!medias||!videos)return null;
 return {default_provider:x.default_provider,keys:{openai:x.keys.openai,elevenlabs:x.keys.elevenlabs,youtube:x.keys.youtube},tools:{ffmpeg:x.tools.ffmpeg,ffprobe:x.tools.ffprobe,font:x.tools.font},channels:channels as Channel[],openai_voices:[...x.openai_voices],medias,videos};
}
export function parseVoices(x:unknown):Voice[]|null{
 if(!Array.isArray(x)||x.length>10000)return null;
 const rows:Voice[]=[];
 for(const v of x){if(!record(v)||!voiceId(v.id)||typeof v.name!=='string'||typeof v.french!=='boolean'||typeof v.info!=='string')return null;rows.push({id:v.id,name:v.name,french:v.french,info:v.info});}
 return unique(rows.map(v=>v.id))?rows:null;
}
export const draftOf=(c:Channel):Draft=>({tts_provider:c.tts_provider,voice:c.voice,active:c.active,cadence_per_week:String(c.cadence_per_week)});
export const sameChannel=(a:Channel,b:Channel)=>JSON.stringify(parseChannel(a))===JSON.stringify(parseChannel(b));
export function validVoice(p:Provider,v:string,s:Settings){return voiceId(v)&&(p==='openai'?s.openai_voices.includes(v):!s.openai_voices.some(x=>x.toLowerCase()===v.toLowerCase()));}
export function prepareSave(base:Channel,d:Draft,s:Settings):SaveIntent{
 if(!s.channels.some(c=>sameChannel(c,base)))throw Error('Chaîne modifiée : recharge les réglages.');
 if(!provider(d.tts_provider)||typeof d.active!=='boolean'||typeof d.voice!=='string')throw Error('Réglages invalides.');
 const voice=d.voice.trim(),providerChanged=d.tts_provider!==base.tts_provider,voiceChanged=voice!==base.voice;
 if((providerChanged||voiceChanged||d.active&&!base.active)&&!validVoice(d.tts_provider,voice,s))throw Error('Choisis une voix valide pour ce fournisseur.');
 if(!/^\d{1,2}(?:[.,]\d{1,4})?$/.test(d.cadence_per_week.trim()))throw Error('Cadence de 0 à 14 vidéos par semaine.');
 const n=Number(d.cadence_per_week.replace(',','.'));if(!cadence(n))throw Error('Cadence de 0 à 14 vidéos par semaine.');
 const expected={...base,tts_provider:d.tts_provider,voice,active:d.active,cadence_per_week:n};
 const changes:Changes={};
 if(providerChanged){changes.tts_provider=d.tts_provider;changes.voice=voice;}else if(voiceChanged)changes.voice=voice;
 if(d.active!==base.active)changes.active=d.active;
 if(n!==base.cadence_per_week)changes.cadence_per_week=n;
 if(!Object.keys(changes).length)throw Error('Aucun changement.');
 return {kind:'save',base,changes,expected};
}
export function prepareSample(base:Channel,p:Provider,v:string,s:Settings):SampleIntent{
 if(!s.channels.some(c=>sameChannel(c,base))||!provider(p)||!validVoice(p,v,s)||!s.keys[p])throw Error('Chaîne, voix ou configuration indisponible.');
 return {kind:'sample',base,provider:p,voice:v};
}
export function samplePath(p:Provider,v:string){
 if(!provider(p)||!voiceId(v))throw Error('Voix invalide.');
 const slug=(v.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'')||'video').slice(0,40);
 return '/api/video/sample/'+p+'-'+slug+'.mp3';
}
