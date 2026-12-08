import {record,validId} from '../missions/model.ts';
import {nullableText,normalize} from '../inbox/model.ts';
export type Basis='consent'|'legitimate_interest';
export type Person={contact_id:number;email:string;name:string};
export type Eligible=Person&{basis:Basis};
export type Excluded=Person&{why:string};
export type Audience={eligible:Eligible[];excluded:Excluded[]};
export type Recipient={id:number;contact_id:number;email:string;basis:Basis;approval_id:number;status:string;state:string;decided_at:string|null;opposed:boolean;replied:boolean};
export type Event={event:string;actor:string;detail:string;created_at:string};
export type Fields={name:string;tag:string;brief:string;subject:string;body:string};
export type Campaign=Fields&{id:number;revision:number;state:'draft'|'prepared'|'cancelled';text_source:''|'owner'|'agent';created_at:string;prepared_at:string|null;updated_at:string;task:{id:number;status:string}|null;audience:Audience|null;recipients:Recipient[];counts:Record<string,number>;events:Event[]};
export type Board={campaigns:Campaign[];tags:string[]};
const str=(x:unknown):x is string=>typeof x==='string';
const integer=(x:unknown):x is number=>typeof x==='number'&&Number.isSafeInteger(x)&&x>=0;
const basis=(x:unknown):x is Basis=>x==='consent'||x==='legitimate_interest';
function list<T>(x:unknown,parse:(r:unknown)=>T|null):T[]|null{if(!Array.isArray(x))return null;const rows=x.map(parse);return rows.some(r=>r===null)?null:rows as T[];}
function person(x:unknown):Person|null{if(!record(x)||!validId(x.contact_id)||!str(x.email)||!str(x.name))return null;return {contact_id:x.contact_id,email:x.email,name:x.name};}
function eligible(x:unknown):Eligible|null{const p=person(x);return p&&record(x)&&basis(x.basis)?{...p,basis:x.basis}:null;}
function excluded(x:unknown):Excluded|null{const p=person(x);return p&&record(x)&&str(x.why)?{...p,why:x.why}:null;}
function audience(x:unknown):Audience|null{
  if(!record(x))return null;const kept=list(x.eligible,eligible),other=list(x.excluded,excluded);
  if(!kept||!other||new Set([...kept,...other].map(r=>r.contact_id)).size!==kept.length+other.length)return null;
  return {eligible:kept,excluded:other};
}
function recipient(x:unknown):Recipient|null{
  if(!record(x)||!validId(x.id)||!validId(x.contact_id)||!validId(x.approval_id)||!str(x.email)||!basis(x.basis)||!str(x.status)||!str(x.state)||!nullableText(x.decided_at)||typeof x.opposed!=='boolean'||typeof x.replied!=='boolean')return null;
  return {id:x.id,contact_id:x.contact_id,approval_id:x.approval_id,email:x.email,basis:x.basis,status:x.status,state:x.state,decided_at:x.decided_at,opposed:x.opposed,replied:x.replied};
}
function event(x:unknown):Event|null{if(!record(x)||!str(x.event)||!str(x.actor)||!str(x.detail)||!str(x.created_at))return null;return {event:x.event,actor:x.actor,detail:x.detail,created_at:x.created_at};}
export const countKeys=['sent','pending','refused','failed','uncertain','bounced','opposed_since','replies'] as const;
export function parseCampaign(x:unknown):Campaign|null{
  if(!record(x)||!validId(x.id)||!validId(x.revision)||!str(x.name)||!str(x.tag)||!str(x.brief)||!str(x.subject)||!str(x.body)||!str(x.created_at)||!str(x.updated_at)||!nullableText(x.prepared_at)||
    (x.state!=='draft'&&x.state!=='prepared'&&x.state!=='cancelled')||(x.text_source!==''&&x.text_source!=='owner'&&x.text_source!=='agent')||!record(x.counts))return null;
  const counts:Record<string,number>={};for(const k of countKeys){const v=x.counts[k];if(!integer(v))return null;counts[k]=v;}
  const recipients=list(x.recipients,recipient),events=list(x.events,event),a=x.state==='draft'?audience(x.audience):null;
  if(!recipients||!events||x.state==='draft'&&(!a||recipients.length)||new Set(recipients.map(r=>r.approval_id)).size!==recipients.length||new Set(recipients.map(r=>r.id)).size!==recipients.length)return null;
  let task:Campaign['task']=null;
  if(x.task!==null){if(!record(x.task)||!validId(x.task.id)||!str(x.task.status))return null;task={id:x.task.id,status:x.task.status};}
  return {id:x.id,revision:x.revision,name:x.name,tag:x.tag,brief:x.brief,subject:x.subject,body:x.body,state:x.state,text_source:x.text_source,created_at:x.created_at,prepared_at:x.prepared_at,updated_at:x.updated_at,task,audience:a,recipients,counts,events};
}
export function parseBoard(x:unknown):Board|null{
  if(!record(x)||x.mode!=='owner'||!Array.isArray(x.tags)||x.tags.length>200||!x.tags.every(str)||!Array.isArray(x.campaigns)||x.campaigns.length>50)return null;
  const campaigns=list(x.campaigns,parseCampaign);if(!campaigns||new Set(campaigns.map(c=>c.id)).size!==campaigns.length)return null;
  return {campaigns,tags:[...x.tags]};
}
export const labels={draft:'Brouillon',prepared:'Préparée',cancelled:'Annulée'} as const;
export const recipientLabels:Record<string,string>={sent:'Envoyé',pending:'À valider / en cours',refused:'Refusé',failed:'Échec',uncertain:'Issue incertaine',bounced:'Rebond'};
export const basisLabel=(b:Basis)=>b==='consent'?'Consentement':'Intérêt légitime';
export const taskActive=(c:Campaign)=>!!c.task&&['pending','running','waiting'].includes(c.task.status);
export const filterCampaigns=(rows:Campaign[],term:string,state:string)=>rows.filter(c=>(!state||c.state===state)&&normalize([String(c.id),c.name,c.tag,c.subject].join(' ')).includes(normalize(term.trim())));
export type Command=
  |({action:'campaign_create'}&Pick<Fields,'name'|'tag'|'brief'>)
  |({action:'campaign_update';id:number;revision:number}&Fields)
  |{action:'campaign_ask_agent';id:number;revision:number}
  |{action:'campaign_prepare'|'campaign_cancel';id:number;revision:number;confirm:true};
