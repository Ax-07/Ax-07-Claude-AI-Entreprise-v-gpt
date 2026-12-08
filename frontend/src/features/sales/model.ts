import {record,validId} from '../missions/model.ts';
export type OrderHistory={n:number;created_at:string;amount:number;currency:string;product:string|null;stage:string|null};
export type Order=OrderHistory&{customer_name:string|null;customer_email:string|null;livemode:boolean;due_at:string|null;delivered_at:string|null;task_id:number|null;feedback:string|null;satisfied:boolean|null;owner_notes:string|null};
export type Message={id:number;subject:string|null;received_at:string|null;status:string;task_id:number|null;body:string};
export type Task={id:number;title:string;agent:string;status:string;outcome:string|null};
export type Dossier={order:Order;orders:OrderHistory[];messages:Message[];tasks:Task[];mission_available:boolean};
const nullableText=(v:unknown):v is string|null=>v===null||typeof v==='string';
const nullableId=(v:unknown):v is number|null=>v===null||validId(v);
const flag=(v:unknown)=>v===true||v===false||v===0||v===1;
function history(x:unknown):OrderHistory|null{
  if(!record(x)||!validId(x.n)||typeof x.created_at!=='string'||typeof x.amount!=='number'||!Number.isFinite(x.amount)||x.amount<0||
    typeof x.currency!=='string'||!/^[A-Z]{3}$/.test(x.currency)||!nullableText(x.product)||!nullableText(x.stage))return null;
  return {n:x.n,created_at:x.created_at,amount:x.amount,currency:x.currency,product:x.product,stage:x.stage};
}
export function parseOrder(x:unknown):Order|null{
  const h=history(x);
  if(!h||!record(x)||!nullableText(x.customer_name)||!nullableText(x.customer_email)||!flag(x.livemode)||
    !nullableText(x.due_at)||!nullableText(x.delivered_at)||!nullableId(x.task_id)||!nullableText(x.feedback)||
    !(x.satisfied===null||flag(x.satisfied))||!nullableText(x.owner_notes))return null;
  // Projection stricte : aucun identifiant de session Stripe, lien de paiement ou chemin interne.
  return {...h,customer_name:x.customer_name,customer_email:x.customer_email,livemode:!!x.livemode,due_at:x.due_at,delivered_at:x.delivered_at,task_id:x.task_id,feedback:x.feedback,satisfied:x.satisfied===null?null:!!x.satisfied,owner_notes:x.owner_notes};
}
function rows<T>(x:unknown,max:number,parse:(r:unknown)=>T|null,key:(v:T)=>number):T[]|null{
  if(!Array.isArray(x)||x.length>max)return null;
  const result=x.map(parse);if(result.some(r=>r===null))return null;
  const valid=result as T[];return new Set(valid.map(key)).size===valid.length?valid:null;
}
export const parseOrders=(x:unknown)=>rows(x,100,parseOrder,r=>r.n);
function message(x:unknown):Message|null{
  if(!record(x)||!validId(x.id)||!nullableText(x.subject)||!nullableText(x.received_at)||typeof x.status!=='string'||!nullableId(x.task_id)||typeof x.body!=='string'||[...x.body].length>20000)return null;
  return {id:x.id,subject:x.subject,received_at:x.received_at,status:x.status,task_id:x.task_id,body:x.body};
}
function task(x:unknown):Task|null{
  if(!record(x)||!validId(x.id)||typeof x.title!=='string'||typeof x.agent!=='string'||typeof x.status!=='string'||!nullableText(x.outcome))return null;
  return {id:x.id,title:x.title,agent:x.agent,status:x.status,outcome:x.outcome};
}
export function parseDossier(x:unknown,id:number):Dossier|null{
  if(!record(x)||typeof x.mission_available!=='boolean')return null;
  const order=parseOrder(x.order),orders=rows(x.orders,100,history,r=>r.n),messages=rows(x.messages,50,message,r=>r.id),tasks=rows(x.tasks,100,task,r=>r.id);
  if(!order||order.n!==id||!orders||!messages||!tasks)return null;
  if(!order.customer_email?.trim()&&(orders.length||messages.length))return null;
  return {order,orders,messages,tasks,mission_available:x.mission_available};
}
export const stageLabels:Record<string,string>={livree:'Livrée',a_livrer:'À livrer',attente_client:'Attente client',historique:'Historique',nouvelle:'Nouvelle'};
export const stageLabel=(s:string|null)=>s?stageLabels[s]??s:'Non renseigné';
export type Mode='all'|'real'|'test';
export function overdue(o:Order,now:number):boolean{
  return o.stage==='a_livrer'&&!!o.due_at&&Number.isFinite(Date.parse(o.due_at))&&Date.parse(o.due_at)<now;
}
export function metrics(rows:Order[],now:number){
  return {total:rows.length,real:rows.filter(o=>o.livemode).length,test:rows.filter(o=>!o.livemode).length,due:rows.filter(o=>o.stage==='a_livrer').length,late:rows.filter(o=>overdue(o,now)).length};
}
export function filterOrders(rows:Order[],mode:Mode,stage:string,term:string,lateOnly:boolean,now:number){
  const normalize=(s:string)=>s.normalize('NFD').replace(/\p{Diacritic}/gu,'').toLowerCase();
  const search=normalize(term.trim().replace(/^#/,''));
  return rows.filter(o=>(mode==='all'||mode==='real'&&o.livemode||mode==='test'&&!o.livemode)&&(!stage||o.stage===stage)&&(!lateOnly||overdue(o,now))&&[String(o.n),o.customer_name??'',o.customer_email??'',o.product??''].some(s=>normalize(s).includes(search)));
}
export function amountLabel(o:OrderHistory){return o.amount.toLocaleString('fr-FR',{minimumFractionDigits:2,maximumFractionDigits:2})+' '+o.currency;}
export function dateLabel(s:string|null){return !s?'—':Number.isFinite(Date.parse(s))?new Date(s).toLocaleString('fr-FR',{dateStyle:'short',timeStyle:'short'}):s;}
