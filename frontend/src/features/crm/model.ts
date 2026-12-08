import {record,validId} from '../missions/model.ts';
export const kinds=['contact','prospect','client','fournisseur','partenaire','interlocuteur'] as const;
export const statuses=['nouveau','qualifie','actif','inactif'] as const;
export const orgKinds=['entreprise','prospect','client','fournisseur','partenaire'] as const;
export type ContactKind=typeof kinds[number];
export type ContactStatus=typeof statuses[number];
export type ContactProfile={first_name:string;function:string;phone:string;sector:string;kind:ContactKind;status:ContactStatus};
export type Contact=ContactProfile & {id:number;revision:number;email:string;name:string;source:string;archived:boolean;opposed:boolean;organization_id:number|null;organization_name:string;organization_archived:boolean;tags:string[]};
export type Organization={id:number;revision:number;name:string;kind:string;sector:string;website:string;professional_address:string;archived:boolean;active_contacts:number};
export type ContactOptions={entity:'contact';page:number;size:number;query:string;archived:boolean;kind:string;status:string;opposed:string;organization:''|'none'|number;sort:string};
export type OrgOptions={entity:'organization';page:number;size:number;query:string;archived:boolean|null;sort:string};
export type Page<T>={rows:T[];page:number;size:number;total:number;has_next:boolean};
export const defaultContacts:ContactOptions={entity:'contact',page:1,size:25,query:'',archived:false,kind:'',status:'',opposed:'',organization:'',sort:'id'};
export const defaultOrgs:OrgOptions={entity:'organization',page:1,size:25,query:'',archived:null,sort:'name'};
const strings=(x:Record<string,unknown>,keys:string[])=>keys.every(k=>typeof x[k]==='string');
const bool=(x:unknown)=>x===true||x===false||x===0||x===1;
const count=(x:unknown):x is number=>typeof x==='number'&&Number.isSafeInteger(x)&&x>=0;
export function parseContact(x:unknown):Contact|null{
  if(!record(x)||!validId(x.id)||!validId(x.revision)||!strings(x,['email','name','source','first_name','function','phone','sector','organization_name'])||
    !kinds.includes(x.kind as ContactKind)||!statuses.includes(x.status as ContactStatus)||!bool(x.archived)||!bool(x.opposed)||!bool(x.organization_archived)||
    !(x.organization_id===null||validId(x.organization_id))||!Array.isArray(x.tags)||!x.tags.every(t=>typeof t==='string'))return null;
  const r=x as unknown as Contact;
  return {id:r.id,revision:r.revision,email:r.email,name:r.name,source:r.source,first_name:r.first_name,function:r.function,phone:r.phone,sector:r.sector,kind:r.kind,status:r.status,
    archived:!!r.archived,opposed:!!r.opposed,organization_id:r.organization_id,organization_name:r.organization_name,organization_archived:!!r.organization_archived,tags:[...r.tags]};
}
export function parseOrganization(x:unknown):Organization|null{
  if(!record(x)||!validId(x.id)||!validId(x.revision)||!strings(x,['name','kind','sector','website','professional_address'])||!orgKinds.some(k=>k===x.kind)||!bool(x.archived)||!count(x.active_contacts))return null;
  const r=x as unknown as Organization;
  return {id:r.id,revision:r.revision,name:r.name,kind:r.kind,sector:r.sector,website:r.website,professional_address:r.professional_address,archived:!!r.archived,active_contacts:r.active_contacts};
}
export function parsePage<T extends {id:number}>(x:unknown,options:{page:number;size:number},parse:(x:unknown)=>T|null):Page<T>|null{
  if(!record(x)||x.page!==options.page||x.size!==options.size||!count(x.total)||typeof x.has_next!=='boolean'||x.has_next!==(options.page*options.size<x.total)||!Array.isArray(x.rows)||x.rows.length!==Math.min(options.size,Math.max(0,x.total-(options.page-1)*options.size)))return null;
  const rows=x.rows.map(parse);if(rows.some(r=>r===null))return null;
  const valid=rows as T[];if(new Set(valid.map(r=>r.id)).size!==valid.length)return null;
  return {rows:valid,page:options.page,size:options.size,total:x.total,has_next:x.has_next};
}
export type Draft={email:string;name:string;profile:ContactProfile};
export const emptyDraft=():Draft=>({email:'',name:'',profile:{first_name:'',function:'',phone:'',sector:'',kind:'contact',status:'nouveau'}});
export function contactDraft(c:Contact):Draft{return {email:c.email,name:c.name,profile:{first_name:c.first_name,function:c.function,phone:c.phone,sector:c.sector,kind:c.kind,status:c.status}};}
function clean(s:string,max:number){if(typeof s!=='string'||[...s].length>max||/[\p{Cc}\p{Cf}]/u.test(s))throw new Error('Champ invalide ou trop long.');return s.trim();}
export type CrmCommand=
  |{action:'create';email:string;name:string;profile:ContactProfile;organization_id:number|null}
  |{action:'update';id:number;revision:number;name:string;profile:ContactProfile}
  |{action:'tags';id:number;revision:number;tags:string[]}
  |{action:'archive';id:number;revision:number}
  |{action:'suppress';email:string}
  |{action:'organization_create';name:string;profile:{kind:string;sector:string}}
  |{action:'project_legacy'};
export function prepareContact(d:Draft,c?:Contact,orgId:number|null=null):CrmCommand{
  if(c?.archived)throw new Error('Fiche archivée.');
  const p=d.profile;if(!kinds.includes(p.kind)||!statuses.includes(p.status))throw new Error('Type ou statut invalide.');
  const profile={first_name:clean(p.first_name,100),function:clean(p.function,120),phone:clean(p.phone,60),sector:clean(p.sector,120),kind:p.kind,status:p.status};
  const name=clean(d.name,200);
  if(c)return {action:'update',id:c.id,revision:c.revision,name,profile};
  const email=clean(d.email,254).toLowerCase();
  if(!/^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+$/.test(email)||!(orgId===null||validId(orgId)))throw new Error('Adresse email ou entreprise invalide.');
  return {action:'create',email,name,profile,organization_id:orgId};
}
export function prepareTags(c:Contact,input:string):CrmCommand{
  if(c.archived)throw new Error('Fiche archivée.');
  const tags=input.split(',').map(t=>t.trim()).filter(Boolean).map(t=>clean(t,50));
  if(tags.length>30)throw new Error('30 tags au maximum.');
  return {action:'tags',id:c.id,revision:c.revision,tags};
}
export function prepareArchive(c:Contact):CrmCommand{if(c.archived)throw new Error('Fiche déjà archivée.');return {action:'archive',id:c.id,revision:c.revision};}
export function prepareOpposition(c:Contact):CrmCommand{if(c.opposed)throw new Error('Opposition déjà enregistrée.');return {action:'suppress',email:c.email};}
export function prepareOrganization(name:string,kind:string,sector:string):CrmCommand{
  const n=clean(name,200);if(!n||!orgKinds.some(k=>k===kind))throw new Error('Nom et type requis.');
  return {action:'organization_create',name:n,profile:{kind,sector:clean(sector,120)}};
}
export const commandLabels:Record<CrmCommand['action'],string>={create:'Créer le contact',update:'Modifier la fiche',tags:'Enregistrer les tags',archive:'Archiver le contact',suppress:'Enregistrer une opposition (STOP)',organization_create:'Créer l’entreprise',project_legacy:'Rapprocher les prospects historiques'};
export const crmAffectedKeys=[['crm'],['prospects'],['pipeline'],['commercial'],['marketing'],['support'],['status']] as const;
