import {record} from '../missions/model.ts';
export type Integration={name:string;id:string|null;ok:boolean;detail:string;defaultProvider:boolean;channels:number|null;missingVoices:number|null};
export type Backup={name:string;size:number;complete:boolean};
export type Maintenance={engine:{running:boolean;last_cycle_at:string|null;last_budget_event:{message:string;ts:string}|null};backups:Backup[];last_backup_day:string|null;backup_enabled:boolean;stripe_error:boolean;inbox_error:boolean};
const text=(v:unknown):v is string=>typeof v==='string';
const nullableText=(v:unknown):v is string|null=>v===null||text(v);
const count=(v:unknown):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=0;
export function parseIntegrations(x:unknown):Integration[]|null{
  if(!Array.isArray(x))return null;
  const rows:Integration[]=[];
  for(const r of x){
    if(!record(r)||!text(r.name)||!r.name||typeof r.ok!=='boolean'||!text(r.detail)||(r.id!==undefined&&!text(r.id))||(r.default!==undefined&&typeof r.default!=='boolean')||(r.channels!==undefined&&!count(r.channels))||(r.missing_voices!==undefined&&(!count(r.missing_voices)||!count(r.channels)||r.missing_voices>r.channels)))return null;
    rows.push({name:r.name,id:r.id??null,ok:r.ok,detail:r.detail,defaultProvider:r.default===true,channels:r.channels??null,missingVoices:r.missing_voices??null});
  }
  return new Set(rows.map(r=>r.id??r.name)).size===rows.length?rows:null;
}
export function parseMaintenance(x:unknown):Maintenance|null{
  if(!record(x)||!record(x.engine)||typeof x.engine.running!=='boolean'||!nullableText(x.engine.last_cycle_at)||!nullableText(x.last_backup_day)||typeof x.backup_enabled!=='boolean'||typeof x.stripe_error!=='boolean'||typeof x.inbox_error!=='boolean'||!Array.isArray(x.backups)||x.backups.length>30)return null;
  let event:Maintenance['engine']['last_budget_event']=null;
  if(x.engine.last_budget_event!==null){const e=x.engine.last_budget_event;if(!record(e)||!text(e.message)||!text(e.ts))return null;event={message:e.message,ts:e.ts};}
  const backups:Backup[]=[];
  for(const b of x.backups){if(!record(b)||!text(b.name)||!count(b.size)||typeof b.complete!=='boolean')return null;backups.push({name:b.name,size:b.size,complete:b.complete});}
  if(new Set(backups.map(b=>b.name)).size!==backups.length)return null;
  return {engine:{running:x.engine.running,last_cycle_at:x.engine.last_cycle_at,last_budget_event:event},backups,last_backup_day:x.last_backup_day,backup_enabled:x.backup_enabled,stripe_error:x.stripe_error,inbox_error:x.inbox_error};
}
// Le diagnostic ne conserve ni les identifiants de voix ni leur contenu.
export function parseVoiceCount(x:unknown):number|null{
  if(!Array.isArray(x)||!x.every(v=>record(v)&&text(v.id)&&v.id.length>0&&text(v.name)&&typeof v.french==='boolean'&&text(v.info)))return null;
  return new Set(x.map(v=>v.id)).size===x.length?x.length:null;
}
export const integrationSummary=(rows:Integration[])=>({total:rows.length,configured:rows.filter(r=>r.ok).length,missing:rows.filter(r=>!r.ok).length});
