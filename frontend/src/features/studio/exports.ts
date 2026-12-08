import {record} from '../missions/model.ts';
import {ident,TICKS,duration,type Doc,type Asset} from './model.ts';
export const profiles={draft:{label:'Brouillon',long:854,short:480,crf:28,preset:'veryfast',audio:'128k'},standard:{label:'Standard',long:1280,short:720,crf:23,preset:'fast',audio:'160k'},high:{label:'Haute qualité',long:1920,short:1080,crf:18,preset:'medium',audio:'192k'},uhd:{label:'Ultra HD',long:3840,short:2160,crf:16,preset:'medium',audio:'256k'}} as const;
export type Profile=keyof typeof profiles;
export const validProfile=(p:unknown):p is Profile=>typeof p==='string'&&Object.hasOwn(profiles,p);
export const statusLabels={queued:'En attente',running:'Rendu en cours',cancelling:'Annulation demandée',cancelled:'Annulé',succeeded:'Export terminé',failed:'Échec',interrupted:'Interrompu'} as const;
export type Status=keyof typeof statusLabels;
export type Result={sha256:string;size:number;duration:number;width:number;height:number;fps_num:number;fps_den:number;filename:string};
export type Job={id:string;project_id:string;revision:number;profile:Profile;status:Status;progress:number;created:string;started:string|null;finished:string|null;error:string|null;result:Result|null};
const int=(x:unknown,min:number,max:number):x is number=>typeof x==='number'&&Number.isSafeInteger(x)&&x>=min&&x<=max;
const nullable=(x:unknown):x is string|null=>x===null||typeof x==='string';
export const active=(j:Job)=>['queued','running','cancelling'].includes(j.status);
export const cancellable=(j:Job)=>j.status==='queued'||j.status==='running';
export function resolution(d:Doc,p:Profile){const {width:w,height:h,fps_num,fps_den}=d.settings,v=profiles[p],s=Math.min(1,v.long/Math.max(w,h),v.short/Math.min(w,h));return {width:Math.max(2,Math.floor(w*s/2)*2),height:Math.max(2,Math.floor(h*s/2)*2),fps_num,fps_den};}
export function preflight(d:Doc,assets:Map<string,Asset>){
 const end=duration(d),ids=new Set<string>();let count=0,bytes=0;const errors:string[]=[];
 if(d.archived)errors.push('Projet archivé.');
 if(end<=0||end>600*TICKS)errors.push('Durée E1 : 0 à 10 minutes.');
 for(const t of d.tracks){if(t.hidden)continue;for(const c of t.clips){if(c.asset_id===null){count++;continue;}const a=assets.get(c.asset_id);if(!a){errors.push('Média référencé absent.');continue;}if(a.kind==='audio'&&t.muted)continue;count++;if(!ids.has(a.id)){ids.add(a.id);bytes+=a.size;}}}
 if(count<1||count>24)errors.push('Rendu E1 : 1 à 24 clips actifs.');
 if(bytes>1024*1024*1024)errors.push('Sources hors quota (1 Gio).');
 return {end,count,bytes,errors:[...new Set(errors)]};
}
export function parseJob(x:unknown):Job|null{
 if(!record(x)||!ident(x.id)||!ident(x.project_id)||!int(x.revision,1,Number.MAX_SAFE_INTEGER)||!validProfile(x.profile)||typeof x.status!=='string'||!Object.hasOwn(statusLabels,x.status)||!int(x.progress,0,100)||typeof x.created!=='string'||!nullable(x.started)||!nullable(x.finished)||!nullable(x.error))return null;
 const status=x.status as Status;let result:Result|null=null;
 if(status==='succeeded'){const r=x.result;if(!record(r)||r.filename!==x.id+'/result.mp4'||typeof r.sha256!=='string'||!/^[a-f0-9]{64}$/.test(r.sha256)||!int(r.size,1,1024*1024*1024)||typeof r.duration!=='number'||!Number.isFinite(r.duration)||r.duration<=0||r.duration>601||!int(r.width,2,4096)||r.width%2||!int(r.height,2,4096)||r.height%2||!int(r.fps_num,1,60000)||!int(r.fps_den,1,1001)||x.progress!==100)return null;result={filename:r.filename,sha256:r.sha256,size:r.size,duration:r.duration,width:r.width,height:r.height,fps_num:r.fps_num,fps_den:r.fps_den};}
 else if(x.result!==null||x.progress===100)return null;
 return {id:x.id,project_id:x.project_id,revision:x.revision,profile:x.profile,status,progress:x.progress,created:x.created,started:x.started,finished:x.finished,error:x.error,result};
}
export function parseJobs(x:unknown,pid:string):Job[]|null{if(!Array.isArray(x)||x.length>200)return null;const rows=x.map(parseJob);return rows.some(r=>!r||r.project_id!==pid)||new Set(rows.map(r=>r?.id)).size!==rows.length?null:rows as Job[];}
export function downloadHref(j:Job){if(!parseJob(j)||j.status!=='succeeded'||!j.result)throw Error('Export indisponible.');return '/api/studio-edit/exports/'+j.id+'/download';}
