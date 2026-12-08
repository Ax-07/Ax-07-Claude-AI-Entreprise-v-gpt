import {record} from '../missions/model.ts';
import {ident} from './model.ts';
import {parseJob,type Job} from './exports.ts';
import {channelId,type Channel} from './voices.ts';
export const privacyLabels={private:'Privée',unlisted:'Non répertoriée',public:'Publique'} as const;
export type Privacy=keyof typeof privacyLabels;
export type Draft={channel:string;title:string;description:string;tags:string;privacy:Privacy};
export type Proposal={action:'propose';export_id:string;channel:string;title:string;description:string;tags:string[];privacy:Privacy;confirm:true};
export type Receipt={approval_id:number;video_id:number;status:'proposed'};
export type Publication={video_id:number;status:string;approval_id:number|null;url:string|null};
export type Publications=Record<string,Publication>;
const positive=(x:unknown):x is number=>typeof x==='number'&&Number.isSafeInteger(x)&&x>0;
const nullableId=(x:unknown):x is number|null=>x===null||positive(x);
export const publicationLabels:Record<string,string>={proposed:'En attente de décision',published:'Publiée',rejected:'Refusée',failed:'Échec · vérification nécessaire',rendering:'Préparation en cours',uncertain:'Issue inconnue'};
export const canPropose=(j:Job,s:Publication|undefined)=>!!parseJob(j)&&j.status==='succeeded'&&!!j.result&&(!s||s.status==='rejected');
function clean(x:string,max:number,min=0){const t=x.trim();if(Array.from(t).length<min||Array.from(t).length>max||/[<>]/.test(t))throw Error('Texte invalide (longueur ou caractères interdits).');return t;}
export function preparePublication(j:Job,d:Draft,channels:Channel[],status:Publication|undefined):Proposal{
 if(!canPropose(j,status))throw Error('Export indisponible ou demande existante.');
 if(!channelId(d.channel)||!channels.some(c=>c.id===d.channel))throw Error('Sélectionne une chaîne configurée.');
 if(!Object.hasOwn(privacyLabels,d.privacy))throw Error('Visibilité invalide.');
 const tags=d.tags.split(/[,\n]/);if(tags.length>30)throw Error('30 mots-clés maximum.');
 return {action:'propose',export_id:j.id,channel:d.channel,title:clean(d.title,100,1),description:clean(d.description,4500),tags:tags.map(t=>clean(t,60)).filter(Boolean),privacy:d.privacy,confirm:true};
}
export function parseReceipt(x:unknown):Receipt|null{
 return record(x)&&positive(x.approval_id)&&positive(x.video_id)&&x.status==='proposed'?{approval_id:x.approval_id,video_id:x.video_id,status:'proposed'}:null;
}
export function parsePublications(x:unknown,ids:string[]):Publications|null{
 if(!record(x)||Array.isArray(x))return null;
 const out:Publications={};
 for(const [id,v] of Object.entries(x)){
  if(!ident(id)||!ids.includes(id)||!record(v)||!positive(v.video_id)||!nullableId(v.approval_id)||typeof v.status!=='string'||! /^[a-z_]{1,40}$/.test(v.status)||!(v.url===null||typeof v.url==='string')||v.status==='proposed'&&v.approval_id===null)return null;
  out[id]={video_id:v.video_id,status:v.status,approval_id:v.approval_id,url:v.url};
 }
 return out;
}
export function publicationUrl(p:Publication):string|null{
 if(p.status!=='published'||!p.url)return null;
 try{const u=new URL(p.url);if(u.protocol!=='https:'||u.username||u.password||u.port||u.hash)return null;
 if(u.hostname==='youtu.be'&&/^\/[A-Za-z0-9_-]{11}$/.test(u.pathname)&&!u.search)return u.href;
 if(['www.youtube.com','youtube.com'].includes(u.hostname)&&u.pathname==='/watch'&&/^[A-Za-z0-9_-]{11}$/.test(u.searchParams.get('v')??'')&&Array.from(u.searchParams.keys()).every(k=>k==='v'))return u.href;
 }catch{/* URL native inattendue : ne pas créer de lien. */}return null;
}
