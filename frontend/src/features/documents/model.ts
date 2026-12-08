import {record,validId} from '../missions/model.ts';
export type DocumentItem={path:string;size:number;modified:string};
export type TextPreview={path:string;content:string;truncated:boolean};
export type LibraryItem={id:number;kind:'search'|'page';key:string;agent:string;task_id:number|null;created_at:string;size:number};
export type Library={total:number;searches:number;items:LibraryItem[]};
export type LibraryDetail=Omit<LibraryItem,'size'>&{content:string};
const count=(v:unknown):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=0;
const text=(v:unknown):v is string=>typeof v==='string';
export function safePath(path:unknown):path is string{
  return text(path)&&path.length>0&&path.length<=4096&&path===path.trim()&&!/[\x00-\x1f\x7f\\:]/.test(path)&&path.split('/').every(p=>p!==''&&p!=='.'&&p!=='..');
}
export const textual=(path:string)=>/\.(txt|md|json|csv|html?|css|js|xml|log|py|yml|yaml)$/i.test(path);
export const downloadable=(r:DocumentItem)=>safePath(r.path)&&r.size<=50*1024*1024;
export function downloadHref(path:string){if(!safePath(path))throw new Error('Chemin invalide.');return '/api/download?'+new URLSearchParams({path});}
export function parseDocuments(x:unknown):DocumentItem[]|null{
  if(!Array.isArray(x)||x.length>300)return null;
  const rows:DocumentItem[]=[];
  for(const r of x){if(!record(r)||!text(r.path)||!count(r.size)||!text(r.modified))return null;rows.push({path:r.path,size:r.size,modified:r.modified});}
  return new Set(rows.map(r=>r.path)).size===rows.length?rows:null;
}
export function parsePreview(x:unknown,path:string):TextPreview|null{
  return record(x)&&x.path===path&&text(x.content)&&[...x.content].length<=300000&&typeof x.truncated==='boolean'?{path,content:x.content,truncated:x.truncated}:null;
}
function item(x:unknown):LibraryItem|null{
  if(!record(x)||!validId(x.id)||(x.kind!=='search'&&x.kind!=='page')||!text(x.key)||!text(x.agent)||(x.task_id!==null&&!validId(x.task_id))||!text(x.created_at)||!count(x.size))return null;
  return {id:x.id,kind:x.kind,key:x.key,agent:x.agent,task_id:x.task_id,created_at:x.created_at,size:x.size};
}
export function parseLibrary(x:unknown):Library|null{
  if(!record(x)||!count(x.total)||!count(x.searches)||x.searches>x.total||!Array.isArray(x.items)||x.items.length>60||x.items.length>x.total)return null;
  const rows=x.items.map(item);if(rows.some(r=>!r)||new Set(rows.map(r=>r?.id)).size!==rows.length)return null;
  return {total:x.total,searches:x.searches,items:rows as LibraryItem[]};
}
export function parseLibraryDetail(x:unknown,id:number):LibraryDetail|null{
  if(!record(x)||x.id!==id||!text(x.content))return null;
  const r=item({...x,size:x.content.length});if(!r)return null;
  const {size:_,...meta}=r;
  return {...meta,key:r.kind==='search'?r.key.includes('|')?r.key.slice(r.key.indexOf('|')+1):r.key:r.key,content:x.content};
}
export const fileSize=(n:number)=>n>=1024*1024?(n/(1024*1024)).toLocaleString('fr-FR',{maximumFractionDigits:1})+' Mio':n>=1024?(n/1024).toLocaleString('fr-FR',{maximumFractionDigits:1})+' Kio':n+' octets';
