import {record,validId} from '../missions/model.ts';
import {nullableText,nullableId,normalize} from '../inbox/model.ts';
export type State='open'|'closed';
export type Filter=State|'all';
export type Reply={approval_id:number;status:string;subject:string;body:string;decided_at:string|null};
export type Message={id:number;from_addr:string;subject:string|null;received_at:string|null;body:string;status:string;reason:string|null;task_id:number|null;task:{id:number;status:string}|null;replies:Reply[]};
export type Event={event:string;actor:string;inbox_id:number|null;approval_id:number|null;detail:string;created_at:string};
export type Ticket={id:number;revision:number;email:string;name:string;subject:string;state:State;opened_at:string;first_response_at:string|null;closed_at:string|null;updated_at:string;response_hours:number|null;pending_reply:boolean;contact:{id:number;name:string;email:string}|null;order:{n:number;product:string|null;stage:string|null;amount:number}|null;messages:Message[];events:Event[]};
export type Stats={open:number;oldest_open_hours:number|null;answered_30d:number;median_response_hours_30d:number|null;average_response_hours_30d:number|null;opened_30d:number;closed_without_reply_30d:number};
export type Board={state:Filter;tickets:Ticket[];stats:Stats};
const count=(n:unknown):n is number=>typeof n==='number'&&Number.isSafeInteger(n)&&n>=0;
const hours=(n:unknown):n is number|null=>n===null||typeof n==='number'&&Number.isFinite(n);
const str=(v:unknown):v is string=>typeof v==='string';
function reply(x:unknown):Reply|null{
  if(!record(x)||!validId(x.approval_id)||!str(x.status)||!str(x.subject)||!str(x.body)||[...x.body].length>4000||!nullableText(x.decided_at))return null;
  return {approval_id:x.approval_id,status:x.status,subject:x.subject,body:x.body,decided_at:x.decided_at};
}
function message(x:unknown):Message|null{
  if(!record(x)||!validId(x.id)||!str(x.from_addr)||!nullableText(x.subject)||!nullableText(x.received_at)||!str(x.body)||[...x.body].length>4000||!str(x.status)||!nullableText(x.reason)||!nullableId(x.task_id)||!Array.isArray(x.replies))return null;
  let task:Message['task']=null;
  if(x.task!==null){if(!record(x.task)||!validId(x.task.id)||x.task.id!==x.task_id||!str(x.task.status))return null;task={id:x.task.id,status:x.task.status};}
  const replies=x.replies.map(reply);if(replies.some(r=>!r)||new Set(replies.map(r=>r?.approval_id)).size!==replies.length)return null;
  return {id:x.id,from_addr:x.from_addr,subject:x.subject,received_at:x.received_at,body:x.body,status:x.status,reason:x.reason,task_id:x.task_id,task,replies:replies as Reply[]};
}
function event(x:unknown):Event|null{
  if(!record(x)||!str(x.event)||!str(x.actor)||!nullableId(x.inbox_id)||!nullableId(x.approval_id)||!str(x.detail)||!str(x.created_at))return null;
  return {event:x.event,actor:x.actor,inbox_id:x.inbox_id,approval_id:x.approval_id,detail:x.detail,created_at:x.created_at};
}
export function parseTicket(x:unknown):Ticket|null{
  if(!record(x)||!validId(x.id)||!validId(x.revision)||!str(x.email)||!str(x.name)||!str(x.subject)||(x.state!=='open'&&x.state!=='closed')||
    !str(x.opened_at)||!str(x.updated_at)||!nullableText(x.first_response_at)||!nullableText(x.closed_at)||!hours(x.response_hours)||typeof x.pending_reply!=='boolean'||!Array.isArray(x.messages)||!Array.isArray(x.events))return null;
  let contact:Ticket['contact']=null,order:Ticket['order']=null;
  if(x.contact!==null){const c=x.contact;if(!record(c)||!validId(c.id)||!str(c.name)||!str(c.email))return null;contact={id:c.id,name:c.name,email:c.email};}
  if(x.order!==null){const o=x.order;if(!record(o)||!validId(o.n)||!nullableText(o.product)||!nullableText(o.stage)||typeof o.amount!=='number'||!Number.isFinite(o.amount))return null;order={n:o.n,product:o.product,stage:o.stage,amount:o.amount};}
  const messages=x.messages.map(message),events=x.events.map(event);if(messages.some(m=>!m)||events.some(e=>!e)||new Set(messages.map(m=>m?.id)).size!==messages.length)return null;
  return {id:x.id,revision:x.revision,email:x.email,name:x.name,subject:x.subject,state:x.state,opened_at:x.opened_at,updated_at:x.updated_at,first_response_at:x.first_response_at,closed_at:x.closed_at,response_hours:x.response_hours,pending_reply:x.pending_reply,contact,order,messages:messages as Message[],events:events as Event[]};
}
export function parseBoard(x:unknown,state:Filter):Board|null{
  if(!record(x)||x.mode!=='owner'||x.state!==state||!Array.isArray(x.tickets)||x.tickets.length>100||!record(x.stats))return null;
  const s=x.stats;
  if(!count(s.open)||!count(s.answered_30d)||!count(s.opened_30d)||!count(s.closed_without_reply_30d)||!hours(s.oldest_open_hours)||!hours(s.median_response_hours_30d)||!hours(s.average_response_hours_30d))return null;
  const tickets=x.tickets.map(parseTicket);if(tickets.some(t=>!t||state!=='all'&&t.state!==state)||new Set(tickets.map(t=>t?.id)).size!==tickets.length)return null;
  return {state,tickets:tickets as Ticket[],stats:{open:s.open,answered_30d:s.answered_30d,opened_30d:s.opened_30d,closed_without_reply_30d:s.closed_without_reply_30d,oldest_open_hours:s.oldest_open_hours,median_response_hours_30d:s.median_response_hours_30d,average_response_hours_30d:s.average_response_hours_30d}};
}
export const replyLabels:Record<string,string>={pending:'À valider',review:'En relecture',processing:'En cours d’envoi',uncertain:'Issue incertaine',executed:'Envoyée',rejected:'Refusée',failed:'Échec',error:'Erreur'};
export const activeReply=(t:Ticket)=>t.pending_reply||t.messages.some(m=>m.replies.some(r=>['pending','review','processing','uncertain','approved'].includes(r.status)));
export function filterTickets(rows:Ticket[],term:string){const q=normalize(term.trim().replace(/^#/,''));return rows.filter(t=>[String(t.id),t.subject,t.email,t.name].some(s=>normalize(s).includes(q)));}
export function duration(v:number|null){return v===null?'—':v<0?'Horodatage incohérent':v<48?v.toLocaleString('fr-FR')+' h':(v/24).toLocaleString('fr-FR',{maximumFractionDigits:1})+' j';}
export type Command={action:'support_decide';id:number;revision:number;decision:'close'|'reopen';reason:string};
export type Intent={command:Command;reviewed:Ticket};
export function prepareTicket(t:Ticket,decision:Command['decision'],reason=''):Intent{
  if(decision==='close'&&(t.state!=='open'||activeReply(t))||decision==='reopen'&&t.state!=='closed')throw new Error('Transition indisponible : vérifie l’état du ticket et les réponses en cours.');
  if(!['close','reopen'].includes(decision))throw new Error('Décision inconnue.');
  const clean=reason.trim().replace(/\s+/gu,' ');
  if(decision==='close'&&(!clean||[...clean].length>300))throw new Error('Motif de fermeture obligatoire (300 caractères maximum).');
  return {command:{action:'support_decide',id:t.id,revision:t.revision,decision,reason:decision==='close'?clean:''},reviewed:t};
}
export function matches(t:Ticket,intent:Intent){
  try{
    // Révision seule insuffisante : un nouveau message peut rejoindre un ticket ouvert sans l'incrémenter.
    return JSON.stringify(t)===JSON.stringify(intent.reviewed)&&JSON.stringify(prepareTicket(t,intent.command.decision,intent.command.reason).command)===JSON.stringify(intent.command);
  }catch{return false;}
}
