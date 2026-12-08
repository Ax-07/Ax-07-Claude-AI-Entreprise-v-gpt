import {record,validId} from '../missions/model.ts';
export const inboxLabels:Record<string,string>={new:'En attente',received:'Reçu, en cours de traitement',waiting:'En attente (plafond du jour)',queued:'Confié à un agent',ignored:'Ignoré',replied:'Répondu',bounce:'Non distribué'};
export const nullableText=(v:unknown):v is string|null=>v===null||typeof v==='string';
export const nullableId=(v:unknown):v is number|null=>v===null||validId(v);
export type Mail={id:number;from_addr:string;from_name:string|null;subject:string|null;received_at:string|null;body:string;status:string;reason:string|null;task_id:number|null};
export function parseMail(x:unknown):Mail|null{
  if(!record(x)||!validId(x.id)||typeof x.from_addr!=='string'||!nullableText(x.from_name)||!nullableText(x.subject)||!nullableText(x.received_at)||typeof x.body!=='string'||typeof x.status!=='string'||!nullableText(x.reason)||!nullableId(x.task_id))return null;
  return {id:x.id,from_addr:x.from_addr,from_name:x.from_name,subject:x.subject,received_at:x.received_at,body:x.body,status:x.status,reason:x.reason,task_id:x.task_id};
}
export function parseInbox(x:unknown):Mail[]|null{
  if(!Array.isArray(x)||x.length>100)return null;const rows=x.map(parseMail);
  if(rows.some(r=>r===null))return null;const m=rows as Mail[];return new Set(m.map(r=>r.id)).size===m.length?m:null;
}
export function normalize(s:string){return s.normalize('NFD').replace(/\p{Diacritic}/gu,'').toLowerCase();}
export function filterMail(rows:Mail[],term:string,status:string){
  const q=normalize(term.trim());return rows.filter(m=>(!status||m.status===status)&&[m.from_addr,m.from_name??'',m.subject??''].some(s=>normalize(s).includes(q)));
}
export function inboxMetrics(rows:Mail[]){
  return {total:rows.length,waiting:rows.filter(m=>['new','received','waiting','queued'].includes(m.status)).length,replied:rows.filter(m=>m.status==='replied').length,bounce:rows.filter(m=>m.status==='bounce').length};
}
