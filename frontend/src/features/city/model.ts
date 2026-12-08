import {record,validId} from '../missions/model.ts';
import type {Agent} from '../../types/agent.ts';
export type View='ville'|'bureaux';
export type Mode='city'|'activity'|'supervision';
export type Variant={L:string;name:string;text:string};
export type Pole={id:string;name:string;color:string;role:string;desc:string;planned:boolean;variants:Variant[]};
export type Quarter={id:string;name:string;color:string;poles:string[]};
export type Meta={poles:Pole[];quarters:Quarter[];agents_of_pole:Record<string,string[]>;default_variants:Record<string,string>};
export type MapSettings={view:View;variants:Record<string,string>};
export type MapCommand={view:View}|{pole:string;variant:string};
export type Task={id:number;title:string;agent:string;status:string;updated_at:string;objective_id:number|null};
const str=(v:unknown):v is string=>typeof v==='string';
const key=(v:unknown):v is string=>str(v)&&/^[a-z][a-z0-9_]{0,63}$/.test(v)&&!['constructor','prototype'].includes(v);
const color=(v:unknown):v is string=>str(v)&&/^#[0-9a-f]{6}$/i.test(v);
const letter=(v:unknown):v is string=>str(v)&&/^[A-I]$/.test(v);
const unique=(v:string[])=>new Set(v).size===v.length;
const strings=(v:unknown):v is string[]=>Array.isArray(v)&&v.every(key)&&unique(v);
export function parseMeta(x:unknown):Meta|null{
  if(!record(x)||!Array.isArray(x.poles)||!x.poles.length||x.poles.length>50||!Array.isArray(x.quarters)||!x.quarters.length||x.quarters.length>20||!record(x.agents_of_pole)||!record(x.default_variants))return null;
  const poles:Pole[]=[],quarters:Quarter[]=[];
  for(const p of x.poles){if(!record(p)||!key(p.id)||!str(p.name)||!color(p.color)||!str(p.role)||!str(p.desc)||typeof p.planned!=='boolean'||!Array.isArray(p.variants)||!p.variants.length||p.variants.length>9)return null;
    const variants:Variant[]=[];for(const v of p.variants){if(!record(v)||!letter(v.L)||!str(v.name)||!str(v.text))return null;variants.push({L:v.L,name:v.name,text:v.text});}
    if(!unique(variants.map(v=>v.L)))return null;poles.push({id:p.id,name:p.name,color:p.color,role:p.role,desc:p.desc,planned:p.planned,variants});}
  const ids=poles.map(p=>p.id);if(!unique(ids))return null;
  const agents_of_pole:Meta['agents_of_pole']=Object.create(null),default_variants:Meta['default_variants']=Object.create(null);
  for(const p of poles){const a=x.agents_of_pole[p.id],v=x.default_variants[p.id];if(!strings(a)||!letter(v)||!p.variants.some(r=>r.L===v)||p.planned&&a.length)return null;agents_of_pole[p.id]=a;default_variants[p.id]=v;}
  if(!unique(Object.values(agents_of_pole).flat()))return null;
  for(const q of x.quarters){if(!record(q)||!key(q.id)||!str(q.name)||!color(q.color)||!strings(q.poles)||!q.poles.every(p=>ids.includes(p)))return null;quarters.push({id:q.id,name:q.name,color:q.color,poles:q.poles});}
  const assigned=quarters.flatMap(q=>q.poles);if(!unique(quarters.map(q=>q.id))||!unique(assigned)||assigned.length!==ids.length)return null;
  return {poles,quarters,agents_of_pole,default_variants};
}
export function parseSettings(x:unknown):MapSettings|null{
  if(!record(x)||(x.view!=='ville'&&x.view!=='bureaux')||!record(x.variants)||!Object.entries(x.variants).every(([k,v])=>key(k)&&letter(v)))return null;
  return {view:x.view,variants:Object.fromEntries(Object.entries(x.variants)) as Record<string,string>};
}
export function variantOf(meta:Meta,s:MapSettings,p:Pole){const v=s.variants[p.id];return p.variants.some(x=>x.L===v)?v:meta.default_variants[p.id];}
export function validCommand(meta:Meta,c:MapCommand){return 'view'in c?Object.keys(c).length===1&&(c.view==='ville'||c.view==='bureaux'):Object.keys(c).length===2&&meta.poles.some(p=>p.id===c.pole&&p.variants.some(v=>v.L===c.variant));}
export const agentsOf=(m:Meta,p:string,a:Agent[])=>a.filter(a=>m.agents_of_pole[p]?.includes(a.name));
export function poleStats(a:Agent[]){
  return {active:a.reduce((n,a)=>n+(a.pending??0)+(a.current?1:0),0),blocked:a.reduce((n,a)=>n+(a.blocked??0),0),decisions:a.reduce((n,a)=>n+(a.decisions??0),0),running:a.some(a=>a.state==='running'),waiting:a.some(a=>a.state==='waiting'),robots:Math.min(6,a.reduce((n,a)=>n+(a.state==='running'?3:a.state==='waiting'?1:0),0))};
}
export function stateOf(p:Pole,a:Agent[],mode:Mode){const s=poleStats(a);return p.planned?{label:'En préparation',color:'#94a3b8'}:!a.length?{label:'Données indisponibles',color:'#94a3b8'}:mode==='supervision'&&s.blocked?{label:'Bloqué',color:'#f87171'}:mode==='supervision'&&s.decisions?{label:'Décisions ouvertes',color:'#fbbf24'}:s.running?{label:'En cours',color:'#34d399'}:s.waiting?{label:'En attente',color:'#fbbf24'}:a.every(a=>a.state==='idle')?{label:'Disponible',color:'#94a3b8'}:{label:'État inconnu',color:'#94a3b8'};}
export function parseTasks(x:unknown,agent:string):Task[]|null{
  if(!Array.isArray(x)||x.length>4)return null;const rows:Task[]=[];
  for(const t of x){if(!record(t)||!validId(t.id)||!str(t.title)||t.agent!==agent||!str(t.status)||!str(t.updated_at)||(t.objective_id!==null&&!validId(t.objective_id)))return null;rows.push({id:t.id,title:t.title,agent,status:t.status,updated_at:t.updated_at,objective_id:t.objective_id});}
  return new Set(rows.map(t=>t.id)).size===rows.length?rows:null;
}
export function recentTasks(lists:Task[][]){return lists.flat().sort((a,b)=>b.updated_at.localeCompare(a.updated_at)||b.id-a.id).slice(0,4);}
