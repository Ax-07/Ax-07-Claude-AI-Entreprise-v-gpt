import {record,validId} from '../missions/model.ts';
export const prospectLabels={nouveau:'Nouveau',a_valider:'Email à valider',contacte:'Contacté',relance:'Relancé',repondu:'A répondu',interesse:'Intéressé',client:'Client',refus:'Refus',stop:'Ne plus contacter',sans_suite:'Sans suite',invalide:'Adresse invalide'} as const;
export type ProspectStatus=keyof typeof prospectLabels;
export type Prospect={id:number;email:string;name:string;company:string;site:string;source:string;offer:string;notes:string;status:ProspectStatus;first_contact_at:string|null;last_contact_at:string|null;replied_at:string|null;next_action_at:string|null;objective_id:number|null};
export type Prospects={prospects:Prospect[];counts:Partial<Record<ProspectStatus,number>>};
export const closed=['client','refus','stop','sans_suite','invalide'] as const;
export const noContact=['refus','stop','invalide'] as const;
export function parseProspects(x:unknown):Prospects|null{
  if(!record(x)||!Array.isArray(x.prospects)||!record(x.counts)||x.prospects.length>500)return null;
  const counts:Prospects['counts']={};
  for(const [k,v] of Object.entries(x.counts)){if(!Object.hasOwn(prospectLabels,k)||typeof v!=='number'||!Number.isSafeInteger(v)||v<0)return null;counts[k as ProspectStatus]=v;}
  const rows:Prospect[]=[];const ids=new Set<number>();
  for(const p of x.prospects){
    if(!record(p)||!validId(p.id)||ids.has(p.id)||typeof p.status!=='string'||!Object.hasOwn(prospectLabels,p.status)||
      !['email','name','company','site','source','offer','notes'].every(k=>typeof p[k]==='string')||
      !['first_contact_at','last_contact_at','replied_at','next_action_at'].every(k=>p[k]===null||typeof p[k]==='string')||
      !(p.objective_id===null||validId(p.objective_id)))return null;
    ids.add(p.id);const r=p as unknown as Prospect;
    rows.push({id:r.id,email:r.email,name:r.name,company:r.company,site:r.site,source:r.source,offer:r.offer,notes:r.notes,status:r.status,first_contact_at:r.first_contact_at,last_contact_at:r.last_contact_at,replied_at:r.replied_at,next_action_at:r.next_action_at,objective_id:r.objective_id});
  }
  if(rows.length>Object.values(counts).reduce((a,b)=>a+b,0))return null;
  return {prospects:rows,counts};
}
export function prospectMetrics(d:Prospects){
  const sum=(keys:ProspectStatus[])=>keys.reduce((n,k)=>n+(d.counts[k]??0),0);
  return {total:sum(Object.keys(prospectLabels) as ProspectStatus[]),contacted:sum(['contacte','relance','repondu','interesse','client','refus','stop','sans_suite']),answered:sum(['repondu','interesse','client','refus','stop']),clients:d.counts.client??0};
}
export type ProspectFilter='active'|'replies'|'closed'|'all';
export function filterProspects(rows:Prospect[],group:ProspectFilter,term:string,status:string){
  const search=term.trim().normalize('NFD').replace(/\p{Diacritic}/gu,'').toLowerCase();
  return rows.filter(p=>(group==='all'||group==='active'&&!closed.some(s=>s===p.status)||group==='closed'&&closed.some(s=>s===p.status)||group==='replies'&&['repondu','interesse','client'].includes(p.status))&&(!status||status===p.status)&&[p.email,p.name,p.company,p.site,p.offer].some(v=>v.normalize('NFD').replace(/\p{Diacritic}/gu,'').toLowerCase().includes(search)));
}
export function safeSource(value:string):string|null{try{const u=new URL(value);return ['http:','https:'].includes(u.protocol)&&!u.username&&!u.password?u.href:null;}catch{return null;}}
export function displayDate(v:string|null){return !v?'—':Number.isFinite(Date.parse(v))?new Date(v).toLocaleDateString('fr-FR'):v;}
