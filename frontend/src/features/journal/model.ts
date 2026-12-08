import {record,validId} from '../missions/model.ts';
import type {MissionRef} from '../../components/layout/navigation.ts';
export const levels=['nontechnical','','alert','important','routine','technical'] as const;
export type Level=typeof levels[number];
export type Importance='alert'|'important'|'routine'|'technical';
export const levelLabels:Record<Level,string>={nontechnical:'Tous sauf outils','':'Tous les événements',alert:'Attention / alertes',important:'Importants',routine:'Suivi courant',technical:'Outils techniques'};
export type Filters={agent:string;kind:string;importance:Level;mission:string};
export const defaultFilters:Filters={agent:'',kind:'',importance:'nontechnical',mission:''};
export type EventItem={id:number;ts:string;agent:string;kind:string;message:string;task_id:number|null;importance:Importance;mission:(MissionRef&{label:string})|null};
export type EventPage={items:EventItem[];next_before:number|null};
export type Catalog={agents:string[];kinds:string[]};
const text=(v:unknown):v is string=>typeof v==='string';
export function missionFilter(kind:MissionRef['kind'],input:string){
  const n=input.trim().replace(/^0+/,'');
  if(!input.trim())return '';
  if(!['objectif','commande'].includes(kind)||!/^[1-9]\d*$/.test(n)||!validId(Number(n)))throw new Error('Numéro de mission positif et valide requis.');
  return kind+':'+n;
}
export function journalPath(f:Filters,before:number){
  if(!(before===0||validId(before))||!text(f.agent)||f.agent.length>100||!text(f.kind)||f.kind.length>100||!levels.includes(f.importance)||!text(f.mission))throw new Error('Filtres du journal invalides.');
  if(f.mission){const m=/^(objectif|commande):([1-9]\d*)$/.exec(f.mission);if(!m||!validId(Number(m[2])))throw new Error('Mission invalide.');}
  return '/api/events?'+new URLSearchParams({journal:'1',limit:'50',before:String(before),agent:f.agent,kind:f.kind,importance:f.importance,mission:f.mission});
}
export function parseCatalog(x:unknown):Catalog|null{
  if(!record(x)||!Array.isArray(x.agents)||!x.agents.every(text)||!Array.isArray(x.kinds)||!x.kinds.every(text))return null;
  return {agents:[...new Set(x.agents)],kinds:[...new Set(x.kinds)]};
}
export function parsePage(x:unknown,before:number,f:Filters):EventPage|null{
  if(!record(x)||!Array.isArray(x.items)||x.items.length>50||(x.next_before!==null&&!validId(x.next_before)))return null;
  const rows:EventItem[]=[];
  for(const r of x.items){
    if(!record(r)||!validId(r.id)||!text(r.ts)||!text(r.agent)||!text(r.kind)||!text(r.message)||(r.task_id!==null&&!validId(r.task_id))||!(r.importance==='technical'||r.importance==='alert'||r.importance==='important'||r.importance==='routine'))return null;
    let mission:EventItem['mission']=null;
    if(r.mission!==null){const m=r.mission;if(!record(m)||(m.kind!=='objectif'&&m.kind!=='commande')||!validId(m.id)||!text(m.label))return null;mission={kind:m.kind,id:m.id,label:m.label};}
    if((f.agent&&r.agent!==f.agent)||(f.kind&&r.kind!==f.kind)||(f.importance==='nontechnical'&&r.importance==='technical')||(f.importance!==''&&f.importance!=='nontechnical'&&r.importance!==f.importance)||(f.mission&&(!mission||mission.kind+':'+mission.id!==f.mission)))return null;
    if((before&&r.id>=before)||(rows.length&&r.id>=rows[rows.length-1].id))return null;
    rows.push({id:r.id,ts:r.ts,agent:r.agent,kind:r.kind,message:r.message,task_id:r.task_id,importance:r.importance,mission});
  }
  if(x.next_before!==null&&(rows.length!==50||x.next_before!==rows[rows.length-1].id))return null;
  return {items:rows,next_before:x.next_before};
}