export type Intent={command:Command;reviewed:Campaign|null};
function clean(s:string,max:number,required=false,multiline=false){if(!str(s))throw new Error('Texte attendu.');const v=multiline?s.trim():s.trim().replace(/\s+/gu,' ');if((required&&!v)||[...v].length>max||/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/.test(v))throw new Error('Champ obligatoire, invalide ou trop long ('+max+' caractères).');return v;}
export function createIntent(name:string,tag:string,brief:string):Intent{return {command:{action:'campaign_create',name:clean(name,160,true),tag:clean(tag,50,true),brief:clean(brief,2000,false,true)},reviewed:null};}
export function updateIntent(c:Campaign,f:Fields):Intent{
  if(c.state!=='draft'||taskActive(c))throw new Error('Brouillon indisponible ou agent en cours.');
  return {command:{action:'campaign_update',id:c.id,revision:c.revision,name:clean(f.name,160,true),tag:clean(f.tag,50,true),brief:clean(f.brief,2000,false,true),subject:clean(f.subject,200),body:clean(f.body,8000,false,true)},reviewed:c};
}
export function actionIntent(c:Campaign,action:'campaign_ask_agent'|'campaign_prepare'|'campaign_cancel'):Intent{
  if(action==='campaign_ask_agent'&&c.state==='draft'&&!taskActive(c))return {command:{action,id:c.id,revision:c.revision},reviewed:c};
  if(action==='campaign_prepare'&&c.state==='draft'&&!taskActive(c)&&c.subject.trim()&&c.body.trim()&&c.audience?.eligible.length)return {command:{action,id:c.id,revision:c.revision,confirm:true},reviewed:c};
  // Le port natif ne refuse que les demandes pending. Ne pas masquer les issues en cours/relecture.
  if(action==='campaign_cancel'&&c.state!=='cancelled'&&!taskActive(c)&&!c.recipients.some(r=>['processing','uncertain','review','approved'].includes(r.status)))return {command:{action,id:c.id,revision:c.revision,confirm:true},reviewed:c};
  throw new Error('Action indisponible. Vérifie le brouillon, l’audience ou les décisions en cours.');
}
export function validateIntent(b:Board,i:Intent):Command{
  const c=i.command;let next:Intent;
  if(c.action==='campaign_create')next=createIntent(c.name,c.tag,c.brief);
  else{
    const current=b.campaigns.find(x=>x.id===c.id);
    if(!current||JSON.stringify(current)!==JSON.stringify(i.reviewed))throw new Error('Campagne, audience ou décisions modifiées. Relis le dossier.');
    next=c.action==='campaign_update'?updateIntent(current,c):actionIntent(current,c.action);
  }
  if(JSON.stringify(next.command)!==JSON.stringify(c))throw new Error('Commande modifiée.');
  return next.command;
}
export function label(c:Command){return {campaign_create:'Créer le brouillon',campaign_update:'Enregistrer le texte',campaign_ask_agent:'Confier la rédaction à l’agent Marketing',campaign_prepare:'Figer et préparer les demandes d’envoi',campaign_cancel:'Annuler la campagne'}[c.action];}
